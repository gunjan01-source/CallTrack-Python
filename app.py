import os
import sqlite3
import uuid
import datetime
from functools import wraps
from flask import Flask, render_template, jsonify, request, send_from_directory, session, redirect, url_for

app = Flask(__name__)

# Secret key for signing session cookies. Must be set via environment
# variable before running the app:
#   set SECRET_KEY=some-long-random-string   (Windows)
#   export SECRET_KEY=...                    (Mac/Linux)
SECRET_KEY = os.environ.get("SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY environment variable is required")
app.secret_key = SECRET_KEY

# Admin login credentials. Must be set via environment variables:
#   set ADMIN_USERNAME=youradminname         (Windows)
#   set ADMIN_PASSWORD=a-real-password       (Windows)
#   export ADMIN_USERNAME=...                (Mac/Linux)
#   export ADMIN_PASSWORD=...                (Mac/Linux)
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")
if not ADMIN_USERNAME or not ADMIN_PASSWORD:
    raise RuntimeError("ADMIN_USERNAME and ADMIN_PASSWORD environment variables are required")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "calltrack.db")
RECORDINGS_DIR = os.path.join(BASE_DIR, "recordings")
os.makedirs(RECORDINGS_DIR, exist_ok=True)


def login_required(view_func):
    """Protects dashboard/admin routes -- redirects to /login if not signed in."""
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect(url_for("login", next=request.path))
        return view_func(*args, **kwargs)
    return wrapped


# ---------------------------------------------------------------------------
# DB setup
# ---------------------------------------------------------------------------
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS employees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS devices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            employee TEXT NOT NULL,
            device_id TEXT NOT NULL UNIQUE,
            api_key TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS calls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            employee TEXT NOT NULL,
            phone_number TEXT NOT NULL,
            date TEXT NOT NULL,
            time TEXT NOT NULL,
            call_type TEXT NOT NULL,
            status TEXT NOT NULL,
            duration INTEGER NOT NULL DEFAULT 0,
            device_id TEXT,
            native_id TEXT,
            epoch_ms INTEGER,
            recording_path TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(device_id, native_id)
        );
        """
    )
    conn.commit()
    conn.close()


init_db()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def call_type_and_status(call_type_raw: str, duration: int):
    """Normalize the Android call type into the dashboard's display strings."""
    t = (call_type_raw or "").upper()
    if t == "INCOMING":
        display_type = "Incoming"
        status = "Connected" if duration > 0 else "Not Picked"
    elif t == "OUTGOING":
        display_type = "Outgoing"
        status = "Connected" if duration > 0 else "Not Picked"
    elif t == "MISSED":
        display_type = "Incoming"
        status = "Not Picked"
    elif t == "REJECTED":
        display_type = "Outgoing"
        status = "Rejected"
    else:
        display_type = "Incoming"
        status = "Connected" if duration > 0 else "Not Picked"
    return display_type, status


def find_employee(name: str):
    if not name:
        return None
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM employees WHERE LOWER(name) = LOWER(?)", (name.strip(),)
    ).fetchone()
    conn.close()
    return row


def device_for_api_key(api_key: str):
    if not api_key:
        return None
    conn = get_db()
    row = conn.execute("SELECT * FROM devices WHERE api_key = ?", (api_key,)).fetchone()
    conn.close()
    return row


def require_api_key():
    api_key = request.headers.get("X-API-Key") or request.form.get("api_key")
    device = device_for_api_key(api_key)
    if device is None:
        return None, (jsonify({"error": "invalid or missing API key"}), 401)
    return device, None


# ---------------------------------------------------------------------------
# Login / logout
# ---------------------------------------------------------------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session["logged_in"] = True
            next_path = request.args.get("next") or url_for("dashboard")
            return redirect(next_path)
        error = "Incorrect username or password."
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# Dashboard routes
# ---------------------------------------------------------------------------
@app.route("/")
@login_required
def dashboard():
    return render_template("dashboard.html")


@app.route("/calls")
@login_required
def get_calls():
    conn = get_db()
    rows = conn.execute(
        "SELECT id, employee, phone_number, date, time, call_type, status, duration, recording_path "
        "FROM calls ORDER BY date DESC, time DESC"
    ).fetchall()
    conn.close()

    result = []
    for r in rows:
        row = dict(r)
        recording_path = row.pop("recording_path")
        row["has_recording"] = recording_path is not None
        row["recording_url"] = (
            f"/api/recordings/{recording_path}" if recording_path else None
        )
        result.append(row)
    return jsonify(result)


@app.route("/reports")
@login_required
def reports():
    return render_template("reports.html")


@app.route("/employees")
@login_required
def employees():
    return render_template("employees.html")


@app.route("/calls-page")
@login_required
def calls_page():
    return render_template("calls.html")


# ---------------------------------------------------------------------------
# Employee management (admin adds real employees before rollout)
# ---------------------------------------------------------------------------
@app.route("/api/employees", methods=["GET"])
@login_required
def list_employees():
    conn = get_db()
    rows = conn.execute("SELECT id, name, created_at FROM employees ORDER BY name").fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/employees", methods=["POST"])
@login_required
def add_employee():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "name is required"}), 400

    conn = get_db()
    existing = conn.execute("SELECT * FROM employees WHERE LOWER(name) = LOWER(?)", (name,)).fetchone()
    if existing is not None:
        conn.close()
        return jsonify({"error": "an employee with this name already exists"}), 409

    conn.execute(
        "INSERT INTO employees (name, created_at) VALUES (?, ?)",
        (name, datetime.datetime.utcnow().isoformat()),
    )
    conn.commit()
    new_row = conn.execute("SELECT id, name, created_at FROM employees WHERE LOWER(name) = LOWER(?)", (name,)).fetchone()
    conn.close()
    return jsonify(dict(new_row)), 201


