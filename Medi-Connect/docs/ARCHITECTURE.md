# MediConnect architecture

This document describes the component boundaries, request flow, scheduling algorithm, privacy boundaries, background jobs, and deployment topology of MediConnect. It complements the project-level overview in `README.md` and the field-level reference in `ER_DIAGRAM.md`.

## 1. Architectural overview

MediConnect is a modular Django monolith with a service layer. The web UI and REST API are thin adapters. Business rules live in services, and persistence lives in Django models. Background work is delegated to Celery through Redis.

```mermaid
flowchart TB
    subgraph Clients
        Browser[Server-rendered pages]
        ApiClient[REST API client]
    end

    subgraph DjangoApplication
        URLs[URL routing]
        WebViews[HTML views and forms]
        APIViews[DRF viewsets and serializers]
        Guards[Role and object-level permissions]
        Services[Domain services]
        Helpers[Core helpers: audit, PDF, ICS, crypto]
        ORM[Django ORM]
    end

    subgraph Infrastructure
        DB[(PostgreSQL or SQLite)]
        Redis[(Redis cache and broker)]
        Worker[Celery worker]
        Beat[Celery beat]
        Mail[Email backend]
    end

    Browser --> URLs
    ApiClient --> URLs
    URLs --> WebViews
    URLs --> APIViews
    WebViews --> Guards
    APIViews --> Guards
    Guards --> Services
    Services --> Helpers
    Services --> ORM
    ORM --> DB
    Services --> Redis
    Beat --> Redis
    Redis --> Worker
    Worker --> ORM
    Worker --> Mail
    Services --> Mail
```

### Component responsibilities

| Component | Responsibility | Key files |
| --- | --- | --- |
| Project configuration | Settings, URL root, Celery app, WSGI and ASGI entry points | `mediconnect/settings.py`, `mediconnect/urls.py`, `mediconnect/celery.py` |
| Middleware | Request ID, client IP, security headers | `apps/core/middleware.py` |
| Web adapter | Server-rendered dashboards, forms, downloads | `apps/web/views.py`, `apps/web/urls.py`, `templates/` |
| API adapter | REST resources, schema-driven serializers, throttling, pagination | `apps/api/views.py`, `apps/api/serializers.py`, `apps/api/urls.py` |
| Authorization | Role constants, decorators, DRF permissions, queryset scoping | `apps/core/permissions.py`, `apps/core/decorators.py`, `apps/api/views.py` |
| Domain services | Booking, scheduling, prescriptions, billing, registration, notifications | `apps/*/services.py` |
| Persistence | Model definitions, constraints, indexes | `apps/*/models.py` |
| Cross-cutting | Audit entries, PDF documents, ICS files, encryption, upload validation | `apps/core/` |
| Background jobs | Slot generation, reminders, asynchronous email | `apps/appointments/tasks.py`, `apps/notifications/tasks.py` |
| Seed tool | Deterministic synthetic dataset | `apps/core/management/commands/seed_synthetic_data.py` |

### Layering rule

Views and serializers validate input and call services. Services own state transitions and write to the ORM. Models define data integrity through constraints and indexes. Cross-cutting helpers are called from services rather than from templates.

## 2. Request flow

### HTML request flow

1. The browser requests a page such as `/appointments/book/`.
2. `mediconnect/urls.py` delegates to `apps/web/urls.py`.
3. A decorator in `apps/core/decorators.py` checks the authenticated role.
4. The view builds a narrowly scoped queryset using the current user.
5. The view calls a service for state changes such as booking or cancellation.
6. The service validates rules, writes through the ORM, creates notifications, and records audit entries.
7. Django renders a template from `templates/` with the response context.
8. `SecurityHeadersMiddleware` adds `X-Request-ID`, `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`, and `Permissions-Policy`.

### REST request flow

```mermaid
sequenceDiagram
    participant Client as API client
    participant Router as DRF router
    participant View as ViewSet
    participant Permission as Permission classes
    participant Serializer as Serializer
    participant Service as Domain service
    participant DB as Database
    participant Notify as Notification service
    participant Audit as Audit service

    Client->>Router: HTTP request with session or token
    Router->>View: Dispatch by resource and action
    View->>Permission: Check role and object access
    Permission-->>View: Allow or deny
    View->>Serializer: Validate payload
    Serializer-->>View: Validated data
    View->>Service: Call domain operation
    Service->>DB: Read and write in transaction
    Service->>Notify: Create in-app notification
    Service->>Audit: Record action metadata
    Service-->>View: Domain object
    View-->>Client: JSON response
```

Authentication may use Django sessions or DRF tokens. `DEFAULT_PERMISSION_CLASSES` is `IsAuthenticated`, and individual viewsets add role or object-level permissions. Throttling uses the `user` and `auth` scopes configured through `RATE_LIMIT_USER` and `RATE_LIMIT_AUTH`.

