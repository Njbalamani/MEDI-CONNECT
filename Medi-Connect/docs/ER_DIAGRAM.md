# MediConnect ER diagram

This document lists every domain model, its fields, and its relationships. Application tables are shown first, followed by the supporting framework tables.

## Conventions

- `PK` means primary key.
- `FK` means foreign key.
- `UK` means unique key.
- `nullable` means the database column permits `NULL`.
- `blank` in the field tables means the Django form layer permits an empty value; it does not always imply a database `NULL`.
- All models use `BigAutoField` primary keys through `DEFAULT_AUTO_FIELD`.
- All timestamps that use `auto_now_add` or `auto_now` are timezone-aware because `USE_TZ=true`.

## Model reference

### `accounts.User`

Custom user model configured by `AUTH_USER_MODEL`. It extends `AbstractUser` and uses email as the login identifier.

| Field | Type | Null | Constraints or notes |
| --- | --- | --- | --- |
| `id` | BigAutoField | no | PK |
| `email` | EmailField | no | Unique; normalized to lowercase by `UserManager` |
| `password` | CharField | no | Hashed password from `AbstractUser` |
| `first_name` | CharField | no | From `AbstractUser`; blank allowed |
| `last_name` | CharField | no | From `AbstractUser`; blank allowed |
| `is_active` | BooleanField | no | From `AbstractUser`; default true |
| `is_staff` | BooleanField | no | Django admin access flag |
| `is_superuser` | BooleanField | no | Django admin superuser flag |
| `date_joined` | DateTimeField | no | From `AbstractUser` |
| `last_login` | DateTimeField | yes | From `AbstractUser` |
| `role` | CharField | no | Choices: `patient`, `doctor`, `admin`, `reception`, `staff`; default `patient` |
| `phone` | CharField | no | Blank allowed; max length 30 |
| `date_of_birth` | DateField | yes | Optional |
| `address` | TextField | no | Blank allowed |
| `is_verified` | BooleanField | no | Default false |

Relationships:

- One-to-one with `patients.PatientProfile` through `patient_profile`.
- One-to-one with `doctors.DoctorProfile` through `doctor_profile`.
- One-to-many with `doctors.Department` through `headed_departments`; nullable department head.
- One-to-many with `patients.MedicalRecord` through `created_medical_records`; nullable creator.
- One-to-many with `notifications.Notification` through `notifications`.
- One-to-many with `audit.AuditLog` through `audit_logs`; nullable actor.
- One-to-many with `ai.AIConversation` through `ai_conversations`.
- One-to-many with `authtoken.Token` from Django REST Framework.

### `patients.PatientProfile`

Extends the user with patient-specific identifiers and emergency information.

| Field | Type | Null | Constraints or notes |
| --- | --- | --- | --- |
| `id` | BigAutoField | no | PK |
| `user` | OneToOneField | no | FK to `accounts.User`; related name `patient_profile`; cascade delete |
| `patient_id` | CharField | no | Unique; max length 20; `editable=False`; generated as `PT-000001` style |
| `emergency_contact_name` | CharField | no | Blank allowed; max length 150 |
| `emergency_contact_phone` | CharField | no | Blank allowed; max length 30 |
| `insurance_provider` | CharField | no | Blank allowed; max length 150 |
| `insurance_number` | CharField | no | Blank allowed; max length 100 |
| `blood_group` | CharField | no | Blank allowed; max length 10 |
| `created_at` | DateTimeField | no | `auto_now_add` |
| `updated_at` | DateTimeField | no | `auto_now` |

Relationships:

- One-to-many with `patients.MedicalRecord`, `appointments.Appointment`, `prescriptions.Prescription`, `billing.Invoice`, and `audit.AuditLog`.

### `patients.MedicalRecord`

Stores document metadata for patient history.

| Field | Type | Null | Constraints or notes |
| --- | --- | --- | --- |
| `id` | BigAutoField | no | PK |
| `patient` | ForeignKey | no | FK to `patients.PatientProfile`; related name `medical_records`; cascade delete |
| `doctor` | ForeignKey | yes | FK to `doctors.DoctorProfile`; related name `medical_records`; `SET_NULL` |
| `title` | CharField | no | Max length 200 |
| `record_type` | CharField | no | Max length 50 |
| `description` | TextField | no | Free text |
| `record_date` | DateField | no | Clinical record date |
| `document` | FileField | yes | `upload_to="medical_records/"`; validated extension and size |
| `created_by` | ForeignKey | yes | FK to `accounts.User`; related name `created_medical_records`; `SET_NULL` |
| `created_at` | DateTimeField | no | `auto_now_add` |
| `updated_at` | DateTimeField | no | `auto_now` |