@app.route("/api/employees/<int:employee_id>", methods=["DELETE"])
@login_required
def delete_employee(employee_id):
    conn = get_db()
    conn.execute("DELETE FROM employees WHERE id = ?", (employee_id,))
    conn.commit()
    conn.close()
    return jsonify({"status": "deleted"})


# ---------------------------------------------------------------------------
# Device registration -- now requires the employee to already exist
# ---------------------------------------------------------------------------
@app.route("/api/devices/register", methods=["POST"])
def register_device():
    data = request.get_json(silent=True) or {}
    employee_name = (data.get("employee") or "").strip()
    device_id = (data.get("device_id") or "").strip()
    if not employee_name or not device_id:
        return jsonify({"error": "employee and device_id are required"}), 400

    employee = find_employee(employee_name)
    if employee is None:
        return jsonify({
            "error": f"'{employee_name}' is not a registered employee. "
                     f"Add them first via POST /api/employees, then try again."
        }), 400

    conn = get_db()
    row = conn.execute("SELECT * FROM devices WHERE device_id = ?", (device_id,)).fetchone()
    if row is not None:
        conn.close()
        return jsonify({"api_key": row["api_key"], "employee": row["employee"]})

    api_key = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO devices (employee, device_id, api_key, created_at) VALUES (?, ?, ?, ?)",
        (employee["name"], device_id, api_key, datetime.datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()
    return jsonify({"api_key": api_key, "employee": employee["name"]})


# ---------------------------------------------------------------------------
# Call log sync
# ---------------------------------------------------------------------------
@app.route("/api/calls/sync", methods=["POST"])
def sync_calls():
    device, err = require_api_key()
    if err:
        return err

    data = request.get_json(silent=True) or {}
    incoming_calls = data.get("calls") or []

    synced = 0
    skipped = 0
    now = datetime.datetime.utcnow().isoformat()
    conn = get_db()
    for c in incoming_calls:
        native_id = str(c.get("native_id", ""))
        phone_number = str(c.get("phone_number", ""))
        epoch_ms = c.get("epoch_ms")
        duration = int(c.get("duration") or 0)
        call_type_raw = c.get("call_type", "")

        dt = datetime.datetime.fromtimestamp(epoch_ms / 1000.0) if epoch_ms else datetime.datetime.utcnow()
        date_str = dt.strftime("%Y-%m-%d")
        time_str = dt.strftime("%H:%M")
        display_type, status = call_type_and_status(call_type_raw, duration)

        try:
            conn.execute(
                """INSERT INTO calls (employee, phone_number, date, time, call_type, status,
                   duration, device_id, native_id, epoch_ms, recording_path, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)""",
                (device["employee"], phone_number, date_str, time_str, display_type, status,
                 duration, device["device_id"], native_id, epoch_ms, now),
            )
            synced += 1
        except sqlite3.IntegrityError:
            skipped += 1
    conn.commit()
    conn.close()
    return jsonify({"synced": synced, "skipped_duplicates": skipped})


# ---------------------------------------------------------------------------
# Recording upload
# ---------------------------------------------------------------------------
@app.route("/api/recordings/upload", methods=["POST"])
def upload_recording():
    device, err = require_api_key()
    if err:
        return err

    native_id = request.form.get("native_id")
    file = request.files.get("file")
    if not native_id or file is None:
        return jsonify({"error": "native_id and file are required"}), 400

    conn = get_db()
    row = conn.execute(
        "SELECT * FROM calls WHERE device_id = ? AND native_id = ?",
        (device["device_id"], native_id),
    ).fetchone()
    if row is None:
        conn.close()
        return jsonify({"status": "unmatched", "error": "no matching call found"}), 404

    ext = os.path.splitext(file.filename or "")[1] or ".m4a"
    filename = f"{device['device_id']}_{native_id}{ext}"
    filepath = os.path.join(RECORDINGS_DIR, filename)
    file.save(filepath)

    conn.execute("UPDATE calls SET recording_path = ? WHERE id = ?", (filename, row["id"]))
    conn.commit()
    conn.close()
    return jsonify({"status": "matched", "call_id": row["id"]})


@app.route("/api/recordings/<path:filename>")
@login_required
def get_recording(filename):
    return send_from_directory(RECORDINGS_DIR, filename)


# ---------------------------------------------------------------------------
# Admin: wipe test data before rolling out to real phones
# ---------------------------------------------------------------------------
@app.route("/api/admin/reset", methods=["POST"])
@login_required
def admin_reset():
    """
    Clears calls (and recording files) so you can start clean before giving
    phones to real sales staff. Pass {"wipe_devices": true} in the JSON body
    to also forget every registered phone/API key (each phone will then need
    to tap 'Save & Register Device' again). Employees are never touched here --
    manage them via /api/employees.
    """
    data = request.get_json(silent=True) or {}
    wipe_devices = bool(data.get("wipe_devices", False))

    conn = get_db()
    conn.execute("DELETE FROM calls")
    if wipe_devices:
        conn.execute("DELETE FROM devices")
    conn.commit()
    conn.close()

    for f in os.listdir(RECORDINGS_DIR):
        try:
            os.remove(os.path.join(RECORDINGS_DIR, f))
        except OSError:
            pass

    return jsonify({"status": "reset", "wiped_devices": wipe_devices})


if __name__ == "__main__":
    app.run(debug=False, host="127.0.0.1", port=5000)