## 3. Appointment scheduling algorithm

Availability is derived from `DoctorSchedule`, never hardcoded. The primary entry point is `apps.appointments.services.generate_slots`.

```mermaid
flowchart TD
    Start[generate_slots doctor start_date end_date] --> Load[Load active DoctorSchedule rows]
    Load --> LoopDate[For each date from start to end inclusive]
    LoopDate --> Match[Select schedules where weekday matches date.weekday]
    Match --> Validate{slot_duration positive and end after start}
    Validate -- no --> NextDay[Advance one day]
    Validate -- yes --> Build[Build slot window from start_time to end_time]
    Build --> Fill[While slot_start plus duration is within window]
    Fill --> Upsert[get_or_create AppointmentSlot]
    Upsert --> Reconcile{Active appointment exists for slot}
    Reconcile -- yes --> MarkUnavailable[Set is_available false]
    Reconcile -- no --> Keep[Keep current availability]
    MarkUnavailable --> Advance[Advance slot_start by duration]
    Keep --> Advance
    Advance --> Fill
    Fill -- window complete --> NextDay
    NextDay --> LoopDate
    LoopDate -- end reached --> Done[Return created slot count]
```

Detailed rules:

1. `start_date` and `end_date` are required and normalized through `_coerce_date`. `end_date` may equal `start_date` but may not precede it.
2. Only `DoctorSchedule` rows with `is_active=True` are considered.
3. Python weekday numbering is used: Monday is `0`, Sunday is `6`.
4. A schedule with a non-positive duration or an end time not after its start time is skipped.
5. Slots are produced in fixed increments of `slot_duration_minutes` until the next slot would exceed `end_time`.
6. `get_or_create` uses the unique constraint on `(doctor, date, start_time)`, making generation idempotent.
7. If a generated slot already has an appointment whose status is not `cancelled` or `no_show`, the slot is marked unavailable.
8. `APPOINTMENT_HORIZON_DAYS` controls the default rolling window used by the Celery task and seed command.
9. `SLOT_BUFFER_MINUTES` is exposed in settings for future buffer support; the current generator does not add a buffer.

### Booking rules

`book_appointment` runs inside `transaction.atomic` and performs the following checks in order:

1. The actor must have the `patient` role.
2. A `PatientProfile` must exist for the actor.
3. The selected doctor must exist and accept patients.
4. The selected slot is locked with `select_for_update` to serialize concurrent booking.
5. The slot must belong to the selected doctor.
6. The slot date must be today or later.
7. The slot must still be available.
8. The appointment is created with `confirmed` status.
9. The slot is marked unavailable.
10. In-app notifications are created for patient and doctor, and email tasks are queued.
11. An audit entry records actor, patient, appointment target, slot identifiers, date, and start time.

Rescheduling locks both the appointment and target slot, validates doctor ownership and date, releases the old slot, reserves the new slot, and records an audit entry. Cancellation releases the slot and records the cancellation reason.

### Availability query

`get_available_slots` filters `is_available=True` and `date >= today`, optionally filtering by doctor, specialization, date range, and ordering. Both the web booking page and `DoctorViewSet.available_slots` use this service. The seed command selects from this queryset instead of inventing availability.

## 4. Privacy boundaries

| Boundary | Implementation |
| --- | --- |
| Authentication | Django sessions for HTML, DRF tokens for API clients |
| Role authorization | `ROLE_CHOICES` and helpers in `apps/core/permissions.py`; decorators for HTML; permission classes for DRF |
| Object-level authorization | `IsAppointmentParticipant`, `IsOwnProfileOrAdmin`, `IsOwnRecordOrAuthorizedDoctor`, `IsInvoiceOwnerOrAdmin`, and scoped `get_queryset` methods |
| Patient visibility | Patient profiles, appointments, prescriptions, invoices, payments, records, and notifications are filtered by the current user's linked profile |
| Doctor visibility | Doctors see their own schedule, appointments, prescriptions, and records for assigned patients |
| Admin visibility | Admin and superuser roles bypass row scoping intentionally and should be tightly limited |
| Sensitive fields | `apps/core/crypto.py` provides Fernet-style encryption using `MEDICONNECT_ENCRYPTION_KEY`; adopt it before storing sensitive fields beyond the demo model |
| Audit | `apps.audit.services.log_action` records actor, action, target, patient, metadata, and IP address |
| Transport and cookies | `SECURE_SSL_REDIRECT`, secure cookies, HSTS, CSRF origins, nosniff, same-origin referrer policy, frame deny, and restrictive permissions policy |
| Uploads | `validate_document` limits extensions and size against `FILE_UPLOAD_MAX_MEMORY_SIZE` |
| Synthetic data | The seed command validates that every generated or imported email uses `@example.com` and sends no email |

Privacy boundaries are application-level. They are not a substitute for legal, organizational, or infrastructure controls. See the explicit no-compliance-claim disclaimer in `README.md`.