Relationships:

- Belongs to one patient.
- May be linked to one doctor.
- May be created by one user.

### `doctors.Department`

Organizes doctors by clinical department.

| Field | Type | Null | Constraints or notes |
| --- | --- | --- | --- |
| `id` | BigAutoField | no | PK |
| `name` | CharField | no | Unique; max length 150 |
| `code` | CharField | no | Unique; max length 30 |
| `description` | TextField | no | Blank allowed |
| `head` | ForeignKey | yes | FK to `accounts.User`; related name `headed_departments`; `SET_NULL` |
| `created_at` | DateTimeField | no | `auto_now_add` |

Relationships:

- One-to-many with `doctors.DoctorProfile` through `doctors`.
- May be headed by one user.

### `doctors.DoctorProfile`

Extends the user with professional details and consultation pricing.

| Field | Type | Null | Constraints or notes |
| --- | --- | --- | --- |
| `id` | BigAutoField | no | PK |
| `user` | OneToOneField | no | FK to `accounts.User`; related name `doctor_profile`; cascade delete |
| `doctor_id` | CharField | no | Unique; max length 20; `editable=False`; generated as `DR-000001` style |
| `department` | ForeignKey | no | FK to `doctors.Department`; related name `doctors`; cascade delete |
| `specialization` | CharField | no | Max length 150 |
| `license_number` | CharField | no | Unique; max length 100 |
| `consultation_fee` | DecimalField | no | `max_digits=10`, `decimal_places=2` |
| `years_experience` | PositiveIntegerField | no | Default 0 |
| `bio` | TextField | no | Blank allowed |
| `is_accepting_patients` | BooleanField | no | Default true |
| `created_at` | DateTimeField | no | `auto_now_add` |
| `updated_at` | DateTimeField | no | `auto_now` |

Relationships:

- One-to-many with `DoctorSchedule`, `AppointmentSlot`, `Appointment`, `MedicalRecord`, and `Prescription`.
- Belongs to one department and one user.

### `doctors.DoctorSchedule`

Recurring weekly availability window. It is the source for generated slots.

| Field | Type | Null | Constraints or notes |
| --- | --- | --- | --- |
| `id` | BigAutoField | no | PK |
| `doctor` | ForeignKey | no | FK to `doctors.DoctorProfile`; related name `schedules`; cascade delete |
| `weekday` | PositiveSmallIntegerField | no | 0 Monday through 6 Sunday |
| `start_time` | TimeField | no | Window start |
| `end_time` | TimeField | no | Must be after `start_time` via `clean()` |
| `slot_duration_minutes` | PositiveSmallIntegerField | no | Default 30; must be positive via `clean()` |
| `is_active` | BooleanField | no | Default true |

Constraints:

- Unique on `(doctor, weekday, start_time)` named `uniq_doctor_weekday_start`.
- Index on `(doctor, weekday, is_active)` named `idx_schedule_doctor_day`.

### `doctors.AppointmentSlot`

A concrete bookable interval generated from a schedule.

| Field | Type | Null | Constraints or notes |
| --- | --- | --- | --- |
| `id` | BigAutoField | no | PK |
| `doctor` | ForeignKey | no | FK to `doctors.DoctorProfile`; related name `slots`; cascade delete |
| `date` | DateField | no | Calendar date |
| `start_time` | TimeField | no | Slot start |
| `end_time` | TimeField | no | Must be after `start_time` via `clean()` |
| `is_available` | BooleanField | no | Default true |
| `created_at` | DateTimeField | no | `auto_now_add` |

Constraints:

- Unique on `(doctor, date, start_time)` named `uniq_doctor_date_start`.
- Index on `(doctor, date, is_available)` named `idx_slot_doctor_date_available`.
- One-to-one reverse relationship with `appointments.Appointment` through `appointment`.

### `appointments.Appointment`

The central booking record. It links a patient, doctor, and one reserved slot.

