# MediConnect deployment guide

This guide covers local infrastructure setup, environment configuration, container deployment, direct Gunicorn operation, TLS termination, Celery processes, backups, monitoring, and troubleshooting.

MediConnect is a demonstration application. Do not deploy it with real patient data without a formal security and compliance program. See the explicit no-compliance-claim disclaimer in `README.md`.

## 1. Prerequisites

- Python 3.12 for non-container deployments
- PostgreSQL 16 for production-like deployments
- Redis 7 for cache, Celery broker, and result backend
- Docker and Docker Compose for container deployments
- A TLS certificate and reverse proxy such as Nginx for public HTTPS
- A secret manager or protected `.env` file for credentials

Verify installed versions:

```bash
python3.12 --version
psql --version
redis-server --version
docker --version
docker compose version
```

## 2. PostgreSQL and Redis setup

### Containerized infrastructure

```bash
docker volume create mediconnect-pgdata
docker volume create mediconnect-redisdata

docker run --name mediconnect-postgres \
  -e POSTGRES_DB=mediconnect \
  -e POSTGRES_USER=mediconnect \
  -e POSTGRES_PASSWORD=replace-with-strong-password \
  -p 5432:5432 \
  -v mediconnect-pgdata:/var/lib/postgresql/data \
  -d postgres:16

docker run --name mediconnect-redis \
  -p 6379:6379 \
  -v mediconnect-redisdata:/data \
  -d redis:7 redis-server --appendonly yes
```

Verify connectivity:

```bash
docker exec -it mediconnect-postgres pg_isready -U mediconnect -d mediconnect
docker exec -it mediconnect-redis redis-cli ping
```

### Native PostgreSQL

```bash
sudo -u postgres psql
```

```sql
CREATE USER mediconnect WITH PASSWORD 'replace-with-strong-password';
CREATE DATABASE mediconnect OWNER mediconnect;
GRANT ALL PRIVILEGES ON DATABASE mediconnect TO mediconnect;
\q
```

Test the connection:

```bash
psql "postgresql://mediconnect:replace-with-strong-password@127.0.0.1:5432/mediconnect" -c "SELECT 1;"
```

### Native Redis

Linux:

```bash
sudo apt-get update
sudo apt-get install -y redis-server
sudo systemctl enable --now redis-server
redis-cli ping
```

Windows:

```powershell
docker run --name mediconnect-redis -p 6379:6379 -d redis:7
```

## 3. Environment configuration

Copy the template and replace every placeholder:

```bash
cp .env.example .env
```

Windows:

```powershell
copy .env.example .env
```

Deployment-critical variables:

| Variable | Deployment guidance |
| --- | --- |
| `DJANGO_SECRET_KEY` | Generate a unique value per environment and store it in a secret manager. |
| `DEBUG` | Must be `false`. |
| `ALLOWED_HOSTS` | Exact public hostnames, comma separated. |
| `CSRF_TRUSTED_ORIGINS` | Full HTTPS origins, comma separated. |
| `DATABASE_URL` | PostgreSQL URL. URL-encode special characters in the password. Add `?sslmode=require` where supported. |
| `CELERY_BROKER_URL` | Redis database dedicated to broker traffic. |
| `CELERY_RESULT_BACKEND` | Redis database separate from the broker. |
| `CACHE_URL` | Redis database separate from broker and results. |
| `CELERY_TASK_ALWAYS_EAGER` | `false` when a worker is running. |
| `EMAIL_BACKEND` | SMTP backend with verified credentials. |
| `DEFAULT_FROM_EMAIL` | A monitored sender address. |
| `SECURE_SSL_REDIRECT` | `true` only after HTTPS termination is confirmed. |
| `SECURE_HSTS_SECONDS` | Start low during validation, then increase to `31536000`. |
| `MEDICONNECT_ENCRYPTION_KEY` | Stable secret shared by web and worker processes. |
| `APPOINTMENT_HORIZON_DAYS` | Slot generation horizon; default `30`. |
| `RAZORPAY_TEST_MODE` | Keep `true` unless live payments are approved. |
| `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` | Test keys during validation; live keys only after approval. |
| `AI_API_KEY` | Optional. Leave empty to use constrained local responses. |
| `SEED_DEMO_DATA` | Must remain `false` outside demo environments. |

