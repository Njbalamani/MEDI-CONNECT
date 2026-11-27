# MediConnect

MediConnect is a Django-based hospital appointment and clinic operations demo. It combines a server-rendered web interface, a REST API, PostgreSQL or SQLite persistence, Redis-backed Celery jobs, role-based access control, audit logging, PDF generation, and a deliberately constrained AI assistant.

This repository is intended for demonstration, evaluation, and local development with synthetic data only.

**Author:** N J Bala Manikantan

## Project objective

MediConnect models the core workflow of a multi-department clinic:

1. Departments publish doctor profiles and weekly schedules.
2. Available appointment slots are generated from those schedules.
3. Patients book, reschedule, or cancel appointments.
4. Doctors and staff record consultations, prescriptions, invoices, and payments.
5. Notifications and reminders keep patients and clinicians informed.
6. Audit logs record sensitive actions for review.
7. An AI assistant provides general health information with explicit safety guardrails.

The implementation emphasizes service-layer business rules, object-level authorization, deterministic scheduling, and a clear separation between web views, REST endpoints, and domain operations.

## Role model

| Role | Primary responsibilities | Boundaries |
| --- | --- | --- |
| Patient | Register, manage a personal profile, browse doctors and slots, book or reschedule appointments, view prescriptions, medical records, invoices, and notifications | Can only access records tied to their own patient profile. Cannot create prescriptions or invoices. |
| Doctor | Maintain a personal profile and weekly schedule, view assigned appointments, issue prescriptions, review records | Can only manage their own schedule and prescriptions. Can view records for patients they are assigned to. |
| Reception | View patient directory and appointment information, support front-desk coordination | Read-oriented access to patient and appointment data. Cannot issue prescriptions. |
| Admin | Manage departments and schedules, review reports and audit logs, create invoices, access all domain records | Highest application role. `is_superuser` also enables Django admin. |
| Staff | Generic staff grouping used by decorators and shared views | Treated as staff for visibility checks but is not a substitute for admin role permissions. |
| Anonymous | Landing page, login, patient registration, doctor registration, health endpoint | No authenticated domain data access. |

Roles are defined in `apps/core/permissions.py` and stored on `accounts.User`. API permissions are implemented in `apps/api/views.py`; web decorators are implemented in `apps/core/decorators.py`.

## Module list

| App | Purpose | Key components |
| --- | --- | --- |
| `apps.accounts` | Custom email-based user model, manager, forms, and account services | `User`, `UserManager`, `create_user_account` |
| `apps.patients` | Patient profiles and medical records | `PatientProfile`, `MedicalRecord`, `register_patient` |
| `apps.doctors` | Departments, doctor profiles, weekly schedules, generated slots | `Department`, `DoctorProfile`, `DoctorSchedule`, `AppointmentSlot` |
| `apps.appointments` | Appointment lifecycle and scheduling services | `Appointment`, `generate_slots`, `book_appointment`, `reschedule_appointment`, `cancel_appointment` |
| `apps.prescriptions` | Consultation summaries and medicine items | `Prescription`, `PrescriptionItem`, `create_prescription`, PDF generation |
| `apps.billing` | Invoices, payments, Razorpay integration, receipts | `Invoice`, `Payment`, `create_invoice_for_appointment` |
| `apps.notifications` | In-app notifications and email delivery tasks | `Notification`, `create_notification`, Celery email task |
| `apps.audit` | Structured audit log model and service | `AuditLog`, `log_action` |
| `apps.ai` | Constrained general-information assistant | `AIConversation`, `assistant_reply` |
| `apps.api` | DRF viewsets, serializers, router, pagination, OpenAPI schema | All REST endpoints under `/api/` |
| `apps.web` | Server-rendered pages and HTML workflows | Dashboards, booking, records, billing, assistant, notifications |
| `apps.core` | Cross-cutting helpers | Permissions, decorators, middleware, audit helpers, crypto helpers, PDF helper, calendar export |
| `mediconnect` | Django project configuration | `settings.py`, `urls.py`, `celery.py`, `wsgi.py`, `asgi.py` |