| Field | Type | Null | Constraints or notes |
| --- | --- | --- | --- |
| `id` | BigAutoField | no | PK |
| `patient` | ForeignKey | no | FK to `patients.PatientProfile`; related name `appointments`; cascade delete |
| `doctor` | ForeignKey | no | FK to `doctors.DoctorProfile`; related name `appointments`; cascade delete |
| `slot` | OneToOneField | no | FK to `doctors.AppointmentSlot`; related name `appointment`; cascade delete |
| `status` | CharField | no | `requested`, `confirmed`, `completed`, `cancelled`, `no_show`; default `requested` |
| `reason` | TextField | no | Patient-provided reason |
| `notes` | TextField | no | Blank allowed |
| `created_at` | DateTimeField | no | `auto_now_add` |
| `updated_at` | DateTimeField | no | `auto_now` |
| `cancelled_at` | DateTimeField | yes | Set by `cancel_appointment` |

Derived properties: `date`, `start_time`, and `end_time` delegate to the related slot.

### `prescriptions.Prescription`

A clinical document issued by a doctor to a patient.

| Field | Type | Null | Constraints or notes |
| --- | --- | --- | --- |
| `id` | BigAutoField | no | PK |
| `appointment` | ForeignKey | yes | FK to `appointments.Appointment`; related name `prescriptions`; `SET_NULL` |
| `patient` | ForeignKey | no | FK to `patients.PatientProfile`; related name `prescriptions`; cascade delete |
| `doctor` | ForeignKey | no | FK to `doctors.DoctorProfile`; related name `prescriptions`; cascade delete |
| `issued_at` | DateTimeField | no | `auto_now_add` |
| `clinical_summary` | TextField | no | Free text |
| `follow_up_date` | DateField | yes | Optional |
| `pdf_file` | FileField | no | `upload_to="prescriptions/"`; blank allowed |

### `prescriptions.PrescriptionItem`

An individual medicine line on a prescription.

| Field | Type | Null | Constraints or notes |
| --- | --- | --- | --- |
| `id` | BigAutoField | no | PK |
| `prescription` | ForeignKey | no | FK to `prescriptions.Prescription`; related name `items`; cascade delete |
| `medicine_name` | CharField | no | Max length 200 |
| `dosage` | CharField | no | Max length 100 |
| `frequency` | CharField | no | Max length 100 |
| `duration_days` | PositiveIntegerField | yes | Optional |
| `instructions` | TextField | no | Blank allowed |

### `billing.Invoice`

A bill for a consultation. `save()` recomputes `total_amount` as consultation fee plus tax minus discount.

| Field | Type | Null | Constraints or notes |
| --- | --- | --- | --- |
| `id` | BigAutoField | no | PK |
| `invoice_number` | CharField | no | Unique; default `INV-YYYYMMDD-0001` style |
| `patient` | ForeignKey | no | FK to `patients.PatientProfile`; related name `invoices`; cascade delete |
| `appointment` | ForeignKey | yes | FK to `appointments.Appointment`; related name `invoices`; `SET_NULL` |
| `issue_date` | DateField | no | Default local date |
| `due_date` | DateField | no | Default local date plus 14 days |
| `consultation_fee` | DecimalField | no | `max_digits=10`, `decimal_places=2` |
| `tax_amount` | DecimalField | no | Default `0.00` |
| `discount_amount` | DecimalField | no | Default `0.00` |
| `total_amount` | DecimalField | no | Computed on save |
| `status` | CharField | no | `unpaid`, `paid`, `refunded`, `overdue`; default `unpaid` |
| `notes` | TextField | no | Blank allowed |

### `billing.Payment`

Payment attempts and confirmed captures for an invoice.

| Field | Type | Null | Constraints or notes |
| --- | --- | --- | --- |
| `id` | BigAutoField | no | PK |
| `invoice` | ForeignKey | no | FK to `billing.Invoice`; related name `payments`; cascade delete |
| `provider` | CharField | no | Default `razorpay` |
| `razorpay_order_id` | CharField | no | Blank allowed; max length 100 |
| `razorpay_payment_id` | CharField | no | Blank allowed; max length 100 |
| `razorpay_signature` | CharField | no | Blank allowed; max length 255 |
| `amount` | DecimalField | no | `max_digits=10`, `decimal_places=2` |
| `status` | CharField | no | `created`, `authorized`, `captured`, `failed`, `refunded`; default `created` |
| `method` | CharField | no | Blank allowed; max length 30 |
| `paid_at` | DateTimeField | yes | Set on capture |
| `created_at` | DateTimeField | no | `auto_now_add` |

