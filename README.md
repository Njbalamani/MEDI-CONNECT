# MediConnect

MediConnect is a production-style Django demonstration platform for hospital appointments, clinic operations, electronic records, prescriptions, billing, notifications, audit logging, and a constrained general-information assistant. It ships with a premium server-rendered interface, a complete REST API, OpenAPI documentation, Docker deployment files, deterministic synthetic seed data, and a detailed operations guide.

**Author:** N J Bala Manikantan
**Repository:** `https://github.com/Njbalamani/MEDI-CONNECT`
**Deployable project directory:** [`Medi-Connect/`](Medi-Connect/)
**Detailed project README:** [`Medi-Connect/README.md`](Medi-Connect/README.md)

> MediConnect is intended for demonstration, evaluation, and local development with synthetic data only. It makes no HIPAA, GDPR, ABDM, PCI DSS, SOC 2, ISO 27001, or other regulatory compliance claim. Do not use it with real patient data without a formal security, legal, and compliance review.

---

## Contents

- [Executive summary](#executive-summary)
- [Repository structure](#repository-structure)
- [Feature highlights](#feature-highlights)
- [Role model](#role-model)
- [Technology stack](#technology-stack)
- [Architecture diagram](#architecture-diagram)
- [Data flow diagram](#data-flow-diagram)
- [Appointment lifecycle](#appointment-lifecycle)
- [Workflow and database tables](#workflow-and-database-tables)
- [API surface](#api-surface)
- [Documentation index](#documentation-index)
- [Installation](#installation)
- [Verification commands](#verification-commands)
- [Deployment checklist](#deployment-checklist)
- [Security and privacy notes](#security-and-privacy-notes)
- [AI safety disclaimer](#ai-safety-disclaimer)
- [Author and license](#author-and-license)

---

## Executive summary

MediConnect models the full operating loop of a multi-department clinic:

1. Administrators create departments, doctors, weekly schedules, and appointment horizons.
2. The scheduling service generates concrete appointment slots from those schedules.
3. Patients browse doctors, reserve slots, reschedule, and cancel appointments.
4. Doctors review assigned appointments, record consultations, and issue prescriptions.
5. Billing services create invoices, handle Razorpay test-mode payments, and produce receipts.
6. Notifications and Celery background tasks keep patients and clinicians informed.
7. Audit logging records sensitive actions for administrative review.
8. A deliberately constrained AI assistant answers general health questions and refuses personal diagnosis or medication instructions.

The implementation uses service-layer business rules, object-level authorization, deterministic scheduling, strict upload validation, and a clear separation between web views, REST endpoints, and domain services.

---

## Repository structure

```text
MEDI-CONNECT/
├── LICENSE                         Repository license with author attribution
├── README.md                       This repository-level professional overview
└── Medi-Connect/                   Deployable Django project root
    ├── .dockerignore               Docker build exclusions
    ├── .env.example                Complete environment variable template
    ├── .gitignore                  Python, Django, and local secret exclusions
    ├── Dockerfile                  Python 3.12 slim container image
    ├── LICENSE                     Project license with author attribution
    ├── README.md                   Full project-level documentation
    ├── docker-compose.yml          Web, PostgreSQL, Redis, Celery worker, and beat
    ├── entrypoint.sh               Container startup, migrate, collectstatic, optional seed, gunicorn
    ├── manage.py                   Django management entry point
    ├── requirements.txt            Pinned runtime dependencies
    ├── apps/
    │   ├── accounts/               Email-based custom user, registration, role fields
    │   ├── ai/                     Constrained assistant conversations
    │   ├── api/                    DRF viewsets, serializers, router, OpenAPI schema
    │   ├── appointments/           Booking, rescheduling, cancellation, slot services
    │   ├── audit/                  Structured audit log model and service
    │   ├── billing/                Invoices, payments, Razorpay test mode, receipts
    │   ├── doctors/                Departments, profiles, schedules, generated slots
    │   ├── notifications/          In-app notifications and Celery email tasks
    │   ├── patients/               Patient profiles and medical record metadata
    │   ├── prescriptions/          Prescriptions, items, and PDF output
    │   ├── core/                   Permissions, decorators, middleware, validators, helpers
    │   └── web/                    Server-rendered pages and HTML workflows
    ├── data/
    │   └── synthetic_patients.csv  Synthetic demo patient source data
    ├── docs/
    │   ├── ARCHITECTURE.md         Architecture, request flow, privacy boundaries
    │   ├── ER_DIAGRAM.md           Model reference and complete Mermaid ER diagram
    │   └── DEPLOYMENT.md           Production deployment and operations guide
    ├── mediconnect/
    │   ├── settings.py             Django, DRF, Celery, cache, email, and security settings
    │   ├── urls.py                 Root URLs including schema, Swagger, and ReDoc
    │   ├── celery.py               Celery application configuration
    │   ├── wsgi.py                 WSGI entry point
    │   └── asgi.py                 ASGI entry point
    ├── static/
    │   ├── css/app.css             Premium no-Bootstrap design system
    │   └── js/                     Booking, dashboard, and shared vanilla JavaScript
    └── templates/                  Base layout, dashboards, forms, records, billing, and AI pages
```

---

## Feature highlights

| Area | Included capability | Primary location |
| --- | --- | --- |
| Authentication | Email login, token auth, patient and doctor registration, role enforcement | `apps/accounts/`, `apps/api/views.py` |
| Role-based access | Patient, doctor, reception, staff, and admin boundaries | `apps/core/permissions.py`, `apps/core/decorators.py` |
| Scheduling | Weekly schedules, generated slots, conflict-safe booking, reschedule, cancel | `apps/appointments/`, `apps/doctors/` |
| Web interface | Premium dashboards, doctor cards, booking flow, records, billing, notifications | `templates/`, `static/css/app.css` |
| REST API | Viewsets, actions, serializers, search, ordering, pagination, token auth | `apps/api/` |
| API documentation | Swagger UI, ReDoc, raw OpenAPI schema | `/api/docs/`, `/api/redoc/`, `/api/schema/` |
| Records | Patient-owned document metadata, upload validation, doctor visibility rules | `apps/patients/`, `apps/core/validators.py` |
| Prescriptions | Consultation items, doctor-only creation, PDF generation | `apps/prescriptions/` |
| Billing | Invoice lifecycle, Razorpay test mode, payment verification, receipt PDF | `apps/billing/` |
| Notifications | In-app messages, mark-read workflows, Celery email delivery | `apps/notifications/` |
| Audit | Structured action logs with target model and target identifier | `apps/audit/` |
| AI assistant | General information only, refusal patterns, mandatory disclaimer | `apps/ai/` |
| Operations | Docker Compose, Celery beat, deployment guide, seed command, test suite | `docs/`, `entrypoint.sh`, `apps/core/tests.py` |

---

## Role model

| Role | Primary responsibilities | Boundaries |
| --- | --- | --- |
| Patient | Register, manage a profile, browse doctors, book, reschedule, cancel, view records, prescriptions, invoices, and notifications | Can only access records tied to their own patient profile. Cannot issue prescriptions or invoices. |
| Doctor | Maintain a personal profile and weekly schedule, view assigned appointments, issue prescriptions, review permitted records | Can only manage their own schedule and prescriptions. |
| Reception | View patient directory and appointment information for front-desk coordination | Read-oriented patient and appointment access. Cannot issue prescriptions. |
| Staff | Generic staff grouping for shared visibility rules | Not a substitute for admin permissions. |
| Admin | Manage departments, review reports and audit logs, access all domain records | Highest application role. `is_superuser` also enables Django admin. |
| Anonymous | Landing page, login, registration, health endpoint, API docs | No authenticated domain data access. |

---

## Technology stack

| Layer | Technology | Version or use |
| --- | --- | --- |
| Runtime | Python | 3.12 |
| Web framework | Django | 6.1 |
| REST API | Django REST Framework | 3.18.3 |
| API schema | drf-spectacular | 0.30.0 |
| Database | PostgreSQL 16 or SQLite | PostgreSQL for deployment; SQLite for local demo |
| PostgreSQL driver | psycopg2-binary | 2.9.13 |
| Async jobs | Celery | 5.7.0 |
| Broker, result backend, cache | Redis | Redis 7 |
| WSGI server | Gunicorn | 23.0.0 |
| PDF generation | reportlab | 4.5.1 |
| Field encryption helper | cryptography | 50.0.1 |
| Environment loading | python-dotenv | 1.2.4 |
| HTTP client for optional AI provider | requests | 2.34.2 |
| Payments | Razorpay | Optional dependency, test mode default |
| Front end | HTML, CSS, vanilla JavaScript | Server-rendered Django templates, Chart.js, GSAP |
| Containers | Docker and Docker Compose | Python slim image, PostgreSQL 16, Redis 7 |

---

## Architecture diagram

```mermaid
flowchart LR
    Browser[Browser or API client] --> Proxy[Reverse proxy and TLS]
    Proxy --> Gunicorn[Gunicorn WSGI]
    Gunicorn --> Django[Django application]
    Django --> Web[Server-rendered views]
    Django --> API[DRF REST API]
    Web --> Services[Domain service layer]
    API --> Services
    Services --> ORM[Django ORM]
    ORM --> DB[(PostgreSQL or SQLite)]
    Django --> Cache[(Redis cache)]
    Django --> Broker[(Redis broker)]
    Broker --> Worker[Celery worker]
    Broker --> Beat[Celery beat]
    Worker --> Services
    Django --> SMTP[SMTP or console email]
    Django --> Razorpay[Razorpay test or live API]
    Django --> AI[Optional AI provider]
```

---

## Data flow diagram

```mermaid
flowchart TD
    Actor[Patient, doctor, reception, or admin] --> Entry[HTML view or REST endpoint]
    Entry --> Auth[Authentication and role checks]
    Auth --> ObjectScope[Object-level ownership checks]
    ObjectScope --> Validation[Form or serializer validation]
    Validation --> Service[Domain service]
    Service --> DB[(Database)]
    Service --> Audit[Audit service]
    Audit --> DB
    Service --> Notify[Notification service]
    Notify --> Tasks[Celery email task]
    Tasks --> Mail[Email backend]
    Service --> PDF[Reportlab PDF]
    PDF --> Response[Download response]
    DB --> Response
    Response --> Actor
```

### Request-to-service flow

| Step | Component | Responsibility |
| --- | --- | --- |
| 1 | Web view or DRF endpoint | Accepts request, enforces authentication and role decorators or permissions |
| 2 | Form or serializer | Validates input shape, types, dates, identifiers, and upload constraints |
| 3 | View or viewset | Delegates business operations to a service function; never embeds scheduling rules |
| 4 | Domain service | Applies invariants such as slot availability, ownership, and status transitions |
| 5 | ORM models | Persists state with database constraints and unique indexes |
| 6 | Audit service | Writes structured records for sensitive actions |
| 7 | Notification service | Creates in-app notifications and queues email work through Celery |
| 8 | Response layer | Returns HTML, JSON, ICS, or PDF output to the caller |

---

## Appointment lifecycle

```mermaid
stateDiagram-v2
    state "No show" as NoShow
    [*] --> Requested: slot offered
    Requested --> Confirmed: book_appointment
    Confirmed --> Confirmed: reschedule_appointment
    Confirmed --> Completed: consultation completed
    Confirmed --> Cancelled: cancel_appointment
    Confirmed --> NoShow: no show recorded
    Cancelled --> Confirmed: new booking on another slot
    Completed --> [*]
    Cancelled --> [*]
    NoShow --> [*]
```

`book_appointment` creates appointments in `confirmed` status after validating role, profile, doctor, slot ownership, date, and availability. The `requested` state is part of the model contract and can support a future approval workflow.

---

## Workflow and database tables

| Workflow | Tables or models | Entry points | Outcome |
| --- | --- | --- | --- |
| Registration | `accounts_user`, `patients_patientprofile`, `doctors_doctorprofile` | Web registration, REST registration, service helpers | Role-specific user and profile with generated identifier |
| Schedule management | `doctors_doctorschedule` | `DoctorScheduleForm`, `DoctorViewSet.schedule` | Active weekday schedule windows with slot duration |
| Slot generation | `doctors_appointmentslot` | `generate_slots`, Celery beat, seed command | Slots derived from schedules for the configured horizon |
| Booking | `appointments_appointment`, `doctors_appointmentslot`, `notifications_notification`, `audit_auditlog` | `book_appointment`, web booking, `POST /api/appointments/` | Confirmed appointment, locked slot, notification, audit entry |
| Rescheduling | Same as booking | `reschedule_appointment`, REST action | Old slot released, new slot reserved, audit entry |
| Cancellation | Same as booking | `cancel_appointment`, REST action | Slot released and cancellation recorded |
| Reminders | `appointments_appointment`, `notifications_notification` | `send_appointment_reminders` Celery beat task | Idempotent reminders for appointments in the next 24 hours |
| Medical records | `patients_medicalrecord`, `audit_auditlog` | Web records page, `MedicalRecordViewSet` | Patient-owned document metadata and audit trail |
| Prescriptions | `prescriptions_prescription`, `prescriptions_prescriptionitem`, `audit_auditlog` | `create_prescription`, REST endpoint | Issued prescription with items, notification, audit entry |
| Billing | `billing_invoice`, `billing_payment`, `audit_auditlog` | `create_invoice_for_appointment`, Razorpay actions | Invoice, payment order, captured payment, receipt data |
| AI assistant | `ai_aiconversation` | `assistant_reply`, REST endpoint | Constrained general information with stored prompt and response |
| Reporting | Aggregates over appointments and payments | Admin dashboard, `GET /api/reports/overview/` | Counts, monthly appointment totals, captured revenue |

---

## API surface

All endpoints are prefixed with `/api/`. Authentication uses Django session authentication or DRF token authentication. Interactive documentation is available at `/api/docs/`.

| Method | Endpoint | Access | Description |
| --- | --- | --- | --- |
| POST | `/api/auth/login/` | Public | Exchange email and password for a DRF token |
| POST | `/api/auth/register/patient/` | Public | Register a patient account and profile |
| POST | `/api/auth/register/doctor/` | Public | Register a doctor account and profile |
| GET, PATCH | `/api/me/` | Authenticated | Read or update the current user and profile |
| POST | `/api/ai/assistant/` | Authenticated | Ask the constrained general-information assistant |
| GET | `/api/reports/overview/` | Admin | Counts and revenue summary |
| GET, POST | `/api/doctors/` | Authenticated | List doctors or create under admin control |
| GET | `/api/doctors/{id}/available-slots/` | Authenticated | List available slots in an optional date range |
| GET, POST | `/api/doctors/{id}/schedule/` | Authenticated; POST self or admin | Read or add a weekly schedule |
| GET | `/api/patients/` | Admin or reception | List patient profiles |
| GET, POST | `/api/appointments/` | Patient booking, scoped listing | Book or list visible appointments |
| POST | `/api/appointments/{id}/reschedule/` | Participant or admin | Move an appointment to another available slot |
| POST | `/api/appointments/{id}/cancel/` | Participant or admin | Cancel an appointment and release its slot |
| GET | `/api/appointments/{id}/calendar/` | Participant or admin | Download an ICS calendar event |
| GET, POST | `/api/medical-records/` | Owner, authorized doctor, or admin | List or create record metadata |
| GET, POST | `/api/prescriptions/` | Authenticated; POST doctor only | List visible prescriptions or issue one |
| GET | `/api/prescriptions/{id}/pdf/` | Visible recipient | Generate and download a prescription PDF |
| GET | `/api/invoices/` | Invoice owner or admin | List visible invoices |
| POST | `/api/invoices/{id}/pay/` | Invoice owner | Create a Razorpay or test payment order |
| POST | `/api/invoices/{id}/verify/` | Invoice owner | Verify payment and mark invoice paid |
| GET, PATCH | `/api/notifications/` | Authenticated | List or update own notifications |
| GET | `/api/audit-logs/` | Admin | Search and review audit entries |
| GET | `/api/schema/` | Public | Download raw OpenAPI schema |
| GET | `/api/docs/` | Public | Swagger UI |
| GET | `/api/redoc/` | Public | ReDoc UI |

---

## Documentation index

| Document | Purpose |
| --- | --- |
| [`Medi-Connect/README.md`](Medi-Connect/README.md) | Full module list, project tree, API table, environment table, installation, tests, and safety notes |
| [`Medi-Connect/docs/ARCHITECTURE.md`](Medi-Connect/docs/ARCHITECTURE.md) | Architecture, request flow, scheduling algorithm, privacy boundaries, Celery, topology, failure handling |
| [`Medi-Connect/docs/ER_DIAGRAM.md`](Medi-Connect/docs/ER_DIAGRAM.md) | Model reference, relationships, and complete Mermaid entity relationship diagram |
| [`Medi-Connect/docs/DEPLOYMENT.md`](Medi-Connect/docs/DEPLOYMENT.md) | PostgreSQL, Redis, environment, Docker, Gunicorn, HTTPS, Celery, backups, monitoring, troubleshooting |

---

## Installation

### Prerequisites

- Python 3.12
- PostgreSQL 16 or SQLite for local development
- Redis 7 for Celery and cache in deployed environments
- Docker and Docker Compose for container deployment
- Git

### Windows PowerShell

```powershell
git clone https://github.com/Njbalamani/MEDI-CONNECT.git
cd MEDI-CONNECT\Medi-Connect
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
copy .env.example .env
python manage.py migrate
python manage.py seed_synthetic_data
python manage.py runserver
```

Leave `DATABASE_URL` empty in `.env` for local SQLite, or set a full `postgresql://` URL for PostgreSQL.

Optional live payment SDK:

```powershell
python -m pip install "razorpay>=2.0.0"
```

### Linux or macOS

```bash
git clone https://github.com/Njbalamani/MEDI-CONNECT.git
cd MEDI-CONNECT/Medi-Connect
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py seed_synthetic_data
python manage.py runserver
```

For PostgreSQL and Redis, start both services and set `DATABASE_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, and `CACHE_URL` in `.env`.

Optional live payment SDK:

```bash
python -m pip install "razorpay>=2.0.0"
```

### Docker Compose

```bash
git clone https://github.com/Njbalamani/MEDI-CONNECT.git
cd MEDI-CONNECT/Medi-Connect
cp .env.example .env
docker compose up --build -d
docker compose ps
docker compose logs -f web celery_worker celery_beat
```

Set `SEED_DEMO_DATA=true` before the first Docker startup if you want the synthetic dataset created automatically. Keep it `false` for any non-demo environment.

Create an administrator manually when seeding is disabled:

```bash
docker compose exec web python manage.py createsuperuser
```

Stop containers while keeping database volumes:

```bash
docker compose down
```

Remove containers and volumes only when intentionally discarding all data:

```bash
docker compose down -v
```

### Environment variables

| Variable | Purpose | Example |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | Django signing key; required when `DEBUG=false` | Long random value |
| `DEBUG` | Development mode toggle | `false` |
| `ALLOWED_HOSTS` | Comma-separated allowed hosts | `localhost,127.0.0.1` |
| `DATABASE_URL` | Primary database connection | `postgresql://user:pass@db:5432/mediconnect` |
| `CELERY_BROKER_URL` | Celery broker | `redis://redis:6379/0` |
| `CELERY_RESULT_BACKEND` | Celery result storage | `redis://redis:6379/1` |
| `CACHE_URL` | Django cache backend | `redis://redis:6379/2` |
| `MEDICONNECT_ENCRYPTION_KEY` | Sensitive value encryption helper | Long random passphrase |
| `RAZORPAY_KEY_ID` | Razorpay test key identifier | `rzp_test_...` |
| `RAZORPAY_KEY_SECRET` | Razorpay test key secret | Secret value |
| `RAZORPAY_TEST_MODE` | Keeps payment fallback deterministic | `true` |
| `AI_API_KEY` | Optional external AI provider key | Empty for local fallback |
| `SEED_DEMO_DATA` | Enables automatic container seeding | `false` |
| `SEED_DEMO_PASSWORD` | Password applied to synthetic demo accounts | Override in shared environments |

The complete template is [`Medi-Connect/.env.example`](Medi-Connect/.env.example). Never commit a populated `.env` file.

---

## Verification commands

Run these from `Medi-Connect/`:

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
python manage.py collectstatic --noinput
python manage.py spectacular --validate --fail-on-warn
```

After starting the server, verify:

```text
http://127.0.0.1:8000/health/
http://127.0.0.1:8000/api/schema/
http://127.0.0.1:8000/api/docs/
http://127.0.0.1:8000/api/redoc/
```

---

## Deployment checklist

1. Copy `.env.example` to `.env` and replace every placeholder.
2. Set `DEBUG=false`, `ALLOWED_HOSTS`, and a strong `DJANGO_SECRET_KEY`.
3. Use PostgreSQL, Redis, and a reverse proxy that terminates TLS.
4. Run `collectstatic` and serve `staticfiles/` through the proxy or CDN.
5. Run migrations before starting web and Celery processes.
6. Keep `SEED_DEMO_DATA=false` and remove synthetic accounts in non-demo environments.
7. Set secure cookie, HSTS, CSRF origin, and SSL redirect values for your domain.
8. Run the verification command set before exposing the service.
9. Configure backups for PostgreSQL and media storage.
10. Monitor logs, Celery workers, queue depth, failed tasks, and HTTP error rates.

The full production guide is [`Medi-Connect/docs/DEPLOYMENT.md`](Medi-Connect/docs/DEPLOYMENT.md).

---

## Security and privacy notes

MediConnect includes role checks, object-level scoping, CSRF protection, secure cookie flags when `DEBUG=false`, security headers, extension/size/content-signature upload validation, password validators, throttling, audit logging, and an encryption helper for sensitive values. These controls are demonstration-grade building blocks, not a complete privacy program.

Use only synthetic data with this repository. Keep `.env` out of source control. Rotate any key that has been exposed. Avoid logging patient identifiers or request bodies. Restrict access to media, audit logs, and backups. Use HTTPS in every deployed environment. Treat Razorpay and AI provider keys as secrets.

**No compliance claim:** MediConnect makes no claim of HIPAA, GDPR, ABDM, PCI DSS, SOC 2, ISO 27001, or any other legal, regulatory, contractual, or certification compliance. Do not use this project with real patient data without a formal compliance assessment, legal review, security architecture review, penetration testing, documented policies, staff training, and appropriate contractual safeguards.

---

## AI safety disclaimer

The AI assistant is for general information only. It does not diagnose conditions, prescribe medicines, recommend medication dosages for a specific person, or replace advice from a qualified clinician. It includes refusal patterns for personal medical requests and emergency terms, and every response carries a disclaimer. If symptoms are severe, worsening, or persistent, contact a qualified clinician or local emergency service immediately.

---

## Author and license

**Author:** N J Bala Manikantan
**License:** MIT License. See [`LICENSE`](LICENSE) and [`Medi-Connect/LICENSE`](Medi-Connect/LICENSE) for the full text.