## Technology stack

| Layer | Technology | Version or use |
| --- | --- | --- |
| Runtime | Python | 3.12 |
| Web framework | Django | 6.1 |
| REST API | Django REST Framework | 3.18.3 |
| API schema | drf-spectacular | 0.30.0 |
| Database | PostgreSQL 16 or SQLite | Production uses PostgreSQL; local demo can use SQLite |
| PostgreSQL driver | psycopg2-binary | 2.9.13 |
| Async jobs | Celery | 5.7.0 |
| Broker, result backend, cache | Redis | Redis 7; `redis` Python client 6.4.0 |
| WSGI server | Gunicorn | 23.0.0 |
| PDF generation | reportlab | 4.5.1 |
| Field encryption helper | cryptography | 50.0.1 |
| Environment loading | python-dotenv | 1.2.4 |
| HTTP client for optional AI provider | requests | 2.34.2 |
| Payments | Razorpay SDK | Optional dependency, test mode default |
| Front end | HTML, CSS, vanilla JavaScript | Server-rendered Django templates |
| Containers | Docker and Docker Compose | Python 3.12 slim image, PostgreSQL 16, Redis 7 |

## Full project tree

```text
MediConnect/
├── .dockerignore
├── .env.example
├── .gitignore
├── Dockerfile
├── LICENSE
├── README.md
├── docker-compose.yml
├── entrypoint.sh
├── manage.py
├── requirements.txt
├── db.sqlite3
├── apps/
│   ├── accounts/
│   │   ├── __init__.py
│   │   ├── admin.py
│   │   ├── apps.py
│   │   ├── forms.py
│   │   ├── managers.py
│   │   ├── models.py
│   │   ├── services.py
│   │   ├── tests.py
│   │   ├── views.py
│   │   └── migrations/
│   │       ├── __init__.py
│   │       └── 0001_initial.py
│   ├── ai/
│   │   ├── __init__.py
│   │   ├── admin.py
│   │   ├── apps.py
│   │   ├── models.py
│   │   ├── services.py
│   │   ├── tests.py
│   │   ├── views.py
│   │   └── migrations/
│   │       ├── __init__.py
│   │       └── 0001_initial.py
│   ├── api/
│   │   ├── __init__.py
│   │   ├── admin.py
│   │   ├── apps.py
│   │   ├── models.py
│   │   ├── pagination.py
│   │   ├── serializers.py
│   │   ├── tests.py
│   │   ├── urls.py
│   │   └── views.py
│   ├── appointments/
│   │   ├── __init__.py
│   │   ├── admin.py
│   │   ├── apps.py
│   │   ├── models.py
│   │   ├── services.py
│   │   ├── tasks.py
│   │   ├── tests.py
│   │   ├── views.py
│   │   └── migrations/
│   │       ├── __init__.py
│   │       └── 0001_initial.py
│   ├── audit/
│   │   ├── __init__.py
│   │   ├── admin.py
│   │   ├── apps.py
│   │   ├── models.py
│   │   ├── services.py
│   │   ├── tests.py
│   │   ├── views.py
│   │   └── migrations/
│   │       ├── __init__.py
│   │       └── 0001_initial.py
│   ├── billing/
│   │   ├── __init__.py
│   │   ├── admin.py
│   │   ├── apps.py
│   │   ├── models.py
│   │   ├── services.py
│   │   ├── tests.py
│   │   ├── views.py
│   │   └── migrations/
│   │       ├── __init__.py
│   │       └── 0001_initial.py
│   ├── core/
│   │   ├── __init__.py
│   │   ├── admin.py
│   │   ├── apps.py
│   │   ├── audit.py
│   │   ├── calendar_utils.py
│   │   ├── context.py
│   │   ├── crypto.py
│   │   ├── decorators.py
│   │   ├── middleware.py
│   │   ├── models.py
│   │   ├── pdf.py
│   │   ├── permissions.py
│   │   ├── tests.py
│   │   ├── validators.py
│   │   ├── views.py
│   │   ├── migrations/
│   │   │   └── __init__.py
│   │   └── management/
│   │       ├── __init__.py
│   │       └── commands/
│   │           ├── __init__.py
│   │           └── seed_synthetic_data.py
│   ├── doctors/
│   │   ├── __init__.py
│   │   ├── admin.py
│   │   ├── apps.py
│   │   ├── models.py
│   │   ├── services.py
│   │   ├── tests.py
│   │   ├── views.py
│   │   └── migrations/
│   │       ├── __init__.py
│   │       └── 0001_initial.py
│   ├── notifications/
│   │   ├── __init__.py
│   │   ├── admin.py
│   │   ├── apps.py
│   │   ├── models.py
│   │   ├── services.py
│   │   ├── tasks.py
│   │   ├── tests.py
│   │   ├── views.py
│   │   └── migrations/
│   │       ├── __init__.py
│   │       └── 0001_initial.py
│   ├── patients/
│   │   ├── __init__.py
│   │   ├── admin.py
│   │   ├── apps.py
│   │   ├── models.py
│   │   ├── services.py
│   │   ├── tests.py
│   │   ├── views.py
│   │   └── migrations/
│   │       ├── __init__.py
│   │       └── 0001_initial.py
│   ├── prescriptions/
│   │   ├── __init__.py
│   │   ├── admin.py
│   │   ├── apps.py
│   │   ├── models.py
│   │   ├── services.py
│   │   ├── tests.py
│   │   ├── views.py
│   │   └── migrations/
│   │       ├── __init__.py
│   │       └── 0001_initial.py
│   └── web/
│       ├── __init__.py
│       ├── admin.py
│       ├── apps.py
│       ├── models.py
│       ├── tests.py
│       ├── urls.py
│       ├── views.py
│       └── migrations/
│           └── __init__.py
├── data/
│   └── synthetic_patients.csv
├── docs/
│   ├── ARCHITECTURE.md
│   ├── DEPLOYMENT.md
│   └── ER_DIAGRAM.md
├── mediconnect/
│   ├── __init__.py
│   ├── asgi.py
│   ├── celery.py
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
├── static/
│   ├── css/
│   │   └── app.css
│   └── js/
│       ├── app.js
│       └── booking.js
└── templates/
    ├── base.html
    ├── landing.html
    ├── accounts/
    │   ├── login.html
    │   ├── register_doctor.html
    │   └── register_patient.html
    ├── ai/
    │   └── assistant.html
    ├── appointments/
    │   ├── book.html
    │   ├── detail.html
    │   └── list.html
    ├── billing/
    │   ├── invoice.html
    │   └── invoices.html
    ├── doctors/
    │   ├── dashboard.html
    │   ├── detail.html
    │   ├── list.html
    │   └── schedule.html
    ├── notifications/
    │   └── list.html
    ├── patients/
    │   ├── dashboard.html
    │   └── records.html
    ├── prescriptions/
    │   ├── detail.html
    │   └── list.html
    └── web/
        ├── admin.html
        └── dashboard.html
```

