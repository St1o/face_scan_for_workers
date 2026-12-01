"""Shared local storage for the employee and administrator desktop applications."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import shutil
import uuid

import deep_vision as vision

LEVELS = {"visitor": 0, "worker": 1, "admin": 2}
LEVEL_LABELS = {"visitor": "Низкий", "worker": "Средний", "admin": "Высокий"}
KINDS = (("folder", "Папка"), ("docx", "Word"), ("xlsx", "Excel"), ("mp4", "Видео MP4"))
LEVEL_FOLDERS = {"visitor": "low", "worker": "middle", "admin": "high"}
HEARTBEAT_SECONDS = 15


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect():
    db = vision.connect()  # Retain users and face samples from the first version.
    db.execute("PRAGMA busy_timeout=5000")
    db.execute("PRAGMA journal_mode=WAL")
    cols = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
    if "approval" not in cols:
        db.execute("ALTER TABLE users ADD COLUMN approval TEXT NOT NULL DEFAULT 'approved'")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id),
            started_at TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            ended_at TEXT,
            current_file TEXT
        );
        CREATE TABLE IF NOT EXISTS file_history (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id),
            session_id INTEGER REFERENCES sessions(id),
            item_key TEXT NOT NULL,
            action TEXT NOT NULL,
            at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS remarks (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id),
            text TEXT NOT NULL,
            at TEXT NOT NULL,
            read_at TEXT
        );
        CREATE TABLE IF NOT EXISTS uploaded_files (
            id INTEGER PRIMARY KEY,
            filename TEXT NOT NULL,
            stored_name TEXT NOT NULL UNIQUE,
            kind TEXT NOT NULL,
            role TEXT NOT NULL,
            owner_id INTEGER REFERENCES users(id),
            status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected')),
            created_at TEXT NOT NULL
        );
    """)
    db.commit()
    return db


def catalog(db=None):
    records = [
        {"key": f"{folder}/{kind}", "role": role, "kind": kind,
         "name": f"{title} — {LEVEL_LABELS[role]}", "level": LEVEL_LABELS[role]}
        for role, folder in LEVEL_FOLDERS.items() for kind, title in KINDS
    ]
    if db is not None:
        for row in db.execute("SELECT * FROM uploaded_files WHERE status='approved' ORDER BY id"):
            records.append({"key": f"upload/{row['id']}", "role": row["role"],
                            "kind": row["kind"], "name": row["filename"],
                            "level": LEVEL_LABELS[row["role"]], "stored_name": row["stored_name"]})
    return records


def item(key, db=None):
    return next((record for record in catalog(db) if record["key"] == key), None)


def can_open(db, user_id, item_key):
    record = item(item_key, db)
    person = db.execute("SELECT role,active,approval FROM users WHERE id=?", (user_id,)).fetchone()
    return bool(record and person and person["active"] and person["approval"] == "approved"
                and LEVELS[person["role"]] >= LEVELS[record["role"]])


def add_employee(db, name, phone="", birth_date="", role="visitor", approved=False):
    name = name.strip()
    if not name or role not in LEVELS:
        raise ValueError("Укажите имя и допустимый уровень")
    with db:
        cursor = db.execute(
            "INSERT INTO users(name,phone,birth_date,role,approval) VALUES(?,?,?,?,?)",
            (name, phone.strip(), birth_date.strip(), role, "approved" if approved else "pending")
        )
        vision.log_event(db, "registration", "New employee profile", cursor.lastrowid)
    return cursor.lastrowid


def enroll(db, user_id, png_samples):
    if len(png_samples) < vision.MIN_SAMPLES:
        raise ValueError("Нужно не меньше восьми кадров лица")
    with db:
        db.executemany("INSERT INTO samples(user_id,image) VALUES(?,?)",
                       ((user_id, sample) for sample in png_samples))
    vision.log_event(db, "face_enrolled", "Face samples saved", user_id)


def approve(db, user_id, role):
    if role not in LEVELS:
        raise ValueError("Неверный уровень доступа")
    with db:
        cur = db.execute("UPDATE users SET role=?, approval='approved', active=1 WHERE id=?",
                         (role, user_id))
    if cur.rowcount != 1:
        raise ValueError("Сотрудник не найден")
    vision.log_event(db, "role_changed", LEVEL_LABELS[role], user_id)


def disable(db, user_id):
    with db:
        db.execute("UPDATE users SET active=0,approval='disabled' WHERE id=?", (user_id,))
        db.execute("UPDATE sessions SET ended_at=?,current_file=NULL WHERE user_id=? AND ended_at IS NULL",
                   (now(), user_id))
    vision.log_event(db, "deactivated", "Administrator removed user", user_id)


def start_session(db, user_id):
    person = db.execute("SELECT active,approval FROM users WHERE id=?", (user_id,)).fetchone()
    if not person or not person["active"] or person["approval"] != "approved":
        raise PermissionError("Доступ пока не выдан администратором")
    with db:
        cursor = db.execute("INSERT INTO sessions(user_id,started_at,last_seen) VALUES(?,?,?)",
                            (user_id, now(), now()))
    vision.log_event(db, "login", "Face verified", user_id)
    return cursor.lastrowid