Generate a Django secret key:

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Generate an encryption passphrase:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

## 4. Docker Compose deployment

```bash
cd /path/to/MediConnect
cp .env.example .env
docker compose config
docker compose up --build -d
docker compose ps
```

The `web` entrypoint runs migrations and `collectstatic` before starting Gunicorn. It seeds synthetic data only when `SEED_DEMO_DATA` is `true`.

Check health:

```bash
curl -fsS http://localhost:8000/health/
docker compose logs -f web
docker compose logs -f celery_worker
docker compose logs -f celery_beat
```

Create an administrator when seeding is disabled:

```bash
docker compose exec web python manage.py createsuperuser
```

Apply migrations after an application upgrade:

```bash
docker compose exec web python manage.py migrate --noinput
docker compose exec web python manage.py collectstatic --noinput
docker compose restart web celery_worker celery_beat
```

Stop services while preserving data:

```bash
docker compose down
```

Destroy data volumes intentionally:

```bash
docker compose down -v
```

## 5. Direct Gunicorn deployment

Install dependencies:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install "razorpay>=2.0.0"
```

Prepare the database and static files:

```bash
python manage.py migrate --noinput
python manage.py collectstatic --noinput
python manage.py check
python manage.py test
```

Start Gunicorn:

```bash
gunicorn mediconnect.wsgi:application \
  --bind 0.0.0.0:8000 \
  --workers 3 \
  --timeout 120 \
  --access-logfile - \
  --error-logfile -
