# CareWell Small Clinic — Django Clinic Management Software

A simple, offline-friendly Python/Django web application designed for a small outpatient clinic.

## Features
- **RBAC (Role-Based Access Control)** with 5 roles enforced server-side:
  - **Admin**: Full access including Staff & Roles management, Active Clinic Hours, Holidays, Patients, Bookings, Clinical, Scans, Billing.
  - **Doctor & Consultant**: Patients, Bookings, Vitals, full Clinical Details (Investigation Ordered, Impression, Plan, Advice, Follow-up Plan), Investigation Scans, Printable Clinical Summary/Rx, Billing view.
  - **Nurse**: Patients, Bookings, Vitals/Triage entry, Scan Investigations & Patient Documents, read-only view of Doctor's clinical notes.
  - **Cashier**: Patients, Bookings, Patient ID/ABHA Document scans, Billing & Printable Receipts (blocked from clinical notes & investigation reports).
- **Patient Registration & ABHA ID**:
  - Auto-generated UHID (`CLN-0001`), Name, Age, DOB, Gender, Phone, Address, Blood Group, Allergies, Emergency Contact.
  - **14-digit ABHA Number** (auto-formatted `XX-XXXX-XXXX-XXXX` with validation & uniqueness check) and **ABHA Address** (`@abdm` / `@sbx`).
- **Scan Investigation & Patient Details**:
  - Upload JPG, PNG, WEBP, or PDF files (up to 10 MB) with mobile/tablet camera capture support (`capture="environment"`).
  - Live thumbnail preview and optional link to a specific clinical visit.
- **Clinical Visit Record**:
  - Vitals (`BP`, `Pulse`, `Temp`, `SpO₂`, `Weight`, `Height`).
  - Clinical Details, Examination Findings, **Investigation Ordered**, **Impression**, **Plan**, **Advice**, **Follow-up Plan** & Follow-up Date.
  - Print-friendly Prescription / Clinical Summary view.
- **Appointments & Booking Validation**:
  - Enter Name, Age, Address, Phone number, and Booked Appointment Date & Time (or auto-fill from an existing registered patient).
  - Live check against **Active Clinic Hours** (day-of-week dependent, supports multiple shifts like Morning & Evening) and **Holidays** (blocks bookings on closed days & holidays).
  - Prevents exact double-booking for the same Doctor/Consultant at the same time.
- **Active Clinic Hours & Holidays**:
  - Manage weekly `From - To` shifts per day of week.
  - Enter one-time or recurring yearly holidays.

## Quick Start (Windows PowerShell)

```powershell
# Activate the virtual environment
.\venv\Scripts\Activate.ps1

# Start the development server
python manage.py runserver
```

Open `http://127.0.0.1:8000/` in your browser.

### First-Time Setup (already completed in this workspace)
```powershell
python -m venv venv
.\venv\Scripts\pip install -r requirements.txt
.\venv\Scripts\python manage.py makemigrations accounts patients appointments clinical billing
.\venv\Scripts\python manage.py migrate
.\venv\Scripts\python manage.py seed_clinic
```

## Demo Staff Accounts
All seeded accounts share the password `clinic123` (change them in production via **Staff & Roles**):

| Role | Username |
|---|---|
| Admin | `admin` |
| Doctor | `doctor` |
| Consultant | `consultant` |
| Nurse | `nurse` |
| Cashier | `cashier` |

## Running Tests
```powershell
.\venv\Scripts\python manage.py test clinic_project
```