## 5. Celery tasks

```mermaid
flowchart LR
    Beat[Celery beat schedule] --> Reminders[send_appointment_reminders hourly]
    Beat --> Generate[generate_upcoming_slots daily]
    Service[Domain service] --> Email[send_email_notification on demand]
    Reminders --> NotificationDB[(Notification and Appointment tables)]
    Generate --> SlotDB[(DoctorSchedule and AppointmentSlot tables)]
    Email --> Broker[(Redis broker)]
    Broker --> Worker[Celery worker]
    Worker --> SMTP[SMTP backend]
    Reminders --> Cache[(Redis cache for idempotency)]
    Email --> Cache
```

| Task | Trigger | Purpose | Idempotency or retry behavior |
| --- | --- | --- | --- |
| `apps.appointments.tasks.generate_upcoming_slots` | Beat every `86400` seconds | Generate slots for all accepting doctors across `APPOINTMENT_HORIZON_DAYS` | Slot `get_or_create` makes repeated runs safe |
| `apps.notifications.tasks.send_appointment_reminders` | Beat every `3600` seconds | Create and email reminders for confirmed appointments starting within 24 hours | Cache key per appointment, role, and date prevents duplicates |
| `apps.notifications.tasks.send_email_notification` | Called by notification services | Deliver a notification email by notification ID or direct recipient | `autoretry_for=(Exception,)`, exponential backoff with jitter, three retries, and five-minute email dedupe cache |

With `DEBUG=true`, `CELERY_TASK_ALWAYS_EAGER` defaults to true, so tasks run inline. In containers and production it should be false so a dedicated worker consumes them. The seed command temporarily forces eager execution and an in-memory email backend so seeding never sends messages or requires a broker.

## 6. Deployment topology

```mermaid
flowchart LR
    Internet[Internet] --> Proxy[Nginx or load balancer with TLS]
    Proxy --> Web[Web service: Gunicorn plus Django]
    Web --> DB[(PostgreSQL 16)]
    Web --> Redis[Redis 7]
    Web --> Static[Static files volume]
    Web --> Media[Media volume]
    Beat[Celery beat] --> Redis
    Redis --> Worker[Celery worker]
    Worker --> DB
    Worker --> Mail[SMTP provider]
    DB --> Backup[Database backups]
    Media --> MediaBackup[Media backups]
    Monitoring[Log and metrics pipeline] <-- Centralized logs --> Web
    Monitoring <-- Centralized logs --> Worker
    Monitoring <-- Centralized logs --> Beat
```

Container services in `docker-compose.yml`:

| Service | Image or build | Role |
| --- | --- | --- |
| `db` | `postgres:16` | Persistent relational data with healthcheck |
| `redis` | `redis:7` | Cache, Celery broker, and result backend with healthcheck |
| `web` | Local `Dockerfile` | Gunicorn application server; migration, collectstatic, optional seed in entrypoint |
| `celery_worker` | Local `Dockerfile` | Executes asynchronous tasks |
| `celery_beat` | Local `Dockerfile` | Publishes scheduled tasks |

Named volumes preserve PostgreSQL data, collected static files, and uploaded media across container recreation. The web service depends on healthy `db` and `redis` services. Worker and beat depend on all three.

## 7. Failure handling and idempotency

| Situation | Handling |
| --- | --- |
| Concurrent booking of the same slot | Row-level lock plus availability recheck; one transaction wins and the other receives a validation error |
| Duplicate slot generation | Unique constraints and `get_or_create` prevent duplicate doctor/date/start-time rows |
| Duplicate reminders | Cache key on appointment, recipient role, and slot date |
| Email provider outage | Celery retries with backoff; seeding uses in-memory email and never contacts SMTP |
| Queue outage during notification | Notification service logs the failure and attempts inline delivery where possible |
| Invoice number collision | Save retries with a freshly generated daily sequence number |
| Missing doctor or slot | Services raise clear `ValueError` messages translated to validation errors by views |
| Database unavailability | `/health/` returns HTTP 503 after a failed `SELECT 1` |

## 8. Operational notes

- Run migrations before starting new application workers.
- Keep exactly one Celery beat process active; multiple beat processes can duplicate schedules.
- Scale `celery_worker` horizontally for task throughput and `web` horizontally behind a load balancer.
- Share `MEDICONNECT_ENCRYPTION_KEY` across all processes that read encrypted values.
- Keep `DEBUG=false` in deployed environments and configure `ALLOWED_HOSTS` exactly.
- Serve `staticfiles/` directly from the reverse proxy or a CDN; Gunicorn is not a static file server.
- Use a reverse proxy for TLS termination, request size limits, and slow-client protection.
- Back up PostgreSQL and `media/` together to preserve referential consistency of file references.

For executable deployment steps, see `DEPLOYMENT.md`.