### `notifications.Notification`

In-app notification record, optionally paired with an email task.

| Field | Type | Null | Constraints or notes |
| --- | --- | --- | --- |
| `id` | BigAutoField | no | PK |
| `recipient` | ForeignKey | no | FK to `accounts.User`; related name `notifications`; cascade delete |
| `title` | CharField | no | Max length 200 |
| `body` | TextField | no | Notification content |
| `category` | CharField | no | `general`, `appointment`, `prescription`, `billing`, `system`; default `general` |
| `is_read` | BooleanField | no | Default false |
| `related_url` | CharField | no | Blank allowed; max length 500 |
| `created_at` | DateTimeField | no | `auto_now_add` |

Indexes:

- `(recipient, is_read, -created_at)` named `notif_recipient_read_idx`.
- `(recipient, category, -created_at)` named `idx_notification_recipient_cat`.

### `audit.AuditLog`

Structured record of sensitive actions.

| Field | Type | Null | Constraints or notes |
| --- | --- | --- | --- |
| `id` | BigAutoField | no | PK |
| `actor` | ForeignKey | yes | FK to `accounts.User`; related name `audit_logs`; `SET_NULL` |
| `action` | CharField | no | Max length 100 |
| `target_model` | CharField | no | Blank allowed; app label and model name |
| `target_id` | PositiveBigIntegerField | yes | Optional numeric target primary key |
| `patient` | ForeignKey | yes | FK to `patients.PatientProfile`; related name `audit_logs`; `SET_NULL` |
| `metadata` | JSONField | no | Default empty object |
| `ip_address` | GenericIPAddressField | yes | Optional request IP |
| `created_at` | DateTimeField | no | `auto_now_add` |

Indexes:

- `(actor, -created_at)` named `idx_auditlog_actor_created`.
- `(action, -created_at)` named `idx_auditlog_action_created`.
- `(patient, -created_at)` named `idx_auditlog_patient_created`.
- `(target_model, target_id)` named `idx_auditlog_target`.

### `ai.AIConversation`

Prompt and response history for the constrained assistant.

| Field | Type | Null | Constraints or notes |
| --- | --- | --- | --- |
| `id` | BigAutoField | no | PK |
| `user` | ForeignKey | no | FK to `accounts.User`; related name `ai_conversations`; cascade delete |
| `role` | CharField | no | `prompt` or `response` |
| `message` | TextField | no | Truncated to 20,000 characters by `assistant_reply` |
| `created_at` | DateTimeField | no | `auto_now_add` |

Index:

- `(user, created_at)` named `ai_conv_user_created_idx`.

## Complete Mermaid diagram