```

For systemd, use dedicated `web`, `worker`, and `beat` units. Keep the working directory at the project root and set `DJANGO_SETTINGS_MODULE=mediconnect.settings` for all units. Use `EnvironmentFile` to load the protected `.env`.

## 6. HTTPS and reverse proxy

Terminate TLS at Nginx or a managed load balancer. A minimal Nginx server block:

```nginx
server {
    listen 80;
    server_name mediconnect.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name mediconnect.example.com;

    ssl_certificate /etc/letsencrypt/live/mediconnect.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/mediconnect.example.com/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;

    client_max_body_size 12m;

    location /static/ {
        alias /srv/mediconnect/staticfiles/;
    }

    location /media/ {
        alias /srv/mediconnect/media/;
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
    }
}
```

Issue a certificate with certbot:

```bash
sudo certbot --nginx -d mediconnect.example.com
sudo certbot renew --dry-run
```

After HTTPS works, set:

```text
SECURE_SSL_REDIRECT=true
CSRF_TRUSTED_ORIGINS=https://mediconnect.example.com
ALLOWED_HOSTS=mediconnect.example.com
```

Do not enable HSTS preload until you are certain every subdomain supports HTTPS.

## 7. Celery worker and beat

Start a worker:

```bash
celery -A mediconnect worker -l info --concurrency=2
```

Start beat:

```bash
celery -A mediconnect beat -l info
```

Docker equivalents:

```bash
docker compose up -d celery_worker celery_beat
docker compose logs -f celery_worker celery_beat
```

Scheduled tasks:

| Task | Interval | Purpose |
| --- | --- | --- |
| `apps.notifications.tasks.send_appointment_reminders` | Every hour | Reminders for confirmed appointments within 24 hours |
| `apps.appointments.tasks.generate_upcoming_slots` | Every day | Slots for accepting doctors over the configured horizon |

Operational rules:

- Run exactly one beat process.
- Run as many workers as needed.
- Set `CELERY_TASK_ALWAYS_EAGER=false`.
- Share database, Redis, and encryption settings with the web service.
- Monitor queue depth and task failures.
- Do not run beat inside the Gunicorn process.

## 8. Backups

PostgreSQL logical backup:

```bash
pg_dump -Fc -h 127.0.0.1 -U mediconnect -d mediconnect > backups/mediconnect-$(date +%F).dump
```

Restore:

```bash
pg_restore -h 127.0.0.1 -U mediconnect -d mediconnect backups/mediconnect-YYYY-MM-DD.dump
```

Docker Compose backup:

```bash
docker compose exec -T db pg_dump -U mediconnect -d mediconnect > backups/mediconnect-$(date +%F).sql
docker compose exec -T db pg_dump -Fc -U mediconnect -d mediconnect > backups/mediconnect-$(date +%F).dump
```

Media backup:

```bash
tar -czf backups/media-$(date +%F).tar.gz media
```

Static files can be rebuilt with `collectstatic` and do not require backup unless they contain custom overrides.

Recommended schedule:

- Database dump every night and before every deployment.
- Media backup every night.
- Restore drill monthly into a disposable database.
- Encrypt backups and restrict access.
- Retain backups according to organizational policy.

## 9. Monitoring and logging

- Health endpoint: `GET /health/` returns JSON with database status and HTTP 503 on failure.
- Django logs use the format `timestamp level logger message` on stdout.
- Every response includes `X-Request-ID`; pass an incoming `X-Request-ID` header to correlate client and server logs.
- Collect stdout from `web`, `celery_worker`, and `celery_beat`.
- Alert on HTTP 5xx rate, health failures, queue depth, worker heartbeat loss, database connections, and disk usage.
- Track appointment booking failures, notification retries, payment verification failures, and audit log write errors.
- Keep access logs and application logs in a centralized system with restricted access because URLs may contain record identifiers.

## 10. Troubleshooting

| Symptom | Likely cause | Resolution |
| --- | --- | --- |
| `502 Bad Gateway` | Gunicorn not running or proxy points to the wrong port | Check `docker compose ps`, `curl http://127.0.0.1:8000/health/`, and proxy upstream configuration. |
| `DisallowedHost` | `ALLOWED_HOSTS` does not include the request host | Add the exact hostname to `ALLOWED_HOSTS` and restart the app. |
| CSRF verification failure | Missing or incorrect trusted origin | Add the full HTTPS origin to `CSRF_TRUSTED_ORIGINS`. |
| Health endpoint returns 503 | Database unreachable or credentials wrong | Verify `DATABASE_URL`, database health, network access, and migrations. |
| Static files return 404 | `collectstatic` not run or proxy alias wrong | Run `collectstatic` and verify the static volume or alias path. |
| Migrations fail with duplicate constraints | Partial migration state | Restore from backup, inspect migration history, and avoid manual table edits. |
| Celery tasks never run | Worker not started, wrong broker, or eager mode enabled | Check worker logs, Redis connectivity, and `CELERY_TASK_ALWAYS_EAGER=false`. |
| Duplicate reminders | Multiple beat processes or shared cache disabled | Run one beat and configure a shared Redis `CACHE_URL`. |
| Emails not delivered | SMTP credentials, TLS, or throttling | Check email backend settings and worker retry logs. |
| No slots available | Doctors have no active schedules or horizon expired | Confirm `DoctorSchedule` rows and run `generate_upcoming_slots`. |
| Booking fails as already taken | Slot was booked by another transaction | Reload available slots and choose another slot. |
| Razorpay signature invalid | Wrong key, modified payload, or test/live mismatch | Confirm keys, `RAZORPAY_TEST_MODE`, and payload integrity. |
| PDF generation fails | reportlab missing or media path not writable | Verify `requirements.txt`, media volume ownership, and file permissions. |
| Seed command refuses an email | CSV contains a non-`example.com` address | Replace it with synthetic data before rerunning. |
| Container startup repeats migrations | Entrypoint failing before Gunicorn | Check logs for `migrate` or `collectstatic` errors and verify volume permissions. |

## 11. Deployment verification

```bash
python manage.py check --deploy
python manage.py makemigrations --check --dry-run
python manage.py test
curl -fsS https://mediconnect.example.com/health/
curl -fsS https://mediconnect.example.com/api/schema/ -o /dev/null
curl -fsS https://mediconnect.example.com/api/docs/ -o /dev/null
docker compose ps
docker compose exec web python manage.py showmigrations
docker compose exec web celery -A mediconnect inspect active
```

Confirm that `SEED_DEMO_DATA=false`, no synthetic accounts are present in non-demo environments, `SEED_DEMO_PASSWORD` is overridden whenever seeding is allowed, and all secrets come from the environment or a secret manager.