def heartbeat(db, session_id):
    with db:
        db.execute("UPDATE sessions SET last_seen=? WHERE id=? AND ended_at IS NULL",
                   (now(), session_id))


def end_session(db, session_id):
    session = db.execute("SELECT user_id FROM sessions WHERE id=?", (session_id,)).fetchone()
    if session:
        with db:
            db.execute("UPDATE sessions SET ended_at=?,current_file=NULL WHERE id=? AND ended_at IS NULL",
                       (now(), session_id))
        vision.log_event(db, "logout", "Employee signed out", session["user_id"])


def open_file(db, session_id, item_key):
    session = db.execute("SELECT user_id,ended_at FROM sessions WHERE id=?", (session_id,)).fetchone()
    if not session or session["ended_at"] is not None or not can_open(db, session["user_id"], item_key):
        raise PermissionError("Нет доступа к этому файлу")
    with db:
        db.execute("UPDATE sessions SET current_file=?,last_seen=? WHERE id=?",
                   (item_key, now(), session_id))
        db.execute("INSERT INTO file_history(user_id,session_id,item_key,action,at) VALUES(?,?,?,?,?)",
                   (session["user_id"], session_id, item_key, "open", now()))


def close_file(db, session_id):
    with db:
        db.execute("UPDATE sessions SET current_file=NULL,last_seen=? WHERE id=? AND ended_at IS NULL",
                   (now(), session_id))


def online_sessions(db):
    # ISO UTC strings are comparable lexicographically and SQLite computes age in seconds.
    return {row["user_id"]: row for row in db.execute("""
        SELECT * FROM sessions WHERE ended_at IS NULL
          AND (julianday('now')-julianday(last_seen))*86400 < ?
        ORDER BY last_seen DESC
    """, (HEARTBEAT_SECONDS,)).fetchall()}


def add_remark(db, user_id, text):
    text = text.strip()
    if not text:
        raise ValueError("Напишите текст замечания")
    with db:
        db.execute("INSERT INTO remarks(user_id,text,at) VALUES(?,?,?)", (user_id, text, now()))
    vision.log_event(db, "remark", text, user_id)


def pending_count(db):
    return db.execute("SELECT COUNT(*) FROM users WHERE active=1 AND approval='pending'").fetchone()[0]


def file_requests(db):
    return db.execute("""SELECT f.*,u.name AS owner_name FROM uploaded_files f
                         LEFT JOIN users u ON u.id=f.owner_id
                         WHERE f.status='pending' ORDER BY f.id""").fetchall()


def add_file(db, source, role='visitor', owner_id=None, directory=False):
    """Stage a copy; employee submissions stay invisible until administrator approval."""
    from demo_files import ROOT
    if role not in LEVELS:
        raise ValueError("Неверный уровень доступа")
    if owner_id is not None:
        person = db.execute("SELECT active,approval FROM users WHERE id=?", (owner_id,)).fetchone()
        if not person or not person['active'] or person['approval'] != 'approved':
            raise PermissionError("Сначала войдите в систему")
    path = Path(source)
    if directory:
        name, kind = str(source).strip(), 'folder'
        if not name or '/' in name or '\\' in name or name in ('.', '..'):
            raise ValueError("Введите название папки без знаков / и \\")
    else:
        if not path.is_file() or path.is_symlink():
            raise ValueError("Выберите существующий файл")
        name = path.name
        kind = path.suffix.lower().lstrip('.')
        if kind not in ('docx', 'xlsx', 'mp4', 'txt'):
            raise ValueError("Поддерживаются файлы Word (.docx), Excel (.xlsx), MP4 и TXT")
    stored = uuid.uuid4().hex + ('.' + kind if kind != 'folder' else '')
    target = ROOT / 'uploads' / stored
    target.parent.mkdir(parents=True, exist_ok=True)
    if directory:
        target.mkdir()
    else:
        shutil.copyfile(path, target)
    try:
        with db:
            cursor = db.execute("""INSERT INTO uploaded_files
                (filename,stored_name,kind,role,owner_id,status,created_at)
                VALUES(?,?,?,?,?,?,?)""",
                (name, stored, kind, role, owner_id,
                 'pending' if owner_id is not None else 'approved', now()))
        vision.log_event(db, 'file_requested' if owner_id else 'file_added', name, owner_id)
        return cursor.lastrowid
    except Exception:
        target.rmdir() if directory else target.unlink(missing_ok=True)
        raise


def decide_file(db, file_id, approved, role='visitor'):
    if role not in LEVELS:
        raise ValueError("Неверный уровень доступа")
    with db:
        row = db.execute("SELECT * FROM uploaded_files WHERE id=? AND status='pending'", (file_id,)).fetchone()
        if row is None:
            raise ValueError("Заявка уже обработана")
        db.execute("UPDATE uploaded_files SET status=?,role=? WHERE id=?",
                   ('approved' if approved else 'rejected', role, file_id))
    vision.log_event(db, 'file_approved' if approved else 'file_rejected', row['filename'], row['owner_id'])
