"""Business logic. All writes go through here so rules are enforced in one place."""

from __future__ import annotations

import csv
import io
import logging
import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Any

log = logging.getLogger(__name__)


class ITAMError(Exception):
    """A business-rule violation (maps to HTTP 409/422)."""


class NotFound(ITAMError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _rows(cur: sqlite3.Cursor) -> list[dict[str, Any]]:
    return [dict(r) for r in cur.fetchall()]


def _audit(conn: sqlite3.Connection, action: str, detail: str) -> None:
    conn.execute("INSERT INTO audit_log (at, action, detail) VALUES (?, ?, ?)", (_now(), action, detail))
    log.info("%s: %s", action, detail)


# ---------- employees ----------

def list_employees(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return _rows(conn.execute(
        """SELECT e.*, (SELECT COUNT(*) FROM assignments a WHERE a.employee_id = e.id AND a.returned_at IS NULL) AS devices,
                  (SELECT COUNT(*) FROM license_seats s WHERE s.employee_id = e.id) AS licenses
           FROM employees e ORDER BY e.name"""
    ))


def create_employee(conn: sqlite3.Connection, data: dict[str, Any]) -> int:
    try:
        cur = conn.execute(
            "INSERT INTO employees (employee_no, name, email, department, location) VALUES (:employee_no, :name, :email, :department, :location)",
            {"location": "", **data},
        )
    except sqlite3.IntegrityError as exc:
        raise ITAMError(f"employee already exists: {exc}") from exc
    _audit(conn, "employee.create", data["employee_no"])
    conn.commit()
    return cur.lastrowid


# ---------- devices ----------

def list_devices(conn: sqlite3.Connection, status: str | None = None, q: str | None = None) -> list[dict[str, Any]]:
    sql = """
        SELECT d.*, e.name AS assigned_to, e.department, a.assigned_at,
               CAST(julianday(d.warranty_end) - julianday('now') AS INTEGER) AS warranty_days_left
        FROM devices d
        LEFT JOIN assignments a ON a.device_id = d.id AND a.returned_at IS NULL
        LEFT JOIN employees e ON e.id = a.employee_id
        WHERE 1=1
    """
    params: list[Any] = []
    if status:
        sql += " AND d.status = ?"
        params.append(status)
    if q:
        sql += " AND (d.asset_tag LIKE ? OR d.serial LIKE ? OR d.model LIKE ? OR e.name LIKE ?)"
        params += [f"%{q}%"] * 4
    sql += " ORDER BY d.asset_tag"
    return _rows(conn.execute(sql, params))


def get_device(conn: sqlite3.Connection, device_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    if not row:
        raise NotFound(f"device {device_id} not found")
    d = dict(row)
    d["history"] = _rows(conn.execute(
        """SELECT a.assigned_at, a.returned_at, a.notes, e.name AS employee FROM assignments a
           JOIN employees e ON e.id = a.employee_id WHERE a.device_id = ? ORDER BY a.assigned_at DESC""",
        (device_id,),
    ))
    return d


def create_device(conn: sqlite3.Connection, data: dict[str, Any]) -> int:
    if date.fromisoformat(data["warranty_end"]) < date.fromisoformat(data["purchase_date"]):
        raise ITAMError("warranty_end cannot be before purchase_date")
    try:
        cur = conn.execute(
            """INSERT INTO devices (asset_tag, serial, device_type, manufacturer, model, os, purchase_date, warranty_end, cost, notes)
               VALUES (:asset_tag, :serial, :device_type, :manufacturer, :model, :os, :purchase_date, :warranty_end, :cost, :notes)""",
            {"os": "", "cost": 0, "notes": "", **data},
        )
    except sqlite3.IntegrityError as exc:
        raise ITAMError(f"device rejected: {exc}") from exc
    _audit(conn, "device.create", data["asset_tag"])
    conn.commit()
    return cur.lastrowid


def assign_device(conn: sqlite3.Connection, device_id: int, employee_id: int, notes: str = "") -> None:
    dev = get_device(conn, device_id)
    emp = conn.execute("SELECT * FROM employees WHERE id = ?", (employee_id,)).fetchone()
    if not emp:
        raise NotFound(f"employee {employee_id} not found")
    if not emp["active"]:
        raise ITAMError("cannot assign a device to an inactive employee")
    if dev["status"] != "in-stock":
        raise ITAMError(f"device {dev['asset_tag']} is '{dev['status']}', only in-stock devices can be assigned")
    conn.execute(
        "INSERT INTO assignments (device_id, employee_id, assigned_at, notes) VALUES (?, ?, ?, ?)",
        (device_id, employee_id, _now(), notes),
    )
    conn.execute("UPDATE devices SET status = 'assigned' WHERE id = ?", (device_id,))
    _audit(conn, "device.assign", f"{dev['asset_tag']} -> {emp['employee_no']}")
    conn.commit()


def return_device(conn: sqlite3.Connection, device_id: int, new_status: str = "in-stock", notes: str = "") -> None:
    if new_status not in {"in-stock", "repair", "retired"}:
        raise ITAMError("new_status must be in-stock, repair or retired")
    dev = get_device(conn, device_id)
    cur = conn.execute(
        "UPDATE assignments SET returned_at = ?, notes = CASE WHEN ? = '' THEN notes ELSE ? END WHERE device_id = ? AND returned_at IS NULL",
        (_now(), notes, notes, device_id),
    )
    if cur.rowcount == 0:
        raise ITAMError(f"device {dev['asset_tag']} is not currently assigned")
    conn.execute("UPDATE devices SET status = ? WHERE id = ?", (new_status, device_id))
    _audit(conn, "device.return", f"{dev['asset_tag']} -> {new_status}")
    conn.commit()


def set_device_status(conn: sqlite3.Connection, device_id: int, status: str) -> None:
    dev = get_device(conn, device_id)
    if dev["status"] == "assigned":
        raise ITAMError("return the device before changing its status")
    if status not in {"in-stock", "repair", "retired"}:
        raise ITAMError("status must be in-stock, repair or retired")
    conn.execute("UPDATE devices SET status = ? WHERE id = ?", (status, device_id))
    _audit(conn, "device.status", f"{dev['asset_tag']} -> {status}")
    conn.commit()


def warranty_report(conn: sqlite3.Connection, within_days: int = 90) -> list[dict[str, Any]]:
    cutoff = (date.today() + timedelta(days=within_days)).isoformat()
    rows = _rows(conn.execute(
        """SELECT d.id, d.asset_tag, d.model, d.manufacturer, d.warranty_end, d.status, e.name AS assigned_to,
                  CAST(julianday(d.warranty_end) - julianday('now') AS INTEGER) AS days_left
           FROM devices d
           LEFT JOIN assignments a ON a.device_id = d.id AND a.returned_at IS NULL
           LEFT JOIN employees e ON e.id = a.employee_id
           WHERE d.status != 'retired' AND d.warranty_end <= ? ORDER BY d.warranty_end""",
        (cutoff,),
    ))
    for r in rows:
        r["warranty_state"] = "expired" if r["days_left"] < 0 else "expiring"
    return rows


# ---------- licenses ----------

def list_licenses(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = _rows(conn.execute(
        """SELECT l.*, COUNT(s.employee_id) AS seats_used,
                  CAST(julianday(l.expiry_date) - julianday('now') AS INTEGER) AS days_to_expiry
           FROM licenses l LEFT JOIN license_seats s ON s.license_id = l.id
           GROUP BY l.id ORDER BY l.software"""
    ))
    for r in rows:
        r["seats_free"] = r["seats_total"] - r["seats_used"]
        r["utilization"] = round(r["seats_used"] / r["seats_total"], 3) if r["seats_total"] else 0
        r["annual_cost"] = round(r["seats_total"] * r["cost_per_seat"], 2)
        r["wasted_cost"] = round(r["seats_free"] * r["cost_per_seat"], 2)
    return rows


def create_license(conn: sqlite3.Connection, data: dict[str, Any]) -> int:
    try:
        cur = conn.execute(
            """INSERT INTO licenses (software, vendor, license_type, seats_total, cost_per_seat, expiry_date)
               VALUES (:software, :vendor, :license_type, :seats_total, :cost_per_seat, :expiry_date)""",
            {"license_type": "subscription", "cost_per_seat": 0, "expiry_date": None, **data},
        )
    except sqlite3.IntegrityError as exc:
        raise ITAMError(f"license rejected: {exc}") from exc
    _audit(conn, "license.create", f"{data['software']} ({data['seats_total']} seats)")
    conn.commit()
    return cur.lastrowid


def assign_seat(conn: sqlite3.Connection, license_id: int, employee_id: int) -> None:
    lic = conn.execute(
        "SELECT l.*, (SELECT COUNT(*) FROM license_seats s WHERE s.license_id = l.id) AS used FROM licenses l WHERE l.id = ?",
        (license_id,),
    ).fetchone()
    if not lic:
        raise NotFound(f"license {license_id} not found")
    if lic["used"] >= lic["seats_total"]:
        raise ITAMError(f"no free seats for {lic['software']} ({lic['used']}/{lic['seats_total']} used)")
    try:
        conn.execute("INSERT INTO license_seats (license_id, employee_id, assigned_at) VALUES (?, ?, ?)", (license_id, employee_id, _now()))
    except sqlite3.IntegrityError as exc:
        raise ITAMError("employee already holds a seat, or employee does not exist") from exc
    _audit(conn, "license.assign", f"{lic['software']} -> employee {employee_id}")
    conn.commit()


def release_seat(conn: sqlite3.Connection, license_id: int, employee_id: int) -> None:
    cur = conn.execute("DELETE FROM license_seats WHERE license_id = ? AND employee_id = ?", (license_id, employee_id))
    if cur.rowcount == 0:
        raise NotFound("seat not found")
    _audit(conn, "license.release", f"license {license_id} employee {employee_id}")
    conn.commit()


# ---------- reporting ----------

def dashboard(conn: sqlite3.Connection) -> dict[str, Any]:
    by_status = {r["status"]: r["n"] for r in conn.execute("SELECT status, COUNT(*) n FROM devices GROUP BY status")}
    lic = list_licenses(conn)
    w = warranty_report(conn, 90)
    return {
        "devices_total": sum(by_status.values()),
        "devices_by_status": by_status,
        "devices_by_type": {r["device_type"]: r["n"] for r in conn.execute("SELECT device_type, COUNT(*) n FROM devices GROUP BY device_type")},
        "devices_by_department": _rows(conn.execute(
            """SELECT e.department, COUNT(*) AS devices FROM assignments a JOIN employees e ON e.id = a.employee_id
               WHERE a.returned_at IS NULL GROUP BY e.department ORDER BY devices DESC"""
        )),
        "employees": conn.execute("SELECT COUNT(*) FROM employees WHERE active = 1").fetchone()[0],
        "employees_without_device": conn.execute(
            "SELECT COUNT(*) FROM employees e WHERE active = 1 AND NOT EXISTS (SELECT 1 FROM assignments a WHERE a.employee_id = e.id AND a.returned_at IS NULL)"
        ).fetchone()[0],
        "warranty_expired": sum(1 for r in w if r["warranty_state"] == "expired"),
        "warranty_expiring_90d": sum(1 for r in w if r["warranty_state"] == "expiring"),
        "asset_value": round(conn.execute("SELECT COALESCE(SUM(cost),0) FROM devices WHERE status != 'retired'").fetchone()[0], 2),
        "license_seats_total": sum(r["seats_total"] for r in lic),
        "license_seats_used": sum(r["seats_used"] for r in lic),
        "license_unused_cost": round(sum(r["wasted_cost"] for r in lic), 2),
    }


def audit_log(conn: sqlite3.Connection, limit: int = 50) -> list[dict[str, Any]]:
    return _rows(conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)))


def devices_csv(conn: sqlite3.Connection) -> str:
    rows = list_devices(conn)
    cols = ["asset_tag", "serial", "device_type", "manufacturer", "model", "os", "status", "assigned_to", "department",
            "purchase_date", "warranty_end", "warranty_days_left", "cost"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()