`db.sqlite3` is a local development artifact. Container deployments use PostgreSQL through `DATABASE_URL`.

## Architecture diagram

```mermaid
flowchart LR
    Browser[Browser or API client] --> Proxy[Reverse proxy and TLS]
    Proxy --> Gunicorn[Gunicorn WSGI]
    Gunicorn --> Django[Django application]
    Django --> ORM[Django ORM and service layer]
    ORM --> DB[(PostgreSQL or SQLite)]
    Django --> Cache[(Redis cache)]
    Django --> Broker[(Redis broker)]
    Broker --> Worker[Celery worker]
    Broker --> Beat[Celery beat]
    Worker --> ORM
    Django --> SMTP[SMTP or console email]
    Django --> Razorpay[Razorpay test or live API]
    Django --> AI[Optional AI provider]
```

## Data flow diagram

```mermaid
flowchart TD
    Actor[Patient, doctor, or staff] --> Entry[HTML view or REST endpoint]
    Entry --> Auth[Authentication and role checks]
    Auth --> Serializer[Form or serializer validation]
    Serializer --> Service[Domain service]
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

`book_appointment` creates appointments directly in `confirmed` status after validating role, profile, doctor, slot ownership, date, and availability. The `requested` state is part of the model contract and can be used by future approval workflows.

## Entity relationship diagram

```mermaid
erDiagram
    USER ||--o| PATIENT_PROFILE : has
    USER ||--o| DOCTOR_PROFILE : has
    USER ||--o{ NOTIFICATION : receives
    USER ||--o{ AUDIT_LOG : acts
    USER ||--o{ AI_CONVERSATION : records
    USER ||--o{ DEPARTMENT : heads
    DEPARTMENT ||--o{ DOCTOR_PROFILE : groups
    DOCTOR_PROFILE ||--o{ DOCTOR_SCHEDULE : defines
    DOCTOR_PROFILE ||--o{ APPOINTMENT_SLOT : owns
    DOCTOR_PROFILE ||--o{ APPOINTMENT : accepts
    PATIENT_PROFILE ||--o{ APPOINTMENT : books
    APPOINTMENT_SLOT ||--|| APPOINTMENT : reserves
    PATIENT_PROFILE ||--o{ MEDICAL_RECORD : owns
    DOCTOR_PROFILE ||--o{ MEDICAL_RECORD : documents
    APPOINTMENT ||--o{ PRESCRIPTION : may_have
    PATIENT_PROFILE ||--o{ PRESCRIPTION : receives
    DOCTOR_PROFILE ||--o{ PRESCRIPTION : issues
    PRESCRIPTION ||--o{ PRESCRIPTION_ITEM : contains
    PATIENT_PROFILE ||--o{ INVOICE : billed
    APPOINTMENT ||--o{ INVOICE : may_have
    INVOICE ||--o{ PAYMENT : settled_by
    PATIENT_PROFILE ||--o{ AUDIT_LOG : concerns

    USER {
        bigint id PK
        string email UK
        string role
        string phone
        date date_of_birth
        text address
        boolean is_verified
    }
    PATIENT_PROFILE {
        bigint id PK
        bigint user_id FK
        string patient_id UK
        string blood_group
        datetime created_at
    }
    DOCTOR_PROFILE {
        bigint id PK
        bigint user_id FK
        bigint department_id FK
        string doctor_id UK
        string license_number UK
        decimal consultation_fee
    }
    DEPARTMENT {
        bigint id PK
        string name UK
        string code UK
        bigint head_id FK
    }
    DOCTOR_SCHEDULE {
        bigint id PK
        bigint doctor_id FK
        smallint weekday
        time start_time
        time end_time
        smallint slot_duration_minutes
    }
    APPOINTMENT_SLOT {
        bigint id PK
        bigint doctor_id FK
        date date
        time start_time
        time end_time
        boolean is_available
    }
    APPOINTMENT {
        bigint id PK
        bigint patient_id FK
        bigint doctor_id FK
        bigint slot_id FK
        string status
        text reason
    }
    MEDICAL_RECORD {
        bigint id PK
        bigint patient_id FK
        bigint doctor_id FK
        string title
        date record_date
    }
    PRESCRIPTION {
        bigint id PK
        bigint appointment_id FK
        bigint patient_id FK
        bigint doctor_id FK
        datetime issued_at
    }
    PRESCRIPTION_ITEM {
        bigint id PK
        bigint prescription_id FK
        string medicine_name
        string dosage
    }
    INVOICE {
        bigint id PK
        string invoice_number UK
        bigint patient_id FK
        bigint appointment_id FK
        decimal total_amount
        string status
    }
    PAYMENT {
        bigint id PK
        bigint invoice_id FK
        string razorpay_order_id
        decimal amount
        string status
    }
    NOTIFICATION {
        bigint id PK
        bigint recipient_id FK
        string title
        string category
        boolean is_read
    }
    AUDIT_LOG {
        bigint id PK
        bigint actor_id FK
        string action
        bigint patient_id FK
        json metadata
    }
    AI_CONVERSATION {
        bigint id PK
        bigint user_id FK
        string role
        text message
    }
```

See `docs/ER_DIAGRAM.md` for the complete field-level reference.

## Workflow and database tables

| Workflow | Tables or models | Entry points | Outcome |
| --- | --- | --- | --- |
| Registration | `accounts_user`, `patients_patientprofile`, `doctors_doctorprofile` | `register_patient`, `register_doctor`, web registration, REST registration | Role-specific user and profile with generated human-readable identifier |
| Schedule management | `doctors_doctorschedule` | `DoctorScheduleForm`, `DoctorViewSet.schedule` | Active weekday schedule windows with slot duration |
| Slot generation | `doctors_appointment_slot` | `generate_slots`, `generate_upcoming_slots`, seed command | Slots derived from schedules for the configured horizon |
| Booking | `appointments_appointment`, `doctors_appointment_slot`, `notifications_notification`, `audit_auditlog` | `book_appointment`, web booking, `POST /api/appointments/` | Confirmed appointment, locked slot, notifications, audit entry |
| Rescheduling | same as booking | `reschedule_appointment`, `POST /api/appointments/{id}/reschedule/` | Old slot released, new slot reserved, audit entry |
| Cancellation | same as booking | `cancel_appointment`, `POST /api/appointments/{id}/cancel/` | Slot released and cancellation recorded |
| Reminders | `appointments_appointment`, `notifications_notification` | `send_appointment_reminders` Celery beat task | Idempotent reminders for appointments in the next 24 hours |
| Medical records | `patients_medicalrecord`, `audit_auditlog` | `MedicalRecordViewSet`, web records page | Patient-owned document metadata and audit trail |
| Prescriptions | `prescriptions_prescription`, `prescriptions_prescriptionitem`, `audit_auditlog` | `create_prescription`, `POST /api/prescriptions/` | Issued prescription with items, notification, audit entry |
| Billing | `billing_invoice`, `billing_payment`, `audit_auditlog` | `create_invoice_for_appointment`, `create_razorpay_order`, `verify_razorpay_payment` | Invoice, optional payment order, captured payment, receipt data |
| AI assistant | `ai_aiconversation` | `assistant_reply`, `POST /api/ai/assistant/` | Constrained general information with stored prompt and response |
| Reporting | Aggregates over appointments and payments | `GET /api/reports/overview/`, admin dashboard | Counts, monthly appointment totals, captured revenue |

## API surface

All endpoints are prefixed with `/api/`. Authentication uses Django session authentication or DRF token authentication. Most list endpoints support `search` and `ordering` query parameters where declared on the viewset.

| Method | Endpoint | Access | Description |
| --- | --- | --- | --- |
| POST | `/auth/login/` | Public | Exchange email and password for a DRF token |
| POST | `/auth/register/patient/` | Public | Register a patient account and profile |
| POST | `/auth/register/doctor/` | Public | Register a doctor account and profile |
| GET | `/me/` | Authenticated | Return current user plus patient or doctor profile |
| PATCH | `/me/` | Authenticated | Update allowed current-user fields |
| POST | `/ai/assistant/` | Authenticated | Ask the constrained general-information assistant |
| GET | `/reports/overview/` | Admin | Counts and revenue summary |
| GET, POST | `/departments/` | Authenticated; POST admin only | List or create departments |
| GET | `/doctors/` | Authenticated | List doctor profiles |
| GET | `/doctors/{id}/available-slots/` | Authenticated | List available slots in an optional date range |
| GET, POST | `/doctors/{id}/schedule/` | GET authenticated; POST self or admin | Read or add a weekly schedule |
| GET | `/patients/` | Admin or reception | List patient profiles |
| GET | `/patients/me/` | Patient | Read own patient profile |
| GET, POST | `/appointments/` | POST patient only | List visible appointments or book a slot |
| POST | `/appointments/{id}/reschedule/` | Participant or admin | Move an appointment to another available slot |
| POST | `/appointments/{id}/cancel/` | Participant or admin | Cancel an appointment and release its slot |
| GET | `/appointments/{id}/calendar/` | Participant or admin | Download an ICS calendar event |
| GET, POST | `/medical-records/` | Owner, authorized doctor, or admin | List or create medical record metadata |
| GET, POST | `/prescriptions/` | Authenticated; POST doctor only | List visible prescriptions or issue one |
| GET | `/prescriptions/{id}/pdf/` | Visible recipient | Generate and download a prescription PDF |
| GET | `/invoices/` | Invoice owner or admin | List visible invoices |
| POST | `/invoices/{id}/pay/` | Invoice owner | Create a Razorpay or test payment order |
| POST | `/invoices/{id}/verify/` | Invoice owner | Verify payment and mark invoice paid |
| GET | `/payments/` | Invoice owner or admin | List visible payments |
| GET, PATCH | `/notifications/` | Authenticated | List or update own notifications |
| POST | `/notifications/{id}/mark-read/` | Authenticated | Mark one notification read |
| POST | `/notifications/mark-all-read/` | Authenticated | Mark all own notifications read |
| GET | `/audit-logs/` | Admin | Search and review audit entries |

The schema is generated by drf-spectacular from serializers and viewsets. Browse it at `/api/docs/` (Swagger UI), `/api/redoc/` (ReDoc), or download the raw OpenAPI document from `/api/schema/`.

## Environment variables

Copy `.env.example` to `.env` and replace placeholders. Never commit a populated `.env` file.

| Variable | Purpose | Example or default |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | Django cryptographic signing key | Long random string |
| `DEBUG` | Enables debug mode and development defaults | `false` in deployment |
| `ALLOWED_HOSTS` | Comma-separated allowed Host headers | `localhost,127.0.0.1` |
| `TIME_ZONE` | Django timezone | `UTC` |
| `DJANGO_SETTINGS_MODULE` | Settings module used by management commands and Celery | `mediconnect.settings` |
| `DATABASE_URL` | Database connection URL; empty means local SQLite | `postgresql://USER:PASSWORD@HOST:5432/DBNAME` |
| `POSTGRES_DB` | Database name created by the Compose `db` service | `mediconnect` |
| `POSTGRES_USER` | Database user created by the Compose `db` service | `mediconnect` |
| `POSTGRES_PASSWORD` | Database password for Compose | Strong random value |
| `CELERY_BROKER_URL` | Redis broker URL | `redis://redis:6379/0` |
| `CELERY_RESULT_BACKEND` | Redis result backend URL | `redis://redis:6379/1` |
| `CELERY_TASK_ALWAYS_EAGER` | Run tasks inline instead of using the broker | `false` in deployment |
| `CACHE_URL` | Redis cache URL; empty uses local memory cache | `redis://redis:6379/2` |
| `RATE_LIMIT_USER` | DRF user throttle rate | `1000/hour` |
| `RATE_LIMIT_AUTH` | DRF authentication throttle rate | `20/minute` |
| `EMAIL_BACKEND` | Django email backend | Console for local demo, SMTP in deployment |
| `EMAIL_HOST` | SMTP host | Provider-specific |
| `EMAIL_PORT` | SMTP port | `587` |
| `EMAIL_HOST_USER` | SMTP username | Provider-specific |
| `EMAIL_HOST_PASSWORD` | SMTP password | Secret value |
| `EMAIL_USE_TLS` | Use STARTTLS for SMTP | `true` |
| `DEFAULT_FROM_EMAIL` | Default sender address | `MediConnect <no-reply@example.com>` |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated trusted origins for CSRF | `https://app.example.com` |
| `SECURE_SSL_REDIRECT` | Redirect HTTP to HTTPS at Django layer | `true` behind TLS termination |
| `SECURE_HSTS_SECONDS` | HSTS max age | `31536000` |
| `FILE_UPLOAD_MAX_MEMORY_SIZE` | In-memory upload threshold | `5242880` |
| `DATA_UPLOAD_MAX_MEMORY_SIZE` | Maximum request data size | `10485760` |
| `PLATFORM_NAME` | Display name in templates and ICS files | `MediConnect` |
| `HOSPITAL_NAME` | Display name in PDFs and headers | `MediConnect General Hospital` |
| `MEDICONNECT_ENCRYPTION_KEY` | Passphrase for the Fernet-style helper in `apps/core/crypto.py` | Long random value |
| `APPOINTMENT_HORIZON_DAYS` | Number of days of slots to generate | `30` |
| `SLOT_BUFFER_MINUTES` | Reserved configuration for future buffer support | `0` |
| `RAZORPAY_KEY_ID` | Razorpay key identifier | `rzp_test_replace_with_test_key_id` |
| `RAZORPAY_KEY_SECRET` | Razorpay key secret | Placeholder only |
| `RAZORPAY_TEST_MODE` | Keeps payment flows in test mode | `true` |
| `AI_API_KEY` | Optional external AI provider key | Empty by default |
| `AI_PROVIDER_URL` | Optional external AI provider endpoint | OpenAI-compatible chat endpoint |
| `SEED_DEMO_DATA` | Run the synthetic seed command during container startup | `false` |
| `WEB_CONCURRENCY` | Gunicorn worker count | `3` |
| `WEB_TIMEOUT` | Gunicorn worker timeout in seconds | `120` |

## Installation

### Windows PowerShell

```powershell
git clone https://github.com/Njbalamani/MEDI-CONNECT.git
cd MEDI-CONNECT\Medi-Connect
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
copy .env.example .env
```

Set `DATABASE_URL=sqlite:///db.sqlite3` or leave it empty in `.env` for local SQLite. For PostgreSQL, use a full `postgresql://` URL.

```powershell
python manage.py migrate
python manage.py seed_synthetic_data
python manage.py runserver
```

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

For PostgreSQL, start PostgreSQL and Redis first, then set `DATABASE_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, and `CACHE_URL` in `.env`.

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

Set `SEED_DEMO_DATA=true` in `.env` before the first `docker compose up` if you want the synthetic dataset created automatically. Keep it `false` for any non-demo environment.

Create an administrator manually when seeding is disabled:

```bash
docker compose exec web python manage.py createsuperuser
```

Stop and remove containers while keeping database volumes:

```bash
docker compose down
```

Remove containers and volumes only when you intentionally want to discard all data:

```bash
docker compose down -v
```

## Test commands

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
python manage.py seed_synthetic_data --reset
```

Docker equivalents:

```bash
docker compose exec web python manage.py check
docker compose exec web python manage.py test
```

`--reset` deletes all existing domain data before recreating the demo dataset. Use it only in disposable development or demonstration databases.

The health endpoint is available at `/health/` and reports database connectivity.

## Deployment checklist

1. Set `DEBUG=false` and provide a long random `DJANGO_SECRET_KEY`.
2. Configure `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` with exact domains.
3. Set `DATABASE_URL` to PostgreSQL with SSL mode where supported.
4. Run `python manage.py migrate --noinput` as a release step.
5. Run `python manage.py collectstatic --noinput` and serve static files from `staticfiles/` or object storage.
6. Keep `SEED_DEMO_DATA=false` in every non-demo environment.
7. Configure SMTP credentials and set an appropriate `DEFAULT_FROM_EMAIL`.
8. Start at least one Celery worker and one Celery beat process.
9. Verify Redis connectivity for broker, result backend, and cache URLs.
10. Terminate TLS at a reverse proxy and enable HSTS after validating HTTPS.
11. Set `SECURE_SSL_REDIRECT=true` only when TLS termination is correctly configured.
12. Set `RAZORPAY_TEST_MODE=true` until live payments are explicitly approved and tested.
13. Install the optional Razorpay SDK only if live payment processing is enabled.
14. Configure `MEDICONNECT_ENCRYPTION_KEY` from a secret manager and keep it stable across restarts.
15. Configure backups for PostgreSQL, `media/`, and audit logs.
16. Verify `/health/` from the load balancer.
17. Centralize Gunicorn, Celery, and Django logs with request IDs.
18. Run `python manage.py check`, migration checks, and the full test suite before release.
19. Confirm role permissions with a non-admin test account.
20. Document a rollback procedure based on a database snapshot taken immediately before release.

## Security and privacy notes

MediConnect includes role checks, object-level scoping, CSRF protection, secure cookie flags when `DEBUG` is false, security headers, extension/size/content-signature upload validation, password validators, throttling, audit logging, and an encryption helper for sensitive values.
 These controls are demonstration-grade building blocks, not a complete privacy program.

**No compliance claim:** MediConnect makes no claim of HIPAA, GDPR, ABDM, PCI DSS, SOC 2, ISO 27001, or any other legal, regulatory, contractual, or certification compliance. Do not use this project with real patient data without a formal compliance assessment, legal review, security architecture review, penetration testing, documented policies, staff training, and appropriate contractual safeguards.

Use only synthetic data in this repository. Keep `.env` out of source control. Rotate any key that has been exposed. Avoid logging patient identifiers or request bodies. Restrict access to `media/`, audit logs, and backups. Use HTTPS in every deployed environment. Treat Razorpay keys and AI provider keys as secrets. The bundled AI provider integration is optional and should be reviewed before sending any text externally.

## AI safety disclaimer

The AI assistant is for general information only. It does not diagnose conditions, prescribe medicines, recommend medication dosages for a specific person, or replace advice from a qualified clinician. It includes refusal patterns for personal medical requests and emergency terms, and every response carries a disclaimer. If symptoms are severe, worsening, or persistent, contact a qualified clinician or local emergency service immediately.

## Synthetic data instructions

`data/synthetic_patients.csv` contains fictional patients with `example.com` email addresses, fictional phone numbers, and synthetic demographics. The seed command reads only this CSV for patient data and uses only deterministic fictional doctor, admin, and reception names defined in `apps/core/management/commands/seed_synthetic_data.py`.

Run:

```bash
python manage.py seed_synthetic_data
```

To replace all existing domain data with a fresh synthetic dataset:

```bash
python manage.py seed_synthetic_data --reset
```

The command creates departments, four role groups, doctor profiles, weekday schedules for every doctor, appointment slots for the configured horizon using `generate_slots`, a small set of confirmed appointments using `book_appointment`, prescriptions using `create_prescription`, invoices using `create_invoice_for_appointment`, notifications, and audit logs. It never reads real patient records and never sends email during seeding.

Default password for all synthetic demo accounts: `SyntheticDemo!2026`. Override it with `SEED_DEMO_PASSWORD` before seeding in any shared environment. Change or remove these accounts before any non-demo use.

## License

Released under the MIT License. See `LICENSE` for the full text. Copyright belongs to N J Bala Manikantan.
