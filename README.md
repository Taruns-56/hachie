# Hachie — Flood SOS Prioritisation & Risk-Aware Routing
### Code Variant — Protocol 03: Hostile Takeover (`CV-P03-014`)

> **SYNTHETIC DEMONSTRATION DATA — NOT FOR REAL EMERGENCY DISPATCH.**
> All rescue recommendations require human verification. Routes are not guaranteed safe.

Hachie is a Django-based, human-in-the-loop flood emergency response coordination platform. It validates incoming SOS requests, computes explainable priority scores, calculates risk-aware rescue routes with a custom `heapq` Dijkstra engine, enforces role-based backend authorization, and maintains an immutable audit log.

---

## Features

- **Structured SOS Validation** (`dispatch/services/validation.py`): Flags incomplete, possible duplicate, stale (`> 6h`), future-dated, unverified, and low-confidence (`< 0.50`) reports without ever silently discarding them.
- **Explainable Priority Scoring** (`dispatch/services/scoring.py`): Weighted `0–100` score with factor-by-factor breakdown and plain-language explanation.
- **Risk-Aware Routing Engine** (`dispatch/services/routing.py`): Custom `heapq` Dijkstra shortest-path algorithm excluding blocked/inactive roads, enforcing vehicle water-depth limits (`TRUCK <= 30 cm`, `BOAT = unlimited`), applying flood-depth and hazard-proximity penalties, and comparing against the baseline shortest-distance route.
- **Human-in-the-Loop Dispatch Workflow**: `PROPOSED → CONFIRMED → IN_PROGRESS → COMPLETED / CANCELLED` with atomic `transaction.atomic()` + `select_for_update()` locking, DB-level partial unique constraints, capacity/availability revalidation, mandatory override & cancellation reasons, and read-only `AuditLog` entries.
- **5-Role RBAC Authentication**: `Citizen`, `Volunteer`, `Rescue Coordinator`, `Dispatcher`, and `Administrator` enforced server-side with Django Groups, CSRF protection, and phone-number redaction.
- **Interactive Leaflet Flood Map**: OpenStreetMap tiles (with offline vector fallback), toggleable layers for passable/deep/blocked roads, junction nodes, flood hazards, priority-styled SOS markers, rescue units, and side-by-side recommended vs. baseline routes.
- **Complete 11-Page Web Console**: Login, Overview Dashboard, SOS Management, SOS Submission, SOS Details, Live Flood Map, Rescue Units (& Detail), Assignments (& Detail), Field Reports, Analytics, Audit Logs, and Admin User Management.

---

## Technology Stack

- **Backend**: Python 3.12, Django 5.2.20, SQLite (demo), Django ORM, custom `heapq` Dijkstra
- **Frontend**: HTML5, CSS3 (custom design tokens, responsive layouts), vanilla JavaScript, Leaflet.js `1.9.4`
- **No paid APIs, no DRF, no NetworkX required.**

---

## Priority Scoring Logic

Every factor is normalized to `[0.0, 1.0]` and multiplied by its weight to produce a score in `[0, 100]`:

| Factor | Weight | Normalization Rule |
|---|---:|---|
| Urgency | `0.30` | `max(1.0 if medical_urgency else 0.0, URGENCY_VALUES[urgency])` |
| Vulnerability | `0.20` | `clamp((children + elderly + disabled) / max(stranded_count, 1))` |
| Stranded headcount | `0.15` | `clamp(stranded_count / 10)` |
| Flood severity | `0.15` | `LOW=0.25, MODERATE=0.50, HIGH=0.75, EXTREME=1.00` |
| Waiting time | `0.10` | `clamp(waiting_hours / 6)` |
| Confidence | `0.10` | `clamp(confidence_score)` |

`URGENCY_VALUES`: `CRITICAL=1.00`, `HIGH=0.75`, `MEDIUM=0.50`, `LOW=0.25`.

---

## Role & Permission Matrix

| Capability | Citizen | Volunteer | Rescue Coordinator | Dispatcher | Administrator |
|---|---|---|---|---|---|
| Submit SOS (`POST /api/sos/`) | Yes | Yes | Yes | Yes | Yes |
| View SOS list / detail | Own only | All (phone redacted) | All (full) | All (full) | All (full) |
| Submit / view field reports | — | Yes | Yes | Yes | Yes |
| View Flood Map (`GET /api/map/`) | — | Read-only | Yes | Yes | Yes |
| Generate routes (`GET /api/sos/<id>/routes/`) | — | — | Yes | Yes | Yes |
| View analytics & dashboard | — | — | Yes | Yes | Yes |
| Propose assignment (`POST /api/sos/<id>/assign/`) | — | — | Yes | Yes | Yes |
| Confirm / transition assignments | — | — | — | Yes | Yes |
| View read-only audit logs | — | — | — | Yes | Yes |
| Manage rescue units (`POST /api/units/*`) | — | — | — | — | Yes |
| Manage users & roles (`/api/admin/users/*`) | — | — | — | — | Yes |