```mermaid
erDiagram
    USER ||--o| PATIENT_PROFILE : has
    USER ||--o| DOCTOR_PROFILE : has
    USER ||--o| DEPARTMENT : heads
    USER ||--o{ MEDICAL_RECORD : creates
    USER ||--o{ NOTIFICATION : receives
    USER ||--o{ AUDIT_LOG : acts
    USER ||--o{ AI_CONVERSATION : records
    USER ||--o{ TOKEN : authenticates

    DEPARTMENT ||--o{ DOCTOR_PROFILE : groups
    DOCTOR_PROFILE ||--o{ DOCTOR_SCHEDULE : defines
    DOCTOR_PROFILE ||--o{ APPOINTMENT_SLOT : owns
    DOCTOR_PROFILE ||--o{ APPOINTMENT : accepts
    DOCTOR_PROFILE ||--o{ MEDICAL_RECORD : documents
    DOCTOR_PROFILE ||--o{ PRESCRIPTION : issues

    PATIENT_PROFILE ||--o{ APPOINTMENT : books
    PATIENT_PROFILE ||--o{ MEDICAL_RECORD : owns
    PATIENT_PROFILE ||--o{ PRESCRIPTION : receives
    PATIENT_PROFILE ||--o{ INVOICE : billed
    PATIENT_PROFILE ||--o{ AUDIT_LOG : concerns

    APPOINTMENT_SLOT ||--|| APPOINTMENT : reserves
    APPOINTMENT ||--o{ PRESCRIPTION : may_have
    APPOINTMENT ||--o{ INVOICE : may_have
    PRESCRIPTION ||--o{ PRESCRIPTION_ITEM : contains
    INVOICE ||--o{ PAYMENT : settled_by

    USER {
        bigint id PK
        string email UK
        string password
        string first_name
        string last_name
        boolean is_active
        boolean is_staff
        boolean is_superuser
        datetime date_joined
        datetime last_login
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
        string emergency_contact_name
        string emergency_contact_phone
        string insurance_provider
        string insurance_number
        string blood_group
        datetime created_at
        datetime updated_at
    }
    MEDICAL_RECORD {
        bigint id PK
        bigint patient_id FK
        bigint doctor_id FK
        string title
        string record_type
        text description
        date record_date
        string document
        bigint created_by_id FK
        datetime created_at
        datetime updated_at
    }
    DEPARTMENT {
        bigint id PK
        string name UK
        string code UK
        text description
        bigint head_id FK
        datetime created_at
    }
    DOCTOR_PROFILE {
        bigint id PK
        bigint user_id FK
        string doctor_id UK
        bigint department_id FK
        string specialization
        string license_number UK
        decimal consultation_fee
        integer years_experience
        text bio
        boolean is_accepting_patients
        datetime created_at
        datetime updated_at
    }
    DOCTOR_SCHEDULE {
        bigint id PK
        bigint doctor_id FK
        smallint weekday
        time start_time
        time end_time
        smallint slot_duration_minutes
        boolean is_active
    }
    APPOINTMENT_SLOT {
        bigint id PK
        bigint doctor_id FK
        date date
        time start_time
        time end_time
        boolean is_available
        datetime created_at
    }
    APPOINTMENT {
        bigint id PK
        bigint patient_id FK
        bigint doctor_id FK
        bigint slot_id FK
        string status
        text reason
        text notes
        datetime created_at
        datetime updated_at
        datetime cancelled_at
    }
    PRESCRIPTION {
        bigint id PK
        bigint appointment_id FK
        bigint patient_id FK
        bigint doctor_id FK
        datetime issued_at
        text clinical_summary
        date follow_up_date
        string pdf_file
    }
    PRESCRIPTION_ITEM {
        bigint id PK
        bigint prescription_id FK
        string medicine_name
        string dosage
        string frequency
        integer duration_days
        text instructions
    }
    INVOICE {
        bigint id PK
        string invoice_number UK
        bigint patient_id FK
        bigint appointment_id FK
        date issue_date
        date due_date
        decimal consultation_fee
        decimal tax_amount
        decimal discount_amount
        decimal total_amount
        string status
        text notes
    }
    PAYMENT {
        bigint id PK
        bigint invoice_id FK
        string provider
        string razorpay_order_id
        string razorpay_payment_id
        string razorpay_signature
        decimal amount
        string status
        string method
        datetime paid_at
        datetime created_at
    }
    NOTIFICATION {
        bigint id PK
        bigint recipient_id FK
        string title
        text body
        string category
        boolean is_read
        string related_url
        datetime created_at
    }
    AUDIT_LOG {
        bigint id PK
        bigint actor_id FK
        string action
        string target_model
        bigint target_id
        bigint patient_id FK
        json metadata
        string ip_address
        datetime created_at
    }
    AI_CONVERSATION {
        bigint id PK
        bigint user_id FK
        string role
        text message
        datetime created_at
    }
    TOKEN {
        bigint id PK
        bigint user_id FK
        string key UK
        datetime created
    }
```

## Supporting framework tables

These tables are created by Django and Django REST Framework and are not domain models:

- `django_content_type`, `django_permission`, `django_group`, and `django_group_permissions` from `django.contrib.auth` and `django.contrib.contenttypes`.
- `django_session` from `django.contrib.sessions`.
- `django_admin_log` from `django.contrib.admin`.
- `authtoken_token` from `rest_framework.authtoken`, represented as `TOKEN` in the diagram.

No migrations are defined for `apps.web`, `apps.api`, or `apps.core`; those apps provide views, serializers, helpers, and commands rather than domain tables.
