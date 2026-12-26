"""
Noor POS - self-hosted pharmacy point of sale.
Everything runs on your own machine/server: Flask + SQLite, no cloud calls,
no telemetry, no external scripts/fonts/CDNs, no licence server.
"""
import csv
import datetime as dt
import io
import os
import secrets
import shutil
import socket
import sqlite3
import tempfile
import time
import calendar
import base64
import sys
import json
import math
from functools import wraps

from flask import (Flask, Response, abort, flash, g, jsonify, redirect,
                   render_template, request, send_file, session, url_for)
import textwrap
import io
import receipt_image
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
import mimetypes
import re

import drug_library
import medicine_catalogue
import threading
from reference_files import open_reference_text, resolve_reference

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = ImageDraw = ImageFont = None

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("NOOR_DATA", os.path.join(BASE, "data"))
os.makedirs(os.path.join(DATA, "backups"), exist_ok=True)
DB_PATH = os.path.join(DATA, "noor.db")
KEY_PATH = os.path.join(DATA, "secret.key")

# ----------------------------------------------------------------- app setup
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 40 * 1024 * 1024  # item CSV import up to 40 MB; every other upload is limited to 12 MB below


@app.before_request
def _limit_upload_size():
    if request.content_length and request.content_length > 12 * 1024 * 1024 and request.path != "/items/import":
        return ("Upload too large (maximum 12 MB).", 413)

@app.route("/internal/health")
def app_instance_health():
    token = os.environ.get("NOOR_INSTANCE_TOKEN", "")
    if not token or request.remote_addr not in ("127.0.0.1", "::1"):
        abort(404)
    return Response(status=204, headers={"X-Noor-Instance": token})

if not os.path.exists(KEY_PATH):
    with open(KEY_PATH, "w") as f:
        f.write(secrets.token_hex(32))
    try:
        os.chmod(KEY_PATH, 0o600)
    except OSError:
        pass
app.secret_key = open(KEY_PATH).read().strip()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  PERMANENT_SESSION_LIFETIME=dt.timedelta(hours=12))

# ---------------------------------------------------------------- permissions
PERMS = {
    "dashboard.view": "View dashboard",
    "items.view": "View items", "items.edit": "Add / edit items",
    "parties.view": "View customers & suppliers",
    "parties.edit": "Add / edit customers & suppliers",
    "pos.sell": "Make sales (till)", "pos.discount": "Give discounts",
    "pos.controlled": "Sell controlled / narcotic drugs",
    "sales.view": "View sales history", "sales.return": "Customer returns",
    "purchase.view": "View purchases", "purchase.create": "Create purchases",
    "purchase.return": "Supplier returns",
    "stock.view": "View stock", "stock.adjust": "Stock adjustments",
    "cash.view": "View cash book", "cash.post": "Post receipts / payments / expenses",
    "reports.view": "View reports", "reports.profit": "See cost & profit figures",
    "narcotics.view": "View narcotics register",
    "audit.view": "View audit log", "users.manage": "Manage users & roles",
    "settings.manage": "Change settings", "backup.manage": "Download backups",
    "warehouse.manage": "Manage warehouses and transfers", "accounts.manage": "Manage chart of accounts and journals",
    "quotes.manage": "Manage quotations", "orders.manage": "Manage purchase orders",
    "barcode.print": "Print barcode labels",
    "clinical.view": "View and document patient clinical records",
    "clinical.review": "Independently review clinical records",
    "pos.counter.manage": "Open and close POS cash counters",
    "pos.hold": "Hold and restore unfinished sales",
    "advance.manage": "Record and apply customer advance payments",
    "opening_stock.manage": "Post opening stock vouchers",
    "chat.use": "Use internal staff chat",
    "dashboard.design": "Customize dashboard widgets",
    "jv.sale.manage": "Manage JV Sale settlement register",
    "pos.discount.unlimited": "Give discounts above the configured limits",
    "pos.price_override": "Override the unit price at the till",
    "pos.below_cost": "Sell below cost price",
    "pos.override_alerts": "Override critical clinical safety alerts at the till",
    "sales.void": "Void invoices and approve late returns",
    "clinical.rules": "Create and approve clinical screening rules",
}
ROLES = ["Admin", "Manager", "Pharmacist", "Cashier", "Store Keeper", "Accountant"]
_all = list(PERMS)
DEFAULT_ROLE_PERMS = {
    "Admin": _all,
    "Manager": [p for p in _all if p not in ("users.manage", "settings.manage")],
    "Pharmacist": ["dashboard.view", "items.view", "parties.view", "pos.sell", "pos.discount",
                   "pos.controlled", "sales.view", "sales.return", "stock.view",
                   "narcotics.view", "reports.view", "clinical.view"],
    "Cashier": ["dashboard.view", "items.view", "parties.view", "pos.sell", "sales.view"],
    "Store Keeper": ["items.view", "items.edit", "parties.view", "purchase.view",
                     "purchase.create", "purchase.return", "stock.view", "stock.adjust"],
    "Accountant": ["dashboard.view", "parties.view", "parties.edit", "sales.view",
                   "purchase.view", "cash.view", "cash.post", "reports.view", "reports.profit"],
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, full_name TEXT,
  password_hash TEXT NOT NULL, role TEXT NOT NULL, active INTEGER DEFAULT 1,
  created_at TEXT);
CREATE TABLE IF NOT EXISTS role_perms(role TEXT, perm TEXT, PRIMARY KEY(role, perm));
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS items(
  id INTEGER PRIMARY KEY, code TEXT UNIQUE, barcode TEXT, name TEXT NOT NULL,
  generic TEXT, manufacturer TEXT, category TEXT, unit TEXT DEFAULT 'pcs', pack_size REAL NOT NULL DEFAULT 1,
  cost REAL DEFAULT 0, price REAL DEFAULT 0, reorder INTEGER DEFAULT 0,
  controlled INTEGER DEFAULT 0, rx INTEGER DEFAULT 0, active INTEGER DEFAULT 1);
CREATE INDEX IF NOT EXISTS ix_items_barcode ON items(barcode);
CREATE TABLE IF NOT EXISTS batches(
  id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES items(id),
  batch_no TEXT, expiry TEXT, qty REAL DEFAULT 0, cost REAL DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_batches_item ON batches(item_id);
CREATE TABLE IF NOT EXISTS parties(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT DEFAULT 'customer',
  phone TEXT, address TEXT, credit_limit REAL DEFAULT 0, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS ledger(
  id INTEGER PRIMARY KEY, party_id INTEGER NOT NULL REFERENCES parties(id),
  date TEXT, ref_type TEXT, ref_id INTEGER, debit REAL DEFAULT 0,
  credit REAL DEFAULT 0, note TEXT);
CREATE INDEX IF NOT EXISTS ix_ledger_party ON ledger(party_id);
CREATE TABLE IF NOT EXISTS sales(
  id INTEGER PRIMARY KEY, inv_no TEXT, date TEXT, ts TEXT, party_id INTEGER,
  user_id INTEGER, subtotal REAL, discount REAL, tax_pct REAL, tax REAL,
  total REAL, paid REAL, method TEXT, patient TEXT, doctor TEXT, rx_no TEXT, note TEXT,
  print_style TEXT DEFAULT 'Thermal');
CREATE TABLE IF NOT EXISTS sale_lines(
  id INTEGER PRIMARY KEY, sale_id INTEGER REFERENCES sales(id), item_id INTEGER,
  batch_id INTEGER, qty REAL, price REAL, cost REAL, returned_qty REAL DEFAULT 0,
  pack_size REAL NOT NULL DEFAULT 1, discount_pct REAL NOT NULL DEFAULT 0, discount_amount REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sale_returns(
  id INTEGER PRIMARY KEY, sale_id INTEGER, date TEXT, user_id INTEGER,
  total REAL, mode TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS purchases(
  id INTEGER PRIMARY KEY, pur_no TEXT, date TEXT, party_id INTEGER, supplier_inv TEXT,
  user_id INTEGER, subtotal REAL, discount REAL, total REAL, paid REAL, note TEXT,
  print_style TEXT DEFAULT 'Thermal');
CREATE TABLE IF NOT EXISTS purchase_lines(
  id INTEGER PRIMARY KEY, purchase_id INTEGER REFERENCES purchases(id), item_id INTEGER,
  batch_id INTEGER, qty REAL, cost REAL);
CREATE TABLE IF NOT EXISTS purchase_returns(
  id INTEGER PRIMARY KEY, date TEXT, party_id INTEGER, user_id INTEGER,
  total REAL, mode TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS stock_adjustments(
  id INTEGER PRIMARY KEY, date TEXT, user_id INTEGER, item_id INTEGER,
  batch_id INTEGER, qty_change REAL, reason TEXT);
CREATE TABLE IF NOT EXISTS cash_book(
  id INTEGER PRIMARY KEY, date TEXT, kind TEXT, amount REAL, party_id INTEGER,
  ref TEXT, note TEXT, user_id INTEGER);
CREATE TABLE IF NOT EXISTS narcotics_log(
  id INTEGER PRIMARY KEY, date TEXT, sale_id INTEGER, item_id INTEGER, batch_id INTEGER,
  qty REAL, patient TEXT, doctor TEXT, rx_no TEXT, user_id INTEGER);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY, ts TEXT, username TEXT, action TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS clinical_profiles(party_id INTEGER PRIMARY KEY REFERENCES parties(id), age REAL, weight_kg REAL, pregnant INTEGER DEFAULT 0, conditions TEXT, notes TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS clinical_allergies(id INTEGER PRIMARY KEY, party_id INTEGER NOT NULL REFERENCES parties(id), substance TEXT NOT NULL, reaction TEXT, severity TEXT NOT NULL DEFAULT 'unknown', status TEXT NOT NULL DEFAULT 'unverified', source TEXT, note TEXT, recorded_at TEXT NOT NULL, recorded_by_id INTEGER NOT NULL REFERENCES users(id), recorded_by TEXT, reviewed_at TEXT, reviewed_by_id INTEGER REFERENCES users(id), reviewed_by TEXT);
CREATE TABLE IF NOT EXISTS clinical_medications(id INTEGER PRIMARY KEY, party_id INTEGER NOT NULL REFERENCES parties(id), medicine_name TEXT NOT NULL, strength TEXT, formulation TEXT, route TEXT, directions TEXT, indication TEXT, status TEXT NOT NULL DEFAULT 'current', source TEXT NOT NULL DEFAULT 'patient-reported', prescriber TEXT, started_on TEXT, stopped_on TEXT, note TEXT, recorded_at TEXT NOT NULL, recorded_by_id INTEGER REFERENCES users(id));
CREATE TABLE IF NOT EXISTS clinical_encounters(id INTEGER PRIMARY KEY, party_id INTEGER NOT NULL REFERENCES parties(id), occurred_at TEXT NOT NULL, encounter_type TEXT NOT NULL, presenting_concern TEXT NOT NULL, patient_report TEXT, observations TEXT, professional_assessment TEXT, action_taken TEXT, referral TEXT, followup_date TEXT, followup_reason TEXT, consent_status TEXT NOT NULL DEFAULT 'not-recorded', review_reference TEXT, checklist_json TEXT NOT NULL DEFAULT '{}', review_status TEXT NOT NULL DEFAULT 'draft', created_by_id INTEGER NOT NULL REFERENCES users(id), created_by TEXT, reviewed_by_id INTEGER REFERENCES users(id), reviewed_by TEXT, reviewed_at TEXT);
CREATE TABLE IF NOT EXISTS clinical_followups(id INTEGER PRIMARY KEY, party_id INTEGER NOT NULL REFERENCES parties(id), encounter_id INTEGER REFERENCES clinical_encounters(id), due_date TEXT NOT NULL, reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', outcome TEXT, created_at TEXT NOT NULL, created_by_id INTEGER REFERENCES users(id), completed_at TEXT, completed_by_id INTEGER REFERENCES users(id));
CREATE TABLE IF NOT EXISTS clinical_events(id INTEGER PRIMARY KEY, party_id INTEGER NOT NULL REFERENCES parties(id), record_type TEXT NOT NULL, record_id INTEGER NOT NULL, event_type TEXT NOT NULL, from_state TEXT, to_state TEXT, reason TEXT, actor_id INTEGER REFERENCES users(id), actor_name TEXT NOT NULL, occurred_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS clinical_prescriptions(id INTEGER PRIMARY KEY, party_id INTEGER NOT NULL REFERENCES parties(id), rx_number TEXT, prescriber TEXT, prescribed_on TEXT, medicine_text TEXT NOT NULL, directions TEXT, quantity TEXT, refills INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'received', notes TEXT, created_by_id INTEGER REFERENCES users(id), verified_by_id INTEGER REFERENCES users(id), handed_over_at TEXT, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_clin_rx_party ON clinical_prescriptions(party_id,id DESC);
CREATE INDEX IF NOT EXISTS ix_clin_allergy_party ON clinical_allergies(party_id,id DESC);
CREATE INDEX IF NOT EXISTS ix_clin_med_party ON clinical_medications(party_id,status,id DESC);
CREATE INDEX IF NOT EXISTS ix_clin_enc_party ON clinical_encounters(party_id,id DESC);
CREATE INDEX IF NOT EXISTS ix_clin_follow_due ON clinical_followups(status,due_date);
CREATE INDEX IF NOT EXISTS ix_clin_event_party ON clinical_events(party_id,id DESC);
CREATE TABLE IF NOT EXISTS clinical_vitals(
 id INTEGER PRIMARY KEY, party_id INTEGER NOT NULL REFERENCES parties(id),
 measured_at TEXT NOT NULL, height_cm REAL, weight_kg REAL, temperature_c REAL,
 systolic_bp INTEGER, diastolic_bp INTEGER, pulse_bpm INTEGER, respiratory_rate INTEGER,
 oxygen_saturation REAL, glucose_value REAL, glucose_unit TEXT, measurement_context TEXT,
 source TEXT NOT NULL DEFAULT 'measured-in-pharmacy', note TEXT,
 recorded_by_id INTEGER REFERENCES users(id), recorded_by TEXT);
CREATE INDEX IF NOT EXISTS ix_clin_vitals_party ON clinical_vitals(party_id,measured_at DESC);
CREATE TABLE IF NOT EXISTS clinical_immunizations(
 id INTEGER PRIMARY KEY, party_id INTEGER NOT NULL REFERENCES parties(id),
 vaccine_name TEXT NOT NULL, dose_label TEXT, administered_on TEXT,
 provider TEXT, lot_number TEXT, site TEXT, source TEXT NOT NULL DEFAULT 'patient-reported',
 status TEXT NOT NULL DEFAULT 'reported', note TEXT, recorded_at TEXT NOT NULL,
 recorded_by_id INTEGER REFERENCES users(id), recorded_by TEXT);
CREATE INDEX IF NOT EXISTS ix_clin_immun_party ON clinical_immunizations(party_id,administered_on DESC);
"""
DEFAULT_SETTINGS = {
    "shop_name": "Noor Pharmacy", "address": "", "phone": "", "drug_license": "",
    "currency": "Rs", "tax_pct": "0", "receipt_footer": "Thank you. Get well soon.",
    "print_style_sale": "Thermal", "print_style_purchase": "Thermal",
    "print_copies": "1", "auto_print_sale": "1",
    "printer_name": "", "printer_mode": "raw", "printer_dots": "576", "printer_cut": "0", "printer_feed": "2",
    "near_expiry_days": "90", "max_line_discount_pct": "10", "max_invoice_discount_pct": "10",
    "duplicate_window_days": "7", "refill_early_days": "3", "return_window_days": "30",
    "screening_enabled": "1", "library_screening": "1",
    "allow_negative_stock": "0",
    "whatsapp_share_mode": "text",
    "whatsapp_sales_template": "*{shop_name} - Sales Receipt*\nInvoice: {invoice_no}\nCustomer: {customer}\nDate: {date}\n\n*Items:*\n{items}\n\nSubtotal: {subtotal}\nDiscount: {discount}\nTax: {tax}\n*Total: {currency} {total}*\nPaid: {paid}\nBalance: {balance}\n\nThank you for shopping with {shop_name}.",
    "whatsapp_clinical_template": "*{shop_name} - Clinical Patient Bill*\nPatient: {patient}\nBill / Invoice: {invoice_no}\nDate: {date}\nTotal: Rs. {total}\n\nThank you. Please keep this bill number for your records.",
}


class ApiError(Exception):
    pass


# ------------------------------------------------------------------ database
def get_db():
    if "db" not in g:
        c = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        g.db = c
    return g.db


@app.teardown_appcontext
def close_db(_e):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _sql_args(args):
    # Accept both Q1(sql, value) and Q1(sql, (value,)) forms for maintenance helpers.
    if len(args) == 1 and isinstance(args[0], (tuple, list)):
        return tuple(args[0])
    return args


def Q(sql, *a):
    return get_db().execute(sql, _sql_args(a)).fetchall()


def Q1(sql, *a):
    return get_db().execute(sql, _sql_args(a)).fetchone()


def X(sql, *a):
    return get_db().execute(sql, _sql_args(a))


class tx:
    """with tx(): ... -> BEGIN IMMEDIATE / COMMIT (ROLLBACK on error)."""
    def __enter__(self):
        get_db().execute("BEGIN IMMEDIATE")

    def __exit__(self, et, ev, tb):
        get_db().execute("ROLLBACK" if et else "COMMIT")
        return False


def init_db():
    c = sqlite3.connect(DB_PATH, isolation_level=None)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript(SCHEMA)
    # Safe additive migrations for databases created by earlier NOOR POS builds.
    for table, column, definition in (
        ("sales", "print_style", "TEXT DEFAULT 'Thermal'"),
        ("purchases", "print_style", "TEXT DEFAULT 'Thermal'"),
        ("items", "pack_size", "REAL NOT NULL DEFAULT 1"),
        ("sale_lines", "pack_size", "REAL NOT NULL DEFAULT 1"),
        ("sale_lines", "discount_pct", "REAL NOT NULL DEFAULT 0"),
        ("sale_lines", "discount_amount", "REAL NOT NULL DEFAULT 0"),
    ):
        cols = {r[1] for r in c.execute("PRAGMA table_info(%s)" % table)}
        if column not in cols:
            c.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, column, definition))
    if not c.execute("SELECT 1 FROM role_perms LIMIT 1").fetchone():
        for role, perms in DEFAULT_ROLE_PERMS.items():
            c.executemany("INSERT INTO role_perms VALUES(?,?)", [(role, p) for p in perms])
    # Add newly introduced default permissions without overwriting role customizations.
    c.execute("INSERT OR IGNORE INTO role_perms(role,perm) VALUES('Pharmacist','clinical.view')")
    # Additional workflow permissions are additive and do not replace existing role customizations.
    for role, perm in (("Admin","pos.counter.manage"),("Manager","pos.counter.manage"),
                       ("Admin","pos.hold"),("Manager","pos.hold"),("Cashier","pos.hold"),
                       ("Admin","advance.manage"),("Manager","advance.manage"),("Accountant","advance.manage"),
                       ("Admin","opening_stock.manage"),("Manager","opening_stock.manage"),("Store Keeper","opening_stock.manage"),
                       ("Admin","chat.use"),("Manager","chat.use"),("Pharmacist","chat.use"),("Cashier","chat.use"),("Store Keeper","chat.use"),("Accountant","chat.use"),
                       ("Admin","dashboard.design"),("Manager","dashboard.design"),
                       ("Admin","jv.sale.manage"),("Manager","jv.sale.manage"),("Accountant","jv.sale.manage")):
        c.execute("INSERT OR IGNORE INTO role_perms(role,perm) VALUES(?,?)", (role,perm))
    for k, v in DEFAULT_SETTINGS.items():
        c.execute("INSERT OR IGNORE INTO settings VALUES(?,?)", (k, v))
    c.close()


_backup_lock = threading.Lock()
_backup_scheduler_started = False


def _backup_options():
    """Read backup options without relying on Flask request/app context."""
    values = {}
    try:
        con = sqlite3.connect(DB_PATH, timeout=10)
        values = dict(con.execute("SELECT key,value FROM settings WHERE key IN ('backup_dir','backup_interval_hours','backup_retention')").fetchall())
        con.close()
    except sqlite3.Error:
        pass
    folder = os.path.abspath(os.path.expanduser(values.get("backup_dir") or os.path.join(DATA, "backups")))
    try:
        interval = max(1, min(24, int(values.get("backup_interval_hours", "6"))))
    except (TypeError, ValueError):
        interval = 6
    try:
        retention = max(7, min(365, int(values.get("backup_retention", "30"))))
    except (TypeError, ValueError):
        retention = 30
    return folder, interval, retention


def _remove_backup_temp(path, attempts=8, delay=0.25):
    """Best-effort Windows-safe cleanup for a temporary SQLite backup."""
    for attempt in range(attempts):
        try:
            if os.path.exists(path):
                os.remove(path)
            return
        except PermissionError:
            if attempt + 1 < attempts:
                time.sleep(delay * (attempt + 1))
        except FileNotFoundError:
            return
        except OSError as exc:
            print("NOOR POS backup cleanup warning: %s" % exc, flush=True)
            return
    if os.path.exists(path):
        print("NOOR POS backup cleanup warning: temporary file remains: %s" % path, flush=True)


def create_verified_backup():
    """Create and verify an online SQLite backup; close all handles before publishing."""
    if not os.path.isfile(DB_PATH):
        raise RuntimeError("The NOOR POS database was not found.")
    with _backup_lock:
        folder, _interval, retention = _backup_options()
        os.makedirs(folder, exist_ok=True)
        # Include microseconds to avoid same-second filename collisions.
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        final_path = os.path.join(folder, "noor-%s.db" % stamp)
        fd, temp_path = tempfile.mkstemp(prefix=".noor-backup-", suffix=".tmp", dir=folder)
        os.close(fd)
        src = dst = None
        published = False
        try:
            # sqlite3.Connection's context manager commits/rolls back; it does NOT
            # close the connection. Explicit close is essential on Windows before
            # os.replace() or os.remove() can operate on the database file.
            src = sqlite3.connect(DB_PATH, timeout=30)
            dst = sqlite3.connect(temp_path, timeout=30)
            src.backup(dst, pages=256, sleep=0.05)
            result = dst.execute("PRAGMA integrity_check").fetchone()
            if not result or result[0] != "ok":
                raise RuntimeError("Backup integrity verification failed: %s" % (result[0] if result else "no result"))
            dst.close()
            dst = None
            src.close()
            src = None

            # Antivirus/indexing software can briefly hold a new file. Retry only
            # transient Windows permission failures; never delete an existing backup.
            last_error = None
            for attempt in range(8):
                try:
                    os.replace(temp_path, final_path)
                    published = True
                    break
                except PermissionError as exc:
                    last_error = exc
                    if attempt < 7:
                        time.sleep(0.25 * (attempt + 1))
            if not published:
                raise RuntimeError("Windows is still locking the verified backup file. Close backup/file-preview tools and retry. Details: %s" % last_error)

            # Retain only NOOR-generated database backups; leave unrelated files untouched.
            backups = sorted((os.path.join(folder, n) for n in os.listdir(folder)
                              if n.startswith("noor-") and n.endswith(".db") and os.path.isfile(os.path.join(folder, n))),
                             key=os.path.getmtime, reverse=True)
            for old in backups[retention:]:
                try:
                    os.remove(old)
                except OSError as exc:
                    print("NOOR POS backup retention warning for %s: %s" % (old, exc), flush=True)
            return final_path
        finally:
            # Close any connection left open after an exception before cleanup.
            for con in (dst, src):
                if con is not None:
                    try:
                        con.close()
                    except Exception:
                        pass
            if not published:
                _remove_backup_temp(temp_path)


def auto_backup(force=False):
    """Run a backup when due; safe to call at startup or from the scheduler."""
    folder, interval, _retention = _backup_options()
    os.makedirs(folder, exist_ok=True)
    existing = [os.path.join(folder, n) for n in os.listdir(folder)
                if n.startswith("noor-") and n.endswith(".db") and os.path.isfile(os.path.join(folder, n))]
    latest = max((os.path.getmtime(x) for x in existing), default=0)
    if force or not latest or time.time() - latest >= interval * 3600:
        return create_verified_backup()
    return None


def _backup_scheduler():
    while True:
        try:
            auto_backup()
        except Exception as exc:
            # Keep the service alive; the failure is visible in the server log.
            print("NOOR POS automatic backup warning: %s" % exc, flush=True)
        time.sleep(60)


def start_backup_scheduler():
    global _backup_scheduler_started
    if not _backup_scheduler_started:
        _backup_scheduler_started = True
        threading.Thread(target=_backup_scheduler, name="NoorBackupScheduler", daemon=True).start()


# ------------------------------------------------------------------- helpers
def today():
    return dt.date.today().isoformat()


def now():
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def r2(x):
    return round(float(x or 0) + 1e-9, 2)


def num(v, default=0.0):
    try:
        x = float(str(v).replace(",", "").strip())
        return x if math.isfinite(x) else default
    except (TypeError, ValueError):
        return default


def parse_expiry(s):
    s = (s or "").strip()
    if not s:
        return None
    try:
        if len(s) == 7:
            y, m = int(s[:4]), int(s[5:7])
            return dt.date(y, m, calendar.monthrange(y, m)[1]).isoformat()
        return dt.date.fromisoformat(s).isoformat()
    except ValueError:
        raise ApiError("Bad expiry date: %s" % s)


def incoming_expiry(value, item):
    """Expiry for stock being received: never in the past; compulsory for medicines."""
    exp = parse_expiry(value)
    if exp and exp < today():
        raise ApiError("%s: expiry %s has already passed." % (item["name"], exp))
    if not exp and (item["generic"] or item["rx"] or item["controlled"]):
        raise ApiError("%s: enter the expiry date." % item["name"])
    return exp


def setting(key, default=None):
    """Return a saved setting, falling back to the configured or caller default."""
    r = Q1("SELECT value FROM settings WHERE key=?", key)
    if r:
        return r["value"]
    if key in DEFAULT_SETTINGS:
        return DEFAULT_SETTINGS[key]
    return "" if default is None else default


def audit(action, detail=""):
    u = g.get("user")
    X("INSERT INTO audit_log(ts,username,action,detail) VALUES(?,?,?,?)",
      now(), u["username"] if u else "-", action, detail)


def party_balance(pid):
    r = Q1("SELECT COALESCE(SUM(debit),0)-COALESCE(SUM(credit),0) b FROM ledger WHERE party_id=?", pid)
    return r2(r["b"])


def ledger_add(pid, ref_type, ref_id, debit=0, credit=0, note=""):
    if pid and (debit or credit):
        X("INSERT INTO ledger(party_id,date,ref_type,ref_id,debit,credit,note) VALUES(?,?,?,?,?,?,?)",
          pid, today(), ref_type, ref_id, r2(debit), r2(credit), note)


def cash_add(kind, amount, party_id=None, ref="", note=""):
    """amount > 0 = cash in, < 0 = cash out; attach movement to an open till when available."""
    if amount:
        session_row = Q1("SELECT id FROM pos_counter_sessions WHERE user_id=? AND status='Open' ORDER BY id DESC LIMIT 1", g.user["id"]) if g.get("user") else None
        session_id = session_row["id"] if session_row else None
        X("INSERT INTO cash_book(date,kind,amount,party_id,ref,note,user_id,counter_session_id) VALUES(?,?,?,?,?,?,?,?)",
          today(), kind, r2(amount), party_id, ref, note, g.user["id"], session_id)


# ---------------------------------------------------------------------- auth
FAILS = {}


def has(perm):
    u = g.get("user")
    if not u:
        return False
    if u["role"] == "Admin":
        return True
    if "perms" not in g:
        g.perms = {r["perm"] for r in Q("SELECT perm FROM role_perms WHERE role=?", u["role"])}
    return perm in g.perms


def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if not g.get("user"):
            return redirect(url_for("login", next=request.path))
        return f(*a, **k)
    return w


def perm_required(perm):
    def deco(f):
        @wraps(f)
        def w(*a, **k):
            if not g.get("user"):
                if request.path.startswith("/api/"):
                    return jsonify(error="Not logged in"), 401
                return redirect(url_for("login", next=request.path))
            if not has(perm):
                if request.path.startswith("/api/"):
                    return jsonify(error="Permission denied"), 403
                abort(403)
            return f(*a, **k)
        return w
    return deco


@app.before_request
def load_user():
    g.user = None
    if request.endpoint in ("static", "app_instance_health"):
        return
    if not Q1("SELECT 1 FROM users LIMIT 1") and request.endpoint != "setup":
        return redirect(url_for("setup"))
    uid = session.get("uid")
    if uid:
        u = Q1("SELECT * FROM users WHERE id=? AND active=1", uid)
        if u:
            g.user = u
        else:
            session.clear()
    if request.method == "POST":
        tok = request.form.get("_csrf") or request.headers.get("X-CSRF")
        if not tok or tok != session.get("csrf"):
            abort(400, "Bad or missing CSRF token. Reload the page and try again.")


@app.context_processor
def inject():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    cfg = {r["key"]: r["value"] for r in Q("SELECT key,value FROM settings")}
    return dict(has=has, user=g.get("user"), csrf=session["csrf"], cfg=cfg, PERMS=PERMS, today=today(), software_version=os.environ.get("NOOR_VERSION", "Development"))


@app.after_request
def headers(resp):
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'"
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.errorhandler(ApiError)
def api_error(e):
    if request.path.startswith("/api/"):
        return jsonify(error=str(e)), 400
    flash(str(e), "err")
    return redirect(request.referrer or url_for("dashboard"))


@app.errorhandler(403)
def forbidden(_e):
    return render_template("msg.html", title="Not allowed",
                           msg="Your role does not have permission for this."), 403


@app.route("/setup", methods=["GET", "POST"])
def setup():
    if Q1("SELECT 1 FROM users LIMIT 1"):
        return redirect(url_for("login"))
    if request.method == "POST":
        un, pw = request.form["username"].strip(), request.form["password"]
        if not un or len(pw) < 8:
            flash("Username required and password must be at least 8 characters.", "err")
        else:
            X("INSERT INTO users(username,full_name,password_hash,role,created_at) VALUES(?,?,?,?,?)",
              un, request.form.get("full_name", ""), generate_password_hash(pw), "Admin", now())
            X("INSERT OR REPLACE INTO settings VALUES('shop_name',?)",
              request.form.get("shop_name") or "Noor Pharmacy")
            flash("Admin account created. Please log in.", "ok")
            return redirect(url_for("login"))
    return render_template("setup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        un = request.form["username"].strip().lower()
        recent = [t for t in FAILS.get(un, []) if time.time() - t < 300]
        FAILS[un] = recent
        if len(recent) >= 5:
            flash("Too many failed attempts. Wait 5 minutes.", "err")
            return render_template("login.html")
        u = Q1("SELECT * FROM users WHERE lower(username)=? AND active=1", un)
        if u and check_password_hash(u["password_hash"], request.form["password"]):
            session.clear()
            session["uid"] = u["id"]
            session["csrf"] = secrets.token_hex(16)
            session.permanent = True
            g.user = u
            audit("login")
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") and "\\" not in nxt else url_for("dashboard"))
        FAILS[un].append(time.time())
        flash("Wrong username or password.", "err")
    return render_template("login.html")


@app.route("/logout")
def logout():
    if g.get("user"):
        audit("logout")
    session.clear()
    return redirect(url_for("login"))


@app.route("/password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        if not check_password_hash(g.user["password_hash"], request.form["old"]):
            flash("Current password is wrong.", "err")
        elif len(request.form["new"]) < 8:
            flash("New password must be at least 8 characters.", "err")
        else:
            X("UPDATE users SET password_hash=? WHERE id=?",
              generate_password_hash(request.form["new"]), g.user["id"])
            audit("password changed")
            flash("Password changed.", "ok")
            return redirect(url_for("dashboard"))
    return render_template("password.html")


# ----------------------------------------------------------------- dashboard
@app.route("/")
@perm_required("dashboard.view")
def dashboard():
    t, m = today(), today()[:7]
    s = lambda sql, *a: (Q1(sql, *a)[0] or 0)
    d = dict(
        today_sales=s("SELECT SUM(total) FROM sales WHERE date=? AND COALESCE(status,'posted')<>'voided'", t),
        today_count=s("SELECT COUNT(*) FROM sales WHERE date=? AND COALESCE(status,'posted')<>'voided'", t),
        month_sales=s("SELECT SUM(total) FROM sales WHERE substr(date,1,7)=? AND COALESCE(status,'posted')<>'voided'", m),
        cash_balance=s("SELECT SUM(amount) FROM cash_book"),
        low=len(Q("SELECT i.id FROM items i LEFT JOIN batches b ON b.item_id=i.id AND (b.expiry IS NULL OR b.expiry>=?) "
                  "WHERE i.active=1 GROUP BY i.id HAVING COALESCE(SUM(b.qty),0)<=i.reorder AND i.reorder>0", t)),
        exp30=s("SELECT COUNT(*) FROM batches WHERE qty>0 AND expiry>=? AND expiry<=?", t,
                (dt.date.today() + dt.timedelta(days=30)).isoformat()),
        expired=s("SELECT COUNT(*) FROM batches WHERE qty>0 AND expiry<?", t),
        receivable=s("SELECT SUM(b) FROM (SELECT SUM(debit)-SUM(credit) b FROM ledger GROUP BY party_id) WHERE b>0"),
        payable=-s("SELECT SUM(b) FROM (SELECT SUM(debit)-SUM(credit) b FROM ledger GROUP BY party_id) WHERE b<0"),
    )
    recent = Q("SELECT s.*, p.name pname FROM sales s LEFT JOIN parties p ON p.id=s.party_id ORDER BY s.id DESC LIMIT 8")
    pref=Q1("SELECT visible_metrics FROM dashboard_preferences WHERE user_id=?",g.user['id'])
    default_metrics=['today_sales','month_sales','cash_balance','low','exp30','expired','receivable','payable']
    try: visible_metrics=set(json.loads(pref['visible_metrics'])) if pref else set(default_metrics)
    except Exception: visible_metrics=set(default_metrics)
    return render_template("dashboard.html", d=d, recent=recent, visible_metrics=visible_metrics)


@app.route('/dashboards/<key>')
@login_required
def dashboard_view(key):
    names={
      'sales_dashboard_mw':'Sales Dashboard · Monthly',
      'sales_dashboard_cw':'Sales Dashboard · Weekly',
      'purchase_dashboard_mw':'Purchase Dashboard · Monthly',
      'purchase_dashboard_cw':'Purchase Dashboard · Weekly',
      'profit_dashboard':'Profit Dashboard',
      'expiry_dashboard':'Expiry Dashboard',
      'slow_moving_items':'Slow Moving Items',
    }
    if key not in names: abort(404)
    if not has('reports.view'): abort(403)
    title=names[key]; headers=[]; rows=[]; summary=[]
    if key in ('sales_dashboard_mw','purchase_dashboard_mw','profit_dashboard'):
        months=[]; today_date=dt.date.today()
        for offset in range(11,-1,-1):
            y=today_date.year; m=today_date.month-offset
            while m<=0: y-=1; m+=12
            while m>12: y+=1; m-=12
            months.append(f'{y:04d}-{m:02d}')
        if key=='sales_dashboard_mw':
            values={r['period']:float(r['amount'] or 0) for r in Q("SELECT substr(date,1,7) period,SUM(total) amount FROM sales WHERE COALESCE(status,'posted')<>'voided' GROUP BY substr(date,1,7)")}
            headers=['Month','Invoices','Sales']; rows=[(m, int(Q1("SELECT COUNT(*) FROM sales WHERE substr(date,1,7)=? AND COALESCE(status,'posted')<>'voided'",m)[0] or 0),r2(values.get(m,0))) for m in months]
            summary=[('12-month sales',r2(sum(r[2] for r in rows)))]
        elif key=='purchase_dashboard_mw':
            values={r['period']:float(r['amount'] or 0) for r in Q("SELECT substr(date,1,7) period,SUM(total) amount FROM purchases GROUP BY substr(date,1,7)")}
            headers=['Month','Purchase vouchers','Purchases']; rows=[(m,int(Q1("SELECT COUNT(*) FROM purchases WHERE substr(date,1,7)=?",m)[0] or 0),r2(values.get(m,0))) for m in months]
            summary=[('12-month purchases',r2(sum(r[2] for r in rows)))]
        else:
            q=Q("SELECT substr(s.date,1,7) period,SUM((l.qty-l.returned_qty)*l.price*CASE WHEN s.subtotal>0 THEN (s.subtotal-s.discount)/s.subtotal ELSE 1 END) revenue,SUM((l.qty-l.returned_qty)*l.cost) cost FROM sale_lines l JOIN sales s ON s.id=l.sale_id GROUP BY substr(s.date,1,7)")
            values={r['period']:r for r in q}
            headers=['Month','Net sales','Cost','Gross profit']; rows=[]
            for m in months:
                r=values.get(m); rev=float(r['revenue'] or 0) if r else 0; cost=float(r['cost'] or 0) if r else 0; rows.append((m,r2(rev),r2(cost),r2(rev-cost)))
            summary=[('12-month gross profit',r2(sum(r[3] for r in rows)))]
    elif key in ('sales_dashboard_cw','purchase_dashboard_cw'):
        is_sales=key=='sales_dashboard_cw'; table='sales' if is_sales else 'purchases'; amount='total'; title='Sales Dashboard · Weekly' if is_sales else 'Purchase Dashboard · Weekly'
        rows=Q(f"SELECT date({table}.date,'-' || ((CAST(strftime('%w',{table}.date) AS INTEGER)+6)%7) || ' days') week_start,COUNT(*) vouchers,SUM({amount}) amount FROM {table} WHERE date({table}.date)>=date('now','-84 days') GROUP BY week_start ORDER BY week_start")
        headers=['Week starting','Vouchers','Sales' if is_sales else 'Purchases']; rows=[(r['week_start'],r['vouchers'],r2(r['amount'])) for r in rows]
        summary=[('12-week total',r2(sum(r[2] for r in rows)))]
    elif key=='expiry_dashboard':
        rows=Q("SELECT i.name,b.batch_no,b.expiry,b.qty,b.qty*b.cost value,CASE WHEN b.expiry<? THEN 'Expired' WHEN b.expiry<=? THEN 'Due within 30 days' WHEN b.expiry<=? THEN 'Due within 90 days' ELSE 'Later' END status FROM batches b JOIN items i ON i.id=b.item_id WHERE b.qty>0 AND b.expiry IS NOT NULL AND b.expiry<=? ORDER BY b.expiry,i.name",today(),(dt.date.today()+dt.timedelta(days=30)).isoformat(),(dt.date.today()+dt.timedelta(days=90)).isoformat(),(dt.date.today()+dt.timedelta(days=365)).isoformat())
        headers=['Item','Batch','Expiry','Qty','Cost value','Status']; rows=[tuple(r) for r in rows]
        summary=[('Expired batches',sum(1 for r in rows if r[5]=='Expired')),('Batches due within 30 days',sum(1 for r in rows if r[5]=='Due within 30 days'))]
    else:
        rows=Q("SELECT i.code,i.name,COALESCE((SELECT SUM(b.qty) FROM batches b WHERE b.item_id=i.id),0) stock,(SELECT MAX(s.date) FROM sale_lines l JOIN sales s ON s.id=l.sale_id WHERE l.item_id=i.id) last_sold,COALESCE((SELECT SUM(l.qty-l.returned_qty) FROM sale_lines l JOIN sales s ON s.id=l.sale_id WHERE l.item_id=i.id AND s.date>=date('now','-90 days')),0) sold_90d FROM items i WHERE i.active=1 AND COALESCE((SELECT SUM(b.qty) FROM batches b WHERE b.item_id=i.id),0)>0 AND ((SELECT MAX(s.date) FROM sale_lines l JOIN sales s ON s.id=l.sale_id WHERE l.item_id=i.id) IS NULL OR (SELECT MAX(s.date) FROM sale_lines l JOIN sales s ON s.id=l.sale_id WHERE l.item_id=i.id)<date('now','-90 days')) ORDER BY last_sold IS NOT NULL,last_sold LIMIT 500")
        headers=['Code','Item','Stock','Last sold','Qty sold in last 90 days']; rows=[tuple(r) for r in rows]
        summary=[('Slow-moving / no recent sale items',len(rows))]
    return render_template('dashboard_detail.html',title=title,headers=headers,rows=rows,summary=summary,key=key)


# --------------------------------------------------------------------- items
def stock_of(item_id):
    return Q1("SELECT COALESCE(SUM(qty),0) FROM batches WHERE item_id=? AND (expiry IS NULL OR expiry>=?)",
              item_id, today())[0]


@app.route("/items")
@perm_required("items.view")
def items():
    q = request.args.get("q", "").strip()
    like = "%" + q + "%"
    noprice = request.args.get("noprice") == "1"
    page = max(1, request.args.get("page", 1, type=int) or 1)
    per = 200
    where = "i.active=1 AND (?='' OR i.name LIKE ? OR i.code LIKE ? OR i.barcode=? OR i.generic LIKE ? OR i.manufacturer LIKE ?)" + (" AND i.price<=0" if noprice else "")
    total = Q1("SELECT COUNT(*) n FROM items i WHERE " + where, q, like, like, q, like, like)["n"]
    rows = Q("""SELECT i.*, COALESCE(SUM(CASE WHEN b.expiry IS NULL OR b.expiry>=? THEN b.qty END),0) stock
                FROM items i LEFT JOIN batches b ON b.item_id=i.id
                WHERE """ + where + """
                GROUP BY i.id ORDER BY i.name COLLATE NOCASE LIMIT ? OFFSET ?""", today(), q, like, like, q, like, like, per, (page - 1) * per)
    stats = Q1("SELECT COUNT(*) total, SUM(CASE WHEN price<=0 THEN 1 ELSE 0 END) noprice FROM items WHERE active=1")
    return render_template("items.html", rows=rows, q=q, total=total, page=page, per=per, pages=max(1, -(-total // per)), noprice=noprice,
                           stats=stats)


@app.route("/items/new", methods=["GET", "POST"])
@app.route("/items/<int:iid>/edit", methods=["GET", "POST"])
@perm_required("items.edit")
def item_form(iid=None):
    item = Q1("SELECT * FROM items WHERE id=?", iid) if iid else None
    if request.method == "POST":
        f = request.form
        name = f["name"].strip()
        if not name:
            raise ApiError("Item name is required.")
        barcode = f.get("barcode", "").strip() or None
        if barcode and Q1("SELECT 1 FROM items WHERE barcode=? AND id<>?", barcode, iid or 0):
            raise ApiError("Another item already uses that barcode.")
        vals = (name, barcode, f.get("generic", "").strip(), f.get("manufacturer", "").strip(),
                f.get("category", "").strip(), f.get("item_group", "").strip(), f.get("season", "").strip(),
                f.get("unit", "pcs").strip() or "pcs",
                max(1.0, num(f.get("pack_size"), 1)),
                num(f.get("cost")), num(f.get("price")), int(num(f.get("reorder"))),
                1 if f.get("controlled") else 0, 1 if f.get("rx") else 0)
        with tx():
            if item:
                X("""UPDATE items SET name=?,barcode=?,generic=?,manufacturer=?,category=?,item_group=?,season=?,unit=?,pack_size=?,
                     cost=?,price=?,reorder=?,controlled=?,rx=? WHERE id=?""", *vals, iid)
                audit("item edited", "%s (#%s)" % (name, iid))
            else:
                cur = X("""INSERT INTO items(name,barcode,generic,manufacturer,category,item_group,season,unit,pack_size,cost,price,
                           reorder,controlled,rx) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", *vals)
                iid = cur.lastrowid
                code = f.get("code", "").strip() or "I%05d" % iid
                if Q1("SELECT 1 FROM items WHERE code=? AND id<>?", code, iid):
                    raise ApiError("Item code already exists.")
                X("UPDATE items SET code=? WHERE id=?", code, iid)
                oq = num(f.get("open_qty"))
                if oq > 0:
                    opening_batch = X("INSERT INTO batches(item_id,batch_no,expiry,qty,cost) VALUES(?,?,?,?,?)",
                      iid, f.get("open_batch", "").strip() or "OPENING",
                      parse_expiry(f.get("open_expiry")), oq, num(f.get("cost"))).lastrowid
                    warehouse_stock_adjust(opening_batch, oq, main_warehouse_id())
                audit("item added", "%s (#%s)" % (name, iid))
        flash("Item saved.", "ok")
        return redirect(url_for("items"))
    return render_template("item_form.html", item=item)



# ------------------------------------------------------- bulk add to stock: built-in catalogue + CSV import
RX_POLICIES = (("controlled", "Flag controlled / narcotic drugs only (recommended)"), ("none", "Do not flag anything"),
               ("auto", "Flag controlled AND prescription-only drugs automatically"), ("all", "Flag everything as prescription-only"))


def _apply_rx_policy(policy, rx, ctrl):
    """NOTE: in NOOR POS an item flagged prescription-only or controlled cannot be sold without a verified clinical prescription."""
    if policy == "none":
        return 0, 0
    if policy == "auto":
        return rx, ctrl
    if policy == "all":
        return 1, ctrl
    return 0, ctrl


def _catalogue_filtered(q, group, form):
    ql = q.lower()
    out = []
    for idx, e in enumerate(medicine_catalogue.CATALOGUE):
        if group and e["item_group"] != group:
            continue
        if form and e["form"] != form:
            continue
        if ql and ql not in e["name"].lower() and ql not in e["generic"].lower():
            continue
        out.append(idx)
    return out


def _add_catalogue_items(indexes, policy="controlled"):
    existing = {r["name"].strip().lower() for r in Q("SELECT name FROM items WHERE active=1")}
    added = skipped = 0
    with tx():
        for idx in indexes:
            e = medicine_catalogue.CATALOGUE[idx]
            if e["name"].lower() in existing:
                skipped += 1
                continue
            iid = X("""INSERT INTO items(name,generic,category,item_group,unit,pack_size,cost,price,reorder,controlled,rx,active)
                       VALUES(?,?,?,?,?,?,0,0,0,?,?,1)""", e["name"], e["generic"], e["category"], e["item_group"], e["unit"], e["pack_size"],
                    *reversed(_apply_rx_policy(policy, e["rx"], e["controlled"]))).lastrowid
            X("UPDATE items SET code=? WHERE id=?", "I%05d" % iid, iid)
            existing.add(e["name"].lower())
            added += 1
        audit("catalogue items added", "%d added, %d already existed" % (added, skipped))
    return added, skipped


@app.route("/items/catalogue", methods=["GET", "POST"])
@perm_required("items.edit")
def items_catalogue():
    q = (request.values.get("q") or "").strip()
    group = request.values.get("group", "")
    form = request.values.get("form", "")
    if request.method == "POST":
        if request.form.get("mode") == "all":
            idx = _catalogue_filtered(q, group, form)
        else:
            idx = []
            for v in request.form.getlist("pick"):
                if v.isdigit() and int(v) < len(medicine_catalogue.CATALOGUE):
                    idx.append(int(v))
        if not idx:
            raise ApiError("Nothing selected.")
        added, skipped = _add_catalogue_items(idx, request.form.get("rx_policy", "controlled"))
        flash("%d item(s) added to stock list%s. Prices and costs are 0 - set them in Items before selling (use the 'no price' filter)." % (
            added, (", %d already existed" % skipped) if skipped else ""), "ok")
        return redirect(url_for("items", noprice=1))
    page = max(1, request.args.get("page", 1, type=int) or 1)
    idxs = _catalogue_filtered(q, group, form)
    per = 150
    page_idx = idxs[(page - 1) * per: page * per]
    existing_rows = Q("SELECT lower(name) n, lower(COALESCE(generic,'')) g FROM items WHERE active=1")
    names = {r["n"] for r in existing_rows}
    gens = [r["g"] for r in existing_rows if r["g"]]
    rows = []
    for i in page_idx:
        e = medicine_catalogue.CATALOGUE[i]
        gl = e["generic"].lower()
        rows.append(dict(i=i, e=e, have=e["name"].lower() in names, same_generic=sum(1 for g_ in gens if gl in g_)))
    new_total = sum(1 for i in idxs if medicine_catalogue.CATALOGUE[i]["name"].lower() not in names)
    return render_template("items_catalogue.html", rx_policies=RX_POLICIES, rows=rows, q=q, group=group, form=form, total=len(idxs), new_total=new_total, page=page,
                           pages=max(1, -(-len(idxs) // per)), groups=medicine_catalogue.GROUPS, forms=medicine_catalogue.FORMS,
                           all_total=len(medicine_catalogue.CATALOGUE))



# ------------------------------------------------------------ DRAP registered-medicine list (bundled reference data)
_DRAP = {"data": None}
_DRAP_LOCK = threading.Lock()
_FORM_UNIT = {"Tablet": "tablet", "Chewable Tablet": "tablet", "Effervescent Tablet": "tablet", "Dispersible Tablet": "tablet", "Vaginal Tablet": "tablet",
              "Capsule": "capsule", "Injection": "vial", "Vaccine": "vial", "Infusion": "bottle", "Syrup": "bottle", "Suspension": "bottle",
              "Oral Solution": "bottle", "Drops": "bottle", "Eye Drops": "bottle", "Ear Drops": "bottle", "Nasal Spray": "bottle", "Spray": "bottle",
              "Lotion": "bottle", "Shampoo": "bottle", "Nebuliser Solution": "bottle", "Cream": "tube", "Ointment": "tube", "Gel": "tube",
              "Eye Ointment": "tube", "Sachet": "sachet", "Inhaler": "inhaler", "Suppository": "suppository", "Patch": "patch"}
_COUNT_FORMS = {"Tablet", "Chewable Tablet", "Effervescent Tablet", "Dispersible Tablet", "Vaginal Tablet", "Capsule"}
_RX_CATEGORIES = {"Antibiotics", "BP, Heart & Cholesterol", "Diabetes / Sugar", "Brain, Nerves & Mental Health", "Cancer & Immunity", "Vaccines & Injectables",
                  "Fungal, Viral & Worm Infections", "Hormones, Thyroid & Women's Health"}


def drap_data():
    """Load the bundled DRAP list once (about 100,000 products, ~25 MB of memory)."""
    if _DRAP["data"] is None:
        with _DRAP_LOCK:
            if _DRAP["data"] is None:
                fp = os.path.join(BASE, "reference_data", "drap_registry.json.gz")
                if not resolve_reference(fp):
                    raise ApiError("The DRAP reference list is missing from this installation (reference_data/drap_registry.json.gz).")
                with open_reference_text(fp) as fh:
                    d = json.load(fh)
                d["rows"].sort(key=lambda r: r[0].lower())
                d["blobs"] = [("%s %s %s" % (r[0], d["generics"][r[1]], d["makers"][r[3]])).lower() for r in d["rows"]]
                _DRAP["data"] = d
    return _DRAP["data"]


def _drap_filter(d, q, category, form, priced_only, include_vet, only_new, have):
    words = [w for w in q.lower().split() if w]
    out = []
    rows, blobs = d["rows"], d["blobs"]
    for i, r in enumerate(rows):
        if r[11] and not include_vet:
            continue
        if priced_only and not r[10]:
            continue
        if category and d["categories"][r[4]] != category:
            continue
        if form and d["forms"][r[2]] != form:
            continue
        if words:
            b = blobs[i]
            if any(w not in b for w in words):
                continue
        if only_new and (r[0].lower(), d["makers"][r[3]].lower()) in have:
            continue
        out.append(i)
    return out


def _drap_item_fields(d, r, flag_cache):
    name, gen_i, form_i, maker_i, cat_i, units, unitkind, price, pack, reg, priced, vet = r[:12]
    form, generic, maker, cat = d["forms"][form_i], d["generics"][gen_i], d["makers"][maker_i], d["categories"][cat_i]
    unit = _FORM_UNIT.get(form, "pcs")
    if priced and unitkind in ("unit", "dose") and units and units >= 1:
        pack_size, unit_price = float(units), round(price / units, 4)
    else:
        pack_size = 10.0 if (form in _COUNT_FORMS and not priced) else 1.0
        unit_price = float(price) if priced else 0.0
    if generic not in flag_cache:
        rx, ctrl = _otc_controlled_flags(generic)
        if not drug_library.resolve(generic) and (cat in _RX_CATEGORIES or form in ("Injection", "Infusion", "Vaccine")):
            rx = 1
        flag_cache[generic] = (rx, ctrl)
    rx, ctrl = flag_cache[generic]
    return (name[:180], generic[:180], maker[:120], form, cat, unit, pack_size, unit_price, ctrl, rx)


def _add_drap_items(d, indexes, policy="controlled"):
    existing = {((r["name"] or "").strip().lower(), (r["manufacturer"] or "").strip().lower()) for r in Q("SELECT name,manufacturer FROM items WHERE active=1")}
    flag_cache, added, skipped = {}, 0, 0
    with tx():
        for i in indexes:
            r = d["rows"][i]
            key = (r[0].lower(), d["makers"][r[3]].lower())
            if key in existing:
                skipped += 1
                continue
            existing.add(key)
            name, generic, maker, form, cat, unit, pack_size, unit_price, ctrl, rx = _drap_item_fields(d, r, flag_cache)
            rx, ctrl = _apply_rx_policy(policy, rx, ctrl)
            X("""INSERT INTO items(name,generic,manufacturer,category,item_group,unit,pack_size,cost,price,reorder,controlled,rx,active)
                 VALUES(?,?,?,?,?,?,?,0,?,0,?,?,1)""", name, generic, maker, form, cat, unit, pack_size, unit_price, ctrl, rx)
            added += 1
        X("UPDATE items SET code='I'||printf('%05d',id) WHERE code IS NULL OR code=''")
        audit("DRAP list items added", "%d added, %d already existed" % (added, skipped))
    return added, skipped


@app.route("/items/drap", methods=["GET", "POST"])
@perm_required("items.edit")
def items_drap():
    d = drap_data()
    v = request.values
    q = (v.get("q") or "").strip()
    category, form = v.get("category", ""), v.get("form", "")
    priced_only, include_vet = v.get("priced") == "1", v.get("vet") == "1"
    only_new = (v.get("new") == "1") if (request.method == "GET" and request.args) else True
    have = {((r["name"] or "").strip().lower(), (r["manufacturer"] or "").strip().lower()) for r in Q("SELECT name,manufacturer FROM items WHERE active=1")}
    if request.method == "POST":
        if request.form.get("mode") == "all":
            idx = _drap_filter(d, q, category, form, priced_only, include_vet, True, have)
        else:
            idx = [int(x) for x in request.form.getlist("pick") if x.isdigit() and int(x) < len(d["rows"])]
        if not idx:
            raise ApiError("Nothing to add.")
        added, skipped = _add_drap_items(d, idx, request.form.get("rx_policy", "controlled"))
        flash("%d medicine(s) added to your stock list%s. Items without a DRAP price have price 0 - set it in Items (filter: no price) before selling. "
              "Stock quantities are 0 until you receive stock." % (added, (", %d already existed" % skipped) if skipped else ""), "ok")
        return redirect(url_for("items"))
    page = max(1, request.args.get("page", 1, type=int) or 1)
    idxs = _drap_filter(d, q, category, form, priced_only, include_vet, only_new, have)
    per = 100
    rows = [dict(i=i, r=d["rows"][i], form=d["forms"][d["rows"][i][2]], generic=d["generics"][d["rows"][i][1]], maker=d["makers"][d["rows"][i][3]],
                 cat=d["categories"][d["rows"][i][4]], have=(d["rows"][i][0].lower(), d["makers"][d["rows"][i][3]].lower()) in have)
            for i in idxs[(page - 1) * per: page * per]]
    return render_template("items_drap.html", rx_policies=RX_POLICIES, rows=rows, q=q, category=category, form=form, priced_only=priced_only, include_vet=include_vet, only_new=only_new,
                           total=len(idxs), page=page, pages=max(1, -(-len(idxs) // per)), meta=d["meta"], cats=sorted(set(d["categories"])),
                           forms=sorted(set(d["forms"])), all_total=len(d["rows"]))


_COLS = {
    "name": ("brand_name", "brand name", "brand", "name", "product", "product_name", "product name", "item", "item_name", "item name", "medicine", "medicine_name"),
    "generic": ("generic_name", "generic name", "generic", "composition", "salt", "formula", "active_ingredient", "active ingredient", "ingredients"),
    "manufacturer": ("manufacturer", "company", "company_name", "company name", "maker", "mfr", "marketing_authorization_holder"),
    "pack": ("pack_size", "pack size", "pack", "packing"),
    "price": ("price_pkr", "price", "mrp", "retail_price", "retail price", "price (pkr)"),
    "category": ("category", "dosage_form", "dosage form", "form", "type"),
    "barcode": ("barcode", "ean"),
    "code": ("code", "item_code", "sku"),
}


def _parse_pack(txt):
    """'1x10' -> 10, '30 tablets' -> 30, '120 ml' -> 1. Returns (units_per_pack, unit)."""
    t = (txt or "").lower().strip()
    unit = "pcs"
    for w, u in (("tab", "tablet"), ("cap", "capsule"), ("sachet", "sachet"), ("amp", "ampoule"), ("vial", "vial"), ("supp", "suppository"),
                 ("ml", "bottle"), ("syr", "bottle"), ("susp", "bottle"), ("drop", "bottle"), ("cream", "tube"), ("oint", "tube"), ("gel", "tube"), ("inh", "inhaler")):
        if w in t:
            unit = u
            break
    m = re.search(r"(\d+(?:\.\d+)?)\s*[x\u00d7*]\s*(\d+(?:\.\d+)?)", t)
    if m:
        return max(1.0, float(m.group(1)) * float(m.group(2))), unit
    if re.search(r"\d\s*(ml|l|gm|g|mg|mcg|iu)\b", t) and not re.search(r"\d\s*(tab|cap|sachet|amp|vial|supp|pcs|'s|s\b)", t):
        return 1.0, unit
    m = re.search(r"(\d+(?:\.\d+)?)", t)
    if m and 1 <= float(m.group(1)) <= 1000:
        return float(m.group(1)), unit
    return 1.0, unit


def _read_item_csv(raw):
    text = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    first = text.splitlines()[0] if text else ""
    dialect = "\t" if first.count("\t") > first.count(",") else ";" if first.count(";") > first.count(",") else ","
    rdr = csv.reader(io.StringIO(text), delimiter=dialect)
    header = [h.strip().lower() for h in next(rdr, [])]
    colmap = {}
    for key, names in _COLS.items():
        for n in names:
            if n in header:
                colmap[key] = header.index(n)
                break
    return header, colmap, rdr


def _otc_controlled_flags(generic_text):
    gens = drug_library.resolve(generic_text or "")
    if not gens:
        return 0, 0
    otc = {g.lower() for g in medicine_catalogue.OTC}
    ctrl = {g.lower() for g in medicine_catalogue.CONTROLLED}
    return (0 if all(g in otc for g in gens) else 1), (1 if any(g in ctrl for g in gens) else 0)


@app.route("/items/import", methods=["GET", "POST"])
@perm_required("items.edit")
def items_import():
    tmpdir = os.path.join(DATA, "tmp")
    os.makedirs(tmpdir, exist_ok=True)
    for fn in os.listdir(tmpdir):  # tidy old previews
        fp = os.path.join(tmpdir, fn)
        if fn.startswith("itemimport_") and time.time() - os.path.getmtime(fp) > 86400:
            os.remove(fp)
    if request.method == "GET":
        return render_template("items_import.html", preview=None, rx_policies=RX_POLICIES)
    if request.form.get("step") == "commit":
        token = re.sub(r"[^a-f0-9]", "", request.form.get("token", ""))
        fp = os.path.join(tmpdir, "itemimport_%s_%s.json" % (g.user["id"], token))
        if not token or not os.path.exists(fp):
            raise ApiError("The preview expired. Upload the file again.")
        rows = json.load(open(fp, encoding="utf-8"))
        existing = {((r["name"] or "").strip().lower(), (r["manufacturer"] or "").strip().lower()) for r in Q("SELECT name,manufacturer FROM items WHERE active=1")}
        added = skipped = 0
        with tx():
            for r in rows:
                key = (r["name"].lower(), (r["manufacturer"] or "").lower())
                if key in existing:
                    skipped += 1
                    continue
                existing.add(key)
                X("""INSERT INTO items(name,barcode,generic,manufacturer,category,item_group,unit,pack_size,cost,price,reorder,controlled,rx,active,code)
                     VALUES(?,?,?,?,?,?,?,?,0,?,0,?,?,1,?)""", r["name"], r["barcode"] or None, r["generic"], r["manufacturer"], r["category"], "", r["unit"],
                  r["pack_size"], r["price"], r["controlled"], r["rx"], r["code"] or None)
                added += 1
            X("UPDATE items SET code='I'||printf('%05d',id) WHERE code IS NULL OR code=''")
            audit("items imported (csv)", "%d added, %d duplicates skipped" % (added, skipped))
        os.remove(fp)
        flash("Imported %d item(s)%s. Stock quantities are 0 - receive stock through Purchases or opening stock. Costs are 0 until you enter them." % (
            added, (", %d duplicates skipped" % skipped) if skipped else ""), "ok")
        return redirect(url_for("items"))
    f = request.files.get("file")
    if not f or not f.filename:
        raise ApiError("Choose a CSV file.")
    raw = f.read()
    header, colmap, rdr = _read_item_csv(raw)
    if "name" not in colmap:
        raise ApiError("Could not find a name column. Expected one of: %s. Columns found: %s" % (", ".join(_COLS["name"][:5]), ", ".join(header[:12])))
    per_pack = request.form.get("per_pack") == "1"
    policy = request.form.get("rx_policy", "controlled")
    seen, rows, bad = set(), [], 0
    for line in rdr:
        if len(rows) >= 200000:
            break
        def col(k):
            i = colmap.get(k)
            return line[i].strip() if i is not None and i < len(line) else ""
        name = col("name")[:180]
        if not name:
            bad += 1
            continue
        generic, maker = col("generic")[:180], col("manufacturer")[:120]
        pack_txt = col("pack")
        pack, unit = _parse_pack(pack_txt + " " + col("category"))
        try:
            price = float(re.sub(r"[^0-9.]", "", col("price")) or 0)
        except ValueError:
            price = 0.0
        if per_pack and pack > 0:
            price = round(price / pack, 4)
        rx, ctrl = _apply_rx_policy(policy, *_otc_controlled_flags(generic))
        rows.append(dict(name=name, generic=generic, manufacturer=maker, category=col("category")[:60], unit=unit, pack_size=pack, price=price,
                         barcode=col("barcode")[:60], code=col("code")[:40], rx=rx, controlled=ctrl, pack_text=pack_txt))
    existing = {((r["name"] or "").strip().lower(), (r["manufacturer"] or "").strip().lower()) for r in Q("SELECT name,manufacturer FROM items WHERE active=1")}
    new_rows, dup = [], 0
    for r in rows:
        key = (r["name"].lower(), r["manufacturer"].lower())
        if key in existing or key in seen:
            dup += 1
        else:
            seen.add(key)
            new_rows.append(r)
    token = secrets.token_hex(8)
    json.dump(new_rows, open(os.path.join(tmpdir, "itemimport_%s_%s.json" % (g.user["id"], token)), "w", encoding="utf-8"))
    recognised = sum(1 for r in new_rows if drug_library.resolve(r["generic"]))
    return render_template("items_import.html", preview=dict(token=token, total=len(rows), new=len(new_rows), dup=dup, bad=bad, sample=new_rows[:40],
                           colmap={k: header[v] for k, v in colmap.items()}, recognised=recognised, per_pack=per_pack))


@app.route("/items/<int:iid>/delete", methods=["POST"])
@perm_required("items.edit")
def item_delete(iid):
    X("UPDATE items SET active=0 WHERE id=?", iid)
    audit("item deactivated", "#%s" % iid)
    flash("Item removed from the active list (history is kept).", "ok")
    return redirect(url_for("items"))


@app.route("/api/items")
@perm_required("items.view")
def api_items():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify([])
    like = "%" + q + "%"
    category_id = request.args.get("category_id", type=int)
    warehouse_id = request.args.get("warehouse_id", type=int) or main_warehouse_id()
    if not Q1("SELECT id FROM warehouses WHERE id=? AND active=1", warehouse_id):
        warehouse_id = main_warehouse_id()
    rows = Q("""SELECT i.id,i.code,i.barcode,i.name,i.generic,
                COALESCE((SELECT ir.price FROM item_rates ir WHERE ir.item_id=i.id AND ir.category_id=?),i.price) AS price,
                i.controlled,i.rx,i.unit,i.cost,COALESCE(i.pack_size,1) pack_size,
                COALESCE(SUM(CASE WHEN b.expiry IS NULL OR b.expiry>=? THEN ws.qty END),0) stock,
                MIN(CASE WHEN ws.qty>0 AND b.expiry IS NOT NULL AND b.expiry>=? THEN b.expiry END) next_expiry
                FROM items i LEFT JOIN batches b ON b.item_id=i.id
                LEFT JOIN warehouse_stock ws ON ws.batch_id=b.id AND ws.warehouse_id=?
                WHERE i.active=1 AND (i.barcode=? OR i.code=? OR i.name LIKE ? OR i.generic LIKE ?)
                GROUP BY i.id ORDER BY (i.barcode=? OR i.code=?) DESC, i.name LIMIT 20""",
             category_id or -1, today(), today(), warehouse_id, q, q, like, like, q, q)
    output=[]
    near_days=int(num(setting("near_expiry_days","90"),90))
    limit_day=(dt.date.today()+dt.timedelta(days=near_days)).isoformat()
    for row in rows:
        item=dict(row)
        item['near_expiry']=bool(item.get('next_expiry') and item['next_expiry']<=limit_day)
        promo=Q1("SELECT discount_pct FROM item_discounts WHERE item_id=? AND active=1 AND (start_date IS NULL OR start_date='' OR start_date<=?) AND (end_date IS NULL OR end_date='' OR end_date>=?) ORDER BY id DESC LIMIT 1",item['id'],today(),today())
        if promo:
            item['price']=r2(float(item['price'])*(1-max(0,min(100,float(promo['discount_pct'] or 0)))/100))
        output.append(item)
    return jsonify(output)


# ------------------------------------------------------------------- parties
@app.route("/parties")
@perm_required("parties.view")
def parties():
    rows = Q("""SELECT p.*, COALESCE((SELECT SUM(debit)-SUM(credit) FROM ledger WHERE party_id=p.id),0) bal
                FROM parties p WHERE p.active=1 AND p.kind<>'patient' ORDER BY p.name""")
    return render_template("parties.html", rows=rows)


@app.route("/parties/new", methods=["GET", "POST"])
@app.route("/parties/<int:pid>/edit", methods=["GET", "POST"])
@perm_required("parties.edit")
def party_form(pid=None):
    p = Q1("SELECT * FROM parties WHERE id=?", pid) if pid else None
    if p and p["kind"] == "patient":
        return redirect(url_for("clinical_patient_form", pid=pid))
    if request.method == "POST":
        f = request.form
        if not f["name"].strip():
            raise ApiError("Name is required.")
        kind = f.get("kind") if f.get("kind") in ("customer", "supplier", "both") else "customer"
        with tx():
            if p:
                X("UPDATE parties SET name=?,kind=?,phone=?,address=?,credit_limit=? WHERE id=?",
                  f["name"].strip(), kind, f.get("phone", ""), f.get("address", ""), num(f.get("credit_limit")), pid)
            else:
                cur = X("INSERT INTO parties(name,kind,phone,address,credit_limit) VALUES(?,?,?,?,?)",
                        f["name"].strip(), kind, f.get("phone", ""), f.get("address", ""), num(f.get("credit_limit")))
                ob = num(f.get("opening"))
                if ob > 0:
                    ledger_add(cur.lastrowid, "opening", 0, debit=ob, note="Opening: they owe us")
                elif ob < 0:
                    ledger_add(cur.lastrowid, "opening", 0, credit=-ob, note="Opening: we owe them")
            audit("party saved", f["name"].strip())
        flash("Saved.", "ok")
        return redirect(url_for("parties"))
    return render_template("party_form.html", p=p)


@app.route("/parties/<int:pid>/delete", methods=["POST"])
@perm_required("parties.edit")
def party_delete(pid):
    X("UPDATE parties SET active=0 WHERE id=?", pid)
    audit("party deactivated", "#%s" % pid)
    return redirect(url_for("parties"))


# --------------------------------------------------------- users & security
@app.route("/users", methods=["GET", "POST"])
@perm_required("users.manage")
def users():
    if request.method == "POST":
        f = request.form
        un, pw = f["username"].strip(), f["password"]
        if not un or len(pw) < 8 or f["role"] not in ROLES:
            raise ApiError("Username, a role and a password of 8+ characters are required.")
        if Q1("SELECT 1 FROM users WHERE lower(username)=?", un.lower()):
            raise ApiError("That username exists.")
        X("INSERT INTO users(username,full_name,password_hash,role,created_at) VALUES(?,?,?,?,?)",
          un, f.get("full_name", ""), generate_password_hash(pw), f["role"], now())
        audit("user added", "%s (%s)" % (un, f["role"]))
        flash("User added.", "ok")
        return redirect(url_for("users"))
    return render_template("users.html", rows=Q("SELECT * FROM users ORDER BY username"), roles=ROLES)


@app.route("/users/<int:uid>/update", methods=["POST"])
@perm_required("users.manage")
def user_update(uid):
    u = Q1("SELECT * FROM users WHERE id=?", uid)
    if not u:
        abort(404)
    f = request.form
    role = f.get("role", u["role"])
    active = 1 if f.get("active") else 0
    if role not in ROLES:
        raise ApiError("Bad role.")
    admins_left = Q1("SELECT COUNT(*) FROM users WHERE role='Admin' AND active=1 AND id<>?", uid)[0]
    if (role != "Admin" or not active) and u["role"] == "Admin" and admins_left == 0:
        raise ApiError("There must always be at least one active Admin.")
    X("UPDATE users SET role=?, active=?, full_name=? WHERE id=?", role, active, f.get("full_name", ""), uid)
    if f.get("password"):
        if len(f["password"]) < 8:
            raise ApiError("Password must be at least 8 characters.")
        X("UPDATE users SET password_hash=? WHERE id=?", generate_password_hash(f["password"]), uid)
    audit("user updated", "%s role=%s active=%s%s" % (u["username"], role, active,
                                                       " password reset" if f.get("password") else ""))
    flash("User updated.", "ok")
    return redirect(url_for("users"))


@app.route("/roles", methods=["GET", "POST"])
@perm_required("users.manage")
def roles():
    editable = [r for r in ROLES if r != "Admin"]
    if request.method == "POST":
        with tx():
            X("DELETE FROM role_perms WHERE role<>'Admin'")
            for role in editable:
                for p in PERMS:
                    if request.form.get("%s|%s" % (role, p)):
                        X("INSERT INTO role_perms VALUES(?,?)", role, p)
            audit("role permissions changed")
        flash("Permissions saved.", "ok")
        return redirect(url_for("roles"))
    granted = {(r["role"], r["perm"]) for r in Q("SELECT * FROM role_perms")}
    return render_template("roles.html", roles=editable, granted=granted)



# ------------------------------------------------------ NOOR POS Printer Studio
POLICY_DEFAULT = "تمام ادویات 2 دن کے اندر واپس یا تبدیل ہو سکتی ہیں، فریج آئٹم کی واپسی یا تبدیلی آدھے گھنٹے کے اندر ہو گی۔ بل ہمراہ لائیں۔ شکریہ"
PRINTER_DEFAULTS = {"printer_name":"", "printer_mode":"raw", "printer_dots":"576", "printer_cut":"0", "printer_feed":"2", "printer_drawer":"0",
                    "rc_font":"Arial", "rc_font_size":"11", "rc_logo_size":"50", "rc_theme":"Classic", "rc_raw_font":"A", "rc_layout":"Table",
                    "rc_policy":POLICY_DEFAULT}

def printer_settings():
    return {k: setting(k, v) for k, v in PRINTER_DEFAULTS.items()}

def installed_printers():
    if sys.platform != "win32":
        return {"printers": [], "default": "", "error": "Printer detection runs on the Windows PC hosting NOOR POS."}
    import ctypes
    from ctypes import wintypes as w
    sp = ctypes.WinDLL("winspool.drv", use_last_error=True)
    sp.GetDefaultPrinterW.argtypes = [w.LPWSTR, ctypes.POINTER(w.DWORD)]
    sp.GetDefaultPrinterW.restype = w.BOOL
    default = ""
    needed = w.DWORD(0)
    sp.GetDefaultPrinterW(None, ctypes.byref(needed))
    if needed.value:
        buf = ctypes.create_unicode_buffer(needed.value)
        if sp.GetDefaultPrinterW(buf, ctypes.byref(needed)): default = buf.value
    class PI4(ctypes.Structure):
        _fields_ = [("pPrinterName", w.LPWSTR), ("pServerName", w.LPWSTR), ("Attributes", w.DWORD)]
    sp.EnumPrintersW.argtypes = [w.DWORD,w.LPWSTR,w.DWORD,w.LPBYTE,w.DWORD,ctypes.POINTER(w.DWORD),ctypes.POINTER(w.DWORD)]
    sp.EnumPrintersW.restype = w.BOOL
    flags=0x2|0x4; need=w.DWORD(0); count=w.DWORD(0)
    sp.EnumPrintersW(flags,None,4,None,0,ctypes.byref(need),ctypes.byref(count))
    names=[]
    if need.value:
        buf=ctypes.create_string_buffer(need.value)
        if not sp.EnumPrintersW(flags,None,4,ctypes.cast(buf,w.LPBYTE),need,ctypes.byref(need),ctypes.byref(count)):
            raise ctypes.WinError(ctypes.get_last_error())
        rec=ctypes.cast(buf,ctypes.POINTER(PI4))
        names=sorted({str(rec[i].pPrinterName) for i in range(count.value) if rec[i].pPrinterName},key=str.casefold)
    if default and default not in names: names.insert(0,default)
    return {"printers":names,"default":default}

def send_raw_to_printer(data, printer=""):
    if sys.platform != "win32": raise OSError("Direct printing requires the Windows PC connected to the printer.")
    import ctypes
    from ctypes import wintypes as w
    sp=ctypes.WinDLL("winspool.drv",use_last_error=True)
    sp.OpenPrinterW.argtypes=[w.LPWSTR,ctypes.POINTER(w.HANDLE),w.LPVOID]; sp.OpenPrinterW.restype=w.BOOL
    sp.ClosePrinter.argtypes=[w.HANDLE]; sp.ClosePrinter.restype=w.BOOL
    class DOC(ctypes.Structure): _fields_=[("pDocName",w.LPWSTR),("pOutputFile",w.LPWSTR),("pDatatype",w.LPWSTR)]
    sp.StartDocPrinterW.argtypes=[w.HANDLE,w.DWORD,w.LPBYTE]; sp.StartDocPrinterW.restype=w.DWORD
    for fn in ("EndDocPrinter","StartPagePrinter","EndPagePrinter"):
        getattr(sp,fn).restype=w.BOOL
    sp.EndDocPrinter.argtypes=[w.HANDLE]; sp.StartPagePrinter.argtypes=[w.HANDLE]; sp.EndPagePrinter.argtypes=[w.HANDLE]
    sp.WritePrinter.argtypes=[w.HANDLE,w.LPVOID,w.DWORD,ctypes.POINTER(w.DWORD)]; sp.WritePrinter.restype=w.BOOL
    if not printer:
        n=w.DWORD(0); sp.GetDefaultPrinterW(None,ctypes.byref(n))
        if not n.value: raise OSError("No Windows default printer. Select one in Printer Studio.")
        b=ctypes.create_unicode_buffer(n.value)
        if not sp.GetDefaultPrinterW(b,ctypes.byref(n)): raise ctypes.WinError(ctypes.get_last_error())
        printer=b.value
    h=w.HANDLE()
    if not sp.OpenPrinterW(printer,ctypes.byref(h),None): raise ctypes.WinError(ctypes.get_last_error())
    doc=DOC("NOOR POS receipt",None,"RAW"); sd=sp.StartDocPrinterW(h,1,ctypes.cast(ctypes.byref(doc),w.LPBYTE)); page=False
    try:
        if not sd: raise ctypes.WinError(ctypes.get_last_error())
        if not sp.StartPagePrinter(h): raise ctypes.WinError(ctypes.get_last_error())
        page=True; payload=ctypes.create_string_buffer(data); written=w.DWORD(0)
        if not sp.WritePrinter(h,ctypes.cast(payload,w.LPVOID),len(data),ctypes.byref(written)): raise ctypes.WinError(ctypes.get_last_error())
        if written.value!=len(data): raise OSError("Windows accepted only part of the print job.")
        if not sp.EndPagePrinter(h): raise ctypes.WinError(ctypes.get_last_error())
        page=False
        if not sp.EndDocPrinter(h): raise ctypes.WinError(ctypes.get_last_error())
        sd=0
    finally:
        if page: sp.EndPagePrinter(h)
        if sd: sp.EndDocPrinter(h)
        sp.ClosePrinter(h)

def escpos_text(lines, cut=False, feed=2):
    # Plain text ESC/POS job: no browser, Edge preview or Windows print dialog.
    text='\n'.join(str(x) for x in lines)
    data=bytearray(b'\x1b@\x1ba\x00')
    data.extend(text.encode('cp437',errors='replace'))
    data.extend(b'\n\n')
    data.extend(b'\x1bd'+bytes([max(0,min(5,int(feed))) ]))
    if cut: data.extend(b'\x1dV\x42\x00')
    return bytes(data)

RECEIPT_CHOICES = {"rc_font": ("Arial", "Segoe UI", "Tahoma", "Verdana", "Times New Roman", "Courier New"),
                   "rc_theme": ("Classic", "Modern", "Bold", "Minimal"), "rc_raw_font": ("A", "B"), "rc_layout": ("Table", "Simple")}
RECEIPT_RANGES = {"rc_font_size": (8, 18), "rc_logo_size": (10, 100)}

def logo_path():
    return os.path.join(DATA, "receipt_logo.png")

def escpos_logo(cfg):
    if Image is None or not os.path.isfile(logo_path()): return b''
    try:
        im = Image.open(logo_path()).convert('RGBA')
        flat = Image.new('RGBA', im.size, 'white'); flat.alpha_composite(im)
        w = max(8, int(int(cfg['printer_dots']) * int(cfg['rc_logo_size']) / 100) // 8 * 8)
        h = max(1, round(im.height * w / im.width))
        if h > 400: w, h = max(8, int(w * 400 / h) // 8 * 8), 400
        g = flat.convert('L').resize((w, h))
        bits = g.point(lambda p: 255 if p < 160 else 0).convert('1', dither=0)
        return b'\x1dv0\x00' + bytes([w // 8 % 256, w // 8 // 256, h % 256, h // 256]) + bits.tobytes() + b'\n'
    except (OSError, ValueError):
        return b''

@app.route('/receipt-logo')
@login_required
def receipt_logo():
    if not os.path.isfile(logo_path()): abort(404)
    return send_file(logo_path(), mimetype='image/png')

@app.post('/printer/design')
@perm_required('settings.manage')
def printer_design():
    f = request.form
    vals = {k: (f.get(k) if f.get(k) in opts else PRINTER_DEFAULTS[k]) for k, opts in RECEIPT_CHOICES.items()}
    for k, (lo, hi) in RECEIPT_RANGES.items():
        vals[k] = str(max(lo, min(hi, f.get(k, type=int) or int(PRINTER_DEFAULTS[k]))))
    up = request.files.get('logo')
    if up and up.filename:
        if Image is None: raise ApiError('Install Pillow to use a logo.')
        try:
            im = Image.open(up.stream)
            if im.width * im.height > 20000000: raise ApiError('That picture is too large.')
            im = im.convert('RGBA'); im.thumbnail((800, 800)); im.save(logo_path(), 'PNG')
        except (OSError, ValueError, Image.DecompressionBombError):
            raise ApiError('Choose a valid PNG or JPG picture.')
    elif f.get('remove_logo') == '1' and os.path.isfile(logo_path()):
        os.remove(logo_path())
    vals['rc_policy'] = f.get('rc_policy', '')[:600]
    with tx():
        for k, v in vals.items(): X('INSERT OR REPLACE INTO settings VALUES(?,?)', k, v)
        audit('receipt design changed')
    flash('Receipt design saved.', 'ok'); return redirect(url_for('printer_studio'))

POLICY = "تمام ادویات 2 دن کے اندر واپس یا تبدیل ہو سکتی ہیں، فریج آئٹم کی واپسی یا تبدیلی آدھے گھنٹے کے اندر ہو گی۔ بل ہمراہ لائیں۔ شکریہ"

def receipt_picture(sid=None, customer=''):
    cfg = printer_settings()
    d = {'shop': setting('shop_name', 'NOOR POS'), 'address': setting('address', ''), 'phone': setting('phone', ''),
         'policy': cfg['rc_policy'], 'footer': setting('receipt_footer', '')}
    if sid is None:
        d.update(no='TEST', date=today(), time='', customer='', user='NONE', lines=[('Sample medicine 500mg', 2, 50, 0, 100)],
                 totals=[('Gross Total', '100.00'), ('Net Total', '%s 100.00' % setting('currency', 'Rs'))])
    else:
        s = Q1("SELECT s.*,p.name pname,u.username uname FROM sales s LEFT JOIN parties p ON p.id=s.party_id LEFT JOIN users u ON u.id=s.user_id WHERE s.id=?", sid)
        if not s: abort(404)
        lines = [(l['name'], l['qty'], l['price'], l['discount_amount'] or 0, l['qty'] * l['price'] - (l['discount_amount'] or 0))
                 for l in Q("SELECT l.*,i.name FROM sale_lines l JOIN items i ON i.id=l.item_id WHERE l.sale_id=? ORDER BY l.id", sid)]
        change = s['change_given'] or 0
        totals = [('Gross Total', '%.2f' % s['subtotal']), ('Discount', '%.2f' % s['discount'])]
        if s['tax']: totals.append(('Tax', '%.2f' % s['tax']))
        totals += [('Net Total', '%s %.2f' % (setting('currency', 'Rs'), s['total']))]
        totals += [('Paid by ' + p['method'], '%.2f' % p['a']) for p in Q('SELECT method,SUM(amount) a FROM sale_payments WHERE sale_id=? GROUP BY method', sid) if (p['method'] or '').lower() != 'cash']
        if 'advance_used' in s.keys() and s['advance_used']: totals.append(('Advance used', '%.2f' % s['advance_used']))
        totals += [('Cash Tendered', '%.2f' % (s['paid'] + change)), ('Change', '%.2f' % change)]
        if s['total'] - s['paid'] > 0.004: totals.append(('Balance due', '%.2f' % (s['total'] - s['paid'])))
        status = 'VOIDED' if s['status'] == 'voided' else ('DUPLICATE COPY' if (s['print_count'] or 0) > 0 else '')
        d.update(no=s['inv_no'], date=s['date'], time=(s['ts'] or '')[11:], customer=customer or s['pname'] or '',
                 user=s['uname'] or 'NONE', lines=lines, totals=totals, status=status)
    return receipt_image.render(d, cfg, logo_path())

@app.route('/sale/<int:sid>/receipt.png')
@perm_required('sales.view')
def receipt_png(sid):
    out = io.BytesIO()
    receipt_picture(sid, request.args.get('customer', '')[:120]).save(out, 'PNG')
    out.seek(0)
    return send_file(out, mimetype='image/png')

def receipt_text(kind, head, rows, totals, footer, copies=1, barcode='', drawer=False):
    cfg=printer_settings()
    width={'384':32,'512':42,'576':48,'640':53,'832':69}.get(cfg['printer_dots'],48)
    small=cfg['rc_raw_font']=='B'
    if small: width=int(cfg['printer_dots'])//9
    enc=lambda t:(str(t)+'\n').encode('cp437',errors='replace')
    wrap=lambda t:textwrap.wrap(str(t),width) or ['']
    def pair(a,b,w=width):
        a,b=str(a),str(b)
        if len(a)+len(b)<w: return [a+b.rjust(w-len(a))]
        return textwrap.wrap(a,w)+[b.rjust(w)]
    copies=max(1,min(5,int(copies)))
    theme=cfg['rc_theme']
    sep={'Modern':'=','Minimal':' '}.get(theme,'-')*width
    weight=b'\x1bE\x01' if theme=='Bold' else b'\x1bE\x00'
    data=bytearray(b'\x1b@'+(b'\x1bM\x01' if small else b''))
    if drawer: data+=b'\x1bp\x00\x19\xfa'
    for cp in range(copies):
        data+=b'\x1ba\x01'+escpos_logo(cfg)+b'\x1bE\x01\x1d!\x01'
        for t in wrap(head.get('shop','NOOR POS')): data+=enc(t)
        data+=b'\x1d!\x00\x1bE\x00'
        for k in ('address','phone'):
            if head.get(k):
                for t in wrap(head[k]): data+=enc(t)
        title=enc('SALE INVOICE' if kind=='sale' else 'PURCHASE')
        if theme=='Modern': title=b'\x1dB\x01'+title[:-1]+b'\x1dB\x00\n'
        data+=weight+title+b'\x1ba\x00'+enc(sep)
        for k,v in head.items():
            if k not in ('shop','address','phone') and v not in (None,''):
                for t in wrap('%s: %s'%(k,v)): data+=enc(t)
        data+=enc(sep)
        for row in rows:
            if isinstance(row,tuple):
                for t in wrap(row[0]): data+=enc(t)
                for t in pair(row[1],row[2]): data+=enc(t)
            else:
                for t in wrap(row): data+=enc(t)
        data+=enc(sep)
        for k,v in totals:
            big=k=='TOTAL'
            if big: data+=b'\x1bE\x01\x1d!\x01'
            for t in pair(k,v): data+=enc(t)
            if big: data+=b'\x1d!\x00'+weight
        data+=b'\x1ba\x01'
        if footer:
            data+=enc('')
            for t in wrap(footer): data+=enc(t)
        code=str(barcode)
        if code and code.isascii() and len(code)<=(14 if width<=32 else 24):
            payload=b'{B'+code.replace('{','{{').encode()
            data+=b'\x1dh\x50\x1dw'+(b'\x01' if width<=32 else b'\x02')+b'\x1dH\x02\x1dkI'+bytes([len(payload)])+payload+b'\n'
        if copies>1: data+=enc('COPY %s/%s'%(cp+1,copies))
        data+=b'\x1ba\x00\n\n\x1bd'+bytes([max(0,min(5,int(cfg['printer_feed'])))])
        if cfg['printer_cut']=='1': data+=b'\x1dV\x42\x00'
    return bytes(data)

@app.route('/printer')
@perm_required('settings.manage')
def printer_studio():
    try: devices=installed_printers()
    except Exception as e: devices={"printers":[],"default":"","error":str(e)}
    return render_template('printer_studio.html', choices=RECEIPT_CHOICES, has_logo=os.path.isfile(logo_path()), printer=printer_settings(), devices=devices)

@app.route('/printer/save', methods=['POST'])
@perm_required('settings.manage')
def printer_save():
    mode=request.form.get('printer_mode','raw')
    dots=request.form.get('printer_dots','576')
    if mode not in ('raw','browser'): raise ApiError('Choose a valid print mode.')
    if dots not in ('384','512','576','640','832'): raise ApiError('Choose a valid printer width.')
    vals={'printer_name':request.form.get('printer_name','')[:120],'printer_mode':mode,'printer_dots':dots,'printer_cut':'1' if request.form.get('printer_cut')=='1' else '0','printer_drawer':'1' if request.form.get('printer_drawer')=='1' else '0','printer_feed':str(max(0,min(5,int(request.form.get('printer_feed','2') or 2))))}
    with tx():
        for k,v in vals.items(): X('INSERT OR REPLACE INTO settings VALUES(?,?)',k,v)
        audit('printer studio settings changed')
    flash('Printer settings saved.','ok'); return redirect(url_for('printer_studio'))

@app.post('/printer/test')
@perm_required('settings.manage')
def printer_test():
    cfg=printer_settings()
    if cfg['printer_mode']!='raw': raise ApiError('Select Direct ESC/POS mode for silent in-app test printing.')
    try:
        send_raw_to_printer(receipt_image.escpos(receipt_picture(),1,int(cfg['printer_feed']),cfg['printer_cut']=='1',False) if cfg['rc_layout']=='Table' else receipt_text('sale',{'shop':setting('shop_name','NOOR POS')},[],[('TOTAL','100.00')],''),cfg['printer_name'])
    except OSError as e: raise ApiError(str(e))
    flash('Test print sent to '+(cfg['printer_name'] or 'Windows default printer')+'.','ok')
    return redirect(url_for('printer_studio'))

@app.route('/print/sale/<int:sid>')
@perm_required('sales.view')
def direct_print_sale(sid):
    cfg=printer_settings()
    if cfg['printer_mode']!='raw': return redirect(url_for('sale_view',sid=sid))
    s=Q1("SELECT s.*,p.name pname,p.phone pphone,u.username uname FROM sales s LEFT JOIN parties p ON p.id=s.party_id LEFT JOIN users u ON u.id=s.user_id WHERE s.id=?",sid)
    if not s: abort(404)
    lines=Q("SELECT l.*,i.name,b.batch_no,b.expiry FROM sale_lines l JOIN items i ON i.id=l.item_id LEFT JOIN batches b ON b.id=l.batch_id WHERE l.sale_id=?",sid)
    rows=[(l['name'],'  %g x %.2f'%(l['qty'],l['price'])+(' less %.2f'%l['discount_amount'] if l['discount_amount'] else ''),'%.2f'%(l['qty']*l['price']-(l['discount_amount'] or 0))) for l in lines]
    customer_name=(request.args.get('customer_name') or s['pname'] or 'Walk-in').strip()[:120]
    customer_phone=(request.args.get('customer_phone') or s['pphone'] or '').strip()[:40]
    head={'shop':setting('shop_name','NOOR POS'),'address':setting('address',''),'phone':setting('phone',''),'Invoice':s['inv_no'],'Date':s['ts'],'Customer':customer_name,'Customer phone':customer_phone,'Cashier':s['uname'] or ''}
    totals=[('Subtotal','%.2f'%s['subtotal']),('Discount','%.2f'%s['discount']),('Tax','%.2f'%s['tax']),('TOTAL','%.2f'%s['total'])]
    pays=Q('SELECT method,SUM(amount) a FROM sale_payments WHERE sale_id=? GROUP BY method',sid)
    totals += [('Paid '+p['method'],'%.2f'%p['a']) for p in pays] if pays else [('Paid','%.2f'%s['paid'])]
    if s['change_given']: totals.append(('Change','%.2f'%s['change_given']))
    if s['status']=='voided': head['Status']='VOIDED'
    elif s['print_count']: head['Status']='DUPLICATE COPY'
    cash=any((p['method'] or '').lower()=='cash' for p in pays) if pays else (s['method'] or '').lower()=='cash'
    drawer=cfg['printer_drawer']=='1' and cash and not s['print_count'] and s['status']!='voided'
    try:
        copies=max(1,min(5,request.args.get('copies',type=int) or int(setting('print_copies','1'))))
        if cfg['rc_layout']=='Table': job=receipt_image.escpos(receipt_picture(sid,customer_name if customer_name!='Walk-in' else ''),copies,int(cfg['printer_feed']),cfg['printer_cut']=='1',drawer)
        else: job=receipt_text('sale',head,rows,totals,setting('receipt_footer','Thank you'),copies,s['inv_no'],drawer)
        send_raw_to_printer(job,cfg['printer_name'])
    except OSError as e:
        flash('Sale is saved, but printing failed: %s'%e,'err'); return redirect(url_for('sale_view',sid=sid))
    X('UPDATE sales SET print_count=COALESCE(print_count,0)+1 WHERE id=?',sid)
    flash('Invoice sent directly to printer.','ok'); return redirect(url_for('sale_view',sid=sid))

@app.route('/print/purchase/<int:pid>')
@perm_required('purchase.view')
def direct_print_purchase(pid):
    cfg=printer_settings()
    if cfg['printer_mode']!='raw': return redirect(url_for('purchase_view',pid=pid))
    p=Q1("SELECT p.*,pt.name pname FROM purchases p LEFT JOIN parties pt ON pt.id=p.party_id WHERE p.id=?",pid)
    if not p: abort(404)
    lines=Q("SELECT l.*,i.name,b.batch_no,b.expiry FROM purchase_lines l JOIN items i ON i.id=l.item_id JOIN batches b ON b.id=l.batch_id WHERE l.purchase_id=?",pid)
    rows=['%-22s %5s %10s'%(l['name'][:22],('%g'%l['qty']),('%.2f'%(l['qty']*l['cost']))) for l in lines]
    head={'shop':setting('shop_name','NOOR POS'),'address':setting('address',''),'phone':setting('phone',''),'Purchase':p['pur_no'],'Date':p['date'],'Supplier':p['pname'] or ''}
    totals=[('Subtotal','%.2f'%p['subtotal']),('Discount','%.2f'%p['discount']),('TOTAL','%.2f'%p['total']),('Paid','%.2f'%p['paid'])]
    try: send_raw_to_printer(receipt_text('purchase',head,rows,totals,'Purchase record',int(request.args.get('copies') or setting('print_copies','1'))),cfg['printer_name'])
    except OSError as e: raise ApiError(str(e))
    flash('Purchase invoice sent directly to printer.','ok'); return redirect(url_for('purchase_view',pid=pid))

@app.route("/settings", methods=["GET", "POST"])
@perm_required("settings.manage")
def settings():
    if request.method == "POST":
        with tx():
            for k in DEFAULT_SETTINGS:
                if k in request.form:
                    value = request.form[k].strip()
                    if k in ("whatsapp_sales_template", "whatsapp_clinical_template"):
                        if len(value) > 5000:
                            raise ApiError("WhatsApp message templates must be 5,000 characters or fewer.")
                        if not value:
                            raise ApiError("WhatsApp message templates cannot be empty.")
                    if k == "whatsapp_share_mode" and value not in ("text", "image"):
                        raise ApiError("Choose Text only or Bill picture for WhatsApp sharing.")
                    if k in ("print_style_sale", "print_style_purchase") and value not in ("Thermal", "Medium", "A4"):
                        raise ApiError("Choose Thermal, Medium or A4 for print style.")
                    if k == "print_copies":
                        try:
                            value = str(max(1, min(5, int(value or "1"))))
                        except ValueError:
                            value = "1"
                    if k == "auto_print_sale":
                        value = "1" if value == "1" else "0"
                    if k in ("screening_enabled", "library_screening"):
                        value = "0" if value == "0" else "1"
                    if k == "allow_negative_stock":
                        value = "1" if value == "1" else "0"
                    if k in ("near_expiry_days", "return_window_days", "duplicate_window_days", "refill_early_days", "max_line_discount_pct", "max_invoice_discount_pct"):
                        v = num(value, -1)
                        if v < 0 or v > 3650 or (k.startswith("max_") and v > 100):
                            raise ApiError("Enter a valid number for %s." % k.replace("_", " "))
                        value = ("%g" % v)
                    X("INSERT OR REPLACE INTO settings VALUES(?,?)", k, value)
            # Storage settings are deliberately separate from ordinary shop settings.
            if "backup_dir" in request.form:
                raw_backup_dir = request.form.get("backup_dir", "").strip()
                backup_dir = os.path.abspath(os.path.expanduser(raw_backup_dir)) if raw_backup_dir else os.path.join(DATA, "backups")
                if len(backup_dir) > 500:
                    raise ApiError("Enter a valid backup folder path.")
                try:
                    os.makedirs(backup_dir, exist_ok=True)
                    probe = os.path.join(backup_dir, ".noor-write-test")
                    with open(probe, "w", encoding="utf-8") as test_file:
                        test_file.write("ok")
                    os.remove(probe)
                except OSError as exc:
                    raise ApiError("The backup folder is not writable: %s" % exc)
                X("INSERT OR REPLACE INTO settings VALUES('backup_dir',?)", backup_dir)
            if "backup_interval_hours" in request.form:
                try:
                    interval = int(request.form.get("backup_interval_hours", "6"))
                except ValueError:
                    raise ApiError("Choose a valid automatic backup interval.")
                if interval not in (1, 3, 6, 12, 24):
                    raise ApiError("Choose 1, 3, 6, 12 or 24 hours for automatic backups.")
                X("INSERT OR REPLACE INTO settings VALUES('backup_interval_hours',?)", str(interval))
            if "backup_retention" in request.form:
                try:
                    retention = int(request.form.get("backup_retention", "30"))
                except ValueError:
                    raise ApiError("Enter a valid backup retention count.")
                if not 7 <= retention <= 365:
                    raise ApiError("Backup retention must be between 7 and 365 files.")
                X("INSERT OR REPLACE INTO settings VALUES('backup_retention',?)", str(retention))
            audit("settings changed")
        flash("Settings saved.", "ok")
        # Internal workspace tabs submit forms with X-Requested-With. Return the
        # Settings content directly for these AJAX-style posts instead of a redirect,
        # so the tab loader always receives a page containing .main-content.
        if request.headers.get("X-Requested-With") == "NoorPOS-InternalTab":
            backup_folder, backup_interval, backup_retention = _backup_options()
            backup_files = [os.path.join(backup_folder, n) for n in os.listdir(backup_folder)
                            if n.startswith("noor-") and n.endswith(".db") and os.path.isfile(os.path.join(backup_folder, n))] if os.path.isdir(backup_folder) else []
            latest_backup = max(backup_files, key=os.path.getmtime) if backup_files else None
            return render_template("settings.html", keys=list(DEFAULT_SETTINGS), backup_folder=backup_folder,
                                   backup_interval=backup_interval, backup_retention=backup_retention,
                                   latest_backup=os.path.basename(latest_backup) if latest_backup else "No backup created yet",
                                   latest_backup_time=dt.datetime.fromtimestamp(os.path.getmtime(latest_backup)).strftime("%Y-%m-%d %H:%M:%S") if latest_backup else "")
        return redirect(url_for("settings"))
    backup_folder, backup_interval, backup_retention = _backup_options()
    backup_files = [os.path.join(backup_folder, n) for n in os.listdir(backup_folder)
                    if n.startswith("noor-") and n.endswith(".db") and os.path.isfile(os.path.join(backup_folder, n))] if os.path.isdir(backup_folder) else []
    latest_backup = max(backup_files, key=os.path.getmtime) if backup_files else None
    return render_template("settings.html", keys=list(DEFAULT_SETTINGS), backup_folder=backup_folder,
                           backup_interval=backup_interval, backup_retention=backup_retention,
                           latest_backup=os.path.basename(latest_backup) if latest_backup else "No backup created yet",
                           latest_backup_time=dt.datetime.fromtimestamp(os.path.getmtime(latest_backup)).strftime("%Y-%m-%d %H:%M:%S") if latest_backup else "")


# ------------------------------------------------------------ POS / sales
def allocate(item_id, qty, warehouse_id=None):
    """FEFO allocation against one warehouse; negative balances are tracked per location."""
    wid=int(warehouse_id or main_warehouse_id())
    rows = Q("SELECT b.id, COALESCE(ws.qty,0) qty, b.cost FROM batches b LEFT JOIN warehouse_stock ws ON ws.batch_id=b.id AND ws.warehouse_id=? "
             "WHERE b.item_id=? AND COALESCE(ws.qty,0)>0 AND (b.expiry IS NULL OR b.expiry>=?) "
             "ORDER BY b.expiry IS NULL, b.expiry, b.id", wid, item_id, today())
    need, out = qty, []
    for b in rows:
        take = min(b["qty"], need)
        out.append((b["id"], take, b["cost"]))
        need -= take
        if need <= 1e-9:
            return out
    if need > 1e-9:
        item = Q1("SELECT name, cost FROM items WHERE id=?", item_id)
        if not item:
            raise ApiError("Item no longer exists.")
        expired = Q1("SELECT 1 FROM batches b JOIN warehouse_stock ws ON ws.batch_id=b.id AND ws.warehouse_id=? "
                     "WHERE b.item_id=? AND ws.qty>0 AND b.expiry<?", wid, item_id, today())
        if expired:
            raise ApiError("%s: not enough in-date stock. Expired stock cannot be sold; remove it from the shelf." % item["name"])
        if setting("allow_negative_stock", "0") != "1":
            raise ApiError("%s: not enough stock. Receive the purchase first." % item["name"])
        negative_batch_no = 'NEGATIVE-STOCK' if wid == main_warehouse_id() else 'NEGATIVE-STOCK-WH-%d' % wid
        neg = Q1("SELECT b.id, b.cost FROM batches b LEFT JOIN warehouse_stock ws ON ws.batch_id=b.id AND ws.warehouse_id=? "
                 "WHERE b.item_id=? AND b.batch_no=? AND b.expiry IS NULL ORDER BY b.id LIMIT 1", wid, item_id, negative_batch_no)
        if neg:
            bid, cost = neg["id"], neg["cost"]
        else:
            bid = X("INSERT INTO batches(item_id,batch_no,expiry,qty,cost) VALUES(?,?,NULL,0,?)",
                    item_id, negative_batch_no, item["cost"] or 0).lastrowid
            cost = item["cost"] or 0
        out.append((bid, need, cost))
    return out

@app.route("/pos")
@perm_required("pos.sell")
def pos():
    custs = Q("SELECT id,name FROM parties WHERE active=1 AND kind IN ('customer','both') ORDER BY name")
    clinical_patients_pos = Q("SELECT id,name FROM parties WHERE active=1 AND kind='patient' ORDER BY name COLLATE NOCASE") if has('clinical.view') else []
    rate_categories = Q("SELECT id,name FROM rate_categories ORDER BY name")
    warehouses = Q("SELECT id,name FROM warehouses WHERE active=1 ORDER BY name")
    prescriptions = Q("SELECT cp.id,cp.party_id,cp.rx_number,cp.prescriber,cp.medicine_text,p.name patient_name FROM clinical_prescriptions cp JOIN parties p ON p.id=cp.party_id WHERE cp.status='verified' ORDER BY cp.id DESC LIMIT 200") if has('clinical.view') else []
    initial_hold=None; initial_hold_id=None
    held_id=request.args.get('held',type=int)
    if held_id:
        held=Q1("SELECT * FROM held_sales WHERE id=? AND status='Held'",held_id)
        if not held or (held['user_id']!=g.user['id'] and g.user['role']!='Admin'):
            raise ApiError('That held sale is unavailable or belongs to another operator.')
        try: initial_hold=json.loads(held['payload_json'])
        except Exception: raise ApiError('The held sale data is damaged and cannot be loaded.')
        initial_hold_id=held_id
    return render_template("pos.html", custs=custs, clinical_patients_pos=clinical_patients_pos, can_discount=has("pos.discount"),
                           rate_categories=rate_categories, warehouses=warehouses, prescriptions=prescriptions,
                           can_link_prescription=has('clinical.view'), tax_pct=num(setting("tax_pct")),
                           can_price=has('pos.price_override'), can_override=has('pos.override_alerts'),
                           initial_hold=initial_hold, initial_hold_id=initial_hold_id)


@app.route("/api/customer", methods=["POST"])
@perm_required("pos.sell")
def api_customer_create():
    """Quick customer creation from the till; no opening balance or credit enabled."""
    d = request.get_json(force=True, silent=True) or {}
    name = str(d.get("name") or "").strip()
    phone = str(d.get("phone") or "").strip()
    address = str(d.get("address") or "").strip()
    if not name:
        raise ApiError("Customer name is required.")
    if len(name) > 120 or len(phone) > 40 or len(address) > 240:
        raise ApiError("Please shorten the customer details and try again.")
    with tx():
        cur = X("INSERT INTO parties(name,kind,phone,address,credit_limit,active) VALUES(?,?,?,?,0,1)",
                name, "customer", phone, address)
        pid = cur.lastrowid
        audit("customer created at POS", "%s (#%s)" % (name, pid))
    return jsonify(id=pid, name=name, phone=phone), 201


@app.route("/api/sale", methods=["POST"])
@perm_required("pos.sell")
def api_sale():
    d = request.get_json(force=True, silent=True) or {}
    lines = d.get("lines") or []
    if not lines:
        raise ApiError("Cart is empty.")
    party_id = int(d["party_id"]) if d.get("party_id") else None
    discount = r2(num(d.get("discount")))
    if discount < 0:
        raise ApiError("Discount cannot be negative.")
    if discount and not has("pos.discount"):
        raise ApiError("Your role may not give discounts.")
    method = d.get("method") if d.get("method") in ("cash", "card", "mobile") else "cash"
    print_style = d.get("print_style") if d.get("print_style") in ("Thermal", "Medium", "A4") else setting("print_style_sale")
    rate_category_id = int(d.get("rate_category_id") or 0)
    warehouse_id = int(d.get("warehouse_id") or main_warehouse_id())
    if not Q1("SELECT id FROM warehouses WHERE id=? AND active=1",warehouse_id): raise ApiError("Choose an active warehouse.")
    patient, doctor, rx_no = (str(d.get(k) or "").strip() for k in ("patient", "doctor", "rx_no"))
    clinical_prescription_id = int(d.get("clinical_prescription_id") or 0) or None
    linked_rx = None
    if clinical_prescription_id:
        if not has('clinical.view'):
            raise ApiError("Your role may not link clinical prescriptions to sales.")
        linked_rx = Q1("SELECT * FROM clinical_prescriptions WHERE id=?", clinical_prescription_id)
        if not linked_rx or linked_rx['status'] != 'verified' or linked_rx['party_id'] != party_id:
            raise ApiError("Select a verified prescription belonging to the selected customer.")
        if linked_rx['expires_on'] and linked_rx['expires_on'] < today():
            raise ApiError("This prescription has expired.")
        if not patient: patient = Q1("SELECT name FROM parties WHERE id=?", linked_rx['party_id'])['name']
        if not doctor: doctor = linked_rx['prescriber'] or ''
        if not rx_no: rx_no = linked_rx['rx_number'] or ''

    # ---- clinical safety screening: always re-run on the server, never trusted from the browser
    alerts = []
    if setting("screening_enabled", "1") == "1":
        try:
            alerts = clinical_screen(party_id, [int(ln.get("item_id")) for ln in lines if ln.get("item_id")], linked_rx)
        except (TypeError, ValueError):
            raise ApiError("A cart line is invalid. Reload the sales screen and try again.")
    criticals = [a for a in alerts if a["severity"] == "critical"]
    warnings_ = [a for a in alerts if a["severity"] == "warning"]
    override_reason = str(d.get("override_reason") or "").strip()[:300]
    if criticals and (len(override_reason) < 5 or not has("pos.override_alerts")):
        return jsonify(error=("Critical clinical alerts must be cleared by a pharmacist with a written reason." if has("pos.override_alerts")
                              else "Critical clinical alerts need a pharmacist/manager override. Ask an authorised user to complete this sale."),
                       alerts=alerts, needs_override=True, can_override=has("pos.override_alerts")), 409
    if warnings_ and not criticals and not d.get("ack_alerts"):
        return jsonify(error="Review the clinical warnings and confirm to continue.", alerts=alerts, needs_ack=True), 409

    tax_pct = num(setting("tax_pct"))
    max_line_disc = num(setting("max_line_discount_pct", "10"), 10)
    max_inv_disc = num(setting("max_invoice_discount_pct", "10"), 10)
    unlimited_disc = has("pos.discount.unlimited")
    with tx():
        subtotal, parts, controlled, line_discount_total = 0.0, [], False, 0.0
        for ln in lines:
            item = Q1("SELECT * FROM items WHERE id=? AND active=1", ln.get("item_id"))
            if not item:
                raise ApiError("An item in this cart no longer exists.")
            pack_size = max(1.0, num(item["pack_size"], 1))
            # New POS clients send pack + loose quantities. Legacy clients may still send qty.
            if "pack_qty" in ln or "loose_qty" in ln:
                pack_qty = num(ln.get("pack_qty"))
                loose_qty = num(ln.get("loose_qty"))
                if pack_qty < 0 or loose_qty < 0:
                    raise ApiError("Pack and loose quantities cannot be negative.")
                qty = r2(pack_qty * pack_size + loose_qty)
            else:
                qty = num(ln.get("qty"))
            if qty <= 0:
                raise ApiError("Every cart line must have a positive quantity.")
            line_disc_pct = num(ln.get("discount_pct"))
            if line_disc_pct < 0 or line_disc_pct > 100:
                raise ApiError("Line discount must be between 0 and 100 percent.")
            if line_disc_pct and not has("pos.discount"):
                raise ApiError("Your role may not give item discounts.")
            if line_disc_pct > max_line_disc + 1e-9 and not unlimited_disc:
                raise ApiError("%s: item discount is above your limit of %.1f%%. A manager must approve a larger discount." % (item["name"], max_line_disc))
            if item["controlled"]:
                controlled = True
                if not has("pos.controlled"):
                    raise ApiError("%s is a controlled drug; your role may not sell it." % item["name"])
            if (item["controlled"] or item["rx"]) and not linked_rx:
                raise ApiError("%s requires a verified clinical prescription linked to this customer." % item["name"])
            if (item["controlled"] or item["rx"]) and not prescription_covers(linked_rx["medicine_text"], item):
                raise ApiError("%s is not written on the linked prescription." % item["name"])
            unit_price = item["price"]
            if rate_category_id:
                rate=Q1("SELECT price FROM item_rates WHERE item_id=? AND category_id=?",item["id"],rate_category_id)
                if rate: unit_price=rate["price"]
            promo=Q1("SELECT discount_pct FROM item_discounts WHERE item_id=? AND active=1 AND (start_date IS NULL OR start_date='' OR start_date<=?) AND (end_date IS NULL OR end_date='' OR end_date>=?) ORDER BY id DESC LIMIT 1",item["id"],today(),today())
            if promo: unit_price=r2(float(unit_price)*(1-max(0,min(100,float(promo['discount_pct'] or 0)))/100))
            list_price = unit_price
            overridden = 0
            if ln.get("unit_price") not in (None, ""):
                asked = r2(num(ln.get("unit_price"), -1))
                if asked < 0:
                    raise ApiError("%s: the unit price cannot be negative." % item["name"])
                if abs(asked - float(unit_price)) > 0.004:
                    if not has("pos.price_override"):
                        raise ApiError("Your role may not change item prices at the till.")
                    unit_price, overridden = asked, 1
            if float(unit_price) <= 0:
                raise ApiError("%s has no sale price. Set its price in Items before selling it." % item["name"])
            for bid, take, cost in allocate(item["id"], qty, warehouse_id):
                net_unit = float(unit_price) * (1 - line_disc_pct / 100.0)
                if cost and net_unit + 0.005 < float(cost) and not has("pos.below_cost"):
                    raise ApiError("%s would be sold below its cost price. A manager must approve a below-cost sale." % item["name"])
                X("UPDATE batches SET qty=qty-? WHERE id=?", take, bid)
                warehouse_stock_adjust(bid,-take,warehouse_id)
                line_discount = r2(take * unit_price * line_disc_pct / 100)
                parts.append((item, bid, take, cost, unit_price, pack_size, line_disc_pct, line_discount, list_price, overridden))
                subtotal += take * unit_price
                line_discount_total += line_discount
        if controlled and not (patient and doctor):
            raise ApiError("Controlled drugs need the patient name and the prescribing doctor.")
        subtotal = r2(subtotal)
        line_discount_total = r2(line_discount_total)
        if discount + line_discount_total > subtotal + 1e-9:
            raise ApiError("Combined item and invoice discounts are larger than the bill.")
        base_after_lines = max(0.0, subtotal - line_discount_total)
        if discount and base_after_lines > 0 and discount / base_after_lines * 100 > max_inv_disc + 1e-9 and not unlimited_disc:
            raise ApiError("Invoice discount is above your limit of %.1f%%. A manager must approve a larger discount." % max_inv_disc)
        total_discount = r2(discount + line_discount_total)
        tax = r2((subtotal - total_discount) * tax_pct / 100)
        total = r2(subtotal - total_discount + tax)

        # ---- tenders (supports split payment). Legacy clients send a single method + paid amount.
        tenders = []
        if isinstance(d.get("payments"), list):
            for p in d["payments"]:
                m = p.get("method") if isinstance(p, dict) else None
                a = r2(num(p.get("amount"))) if isinstance(p, dict) else 0
                if m in ("cash", "card", "mobile") and a > 0:
                    tenders.append([m, a, str(p.get("reference") or "")[:80]])
        else:
            tenders.append([method, r2(num(d.get("paid"), total)), ""])
        advance_used = r2(max(0, num(d.get("advance_used"))))
        if advance_used and not party_id:
            raise ApiError("Select a customer to apply an advance payment.")
        if advance_used > total + 0.01:
            raise ApiError("Advance applied cannot exceed the invoice total.")
        if advance_used:
            available_advance = max(0, -party_balance(party_id))
            if advance_used > available_advance + 0.01:
                raise ApiError("Advance applied exceeds the customer's available credit (%.2f)." % available_advance)
        needed = max(0.0, total - advance_used)
        noncash_in = sum(t[1] for t in tenders if t[0] != "cash")
        cash_in = sum(t[1] for t in tenders if t[0] == "cash")
        if noncash_in > needed + 0.01:
            raise ApiError("Card / mobile amounts cannot exceed the amount due (%.2f)." % needed)
        noncash_applied = min(noncash_in, needed)
        cash_applied = r2(min(cash_in, max(0.0, needed - noncash_applied)))
        change_given = r2(max(0.0, cash_in - cash_applied))
        paid = min(r2(cash_applied + noncash_applied + advance_used), total)
        cash_paid = r2(cash_applied + noncash_applied)          # legacy meaning: tendered payment excluding advance
        due = r2(total - paid)
        applied = []
        left_noncash = noncash_applied
        for m, a, ref in tenders:
            if m == "cash": continue
            use = min(a, left_noncash)
            if use > 0: applied.append((m, r2(use), ref)); left_noncash -= use
        if cash_applied > 0: applied.append(("cash", cash_applied, ""))
        kinds = {m for m, _, _ in applied}
        sale_method = "split" if len(kinds) > 1 else (next(iter(kinds)) if kinds else method)
        if due > 0:
            if not party_id:
                raise ApiError("Choose a customer account to sell on credit.")
            party = Q1("SELECT * FROM parties WHERE id=?", party_id)
            if party_balance(party_id) + due + advance_used > party["credit_limit"] + 1e-9:
                raise ApiError("This would exceed the customer's credit limit (%.2f)." % party["credit_limit"])
        open_session = Q1("SELECT id FROM pos_counter_sessions WHERE user_id=? AND status='Open' ORDER BY id DESC LIMIT 1", g.user['id'])
        counter_session_id = open_session['id'] if open_session else None
        cur = X("""INSERT INTO sales(date,ts,party_id,user_id,subtotal,discount,tax_pct,tax,total,paid,method,
                   patient,doctor,rx_no,note,print_style,warehouse_id,clinical_prescription_id,advance_used,cash_paid,counter_session_id,change_given) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                today(), now(), party_id, g.user["id"], subtotal, total_discount, tax_pct, tax, total, paid,
                sale_method, patient, doctor, rx_no, str(d.get("note") or ""), print_style, warehouse_id, clinical_prescription_id,
                advance_used, cash_paid, counter_session_id, change_given)
        sid = cur.lastrowid
        X("UPDATE sales SET inv_no=? WHERE id=?", "S%06d" % sid, sid)
        for m, a, ref in applied:
            X("INSERT INTO sale_payments(sale_id,method,amount,reference) VALUES(?,?,?,?)", sid, m, a, ref)
        for item, bid, take, cost, unit_price, pack_size, line_disc_pct, line_discount, list_price, overridden in parts:
            X("INSERT INTO sale_lines(sale_id,item_id,batch_id,qty,price,cost,pack_size,discount_pct,discount_amount,list_price,price_overridden) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
              sid, item["id"], bid, take, unit_price, cost, pack_size, line_disc_pct, line_discount, list_price, overridden)
            if overridden:
                audit("price override", "S%06d %s: %.2f -> %.2f" % (sid, item["name"], list_price, unit_price))
            if item["controlled"]:
                X("INSERT INTO narcotics_log(date,sale_id,item_id,batch_id,qty,patient,doctor,rx_no,user_id) "
                  "VALUES(?,?,?,?,?,?,?,?,?)", today(), sid, item["id"], bid, take, patient, doctor, rx_no, g.user["id"])
        ledger_add(party_id, "sale", sid, debit=due, note="Invoice S%06d on credit" % sid)
        if advance_used:
            ledger_add(party_id, "advance_applied", sid, debit=advance_used, note="Customer advance applied to S%06d" % sid)
        if cash_applied > 0:
            cash_add("sale", cash_applied, party_id, "S%06d" % sid)
        for a in alerts:
            X("INSERT INTO sale_alert_log(sale_id,party_id,alert_type,severity,message,action,reason,user_id,ts) VALUES(?,?,?,?,?,?,?,?,?)",
              sid, party_id, a["type"], a["severity"], a["message"][:400],
              "overridden" if a["severity"] == "critical" else "acknowledged", override_reason if a["severity"] == "critical" else "", g.user["id"], now())
        if criticals:
            audit("clinical alert override", "S%06d: %s" % (sid, override_reason))
        audit("sale", "S%06d total %.2f" % (sid, total))
        if linked_rx:
            dispense_prescription(linked_rx, sid)
    return jsonify(id=sid, inv_no="S%06d" % sid, total=total, change=change_given, alerts=len(alerts))


def sale_filters(a):
    """Shared WHERE-clause builder for the sales list, CSV export and analytics."""
    frm, to = a.get("from") or today(), a.get("to") or today()
    q = a.get("q", "").strip()
    user_id = a.get("user_id", type=int) or 0
    party_id = a.get("party_id", type=int) or 0
    status = a.get("status", "")
    pay_method = a.get("method", "")
    item_q = a.get("item", "").strip()
    where, args = ["s.date BETWEEN ? AND ?"], [frm, to]
    if q:
        where.append("s.inv_no LIKE ?"); args.append("%" + q + "%")
    if user_id:
        where.append("s.user_id=?"); args.append(user_id)
    if party_id:
        where.append("s.party_id=?"); args.append(party_id)
    if status == "paid":
        where.append("s.paid>=s.total-0.01 AND COALESCE(s.status,'posted')<>'voided'")
    elif status == "due":
        where.append("s.paid<s.total-0.01 AND COALESCE(s.status,'posted')<>'voided'")
    elif status == "voided":
        where.append("COALESCE(s.status,'posted')='voided'")
    if pay_method in ("cash", "card", "mobile", "split"):
        where.append("(s.method=? OR EXISTS(SELECT 1 FROM sale_payments sp WHERE sp.sale_id=s.id AND sp.method=?))")
        args += [pay_method, pay_method]
    if item_q:
        where.append("EXISTS(SELECT 1 FROM sale_lines sl JOIN items it ON it.id=sl.item_id WHERE sl.sale_id=s.id AND (it.name LIKE ? OR it.generic LIKE ? OR it.code LIKE ? OR it.barcode=?))")
        args += ["%" + item_q + "%", "%" + item_q + "%", "%" + item_q + "%", item_q]
    return " AND ".join(where), args, dict(frm=frm, to=to, q=q, selected_user=user_id, selected_party=party_id,
                                           status=status, pay_method=pay_method, item_q=item_q)


@app.route("/sales")
@perm_required("sales.view")
def sales():
    where, args, ctx = sale_filters(request.args)
    rows = Q("""SELECT s.*, p.name pname, u.username uname,
                (SELECT COUNT(*) FROM sale_lines sl WHERE sl.sale_id=s.id) nlines,
                (SELECT COALESCE(SUM(sl.qty*sl.cost),0) FROM sale_lines sl WHERE sl.sale_id=s.id) cost_total
                FROM sales s LEFT JOIN parties p ON p.id=s.party_id LEFT JOIN users u ON u.id=s.user_id
                WHERE """ + where + " ORDER BY s.id DESC LIMIT 500", *args)
    if request.args.get("format") == "csv":
        out = io.StringIO(); w = csv.writer(out)
        w.writerow(["Invoice", "Date", "Time", "Customer", "Cashier", "Method", "Subtotal", "Discount", "Tax", "Total", "Paid", "Balance", "Status"])
        for r in rows:
            w.writerow([r["inv_no"], r["date"], r["ts"], r["pname"] or "Walk-in", r["uname"], r["method"], r["subtotal"], r["discount"],
                        r["tax"], r["total"], r["paid"], r2(r["total"] - r["paid"]), r["status"] or "posted"])
        audit("sales list exported", "%s to %s" % (ctx["frm"], ctx["to"]))
        return Response(out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=noor-sales-%s-to-%s.csv" % (ctx["frm"], ctx["to"])})
    live = [r for r in rows if (r["status"] or "posted") != "voided"]
    kpi = dict(count=len(live), total=sum(r["total"] for r in live), discount=sum(r["discount"] for r in live),
               tax=sum(r["tax"] for r in live), credit=sum(max(0, r["total"] - r["paid"]) for r in live),
               voided=len(rows) - len(live), profit=None)
    kpi["average"] = kpi["total"] / kpi["count"] if kpi["count"] else 0
    if has("reports.profit"):
        kpi["profit"] = sum(r["subtotal"] - r["discount"] - r["cost_total"] for r in live)
    return render_template("sales.html", rows=rows, kpi=kpi, total=kpi["total"],
                           users=Q("SELECT id,username FROM users WHERE active=1 ORDER BY username"),
                           parties=Q("SELECT id,name FROM parties WHERE active=1 AND kind IN ('customer','both') ORDER BY name"),
                           show_profit=has("reports.profit"), **ctx)


@app.route("/sales/analytics")
@perm_required("reports.view")
def sales_analytics():
    frm = request.args.get("from") or (dt.date.today() - dt.timedelta(days=6)).isoformat()
    to = request.args.get("to") or today()
    base = "s.date BETWEEN ? AND ? AND COALESCE(s.status,'posted')<>'voided'"
    head = Q1("""SELECT COUNT(*) n, COALESCE(SUM(total),0) total, COALESCE(SUM(discount),0) discount, COALESCE(SUM(tax),0) tax,
                 COALESCE(SUM(total-paid),0) credit FROM sales s WHERE """ + base, frm, to)
    voids = Q1("SELECT COUNT(*) n, COALESCE(SUM(total),0) t FROM sales s WHERE s.date BETWEEN ? AND ? AND s.status='voided'", frm, to)
    rets = Q1("SELECT COUNT(*) n, COALESCE(SUM(total),0) t FROM sale_returns WHERE date BETWEEN ? AND ? AND COALESCE(is_void,0)=0", frm, to)
    pay = {}
    for r in Q("SELECT sp.method m, SUM(sp.amount) a FROM sale_payments sp JOIN sales s ON s.id=sp.sale_id WHERE " + base + " GROUP BY sp.method", frm, to):
        pay[r["m"]] = pay.get(r["m"], 0) + (r["a"] or 0)
    for r in Q("SELECT s.method m, SUM(s.cash_paid) a FROM sales s WHERE " + base + " AND NOT EXISTS(SELECT 1 FROM sale_payments p WHERE p.sale_id=s.id) GROUP BY s.method", frm, to):
        pay[r["m"]] = pay.get(r["m"], 0) + (r["a"] or 0)
    adv = Q1("SELECT COALESCE(SUM(advance_used),0) a FROM sales s WHERE " + base, frm, to)["a"]
    hours = {r["h"]: (r["n"], r["t"]) for r in Q("SELECT substr(s.ts,12,2) h, COUNT(*) n, SUM(s.total) t FROM sales s WHERE " + base + " GROUP BY h", frm, to)}
    hourly = [(("%02d" % h), hours.get("%02d" % h, (0, 0))[0], hours.get("%02d" % h, (0, 0))[1] or 0) for h in range(24)]
    days = Q("SELECT s.date d, COUNT(*) n, SUM(s.total) t FROM sales s WHERE " + base + " GROUP BY s.date ORDER BY s.date", frm, to)
    top_items = Q("""SELECT i.name, SUM(l.qty-l.returned_qty) q,
                     SUM((l.qty-l.returned_qty)*l.price - l.discount_amount*(l.qty-l.returned_qty)/NULLIF(l.qty,0)) rev,
                     SUM((l.qty-l.returned_qty)*l.cost) cost
                     FROM sale_lines l JOIN sales s ON s.id=l.sale_id JOIN items i ON i.id=l.item_id
                     WHERE """ + base + " GROUP BY i.id ORDER BY rev DESC LIMIT 10", frm, to)
    staff = Q("""SELECT u.username, COUNT(*) n, SUM(s.total) t, SUM(s.discount) d FROM sales s LEFT JOIN users u ON u.id=s.user_id
                 WHERE """ + base + " GROUP BY u.id ORDER BY t DESC", frm, to)
    overrides = Q1("SELECT COUNT(*) n FROM sale_alert_log WHERE action='overridden' AND substr(ts,1,10) BETWEEN ? AND ?", frm, to)["n"]
    price_changes = Q1("SELECT COUNT(*) n FROM sale_lines l JOIN sales s ON s.id=l.sale_id WHERE l.price_overridden=1 AND " + base, frm, to)["n"]
    return render_template("sales_analytics.html", frm=frm, to=to, head=head, voids=voids, rets=rets, pay=pay, adv=adv, hourly=hourly,
                           days=days, top_items=top_items, staff=staff, overrides=overrides, price_changes=price_changes,
                           show_profit=has("reports.profit"), peak=max([h[2] for h in hourly] + [1]), peak_day=max([r["t"] or 0 for r in days] + [1]))


@app.route("/sale/<int:sid>")
@perm_required("sales.view")
def sale_view(sid):
    s = Q1("""SELECT s.*, p.name pname, u.username uname FROM sales s LEFT JOIN parties p ON p.id=s.party_id
              LEFT JOIN users u ON u.id=s.user_id WHERE s.id=?""", sid)
    if not s:
        abort(404)
    lines = Q("""SELECT l.*, i.name, i.unit, b.batch_no, b.expiry FROM sale_lines l JOIN items i ON i.id=l.item_id
                 LEFT JOIN batches b ON b.id=l.batch_id WHERE l.sale_id=? ORDER BY l.id""", sid)
    style = request.args.get("style") if request.args.get("style") in ("Thermal", "Medium", "A4") else (s["print_style"] or setting("print_style_sale"))
    copies = max(1, min(5, request.args.get("copies", type=int) or int(setting("print_copies", "1"))))
    payments = Q("SELECT method, SUM(amount) amount FROM sale_payments WHERE sale_id=? GROUP BY method", sid)
    returns = Q("SELECT r.*, u.username FROM sale_returns r LEFT JOIN users u ON u.id=r.user_id WHERE r.sale_id=? ORDER BY r.id", sid)
    alerts_log = Q("SELECT * FROM sale_alert_log WHERE sale_id=? ORDER BY id", sid) if has("clinical.view") else []
    if request.args.get("print") == "1":
        copies = 1  # automatic printing after a sale is always a single receipt
    if request.args.get("print") == "1" and printer_settings()["printer_mode"] == "raw":
        return redirect(url_for("direct_print_sale", sid=sid, copies=copies,
                                customer_name=request.args.get("customer_name"),
                                customer_phone=request.args.get("customer_phone")))
    reprint = (s["print_count"] or 0) > 0
    if request.args.get("print") == "1":
        X("UPDATE sales SET print_count=COALESCE(print_count,0)+1 WHERE id=?", sid)
    return render_template("receipt.html", rc=printer_settings(), has_logo=os.path.isfile(logo_path()), s=s, lines=lines, thermal=request.args.get("print") == "1",
                           style=style, copies=copies, payments=payments, returns=returns, alerts_log=alerts_log,
                           reprint=reprint, can_void=has("sales.void"), customer_name=(request.args.get("customer_name") or s["pname"] or "Walk-in"), customer_phone=(request.args.get("customer_phone") or ""))


@app.route("/sale/<int:sid>/bill-picture.png")
@perm_required("sales.view")
def sale_bill_picture(sid):
    """Create a shareable PNG copy of the saved invoice, locally on this server."""
    if Image is None:
        abort(503, description="Install Pillow to enable bill pictures (pip install Pillow).")
    s = Q1("SELECT s.*, p.name pname, u.username uname FROM sales s LEFT JOIN parties p ON p.id=s.party_id LEFT JOIN users u ON u.id=s.user_id WHERE s.id=?", sid)
    if not s:
        abort(404)
    lines = Q("SELECT l.*, i.name FROM sale_lines l JOIN items i ON i.id=l.item_id WHERE l.sale_id=? ORDER BY l.id", sid)
    payments = Q("SELECT method, SUM(amount) amount FROM sale_payments WHERE sale_id=? GROUP BY method", sid)
    cfg = {"shop_name": setting("shop_name", "NOOR POS"), "address": setting("address", ""), "phone": setting("phone", ""), "currency": setting("currency", "Rs"), "receipt_footer": setting("receipt_footer", "Thank you")}
    width = 900
    font_path = next((f for f in ["C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"] if os.path.exists(f)), None)
    bold_path = next((f for f in ["C:/Windows/Fonts/arialbd.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"] if os.path.exists(f)), font_path)
    def font(size, bold=False):
        try: return ImageFont.truetype(bold_path if bold else font_path, size) if (bold_path if bold else font_path) else ImageFont.load_default()
        except Exception: return ImageFont.load_default()
    regular, strong = font(27), font(30, True)
    def safe(v):
        return str(v if v is not None else "")
    rows = []
    rows += [(safe(cfg.get("shop_name", "NOOR POS")), strong), (safe(cfg.get("address", "")), regular), ("Phone: " + safe(cfg.get("phone", "")), regular)]
    rows += [("INVOICE: " + safe(s["inv_no"]), strong), ("Date: " + safe(s["ts"]), regular), ("Customer: " + safe(s["pname"] or "Walk-in"), regular)]
    rows += [("-" * 70, regular), ("ITEM                         QTY       RATE       AMOUNT", strong)]
    for line in lines:
        qty = float(line["qty"] or 0); price = float(line["price"] or 0); disc = float(line["discount_amount"] or 0)
        name = safe(line["name"])
        rows.append((name[:34], regular))
        rows.append((f"                              {qty:g}       {price:,.2f}      {qty*price-disc:,.2f}", regular))
    rows += [("-" * 70, regular), (f"Subtotal: {float(s['subtotal'] or 0):,.2f}", regular)]
    if float(s["discount"] or 0): rows.append((f"Discount: {float(s['discount']):,.2f}", regular))
    if float(s["tax"] or 0): rows.append((f"Tax: {float(s['tax']):,.2f}", regular))
    rows.append((f"TOTAL: {safe(cfg.get('currency','Rs'))} {float(s['total'] or 0):,.2f}", strong))
    if payments:
        for pay in payments: rows.append((f"Paid ({safe(pay['method'])}): {float(pay['amount'] or 0):,.2f}", regular))
    else: rows.append((f"Paid: {float(s['paid'] or 0):,.2f}", regular))
    balance = max(0, float(s["total"] or 0)-float(s["paid"] or 0))
    if balance > .004: rows.append((f"Balance: {balance:,.2f}", strong))
    rows += [(safe(cfg.get("receipt_footer", "Thank you")), regular), ("Generated by NOOR POS", font(20))]
    pad, gap = 40, 18
    heights = []
    for txt, fnt in rows:
        box = fnt.getbbox(txt or " "); heights.append(max(38, box[3]-box[1]+gap))
    height = pad*2 + sum(heights)
    img = Image.new("RGB", (width, height), "white"); draw = ImageDraw.Draw(img)
    y = pad
    for (txt, fnt), h in zip(rows, heights):
        draw.text((pad, y), txt, fill="#111111", font=fnt)
        y += h
    out = io.BytesIO(); img.save(out, format="PNG", optimize=True); out.seek(0)
    return send_file(out, mimetype="image/png", as_attachment=False, download_name=f"NOOR-{s['inv_no']}.png", max_age=0)


RETURN_REASONS = [("wrong-item", "Wrong item dispensed"), ("changed-mind", "Customer changed mind"),
                  ("damaged", "Damaged / defective product"), ("expired", "Expired / near-expiry product"),
                  ("adverse-reaction", "Adverse reaction / not tolerated"), ("prescription-change", "Prescription changed by doctor"),
                  ("other", "Other (explain in note)")]


def reverse_prescription_dispense(sale):
    """Undo the prescription fill linked to a voided invoice."""
    rid = sale["clinical_prescription_id"]
    if not rid:
        return
    rx = Q1("SELECT * FROM clinical_prescriptions WHERE id=?", rid)
    if not rx:
        return
    fills = max(0, (rx["fills_completed"] or 0) - 1)
    X("UPDATE clinical_prescriptions SET status='verified',handed_over_at=NULL,fills_completed=? WHERE id=?", fills, rid)
    plan = Q1("SELECT * FROM clinical_refill_plans WHERE prescription_id=?", rid)
    if plan:
        remaining = max(0, (rx["refills"] or 0) + 1 - fills)
        X("UPDATE clinical_refill_plans SET refills_remaining=?,status='active',next_due=?,updated_at=? WHERE id=?",
          min(remaining, rx["refills"] or 0), today() if fills else plan["next_due"], now(), plan["id"])
    clinical_event(rx["party_id"], "prescription", rid, "prescription_fill_reversed", "handed_over", "verified", "Invoice %s voided" % sale["inv_no"])


def post_sale_return(s, qty_map, mode, reason, note, restock):
    """Post a (partial) customer return. Returns (return_id, refund_total)."""
    net = float(s["subtotal"] or 0) - float(Q1("SELECT COALESCE(SUM(discount_amount),0) d FROM sale_lines WHERE sale_id=?", s["id"])["d"])
    ratio = (s["total"] / net) if net > 0 else 0
    total, got, wrote_off = 0.0, False, False
    for l in Q("SELECT l.*, i.controlled, i.name FROM sale_lines l JOIN items i ON i.id=l.item_id WHERE l.sale_id=?", s["id"]):
        qty = num(qty_map.get(l["id"]))
        if qty <= 0:
            continue
        if qty > l["qty"] - l["returned_qty"] + 1e-9:
            raise ApiError("Cannot return more than was sold (%s)." % l["name"])
        got = True
        X("UPDATE sale_lines SET returned_qty=returned_qty+? WHERE id=?", qty, l["id"])
        if restock and not l["controlled"]:
            X("UPDATE batches SET qty=qty+? WHERE id=?", qty, l["batch_id"])
            warehouse_stock_adjust(l["batch_id"], qty, s["warehouse_id"] or main_warehouse_id())
        else:
            wrote_off = True
            X("INSERT INTO stock_adjustments(date,user_id,item_id,batch_id,qty_change,reason) VALUES(?,?,?,?,0,?)",
              today(), g.user["id"], l["item_id"], l["batch_id"], "Return NOT restocked (%g units, %s): %s" % (qty, s["inv_no"], reason))
        total += qty * (l["price"] - (l["discount_amount"] or 0) / l["qty"]) * ratio
    if not got:
        raise ApiError("Enter a quantity to return.")
    total = r2(total)
    if mode != "credit":
        refunded = Q1("SELECT COALESCE(SUM(total),0) t FROM sale_returns WHERE sale_id=? AND mode<>'credit' AND COALESCE(is_void,0)=0", s["id"])["t"]
        if total > float(s["paid"] or 0) - refunded + 0.01:
            raise ApiError("Refund is more than was paid on this invoice. Choose 'credit' to reduce the customer's balance.")
    cur = X("INSERT INTO sale_returns(sale_id,date,user_id,total,mode,note,reason,restock,refund_method) VALUES(?,?,?,?,?,?,?,?,?)",
            s["id"], today(), g.user["id"], total, mode, note, reason, 0 if wrote_off else 1, mode)
    if mode == "credit":
        ledger_add(s["party_id"], "sale_return", cur.lastrowid, credit=total, note="Return on " + s["inv_no"])
    elif mode == "cash":
        cash_add("sale_return", -total, s["party_id"], s["inv_no"], "Refund")
    audit("sale return", "%s refund %.2f (%s) reason=%s%s" % (s["inv_no"], total, mode, reason, "; written off" if wrote_off else ""))
    return cur.lastrowid, total


@app.route("/returns/sale", methods=["GET", "POST"])
@perm_required("sales.return")
def sale_return():
    inv = request.values.get("inv", "").strip().upper()
    s = Q1("SELECT * FROM sales WHERE inv_no=?", inv) if inv else None
    if inv and not s:
        flash("Invoice not found.", "err")
    window = int(num(setting("return_window_days", "30"), 30))
    age = (dt.date.today() - dt.date.fromisoformat(s["date"])).days if s else 0
    late = bool(s and window > 0 and age > window)
    if s and (s["status"] or "posted") == "voided":
        flash("This invoice has been voided; nothing can be returned against it.", "err")
        s = None
    if s and request.method == "POST":
        mode = request.form.get("mode", "cash")
        if mode not in ("cash", "credit", "card", "mobile"):
            mode = "cash"
        if mode == "credit" and not s["party_id"]:
            raise ApiError("Credit refund needs a customer account on the invoice.")
        reason = request.form.get("reason", "")
        if reason not in dict(RETURN_REASONS):
            raise ApiError("Choose the reason for this return.")
        if reason == "other" and not request.form.get("note", "").strip():
            raise ApiError("Please explain the reason in the note.")
        if late and not has("sales.void"):
            raise ApiError("This invoice is older than the %d-day return window. A manager must process it." % window)
        qty_map = {l["id"]: request.form.get("qty_%d" % l["id"]) for l in Q("SELECT id FROM sale_lines WHERE sale_id=?", s["id"])}
        with tx():
            rid, total = post_sale_return(s, qty_map, mode, reason, request.form.get("note", "")[:500],
                                          request.form.get("restock") == "1")
        extra = " Refund the card / wallet payment through the terminal." if mode in ("card", "mobile") else ""
        flash("Return saved. Refund: %.2f (%s).%s" % (total, mode, extra), "ok")
        return redirect(url_for("sale_view", sid=s["id"]))
    lines = Q("SELECT l.*, i.name, i.controlled FROM sale_lines l JOIN items i ON i.id=l.item_id WHERE l.sale_id=?",
              s["id"]) if s else []
    history = Q("SELECT * FROM sale_returns WHERE sale_id=? ORDER BY id", s["id"]) if s else []
    return render_template("sale_return.html", s=s, lines=lines, inv=inv, reasons=RETURN_REASONS, history=history,
                           late=late, window=window, age=age, can_override=has("sales.void"))


@app.route("/sale/<int:sid>/void", methods=["POST"])
@perm_required("sales.void")
def sale_void(sid):
    s = Q1("SELECT * FROM sales WHERE id=?", sid)
    if not s:
        abort(404)
    if (s["status"] or "posted") == "voided":
        raise ApiError("This invoice is already voided.")
    reason = request.form.get("reason", "").strip()[:300]
    if len(reason) < 5:
        raise ApiError("Enter a reason of at least five characters to void an invoice.")
    if Q1("SELECT 1 FROM sale_returns WHERE sale_id=?", sid):
        raise ApiError("This invoice already has returns. Process any remaining items as a return instead of voiding it.")
    if Q1("SELECT 1 FROM insurance_claims WHERE sale_id=? AND status<>'denied'", sid):
        raise ApiError("This invoice has an insurance claim. Deny or remove the claim before voiding it.")
    restock = request.form.get("restock", "1") == "1"
    with tx():
        for l in Q("SELECT l.*, i.controlled, i.name FROM sale_lines l JOIN items i ON i.id=l.item_id WHERE l.sale_id=?", sid):
            remaining = l["qty"] - l["returned_qty"]
            if remaining <= 0:
                continue
            X("UPDATE sale_lines SET returned_qty=qty WHERE id=?", l["id"])
            if restock and not l["controlled"]:
                X("UPDATE batches SET qty=qty+? WHERE id=?", remaining, l["batch_id"])
                warehouse_stock_adjust(l["batch_id"], remaining, s["warehouse_id"] or main_warehouse_id())
            else:
                X("INSERT INTO stock_adjustments(date,user_id,item_id,batch_id,qty_change,reason) VALUES(?,?,?,?,0,?)",
                  today(), g.user["id"], l["item_id"], l["batch_id"], "Void NOT restocked (%g units, %s): %s" % (remaining, s["inv_no"], reason))
            if l["controlled"]:
                X("INSERT INTO narcotics_log(date,sale_id,item_id,batch_id,qty,patient,doctor,rx_no,user_id) VALUES(?,?,?,?,?,?,?,?,?)",
                  today(), sid, l["item_id"], l["batch_id"], -remaining, s["patient"], s["doctor"], "VOID " + (s["rx_no"] or ""), g.user["id"])
        due = r2(s["total"] - s["paid"])
        if due > 0:
            ledger_add(s["party_id"], "sale_void", sid, credit=due, note="Void of %s: %s" % (s["inv_no"], reason))
        if s["advance_used"]:
            ledger_add(s["party_id"], "advance_restored", sid, credit=s["advance_used"], note="Advance restored: void of %s" % s["inv_no"])
        pays = Q("SELECT method, SUM(amount) amount FROM sale_payments WHERE sale_id=? GROUP BY method", sid)
        cash_back = sum(p["amount"] for p in pays if p["method"] == "cash") if pays else (s["cash_paid"] if s["method"] == "cash" else 0)
        other_back = sum(p["amount"] for p in pays if p["method"] != "cash") if pays else (s["cash_paid"] if s["method"] in ("card", "mobile") else 0)
        if cash_back:
            cash_add("sale_void", -cash_back, s["party_id"], s["inv_no"], "Void: " + reason)
        X("INSERT INTO sale_returns(sale_id,date,user_id,total,mode,note,reason,restock,refund_method,is_void) VALUES(?,?,?,?,?,?,?,?,?,1)",
          sid, today(), g.user["id"], s["total"], "void", reason, "void", 1 if restock else 0, "void")
        X("UPDATE sales SET status='voided',void_reason=?,voided_at=?,voided_by_id=? WHERE id=?", reason, now(), g.user["id"], sid)
        reverse_prescription_dispense(s)
        audit("sale voided", "%s: %s" % (s["inv_no"], reason))
    msg = "Invoice %s voided and stock %s." % (s["inv_no"], "restored" if restock else "written off")
    if other_back:
        msg += " Refund %.2f of card / wallet payments through the payment terminal." % other_back
    flash(msg, "ok")
    return redirect(url_for("sale_view", sid=sid))


# ---------------------------------------------------------------- purchases
def items_json():
    return [dict(id=r["id"], label="%s - %s" % (r["code"], r["name"]), cost=r["cost"], price=r["price"])
            for r in Q("SELECT id,code,name,cost,price FROM items WHERE active=1 ORDER BY name")]


@app.route("/purchases")
@perm_required("purchase.view")
def purchases():
    frm, to = request.args.get("from") or today()[:8] + "01", request.args.get("to") or today()
    rows = Q("""SELECT p.*, pt.name pname FROM purchases p LEFT JOIN parties pt ON pt.id=p.party_id
                WHERE p.date BETWEEN ? AND ? ORDER BY p.id DESC LIMIT 500""", frm, to)
    return render_template("purchases.html", rows=rows, frm=frm, to=to)


@app.route("/purchase/<int:pid>")
@perm_required("purchase.view")
def purchase_view(pid):
    p = Q1("SELECT p.*, pt.name pname FROM purchases p LEFT JOIN parties pt ON pt.id=p.party_id WHERE p.id=?", pid)
    if not p:
        abort(404)
    lines = Q("""SELECT l.*, i.name, b.batch_no, b.expiry FROM purchase_lines l JOIN items i ON i.id=l.item_id
                 JOIN batches b ON b.id=l.batch_id WHERE l.purchase_id=?""", pid)
    style = request.args.get("style") if request.args.get("style") in ("Thermal", "Medium", "A4") else (p["print_style"] or setting("print_style_purchase"))
    copies = max(1, min(5, request.args.get("copies", type=int) or int(setting("print_copies", "1"))))
    return render_template("purchase_view.html", p=p, lines=lines, style=style, copies=copies,
                           thermal=request.args.get("print") == "1")


@app.route("/purchase-scanner")
@perm_required("purchase.create")
def purchase_scanner():
    sups = Q("SELECT id,name FROM parties WHERE active=1 AND kind IN ('supplier','both') ORDER BY name")
    items = Q("SELECT id,code,name,cost,price FROM items WHERE active=1 ORDER BY name")
    return render_template("purchase_scanner.html", sups=sups, items=items)


def _scanner_norm(value):
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def _scanner_text_quality(value):
    """Reject tiny/garbled PDF text layers (e.g. CamScanner watermark layers)."""
    value = value or ""
    useful = re.sub(r"\s+", "", value)
    alpha = len(re.findall(r"[A-Za-z]", value))
    digits = len(re.findall(r"\d", value))
    # A handful of embedded characters or a watermark is not invoice text.
    return len(useful) >= 100 and (alpha + digits) >= 35 and len(re.findall(r"\w+", value)) >= 12


def _scanner_ocr_pil(im, pytesseract):
    """Run OCR on the page and its invoice-table region using alternate layouts."""
    from PIL import ImageOps, ImageEnhance, ImageFilter
    im = im.convert("RGB")
    w, h = im.size
    gray = ImageOps.grayscale(im)
    gray = ImageEnhance.Contrast(gray).enhance(1.8).filter(ImageFilter.SHARPEN)
    variants = [(gray, "--oem 3 --psm 6"), (gray, "--oem 3 --psm 11")]
    # Most supplier invoices place the item grid below the header. OCR that region
    # independently so small header text/watermarks cannot mask the medicine rows.
    top = int(h * 0.16)
    bottom = int(h * 0.94)
    left = int(w * 0.025)
    right = int(w * 0.985)
    table = gray.crop((left, top, right, bottom))
    if table.width and table.height:
        table = table.resize((table.width * 2, table.height * 2))
        variants.extend([(table, "--oem 3 --psm 6"), (table, "--oem 3 --psm 11")])
    outputs = []
    for image, config in variants:
        try:
            result = pytesseract.image_to_string(image, config=config)
            if result and result.strip():
                outputs.append(result.strip())
        except Exception:
            continue
    # Prefer the fullest read while retaining table-only output as a fallback.
    return max(outputs, key=lambda x: (len(x), len(re.findall(r"\d", x))), default="")


def _scanner_suggest_rows(text_out):
    """Conservative line suggestions. OCR-derived fields remain editable/untrusted."""
    from difflib import SequenceMatcher
    catalog = Q("SELECT id,code,name,cost,price FROM items WHERE active=1 ORDER BY name")
    suggestions = []
    seen = set()
    for raw_line in text_out.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip(" |\t")
        if len(line) < 4 or not re.search(r"\d", line):
            continue
        norm_line = _scanner_norm(line)
        words = set(re.findall(r"[a-z0-9]+", line.lower()))
        matches = []
        for item in catalog:
            nm = _scanner_norm(item["name"])
            cd = _scanner_norm(item["code"])
            if nm and (nm in norm_line or (cd and len(cd) >= 3 and cd in norm_line)):
                matches.append((1.0, item))
                continue
            iw = set(re.findall(r"[a-z0-9]+", (item["name"] or "").lower()))
            overlap = len(words & iw) / max(1, len(iw))
            compact_ratio = SequenceMatcher(None, nm, norm_line).ratio() if nm else 0
            # OCR often confuses 0/O, 1/I and drops punctuation; only suggest
            # fuzzy matches when a substantial part of a multiword name agrees.
            if len(iw) >= 2 and overlap >= 0.60:
                matches.append((overlap, item))
            elif len(nm) >= 7 and compact_ratio >= 0.78 and len(norm_line) <= len(nm) * 2.2:
                matches.append((compact_ratio, item))
        if not matches:
            continue
        score, item = max(matches, key=lambda pair: (pair[0], len(_scanner_norm(pair[1]["name"]))))
        # Avoid repeating the same OCR line if page/table OCR variants overlap.
        key = (item["id"], norm_line)
        if key in seen:
            continue
        seen.add(key)
        tail = line
        for token in (item["name"], item["code"]):
            if token:
                tail = re.sub(re.escape(token), " ", tail, flags=re.I)
        expiry = ""
        dm = re.search(r"\b(0?[1-9]|1[0-2])[/.-](20\d{2}|\d{2})\b|\b(20\d{2})[-/](0?[1-9]|1[0-2])\b", tail)
        if dm:
            if dm.group(3): expiry = "%04d-%02d" % (int(dm.group(3)), int(dm.group(4)))
            else:
                yr = int(dm.group(2)); yr = yr + 2000 if yr < 100 else yr
                expiry = "%04d-%02d" % (yr, int(dm.group(1)))
        nums = re.findall(r"(?<![A-Za-z])\d+(?:[.,]\d+)?", tail)
        qty = cost = price = ""
        if len(nums) >= 3:
            qty, cost = nums[-3].replace(",", "."), nums[-2].replace(",", ".")
        elif len(nums) == 2:
            qty, cost = nums[-2].replace(",", "."), nums[-1].replace(",", ".")
        batch = ""
        bm = re.search(r"(?:batch|b\.\s*no\.?|lot)\s*[:#-]?\s*([A-Z0-9-]{3,})", tail, re.I)
        if bm: batch = bm.group(1)
        if expiry and len(nums) >= 2:
            exp_nums = re.findall(r"\d+", expiry.replace("-", ""))
            if exp_nums and nums[-1] in exp_nums: qty = cost = ""
        suggestions.append({"item_id": item["id"], "item_name": item["name"], "batch": batch,
                            "expiry": expiry, "qty": qty, "cost": cost, "price": price,
                            "source_line": line, "match_score": round(float(score), 2), "needs_review": True})
    # Keep the full reviewable invoice set; the UI, not OCR, must not silently
    # discard later invoice lines. The request-size and PDF-page guards bound work.
    return suggestions[:1000]


@app.route("/api/purchase-scanner/extract", methods=["POST"])
@perm_required("purchase.create")
def purchase_scanner_extract():
    f = request.files.get("document")
    if not f or not f.filename:
        raise ApiError("Choose a PDF or image first.")
    name = secure_filename(f.filename)
    ext = os.path.splitext(name)[1].lower()
    if ext not in (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"):
        raise ApiError("Supported formats: PDF, PNG, JPG, TIFF, BMP and WEBP.")
    raw = f.read()
    if not raw or len(raw) > 12 * 1024 * 1024:
        raise ApiError("The document is empty or exceeds 12 MB.")
    text_out, warnings = "", []
    if os.name == "nt":
        configured_tesseract = os.environ.get("NOOR_TESSERACT_CMD")
        candidates = ([configured_tesseract] if configured_tesseract else [])
        candidates.extend((r"C:\\Program Files\\Tesseract-OCR\\tesseract.exe",
                           r"C:\\Program Files (x86)\\Tesseract-OCR\\tesseract.exe"))
        for candidate in candidates:
            if os.path.isfile(candidate):
                os.environ["PATH"] = os.path.dirname(candidate) + os.pathsep + os.environ.get("PATH", "")
                tessdata = os.path.join(os.path.dirname(candidate), "tessdata")
                if os.path.isdir(tessdata):
                    os.environ["TESSDATA_PREFIX"] = tessdata
                import pytesseract
                pytesseract.pytesseract.tesseract_cmd = candidate
                break
    try:
        if ext == ".pdf":
            try:
                from pypdf import PdfReader
                reader = PdfReader(io.BytesIO(raw))
                page_count = len(reader.pages)
                pages_to_read = min(page_count, 100)
                text_out = "\n".join((reader.pages[index].extract_text() or "") for index in range(pages_to_read))
                if page_count > pages_to_read:
                    warnings.append("This PDF has %d pages. The first %d pages were processed to protect server performance; split the remaining pages into another document." % (page_count, pages_to_read))
            except ImportError:
                warnings.append("PDF text support missing: install requirements.txt (pypdf).")
            # Do not trust a tiny embedded text layer. CamScanner and similar apps
            # can expose only a watermark while the real invoice exists as pixels.
            if not _scanner_text_quality(text_out):
                try:
                    import fitz
                    import pytesseract
                    from PIL import Image as PILImage
                    doc = fitz.open(stream=raw, filetype="pdf")
                    ocr_pages = []
                    try:
                        for page_index in range(min(len(doc), 100)):
                            page = doc.load_page(page_index)
                            pix = page.get_pixmap(matrix=fitz.Matrix(2.5, 2.5), alpha=False)
                            with PILImage.open(io.BytesIO(pix.tobytes("png"))) as im:
                                ocr_pages.append(_scanner_ocr_pil(im, pytesseract))
                    finally:
                        doc.close()
                    ocr_text = "\n".join(x for x in ocr_pages if x)
                    if _scanner_text_quality(ocr_text) or len(ocr_text) > len(text_out):
                        text_out = ocr_text
                except Exception as e:
                    warnings.append("Scanned-PDF OCR unavailable. Install Tesseract OCR and requirements.txt packages. Details: %s" % str(e)[:140])
            else:
                # Even with a usable text layer, OCR the page images when it is
                # unusually short; this catches invoices whose table is image-only.
                if len(re.sub(r"\s+", "", text_out)) < 450:
                    try:
                        import fitz, pytesseract
                        from PIL import Image as PILImage
                        doc = fitz.open(stream=raw, filetype="pdf")
                        ocr_pages = []
                        try:
                            for page_index in range(min(len(doc), 100)):
                                page = doc.load_page(page_index)
                                pix = page.get_pixmap(matrix=fitz.Matrix(2.5, 2.5), alpha=False)
                                with PILImage.open(io.BytesIO(pix.tobytes("png"))) as im:
                                    ocr_pages.append(_scanner_ocr_pil(im, pytesseract))
                        finally:
                            doc.close()
                        ocr_text = "\n".join(ocr_pages)
                        if len(ocr_text) > len(text_out) * 1.25:
                            text_out = ocr_text
                    except Exception as e:
                        warnings.append("Supplementary invoice OCR unavailable: %s" % str(e)[:120])
        else:
            try:
                from PIL import Image as PILImage
                import pytesseract
                im = PILImage.open(io.BytesIO(raw))
                text_out = _scanner_ocr_pil(im, pytesseract)
            except Exception as e:
                warnings.append("Image OCR unavailable. Install Tesseract OCR and requirements.txt packages. Details: %s" % str(e)[:140])
    except Exception as e:
        warnings.append("Document reading issue: %s" % str(e)[:180])
    candidates = [re.sub(r"\s+", " ", ln).strip(" |\t")[:500]
                  for ln in text_out.splitlines() if len(ln.strip()) >= 3 and re.search(r"\d", ln)]
    suggestions = _scanner_suggest_rows(text_out) if text_out.strip() else []
    if text_out.strip() and not suggestions:
        warnings.append("Text was read, but no confident catalogue medicine-line matches were found. Add or match lines manually.")
    if suggestions:
        warnings.append("OCR matches are suggestions only. Check all rows, quantities, batch numbers, expiry dates and costs against the original invoice.")
    return jsonify(text=text_out[:100000], candidate_lines=candidates[:1000], suggested_rows=suggestions,
                   warnings=warnings,
                   message=("Text extracted. Suggested medicine matches are drafts; verify every field before posting." if text_out.strip() else "No readable text was found. Check OCR installation or enter purchase lines manually."))


@app.route("/purchases/new")
@perm_required("purchase.create")
def purchase_new():
    sups = Q("SELECT id,name FROM parties WHERE active=1 AND kind IN ('supplier','both') ORDER BY name")
    return render_template("purchase_form.html", sups=sups, items=[])


@app.route("/api/purchase", methods=["POST"])
@perm_required("purchase.create")
def api_purchase():
    d = request.get_json(force=True, silent=True) or {}
    lines = d.get("lines") or []
    if not lines:
        raise ApiError("Add at least one line.")
    if not d.get("party_id"):
        raise ApiError("Choose a supplier.")
    party_id = int(d["party_id"])
    discount = r2(num(d.get("discount")))
    with tx():
        subtotal, done = 0.0, []
        for ln in lines:
            item = Q1("SELECT * FROM items WHERE id=?", ln.get("item_id"))
            qty, cost = num(ln.get("qty")), num(ln.get("cost"))
            bno = (ln.get("batch_no") or "").strip()
            if not item or qty <= 0 or cost < 0 or not bno:
                raise ApiError("Every line needs an item, batch number, quantity and cost.")
            exp = incoming_expiry(ln.get("expiry"), item)
            b = Q1("SELECT id FROM batches WHERE item_id=? AND batch_no=? AND COALESCE(expiry,'')=COALESCE(?,'')",
                   item["id"], bno, exp)
            if b:
                bid = b["id"]
                X("UPDATE batches SET cost=? WHERE id=?", cost, bid)
            else:
                bid = X("INSERT INTO batches(item_id,batch_no,expiry,qty,cost) VALUES(?,?,?,?,?)",
                        item["id"], bno, exp, 0, cost).lastrowid
            # Incoming stock first covers quantities previously sold while stock
            # was unavailable. Only the remainder becomes physical batch stock.
            remaining = qty
            shortages = Q("SELECT id, qty FROM batches WHERE item_id=? AND batch_no='NEGATIVE-STOCK' AND expiry IS NULL AND qty<0 ORDER BY id", item["id"])
            for shortage in shortages:
                if remaining <= 1e-9:
                    break
                cover = min(remaining, -shortage["qty"])
                X("UPDATE batches SET qty=qty+? WHERE id=?", cover, shortage["id"])
                warehouse_stock_adjust(shortage["id"], cover, main_warehouse_id())
                remaining -= cover
            if remaining > 1e-9:
                X("UPDATE batches SET qty=qty+? WHERE id=?", remaining, bid)
                warehouse_stock_adjust(bid,remaining,main_warehouse_id())
            X("UPDATE items SET cost=? WHERE id=?", cost, item["id"])
            if num(ln.get("price")) > 0:
                X("UPDATE items SET price=? WHERE id=?", num(ln["price"]), item["id"])
            subtotal += qty * cost
            done.append((item["id"], bid, qty, cost))
        subtotal = r2(subtotal)
        if discount > subtotal:
            raise ApiError("Discount is larger than the purchase.")
        total = r2(subtotal - discount)
        paid = max(0.0, min(r2(num(d.get("paid"))), total))
        print_style = d.get("print_style") if d.get("print_style") in ("Thermal", "Medium", "A4") else setting("print_style_purchase")
        cur = X("INSERT INTO purchases(date,party_id,supplier_inv,user_id,subtotal,discount,total,paid,note,print_style,warehouse_id) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)", today(), party_id, d.get("supplier_inv", ""), g.user["id"],
                subtotal, discount, total, paid, d.get("note", ""), print_style, main_warehouse_id())
        pid = cur.lastrowid
        X("UPDATE purchases SET pur_no=? WHERE id=?", "P%06d" % pid, pid)
        for iid, bid, qty, cost in done:
            X("INSERT INTO purchase_lines(purchase_id,item_id,batch_id,qty,cost) VALUES(?,?,?,?,?)",
              pid, iid, bid, qty, cost)
        ledger_add(party_id, "purchase", pid, credit=total - paid, note="Purchase P%06d" % pid)
        cash_add("purchase", -paid, party_id, "P%06d" % pid)
        audit("purchase", "P%06d total %.2f" % (pid, total))
    return jsonify(id=pid)


@app.route("/returns/purchase", methods=["GET", "POST"])
@perm_required("purchase.return")
def purchase_return():
    sups = Q("SELECT id,name FROM parties WHERE active=1 AND kind IN ('supplier','both') ORDER BY name")
    if request.method == "POST":
        pid = int(request.form.get("party_id") or 0)
        mode = "cash" if request.form.get("mode") == "cash" else "credit"
        if not pid:
            raise ApiError("Choose the supplier.")
        with tx():
            total = 0.0
            for b in Q("SELECT b.*,COALESCE(ws.qty,0) location_qty FROM batches b LEFT JOIN warehouse_stock ws ON ws.batch_id=b.id AND ws.warehouse_id=? WHERE COALESCE(ws.qty,0)>0",main_warehouse_id()):
                qty = num(request.form.get("qty_%d" % b["id"]))
                if qty <= 0:
                    continue
                if qty > b["location_qty"] + 1e-9:
                    raise ApiError("Cannot return more than is in stock at the Main Store.")
                X("UPDATE batches SET qty=qty-? WHERE id=?", qty, b["id"])
                warehouse_stock_adjust(b["id"],-qty,main_warehouse_id())
                total += qty * b["cost"]
            total = r2(total)
            if total <= 0:
                raise ApiError("Enter a quantity to return.")
            cur = X("INSERT INTO purchase_returns(date,party_id,user_id,total,mode,note) VALUES(?,?,?,?,?,?)",
                    today(), pid, g.user["id"], total, mode, request.form.get("note", ""))
            if mode == "credit":
                ledger_add(pid, "purchase_return", cur.lastrowid, debit=total, note="Returned goods")
            else:
                cash_add("purchase_return", total, pid, "PR%d" % cur.lastrowid, "Supplier refund")
            audit("purchase return", "supplier #%s value %.2f (%s)" % (pid, total, mode))
        flash("Supplier return saved (%.2f)." % total, "ok")
        return redirect(url_for("stock"))
    q = request.args.get("q", "").strip()
    rows = Q("""SELECT b.*, i.name, i.code FROM batches b JOIN items i ON i.id=b.item_id
                WHERE b.qty>0 AND (?='' OR i.name LIKE ? OR i.code LIKE ? OR b.batch_no LIKE ?)
                ORDER BY b.expiry, i.name LIMIT 300""", q, "%" + q + "%", "%" + q + "%", "%" + q + "%")
    return render_template("purchase_return.html", rows=rows, sups=sups, q=q)


# -------------------------------------------------------------------- stock intelligence (Phase 2)
@app.route("/stock/insights")
@perm_required("stock.view")
def stock_insights():
    today_iso = today()
    soon_iso = (dt.date.today() + dt.timedelta(days=90)).isoformat()
    expired = Q("SELECT b.id, i.name, i.code, b.batch_no, b.expiry, b.qty FROM batches b JOIN items i ON i.id=b.item_id WHERE b.qty>0 AND b.expiry IS NOT NULL AND b.expiry<? ORDER BY b.expiry, i.name", today_iso)
    expiring = Q("SELECT b.id, i.name, i.code, b.batch_no, b.expiry, b.qty FROM batches b JOIN items i ON i.id=b.item_id WHERE b.qty>0 AND b.expiry>=? AND b.expiry<=? ORDER BY b.expiry, i.name", today_iso, soon_iso)
    negative = Q("SELECT b.id, i.name, i.code, b.batch_no, b.expiry, b.qty FROM batches b JOIN items i ON i.id=b.item_id WHERE b.qty<0 ORDER BY i.name")
    low_stock = Q("SELECT i.id, i.name, i.code, i.reorder, COALESCE(SUM(CASE WHEN b.expiry IS NULL OR b.expiry>=? THEN b.qty ELSE 0 END),0) stock FROM items i LEFT JOIN batches b ON b.item_id=i.id WHERE i.active=1 AND i.reorder>0 GROUP BY i.id HAVING stock<=i.reorder ORDER BY stock, i.name", today_iso)
    out_of_stock = Q("SELECT i.id, i.name, i.code, i.reorder, COALESCE(SUM(CASE WHEN b.expiry IS NULL OR b.expiry>=? THEN b.qty ELSE 0 END),0) stock FROM items i LEFT JOIN batches b ON b.item_id=i.id WHERE i.active=1 GROUP BY i.id HAVING stock<=0 ORDER BY i.name", today_iso)
    return render_template("stock_insights.html", expired=expired, expiring=expiring, negative=negative, low_stock=low_stock, out_of_stock=out_of_stock, today_iso=today_iso, soon_iso=soon_iso)

# -------------------------------------------------------------------- stock
@app.route("/stock")
@perm_required("stock.view")
def stock():
    q = request.args.get("q", "").strip()
    like = "%" + q + "%"
    rows = Q("""SELECT b.*, i.name, i.code, i.price FROM batches b JOIN items i ON i.id=b.item_id
                WHERE b.qty<>0 AND (?='' OR i.name LIKE ? OR i.code LIKE ? OR b.batch_no LIKE ?)
                ORDER BY i.name, b.expiry LIMIT 1000""", q, like, like, like)
    soon = (dt.date.today() + dt.timedelta(days=90)).isoformat()
    return render_template("stock.html", rows=rows, q=q, soon=soon, show_cost=has("reports.profit"))


@app.route("/stock/adjust", methods=["GET", "POST"])
@perm_required("stock.adjust")
def stock_adjust():
    if request.method == "POST":
        bid, change = int(request.form.get("batch_id") or 0), num(request.form.get("change"))
        reason = request.form.get("reason", "").strip()
        b = Q1("SELECT * FROM batches WHERE id=?", bid)
        warehouse_id=request.form.get('warehouse_id',type=int) or main_warehouse_id()
        local=Q1('SELECT qty FROM warehouse_stock WHERE warehouse_id=? AND batch_id=?',warehouse_id,bid)
        local_qty=float(local['qty']) if local else 0.0
        if not b or change == 0 or not reason:
            raise ApiError("Pick a batch, enter a non-zero change and give a reason.")
        if local_qty + change < -1e-9:
            raise ApiError("That would make the batch negative in the selected warehouse.")
        with tx():
            X("UPDATE batches SET qty=qty+? WHERE id=?", change, bid)
            warehouse_stock_adjust(bid,change,warehouse_id)
            X("INSERT INTO stock_adjustments(date,user_id,item_id,batch_id,qty_change,reason,warehouse_id) VALUES(?,?,?,?,?,?,?)",
              today(), g.user["id"], b["item_id"], bid, change, reason, warehouse_id)
            audit("stock adjustment", "batch #%s %+g (%s)" % (bid, change, reason))
        flash("Stock adjusted.", "ok")
        return redirect(url_for("stock"))
    batches = [dict(id=r["id"], label="%s | batch %s | exp %s | qty %g" % (r["name"], r["batch_no"], r["expiry"] or "-", r["qty"]))
               for r in Q("SELECT b.*, i.name FROM batches b JOIN items i ON i.id=b.item_id ORDER BY i.name, b.expiry")]
    return render_template("stock_adjust.html", batches=batches, warehouses=Q("SELECT id,name FROM warehouses WHERE active=1 ORDER BY name"))


# --------------------------------------------------------------------- cash
@app.route("/cash", methods=["GET", "POST"])
@perm_required("cash.view")
def cash():
    if request.method == "POST":
        if not has("cash.post"):
            abort(403)
        kind, amt = request.form.get("kind"), r2(num(request.form.get("amount")))
        pid = int(request.form.get("party_id") or 0) or None
        note = request.form.get("note", "").strip()
        if amt <= 0:
            raise ApiError("Enter an amount.")
        with tx():
            if kind == "receipt":
                if not pid:
                    raise ApiError("Choose the customer.")
                cash_add("receipt", amt, pid, "", note)
                ledger_add(pid, "receipt", 0, credit=amt, note=note or "Payment received")
            elif kind == "payment":
                if not pid:
                    raise ApiError("Choose the supplier.")
                cash_add("payment", -amt, pid, "", note)
                ledger_add(pid, "payment", 0, debit=amt, note=note or "Payment made")
            elif kind == "expense":
                if not note:
                    raise ApiError("Describe the expense.")
                cash_add("expense", -amt, None, "", note)
            else:
                raise ApiError("Bad entry type.")
            audit("cash " + kind, "%.2f %s" % (amt, note))
        flash("Posted.", "ok")
        return redirect(url_for("cash"))
    frm, to = request.args.get("from") or today(), request.args.get("to") or today()
    opening = Q1("SELECT COALESCE(SUM(amount),0) FROM cash_book WHERE date<?", frm)[0]
    rows = Q("""SELECT c.*, p.name pname, u.username uname FROM cash_book c LEFT JOIN parties p ON p.id=c.party_id
                LEFT JOIN users u ON u.id=c.user_id WHERE c.date BETWEEN ? AND ? ORDER BY c.id""", frm, to)
    parties_ = Q("SELECT id,name,kind FROM parties WHERE active=1 AND kind<>'patient' ORDER BY name")
    return render_template("cash.html", rows=rows, opening=opening, frm=frm, to=to, parties=parties_)


@app.route("/parties/<int:pid>/ledger")
@perm_required("parties.view")
def party_ledger(pid):
    p = Q1("SELECT * FROM parties WHERE id=?", pid)
    if not p:
        abort(404)
    rows, bal = [], 0.0
    for r in Q("SELECT * FROM ledger WHERE party_id=? ORDER BY id", pid):
        bal += r["debit"] - r["credit"]
        rows.append((r, r2(bal)))
    return render_template("party_ledger.html", p=p, rows=rows, bal=r2(bal))


# ------------------------------------------------------------------ reports
def _range():
    a = request.args
    return a.get("from") or today()[:8] + "01", a.get("to") or today()


def rep_sales_summary():
    f, t = _range()
    rows = Q("""SELECT date, COUNT(*), SUM(subtotal), SUM(discount), SUM(tax), SUM(total), SUM(paid), SUM(total-paid)
                FROM sales WHERE date BETWEEN ? AND ? AND COALESCE(status,'posted')<>'voided' GROUP BY date ORDER BY date""", f, t)
    return ["Date", "Invoices", "Subtotal", "Discount", "Tax", "Total", "Paid", "On credit"], rows, True


def rep_sales_detail():
    f, t = _range()
    rows = Q("""SELECT s.date, s.inv_no, i.name, b.batch_no, l.qty, l.price, l.qty*l.price
                FROM sale_lines l JOIN sales s ON s.id=l.sale_id JOIN items i ON i.id=l.item_id
                LEFT JOIN batches b ON b.id=l.batch_id WHERE s.date BETWEEN ? AND ? ORDER BY s.id""", f, t)
    return ["Date", "Invoice", "Item", "Batch", "Qty", "Price", "Amount"], rows, False


def rep_profit():
    f, t = _range()
    rows = Q("""SELECT i.name, SUM(l.qty-l.returned_qty) q,
                SUM((l.qty-l.returned_qty)*l.price*CASE WHEN s.subtotal>0 THEN (s.subtotal-s.discount)/s.subtotal ELSE 1 END) rev,
                SUM((l.qty-l.returned_qty)*l.cost) cost
                FROM sale_lines l JOIN sales s ON s.id=l.sale_id JOIN items i ON i.id=l.item_id
                WHERE s.date BETWEEN ? AND ? GROUP BY i.id ORDER BY rev DESC""", f, t)
    out = [(r["name"], r["q"], r2(r["rev"]), r2(r["cost"]), r2(r["rev"] - r["cost"])) for r in rows]
    return ["Item", "Qty sold", "Revenue (net of discount, before tax)", "Cost", "Profit"], out, True


def rep_purchase_summary():
    f, t = _range()
    rows = Q("""SELECT p.date, p.pur_no, pt.name, p.supplier_inv, p.total, p.paid, p.total-p.paid
                FROM purchases p LEFT JOIN parties pt ON pt.id=p.party_id WHERE p.date BETWEEN ? AND ? ORDER BY p.id""", f, t)
    return ["Date", "No.", "Supplier", "Supplier inv.", "Total", "Paid", "Owed"], rows, False


def rep_stock_valuation():
    rows = Q("""SELECT i.code, i.name, SUM(b.qty), SUM(b.qty*b.cost), SUM(b.qty*i.price)
                FROM batches b JOIN items i ON i.id=b.item_id WHERE b.qty>0 GROUP BY i.id ORDER BY i.name""")
    return ["Code", "Item", "Qty", "Value at cost", "Value at sale price"], rows, True


def rep_expiry():
    days = int(num(request.args.get("days"), 90))
    lim = (dt.date.today() + dt.timedelta(days=days)).isoformat()
    rows = Q("""SELECT i.name, b.batch_no, b.expiry, b.qty, b.qty*b.cost,
                CASE WHEN b.expiry<? THEN 'EXPIRED' ELSE 'expiring' END
                FROM batches b JOIN items i ON i.id=b.item_id WHERE b.qty>0 AND b.expiry<=? ORDER BY b.expiry""", today(), lim)
    return ["Item", "Batch", "Expiry", "Qty", "Value at cost", "Status"], rows, False


def rep_low_stock():
    rows = Q("""SELECT i.code, i.name, i.reorder, COALESCE(SUM(CASE WHEN b.expiry IS NULL OR b.expiry>=? THEN b.qty END),0) s
                FROM items i LEFT JOIN batches b ON b.item_id=i.id WHERE i.active=1 AND i.reorder>0
                GROUP BY i.id HAVING s<=i.reorder ORDER BY i.name""", today())
    return ["Code", "Item", "Reorder level", "In stock"], rows, False


def rep_party_balances():
    rows = Q("""SELECT p.name, p.kind, p.phone, COALESCE(SUM(l.debit)-SUM(l.credit),0) b FROM parties p
                LEFT JOIN ledger l ON l.party_id=p.id WHERE p.active=1 GROUP BY p.id HAVING ABS(b)>0.004 ORDER BY b DESC""")
    out = [(r["name"], r["kind"], r["phone"], r2(r["b"]) if r["b"] > 0 else 0, r2(-r["b"]) if r["b"] < 0 else 0) for r in rows]
    return ["Party", "Type", "Phone", "They owe us", "We owe them"], out, True


def rep_narcotics():
    f, t = _range()
    rows = Q("""SELECT n.date, s.inv_no, i.name, b.batch_no, n.qty, n.patient, n.doctor, n.rx_no, u.username
                FROM narcotics_log n JOIN items i ON i.id=n.item_id LEFT JOIN batches b ON b.id=n.batch_id
                LEFT JOIN sales s ON s.id=n.sale_id LEFT JOIN users u ON u.id=n.user_id
                WHERE n.date BETWEEN ? AND ? ORDER BY n.id""", f, t)
    return ["Date", "Invoice", "Drug", "Batch", "Qty", "Patient", "Doctor", "Rx no.", "Sold by"], rows, False


def rep_audit():
    f, t = _range()
    rows = Q("SELECT ts, username, action, detail FROM audit_log WHERE substr(ts,1,10) BETWEEN ? AND ? ORDER BY id DESC LIMIT 2000", f, t)
    return ["Time", "User", "Action", "Detail"], rows, False


def rep_item_list():
    rows=Q("SELECT code,barcode,name,generic,manufacturer,category,unit,cost,price,reorder,controlled,rx FROM items WHERE active=1 ORDER BY name")
    return ["Code","Barcode","Item","Generic","Manufacturer","Category","Unit","Cost","Price","Reorder","Controlled","Rx"],rows,False

def rep_current_stock():
    rows=Q("SELECT w.name warehouse,i.code,i.name,b.batch_no,b.expiry,ws.qty,b.cost,ws.qty*b.cost value FROM warehouse_stock ws JOIN warehouses w ON w.id=ws.warehouse_id JOIN batches b ON b.id=ws.batch_id JOIN items i ON i.id=b.item_id WHERE ABS(ws.qty)>0.000001 ORDER BY w.name,i.name,b.expiry")
    return ["Warehouse","Code","Item","Batch","Expiry","Qty","Cost","Stock value"],rows,True

def rep_item_ledger():
    f,t=_range()
    rows=Q("""SELECT date,reference,item,batch,movement,qty FROM (
      SELECT s.date date,s.inv_no reference,i.name item,b.batch_no batch,'Sale' movement,-l.qty qty FROM sale_lines l JOIN sales s ON s.id=l.sale_id JOIN items i ON i.id=l.item_id LEFT JOIN batches b ON b.id=l.batch_id WHERE s.date BETWEEN ? AND ?
      UNION ALL SELECT p.date,p.pur_no,i.name,b.batch_no,'Purchase',l.qty FROM purchase_lines l JOIN purchases p ON p.id=l.purchase_id JOIN items i ON i.id=l.item_id LEFT JOIN batches b ON b.id=l.batch_id WHERE p.date BETWEEN ? AND ?
      UNION ALL SELECT a.date,'ADJ-'||a.id,i.name,b.batch_no,'Adjustment',a.qty_change FROM stock_adjustments a JOIN items i ON i.id=a.item_id LEFT JOIN batches b ON b.id=a.batch_id WHERE a.date BETWEEN ? AND ?
    ) ORDER BY date,reference,item""",f,t,f,t,f,t)
    return ["Date","Reference","Item","Batch","Movement","Qty (+in / -out)"],rows,False

def rep_purchase_detail():
    f,t=_range()
    rows=Q("SELECT p.date,p.pur_no,pt.name supplier,p.supplier_inv,i.code,i.name,b.batch_no,b.expiry,l.qty,l.cost,l.qty*l.cost amount FROM purchase_lines l JOIN purchases p ON p.id=l.purchase_id LEFT JOIN parties pt ON pt.id=p.party_id JOIN items i ON i.id=l.item_id LEFT JOIN batches b ON b.id=l.batch_id WHERE p.date BETWEEN ? AND ? ORDER BY p.id,i.name",f,t)
    return ["Date","Purchase","Supplier","Supplier Inv.","Code","Item","Batch","Expiry","Qty","Cost","Amount"],rows,False

def rep_journal_book():
    f,t=_range()
    rows=Q("SELECT j.date,j.entry_no,j.memo,a.code,a.name,l.debit,l.credit FROM journal_lines l JOIN journal_entries j ON j.id=l.journal_id JOIN accounts a ON a.id=l.account_id WHERE j.date BETWEEN ? AND ? ORDER BY j.date,j.id,l.id",f,t)
    return ["Date","Voucher","Narration","Account Code","Account","Debit","Credit"],rows,True

def rep_trial_balance():
    f,t=_range()
    rows=Q("SELECT a.code,a.name,a.type,COALESCE(SUM(CASE WHEN j.id IS NOT NULL THEN l.debit ELSE 0 END),0) debit,COALESCE(SUM(CASE WHEN j.id IS NOT NULL THEN l.credit ELSE 0 END),0) credit FROM accounts a LEFT JOIN journal_lines l ON l.account_id=a.id LEFT JOIN journal_entries j ON j.id=l.journal_id AND j.date BETWEEN ? AND ? WHERE a.active=1 GROUP BY a.id ORDER BY a.code",f,t)
    out=[]
    for r in rows:
        net=float(r['debit'] or 0)-float(r['credit'] or 0)
        out.append((r['code'],r['name'],r['type'],r2(max(net,0)),r2(max(-net,0))))
    return ["Code","Account","Type","Debit balance","Credit balance"],out,True

def rep_cash_book():
    f,t=_range()
    rows=Q("SELECT c.date,c.kind,c.ref,p.name,c.amount,c.note,u.username FROM cash_book c LEFT JOIN parties p ON p.id=c.party_id LEFT JOIN users u ON u.id=c.user_id WHERE c.date BETWEEN ? AND ? ORDER BY c.id",f,t)
    return ["Date","Type","Reference","Party","Amount","Narration","User"],rows,False

def rep_store_summary():
    rows=Q("SELECT w.name,COUNT(DISTINCT b.item_id) items,SUM(ws.qty) qty,SUM(ws.qty*b.cost) cost_value FROM warehouses w LEFT JOIN warehouse_stock ws ON ws.warehouse_id=w.id LEFT JOIN batches b ON b.id=ws.batch_id GROUP BY w.id ORDER BY w.name")
    return ["Warehouse","Distinct items","Units (net)","Stock value at cost"],rows,True

def rep_monthly_manufacturer_sales():
    f,t=_range()
    rows=Q("SELECT substr(s.date,1,7) month,COALESCE(i.manufacturer,'Unspecified') manufacturer,SUM(l.qty-l.returned_qty) qty,SUM((l.qty-l.returned_qty)*l.price) gross FROM sale_lines l JOIN sales s ON s.id=l.sale_id JOIN items i ON i.id=l.item_id WHERE s.date BETWEEN ? AND ? GROUP BY substr(s.date,1,7),i.manufacturer ORDER BY month,manufacturer",f,t)
    return ["Month","Manufacturer","Qty sold","Gross sales"],rows,True

def rep_day_book():
    f,t=_range()
    rows=Q("SELECT s.date,'Sale' kind,s.inv_no reference,COALESCE(p.name,'Walk-in') party,s.total amount FROM sales s LEFT JOIN parties p ON p.id=s.party_id WHERE s.date BETWEEN ? AND ? AND COALESCE(s.status,'posted')<>'voided' UNION ALL SELECT pu.date,'Purchase',pu.pur_no,COALESCE(pa.name,'Supplier'),-pu.total FROM purchases pu LEFT JOIN parties pa ON pa.id=pu.party_id WHERE pu.date BETWEEN ? AND ? UNION ALL SELECT c.date,c.kind,c.ref,COALESCE(pa.name,''),c.amount FROM cash_book c LEFT JOIN parties pa ON pa.id=c.party_id WHERE c.date BETWEEN ? AND ? ORDER BY 1,2,3",f,t,f,t,f,t)
    return ["Date","Type","Reference","Party","Amount (+ receipt / - payment)"],rows,False


def rep_invoice_profit():
    f,t=_range()
    rows=Q("SELECT s.date,s.inv_no,COALESCE(p.name,'Walk-in') customer,SUM((l.qty-l.returned_qty)*l.price) gross,SUM((l.qty-l.returned_qty)*l.cost) cost,SUM((l.qty-l.returned_qty)*(l.price-l.cost)) line_profit FROM sale_lines l JOIN sales s ON s.id=l.sale_id LEFT JOIN parties p ON p.id=s.party_id WHERE s.date BETWEEN ? AND ? GROUP BY s.id ORDER BY s.date,s.id",f,t)
    return ["Date","Invoice","Customer","Gross line sales","Cost","Gross line profit"],rows,True

def rep_sales_by_user():
    f,t=_range()
    rows=Q("SELECT s.date,u.username,COUNT(*) invoices,SUM(s.total) total,SUM(s.paid) paid,SUM(s.total-s.paid) due FROM sales s LEFT JOIN users u ON u.id=s.user_id WHERE s.date BETWEEN ? AND ? AND COALESCE(s.status,'posted')<>'voided' GROUP BY s.date,s.user_id ORDER BY s.date,u.username",f,t)
    return ["Date","Cashier","Invoices","Sales","Paid","Due"],rows,True

def rep_item_sales_history():
    f,t=_range()
    rows=Q("SELECT i.code,i.name,SUM(l.qty-l.returned_qty) qty,SUM((l.qty-l.returned_qty)*l.price) gross,COUNT(DISTINCT s.id) invoices,MAX(s.date) last_sold FROM sale_lines l JOIN sales s ON s.id=l.sale_id JOIN items i ON i.id=l.item_id WHERE s.date BETWEEN ? AND ? GROUP BY i.id ORDER BY gross DESC",f,t)
    return ["Code","Item","Net qty sold","Gross sales","Invoices","Last sold"],rows,True

def rep_item_purchase_history():
    f,t=_range()
    rows=Q("SELECT i.code,i.name,SUM(l.qty) qty,SUM(l.qty*l.cost) value,COUNT(DISTINCT p.id) vouchers,MAX(p.date) last_purchased FROM purchase_lines l JOIN purchases p ON p.id=l.purchase_id JOIN items i ON i.id=l.item_id WHERE p.date BETWEEN ? AND ? GROUP BY i.id ORDER BY value DESC",f,t)
    return ["Code","Item","Qty purchased","Purchase value","Vouchers","Last purchased"],rows,True

def rep_purchase_order_status():
    rows=Q("SELECT o.date,o.po_no,p.name supplier,o.status,o.total,COALESCE(SUM(l.qty),0) ordered,COALESCE(SUM(l.received_qty),0) received,COALESCE(SUM(l.qty-l.received_qty),0) outstanding FROM purchase_orders o LEFT JOIN parties p ON p.id=o.party_id LEFT JOIN purchase_order_lines l ON l.order_id=o.id GROUP BY o.id ORDER BY o.id DESC")
    return ["Date","PO No.","Supplier","Status","Value","Qty ordered","Qty received","Outstanding"],rows,False

def rep_stock_count():
    rows=Q("SELECT c.date,c.name,w.name warehouse,c.status,i.code,i.name,b.batch_no,l.system_qty,l.counted_qty,l.counted_qty-l.system_qty variance FROM stock_count_lines l JOIN stock_counts c ON c.id=l.count_id LEFT JOIN warehouses w ON w.id=c.warehouse_id JOIN items i ON i.id=l.item_id LEFT JOIN batches b ON b.id=l.batch_id ORDER BY c.id DESC,i.name")
    return ["Date","Count","Warehouse","Status","Code","Item","Batch","System qty","Counted qty","Variance"],rows,False

def rep_recovery():
    f,t=_range()
    rows=Q("SELECT c.date,c.kind,c.ref,p.name,c.amount,c.note FROM cash_book c LEFT JOIN parties p ON p.id=c.party_id WHERE c.date BETWEEN ? AND ? AND (lower(c.kind) LIKE '%receipt%' OR lower(c.kind) LIKE '%recovery%' OR lower(c.kind) LIKE '%sale%') ORDER BY c.date,c.id",f,t)
    return ["Date","Entry type","Reference","Party","Amount","Notes"],rows,False

def rep_stock_and_sales():
    f,t=_range()
    rows=Q("SELECT i.code,i.name,COALESCE((SELECT SUM(ws.qty) FROM warehouse_stock ws JOIN batches b ON b.id=ws.batch_id WHERE b.item_id=i.id),0) current_stock,COALESCE(SUM(CASE WHEN s.id IS NOT NULL THEN l.qty-l.returned_qty ELSE 0 END),0) sold_in_range,COALESCE(SUM(CASE WHEN s.id IS NOT NULL THEN (l.qty-l.returned_qty)*l.price ELSE 0 END),0) sales_value FROM items i LEFT JOIN sale_lines l ON l.item_id=i.id LEFT JOIN sales s ON s.id=l.sale_id AND s.date BETWEEN ? AND ? WHERE i.active=1 GROUP BY i.id ORDER BY i.name",f,t)
    return ["Code","Item","Current stock (all stores)","Net qty sold (period)","Sales value (period)"],rows,False

def rep_invoice_sale_summary():
    f,t=_range()
    rows=Q("SELECT s.date,s.inv_no,p.name customer,s.subtotal,s.discount,s.tax,s.total,s.paid,s.total-s.paid due FROM sales s LEFT JOIN parties p ON p.id=s.party_id WHERE s.date BETWEEN ? AND ? AND COALESCE(s.status,'posted')<>'voided' ORDER BY s.date,s.id",f,t)
    return ["Date","Invoice","Customer","Subtotal","Discount","Tax","Total","Paid","Due"],rows,True

def rep_invoice_purchase_summary():
    f,t=_range()
    rows=Q("SELECT p.date,p.pur_no,pa.name supplier,p.supplier_inv,p.subtotal,p.discount,p.total,p.paid,p.total-p.paid due FROM purchases p LEFT JOIN parties pa ON pa.id=p.party_id WHERE p.date BETWEEN ? AND ? ORDER BY p.date,p.id",f,t)
    return ["Date","Purchase","Supplier","Supplier invoice","Subtotal","Discount","Total","Paid","Due"],rows,True

def rep_invoice_summary():
    f,t=_range()
    rows=Q("SELECT s.date,s.inv_no,COALESCE(p.name,'Walk-in') customer,COUNT(l.id) lines,SUM(l.qty-l.returned_qty) net_units,s.total FROM sales s LEFT JOIN parties p ON p.id=s.party_id LEFT JOIN sale_lines l ON l.sale_id=s.id WHERE s.date BETWEEN ? AND ? GROUP BY s.id ORDER BY s.date,s.id",f,t)
    return ["Date","Invoice","Customer","Lines","Net units","Total"],rows,True


def rep_account_balance_aging():
    # Age-bands are based on ledger entry dates, not invoice-by-invoice allocation.
    rows=Q("SELECT p.name,p.kind,SUM(CASE WHEN julianday(?) - julianday(l.date)<=30 THEN l.debit-l.credit ELSE 0 END) age_0_30,SUM(CASE WHEN julianday(?) - julianday(l.date)>30 AND julianday(?) - julianday(l.date)<=60 THEN l.debit-l.credit ELSE 0 END) age_31_60,SUM(CASE WHEN julianday(?) - julianday(l.date)>60 AND julianday(?) - julianday(l.date)<=90 THEN l.debit-l.credit ELSE 0 END) age_61_90,SUM(CASE WHEN julianday(?) - julianday(l.date)>90 THEN l.debit-l.credit ELSE 0 END) age_over_90 FROM parties p JOIN ledger l ON l.party_id=p.id GROUP BY p.id HAVING ABS(SUM(l.debit-l.credit))>0.004 ORDER BY p.name",today(),today(),today(),today(),today(),today())
    return ["Party","Type","0-30 days","31-60 days","61-90 days","Over 90 days"],rows,True

def rep_income_statement():
    f,t=_range()
    rows=Q("SELECT a.code,a.name,a.type,COALESCE(SUM(CASE WHEN j.id IS NOT NULL THEN CASE WHEN a.type='Income' THEN l.credit-l.debit ELSE l.debit-l.credit END ELSE 0 END),0) balance FROM accounts a LEFT JOIN journal_lines l ON l.account_id=a.id LEFT JOIN journal_entries j ON j.id=l.journal_id AND j.date BETWEEN ? AND ? WHERE a.active=1 AND a.type IN ('Income','Expense') GROUP BY a.id ORDER BY a.type,a.code",f,t)
    return ["Code","Account","Type","Period balance"],rows,True

def rep_profit_summary():
    f,t=_range()
    rows=Q("SELECT s.date,COUNT(DISTINCT s.id) invoices,SUM((l.qty-l.returned_qty)*l.price) gross_sales,SUM((l.qty-l.returned_qty)*l.cost) cost,SUM((l.qty-l.returned_qty)*(l.price-l.cost)) gross_profit FROM sale_lines l JOIN sales s ON s.id=l.sale_id WHERE s.date BETWEEN ? AND ? GROUP BY s.date ORDER BY s.date",f,t)
    return ["Date","Invoices","Gross sales","Cost","Gross profit"],rows,True

def rep_stock_position():
    rows=Q("SELECT w.name warehouse,i.code,i.name,SUM(ws.qty) qty,SUM(ws.qty*b.cost) cost_value,SUM(ws.qty*i.price) retail_value FROM warehouse_stock ws JOIN warehouses w ON w.id=ws.warehouse_id JOIN batches b ON b.id=ws.batch_id JOIN items i ON i.id=b.item_id GROUP BY w.id,i.id ORDER BY w.name,i.name")
    return ["Warehouse","Code","Item","Qty","Value at cost","Value at retail"],rows,True

def rep_barcode_catalogue():
    rows=Q("SELECT code,barcode,name,generic,price,manufacturer FROM items WHERE active=1 ORDER BY name")
    return ["Code","Barcode","Item","Generic","Retail price","Manufacturer"],rows,False


REPORTS = {
    "sales_summary": ("Sales summary (daily)", "reports.view", rep_sales_summary),
    "sales_detail": ("Sales detail (by line)", "reports.view", rep_sales_detail),
    "profit": ("Profit by item", "reports.profit", rep_profit),
    "purchase_summary": ("Purchases summary", "reports.view", rep_purchase_summary),
    "stock_valuation": ("Stock valuation", "reports.profit", rep_stock_valuation),
    "expiry": ("Expiry report", "reports.view", rep_expiry),
    "low_stock": ("Low stock / reorder", "reports.view", rep_low_stock),
    "party_balances": ("Receivables & payables", "reports.view", rep_party_balances),
    "narcotics": ("Narcotics / controlled-drug register", "narcotics.view", rep_narcotics),
    "audit": ("Audit log", "audit.view", rep_audit),
    "item_list": ("Item master list", "items.view", rep_item_list),
    "current_stock": ("Current stock position by warehouse / batch", "reports.view", rep_current_stock),
    "item_ledger": ("Item movement ledger", "reports.view", rep_item_ledger),
    "purchase_detail": ("Purchase detail by batch", "purchase.view", rep_purchase_detail),
    "journal_book": ("Journal book", "reports.view", rep_journal_book),
    "trial_balance": ("Trial balance (posted journals)", "reports.view", rep_trial_balance),
    "cash_book_detail": ("Cash book detail", "cash.view", rep_cash_book),
    "store_summary": ("Warehouse / store summary", "reports.view", rep_store_summary),
    "manufacturer_sales": ("Monthly manufacturer-wise sales", "reports.view", rep_monthly_manufacturer_sales),
    "day_book": ("Day book", "reports.view", rep_day_book),
    "invoice_profit": ("Invoice-wise profit summary", "reports.profit", rep_invoice_profit),
    "sales_by_user": ("Cashier-wise sales", "reports.view", rep_sales_by_user),
    "item_sales_history": ("Item sales history", "reports.view", rep_item_sales_history),
    "item_purchase_history": ("Item purchase history", "purchase.view", rep_item_purchase_history),
    "purchase_order_status": ("Purchase order register / receiving status", "orders.manage", rep_purchase_order_status),
    "stock_count_register": ("Stock-taking register and variances", "stock.view", rep_stock_count),
    "recovery": ("Cash recovery register", "cash.view", rep_recovery),
    "stock_and_sales": ("Stock and sales comparison", "reports.view", rep_stock_and_sales),
    "invoice_sale_summary": ("Sales invoice summary", "sales.view", rep_invoice_sale_summary),
    "invoice_purchase_summary": ("Purchase invoice summary", "purchase.view", rep_invoice_purchase_summary),
    "bill_summary": ("Bill summary", "sales.view", rep_invoice_summary),
    "account_balances": ("Account / party balances", "reports.view", rep_party_balances),
    "account_balances_aging": ("Party balance aging by ledger date", "reports.view", rep_account_balance_aging),
    "cash_book": ("Cash book", "cash.view", rep_cash_book),
    "current_stock_position": ("Current stock position", "reports.view", rep_current_stock),
    "daily_activity": ("Daily activity", "reports.view", rep_day_book),
    "general_ledger": ("General ledger", "accounts.manage", rep_journal_book),
    "general_ledger_detail": ("General ledger detail", "accounts.manage", rep_journal_book),
    "general_ledger_thermal": ("General ledger thermal layout", "accounts.manage", rep_journal_book),
    "income_statement": ("Income statement (posted journals)", "accounts.manage", rep_income_statement),
    "profit_detail": ("Profit detail by item", "reports.profit", rep_profit),
    "profit_summary": ("Profit summary by day", "reports.profit", rep_profit_summary),
    "purchase_order": ("Purchase order register", "orders.manage", rep_purchase_order_status),
    "sale_detail": ("Sale detail by line", "sales.view", rep_sales_detail),
    "sale_summary": ("Sale summary", "reports.view", rep_sales_summary),
    "stock_position": ("Stock position by warehouse", "reports.view", rep_stock_position),
    "stock_taking": ("Stock-taking register", "stock.view", rep_stock_count),
    "barcode_catalogue": ("Barcode / item label catalogue", "barcode.print", rep_barcode_catalogue),
}


@app.route("/reports")
@login_required
def reports():
    return render_template("reports.html", reps=[(k, v[0]) for k, v in REPORTS.items() if has(v[1])])


@app.route("/reports/<key>")
@login_required
def report(key):
    if key not in REPORTS:
        abort(404)
    title, perm, fn = REPORTS[key]
    if not has(perm):
        abort(403)
    headers, rows, totals = fn()
    rows = [tuple(r) for r in rows]
    foot = None
    if totals and rows:
        foot = ["Total"] + [r2(sum((r[i] or 0) for r in rows)) if isinstance(rows[0][i], (int, float)) else ""
                            for i in range(1, len(headers))]
    if request.args.get("csv"):
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(headers)
        w.writerows(rows)
        if foot:
            w.writerow(foot)
        audit("report exported", key)
        return Response(buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=%s-%s.csv" % (key, today())})
    f, t = _range()
    return render_template("report.html", key=key, title=title, headers=headers, rows=rows, foot=foot,
                           frm=f, to=t, days=request.args.get("days", "90"))


# ------------------------------------------------------------------- backup
@app.route("/backup/create", methods=["POST"])
@perm_required("backup.manage")
def create_backup_route():
    path = create_verified_backup()
    audit("verified backup created", os.path.basename(path))
    flash("Backup created and integrity-checked: %s" % os.path.basename(path), "ok")
    return redirect(url_for("settings"))


@app.route("/backup")
@perm_required("backup.manage")
def backup():
    # Reuse the same verified, Windows-safe backup path as scheduled/manual
    # backups. The previous ad-hoc tempfile path could leave SQLite handles open
    # if backup creation failed and did not run the integrity check.
    path = create_verified_backup()
    audit("verified backup downloaded", os.path.basename(path))
    return send_file(path, as_attachment=True, download_name=os.path.basename(path),
                     mimetype="application/x-sqlite3")


@app.template_filter("m")
def money(v):
    return "{:,.2f}".format(float(v or 0))


# Additional business management modules: warehouses, quotations, purchase orders, accounts, rate lists and stock counts.
def init_extra_db():
    c = sqlite3.connect(DB_PATH)
    c.executescript("""
    CREATE TABLE IF NOT EXISTS warehouses(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, address TEXT, active INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS warehouse_stock(id INTEGER PRIMARY KEY, warehouse_id INTEGER NOT NULL, batch_id INTEGER NOT NULL, qty REAL NOT NULL DEFAULT 0, UNIQUE(warehouse_id,batch_id));
    CREATE TABLE IF NOT EXISTS stock_transfers(id INTEGER PRIMARY KEY, date TEXT, from_wh INTEGER, to_wh INTEGER, note TEXT, user_id INTEGER);
    CREATE TABLE IF NOT EXISTS stock_transfer_lines(id INTEGER PRIMARY KEY, transfer_id INTEGER, item_id INTEGER, batch_id INTEGER, qty REAL);
    CREATE TABLE IF NOT EXISTS quotations(id INTEGER PRIMARY KEY, quote_no TEXT, date TEXT, valid_until TEXT, party_id INTEGER, subtotal REAL, discount REAL, tax REAL, total REAL, status TEXT DEFAULT 'Draft', note TEXT, user_id INTEGER);
    CREATE TABLE IF NOT EXISTS quotation_lines(id INTEGER PRIMARY KEY, quotation_id INTEGER, item_id INTEGER, qty REAL, price REAL, amount REAL);
    CREATE TABLE IF NOT EXISTS purchase_orders(id INTEGER PRIMARY KEY, po_no TEXT, date TEXT, expected_date TEXT, party_id INTEGER, total REAL, status TEXT DEFAULT 'Open', note TEXT, user_id INTEGER);
    CREATE TABLE IF NOT EXISTS purchase_order_lines(id INTEGER PRIMARY KEY, order_id INTEGER, item_id INTEGER, qty REAL, cost REAL);
    CREATE TABLE IF NOT EXISTS accounts(id INTEGER PRIMARY KEY, code TEXT UNIQUE, name TEXT NOT NULL, type TEXT NOT NULL, parent_id INTEGER, active INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS journal_entries(id INTEGER PRIMARY KEY, entry_no TEXT, date TEXT, memo TEXT, user_id INTEGER);
    CREATE TABLE IF NOT EXISTS journal_lines(id INTEGER PRIMARY KEY, journal_id INTEGER, account_id INTEGER, debit REAL DEFAULT 0, credit REAL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS rate_categories(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
    CREATE TABLE IF NOT EXISTS item_rates(id INTEGER PRIMARY KEY, item_id INTEGER, category_id INTEGER, price REAL, UNIQUE(item_id,category_id));
    CREATE TABLE IF NOT EXISTS item_discounts(id INTEGER PRIMARY KEY, item_id INTEGER, discount_pct REAL DEFAULT 0, start_date TEXT, end_date TEXT, active INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS stock_counts(id INTEGER PRIMARY KEY, date TEXT, name TEXT, status TEXT DEFAULT 'Open', user_id INTEGER, warehouse_id INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS stock_count_lines(id INTEGER PRIMARY KEY, count_id INTEGER, item_id INTEGER, batch_id INTEGER, system_qty REAL, counted_qty REAL);
    CREATE TABLE IF NOT EXISTS insurers(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, phone TEXT, active INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS insurance_claims(id INTEGER PRIMARY KEY, sale_id INTEGER NOT NULL, patient_id INTEGER, insurer_id INTEGER NOT NULL, policy_no TEXT, member_name TEXT, amount REAL NOT NULL, status TEXT NOT NULL DEFAULT 'pending', paid_amount REAL DEFAULT 0, notes TEXT, created_at TEXT, updated_at TEXT, created_by_id INTEGER);
    CREATE TABLE IF NOT EXISTS clinical_documents(id INTEGER PRIMARY KEY, party_id INTEGER NOT NULL, title TEXT NOT NULL, category TEXT, original_name TEXT NOT NULL, stored_name TEXT NOT NULL UNIQUE, mime_type TEXT, size_bytes INTEGER, uploaded_at TEXT NOT NULL, uploaded_by_id INTEGER);
    CREATE TABLE IF NOT EXISTS clinical_form_templates(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, body TEXT NOT NULL, active INTEGER DEFAULT 1, created_at TEXT, created_by_id INTEGER);
    CREATE TABLE IF NOT EXISTS clinical_forms_filed(id INTEGER PRIMARY KEY, party_id INTEGER NOT NULL, template_name TEXT, body TEXT NOT NULL, filed_at TEXT, filed_by_id INTEGER);
    CREATE TABLE IF NOT EXISTS pill_reference(id INTEGER PRIMARY KEY, name TEXT NOT NULL, generic TEXT, strength TEXT, form TEXT, imprint TEXT, description TEXT, source TEXT, updated_at TEXT, updated_by_id INTEGER);
    CREATE TABLE IF NOT EXISTS clinical_adverse_events(id INTEGER PRIMARY KEY, party_id INTEGER NOT NULL, item_id INTEGER, reported_on TEXT NOT NULL, suspected_product TEXT, reaction TEXT NOT NULL, seriousness TEXT DEFAULT 'unknown', action_taken TEXT, outcome TEXT, status TEXT DEFAULT 'reported', created_by_id INTEGER, reviewed_by_id INTEGER, reviewed_at TEXT);
    CREATE TABLE IF NOT EXISTS clinical_refill_plans(id INTEGER PRIMARY KEY, prescription_id INTEGER NOT NULL, interval_days INTEGER NOT NULL DEFAULT 30, next_due TEXT, refills_remaining INTEGER DEFAULT 0, status TEXT DEFAULT 'active', updated_at TEXT, updated_by_id INTEGER);
    CREATE TABLE IF NOT EXISTS clinical_directions(id INTEGER PRIMARY KEY, party_id INTEGER NOT NULL REFERENCES parties(id), prescription_id INTEGER, medicine_name TEXT NOT NULL, strength TEXT, formulation TEXT, quantity TEXT, directions_en TEXT NOT NULL, directions_ur TEXT NOT NULL, timing_en TEXT, timing_ur TEXT, duration_en TEXT, duration_ur TEXT, precautions_en TEXT, precautions_ur TEXT, confirmed INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, created_by_id INTEGER NOT NULL REFERENCES users(id), created_by_name TEXT, confirmed_at TEXT);
    CREATE INDEX IF NOT EXISTS ix_clin_directions_party ON clinical_directions(party_id,id DESC);
    CREATE TABLE IF NOT EXISTS pos_counters(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, location TEXT, active INTEGER DEFAULT 1, created_at TEXT);
    CREATE TABLE IF NOT EXISTS pos_counter_sessions(id INTEGER PRIMARY KEY, counter_id INTEGER NOT NULL, user_id INTEGER NOT NULL, opened_at TEXT NOT NULL, opening_cash REAL NOT NULL DEFAULT 0, opening_denominations TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'Open', closed_at TEXT, closing_cash REAL, expected_cash REAL, variance REAL, closing_denominations TEXT, close_note TEXT);
    CREATE UNIQUE INDEX IF NOT EXISTS ux_pos_counter_one_open_user ON pos_counter_sessions(user_id) WHERE status='Open';
    CREATE TABLE IF NOT EXISTS held_sales(id INTEGER PRIMARY KEY, held_no TEXT UNIQUE, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, user_id INTEGER NOT NULL, party_id INTEGER, payload_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Held');
    CREATE TABLE IF NOT EXISTS advance_vouchers(id INTEGER PRIMARY KEY, voucher_no TEXT UNIQUE, date TEXT NOT NULL, party_id INTEGER NOT NULL, amount REAL NOT NULL, method TEXT NOT NULL DEFAULT 'cash', reference TEXT, note TEXT, user_id INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'Posted');
    CREATE TABLE IF NOT EXISTS team_messages(id INTEGER PRIMARY KEY, sender_id INTEGER NOT NULL, recipient_id INTEGER, body TEXT NOT NULL, created_at TEXT NOT NULL, read_at TEXT);
    CREATE TABLE IF NOT EXISTS dashboard_preferences(user_id INTEGER PRIMARY KEY, visible_metrics TEXT NOT NULL DEFAULT '[]', updated_at TEXT);
    CREATE TABLE IF NOT EXISTS opening_stock_vouchers(id INTEGER PRIMARY KEY, voucher_no TEXT UNIQUE, date TEXT NOT NULL, warehouse_id INTEGER NOT NULL, note TEXT, total_qty REAL NOT NULL DEFAULT 0, total_cost REAL NOT NULL DEFAULT 0, user_id INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS opening_stock_lines(id INTEGER PRIMARY KEY, voucher_id INTEGER NOT NULL, item_id INTEGER NOT NULL, batch_id INTEGER NOT NULL, qty REAL NOT NULL, cost REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS jv_sale_entries(
        id INTEGER PRIMARY KEY, voucher_date TEXT NOT NULL, cpr_no TEXT NOT NULL, trolley_no TEXT NOT NULL,
        customer_id INTEGER NOT NULL, vendor_id INTEGER, item_id INTEGER NOT NULL, qty REAL NOT NULL,
        sale_rate REAL NOT NULL DEFAULT 0, purchase_rate REAL NOT NULL DEFAULT 0, tpt_rate REAL NOT NULL DEFAULT 0,
        road_cess_rate REAL NOT NULL DEFAULT 0, maunds REAL NOT NULL DEFAULT 0,
        net_sale_amount REAL NOT NULL DEFAULT 0, net_purchase_amount REAL NOT NULL DEFAULT 0,
        user_id INTEGER NOT NULL, created_at TEXT NOT NULL);
    """)
    # Additive upgrades for installations already using the earlier NOOR schema.
    for table, column, definition in (
        ('purchase_order_lines','received_qty','REAL NOT NULL DEFAULT 0'),
        ('sales','warehouse_id','INTEGER DEFAULT 1'),
        ('sales','clinical_prescription_id','INTEGER'),
        ('purchases','warehouse_id','INTEGER DEFAULT 1'),
        ('stock_counts','warehouse_id','INTEGER DEFAULT 1'),
        ('stock_adjustments','warehouse_id','INTEGER DEFAULT 1'),
        ('clinical_prescriptions','next_refill_date','TEXT'),
        ('clinical_prescriptions','refill_interval_days','INTEGER NOT NULL DEFAULT 30'),
        ('clinical_prescriptions','fills_completed','INTEGER NOT NULL DEFAULT 0'),
        ('sales','advance_used','REAL NOT NULL DEFAULT 0'),
        ('sales','cash_paid','REAL NOT NULL DEFAULT 0'),
        ('sales','counter_session_id','INTEGER'),
        ('cash_book','counter_session_id','INTEGER'),
        ('items','item_group',"TEXT NOT NULL DEFAULT ''"),
        ('items','season',"TEXT NOT NULL DEFAULT ''"),
    ):
        cols={r[1] for r in c.execute('PRAGMA table_info(%s)' % table)}
        if column not in cols:
            c.execute('ALTER TABLE %s ADD COLUMN %s %s' % (table,column,definition))
    if not c.execute('SELECT 1 FROM warehouses LIMIT 1').fetchone():
        c.execute('INSERT INTO warehouses(name,address) VALUES(?,?)', ('Main Store',''))
    main_id=c.execute('SELECT id FROM warehouses ORDER BY id LIMIT 1').fetchone()[0]
    # Existing pooled batches are assigned to Main Store on first activation.
    c.execute('INSERT OR IGNORE INTO warehouse_stock(warehouse_id,batch_id,qty) SELECT ?,id,qty FROM batches',(main_id,))
    c.execute("INSERT OR IGNORE INTO pos_counters(name,location,active,created_at) VALUES('Counter 1','Main counter',1,datetime('now'))")
    c.commit(); c.close()

init_db()
init_extra_db()


def ensure_held_sales_schema():
    """Repair/create the held-sales table additively without touching business data."""
    c = sqlite3.connect(DB_PATH, timeout=15)
    try:
        c.execute("""CREATE TABLE IF NOT EXISTS held_sales(
            id INTEGER PRIMARY KEY, held_no TEXT UNIQUE, created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL, user_id INTEGER NOT NULL, party_id INTEGER,
            payload_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Held')""")
        cols = {r[1] for r in c.execute("PRAGMA table_info(held_sales)")}
        additions = {
            "held_no": "TEXT",
            "created_at": "TEXT NOT NULL DEFAULT ''",
            "updated_at": "TEXT NOT NULL DEFAULT ''",
            "user_id": "INTEGER NOT NULL DEFAULT 0",
            "party_id": "INTEGER",
            "payload_json": "TEXT NOT NULL DEFAULT '{}'",
            "status": "TEXT NOT NULL DEFAULT 'Held'",
        }
        for name, definition in additions.items():
            if name not in cols:
                c.execute("ALTER TABLE held_sales ADD COLUMN %s %s" % (name, definition))
        c.execute("CREATE INDEX IF NOT EXISTS ix_held_sales_user_status ON held_sales(user_id,status,id)")
        c.commit()
    finally:
        c.close()


ensure_held_sales_schema()

# =============================================================================
# ADVANCED SALES + CLINICAL SAFETY LAYER
# NOOR POS ships NO built-in drug database. Every clinical screening alert comes from
#   (a) allergy records entered for the patient, (b) the patient's own medication / dispensing history, or
#   (c) screening rules typed or imported by your pharmacists and approved by a second person.
# The system flags matches for a pharmacist to judge; it never diagnoses or calculates doses.
# =============================================================================
def init_advanced_db():
    c = sqlite3.connect(DB_PATH, timeout=15)
    try:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS sale_payments(id INTEGER PRIMARY KEY, sale_id INTEGER NOT NULL REFERENCES sales(id), method TEXT NOT NULL, amount REAL NOT NULL, reference TEXT);
        CREATE INDEX IF NOT EXISTS ix_sale_payments_sale ON sale_payments(sale_id);
        CREATE TABLE IF NOT EXISTS sale_alert_log(id INTEGER PRIMARY KEY, sale_id INTEGER, party_id INTEGER, alert_type TEXT, severity TEXT, message TEXT, action TEXT, reason TEXT, user_id INTEGER, ts TEXT);
        CREATE INDEX IF NOT EXISTS ix_sale_alert_sale ON sale_alert_log(sale_id);
        CREATE TABLE IF NOT EXISTS patient_details(party_id INTEGER PRIMARY KEY REFERENCES parties(id), patient_code TEXT UNIQUE, gender TEXT, dob TEXT, cnic TEXT,
            alt_phone TEXT, email TEXT, city TEXT, blood_group TEXT, occupation TEXT, guardian_name TEXT, guardian_relation TEXT, guardian_phone TEXT,
            referred_by TEXT, registration_note TEXT, registered_at TEXT, registered_by_id INTEGER, updated_at TEXT);
        CREATE INDEX IF NOT EXISTS ix_patient_details_code ON patient_details(patient_code);
        CREATE TABLE IF NOT EXISTS clinical_rules(id INTEGER PRIMARY KEY, rule_kind TEXT NOT NULL, term_a TEXT NOT NULL, term_b TEXT,
            condition_kind TEXT, condition_value TEXT, severity TEXT NOT NULL DEFAULT 'warning', message TEXT NOT NULL, source_ref TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', created_by_id INTEGER, created_at TEXT, approved_by_id INTEGER, approved_at TEXT, retired_at TEXT);
        CREATE INDEX IF NOT EXISTS ix_clinical_rules_status ON clinical_rules(status,rule_kind);
        """)
        for table, column, definition in (
            ("sales", "status", "TEXT NOT NULL DEFAULT 'posted'"), ("sales", "void_reason", "TEXT"),
            ("sales", "voided_at", "TEXT"), ("sales", "voided_by_id", "INTEGER"),
            ("sales", "print_count", "INTEGER NOT NULL DEFAULT 0"), ("sales", "change_given", "REAL NOT NULL DEFAULT 0"),
            ("sale_lines", "list_price", "REAL"), ("sale_lines", "price_overridden", "INTEGER NOT NULL DEFAULT 0"),
            ("sale_returns", "reason", "TEXT"), ("sale_returns", "restock", "INTEGER NOT NULL DEFAULT 1"),
            ("sale_returns", "refund_method", "TEXT"), ("sale_returns", "is_void", "INTEGER NOT NULL DEFAULT 0"),
            ("clinical_profiles", "allergy_status", "TEXT NOT NULL DEFAULT 'not-asked'"),
            ("clinical_prescriptions", "expires_on", "TEXT"),
        ):
            cols = {r[1] for r in c.execute("PRAGMA table_info(%s)" % table)}
            if column not in cols:
                c.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, column, definition))
        # One-time grants for the new permissions; later role customisations are never overwritten.
        if not c.execute("SELECT 1 FROM settings WHERE key='adv_perms_v1'").fetchone():
            grants = {"Manager": ["pos.discount.unlimited", "pos.price_override", "pos.below_cost", "pos.override_alerts", "sales.void", "clinical.rules"],
                      "Pharmacist": ["pos.override_alerts", "clinical.rules", "pos.price_override"]}
            for role, perms in grants.items():
                for perm in perms:
                    c.execute("INSERT OR IGNORE INTO role_perms(role,perm) VALUES(?,?)", (role, perm))
            c.execute("INSERT OR REPLACE INTO settings VALUES('adv_perms_v1','1')")
        for k, v in DEFAULT_SETTINGS.items():
            c.execute("INSERT OR IGNORE INTO settings VALUES(?,?)", (k, v))
        c.commit()
    finally:
        c.close()


init_advanced_db()


def _lc(*parts):
    return " ".join(str(p or "") for p in parts).lower()


def _hit(term, text):
    t = (term or "").strip().lower()
    return len(t) >= 3 and t in text


def _first_name(items, term):
    for i in items:
        if _hit(term, i["text"]):
            return i["name"]
    return term


def _screen_core(items, party_id, rx=None, use_history=True):
    """Return alerts [{type,severity,message,item}] for the given item dicts (id,name,generic,text,rx,controlled)."""
    alerts, seen = [], set()

    def add(kind, sev, msg, item=None):
        if (kind, msg) not in seen:
            seen.add((kind, msg))
            alerts.append({"type": kind, "severity": sev, "message": msg, "item": item})

    if not items:
        return alerts
    allergies, meds, profile, recent = [], [], None, []
    if party_id:
        allergies = Q("SELECT * FROM clinical_allergies WHERE party_id=? AND status IN ('confirmed','unverified')", party_id)
        profile = Q1("SELECT * FROM clinical_profiles WHERE party_id=?", party_id)
        if use_history:
            meds = Q("SELECT * FROM clinical_medications WHERE party_id=? AND status='current'", party_id)
            win = max(0, int(num(setting("duplicate_window_days", "7"), 7)))
            if win:
                since = (dt.date.today() - dt.timedelta(days=win)).isoformat()
                recent = Q("""SELECT s.inv_no, s.date, i.id item_id, i.name, i.generic FROM sale_lines l JOIN sales s ON s.id=l.sale_id
                              JOIN items i ON i.id=l.item_id WHERE s.party_id=? AND s.date>=? AND COALESCE(s.status,'posted')<>'voided'
                              AND l.qty-l.returned_qty>0""", party_id, since)
    rules = Q("SELECT * FROM clinical_rules WHERE status='active'")

    # --- allergies recorded for the patient
    for it in items:
        for a in allergies:
            sub = (a["substance"] or "").lower()
            if _hit(sub, it["text"]) or _hit(it["generic"], sub) or _hit(it["name"], sub):
                confirmed = a["status"] == "confirmed"
                add("allergy", "critical" if confirmed else "warning",
                    "ALLERGY: %s %s allergy to \"%s\"%s - %s matches." % (
                        "Confirmed" if confirmed else "UNVERIFIED reported", "(%s)" % a["severity"] if a["severity"] != "unknown" else "",
                        a["substance"], " (reaction: %s)" % a["reaction"] if a["reaction"] else "", it["name"]), it["name"])
    # --- pharmacist-maintained allergy-class (cross-reactivity) rules
    for r in (x for x in rules if x["rule_kind"] == "allergy_class"):
        for a in allergies:
            if _hit(r["term_a"], (a["substance"] or "").lower()):
                for it in items:
                    if _hit(r["term_b"], it["text"]):
                        sev = r["severity"] if a["status"] == "confirmed" else ("warning" if r["severity"] == "critical" else r["severity"])
                        add("allergy_class", sev, "CROSS-REACTIVITY RULE: patient allergy \"%s\" / %s - %s [%s]" % (a["substance"], it["name"], r["message"], r["source_ref"]), it["name"])
    # --- interaction rules (cart vs cart, and cart vs current medicines / recent dispensing)
    other = [{"name": m["medicine_name"], "text": _lc(m["medicine_name"]), "kind": "current medicine"} for m in meds]
    other += [{"name": "%s (dispensed %s, %s)" % (x["name"], x["date"], x["inv_no"]), "text": _lc(x["name"], x["generic"]), "kind": "recently dispensed"} for x in recent]
    for r in (x for x in rules if x["rule_kind"] == "interaction"):
        a_cart = [i for i in items if _hit(r["term_a"], i["text"])]
        b_cart = [i for i in items if _hit(r["term_b"], i["text"])]
        a_other = [o for o in other if _hit(r["term_a"], o["text"])]
        b_other = [o for o in other if _hit(r["term_b"], o["text"])]
        pair = None
        if a_cart and b_cart and any(x["name"] != y["name"] for x in a_cart for y in b_cart):
            pair = (a_cart[0]["name"], b_cart[0]["name"], "both in this cart")
        elif a_cart and b_other:
            pair = (a_cart[0]["name"], b_other[0]["name"], b_other[0]["kind"])
        elif b_cart and a_other:
            pair = (b_cart[0]["name"], a_other[0]["name"], a_other[0]["kind"])
        if pair:
            add("interaction", r["severity"], "INTERACTION RULE: %s + %s (%s) - %s [%s]" % (pair[0], pair[1], pair[2], r["message"], r["source_ref"]), pair[0])
    # --- built-in reference library (offline). contraindicated -> critical, major -> warning, moderate -> info
    if setting("library_screening", "1") != "0":
        sev_map = {"C": "critical", "M": "warning", "m": "info", "n": "info", "u": "info"}
        cart_g = [(i, drug_library.resolve(i["text"], screening=True)) for i in items]
        other_g = [(o, drug_library.resolve(o["text"], screening=True)) for o in other]

        def lib_pair(n1, g1, n2, g2, ctx):
            for ga in g1:
                for gb in g2:
                    if ga == gb:
                        continue
                    for e in drug_library.pair_interactions(ga, gb)[:1]:
                        if e["severity"] in sev_map:
                            add("interaction", sev_map[e["severity"]],
                                "INTERACTION (%s): %s [%s] + %s [%s] (%s) - %s Action: %s [%s]" % (
                                    drug_library.SEVERITY_NAME[e["severity"]].upper(), n1, ga, n2, gb, ctx, e["effect"], e["management"], drug_library.LIBRARY_SOURCE), n1)
        for x in range(len(cart_g)):
            for y in range(x + 1, len(cart_g)):
                if cart_g[x][0]["name"] != cart_g[y][0]["name"]:
                    lib_pair(cart_g[x][0]["name"], cart_g[x][1], cart_g[y][0]["name"], cart_g[y][1], "both in this cart")
            for o, og in other_g:
                lib_pair(cart_g[x][0]["name"], cart_g[x][1], o["name"], og, o["kind"])
    # --- patient-profile cautions (pregnancy / age / weight / recorded conditions)
    if profile:
        for r in (x for x in rules if x["rule_kind"] == "caution"):
            hit_items = [i for i in items if _hit(r["term_a"], i["text"])]
            if not hit_items:
                continue
            kind, val, fired = r["condition_kind"], r["condition_value"], False
            try:
                if kind == "pregnancy": fired = bool(profile["pregnant"])
                elif kind == "age_below": fired = profile["age"] is not None and profile["age"] < float(val)
                elif kind == "age_above": fired = profile["age"] is not None and profile["age"] > float(val)
                elif kind == "weight_below": fired = profile["weight_kg"] is not None and profile["weight_kg"] < float(val)
                elif kind == "condition_text": fired = _hit(val, _lc(profile["conditions"]))
            except (TypeError, ValueError):
                fired = False
            if fired:
                label = {"pregnancy": "patient recorded as pregnant", "age_below": "age under %s" % val, "age_above": "age over %s" % val,
                         "weight_below": "weight under %s kg" % val, "condition_text": "recorded condition \"%s\"" % val}.get(kind, kind)
                add("caution", r["severity"], "CAUTION RULE: %s - %s - %s [%s]" % (hit_items[0]["name"], label, r["message"], r["source_ref"]), hit_items[0]["name"])
    # --- duplicate therapy
    by_generic = {}
    for it in items:
        g_ = (it["generic"] or "").strip().lower()
        if len(g_) >= 3:
            by_generic.setdefault(g_, []).append(it)
    for g_, group in by_generic.items():
        if len({i["name"] for i in group}) > 1:
            add("duplicate", "warning", "DUPLICATE THERAPY: %s all contain \"%s\"." % (", ".join(sorted({i["name"] for i in group})), g_), group[0]["name"])
    for it in items:
        for m in meds:
            mt = _lc(m["medicine_name"])
            if _hit(it["generic"], mt) or _hit(it["name"], mt):
                add("duplicate", "warning", "ALREADY ON LIST: %s matches current medicine \"%s\" in the patient's medication history." % (it["name"], m["medicine_name"]), it["name"])
        for x in recent:
            same = x["item_id"] == it.get("id") or (len((it["generic"] or "").strip()) >= 3 and (it["generic"] or "").strip().lower() == (x["generic"] or "").strip().lower())
            if same:
                days = (dt.date.today() - dt.date.fromisoformat(x["date"])).days
                add("duplicate", "warning", "RECENTLY DISPENSED: %s was dispensed %s (%s, %s)." % (it["name"], "today" if days <= 0 else "%d day(s) ago" % days, x["date"], x["inv_no"]), it["name"])
    # --- prescription validity
    if rx is not None:
        if rx["expires_on"] and rx["expires_on"] < today():
            add("rx_expired", "critical", "PRESCRIPTION EXPIRED on %s (Rx %s)." % (rx["expires_on"], rx["rx_number"] or "#%s" % rx["id"]))
        if (rx["fills_completed"] or 0) >= 1:
            plan = Q1("SELECT * FROM clinical_refill_plans WHERE prescription_id=? AND status='active'", rx["id"])
            early = int(num(setting("refill_early_days", "3"), 3))
            if plan and plan["next_due"] and plan["next_due"] > (dt.date.today() + dt.timedelta(days=early)).isoformat():
                add("refill_early", "warning", "REFILL TOO EARLY: next refill for Rx %s is due %s." % (rx["rx_number"] or "#%s" % rx["id"], plan["next_due"]))
    # --- missing allergy status when a prescription-only medicine is sold to a known patient
    if party_id and any(i.get("rx") or i.get("controlled") for i in items):
        status = profile["allergy_status"] if profile and "allergy_status" in profile.keys() else "not-asked"
        if status == "not-asked" and not allergies:
            add("allergy_unknown", "info", "Allergy status has not been recorded for this patient. Ask about allergies and record the answer in the Clinical Centre.")
    order = {"critical": 0, "warning": 1, "info": 2}
    alerts.sort(key=lambda a: order.get(a["severity"], 3))
    return alerts


def clinical_screen(party_id, item_ids, rx=None):
    """Screen a cart (list of item ids) for a customer. Safe to call with party_id=None (walk-in)."""
    items = []
    for iid in dict.fromkeys(item_ids):
        r = Q1("SELECT id,name,generic,rx,controlled FROM items WHERE id=?", iid)
        if r:
            items.append({"id": r["id"], "name": r["name"], "generic": r["generic"] or "", "text": _lc(r["name"], r["generic"]),
                          "rx": bool(r["rx"]), "controlled": bool(r["controlled"])})
    return _screen_core(items, party_id, rx, use_history=True)


def screen_medication_list(pid):
    """Review the patient's own current medication list against allergies, profile and screening rules."""
    meds = Q("SELECT * FROM clinical_medications WHERE party_id=? AND status='current'", pid)
    items = [{"id": None, "name": m["medicine_name"], "generic": "", "text": _lc(m["medicine_name"]), "rx": False, "controlled": False} for m in meds]
    return [a for a in _screen_core(items, pid, None, use_history=False) if a["type"] != "allergy_unknown"]


def prescription_covers(text, item):
    """True if the prescription names this medicine: its full item name, or every generic ingredient."""
    def norm(v):
        return " %s " % " ".join(re.findall(r"[a-z0-9]+", (v or "").lower()))
    hay = norm(text)
    name = norm(item["name"])
    if name.strip() and name in hay:
        return True
    parts = [norm(x) for x in re.split(r"[+/,;&]| and ", item["generic"] or "")]
    parts = [x for x in parts if x.strip()]
    return bool(parts) and all(x in hay for x in parts)


def dispense_prescription(rx, sid):
    """Record a fill against a verified prescription; keep it open while refills remain."""
    rid = rx["id"]
    fills = (rx["fills_completed"] or 0) + 1
    allowed = (rx["refills"] or 0) + 1
    plan = Q1("SELECT * FROM clinical_refill_plans WHERE prescription_id=?", rid)
    if fills >= allowed:
        X("UPDATE clinical_prescriptions SET status='handed_over',handed_over_at=?,fills_completed=? WHERE id=?", now(), fills, rid)
        if plan:
            X("UPDATE clinical_refill_plans SET refills_remaining=0,status='complete',updated_at=? WHERE id=?", now(), plan["id"])
        new_state, event = "handed_over", "prescription_dispensed"
    else:
        interval = (plan["interval_days"] if plan else rx["refill_interval_days"]) or 30
        due = (dt.date.today() + dt.timedelta(days=int(interval))).isoformat()
        X("UPDATE clinical_prescriptions SET fills_completed=?,next_refill_date=? WHERE id=?", fills, due, rid)
        if plan:
            X("UPDATE clinical_refill_plans SET refills_remaining=?,next_due=?,status='active',updated_at=?,updated_by_id=? WHERE id=?",
              allowed - fills, due, now(), g.user["id"], plan["id"])
        else:
            X("INSERT INTO clinical_refill_plans(prescription_id,interval_days,next_due,refills_remaining,status,updated_at,updated_by_id) VALUES(?,?,?,?,'active',?,?)",
              rid, interval, due, allowed - fills, now(), g.user["id"])
        new_state, event = "verified", "prescription_refill_dispensed"
    clinical_event(rx["party_id"], "prescription", rid, event, "verified", new_state, "Linked sale S%06d (fill %d of %d)" % (sid, fills, allowed))
    audit("clinical prescription linked to sale", "prescription #%s -> S%06d (fill %d/%d)" % (rid, sid, fills, allowed))


@app.route("/api/screen", methods=["POST"])
@perm_required("pos.sell")
def api_screen():
    d = request.get_json(force=True, silent=True) or {}
    if setting("screening_enabled", "1") != "1":
        return jsonify(alerts=[], can_override=has("pos.override_alerts"))
    party_id = int(d["party_id"]) if str(d.get("party_id") or "").isdigit() else None
    ids = [int(x) for x in (d.get("item_ids") or []) if str(x).isdigit()][:200]
    rx = Q1("SELECT * FROM clinical_prescriptions WHERE id=? AND party_id=?", int(d["clinical_prescription_id"]), party_id) \
        if str(d.get("clinical_prescription_id") or "").isdigit() and party_id else None
    return jsonify(alerts=clinical_screen(party_id, ids, rx), can_override=has("pos.override_alerts"))


@app.route("/api/items/<int:iid>/alternatives")
@perm_required("items.view")
def api_item_alternatives(iid):
    """Other active products with the same generic name, for out-of-stock substitution at the till."""
    it = Q1("SELECT generic FROM items WHERE id=?", iid)
    if not it or len((it["generic"] or "").strip()) < 3:
        return jsonify([])
    wid = request.args.get("warehouse_id", type=int) or main_warehouse_id()
    rows = Q("""SELECT i.id,i.code,i.barcode,i.name,i.generic,i.price,i.controlled,i.rx,i.unit,COALESCE(i.pack_size,1) pack_size,
                COALESCE(SUM(CASE WHEN b.expiry IS NULL OR b.expiry>=? THEN ws.qty END),0) stock,
                MIN(CASE WHEN ws.qty>0 AND b.expiry IS NOT NULL AND b.expiry>=? THEN b.expiry END) next_expiry
                FROM items i LEFT JOIN batches b ON b.item_id=i.id LEFT JOIN warehouse_stock ws ON ws.batch_id=b.id AND ws.warehouse_id=?
                WHERE i.active=1 AND i.id<>? AND LOWER(TRIM(i.generic))=LOWER(TRIM(?))
                GROUP BY i.id HAVING stock>0 ORDER BY i.price LIMIT 8""", today(), today(), wid, iid, it["generic"])
    return jsonify([dict(r) for r in rows])


# ------------------------------------------------------------ clinical rules admin
RULE_KINDS = {"interaction": "Interaction between two medicines", "allergy_class": "Allergy cross-reactivity (allergy term -> medicine term)",
              "caution": "Patient-profile caution (pregnancy, age, weight, condition)"}
CAUTION_CONDITIONS = {"pregnancy": "Patient recorded as pregnant", "age_below": "Age below (years)", "age_above": "Age above (years)",
                      "weight_below": "Weight below (kg)", "condition_text": "Recorded condition contains text"}


def _validate_rule(kind, a, b, ck, cv, sev, msg, src):
    if kind not in RULE_KINDS: raise ApiError("Choose a valid rule type.")
    a, b, ck, cv, msg, src = (a or "").strip()[:120], (b or "").strip()[:120], (ck or "").strip(), (cv or "").strip()[:60], (msg or "").strip()[:500], (src or "").strip()[:300]
    if len(a) < 3: raise ApiError("The first term must be at least three letters (a drug, ingredient or allergen name).")
    if kind in ("interaction", "allergy_class") and len(b) < 3: raise ApiError("The second term must be at least three letters.")
    if kind == "caution":
        if ck not in CAUTION_CONDITIONS: raise ApiError("Choose a valid patient-profile condition.")
        if ck != "pregnancy" and not cv: raise ApiError("Enter the condition value.")
        if ck in ("age_below", "age_above", "weight_below"):
            try: float(cv)
            except ValueError: raise ApiError("The condition value must be a number.")
        b = ""
    else:
        ck, cv = "", ""
    if sev not in ("info", "warning", "critical"): raise ApiError("Choose a valid severity.")
    if len(msg) < 5: raise ApiError("Enter the message staff will see when this rule fires.")
    if len(src) < 3: raise ApiError("Enter the reference this rule came from (formulary, monograph, policy). Rules without a source are not accepted.")
    return kind, a, b, ck, cv, sev, msg, src


@app.route("/clinical/rules", methods=["GET", "POST"])
@perm_required("clinical.rules")
def clinical_rules():
    if request.method == "POST":
        f = request.form
        kind, a, b, ck, cv, sev, msg, src = _validate_rule(f.get("rule_kind"), f.get("term_a"), f.get("term_b"), f.get("condition_kind"),
                                                          f.get("condition_value"), f.get("severity"), f.get("message"), f.get("source_ref"))
        cur = X("INSERT INTO clinical_rules(rule_kind,term_a,term_b,condition_kind,condition_value,severity,message,source_ref,status,created_by_id,created_at) VALUES(?,?,?,?,?,?,?,?,'pending',?,?)",
                kind, a, b, ck, cv, sev, msg, src, g.user["id"], now())
        audit("clinical rule proposed", "#%s %s: %s / %s" % (cur.lastrowid, kind, a, b))
        flash("Rule saved as PENDING. A different authorised user must approve it before it becomes active.", "ok")
        return redirect(url_for("clinical_rules"))
    rows = Q("SELECT r.*, u.username creator, v.username approver FROM clinical_rules r LEFT JOIN users u ON u.id=r.created_by_id LEFT JOIN users v ON v.id=r.approved_by_id ORDER BY CASE r.status WHEN 'pending' THEN 0 WHEN 'active' THEN 1 ELSE 2 END, r.id DESC LIMIT 600")
    return render_template("clinical_rules.html", rows=rows, kinds=RULE_KINDS, conditions=CAUTION_CONDITIONS)


@app.route("/clinical/rules/<int:rid>/<action>", methods=["POST"])
@perm_required("clinical.rules")
def clinical_rule_action(rid, action):
    r = Q1("SELECT * FROM clinical_rules WHERE id=?", rid)
    if not r: abort(404)
    if action == "approve":
        if r["status"] != "pending": raise ApiError("Only pending rules can be approved.")
        if r["created_by_id"] == g.user["id"]: raise ApiError("A different authorised user must approve a rule you proposed.")
        X("UPDATE clinical_rules SET status='active',approved_by_id=?,approved_at=? WHERE id=?", g.user["id"], now(), rid)
        flash("Rule approved and now active in screening.", "ok")
    elif action == "retire":
        if r["status"] == "retired": raise ApiError("This rule is already retired.")
        X("UPDATE clinical_rules SET status='retired',retired_at=? WHERE id=?", now(), rid)
        flash("Rule retired.", "ok")
    elif action == "reject" and r["status"] == "pending":
        X("UPDATE clinical_rules SET status='retired',retired_at=? WHERE id=?", now(), rid)
        flash("Pending rule rejected.", "ok")
    else:
        raise ApiError("That rule action is not available.")
    audit("clinical rule " + action, "#%s" % rid)
    return redirect(url_for("clinical_rules"))


@app.route("/clinical/rules/import", methods=["POST"])
@perm_required("clinical.rules")
def clinical_rules_import():
    f = request.files.get("file")
    if not f or not f.filename.lower().endswith(".csv"): raise ApiError("Choose a .csv file.")
    raw = f.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024: raise ApiError("The CSV file is larger than 1 MB.")
    try: text = raw.decode("utf-8-sig")
    except UnicodeDecodeError: raise ApiError("The CSV must be saved as UTF-8.")
    added, skipped = 0, []
    with tx():
        for n, row in enumerate(csv.DictReader(io.StringIO(text)), start=2):
            if n > 502: skipped.append("Row limit (500) reached"); break
            row = {(k or "").strip().lower(): (v or "") for k, v in row.items()}
            try:
                kind, a, b, ck, cv, sev, msg, src = _validate_rule(row.get("rule_kind") or row.get("kind"), row.get("term_a"), row.get("term_b"),
                                                                  row.get("condition_kind"), row.get("condition_value"), (row.get("severity") or "warning").lower(),
                                                                  row.get("message"), row.get("source_ref") or row.get("source"))
            except ApiError as e:
                skipped.append("line %d: %s" % (n, e)); continue
            X("INSERT INTO clinical_rules(rule_kind,term_a,term_b,condition_kind,condition_value,severity,message,source_ref,status,created_by_id,created_at) VALUES(?,?,?,?,?,?,?,?,'pending',?,?)",
              kind, a, b, ck, cv, sev, msg, src, g.user["id"], now())
            added += 1
        audit("clinical rules imported", "%d added, %d skipped" % (added, len(skipped)))
    flash("%d rule(s) imported as PENDING approval.%s" % (added, (" Skipped: " + "; ".join(skipped[:5])) if skipped else ""), "ok" if added else "err")
    return redirect(url_for("clinical_rules"))


@app.route("/clinical/rules/export")
@perm_required("clinical.rules")
def clinical_rules_export():
    out = io.StringIO(); w = csv.writer(out)
    w.writerow(["rule_kind", "term_a", "term_b", "condition_kind", "condition_value", "severity", "message", "source_ref", "status"])
    for r in Q("SELECT * FROM clinical_rules WHERE status<>'retired' ORDER BY id"):
        w.writerow([r["rule_kind"], r["term_a"], r["term_b"], r["condition_kind"], r["condition_value"], r["severity"], r["message"], r["source_ref"], r["status"]])
    return Response(out.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=noor-clinical-rules.csv"})


# ------------------------------------------------------------ pharmacist worklist
def clinical_worklist():
    t = today()
    soon = (dt.date.today() + dt.timedelta(days=7)).isoformat()
    w = {}
    w["rx_received"] = Q("SELECT cp.id,cp.rx_number,cp.medicine_text,cp.created_at,p.id pid,p.name patient FROM clinical_prescriptions cp JOIN parties p ON p.id=cp.party_id WHERE cp.status='received' ORDER BY cp.id LIMIT 30")
    w["rx_to_verify"] = Q("SELECT cp.id,cp.rx_number,cp.medicine_text,cp.created_by_id,p.id pid,p.name patient FROM clinical_prescriptions cp JOIN parties p ON p.id=cp.party_id WHERE cp.status='filled' ORDER BY cp.id LIMIT 30")
    w["refills"] = Q("""SELECT r.next_due,r.refills_remaining,cp.id rx_id,cp.rx_number,cp.medicine_text,p.id pid,p.name patient,p.phone
                        FROM clinical_refill_plans r JOIN clinical_prescriptions cp ON cp.id=r.prescription_id JOIN parties p ON p.id=cp.party_id
                        WHERE r.status='active' AND r.next_due IS NOT NULL AND r.next_due<=? AND cp.status IN ('verified','handed_over','filled')
                        ORDER BY r.next_due LIMIT 40""", soon)
    w["followups"] = Q("SELECT f.*,p.name patient,p.phone FROM clinical_followups f JOIN parties p ON p.id=f.party_id WHERE f.status='open' AND f.due_date<=? ORDER BY f.due_date LIMIT 40", soon)
    w["allergies"] = Q("SELECT a.id,a.substance,a.severity,p.id pid,p.name patient,a.recorded_by_id FROM clinical_allergies a JOIN parties p ON p.id=a.party_id WHERE a.status='unverified' ORDER BY a.id LIMIT 30")
    w["encounters"] = Q("SELECT e.id,e.encounter_type,e.presenting_concern,e.created_by_id,p.id pid,p.name patient FROM clinical_encounters e JOIN parties p ON p.id=e.party_id WHERE e.review_status<>'reviewed' ORDER BY e.id LIMIT 30")
    w["adverse"] = Q("SELECT a.id,a.reaction,a.suspected_product,a.created_by_id,p.id pid,p.name patient FROM clinical_adverse_events a JOIN parties p ON p.id=a.party_id WHERE a.status='reported' ORDER BY a.id LIMIT 30")
    w["rx_expiring"] = Q("SELECT cp.id,cp.rx_number,cp.expires_on,p.id pid,p.name patient FROM clinical_prescriptions cp JOIN parties p ON p.id=cp.party_id WHERE cp.status IN ('verified','filled','received') AND cp.expires_on IS NOT NULL AND cp.expires_on<=? ORDER BY cp.expires_on LIMIT 30", soon)
    w["rules_pending"] = Q1("SELECT COUNT(*) n FROM clinical_rules WHERE status='pending'")["n"] if has("clinical.rules") else 0
    w["overrides"] = Q("SELECT l.ts,l.message,l.reason,u.username,s.inv_no FROM sale_alert_log l LEFT JOIN users u ON u.id=l.user_id LEFT JOIN sales s ON s.id=l.sale_id WHERE l.action='overridden' ORDER BY l.id DESC LIMIT 8")
    w["today"] = t
    w["total"] = sum(len(w[k]) for k in ("rx_received", "rx_to_verify", "refills", "followups", "allergies", "encounters", "adverse", "rx_expiring")) + (w["rules_pending"] or 0)
    return w



@app.route("/clinical/worklist/export")
@perm_required("clinical.view")
def clinical_worklist_export():
    """Export the current pharmacist review queue as a local CSV handoff."""
    w = clinical_worklist()
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(["Queue type", "Patient", "Phone", "Record / medicine", "Due / created", "Status / details"])
    for key, label in (("rx_received", "Prescription received"), ("rx_to_verify", "Prescription to verify"),
                       ("refills", "Refill due"), ("followups", "Clinical follow-up"),
                       ("allergies", "Allergy review"), ("encounters", "Encounter review"),
                       ("adverse", "Adverse-event review"), ("rx_expiring", "Prescription expiry")):
        for r in w.get(key, []):
            patient = r.get("patient", "")
            phone = r.get("phone", "")
            record = r.get("medicine_text", "") or r.get("substance", "") or r.get("presenting_concern", "") or r.get("reaction", "") or r.get("rx_number", "")
            due = r.get("next_due", "") or r.get("due_date", "") or r.get("expires_on", "") or r.get("created_at", "")
            status = r.get("reason", "") or r.get("encounter_type", "") or r.get("severity", "") or "Open"
            writer.writerow([label, patient, phone, record, due, status])
    writer.writerow(["Pending screening rule approvals", "", "", "", "", w.get("rules_pending", 0)])
    return Response("\ufeff" + out.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=noor-pharmacist-worklist.csv"})

def sparkline(values, width=150, height=36):
    """Tiny inline SVG trend line; draws values exactly as recorded, no thresholds or interpretation."""
    from markupsafe import Markup
    vals = [float(v) for v in values if v is not None]
    if len(vals) < 2:
        return Markup('<span class="hint">Need 2+ readings</span>')
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    step = (width - 8) / (len(vals) - 1)
    pts = ["%.1f,%.1f" % (4 + i * step, 4 + (height - 8) * (1 - (v - lo) / span)) for i, v in enumerate(vals)]
    dots = "".join('<circle cx="%s" cy="%s" r="2"/>' % tuple(p.split(",")) for p in pts)
    return Markup('<svg class="spark" viewBox="0 0 %d %d" width="%d" height="%d" role="img" aria-label="Trend of %d readings"><polyline fill="none" stroke="currentColor" stroke-width="1.6" points="%s"/>%s</svg>' % (width, height, width, height, len(vals), " ".join(pts), dots))


app.jinja_env.globals["sparkline"] = sparkline


@app.route("/clinical/patient/<int:pid>/summary")
@perm_required("clinical.view")
def clinical_patient_summary(pid):
    patient = clinical_patient(pid)
    profile = Q1("SELECT * FROM clinical_profiles WHERE party_id=?", pid)
    allergies = Q("SELECT * FROM clinical_allergies WHERE party_id=? AND status<>'ruled_out' ORDER BY id DESC", pid)
    meds = Q("SELECT * FROM clinical_medications WHERE party_id=? AND status='current' ORDER BY medicine_name", pid)
    rxs = Q("SELECT * FROM clinical_prescriptions WHERE party_id=? AND status<>'cancelled' ORDER BY id DESC LIMIT 10", pid)
    vit = Q1("SELECT * FROM clinical_vitals WHERE party_id=? ORDER BY measured_at DESC,id DESC LIMIT 1", pid)
    imm = Q("SELECT * FROM clinical_immunizations WHERE party_id=? ORDER BY administered_on DESC LIMIT 12", pid)
    audit("clinical summary printed", "patient #%s" % pid)
    clinical_event(pid, "summary", pid, "summary_printed", reason="Medication profile printed")
    return render_template("clinical_summary.html", patient=patient, profile=profile, allergies=allergies, meds=meds, rxs=rxs, vit=vit, imm=imm)



def main_warehouse_id():
    row=Q1("SELECT id FROM warehouses WHERE active=1 ORDER BY id LIMIT 1")
    return int(row["id"]) if row else 1

def warehouse_stock_adjust(batch_id, delta, warehouse_id=None):
    wid=int(warehouse_id or main_warehouse_id())
    X("INSERT INTO warehouse_stock(warehouse_id,batch_id,qty) VALUES(?,?,?) ON CONFLICT(warehouse_id,batch_id) DO UPDATE SET qty=warehouse_stock.qty+excluded.qty",wid,int(batch_id),float(delta))

def local_ipv4_addresses():
    """Best-effort list of LAN IPv4 addresses for the startup banner."""
    found = set()
    # Ask the OS which interface it would use for an IPv4 route. No packet is sent.
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("192.0.2.1", 80))  # documentation-only TEST-NET address
            found.add(sock.getsockname()[0])
        finally:
            sock.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith(("127.", "169.254.")):
                found.add(ip)
    except OSError:
        pass
    return sorted(found)



# --------------------------- Additional workflow modules ---------------------------
@app.route('/warehouses', methods=['GET','POST'])
@perm_required('warehouse.manage')
def warehouses():
    if request.method == 'POST':
        name=request.form.get('name','').strip()
        if not name: raise ApiError('Warehouse name is required.')
        X('INSERT INTO warehouses(name,address) VALUES(?,?)',(name,request.form.get('address','').strip()))
        audit('warehouse added',name); flash('Warehouse saved.','ok'); return redirect(url_for('warehouses'))
    return render_template('module_list.html', title='Warehouses', rows=Q('SELECT * FROM warehouses ORDER BY name'), fields=['name','address'], endpoint='warehouses', add_label='Add warehouse')

@app.route('/transfers', methods=['GET','POST'])
@perm_required('warehouse.manage')
def transfers():
    wh=Q('SELECT * FROM warehouses WHERE active=1 ORDER BY name')
    if request.method=='POST':
        item_id=int(request.form.get('item_id') or 0); qty=num(request.form.get('qty')); src=int(request.form.get('from_wh') or 0); dst=int(request.form.get('to_wh') or 0)
        if not item_id or qty<=0 or src==dst: raise ApiError('Choose an item, positive quantity and two different warehouses.')
        if not Q1('SELECT id FROM warehouses WHERE id=? AND active=1',src) or not Q1('SELECT id FROM warehouses WHERE id=? AND active=1',dst): raise ApiError('Choose two active warehouses.')
        batch=Q1('SELECT b.*,ws.qty location_qty FROM batches b JOIN warehouse_stock ws ON ws.batch_id=b.id WHERE b.item_id=? AND ws.warehouse_id=? AND ws.qty>=? ORDER BY CASE WHEN b.expiry IS NULL THEN 1 ELSE 0 END,b.expiry,b.id LIMIT 1',item_id,src,qty)
        if not batch: raise ApiError('Insufficient batch stock in the source warehouse.')
        with tx():
            cur=X('INSERT INTO stock_transfers(date,from_wh,to_wh,note,user_id) VALUES(?,?,?,?,?)',today(),src,dst,request.form.get('note',''),g.user['id'])
            X('INSERT INTO stock_transfer_lines(transfer_id,item_id,batch_id,qty) VALUES(?,?,?,?)',cur.lastrowid,item_id,batch['id'],qty)
            warehouse_stock_adjust(batch['id'],-qty,src)
            warehouse_stock_adjust(batch['id'],qty,dst)
            audit('stock transfer',f'item {item_id}, qty {qty}, {src}->{dst}')
        flash('Transfer posted. Source and destination warehouse balances have both been updated.','ok'); return redirect(url_for('transfers'))
    rows=Q('SELECT t.*,w1.name from_name,w2.name to_name FROM stock_transfers t LEFT JOIN warehouses w1 ON w1.id=t.from_wh LEFT JOIN warehouses w2 ON w2.id=t.to_wh ORDER BY t.id DESC')
    return render_template('transfers.html', warehouses=wh, items=[], rows=rows)

@app.route('/quotations', methods=['GET','POST'])
@perm_required('quotes.manage')
def quotations():
    if request.method=='POST':
        pid=int(request.form.get('party_id') or 0) or None; ids=request.form.getlist('item_id[]'); qtys=request.form.getlist('qty[]'); prices=request.form.getlist('price[]')
        lines=[]
        for iid,q,pr in zip(ids,qtys,prices):
            qv,pv=num(q),num(pr)
            if int(iid or 0)>0 and qv>0: lines.append((int(iid),qv,pv,qv*pv))
        if not lines: raise ApiError('Add at least one quotation line.')
        sub=sum(x[3] for x in lines); disc=num(request.form.get('discount')); tax=r2((sub-disc)*num(setting('tax_pct'))/100); total=r2(sub-disc+tax)
        with tx():
            next_id=int(Q1('SELECT COALESCE(MAX(id),0)+1 FROM quotations')[0]); qno='Q%05d' % next_id
            cur=X('INSERT INTO quotations(quote_no,date,valid_until,party_id,subtotal,discount,tax,total,status,note,user_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(qno,today(),request.form.get('valid_until',''),pid,sub,disc,tax,total,'Draft',request.form.get('note',''),g.user['id']))
            for iid,qv,pv,amt in lines:X('INSERT INTO quotation_lines(quotation_id,item_id,qty,price,amount) VALUES(?,?,?,?,?)',(cur.lastrowid,iid,qv,pv,amt))
            audit('quotation created',cur.lastrowid)
        flash('Quotation saved.','ok'); return redirect(url_for('quotations'))
    rows=Q('SELECT q.*,p.name party FROM quotations q LEFT JOIN parties p ON p.id=q.party_id ORDER BY q.id DESC')
    return render_template('quotations.html',rows=rows,parties=Q("SELECT * FROM parties WHERE active=1 AND kind<>'patient' ORDER BY name"),items=[])

@app.route('/purchase-orders', methods=['GET','POST'])
@perm_required('orders.manage')
def purchase_orders():
    if request.method=='POST':
        pid=int(request.form.get('party_id') or 0) or None; ids=request.form.getlist('item_id[]'); qtys=request.form.getlist('qty[]'); costs=request.form.getlist('cost[]'); lines=[]
        for iid,q,cost in zip(ids,qtys,costs):
            qv,cv=num(q),num(cost)
            if int(iid or 0)>0 and qv>0: lines.append((int(iid),qv,cv))
        if not lines: raise ApiError('Add at least one order line.')
        total=sum(q*c for _,q,c in lines)
        with tx():
            next_id=int(Q1('SELECT COALESCE(MAX(id),0)+1 FROM purchase_orders')[0]); pono='PO%05d' % next_id
            cur=X('INSERT INTO purchase_orders(po_no,date,expected_date,party_id,total,status,note,user_id) VALUES(?,?,?,?,?,?,?,?)',(pono,today(),request.form.get('expected_date',''),pid,total,'Open',request.form.get('note',''),g.user['id']))
            for row in lines:X('INSERT INTO purchase_order_lines(order_id,item_id,qty,cost,received_qty) VALUES(?,?,?,?,0)',(cur.lastrowid,*row))
            audit('purchase order created',cur.lastrowid)
        flash('Purchase order saved. Use Receive to post all or part of the delivery into stock and a supplier purchase voucher.','ok'); return redirect(url_for('purchase_orders'))
    rows=Q('SELECT o.*,p.name supplier FROM purchase_orders o LEFT JOIN parties p ON p.id=o.party_id ORDER BY o.id DESC')
    return render_template('purchase_orders.html',rows=rows,parties=Q("SELECT * FROM parties WHERE active=1 AND kind IN ('supplier','both') ORDER BY name"),items=[])

@app.route('/accounts', methods=['GET','POST'])
@perm_required('accounts.manage')
def accounts():
    if request.method=='POST':
        code=request.form.get('code','').strip(); name=request.form.get('name','').strip(); typ=request.form.get('type','Expense')
        if not code or not name: raise ApiError('Account code and name are required.')
        X('INSERT INTO accounts(code,name,type) VALUES(?,?,?)',(code,name,typ)); audit('account added',code+' '+name); flash('Account saved.','ok'); return redirect(url_for('accounts'))
    return render_template('accounts.html',accounts=Q('SELECT * FROM accounts WHERE active=1 ORDER BY code'),journals=Q('SELECT * FROM journal_entries ORDER BY id DESC LIMIT 30'))

@app.route('/journals', methods=['GET','POST'])
@perm_required('accounts.manage')
def journals():
    accts=Q('SELECT * FROM accounts WHERE active=1 ORDER BY code')
    if request.method=='POST':
        ids=request.form.getlist('account_id[]'); deb=request.form.getlist('debit[]'); cred=request.form.getlist('credit[]'); lines=[]
        for aid,d,c in zip(ids,deb,cred):
            dv,cv=r2(num(d)),r2(num(c))
            if int(aid or 0)>0 and (dv or cv): lines.append((int(aid),dv,cv))
        if len(lines)<2 or abs(sum(x[1] for x in lines)-sum(x[2] for x in lines))>0.01: raise ApiError('Journal must have at least two lines and total debits must equal credits.')
        with tx():
            next_id=int(Q1('SELECT COALESCE(MAX(id),0)+1 FROM journal_entries')[0]); jno='JV%05d' % next_id
            cur=X('INSERT INTO journal_entries(entry_no,date,memo,user_id) VALUES(?,?,?,?)',(jno,request.form.get('date') or today(),request.form.get('memo',''),g.user['id']))
            for row in lines:X('INSERT INTO journal_lines(journal_id,account_id,debit,credit) VALUES(?,?,?,?)',(cur.lastrowid,*row))
            audit('journal posted',cur.lastrowid)
        flash('Balanced journal posted.','ok'); return redirect(url_for('journals'))
    return render_template('journals.html',accounts=accts,rows=Q('SELECT * FROM journal_entries ORDER BY id DESC LIMIT 50'))

@app.route('/rate-categories', methods=['GET','POST'])
@perm_required('items.edit')
def rate_categories():
    if request.method=='POST':
        action=request.form.get('action','create_category')
        if action=='create_category':
            name=request.form.get('name','').strip()
            if not name: raise ApiError('Enter a category name.')
            X('INSERT INTO rate_categories(name) VALUES(?)',(name,))
            audit('rate category created',name); flash('Rate category added.','ok')
        elif action=='save_price':
            item_id=int(request.form.get('item_id') or 0); category_id=int(request.form.get('category_id') or 0); price=num(request.form.get('price'))
            if not Q1('SELECT id FROM items WHERE id=? AND active=1',item_id) or not Q1('SELECT id FROM rate_categories WHERE id=?',category_id) or price<=0:
                raise ApiError('Choose a valid item and price category, and enter a price above zero.')
            X('INSERT INTO item_rates(item_id,category_id,price) VALUES(?,?,?) ON CONFLICT(item_id,category_id) DO UPDATE SET price=excluded.price',item_id,category_id,price)
            audit('item rate updated',f'item #{item_id}, category #{category_id}, price {price:g}'); flash('Category price saved.','ok')
        elif action=='save_promotion':
            item_id=int(request.form.get('item_id') or 0); pct=num(request.form.get('discount_pct')); start_date=request.form.get('start_date') or None; end_date=request.form.get('end_date') or None
            if not Q1('SELECT id FROM items WHERE id=? AND active=1',item_id) or pct<=0 or pct>100:
                raise ApiError('Choose an item and enter a promotion discount between 0 and 100%.')
            if start_date and end_date and end_date<start_date: raise ApiError('Promotion end date cannot be before its start date.')
            X('INSERT INTO item_discounts(item_id,discount_pct,start_date,end_date,active) VALUES(?,?,?,?,1)',item_id,pct,start_date,end_date)
            audit('item promotion created',f'item #{item_id}, {pct:g}%'); flash('Promotion saved.','ok')
        else: raise ApiError('Unknown rate category action.')
        return redirect(url_for('rate_categories'))
    return render_template('rate_categories.html',cats=Q('SELECT * FROM rate_categories ORDER BY name'),items=[],rates=Q('SELECT ir.*,i.name item_name,c.name category_name FROM item_rates ir JOIN items i ON i.id=ir.item_id JOIN rate_categories c ON c.id=ir.category_id ORDER BY c.name,i.name'),promos=Q('SELECT d.*,i.name item_name FROM item_discounts d JOIN items i ON i.id=d.item_id ORDER BY d.id DESC LIMIT 100'))

@app.route('/barcodes')
@perm_required('barcode.print')
def barcodes():
    q=request.args.get('q','').strip(); like='%'+q+'%'
    size=request.args.get('size','2x1')
    if size not in ('2x1','38x28','75x50','28x19-3up','expiry-38x28'):
        size='2x1'
    if size == 'expiry-38x28':
        rows=Q('SELECT i.*,b.batch_no,b.expiry,b.qty AS batch_qty FROM items i JOIN batches b ON b.item_id=i.id WHERE i.active=1 AND b.qty>0 AND b.expiry IS NOT NULL AND (?="" OR i.name LIKE ? OR i.code LIKE ? OR i.barcode LIKE ? OR b.batch_no LIKE ?) ORDER BY b.expiry,i.name LIMIT 300',(q,like,like,like,like))
    else:
        rows=Q('SELECT * FROM items WHERE active=1 AND (?="" OR name LIKE ? OR code LIKE ? OR barcode LIKE ?) ORDER BY name LIMIT 200',(q,like,like,like))
    return render_template('barcodes.html',rows=rows,size=size,q=q)

@app.route('/stock-taking', methods=['GET','POST'])
@perm_required('stock.adjust')
def stock_taking():
    if request.method=='POST':
        name=request.form.get('name','').strip() or 'Stock count '+today()
        warehouse_id=request.form.get('warehouse_id',type=int) or main_warehouse_id()
        if not Q1('SELECT id FROM warehouses WHERE id=? AND active=1',warehouse_id): raise ApiError('Choose an active warehouse.')
        with tx():
            cur=X('INSERT INTO stock_counts(date,name,user_id,warehouse_id) VALUES(?,?,?,?)',today(),name,g.user['id'],warehouse_id)
            for b in Q('SELECT b.*,i.name,COALESCE(ws.qty,0) location_qty FROM batches b JOIN items i ON i.id=b.item_id JOIN warehouse_stock ws ON ws.batch_id=b.id AND ws.warehouse_id=? WHERE ws.qty<>0',warehouse_id):
                X('INSERT INTO stock_count_lines(count_id,item_id,batch_id,system_qty,counted_qty) VALUES(?,?,?,?,?)',cur.lastrowid,b['item_id'],b['id'],b['location_qty'],b['location_qty'])
            audit('stock count created',name)
        return redirect(url_for('stock_count_detail',count_id=cur.lastrowid))
    return render_template('stock_taking.html',counts=Q('SELECT * FROM stock_counts ORDER BY id DESC'),warehouses=Q('SELECT id,name FROM warehouses WHERE active=1 ORDER BY name'))

@app.route('/stock-taking/<int:count_id>', methods=['GET','POST'])
@perm_required('stock.adjust')
def stock_count_detail(count_id):
    count=Q1('SELECT * FROM stock_counts WHERE id=?',(count_id,))
    if not count: abort(404)
    if count['status']!='Open' and request.method=='POST':
        raise ApiError('This stock count has already been posted or closed.')
    if request.method=='POST':
        with tx():
            for line in Q('SELECT * FROM stock_count_lines WHERE count_id=?',(count_id,)):
                raw=request.form.get('counted_%s'%line['id'],'').strip()
                try: counted=float(raw); assert math.isfinite(counted)
                except (ValueError, AssertionError): raise ApiError('Enter a valid counted quantity for every row.')
                if counted < 0: raise ApiError('Physical counted quantity cannot be negative.')
                X('UPDATE stock_count_lines SET counted_qty=? WHERE id=?',(counted,line['id']))
            action=request.form.get('action','save')
            if action=='post':
                for line in Q('SELECT * FROM stock_count_lines WHERE count_id=?',(count_id,)):
                    delta=float(line['counted_qty'] or 0)-float(line['system_qty'] or 0)
                    if abs(delta)>1e-9:
                        X('UPDATE batches SET qty=qty+? WHERE id=?',(delta,line['batch_id']))
                        warehouse_stock_adjust(line['batch_id'],delta,count['warehouse_id'] or main_warehouse_id())
                        X('INSERT INTO stock_adjustments(date,user_id,item_id,batch_id,qty_change,reason,warehouse_id) VALUES(?,?,?,?,?,?,?)',today(),g.user['id'],line['item_id'],line['batch_id'],delta,'Stock count #%s variance'%count_id,count['warehouse_id'] or main_warehouse_id())
                X("UPDATE stock_counts SET status='Posted' WHERE id=?",(count_id,))
                audit('stock count posted', 'count #%s'%count_id)
                flash('Count variances posted to inventory.','ok')
            else:
                audit('stock count worksheet saved','count #%s'%count_id)
                flash('Count quantities saved.','ok')
        return redirect(url_for('stock_count_detail',count_id=count_id))
    lines=Q('SELECT l.*,i.name,i.code,b.batch_no,b.expiry FROM stock_count_lines l JOIN items i ON i.id=l.item_id LEFT JOIN batches b ON b.id=l.batch_id WHERE l.count_id=? ORDER BY i.name,b.expiry',(count_id,))
    return render_template('stock_count_detail.html',count=count,lines=lines)

# ---------------------------------------------------------- clinical records
# Documentation only: no diagnosis, dose calculation, interaction conclusions,
# or treatment recommendations are generated by this module.
def clinical_event(pid, record_type, record_id, event_type, from_state=None, to_state=None, reason=None):
    X("INSERT INTO clinical_events(party_id,record_type,record_id,event_type,from_state,to_state,reason,actor_id,actor_name,occurred_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
      pid, record_type, record_id, event_type, from_state, to_state, (reason or "")[:300], g.user['id'], g.user['username'], now())


def clinical_patient(pid):
    row = Q1("SELECT * FROM parties WHERE id=? AND kind IN ('customer','both','patient') AND active=1", pid)
    if not row:
        raise ApiError("Patient/customer record not found.")
    return row


@app.route('/clinical')
@perm_required('clinical.view')
def clinical():
    patients = Q("SELECT id,name,phone FROM parties WHERE kind IN ('customer','both','patient') AND active=1 ORDER BY name COLLATE NOCASE")
    pid = request.args.get('patient', type=int)
    if pid and not Q1("SELECT id FROM parties WHERE id=? AND kind IN ('customer','both','patient') AND active=1", pid): pid = None
    profile = Q1('SELECT * FROM clinical_profiles WHERE party_id=?', pid) if pid else None
    allergies = Q('SELECT * FROM clinical_allergies WHERE party_id=? ORDER BY id DESC', pid) if pid else []
    medications = Q('SELECT * FROM clinical_medications WHERE party_id=? ORDER BY CASE status WHEN \'current\' THEN 0 WHEN \'unknown\' THEN 1 ELSE 2 END,id DESC', pid) if pid else []
    encounters = Q('SELECT * FROM clinical_encounters WHERE party_id=? ORDER BY id DESC LIMIT 40', pid) if pid else []
    followups = Q("SELECT f.*,p.name AS patient_name FROM clinical_followups f JOIN parties p ON p.id=f.party_id WHERE f.status='open' ORDER BY f.due_date,f.id")
    events = Q('SELECT * FROM clinical_events WHERE party_id=? ORDER BY id DESC LIMIT 100', pid) if pid else []
    prescriptions = Q('SELECT cp.*,rp.interval_days AS refill_interval,rp.next_due AS plan_due,rp.refills_remaining AS plan_remaining FROM clinical_prescriptions cp LEFT JOIN clinical_refill_plans rp ON rp.prescription_id=cp.id WHERE cp.party_id=? ORDER BY cp.id DESC', pid) if pid else []
    vitals = Q('SELECT * FROM clinical_vitals WHERE party_id=? ORDER BY measured_at DESC,id DESC LIMIT 50', pid) if pid else []
    immunizations = Q('SELECT * FROM clinical_immunizations WHERE party_id=? ORDER BY administered_on DESC,id DESC', pid) if pid else []
    directions = Q('SELECT * FROM clinical_directions WHERE party_id=? ORDER BY id DESC LIMIT 40', pid) if pid else []
    documents = Q('SELECT d.*,u.username uploader FROM clinical_documents d LEFT JOIN users u ON u.id=d.uploaded_by_id WHERE d.party_id=? ORDER BY d.id DESC', pid) if pid else []
    pending = Q1("SELECT COUNT(*) n FROM clinical_allergies WHERE status='unverified'")['n']
    worklist = clinical_worklist() if not pid else None
    med_alerts = screen_medication_list(pid) if pid else []
    details = Q1('SELECT * FROM patient_details WHERE party_id=?', pid) if pid else None
    dispensed = Q("""SELECT s.id sale_id,s.inv_no,s.date,s.doctor,s.rx_no,s.total sale_total,i.name,i.generic,l.qty,l.returned_qty,l.pack_size
                    FROM sale_lines l JOIN sales s ON s.id=l.sale_id JOIN items i ON i.id=l.item_id
                    WHERE s.party_id=? AND COALESCE(s.status,'posted')<>'voided' ORDER BY s.id DESC,l.id LIMIT 60""", pid) if pid else []
    chrono = list(reversed(vitals))
    trends = dict(systolic=[v['systolic_bp'] for v in chrono], diastolic=[v['diastolic_bp'] for v in chrono], weight=[v['weight_kg'] for v in chrono],
                  glucose=[v['glucose_value'] for v in chrono], pulse=[v['pulse_bpm'] for v in chrono]) if pid else {}
    return render_template('clinical.html', patients=patients, pid=pid, patient=clinical_patient(pid) if pid else None, profile=profile, allergies=allergies, medications=medications, encounters=encounters, followups=followups, events=events, prescriptions=prescriptions, vitals=vitals, immunizations=immunizations, directions=directions, documents=documents, pending=pending,
                           worklist=worklist, med_alerts=med_alerts, dispensed=dispensed, trends=trends, details=details)



# ------------------------------------------------- clinical patient registry (separate from sales customers)
BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")


def _clean_phone(v, required=False, label="Phone"):
    v = (v or "").strip()
    if not v:
        if required:
            raise ApiError("%s number is required." % label)
        return ""
    if not re.fullmatch(r"[0-9+\-\s()]{7,25}", v) or not (7 <= len(re.sub(r"\D", "", v)) <= 15):
        raise ApiError("Enter a valid %s number (7-15 digits; +, - and spaces allowed)." % label.lower())
    return v


def _patient_values(f):
    name = f.get("name", "").strip()
    if not name or len(name) > 120:
        raise ApiError("Patient name is required (max 120 characters).")
    v = dict(name=name, phone=_clean_phone(f.get("phone"), True, "Mobile / phone"), address=f.get("address", "").strip()[:240],
             alt_phone=_clean_phone(f.get("alt_phone"), False, "Alternate phone"),
             guardian_phone=_clean_phone(f.get("guardian_phone"), False, "Guardian / emergency phone"),
             email=f.get("email", "").strip()[:120], city=f.get("city", "").strip()[:80], occupation=f.get("occupation", "").strip()[:80],
             guardian_name=f.get("guardian_name", "").strip()[:120], guardian_relation=f.get("guardian_relation", "").strip()[:60],
             referred_by=f.get("referred_by", "").strip()[:120], registration_note=f.get("registration_note", "").strip()[:1000])
    if v["email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v["email"]):
        raise ApiError("Enter a valid e-mail address or leave it blank.")
    cnic = re.sub(r"\D", "", f.get("cnic", ""))
    if cnic and len(cnic) != 13:
        raise ApiError("CNIC / B-Form number must have 13 digits.")
    v["cnic"] = "%s-%s-%s" % (cnic[:5], cnic[5:12], cnic[12]) if cnic else ""
    g_ = f.get("gender", "")
    v["gender"] = g_ if g_ in ("female", "male", "other") else ""
    bg = f.get("blood_group", "")
    v["blood_group"] = bg if bg in BLOOD_GROUPS else ""
    v["dob"], v["age"] = "", None
    if f.get("dob"):
        try:
            d = dt.date.fromisoformat(f["dob"])
        except ValueError:
            raise ApiError("Enter a valid date of birth.")
        if d > dt.date.today():
            raise ApiError("Date of birth cannot be in the future.")
        v["dob"] = d.isoformat()
        v["age"] = round((dt.date.today() - d).days / 365.25, 1)
    elif f.get("age"):
        try:
            v["age"] = float(f["age"])
            if not (0 <= v["age"] <= 130):
                raise ValueError()
        except ValueError:
            raise ApiError("Enter a valid age.")
    try:
        v["weight_kg"] = float(f["weight_kg"]) if f.get("weight_kg") else None
        if v["weight_kg"] is not None and not (0 < v["weight_kg"] <= 500):
            raise ValueError()
    except ValueError:
        raise ApiError("Enter a valid weight in kg.")
    v["pregnant"] = 1 if f.get("pregnant") == "1" and v["gender"] != "male" else 0
    v["conditions"] = f.get("conditions", "").strip()[:2000]
    st = f.get("allergy_status", "not-asked")
    v["allergy_status"] = st if st in ("not-asked", "none-reported", "has-allergies") else "not-asked"
    v["allergies_text"] = f.get("allergies_text", "")
    return v


@app.route("/clinical/patients")
@perm_required("clinical.view")
def clinical_patients():
    q = request.args.get("q", "").strip()
    show_all = request.args.get("all") == "1"
    like = "%" + q + "%"
    kinds = "('patient','customer','both')" if show_all else "('patient')"
    rows = Q("""SELECT p.id,p.name,p.phone,p.address,p.kind,d.patient_code,d.gender,d.city,d.cnic,d.dob,cp.age,
                (SELECT COUNT(*) FROM clinical_allergies a WHERE a.party_id=p.id AND a.status IN ('confirmed','unverified')) allergies,
                (SELECT COUNT(*) FROM clinical_medications m WHERE m.party_id=p.id AND m.status='current') meds
                FROM parties p LEFT JOIN patient_details d ON d.party_id=p.id LEFT JOIN clinical_profiles cp ON cp.party_id=p.id
                WHERE p.active=1 AND p.kind IN %s AND (?='' OR p.name LIKE ? OR p.phone LIKE ? OR d.patient_code LIKE ? OR d.cnic LIKE ? OR d.alt_phone LIKE ?)
                ORDER BY p.name COLLATE NOCASE LIMIT 500""" % kinds, q, like, like, like, like, like)
    return render_template("clinical_patients.html", rows=rows, q=q, show_all=show_all)


@app.route("/clinical/patients/new", methods=["GET", "POST"])
@app.route("/clinical/patients/<int:pid>/edit", methods=["GET", "POST"])
@perm_required("clinical.view")
def clinical_patient_form(pid=None):
    row = None
    if pid:
        row = Q1("SELECT * FROM parties WHERE id=? AND kind IN ('patient','customer','both') AND active=1", pid)
        if not row:
            raise ApiError("Patient record not found.")
    if request.method == "POST":
        v = _patient_values(request.form)
        dup = Q1("""SELECT p.id,d.patient_code FROM parties p LEFT JOIN patient_details d ON d.party_id=p.id
                    WHERE p.active=1 AND p.kind IN ('patient','customer','both') AND lower(p.name)=lower(?) AND p.phone=? AND p.id<>?""", v["name"], v["phone"], pid or 0)
        if dup and request.form.get("confirm_duplicate") != "1":
            raise ApiError("A patient named %s with this phone number already exists (%s). Open that record, or tick 'register anyway' if this is a different person (e.g. a family member sharing the phone)." % (v["name"], dup["patient_code"] or "#%s" % dup["id"]))
        with tx():
            if row:
                X("UPDATE parties SET name=?,phone=?,address=? WHERE id=?", v["name"], v["phone"], v["address"], pid)
            else:
                pid = X("INSERT INTO parties(name,kind,phone,address,credit_limit,active) VALUES(?,?,?,?,0,1)", v["name"], "patient", v["phone"], v["address"]).lastrowid
            code = "PT-%06d" % pid
            X("""INSERT INTO patient_details(party_id,patient_code,gender,dob,cnic,alt_phone,email,city,blood_group,occupation,guardian_name,guardian_relation,guardian_phone,referred_by,registration_note,registered_at,registered_by_id,updated_at)
                 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                 ON CONFLICT(party_id) DO UPDATE SET gender=excluded.gender,dob=excluded.dob,cnic=excluded.cnic,alt_phone=excluded.alt_phone,email=excluded.email,city=excluded.city,
                 blood_group=excluded.blood_group,occupation=excluded.occupation,guardian_name=excluded.guardian_name,guardian_relation=excluded.guardian_relation,
                 guardian_phone=excluded.guardian_phone,referred_by=excluded.referred_by,registration_note=excluded.registration_note,updated_at=excluded.updated_at""",
              pid, code, v["gender"], v["dob"], v["cnic"], v["alt_phone"], v["email"], v["city"], v["blood_group"], v["occupation"], v["guardian_name"],
              v["guardian_relation"], v["guardian_phone"], v["referred_by"], v["registration_note"], now(), g.user["id"], now())
            if row:
                if v["age"] is not None:
                    X("INSERT INTO clinical_profiles(party_id,age,updated_at) VALUES(?,?,?) ON CONFLICT(party_id) DO UPDATE SET age=excluded.age,updated_at=excluded.updated_at", pid, v["age"], now())
                clinical_event(pid, "patient", pid, "patient_details_updated", reason="Registration details updated")
                audit("clinical patient updated", "#%s %s" % (pid, v["name"]))
            else:
                allergies = [a.strip()[:180] for a in re.split(r"[,\n;]", v["allergies_text"]) if a.strip()][:20]
                status = "has-allergies" if allergies else v["allergy_status"]
                X("INSERT INTO clinical_profiles(party_id,age,weight_kg,pregnant,conditions,notes,updated_at,allergy_status) VALUES(?,?,?,?,?,?,?,?)",
                  pid, v["age"], v["weight_kg"], v["pregnant"], v["conditions"], "", now(), status)
                for a in allergies:
                    aid = X("INSERT INTO clinical_allergies(party_id,substance,reaction,severity,status,source,note,recorded_at,recorded_by_id,recorded_by) VALUES(?,?,?,?,?,?,?,?,?,?)",
                            pid, a, "", "unknown", "unverified", "Reported at registration", "", now(), g.user["id"], g.user["username"]).lastrowid
                    clinical_event(pid, "allergy", aid, "allergy_recorded", None, "unverified", "Recorded at registration - independent review required")
                clinical_event(pid, "patient", pid, "patient_registered", reason="Patient registered in Clinical Centre as %s" % code)
                audit("clinical patient registered", "#%s %s %s" % (pid, code, v["name"]))
        flash("Patient saved%s." % ("" if row else " as %s" % code), "ok")
        return redirect(url_for("clinical", patient=pid))
    det = Q1("SELECT * FROM patient_details WHERE party_id=?", pid) if pid else None
    prof = Q1("SELECT * FROM clinical_profiles WHERE party_id=?", pid) if pid else None
    return render_template("clinical_patient_form.html", p=row, d=det, prof=prof, blood_groups=BLOOD_GROUPS)


@app.route("/clinical/patients/<int:pid>/deactivate", methods=["POST"])
@perm_required("clinical.review")
def clinical_patient_deactivate(pid):
    row = Q1("SELECT * FROM parties WHERE id=? AND kind='patient' AND active=1", pid)
    if not row:
        raise ApiError("Only registered clinical patients can be removed here. Sales customers are managed in Parties.")
    X("UPDATE parties SET active=0 WHERE id=?", pid)
    clinical_event(pid, "patient", pid, "patient_deactivated", reason="Patient record hidden from registry (history kept)")
    audit("clinical patient deactivated", "#%s %s" % (pid, row["name"]))
    flash("Patient hidden from the registry. Clinical history is kept.", "ok")
    return redirect(url_for("clinical_patients"))


# ------------------------------------------------------------ drug reference / interaction checker
def _split_names(raw):
    return [x.strip() for x in re.split(r"[,\n;]+", raw or "") if x.strip()][:40]


def _interaction_report(names):
    resolved, unknown, all_g = [], [], set()
    for n in names:
        gens = drug_library.resolve(n)
        if gens:
            resolved.append((n, sorted(gens)))
            all_g |= gens
        else:
            unknown.append(n)
    return resolved, unknown, sorted(all_g), drug_library.check(all_g)


@app.route("/clinical/interactions")
@perm_required("clinical.view")
def clinical_interactions():
    pid = request.args.get("patient", type=int)
    names = _split_names(request.args.get("drugs", ""))
    patient = None
    if pid:
        patient = Q1("SELECT id,name FROM parties WHERE id=? AND kind IN ('customer','both','patient') AND active=1", pid)
        if patient and not names:
            names = [m["medicine_name"] for m in Q("SELECT medicine_name FROM clinical_medications WHERE party_id=? AND status='current'", pid)]
    resolved, unknown, gens, found = _interaction_report(names) if names else ([], [], [], [])
    single = None
    if len(gens) == 1:
        single = dict(name=gens[0], classes=drug_library.classes_of(gens[0]), rows=drug_library.interactions_for(gens[0]))
    coverage = None
    if request.args.get("coverage") == "1":
        items = Q("SELECT id,name,generic FROM items WHERE active=1 ORDER BY name")
        no_generic = [i for i in items if not (i["generic"] or "").strip()]
        unrecognised = [i for i in items if not drug_library.resolve(_lc(i["name"], i["generic"]))]
        coverage = dict(total=len(items), no_generic=no_generic[:60], no_generic_n=len(no_generic), unrecognised=unrecognised[:80], unrecognised_n=len(unrecognised))
    shop_names = [r["name"] for r in Q("SELECT name FROM items WHERE active=1 ORDER BY name LIMIT 1500")]
    return render_template("clinical_interactions.html", names=names, raw="\n".join(names), resolved=resolved, unknown=unknown, gens=gens, found=found,
                           single=single, patient=patient, coverage=coverage, index=drug_library.DRUG_INDEX, stats=drug_library.stats(),
                           sev_name=drug_library.SEVERITY_NAME, library_source=drug_library.LIBRARY_SOURCE,
                           suggestions=drug_library.GENERICS + shop_names, library_on=setting("library_screening", "1") != "0")


@app.route("/api/drug-interactions")
@perm_required("clinical.view")
def api_drug_interactions():
    resolved, unknown, gens, found = _interaction_report(_split_names(request.args.get("names", "")))
    return jsonify(resolved=[dict(input=n, generics=g_) for n, g_ in resolved], unrecognised=unknown, generics=gens,
                   interactions=[dict(drug_a=e["drug_a"], drug_b=e["drug_b"], severity=drug_library.SEVERITY_NAME[e["severity"]], effect=e["effect"], management=e["management"]) for e in found],
                   source=drug_library.LIBRARY_SOURCE)


@app.route('/medicine-instructions', methods=['GET'])
@perm_required('clinical.view')
def medicine_instructions():
    """Standalone patient handout workspace; completely separate from Sales."""
    patients = Q("SELECT id,name,phone FROM parties WHERE kind IN ('customer','both','patient') AND active=1 ORDER BY name COLLATE NOCASE")
    pid = request.args.get('patient', type=int)
    patient = Q1("SELECT id,name,phone FROM parties WHERE id=? AND kind IN ('customer','both','patient') AND active=1", pid) if pid else None
    if pid and not patient:
        pid = None
    if pid:
        prescriptions = Q("SELECT id,rx_number,medicine_text,status FROM clinical_prescriptions WHERE party_id=? AND status IN ('verified','handed_over') ORDER BY id DESC", pid)
        directions = Q("SELECT d.*,p.name patient_name,p.phone patient_phone FROM clinical_directions d JOIN parties p ON p.id=d.party_id WHERE d.party_id=? ORDER BY d.id DESC LIMIT 60", pid)
    else:
        prescriptions = []
        directions = Q("SELECT d.*,p.name patient_name,p.phone patient_phone FROM clinical_directions d JOIN parties p ON p.id=d.party_id ORDER BY d.id DESC LIMIT 80")
    return render_template('medicine_instructions.html', patients=patients, patient=patient, pid=pid,
                           prescriptions=prescriptions, directions=directions)


@app.route('/medicine-instructions/create', methods=['POST'])
@perm_required('clinical.review')
def medicine_instructions_create():
    """Create a separately printable handout from selected, pre-translated options."""
    pid = request.form.get('patient_id', type=int)
    patient = clinical_patient(pid)
    frequency_options = {
        'once_daily': ('Once daily', 'روزانہ ایک بار'),
        'twice_daily': ('Twice daily', 'روزانہ دو بار'),
        'three_daily': ('Three times daily', 'روزانہ تین بار'),
        'four_daily': ('Four times daily', 'روزانہ چار بار'),
        'every_6_hours': ('Every 6 hours', 'ہر 6 گھنٹے بعد'),
        'every_8_hours': ('Every 8 hours', 'ہر 8 گھنٹے بعد'),
        'every_12_hours': ('Every 12 hours', 'ہر 12 گھنٹے بعد'),
        'bedtime': ('At bedtime', 'سونے سے پہلے'),
        'as_needed': ('As needed, only as directed', 'ضرورت کے مطابق، صرف ہدایت کے مطابق'),
    }
    timing_options = {
        'none': ('', ''),
        'before_meals': ('Before meals', 'کھانے سے پہلے'),
        'after_meals': ('After meals', 'کھانے کے بعد'),
        'with_meals': ('With meals', 'کھانے کے ساتھ'),
        'empty_stomach': ('On an empty stomach', 'خالی پیٹ'),
    }
    frequency = frequency_options.get(request.form.get('frequency', ''))
    timing = timing_options.get(request.form.get('meal_timing', 'none'))
    medicine = request.form.get('medicine_name', '').strip()[:180]
    strength = request.form.get('strength', '').strip()[:100]
    formulation = request.form.get('formulation', '').strip()[:100]
    quantity = request.form.get('quantity', '').strip()[:80]
    rx_id = request.form.get('prescription_id', type=int) or None
    manual_en = request.form.get('manual_directions_en', '').strip()[:1200]
    manual_ur = request.form.get('manual_directions_ur', '').strip()[:1200]
    if not medicine or (not frequency and not manual_en):
        raise ApiError('Enter a medicine and either choose a frequency or type a custom instruction.')
    if timing is None:
        raise ApiError('Choose a valid meal-timing option.')
    if rx_id:
        rx = Q1('SELECT * FROM clinical_prescriptions WHERE id=? AND party_id=?', (rx_id, pid))
        if not rx:
            raise ApiError('The selected prescription does not belong to this patient.')
        if rx['status'] not in ('verified', 'handed_over'):
            raise ApiError('Only a verified prescription can be linked to a printable instruction slip.')
    if request.form.get('confirm_source') != '1':
        raise ApiError('Confirm that the selected directions match the authorized prescription or verified professional instructions.')
    if manual_en:
        if not manual_ur:
            raise ApiError('Please enter or correct the Urdu translation before saving the custom instruction.')
        directions_en, directions_ur = manual_en, manual_ur
    else:
        directions_en, directions_ur = frequency
    timing_en, timing_ur = timing
    # Preserve any optional notes only when staff enter both languages themselves.
    duration_en = request.form.get('duration_en', '').strip()[:300]
    duration_ur = request.form.get('duration_ur', '').strip()[:300]
    precautions_en = request.form.get('precautions_en', '').strip()[:700]
    precautions_ur = request.form.get('precautions_ur', '').strip()[:700]
    if bool(duration_en) != bool(duration_ur) or bool(precautions_en) != bool(precautions_ur):
        raise ApiError('Optional duration and precaution notes must be entered in both English and Urdu, or left blank.')
    X("INSERT INTO clinical_directions(party_id,prescription_id,medicine_name,strength,formulation,quantity,directions_en,directions_ur,timing_en,timing_ur,duration_en,duration_ur,precautions_en,precautions_ur,confirmed,created_at,created_by_id,created_by_name,confirmed_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
      pid, rx_id, medicine, strength, formulation, quantity, directions_en, directions_ur,
      timing_en, timing_ur, duration_en, duration_ur, precautions_en, precautions_ur,
      1, now(), g.user['id'], g.user['username'], now())
    direction_id = Q1('SELECT last_insert_rowid() id')['id']
    clinical_event(pid, 'medicine_directions', direction_id, 'bilingual_directions_confirmed', None, 'confirmed',
                   'Staff selected frequency and meal timing and confirmed both language directions against source instructions')
    audit('separate medicine instruction slip saved', 'patient #%s directions #%s' % (pid, direction_id))
    flash('Medicine instruction slip saved separately. Print it only when the patient needs a copy.', 'ok')
    return redirect(url_for('medicine_instructions', patient=pid) + '#saved-slips')


@app.route('/clinical/patient/<int:pid>/directions', methods=['POST'])
@perm_required('clinical.review')
def clinical_directions_add(pid):
    """Save staff-confirmed bilingual medicine-use directions; never generate doses."""
    clinical_patient(pid)
    medicine = request.form.get('medicine_name', '').strip()[:180]
    directions_en = request.form.get('directions_en', '').strip()[:1800]
    directions_ur = request.form.get('directions_ur', '').strip()[:1800]
    if not medicine or not directions_en or not directions_ur:
        raise ApiError('Medicine name and both English and Urdu directions are required.')
    if request.form.get('confirm_source') != '1':
        raise ApiError('Confirm that both language instructions match the authorized prescription or verified instructions.')
    rx_id = request.form.get('prescription_id', type=int) or None
    if rx_id:
        rx = Q1('SELECT * FROM clinical_prescriptions WHERE id=? AND party_id=?', (rx_id, pid))
        if not rx:
            raise ApiError('The selected prescription does not belong to this patient.')
        if rx['status'] not in ('verified', 'handed_over'):
            raise ApiError('Only a verified prescription can be linked to a printable medicine-use slip.')
    X("INSERT INTO clinical_directions(party_id,prescription_id,medicine_name,strength,formulation,quantity,directions_en,directions_ur,timing_en,timing_ur,duration_en,duration_ur,precautions_en,precautions_ur,confirmed,created_at,created_by_id,created_by_name,confirmed_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
      pid, rx_id, medicine, request.form.get('strength','')[:100], request.form.get('formulation','')[:100],
      request.form.get('quantity','')[:80], directions_en, directions_ur,
      request.form.get('timing_en','')[:500], request.form.get('timing_ur','')[:500],
      request.form.get('duration_en','')[:500], request.form.get('duration_ur','')[:500],
      request.form.get('precautions_en','')[:700], request.form.get('precautions_ur','')[:700],
      1, now(), g.user['id'], g.user['username'], now())
    direction_id = Q1('SELECT last_insert_rowid() id')['id']
    clinical_event(pid,'medicine_directions',direction_id,'bilingual_directions_confirmed',None,'confirmed',
                   'Staff confirmed English and Urdu directions against source instructions')
    audit('bilingual medicine directions saved','patient #%s directions #%s' % (pid,direction_id))
    flash('English and Urdu medicine-use instructions saved. Print the slip and review its Urdu rendering before handing it to the patient.','ok')
    return redirect(url_for('clinical', patient=pid) + '#medicine-directions')


@app.route('/clinical/directions/<int:direction_id>/print')
@perm_required('clinical.view')
def clinical_directions_print(direction_id):
    row = Q1("SELECT d.*,p.name patient_name,p.phone patient_phone,cp.age patient_age FROM clinical_directions d JOIN parties p ON p.id=d.party_id LEFT JOIN clinical_profiles cp ON cp.party_id=d.party_id WHERE d.id=?", (direction_id,))
    if not row or not row['confirmed']:
        abort(404)
    width = request.args.get('width', '').strip()
    if width not in ('58','80'):
        dots = printer_settings().get('printer_dots','576')
        width = '58' if dots in ('384','512') else '80'
    audit('bilingual medicine directions printed','patient #%s directions #%s width %smm' % (row['party_id'],direction_id,width))
    return render_template('clinical_directions_print.html', direction=row, width=width,
                           shop_name=setting('shop_name','NOOR POS'), shop_phone=setting('phone',''))


@app.route('/clinical/directions/<int:direction_id>/direct-print')
@perm_required('clinical.view')
def clinical_directions_direct_print(direction_id):
    """Send a saved, confirmed medicine handout directly to the configured thermal printer."""
    row = Q1("SELECT d.*,p.name patient_name,p.phone patient_phone FROM clinical_directions d JOIN parties p ON p.id=d.party_id WHERE d.id=?", (direction_id,))
    if not row or not row['confirmed']:
        abort(404)
    cfg = printer_settings()
    if cfg.get('printer_mode') != 'raw':
        return redirect(url_for('clinical_directions_print', direction_id=direction_id))
    width = 42 if cfg.get('printer_dots') == '576' else (32 if cfg.get('printer_dots') == '384' else 48)
    def wrap(label, value):
        value = str(value or '').replace('\r', ' ').replace('\n', ' ').strip()
        if not value:
            return []
        import textwrap
        return textwrap.wrap(label + value, width=width, break_long_words=True, break_on_hyphens=False) or []
    lines = [setting('shop_name','NOOR POS'), setting('phone',''), '-' * width,
             'MEDICINE USE INSTRUCTIONS', 'PATIENT: ' + str(row['patient_name'] or ''),
             'PHONE: ' + str(row['patient_phone'] or ''), 'DATE: ' + str(row['created_at'] or '')[:16],
             '-' * width]
    lines += wrap('MEDICINE: ', row['medicine_name'])
    lines += wrap('STRENGTH: ', row['strength'])
    lines += wrap('FORM: ', row['formulation'])
    lines += wrap('QUANTITY: ', row['quantity'])
    lines += ['-' * width, 'HOW TO TAKE (ENGLISH)']
    lines += wrap('', row['directions_en'])
    lines += wrap('TIMING: ', row['timing_en'])
    lines += wrap('DURATION: ', row['duration_en'])
    lines += wrap('PRECAUTIONS: ', row['precautions_en'])
    lines += ['-' * width, 'Follow verified instructions.', 'Ask your pharmacist if unclear.', 'REF #'+str(direction_id)]
    try:
        send_raw_to_printer(escpos_text(lines, cfg.get('printer_cut')=='1', cfg.get('printer_feed',2)), cfg.get('printer_name',''))
    except OSError as e:
        raise ApiError('Direct instruction printing failed: '+str(e))
    audit('bilingual medicine directions direct print requested','patient #%s directions #%s' % (row['party_id'], direction_id))
    flash('Instruction slip sent directly to '+(cfg.get('printer_name') or 'Windows default printer')+'. Direct ESC/POS prints English text; use the bilingual print page for English and Urdu.', 'ok')
    return redirect(url_for('medicine_instructions', patient=row['party_id'])+'#saved-slips')


@app.route('/clinical/patient/<int:pid>/profile', methods=['POST'])
@perm_required('clinical.view')
def clinical_profile_save(pid):
    clinical_patient(pid)
    try:
        age = float(request.form.get('age')) if request.form.get('age') else None
        weight = float(request.form.get('weight_kg')) if request.form.get('weight_kg') else None
        if age is not None and not (0 <= age <= 130): raise ValueError()
        if weight is not None and not (0 < weight <= 500): raise ValueError()
    except ValueError: raise ApiError('Enter a valid age and weight.')
    pregnant = 1 if request.form.get('pregnant') == '1' else 0
    allergy_status = request.form.get('allergy_status', 'not-asked')
    if allergy_status not in ('not-asked', 'none-reported', 'has-allergies'): allergy_status = 'not-asked'
    X("INSERT INTO clinical_profiles(party_id,age,weight_kg,pregnant,conditions,notes,updated_at,allergy_status) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(party_id) DO UPDATE SET age=excluded.age,weight_kg=excluded.weight_kg,pregnant=excluded.pregnant,conditions=excluded.conditions,notes=excluded.notes,updated_at=excluded.updated_at,allergy_status=excluded.allergy_status", pid, age, weight, pregnant, request.form.get('conditions','')[:2000], request.form.get('notes','')[:3000], now(), allergy_status)
    clinical_event(pid,'profile',pid,'profile_updated',reason='Patient profile updated'); audit('clinical profile updated','patient #%s' % pid)
    flash('Patient profile saved.','ok'); return redirect(url_for('clinical',patient=pid))


@app.route('/clinical/patient/<int:pid>/allergy', methods=['POST'])
@perm_required('clinical.view')
def clinical_allergy_add(pid):
    clinical_patient(pid); substance=request.form.get('substance','').strip()[:180]
    if not substance: raise ApiError('Enter the allergy substance.')
    severity=request.form.get('severity','unknown')
    if severity not in ('unknown','mild','moderate','severe'): raise ApiError('Invalid severity.')
    cur=X("INSERT INTO clinical_allergies(party_id,substance,reaction,severity,status,source,note,recorded_at,recorded_by_id,recorded_by) VALUES(?,?,?,?,?,?,?,?,?,?)", pid, substance, request.form.get('reaction','')[:500], severity, 'unverified', request.form.get('source','')[:300], request.form.get('note','')[:1000], now(), g.user['id'], g.user['username'])
    clinical_event(pid,'allergy',cur.lastrowid,'allergy_recorded',None,'unverified','Independent review required'); audit('clinical allergy recorded','patient #%s allergy #%s' % (pid,cur.lastrowid))
    flash('Allergy saved as UNVERIFIED. A different authorized reviewer must review it.','ok'); return redirect(url_for('clinical',patient=pid))


@app.route('/clinical/allergy/<int:aid>/review', methods=['POST'])
@perm_required('clinical.review')
def clinical_allergy_review(aid):
    a=Q1('SELECT * FROM clinical_allergies WHERE id=?',(aid,))
    if not a: raise ApiError('Allergy record not found.')
    if a['recorded_by_id']==g.user['id']: raise ApiError('A different authorized reviewer must review an allergy you entered.')
    if a['status']!='unverified': raise ApiError('Only unverified allergy records can be reviewed.')
    status=request.form.get('status'); reason=request.form.get('reason','').strip()
    if status not in ('confirmed','ruled_out') or len(reason)<5: raise ApiError('Choose a review outcome and enter a review basis of at least five characters.')
    X('UPDATE clinical_allergies SET status=?,reviewed_at=?,reviewed_by_id=?,reviewed_by=? WHERE id=?',(status,now(),g.user['id'],g.user['username'],aid))
    clinical_event(a['party_id'],'allergy',aid,'allergy_reviewed','unverified',status,reason); audit('clinical allergy reviewed','allergy #%s -> %s' % (aid,status))
    flash('Allergy review recorded.','ok'); return redirect(url_for('clinical',patient=a['party_id']))


@app.route('/clinical/patient/<int:pid>/medication', methods=['POST'])
@perm_required('clinical.view')
def clinical_medication_add(pid):
    clinical_patient(pid); name=request.form.get('medicine_name','').strip()[:180]
    if not name: raise ApiError('Enter the medicine name as reported or documented.')
    status=request.form.get('status','current'); source=request.form.get('source','patient-reported')
    if status not in ('current','stopped','unknown'): raise ApiError('Invalid medication status.')
    if source not in ('patient-reported','caregiver-reported','prescription','discharge-summary','other-record'): raise ApiError('Invalid source.')
    cur=X("INSERT INTO clinical_medications(party_id,medicine_name,strength,formulation,route,directions,indication,status,source,prescriber,started_on,stopped_on,note,recorded_at,recorded_by_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (pid,name,request.form.get('strength','')[:100],request.form.get('formulation','')[:100],request.form.get('route','')[:80],request.form.get('directions','')[:500],request.form.get('indication','')[:300],status,source,request.form.get('prescriber','')[:160],request.form.get('started_on') or None,request.form.get('stopped_on') or None,request.form.get('note','')[:1000],now(),g.user['id']))
    clinical_event(pid,'medication_history',cur.lastrowid,'medication_recorded',None,status,'Source: '+source); audit('clinical medication history added','patient #%s: %s' % (pid,name))
    flash('Medication history entry saved.','ok'); return redirect(url_for('clinical',patient=pid))


@app.route('/clinical/medication/<int:mid>/status', methods=['POST'])
@perm_required('clinical.view')
def clinical_medication_status(mid):
    m=Q1('SELECT * FROM clinical_medications WHERE id=?',(mid,))
    if not m: raise ApiError('Medication history entry not found.')
    status=request.form.get('status')
    if status not in ('current','stopped','unknown'): raise ApiError('Invalid status.')
    X("UPDATE clinical_medications SET status=?,stopped_on=CASE WHEN ?='stopped' THEN COALESCE(stopped_on,?) ELSE stopped_on END WHERE id=?",(status,status,today(),mid))
    clinical_event(m['party_id'],'medication_history',mid,'medication_status_changed',m['status'],status,'History status updated')
    flash('Medication status updated.','ok'); return redirect(url_for('clinical',patient=m['party_id']))


@app.route('/clinical/patient/<int:pid>/encounter', methods=['POST'])
@perm_required('clinical.view')
def clinical_encounter_add(pid):
    clinical_patient(pid); typ=request.form.get('encounter_type','consultation')
    if typ not in ('consultation','medication-review','counselling','adverse-event-report','referral','other'): raise ApiError('Invalid encounter type.')
    concern=request.form.get('presenting_concern','').strip()[:1000]
    if not concern: raise ApiError('Enter the reason for contact.')
    consent=request.form.get('consent_status','not-recorded')
    if consent not in ('obtained','declined','not-recorded','not-applicable'): raise ApiError('Invalid consent status.')
    fd=request.form.get('followup_date','').strip(); fr=request.form.get('followup_reason','').strip()[:500]
    if fd:
        try: dt.date.fromisoformat(fd)
        except ValueError: raise ApiError('Invalid follow-up date.')
        if not fr: raise ApiError('Enter a reason for the follow-up.')
    checklist={k: request.form.get(k)=='1' for k in ('identity_confirmed','allergies_reviewed','medication_history_reviewed','source_document_reviewed','current_reference_consulted')}
    cur=X("INSERT INTO clinical_encounters(party_id,occurred_at,encounter_type,presenting_concern,patient_report,observations,professional_assessment,action_taken,referral,followup_date,followup_reason,consent_status,review_reference,checklist_json,created_by_id,created_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(pid,now(),typ,concern,request.form.get('patient_report','')[:2000],request.form.get('observations','')[:2000],request.form.get('professional_assessment','')[:3000],request.form.get('action_taken','')[:2000],request.form.get('referral','')[:1000],fd or None,fr,consent,request.form.get('review_reference','')[:300],__import__('json').dumps(checklist),g.user['id'],g.user['username']))
    eid=cur.lastrowid
    if fd and fr: X("INSERT INTO clinical_followups(party_id,encounter_id,due_date,reason,status,created_at,created_by_id) VALUES(?,?,?,?,?,?,?)",(pid,eid,fd,fr,'open',now(),g.user['id']))
    clinical_event(pid,'encounter',eid,'encounter_created',None,'draft','Saved for independent review'); audit('clinical encounter created','patient #%s encounter #%s' % (pid,eid))
    flash('Encounter saved as a draft. A different authorized reviewer must review it.','ok'); return redirect(url_for('clinical',patient=pid))


@app.route('/clinical/encounter/<int:eid>/review', methods=['POST'])
@perm_required('clinical.review')
def clinical_encounter_review(eid):
    e=Q1('SELECT * FROM clinical_encounters WHERE id=?',(eid,))
    if not e: raise ApiError('Encounter not found.')
    if e['created_by_id']==g.user['id']: raise ApiError('A different authorized reviewer must review an encounter you created.')
    if e['review_status']=='reviewed': raise ApiError('This encounter has already been reviewed.')
    reason=request.form.get('review_reference','').strip()[:300]
    if not reason: raise ApiError('Enter the clinical reference or source used for review.')
    checklist=__import__('json').loads(e['checklist_json'] or '{}')
    required=('identity_confirmed','allergies_reviewed','medication_history_reviewed','source_document_reviewed')
    if not all(checklist.get(k) is True for k in required): raise ApiError('Complete the patient identity, allergy, medication-history and source-document checks before review.')
    if not (e['professional_assessment'] or '').strip() and not (e['action_taken'] or '').strip(): raise ApiError('The encounter needs a professional assessment or action before review.')
    X("UPDATE clinical_encounters SET review_status='reviewed',review_reference=?,reviewed_by_id=?,reviewed_by=?,reviewed_at=? WHERE id=?",(reason,g.user['id'],g.user['username'],now(),eid))
    clinical_event(e['party_id'],'encounter',eid,'encounter_reviewed','draft','reviewed','Independent professional review recorded'); audit('clinical encounter reviewed','encounter #%s' % eid)
    flash('Independent encounter review recorded.','ok'); return redirect(url_for('clinical',patient=e['party_id']))


@app.route('/clinical/patient/<int:pid>/prescription', methods=['POST'])
@perm_required('clinical.view')
def clinical_prescription_add(pid):
    clinical_patient(pid)
    medicine=request.form.get('medicine_text','').strip()[:1000]
    if not medicine: raise ApiError('Enter the prescribed medicine details.')
    try: refills=max(0,min(20,int(request.form.get('refills') or 0)))
    except ValueError: raise ApiError('Enter a valid refill count.')
    interval=request.form.get('refill_interval_days',type=int) or 30
    due=request.form.get('next_refill_date','').strip()
    if interval<1 or interval>365: raise ApiError('Refill interval must be between 1 and 365 days.')
    if due:
        try: dt.date.fromisoformat(due)
        except ValueError: raise ApiError('Enter a valid next refill due date.')
    expires=request.form.get('expires_on','').strip()
    if expires:
        try: dt.date.fromisoformat(expires)
        except ValueError: raise ApiError('Enter a valid prescription expiry date.')
    cur=X("INSERT INTO clinical_prescriptions(party_id,rx_number,prescriber,prescribed_on,medicine_text,directions,quantity,refills,status,notes,created_by_id,created_at,expires_on,refill_interval_days) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(pid,request.form.get('rx_number','')[:100],request.form.get('prescriber','')[:180],request.form.get('prescribed_on') or None,medicine,request.form.get('directions','')[:1000],request.form.get('quantity','')[:100],refills,'received',request.form.get('notes','')[:1000],g.user['id'],now(),expires or None,interval))
    if refills>0:
        X('INSERT INTO clinical_refill_plans(prescription_id,interval_days,next_due,refills_remaining,status,updated_at,updated_by_id) VALUES(?,?,?,?,?,?,?)',cur.lastrowid,interval,due or None,refills,'active',now(),g.user['id'])
    clinical_event(pid,'prescription',cur.lastrowid,'prescription_received',None,'received','Prescription record entered')
    audit('clinical prescription received','patient #%s prescription #%s'%(pid,cur.lastrowid))
    flash('Prescription record saved in the queue.','ok'); return redirect(url_for('clinical',patient=pid))


@app.route('/clinical/prescription/<int:rid>/<action>', methods=['POST'])
@perm_required('clinical.view')
def clinical_prescription_action(rid, action):
    r=Q1('SELECT * FROM clinical_prescriptions WHERE id=?',(rid,))
    if not r: raise ApiError('Prescription record not found.')
    if action=='fill' and r['status']=='received':
        X("UPDATE clinical_prescriptions SET status='filled' WHERE id=?",(rid,)); nxt='filled'
    elif action=='verify' and r['status']=='filled':
        if not has('clinical.review'): abort(403)
        if r['created_by_id']==g.user['id']: raise ApiError('A different authorized reviewer must verify this prescription.')
        X("UPDATE clinical_prescriptions SET status='verified',verified_by_id=? WHERE id=?",(g.user['id'],rid)); nxt='verified'
    elif action=='handover' and r['status']=='verified':
        X("UPDATE clinical_prescriptions SET status='handed_over',handed_over_at=? WHERE id=?",(now(),rid)); nxt='handed_over'
    elif action=='cancel' and r['status'] in ('received','filled','verified'):
        X("UPDATE clinical_prescriptions SET status='cancelled' WHERE id=?",(rid,)); nxt='cancelled'
    else: raise ApiError('That prescription action is not available in its current status.')
    clinical_event(r['party_id'],'prescription',rid,'prescription_'+action,r['status'],nxt,'Workflow status changed')
    audit('clinical prescription '+action,'prescription #%s'%rid)
    flash('Prescription status updated to '+nxt+'.','ok'); return redirect(url_for('clinical',patient=r['party_id']))


@app.route('/clinical/patient/<int:pid>/vitals', methods=['POST'])
@perm_required('clinical.view')
def clinical_vitals_add(pid):
    clinical_patient(pid)
    def optional_float(key, low, high):
        raw=request.form.get(key,'').strip()
        if not raw: return None
        try: value=float(raw)
        except ValueError: raise ApiError('Enter a valid number for '+key.replace('_',' ')+'.')
        if not low <= value <= high: raise ApiError('The value for '+key.replace('_',' ')+' is outside the accepted recording range.')
        return value
    height=optional_float('height_cm',30,250)
    weight=optional_float('weight_kg',0.2,500)
    temp=optional_float('temperature_c',25,45)
    spo2=optional_float('oxygen_saturation',1,100)
    glucose=optional_float('glucose_value',0.1,2000)
    def optional_int(key, low, high):
        v=optional_float(key,low,high)
        return int(v) if v is not None else None
    systolic=optional_int('systolic_bp',40,300)
    diastolic=optional_int('diastolic_bp',20,200)
    pulse=optional_int('pulse_bpm',20,250)
    resp=optional_int('respiratory_rate',4,80)
    if systolic is not None and diastolic is not None and systolic <= diastolic:
        raise ApiError('Recorded systolic value must be greater than recorded diastolic value.')
    measured=request.form.get('measured_at','').strip() or now()
    # Accept local datetime-local values only; do not infer or alter a reading.
    try:
        if len(measured)==16: dt.datetime.strptime(measured,'%Y-%m-%dT%H:%M')
        else: dt.datetime.strptime(measured,'%Y-%m-%d %H:%M:%S')
    except ValueError: raise ApiError('Enter a valid measurement date and time.')
    source=request.form.get('source','measured-in-pharmacy')
    if source not in ('measured-in-pharmacy','patient-reported','caregiver-reported','external-record'):
        raise ApiError('Choose a valid measurement source.')
    cur=X("""INSERT INTO clinical_vitals(party_id,measured_at,height_cm,weight_kg,temperature_c,systolic_bp,diastolic_bp,pulse_bpm,respiratory_rate,oxygen_saturation,glucose_value,glucose_unit,measurement_context,source,note,recorded_by_id,recorded_by)
             VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
          pid,measured,height,weight,temp,systolic,diastolic,pulse,resp,spo2,glucose,
          request.form.get('glucose_unit','mmol/L')[:20],
          request.form.get('measurement_context','')[:120],source,
          request.form.get('note','')[:1000],g.user['id'],g.user['username'])
    clinical_event(pid,'vitals',cur.lastrowid,'vitals_recorded',None,'recorded','Source: '+source)
    audit('clinical vitals recorded','patient #%s vitals #%s'%(pid,cur.lastrowid))
    flash('Observation recorded exactly as entered. Values are not interpreted by NOOR POS.','ok')
    return redirect(url_for('clinical',patient=pid))


@app.route('/clinical/patient/<int:pid>/immunization', methods=['POST'])
@perm_required('clinical.view')
def clinical_immunization_add(pid):
    clinical_patient(pid)
    vaccine=request.form.get('vaccine_name','').strip()[:180]
    if not vaccine: raise ApiError('Enter the vaccine name.')
    date=request.form.get('administered_on','').strip()
    if date:
        try: dt.date.fromisoformat(date)
        except ValueError: raise ApiError('Enter a valid administration date.')
    status=request.form.get('status','reported')
    if status not in ('reported','verified','declined','unknown'):
        raise ApiError('Choose a valid immunization record status.')
    source=request.form.get('source','patient-reported')
    if source not in ('patient-reported','caregiver-reported','vaccination-card','provider-record','other-record'):
        raise ApiError('Choose a valid information source.')
    cur=X("""INSERT INTO clinical_immunizations(party_id,vaccine_name,dose_label,administered_on,provider,lot_number,site,source,status,note,recorded_at,recorded_by_id,recorded_by)
             VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
          pid,vaccine,request.form.get('dose_label','')[:100],date or None,
          request.form.get('provider','')[:180],request.form.get('lot_number','')[:100],
          request.form.get('site','')[:100],source,status,
          request.form.get('note','')[:1000],now(),g.user['id'],g.user['username'])
    clinical_event(pid,'immunization',cur.lastrowid,'immunization_recorded',None,status,'Source: '+source)
    audit('clinical immunization recorded','patient #%s record #%s'%(pid,cur.lastrowid))
    flash('Immunization history recorded. This is a history log, not a vaccine recommendation or schedule.','ok')
    return redirect(url_for('clinical',patient=pid))


@app.route('/clinical/followup/<int:fid>/complete', methods=['POST'])
@perm_required('clinical.view')
def clinical_followup_complete(fid):
    f=Q1('SELECT * FROM clinical_followups WHERE id=?',(fid,))
    if not f: raise ApiError('Follow-up not found.')
    outcome=request.form.get('outcome','').strip()[:1000]
    if not outcome: raise ApiError('Enter the follow-up outcome.')
    X("UPDATE clinical_followups SET status='completed',outcome=?,completed_at=?,completed_by_id=? WHERE id=? AND status='open'",(outcome,now(),g.user['id'],fid))
    clinical_event(f['party_id'],'followup',fid,'followup_completed','open','completed',outcome); audit('clinical follow-up completed','follow-up #%s' % fid)
    flash('Follow-up completed.','ok'); return redirect(url_for('clinical',patient=f['party_id']))


# -------------------------- Workflow completion ----------------------
@app.route('/purchase-orders/<int:oid>/receive', methods=['GET','POST'])
@perm_required('orders.manage')
def purchase_order_receive(oid):
    order=Q1("SELECT o.*,p.name supplier FROM purchase_orders o LEFT JOIN parties p ON p.id=o.party_id WHERE o.id=?",oid)
    if not order: abort(404)
    lines=Q("SELECT l.*,i.name,i.code,(l.qty-l.received_qty) AS outstanding FROM purchase_order_lines l JOIN items i ON i.id=l.item_id WHERE l.order_id=?",oid)
    if request.method=='POST':
        received=[]
        for line in lines:
            qty=num(request.form.get('qty_%s'%line['id']))
            if qty<=0: continue
            if qty>float(line['outstanding'])+1e-9: raise ApiError('Received quantity cannot exceed the outstanding PO quantity for '+line['name'])
            batch_no=request.form.get('batch_%s'%line['id'],'').strip()
            expiry=incoming_expiry(request.form.get('expiry_%s'%line['id']), Q1('SELECT * FROM items WHERE id=?',line['item_id']))
            cost=num(request.form.get('cost_%s'%line['id'],line['cost']))
            if not batch_no: raise ApiError('Enter a batch number for '+line['name'])
            if not expiry: raise ApiError('Enter an expiry date for '+line['name'])
            received.append((line,qty,batch_no,expiry,cost))
        if not received: raise ApiError('Enter at least one received quantity.')
        subtotal=sum(q*c for _,q,_,_,c in received)
        with tx():
            pc=X("INSERT INTO purchases(date,party_id,supplier_inv,user_id,subtotal,discount,total,paid,note,print_style,warehouse_id) VALUES(?,?,?,?,?,0,?,0,?,?,?)",
                 today(),order['party_id'],'PO '+order['po_no'],g.user['id'],r2(subtotal),r2(subtotal),'Received against '+order['po_no'],setting('print_style_purchase'),main_warehouse_id())
            purchase_id=pc.lastrowid
            X("UPDATE purchases SET pur_no=? WHERE id=?",'P%06d'%purchase_id,purchase_id)
            for line,qty,batch_no,expiry,cost in received:
                b=Q1("SELECT id FROM batches WHERE item_id=? AND batch_no=? AND COALESCE(expiry,'')=COALESCE(?,'')",line['item_id'],batch_no,expiry)
                if b:
                    bid=b['id']; X('UPDATE batches SET qty=qty+?,cost=? WHERE id=?',(qty,cost,bid))
                else:
                    bid=X('INSERT INTO batches(item_id,batch_no,expiry,qty,cost) VALUES(?,?,?,?,?)',(line['item_id'],batch_no,expiry,qty,cost)).lastrowid
                warehouse_stock_adjust(bid,qty,main_warehouse_id())
                X('INSERT INTO purchase_lines(purchase_id,item_id,batch_id,qty,cost) VALUES(?,?,?,?,?)',(purchase_id,line['item_id'],bid,qty,cost))
                X('UPDATE purchase_order_lines SET received_qty=received_qty+? WHERE id=?',(qty,line['id']))
                X('UPDATE items SET cost=? WHERE id=?',(cost,line['item_id']))
            still=Q1('SELECT SUM(qty-received_qty) rem FROM purchase_order_lines WHERE order_id=?',oid)['rem'] or 0
            X('UPDATE purchase_orders SET status=? WHERE id=?',('Received' if still<=1e-9 else 'Partially Received',oid))
            ledger_add(order['party_id'],'purchase',purchase_id,credit=r2(subtotal),note='Purchase P%06d against PO %s'%(purchase_id,order['po_no']))
            audit('purchase order received', 'PO %s -> P%06d'%(order['po_no'],purchase_id))
        flash('Delivery received and supplier purchase voucher P%06d posted.'%purchase_id,'ok')
        return redirect(url_for('purchase_view',pid=purchase_id))
    return render_template('purchase_order_receive.html',order=order,lines=lines)

@app.route('/quotations/<int:qid>/convert', methods=['POST'])
@perm_required('quotes.manage')
def quotation_convert(qid):
    quote=Q1('SELECT * FROM quotations WHERE id=?',(qid,))
    if not quote: abort(404)
    if quote['status']=='Converted': raise ApiError('This quotation has already been converted.')
    if quote['valid_until']:
        try:
            if dt.date.fromisoformat(quote['valid_until'])<dt.date.today(): raise ApiError('This quotation has expired.')
        except ValueError: raise ApiError('Quotation has an invalid validity date.')
    lines=Q('SELECT * FROM quotation_lines WHERE quotation_id=?',(qid,))
    if not lines: raise ApiError('Quotation has no item lines.')
    patient=request.form.get('patient','').strip(); doctor=request.form.get('doctor','').strip(); rx_no=request.form.get('rx_no','').strip()
    with tx():
        parts=[]; subtotal=0.0; controlled=False
        for line in lines:
            item=Q1('SELECT * FROM items WHERE id=? AND active=1',(line['item_id'],))
            if not item: raise ApiError('A quoted item is no longer active.')
            if item['controlled'] or item['rx']:
                raise ApiError('%s needs a prescription. Sell it from the Sales screen with the prescription linked.' % item['name'])
            qty=float(line['qty']); price=float(line['price'])
            for bid,take,cost in allocate(item['id'],qty,main_warehouse_id()):
                X('UPDATE batches SET qty=qty-? WHERE id=?',(take,bid))
                warehouse_stock_adjust(bid,-take,main_warehouse_id())
                parts.append((item,bid,take,cost,price)); subtotal+=take*price
        if controlled and not (patient and doctor): raise ApiError('Controlled medicines require patient name and prescriber.')
        subtotal=r2(subtotal); discount=r2(quote['discount'] or 0);
        if discount<0 or discount>subtotal or (subtotal and discount/subtotal*100>num(setting('max_invoice_discount_pct','10'),10)+1e-9 and not has('pos.discount.unlimited')):
            raise ApiError('The quotation discount is above your limit. A manager must convert it.')
        tax_pct=num(setting('tax_pct')); tax=r2((subtotal-discount)*tax_pct/100); total=r2(subtotal-discount+tax)
        cur=X("INSERT INTO sales(date,ts,party_id,user_id,subtotal,discount,tax_pct,tax,total,paid,method,patient,doctor,rx_no,note,print_style,warehouse_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              today(),now(),quote['party_id'],g.user['id'],subtotal,discount,tax_pct,tax,total,total,'cash',patient,doctor,rx_no,'Converted from '+quote['quote_no'],setting('print_style_sale'),main_warehouse_id())
        sid=cur.lastrowid; X('UPDATE sales SET inv_no=? WHERE id=?',('S%06d'%sid,sid))
        for item,bid,qty,cost,price in parts:
            X('INSERT INTO sale_lines(sale_id,item_id,batch_id,qty,price,cost) VALUES(?,?,?,?,?,?)',(sid,item['id'],bid,qty,price,cost))
            if item['controlled']:
                X('INSERT INTO narcotics_log(date,sale_id,item_id,batch_id,qty,patient,doctor,rx_no,user_id) VALUES(?,?,?,?,?,?,?,?,?)',(today(),sid,item['id'],bid,qty,patient,doctor,rx_no,g.user['id']))
        X("UPDATE quotations SET status='Converted' WHERE id=?",(qid,))
        ledger_add(quote['party_id'],'sale',sid,debit=0,note='Quotation '+quote['quote_no']+' converted')
        cash_add('sale',total,quote['party_id'],'S%06d'%sid)
        audit('quotation converted',quote['quote_no']+' -> S%06d'%sid)
    flash('Quotation converted to sales invoice S%06d.'%sid,'ok')
    return redirect(url_for('sale_view',sid=sid))

# ----------------------- Pharmacy clinical service modules -----------------
@app.route('/clinical/services')
@perm_required('clinical.view')
def clinical_services():
    patients=Q("SELECT id,name,phone FROM parties WHERE kind IN ('customer','both','patient') AND active=1 ORDER BY name")
    insurers=Q('SELECT * FROM insurers WHERE active=1 ORDER BY name')
    claims=Q('SELECT c.*,s.inv_no,i.name insurer,p.name patient_name FROM insurance_claims c JOIN sales s ON s.id=c.sale_id JOIN insurers i ON i.id=c.insurer_id LEFT JOIN parties p ON p.id=c.patient_id ORDER BY c.id DESC LIMIT 100')
    docs=Q('SELECT d.*,p.name patient_name,u.username uploader FROM clinical_documents d JOIN parties p ON p.id=d.party_id LEFT JOIN users u ON u.id=d.uploaded_by_id ORDER BY d.id DESC LIMIT 100')
    templates=Q('SELECT * FROM clinical_form_templates WHERE active=1 ORDER BY name')
    filed=Q('SELECT f.*,p.name patient_name FROM clinical_forms_filed f JOIN parties p ON p.id=f.party_id ORDER BY f.id DESC LIMIT 100')
    pills=Q('SELECT * FROM pill_reference ORDER BY name LIMIT 200')
    adverse=Q('SELECT a.*,p.name patient_name,u.username reporter FROM clinical_adverse_events a JOIN parties p ON p.id=a.party_id LEFT JOIN users u ON u.id=a.created_by_id ORDER BY a.id DESC LIMIT 100')
    refill=Q("SELECT r.*,p.name patient_name,cp.rx_number,cp.medicine_text FROM clinical_refill_plans r JOIN clinical_prescriptions cp ON cp.id=r.prescription_id JOIN parties p ON p.id=cp.party_id WHERE r.status='active' ORDER BY r.next_due LIMIT 100")
    rx_records=Q("SELECT cp.id,cp.rx_number,cp.medicine_text,p.name patient_name FROM clinical_prescriptions cp JOIN parties p ON p.id=cp.party_id ORDER BY cp.id DESC LIMIT 200")
    return render_template('clinical_services.html',patients=patients,insurers=insurers,claims=claims,docs=docs,templates=templates,filed=filed,pills=pills,adverse=adverse,refill=refill,rx_records=rx_records)

@app.route('/clinical/insurers', methods=['POST'])
@perm_required('clinical.review')
def clinical_insurer_add():
    name=request.form.get('name','').strip()
    if not name: raise ApiError('Insurer name is required.')
    X('INSERT INTO insurers(name,phone) VALUES(?,?)',(name,request.form.get('phone','').strip()[:80]))
    audit('clinical insurer added',name); flash('Insurer saved.','ok'); return redirect(url_for('clinical_services'))

@app.route('/clinical/claims', methods=['POST'])
@perm_required('clinical.view')
def clinical_claim_add():
    sale=Q1('SELECT * FROM sales WHERE id=?',(request.form.get('sale_id',type=int),))
    insurer_id=request.form.get('insurer_id',type=int)
    insurer=Q1('SELECT * FROM insurers WHERE id=? AND active=1',(insurer_id,))
    amount=num(request.form.get('amount'))
    if not sale or not insurer or amount<=0 or amount>float(sale['total'])+0.01: raise ApiError('Choose a valid invoice, insurer and claim amount not exceeding the invoice total.')
    X('INSERT INTO insurance_claims(sale_id,patient_id,insurer_id,policy_no,member_name,amount,status,notes,created_at,updated_at,created_by_id) VALUES(?,?,?,?,?,? ,\'pending\',?,?,?,?)',
      sale['id'],sale['party_id'],insurer_id,request.form.get('policy_no','')[:120],request.form.get('member_name','')[:180],r2(amount),request.form.get('notes','')[:1000],now(),now(),g.user['id'])
    audit('insurance claim created','sale %s / insurer %s'%(sale['inv_no'],insurer['name']))
    flash('Insurance claim recorded as pending.','ok'); return redirect(url_for('clinical_services'))

@app.route('/clinical/claims/<int:cid>/<action>', methods=['POST'])
@perm_required('clinical.review')
def clinical_claim_action(cid,action):
    claim=Q1('SELECT * FROM insurance_claims WHERE id=?',(cid,))
    if not claim: abort(404)
    if action=='submit' and claim['status']=='pending': status='submitted'; paid=claim['paid_amount'] or 0
    elif action=='paid' and claim['status'] in ('submitted','pending'):
        paid=num(request.form.get('paid_amount'))
        if paid<=0 or paid>claim['amount']+0.01: raise ApiError('Enter a valid insurer payment amount.')
        status='paid'
    elif action=='denied' and claim['status'] in ('pending','submitted'): status='denied'; paid=claim['paid_amount'] or 0
    else: raise ApiError('This claim action is not available in its current status.')
    X('UPDATE insurance_claims SET status=?,paid_amount=?,updated_at=? WHERE id=?',(status,paid,now(),cid))
    audit('insurance claim '+status,'claim #%s'%cid); flash('Claim updated to '+status+'.','ok'); return redirect(url_for('clinical_services'))

ALLOWED_CLINICAL_FILES={'.pdf','.png','.jpg','.jpeg'}
@app.route('/clinical/document/<int:pid>', methods=['POST'])
@perm_required('clinical.view')
def clinical_document_upload(pid):
    clinical_patient(pid)
    file=request.files.get('file')
    if not file or not file.filename: raise ApiError('Choose a PDF or image attachment.')
    original=secure_filename(file.filename)
    ext=os.path.splitext(original)[1].lower()
    if ext not in ALLOWED_CLINICAL_FILES: raise ApiError('Only PDF, PNG and JPG clinical attachments are allowed.')
    payload=file.read(12*1024*1024+1)
    if len(payload)>12*1024*1024: raise ApiError('Attachment exceeds 12 MB.')
    if not payload: raise ApiError('The selected file is empty.')
    folder=os.path.join(DATA,'clinical_documents'); os.makedirs(folder,exist_ok=True)
    stored=secrets.token_hex(18)+ext
    with open(os.path.join(folder,stored),'wb') as handle: handle.write(payload)
    X('INSERT INTO clinical_documents(party_id,title,category,original_name,stored_name,mime_type,size_bytes,uploaded_at,uploaded_by_id) VALUES(?,?,?,?,?,?,?,?,?)',
      pid,request.form.get('title','').strip()[:180] or original,request.form.get('category','record')[:60],original,stored,mimetypes.guess_type(original)[0] or 'application/octet-stream',len(payload),now(),g.user['id'])
    clinical_event(pid,'document',Q1('SELECT last_insert_rowid() id')['id'],'document_uploaded',None,'stored','Private clinical attachment saved')
    audit('clinical document uploaded','patient #%s / %s'%(pid,original)); flash('Clinical attachment saved privately.','ok'); return redirect(url_for('clinical',patient=pid))

@app.route('/clinical/document/<int:docid>/download')
@perm_required('clinical.view')
def clinical_document_download(docid):
    doc=Q1('SELECT * FROM clinical_documents WHERE id=?',(docid,))
    if not doc: abort(404)
    folder=os.path.join(DATA,'clinical_documents'); path=os.path.join(folder,doc['stored_name'])
    if not os.path.isfile(path): abort(404)
    audit('clinical document accessed','document #%s'%docid)
    return send_file(path,as_attachment=True,download_name=doc['original_name'],mimetype=doc['mime_type'])

@app.route('/clinical/forms/templates', methods=['POST'])
@perm_required('clinical.review')
def clinical_form_template_add():
    name=request.form.get('name','').strip(); body=request.form.get('body','').strip()
    if not name or not body: raise ApiError('Template name and body are required.')
    X('INSERT INTO clinical_form_templates(name,body,created_at,created_by_id) VALUES(?,?,?,?)',(name[:120],body[:12000],now(),g.user['id']))
    audit('clinical form template added',name); flash('Clinical form template saved.','ok'); return redirect(url_for('clinical_services'))

@app.route('/clinical/forms/file', methods=['POST'])
@perm_required('clinical.view')
def clinical_form_file():
    pid=request.form.get('patient_id',type=int); clinical_patient(pid)
    template_id=request.form.get('template_id',type=int)
    template=Q1('SELECT * FROM clinical_form_templates WHERE id=? AND active=1',(template_id,))
    body=request.form.get('body','').strip() or (template['body'] if template else '')
    if not body: raise ApiError('Choose a template or enter the clinical form content.')
    X('INSERT INTO clinical_forms_filed(party_id,template_name,body,filed_at,filed_by_id) VALUES(?,?,?,?,?)',(pid,template['name'] if template else 'Custom form',body[:16000],now(),g.user['id']))
    audit('clinical form filed','patient #%s'%pid); flash('Clinical form filed to patient record.','ok'); return redirect(url_for('clinical_services'))

@app.route('/clinical/pills', methods=['POST'])
@perm_required('clinical.review')
def clinical_pill_add():
    name=request.form.get('name','').strip()
    if not name: raise ApiError('Medicine / pill reference name is required.')
    X('INSERT INTO pill_reference(name,generic,strength,form,imprint,description,source,updated_at,updated_by_id) VALUES(?,?,?,?,?,?,?,?,?)',
      name[:180],request.form.get('generic','')[:180],request.form.get('strength','')[:100],request.form.get('form','')[:100],request.form.get('imprint','')[:100],request.form.get('description','')[:1000],request.form.get('source','')[:300],now(),g.user['id'])
    audit('pill reference added',name); flash('Pill reference entry saved. Verify product identity against the packaging; this catalogue does not identify unknown pills automatically.','ok'); return redirect(url_for('clinical_services'))

@app.route('/clinical/adverse-event/<int:pid>', methods=['POST'])
@perm_required('clinical.view')
def clinical_adverse_event_add(pid):
    clinical_patient(pid); reaction=request.form.get('reaction','').strip()
    if not reaction: raise ApiError('Describe the reported reaction.')
    item_id=request.form.get('item_id',type=int) or None
    if item_id and not Q1('SELECT id FROM items WHERE id=?',(item_id,)): raise ApiError('Selected product was not found.')
    X('INSERT INTO clinical_adverse_events(party_id,item_id,reported_on,suspected_product,reaction,seriousness,action_taken,outcome,status,created_by_id) VALUES(?,?,?,?,?,?,?,?,?,?)',
      pid,today(),item_id,request.form.get('suspected_product','')[:180],reaction[:2000],request.form.get('seriousness','unknown'),request.form.get('action_taken','')[:1200],request.form.get('outcome','')[:1000],'reported',g.user['id'])
    clinical_event(pid,'adverse_event',Q1('SELECT last_insert_rowid() id')['id'],'adverse_event_reported',None,'reported','Report only; no causality assessment')
    audit('adverse event reported','patient #%s'%pid); flash('Adverse event report recorded for pharmacist review.','ok'); return redirect(url_for('clinical_services'))

@app.route('/clinical/adverse-event/<int:eid>/review', methods=['POST'])
@perm_required('clinical.review')
def clinical_adverse_event_review(eid):
    event=Q1('SELECT * FROM clinical_adverse_events WHERE id=?',(eid,))
    if not event: abort(404)
    if event['created_by_id']==g.user['id']: raise ApiError('A different authorized reviewer must review this report.')
    X("UPDATE clinical_adverse_events SET status='reviewed',reviewed_by_id=?,reviewed_at=? WHERE id=?",(g.user['id'],now(),eid))
    clinical_event(event['party_id'],'adverse_event',eid,'adverse_event_reviewed','reported','reviewed','Independent review recorded')
    audit('adverse event reviewed','event #%s'%eid); flash('Adverse event report independently reviewed.','ok'); return redirect(url_for('clinical_services'))

@app.route('/clinical/prescription/<int:rid>/refill-plan', methods=['POST'])
@perm_required('clinical.view')
def clinical_refill_plan_save(rid):
    rx=Q1('SELECT * FROM clinical_prescriptions WHERE id=?',(rid,))
    if not rx: abort(404)
    days=request.form.get('interval_days',type=int) or 30
    remaining=request.form.get('refills_remaining',type=int)
    due=request.form.get('next_due','').strip()
    if days<1 or days>365 or remaining is None or remaining<0 or remaining>20: raise ApiError('Enter a refill interval from 1–365 days and 0–20 remaining refills.')
    if due:
        try: dt.date.fromisoformat(due)
        except ValueError: raise ApiError('Enter a valid next refill due date.')
    existing=Q1('SELECT id FROM clinical_refill_plans WHERE prescription_id=?',(rid,))
    if existing:
        X('UPDATE clinical_refill_plans SET interval_days=?,next_due=?,refills_remaining=?,status=?,updated_at=?,updated_by_id=? WHERE id=?',(days,due or None,remaining,'active' if remaining else 'complete',now(),g.user['id'],existing['id']))
    else:
        X('INSERT INTO clinical_refill_plans(prescription_id,interval_days,next_due,refills_remaining,status,updated_at,updated_by_id) VALUES(?,?,?,?,?,?,?)',(rid,days,due or None,remaining,'active' if remaining else 'complete',now(),g.user['id']))
    audit('clinical refill plan saved','prescription #%s'%rid); flash('Refill reminder schedule saved. It does not authorize automatic dispensing.','ok'); return redirect(url_for('clinical_services'))


# ------------------------------------------------------------ Workflow add-on
DENOMINATIONS = (5000, 1000, 500, 100, 75, 50, 20, 10, 5, 2, 1)
DASHBOARD_METRICS = {
    'today_sales':'Today sales', 'month_sales':'Month-to-date sales', 'cash_balance':'Cash book balance',
    'low':'Low-stock items', 'exp30':'Expiring in 30 days', 'expired':'Expired stock',
    'receivable':'Customer receivables', 'payable':'Supplier payables'
}

def _denomination_count(prefix):
    counts={}; total=0.0
    for value in DENOMINATIONS:
        count=request.form.get(f'{prefix}_{value}',type=int) or 0
        if count<0 or count>100000: raise ApiError('Cash denomination counts must be between 0 and 100,000.')
        counts[str(value)]=count; total += value*count
    return counts, r2(total)

@app.route('/pos-counters', methods=['GET','POST'])
@perm_required('pos.counter.manage')
def pos_counters():
    if request.method=='POST':
        action=request.form.get('action')
        if action=='add':
            name=request.form.get('name','').strip(); location=request.form.get('location','').strip()
            if not name: raise ApiError('Counter name is required.')
            X('INSERT INTO pos_counters(name,location,created_at) VALUES(?,?,?)',(name,location,now()))
            audit('POS counter created',name); flash('POS counter created.','ok')
        elif action=='open':
            counter_id=request.form.get('counter_id',type=int)
            counter=Q1('SELECT * FROM pos_counters WHERE id=? AND active=1',(counter_id,))
            if not counter: raise ApiError('Choose an active POS counter.')
            if Q1("SELECT id FROM pos_counter_sessions WHERE user_id=? AND status='Open'",g.user['id']):
                raise ApiError('You already have an open till session. Close it before opening another.')
            if Q1("SELECT id FROM pos_counter_sessions WHERE counter_id=? AND status='Open'",counter_id):
                raise ApiError('This counter is already open by another operator.')
            counts,total=_denomination_count('open')
            with tx():
                X('INSERT INTO pos_counter_sessions(counter_id,user_id,opened_at,opening_cash,opening_denominations,status) VALUES(?,?,?,?,?,\'Open\')',counter_id,g.user['id'],now(),total,json.dumps(counts))
                audit('POS till opened',f"{counter['name']} opening cash {total:.2f}")
            flash(f"Till opened. Opening cash: {total:,.2f}",'ok')
        elif action=='close':
            sid=request.form.get('session_id',type=int)
            sess=Q1("SELECT * FROM pos_counter_sessions WHERE id=? AND user_id=? AND status='Open'",sid,g.user['id'])
            if not sess: raise ApiError('Open till session not found for this user.')
            counts,total=_denomination_count('close')
            cashmov=Q1('SELECT COALESCE(SUM(amount),0) amount FROM cash_book WHERE counter_session_id=?',(sid,))['amount'] or 0
            expected=r2(sess['opening_cash']+cashmov); variance=r2(total-expected)
            X("UPDATE pos_counter_sessions SET status='Closed',closed_at=?,closing_cash=?,expected_cash=?,variance=?,closing_denominations=?,close_note=? WHERE id=?",
              now(),total,expected,variance,json.dumps(counts),request.form.get('close_note','')[:500],sid)
            audit('POS till closed',f"session #{sid}; expected {expected:.2f}; actual {total:.2f}; variance {variance:.2f}")
            flash(f'Till closed. Expected {expected:,.2f}; counted {total:,.2f}; variance {variance:,.2f}.','ok')
        else: raise ApiError('Unknown POS counter action.')
        return redirect(url_for('pos_counters'))
    current=Q1("SELECT s.*,c.name counter_name FROM pos_counter_sessions s JOIN pos_counters c ON c.id=s.counter_id WHERE s.user_id=? AND s.status='Open' ORDER BY s.id DESC LIMIT 1",g.user['id'])
    active=Q('SELECT * FROM pos_counters WHERE active=1 ORDER BY name')
    sessions=Q('SELECT s.*,c.name counter_name,u.username FROM pos_counter_sessions s JOIN pos_counters c ON c.id=s.counter_id JOIN users u ON u.id=s.user_id ORDER BY s.id DESC LIMIT 60')
    return render_template('pos_counters.html',counters=active,current=current,sessions=sessions,denominations=DENOMINATIONS)

@app.route('/api/party-credit/<int:pid>')
@perm_required('pos.sell')
def api_party_credit(pid):
    p=Q1('SELECT id,name FROM parties WHERE id=? AND active=1',(pid,))
    if not p: abort(404)
    balance=party_balance(pid)
    full=Q1('SELECT credit_limit,phone FROM parties WHERE id=?',(pid,))
    info=dict(party=p['name'],available_advance=max(0,r2(-balance)),balance=max(0,balance),credit_limit=float(full['credit_limit'] or 0),
              phone=full['phone'] or '')
    info['credit_available']=max(0,r2(info['credit_limit']-info['balance'])) if info['credit_limit'] else 0
    allergy_rows=Q("SELECT substance,status FROM clinical_allergies WHERE party_id=? AND status IN ('confirmed','unverified') ORDER BY id DESC",(pid,))
    info['allergy_count']=len(allergy_rows)
    if has('clinical.view'):
        info['allergies']=[('%s%s'%(a['substance'],'' if a['status']=='confirmed' else ' (unverified)')) for a in allergy_rows[:6]]
        prof=Q1('SELECT pregnant,age FROM clinical_profiles WHERE party_id=?',(pid,))
        info['pregnant']=bool(prof and prof['pregnant']); info['age']=prof['age'] if prof else None
        info['open_rx']=[dict(id=r['id'],label='%s · %s'%(r['rx_number'] or 'RX #%s'%r['id'],(r['medicine_text'] or '')[:40])) for r in Q("SELECT id,rx_number,medicine_text FROM clinical_prescriptions WHERE party_id=? AND status='verified' ORDER BY id DESC LIMIT 10",(pid,))]
    return jsonify(info)

@app.route('/advance-sales', methods=['GET','POST'])
@perm_required('advance.manage')
def advance_sales():
    if request.method=='POST':
        pid=request.form.get('party_id',type=int); amount=r2(num(request.form.get('amount')))
        party=Q1("SELECT * FROM parties WHERE id=? AND active=1 AND kind IN ('customer','both')",pid)
        if not party: raise ApiError('Select an active customer account.')
        if amount<=0: raise ApiError('Advance amount must be greater than zero.')
        method=request.form.get('method','cash')
        if method not in ('cash','card','mobile'): method='cash'
        with tx():
            cur=X('INSERT INTO advance_vouchers(voucher_no,date,party_id,amount,method,reference,note,user_id) VALUES(NULL,?,?,?,?,?,?,?)',today(),pid,amount,method,request.form.get('reference','')[:100],request.form.get('note','')[:300],g.user['id'])
            voucher='ADV%06d'%cur.lastrowid
            X('UPDATE advance_vouchers SET voucher_no=? WHERE id=?',voucher,cur.lastrowid)
            ledger_add(pid,'advance',cur.lastrowid,credit=amount,note='Customer advance '+voucher)
            if method=='cash': cash_add('advance receipt',amount,pid,voucher,request.form.get('note',''))
            audit('customer advance received',f'{voucher}; customer #{pid}; {amount:.2f}')
        flash('Advance voucher posted. It is now available at checkout for this customer.','ok')
        return redirect(url_for('advance_sales'))
    rows=Q('SELECT a.*,p.name customer,u.username FROM advance_vouchers a JOIN parties p ON p.id=a.party_id JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 200')
    parties=Q("SELECT id,name,phone FROM parties WHERE active=1 AND kind IN ('customer','both') ORDER BY name")
    balances=Q("SELECT p.id,p.name,ROUND(MAX(0,-COALESCE(SUM(l.debit-l.credit),0)),2) available FROM parties p JOIN ledger l ON l.party_id=p.id WHERE p.kind IN ('customer','both') GROUP BY p.id HAVING available>0 ORDER BY p.name")
    return render_template('advance_sales.html',rows=rows,parties=parties,balances=balances)

@app.route('/api/held-sales', methods=['POST'])
@perm_required('pos.hold')
def api_held_sale_create():
    """Save an unfinished till cart. This must never post stock or customer ledger."""
    try:
        d = request.get_json(silent=True)
        if not isinstance(d, dict):
            raise ApiError('The held-sale request was empty or invalid. Reload the sales screen and try again.')
        lines = d.get('lines')
        if not isinstance(lines, list) or not lines or len(lines) > 200:
            raise ApiError('A held sale must contain between 1 and 200 item lines.')

        safe_lines = []
        for idx, line in enumerate(lines, 1):
            if not isinstance(line, dict):
                raise ApiError('Held-sale line %d is invalid.' % idx)
            try:
                item_id = int(line.get('id') or line.get('item_id') or 0)
            except (TypeError, ValueError):
                item_id = 0
            item = Q1('SELECT id FROM items WHERE id=? AND active=1', item_id)
            if not item:
                raise ApiError('A product in held-sale line %d is no longer active. Refresh the item and try again.' % idx)
            pack_qty = num(line.get('packQty'), -1)
            loose_qty = num(line.get('looseQty'), -1)
            pack_size = num(line.get('packSize'), 1)
            discount_pct = num(line.get('discountPct'), 0)
            price = num(line.get('price'), 0)
            stock = num(line.get('stock'), 0)
            if not all(math.isfinite(v) for v in (pack_qty, loose_qty, pack_size, discount_pct, price, stock)):
                raise ApiError('Held-sale quantities or prices must be valid numbers.')
            if pack_qty < 0 or loose_qty < 0 or pack_size <= 0:
                raise ApiError('Held quantities cannot be negative and pack size must be positive.')
            if not 0 <= discount_pct <= 100:
                raise ApiError('Item discount must be between 0 and 100 percent.')
            safe_lines.append({
                'id': item_id,
                'code': str(line.get('code') or '')[:80],
                'barcode': str(line.get('barcode') or '')[:100],
                'name': str(line.get('name') or '')[:180],
                'generic': str(line.get('generic') or '')[:180],
                'unit': str(line.get('unit') or 'pcs')[:40],
                'price': max(0, price),
                'listPrice': num(line.get('listPrice'), price),
                'packSize': pack_size,
                'packQty': pack_qty,
                'looseQty': loose_qty,
                'discountPct': discount_pct,
                'stock': stock,
                'controlled': bool(line.get('controlled')),
                'rx': bool(line.get('rx')),
            })

        party_raw = d.get('party_id')
        try:
            party_id = int(party_raw) if party_raw not in (None, '', 0, '0') else None
        except (TypeError, ValueError):
            raise ApiError('The selected customer is invalid. Please select the customer again.')
        if party_id and not Q1("SELECT id FROM parties WHERE id=? AND active=1 AND kind IN ('customer','both','patient')", party_id):
            raise ApiError('The selected customer is no longer active. Please select another customer.')

        payload = {
            'party_id': party_id,
            'invoiceType': str(d.get('invoiceType') or 'Cash Sale')[:40],
            'method': str(d.get('method') or 'cash')[:30],
            'paid': str(d.get('paid') or '0')[:40],
            'paymentRef': str(d.get('paymentRef') or '')[:120],
            'patient': str(d.get('patient') or '')[:180],
            'doctor': str(d.get('doctor') or '')[:180],
            'rxno': str(d.get('rxno') or '')[:100],
            'rateCategory': str(d.get('rateCategory') or '')[:40],
            'warehouse': str(d.get('warehouse') or '')[:40],
            'printstyle': str(d.get('printstyle') or 'Thermal')[:30],
            'clinicalPrescription': str(d.get('clinicalPrescription') or '')[:40],
            'disc': str(d.get('disc') or '0')[:40],
            'discPct': str(d.get('discPct') or '0')[:40],
            'advanceUsed': str(d.get('advanceUsed') or '0')[:40],
            'lines': safe_lines,
        }
        raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        if len(raw) > 200000:
            raise ApiError('Held sale is too large to store.')

        with tx():
            cur = X("INSERT INTO held_sales(held_no,created_at,updated_at,user_id,party_id,payload_json,status) VALUES(NULL,?,?,?,?,?,'Held')",
                    now(), now(), g.user['id'], party_id, raw)
            held_no = 'H%06d' % cur.lastrowid
            X('UPDATE held_sales SET held_no=? WHERE id=?', held_no, cur.lastrowid)
            audit('sale held', held_no)
        return jsonify(ok=True, id=cur.lastrowid, held_no=held_no), 201
    except ApiError:
        raise
    except sqlite3.Error:
        app.logger.exception('Database error while saving held sale')
        return jsonify(error='The database could not save this held sale. Check that the NOOR POS data folder is writable, then retry. The server log contains the exact database error.'), 500
    except Exception:
        app.logger.exception('Unexpected error while saving held sale')
        return jsonify(error='NOOR POS encountered an unexpected error while holding this sale. The server log contains the exact error.'), 500

@app.route('/held-sales')
@perm_required('pos.hold')
def held_sales():
    rows=Q("SELECT h.*,p.name customer,COALESCE(u.username,'(removed user)') username FROM held_sales h LEFT JOIN parties p ON p.id=h.party_id LEFT JOIN users u ON u.id=h.user_id WHERE h.status='Held' AND (h.user_id=? OR ?='Admin') ORDER BY h.id DESC",g.user['id'],g.user['role'])
    return render_template('held_sales.html',rows=rows)

@app.route('/api/held-sales/<int:hid>/complete',methods=['POST'])
@perm_required('pos.hold')
def held_sale_complete(hid):
    row=Q1("SELECT * FROM held_sales WHERE id=? AND status='Held'",hid)
    if not row or (row['user_id']!=g.user['id'] and g.user['role']!='Admin'): abort(404)
    X("UPDATE held_sales SET status='Converted',updated_at=? WHERE id=?",now(),hid)
    audit('held sale converted',row['held_no'])
    return jsonify(ok=True)

@app.route('/held-sales/<int:hid>/load')
@perm_required('pos.hold')
def held_sale_load(hid):
    row=Q1("SELECT * FROM held_sales WHERE id=? AND status='Held'",hid)
    if not row or (row['user_id']!=g.user['id'] and g.user['role']!='Admin'): abort(404)
    return redirect(url_for('pos',held=hid))

@app.route('/held-sales/<int:hid>/void',methods=['POST'])
@perm_required('pos.hold')
def held_sale_void(hid):
    row=Q1("SELECT * FROM held_sales WHERE id=? AND status='Held'",hid)
    if not row or (row['user_id']!=g.user['id'] and g.user['role']!='Admin'): abort(404)
    X("UPDATE held_sales SET status='Voided',updated_at=? WHERE id=?",now(),hid)
    audit('held sale voided',row['held_no']); flash('Held sale voided. No stock or account posting was made.','ok')
    return redirect(url_for('held_sales'))

@app.route('/item-discounts',methods=['GET','POST'])
@perm_required('items.edit')
def item_discounts():
    if request.method=='POST':
        category=request.form.get('category','').strip(); manufacturer=request.form.get('manufacturer','').strip()
        item_group=request.form.get('item_group','').strip(); season=request.form.get('season','').strip()
        pct=num(request.form.get('discount_pct')); start=request.form.get('start_date') or None; end=request.form.get('end_date') or None
        if not any((category,manufacturer,item_group,season)): raise ApiError('Choose at least one item filter.')
        if pct<=0 or pct>100: raise ApiError('Discount must be between 0.01 and 100 percent.')
        if start and end and end<start: raise ApiError('End date cannot be earlier than start date.')
        rows=Q("SELECT id,name FROM items WHERE active=1 AND (?='' OR category=?) AND (?='' OR manufacturer=?) AND (?='' OR item_group=?) AND (?='' OR season=?)",category,category,manufacturer,manufacturer,item_group,item_group,season,season)
        if not rows: raise ApiError('No active products match those filters.')
        with tx():
            for row in rows:
                X('INSERT INTO item_discounts(item_id,discount_pct,start_date,end_date,active) VALUES(?,?,?,?,1)',row['id'],pct,start,end)
            audit('bulk item discount applied',f'{pct:.2f}% to {len(rows)} items; category={category}; manufacturer={manufacturer}; group={item_group}; season={season}')
        flash(f'Discount scheduled for {len(rows)} matching items.','ok')
        return redirect(url_for('item_discounts'))
    categories=Q("SELECT DISTINCT category FROM items WHERE active=1 AND COALESCE(category,'')<>'' ORDER BY category")
    manufacturers=Q("SELECT DISTINCT manufacturer FROM items WHERE active=1 AND COALESCE(manufacturer,'')<>'' ORDER BY manufacturer")
    groups=Q("SELECT DISTINCT item_group FROM items WHERE active=1 AND COALESCE(item_group,'')<>'' ORDER BY item_group")
    seasons=Q("SELECT DISTINCT season FROM items WHERE active=1 AND COALESCE(season,'')<>'' ORDER BY season")
    rows=Q('SELECT d.*,i.name item_name,i.category,i.manufacturer,i.item_group,i.season FROM item_discounts d JOIN items i ON i.id=d.item_id ORDER BY d.id DESC LIMIT 250')
    return render_template('item_discounts.html',categories=categories,manufacturers=manufacturers,groups=groups,seasons=seasons,rows=rows)

@app.route('/item-discounts/<int:did>/toggle',methods=['POST'])
@perm_required('items.edit')
def item_discount_toggle(did):
    row=Q1('SELECT * FROM item_discounts WHERE id=?',(did,))
    if not row: abort(404)
    X('UPDATE item_discounts SET active=? WHERE id=?',(0 if row['active'] else 1,did))
    audit('item promotion toggled',f"promotion #{did} active={0 if row['active'] else 1}")
    return redirect(url_for('item_discounts'))

@app.route('/opening-stock',methods=['GET','POST'])
@perm_required('opening_stock.manage')
def opening_stock():
    if request.method=='POST':
        item_id=request.form.get('item_id',type=int); warehouse_id=request.form.get('warehouse_id',type=int) or main_warehouse_id()
        qty=num(request.form.get('qty')); cost=r2(num(request.form.get('cost'))); batch_no=request.form.get('batch_no','').strip() or 'OPENING'
        item=Q1('SELECT * FROM items WHERE id=? AND active=1',(item_id,))
        if not item: raise ApiError('Choose an active item.')
        if qty<=0: raise ApiError('Opening quantity must be greater than zero.')
        if not Q1('SELECT id FROM warehouses WHERE id=? AND active=1',(warehouse_id,)): raise ApiError('Choose an active warehouse.')
        expiry=incoming_expiry(request.form.get('expiry',''), item)
        with tx():
            cur=X('INSERT INTO opening_stock_vouchers(voucher_no,date,warehouse_id,note,total_qty,total_cost,user_id) VALUES(NULL,?,?,?,?,?,?)',today(),warehouse_id,request.form.get('note','')[:300],qty,r2(qty*cost),g.user['id'])
            no='OS%06d'%cur.lastrowid; X('UPDATE opening_stock_vouchers SET voucher_no=? WHERE id=?',no,cur.lastrowid)
            bid=X('INSERT INTO batches(item_id,batch_no,expiry,qty,cost) VALUES(?,?,?,?,?)',item_id,batch_no,expiry,qty,cost).lastrowid
            warehouse_stock_adjust(bid,qty,warehouse_id)
            X('INSERT INTO opening_stock_lines(voucher_id,item_id,batch_id,qty,cost) VALUES(?,?,?,?,?)',cur.lastrowid,item_id,bid,qty,cost)
            X('INSERT INTO stock_adjustments(date,user_id,item_id,batch_id,qty_change,reason,warehouse_id) VALUES(?,?,?,?,?,?,?)',today(),g.user['id'],item_id,bid,qty,'Opening Stock Voucher '+no,warehouse_id)
            audit('opening stock posted',f'{no}; item #{item_id}; quantity {qty:g}')
        flash(f'Opening stock voucher {no} posted. Inventory has been updated.','ok')
        return redirect(url_for('opening_stock'))
    rows=Q('SELECT v.*,w.name warehouse,u.username FROM opening_stock_vouchers v JOIN warehouses w ON w.id=v.warehouse_id JOIN users u ON u.id=v.user_id ORDER BY v.id DESC LIMIT 100')
    return render_template('opening_stock.html',rows=rows,items=[],warehouses=Q('SELECT id,name FROM warehouses WHERE active=1 ORDER BY name'))

@app.route('/team-chat',methods=['GET','POST'])
@perm_required('chat.use')
def team_chat():
    if request.method=='POST':
        body=request.form.get('body','').strip(); recipient=request.form.get('recipient_id',type=int) or None
        if not body: raise ApiError('Enter a message.')
        if len(body)>2000: raise ApiError('Message must be 2,000 characters or fewer.')
        if recipient and not Q1('SELECT id FROM users WHERE id=? AND active=1',(recipient,)): raise ApiError('Recipient not found.')
        X('INSERT INTO team_messages(sender_id,recipient_id,body,created_at) VALUES(?,?,?,?)',g.user['id'],recipient,body,now())
        audit('team message sent','to '+(str(recipient) if recipient else 'all staff'))
        return redirect(url_for('team_chat'))
    X('UPDATE team_messages SET read_at=? WHERE recipient_id=? AND read_at IS NULL',(now(),g.user['id']))
    messages=Q("SELECT m.*,s.username sender_name,r.username recipient_name FROM team_messages m JOIN users s ON s.id=m.sender_id LEFT JOIN users r ON r.id=m.recipient_id WHERE m.recipient_id IS NULL OR m.recipient_id=? OR m.sender_id=? ORDER BY m.id DESC LIMIT 150",g.user['id'],g.user['id'])
    staff=Q('SELECT id,username,role FROM users WHERE active=1 AND id<>? ORDER BY username',g.user['id'])
    return render_template('team_chat.html',messages=messages,staff=staff)

@app.route('/dashboard-designer',methods=['GET','POST'])
@perm_required('dashboard.design')
def dashboard_designer():
    if request.method=='POST':
        selected=[x for x in request.form.getlist('metric') if x in DASHBOARD_METRICS]
        if not selected: raise ApiError('Select at least one dashboard metric.')
        X('INSERT INTO dashboard_preferences(user_id,visible_metrics,updated_at) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET visible_metrics=excluded.visible_metrics,updated_at=excluded.updated_at',g.user['id'],json.dumps(selected),now())
        audit('dashboard layout saved',','.join(selected)); flash('Your dashboard widget selection was saved.','ok')
        return redirect(url_for('dashboard'))
    pref=Q1('SELECT visible_metrics FROM dashboard_preferences WHERE user_id=?',(g.user['id'],))
    try: selected=set(json.loads(pref['visible_metrics'])) if pref else set(DASHBOARD_METRICS)
    except Exception: selected=set(DASHBOARD_METRICS)
    return render_template('dashboard_designer.html',metrics=DASHBOARD_METRICS,selected=selected)

@app.route('/mobile-access')
@login_required
def mobile_access():
    # The original companion updater depended on an external mobile-app distribution endpoint.
    # This local-first replacement documents direct mobile-browser access over the trusted LAN.
    ips=local_ipv4_addresses(); port=int(os.environ.get('NOOR_PORT','5001'))
    return render_template('mobile_access.html',addresses=[f'http://{ip}:{port}' for ip in ips],port=port)

@app.route('/system-check')
@perm_required('settings.manage')
def system_check():
    checks=[]
    try:
        Q1('SELECT 1'); checks.append(('Database connection','PASS','SQLite database is responding.'))
    except Exception as exc: checks.append(('Database connection','FAIL',str(exc)[:180]))
    checks.append(('Database file','PASS' if os.path.isfile(DB_PATH) else 'FAIL',DB_PATH))
    checks.append(('Data backups folder','PASS' if os.path.isdir(os.path.join(DATA,'backups')) else 'FAIL',os.path.join(DATA,'backups')))
    checks.append(('Open till sessions','INFO',str(Q1("SELECT COUNT(*) FROM pos_counter_sessions WHERE status='Open'")[0])))
    checks.append(('LAN addresses','INFO',', '.join(local_ipv4_addresses()) or 'No active IPv4 address detected by this process.'))
    return render_template('system_check.html',checks=checks)


# --------------------------- additional feature modules ---------------------------
@app.route('/negative-stock-sales')
@perm_required('sales.view')
def negative_stock_sales():
    frm=request.args.get('from') or today(); to=request.args.get('to') or today(); q=request.args.get('q','').strip()
    rows=Q('''SELECT s.date,s.inv_no,s.id sale_id,COALESCE(p.name,'Walk-in') customer,i.code,i.name item_name,
                     i.unit,sl.qty sold_qty,sl.price,ROUND(sl.qty*sl.price,2) line_value,
                     (SELECT COALESCE(SUM(b2.qty),0) FROM batches b2 WHERE b2.item_id=i.id) net_stock,
                     u.username salesman
              FROM sale_lines sl JOIN sales s ON s.id=sl.sale_id JOIN items i ON i.id=sl.item_id
              LEFT JOIN parties p ON p.id=s.party_id LEFT JOIN users u ON u.id=s.user_id
              WHERE s.date BETWEEN ? AND ? AND (SELECT COALESCE(SUM(b2.qty),0) FROM batches b2 WHERE b2.item_id=i.id)<0
                AND (?='' OR s.inv_no LIKE ? OR i.name LIKE ? OR i.code LIKE ?)
              ORDER BY s.date DESC,s.id DESC,sl.id DESC LIMIT 1000''',frm,to,q,'%'+q+'%','%'+q+'%','%'+q+'%')
    return render_template('negative_stock_sales.html',rows=rows,frm=frm,to=to,q=q,
                           total=sum(float(r['line_value'] or 0) for r in rows))

@app.route('/jv-sale',methods=['GET','POST'])
@perm_required('jv.sale.manage')
def jv_sale():
    if request.method=='POST':
        d=request.form; vdate=(d.get('voucher_date') or today()).strip()
        try: dt.date.fromisoformat(vdate)
        except Exception: raise ApiError('Enter a valid voucher date.')
        cpr=d.get('cpr_no','').strip(); trolley=d.get('trolley_no','').strip()
        customer_id=d.get('customer_id',type=int); vendor_id=d.get('vendor_id',type=int) or None; item_id=d.get('item_id',type=int)
        qty=num(d.get('qty')); sale_rate=num(d.get('sale_rate')); purchase_rate=num(d.get('purchase_rate'))
        tpt=num(d.get('tpt_rate')); road=num(d.get('road_cess_rate'))
        if not cpr or not trolley: raise ApiError('CPR number and trolley number are required.')
        if len(cpr)>80 or len(trolley)>80: raise ApiError('CPR and trolley numbers must be 80 characters or fewer.')
        customer=Q1("SELECT id FROM parties WHERE id=? AND active=1 AND kind IN ('customer','both')",customer_id)
        vendor=Q1("SELECT id FROM parties WHERE id=? AND active=1 AND kind IN ('supplier','both')",vendor_id) if vendor_id else None
        item=Q1('SELECT id FROM items WHERE id=? AND active=1',item_id)
        if not customer or not item: raise ApiError('Choose a valid customer and item.')
        if vendor_id and not vendor: raise ApiError('Choose a valid supplier/vendor.')
        if qty<=0 or min(sale_rate,purchase_rate,tpt,road)<0: raise ApiError('Quantity must be positive and all rates must be zero or greater.')
        maunds=qty/40.0
        net_sale=r2(maunds*sale_rate-maunds*tpt-maunds*road) if sale_rate else 0
        net_purchase=r2(maunds*purchase_rate-maunds*tpt-maunds*road) if purchase_rate else 0
        with tx():
            cur=X('''INSERT INTO jv_sale_entries(voucher_date,cpr_no,trolley_no,customer_id,vendor_id,item_id,qty,sale_rate,purchase_rate,tpt_rate,road_cess_rate,maunds,net_sale_amount,net_purchase_amount,user_id,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                  vdate,cpr,trolley,customer_id,vendor_id,item_id,qty,sale_rate,purchase_rate,tpt,road,maunds,net_sale,net_purchase,g.user['id'],now())
            audit('JV Sale entry posted',f'JV{cur.lastrowid:06d}; CPR {cpr}; trolley {trolley}; qty {qty:g}')
        flash(f'JV Sale entry JV{cur.lastrowid:06d} saved. This register does not post stock or customer/supplier ledgers.','ok')
        return redirect(url_for('jv_sale'))
    frm=request.args.get('from') or today(); to=request.args.get('to') or today(); q=request.args.get('q','').strip()
    rows=Q('''SELECT j.*,c.name customer,v.name vendor,i.name item_name,i.code item_code,u.username
              FROM jv_sale_entries j JOIN parties c ON c.id=j.customer_id LEFT JOIN parties v ON v.id=j.vendor_id
              JOIN items i ON i.id=j.item_id JOIN users u ON u.id=j.user_id
              WHERE j.voucher_date BETWEEN ? AND ? AND (?='' OR j.cpr_no LIKE ? OR j.trolley_no LIKE ? OR i.name LIKE ? OR c.name LIKE ?)
              ORDER BY j.voucher_date DESC,j.id DESC LIMIT 500''',frm,to,q,'%'+q+'%','%'+q+'%','%'+q+'%','%'+q+'%')
    customers=Q("SELECT id,name FROM parties WHERE active=1 AND kind IN ('customer','both') ORDER BY name")
    vendors=Q("SELECT id,name FROM parties WHERE active=1 AND kind IN ('supplier','both') ORDER BY name")
    items_list=[]
    return render_template('jv_sale.html',rows=rows,customers=customers,vendors=vendors,items=items_list,frm=frm,to=to,q=q,
                           total_sale=sum(float(r['net_sale_amount'] or 0) for r in rows),
                           total_purchase=sum(float(r['net_purchase_amount'] or 0) for r in rows))


# -------------------------------------------------------------- user manual
@app.route("/manual")
@login_required
def user_manual():
    """Open the bundled NOOR POS user manual in the browser PDF viewer."""
    path = os.path.join(BASE, "manual", "NOOR_POS_User_Manual.pdf")
    if not os.path.isfile(path):
        abort(404, "The NOOR POS user manual is missing from this installation.")
    return send_file(path, mimetype="application/pdf", as_attachment=False,
                     download_name="NOOR_POS_User_Manual.pdf")


@app.route("/manual/editable")
@login_required
def user_manual_editable():
    """Download the editable Word version of the user manual."""
    path = os.path.join(BASE, "manual", "NOOR_POS_User_Manual.docx")
    if not os.path.isfile(path):
        abort(404, "The editable NOOR POS user manual is missing from this installation.")
    return send_file(path, mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                     as_attachment=True, download_name="NOOR_POS_User_Manual.docx")


def ensure_speed_indexes():
    """Indexes for the lookups that slow down as history grows. Data is not changed."""
    c = sqlite3.connect(DB_PATH, timeout=15)
    for name, target in (("sales_date", "sales(date)"), ("sales_party", "sales(party_id)"),
                         ("sale_lines_sale", "sale_lines(sale_id)"), ("sale_lines_item", "sale_lines(item_id)"),
                         ("purchases_date", "purchases(date)"), ("purchase_lines_pur", "purchase_lines(purchase_id)"),
                         ("journal_lines_j", "journal_lines(journal_id)")):
        c.execute("CREATE INDEX IF NOT EXISTS ix_%s ON %s" % (name, target))
    c.commit()
    c.close()


ensure_speed_indexes()


@app.errorhandler(500)
def server_error(e):
    app.logger.error("Server error on %s: %r", request.path, getattr(e, "original_exception", e))
    msg = "Something went wrong. Check whether the entry was saved before trying again."
    if request.path.startswith("/api/"):
        return jsonify(error=msg), 500
    return "<h2>NOOR POS</h2><p>%s</p><p><a href='/'>Back to Home</a></p>" % msg, 500


import care
care.register(globals())
import weborders
weborders.register(globals())

if __name__ == "__main__":
    auto_backup(force=False)
    start_backup_scheduler()
    # Safe default is this computer only. run_lan.bat explicitly sets 0.0.0.0.
    host = os.environ.get("NOOR_HOST", "127.0.0.1")
    port = int(os.environ.get("NOOR_PORT", "5000"))
    print("NOOR POS server starting (data folder: %s)" % DATA)
    if host in ("0.0.0.0", ""):
        print("This PC: http://127.0.0.1:%s" % port)
        for ip in local_ipv4_addresses():
            print("LAN device: http://%s:%s" % (ip, port))
        print("Keep this window open while other devices use NOOR POS.")
    else:
        print("Local only: http://127.0.0.1:%s" % port)
    try:
        from waitress import serve
        serve(app, host=host, port=port, threads=8)
    except ImportError:
        print("WARNING: Waitress is not installed; using Flask's development server.")
        app.run(host=host, port=port, debug=False)