---

## Environment Variables

Optional environment variables (safe local-demo fallbacks apply if unset):

- `DJANGO_SECRET_KEY` — Django secret key (override for non-local deployments)
- `DJANGO_DEBUG` — `true` (default) or `false`
- `DJANGO_ALLOWED_HOSTS` — comma-separated list (default: `127.0.0.1,localhost,testserver`)
- Optional for `setup_roles --create-demo-users` (no hardcoded passwords are stored in code):
  - `DEMO_CITIZEN_PASSWORD`
  - `DEMO_VOLUNTEER_PASSWORD`
  - `DEMO_COORDINATOR_PASSWORD`
  - `DEMO_DISPATCHER_PASSWORD`

---

## Local Setup & Demo Instructions (PowerShell)

```powershell
# 1. Activate virtual environment
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies (if needed)
pip install -r requirements.txt

# 3. Apply migrations (does not overwrite existing data)
.\.venv\Scripts\python.exe manage.py migrate

# 4. Set up RBAC role groups (idempotent)
.\.venv\Scripts\python.exe manage.py setup_roles

# 5. Seed synthetic demo data (ONLY on an empty database)
# .\.venv\Scripts\python.exe manage.py seed_demo

# 6. Create an administrator account (if one does not exist)
# .\.venv\Scripts\python.exe manage.py createsuperuser

# 7. Start the development server
.\.venv\Scripts\python.exe manage.py runserver
```

Open **`http://127.0.0.1:8000/`** in your browser (redirects to `/login/`).

---

## Key API Endpoints

All API responses use the standardized envelope:
- Success: `{"success": true, "data": {}, "message": "..."}`
- Error: `{"success": false, "error": "..."}`

| Endpoint | Methods | Description |
|---|---|---|
| `/api/auth/csrf/`, `/api/auth/login/`, `/api/auth/logout/`, `/api/auth/me/` | `GET`, `POST` | CSRF-protected session authentication |
| `/api/sos/` | `GET`, `POST` | Paginated, filtered SOS queue & SOS submission |
| `/api/sos/<id>/` | `GET` | SOS detail, explainable priority, duplicates, assignments |
| `/api/sos/<id>/routes/` | `GET` | Risk-aware & baseline route recommendations + unit comparison |
| `/api/sos/<id>/assign/` | `POST` | Create `PROPOSED` assignment (requires override reason if non-top unit) |
| `/api/units/`, `/api/units/<id>/` | `GET`, `POST` | Rescue unit listing, filtering, detail, and Admin management |
| `/api/assignments/`, `/api/assignments/<id>/` | `GET` | Paginated assignments list and detail with route comparison |
| `/api/assignments/<id>/confirm/` | `POST` | Atomic Dispatcher confirmation (`CONFIRMED`, SOS `ASSIGNED`, Unit `BUSY`) |
| `/api/assignments/<id>/status/` | `POST` | Lifecycle transitions (`IN_PROGRESS`, `COMPLETED`, `CANCELLED`) |
| `/api/audit-logs/` | `GET` | Read-only filterable audit log stream |
| `/api/map/` | `GET` | Synthetic road network, hazards, units, and SOS markers (no phone PII) |
| `/api/field-reports/` | `GET`, `POST` | Volunteer field observations |
| `/api/analytics/` | `GET` | Live aggregated statistics & SOS trends |
| `/api/admin/users/`, `/api/admin/users/<id>/` | `GET`, `POST` | Administrator user & role management |

---

## Running Checks & Tests

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py test
Get-ChildItem static\js\*.js | ForEach-Object { node --check $_.FullName }
```

Latest verified run: **44/44 Django tests passing**, **`manage.py check` 0 issues**, **18/18 JavaScript files passing `node --check`**.

---

## Safety & Operational Limitations

1. **Synthetic Data Only**: The road grid (`40` nodes, `134` edges), `3` flood hazards, `4` rescue units, and `14` SOS reports are generated purely for hackathon demonstration.
2. **Not Guaranteed-Safe Navigation**: Routes avoid flagged blocked edges and respect configured depth limits, but real-world conditions (currents, debris, bridge collapse, live rainfall) are not modeled.
3. **Human Verification Required**: The system assists human decision-makers and never performs autonomous emergency dispatch.
4. **Database File Tracking**: `db.sqlite3` and `*.bak` are ignored in `.gitignore` so local demo databases are not accidentally committed.
