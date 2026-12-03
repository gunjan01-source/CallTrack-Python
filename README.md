# CallTrack — Python Flask Backend

A lightweight call-tracking backend built with Python and Flask. Provides device registration, call log synchronization, recording upload/download, employee management, and an admin dashboard.

> **Portfolio project.** This is a cleaned, sanitized version prepared for public sharing. All customer data, credentials, and secrets have been removed.

## Features

- **Admin authentication** — session-based login with configurable username/password
- **Employee management** — add, list, and delete employees via REST API
- **Device registration** — register Android devices with employee name and device ID; generates a per-device API key
- **Call log sync** — devices POST call records; duplicates are skipped by `(device_id, native_id)`
- **Recording upload** — devices upload audio recordings matched to a call by `device_id` + `native_id`
- **Recording download** — admin can download recordings via the API
- **Admin data reset** — wipe call records (and optionally devices/recordings) before rollout
- **SQLite database** — zero-configuration local storage

## Architecture

```
app.py              # Single-file Flask application (routes, DB logic, helpers)
calltrack.db        # SQLite database (created at runtime — not committed)
recordings/         # Audio file storage (created at runtime — not committed)
templates/          # HTML templates (login, dashboard, employees, calls, reports, archive)
static/             # CSS and JavaScript assets
```

### Tech Stack

| Layer | Technology |
|-------|------------|
| Language | Python 3 |
| Web framework | Flask |
| Database | SQLite (via `sqlite3` stdlib) |
| Authentication | Flask session cookies |
| Templating | Jinja2 (Flask built-in) |

## Setup

### 1. Clone or extract the project

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment variables

Copy `.env.example` to `.env` and fill in your own values:

```bash
# Windows (PowerShell)
copy .env.example .env
# then edit .env with your values

# Mac/Linux
cp .env.example .env
# then edit .env with your values
```

**Required environment variables:**

| Variable | Description | Example |
|----------|-------------|---------|
| `SECRET_KEY` | Flask session signing key | `python -c "import secrets; print(secrets.token_hex(32))"` |
| `ADMIN_USERNAME` | Admin login username | `admin` |
| `ADMIN_PASSWORD` | Admin login password | `a-strong-password` |

**Never commit `.env` to version control.** It is listed in `.gitignore`.

### 4. Run the application

```bash
python app.py
```

The app will start on `http://127.0.0.1:5000`.

> The SQLite database (`calltrack.db`) and recordings directory are created automatically on first run.

## API Endpoints

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | `/` | Dashboard | Session |
| GET | `/login` | Login page | None |
| POST | `/login` | Login | None |
| GET | `/logout` | Logout | None |
| GET | `/calls` | List calls (JSON) | Session |
| GET | `/employees` | Employees page | Session |
| GET | `/calls-page` | Calls page | Session |
| GET | `/reports` | Reports page | Session |
| GET | `/api/employees` | List employees | Session |
| POST | `/api/employees` | Add employee | Session |
| DELETE | `/api/employees/<id>` | Delete employee | Session |
| POST | `/api/devices/register` | Register device | None |
| POST | `/api/calls/sync` | Sync call logs | API key |
| POST | `/api/recordings/upload` | Upload recording | API key |
| GET | `/api/recordings/<filename>` | Download recording | Session |
| POST | `/api/admin/reset` | Reset test data | Session |

## Database Schema

| Table | Purpose |
|-------|---------|
| `employees` | Registered employees (id, name, created_at) |
| `devices` | Registered devices (id, employee, device_id, api_key, created_at) |
| `calls` | Call records (id, employee, phone_number, date, time, call_type, status, duration, device_id, native_id, epoch_ms, recording_path, created_at) |

## Security Notes

- All configuration secrets (`SECRET_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`) must be provided via environment variables. There are no hardcoded defaults.
- Debug mode is disabled (`debug=False`). The app binds to `127.0.0.1` only.
- Session cookies are signed with `SECRET_KEY`.
- Device API keys are generated once at registration and cannot be retrieved again.
- No rate limiting is implemented on login or device endpoints.
- No password hashing is implemented — admin credentials are compared directly. This is acceptable for a single-admin internal tool but should be strengthened for multi-user production use.
- File uploads accept any file type. Add file-type validation if exposing this endpoint publicly.

## Limitations

- Single-file monolith — not suitable for large-scale refactoring without restructuring
- SQLite only — not recommended for concurrent production workloads
- No test suite included
- No API documentation (OpenAPI/Swagger)
- No password hashing for admin credentials
- No rate limiting or brute-force protection

## License

MIT