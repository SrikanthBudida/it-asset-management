import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from itam import service  # noqa: E402
from itam.api import create_app  # noqa: E402
from itam.db import connect  # noqa: E402
from itam.seed import seed  # noqa: E402


@pytest.fixture
def conn():
    return connect(":memory:")


def make(conn, tag="AST-1", warranty_days=400):
    e = service.create_employee(conn, {"employee_no": f"E-{tag}", "name": "Demo User", "email": f"{tag}@example.com", "department": "IT"})
    d = service.create_device(conn, {
        "asset_tag": tag, "serial": f"S-{tag}", "device_type": "laptop", "manufacturer": "Dell", "model": "Latitude",
        "purchase_date": (date.today() - timedelta(days=100)).isoformat(),
        "warranty_end": (date.today() + timedelta(days=warranty_days)).isoformat(),
    })
    return e, d


def test_assign_and_return_flow(conn):
    e, d = make(conn)
    service.assign_device(conn, d, e)
    assert service.get_device(conn, d)["status"] == "assigned"
    with pytest.raises(service.ITAMError):
        service.assign_device(conn, d, e)  # already assigned
    service.return_device(conn, d, "repair", "screen")
    dev = service.get_device(conn, d)
    assert dev["status"] == "repair" and dev["history"][0]["returned_at"]


def test_cannot_return_unassigned(conn):
    _, d = make(conn)
    with pytest.raises(service.ITAMError):
        service.return_device(conn, d)


def test_warranty_before_purchase_rejected(conn):
    with pytest.raises(service.ITAMError):
        service.create_device(conn, {"asset_tag": "X", "serial": "Y", "device_type": "laptop", "manufacturer": "a", "model": "b",
                                     "purchase_date": "2025-01-01", "warranty_end": "2024-01-01"})


def test_warranty_report_flags_expired_and_expiring(conn):
    make(conn, "A1", warranty_days=-5)
    make(conn, "A2", warranty_days=30)
    make(conn, "A3", warranty_days=400)
    rep = {r["asset_tag"]: r["warranty_state"] for r in service.warranty_report(conn, 90)}
    assert rep == {"A1": "expired", "A2": "expiring"}


def test_license_seat_limit(conn):
    e1, _ = make(conn, "B1")
    e2, _ = make(conn, "B2")
    lid = service.create_license(conn, {"software": "Tool", "vendor": "V", "seats_total": 1, "cost_per_seat": 10})
    service.assign_seat(conn, lid, e1)
    with pytest.raises(service.ITAMError):
        service.assign_seat(conn, lid, e2)
    lic = service.list_licenses(conn)[0]
    assert lic["seats_used"] == 1 and lic["utilization"] == 1.0
    service.release_seat(conn, lid, e1)
    service.assign_seat(conn, lid, e2)


def test_seeded_dashboard(conn):
    seed(conn)
    d = service.dashboard(conn)
    assert d["devices_total"] == 40
    assert d["devices_by_status"]["assigned"] >= 15
    assert d["license_seats_used"] <= d["license_seats_total"]
    csv = service.devices_csv(conn)
    assert csv.splitlines()[0].startswith("asset_tag,serial") and len(csv.splitlines()) == 41


def test_api_end_to_end():
    c = TestClient(create_app(":memory:"))
    r = c.post("/api/employees", json={"employee_no": "E1", "name": "Demo", "email": "demo@example.com", "department": "IT"})
    assert r.status_code == 201
    eid = r.json()["id"]
    r = c.post("/api/devices", json={"asset_tag": "AST-9", "serial": "SN9", "device_type": "laptop", "manufacturer": "HP",
                                     "model": "EliteBook", "purchase_date": "2025-01-01", "warranty_end": "2028-01-01"})
    did = r.json()["id"]
    assert c.post(f"/api/devices/{did}/assign", json={"employee_id": eid}).status_code == 200
    assert c.post(f"/api/devices/{did}/assign", json={"employee_id": eid}).status_code == 409
    assert c.get("/api/devices?status=assigned").json()[0]["assigned_to"] == "Demo"
    assert c.get("/api/devices/999").status_code == 404
    assert c.post("/api/employees", json={"employee_no": "E2", "name": "x", "email": "not-an-email", "department": "IT"}).status_code == 422
    assert "asset_tag" in c.get("/api/devices/export.csv").text
    assert c.get("/api/audit").json()[0]["action"] == "device.assign"
