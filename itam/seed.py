"""Load fictional demo data. Run:  python -m itam.seed  (use --reset to wipe first)."""

from __future__ import annotations

import argparse
import os
import random
from datetime import date, timedelta

from . import service
from .db import DB_PATH, connect

FIRST = ["Aarav", "Diya", "Kabir", "Meera", "Rohan", "Ananya", "Vikram", "Isha", "Arjun", "Sara", "Nikhil", "Priya",
         "Dev", "Tara", "Kiran", "Neha", "Rahul", "Zoya", "Aditya", "Leela", "Omar", "Maya", "Ravi", "Anika"]
LAST = ["Demo", "Sample", "Example", "Placeholder", "Test"]
DEPTS = ["Engineering", "Finance", "Operations", "Sales", "IT", "HR", "Compliance"]
MODELS = [
    ("laptop", "Dell", "Latitude 7440", "Windows 11 Enterprise", 1450),
    ("laptop", "Lenovo", "ThinkPad T14 Gen 4", "Windows 11 Enterprise", 1380),
    ("laptop", "HP", "EliteBook 840 G10", "Windows 11 Enterprise", 1320),
    ("laptop", "Apple", "MacBook Pro 14 M3", "macOS 15", 2199),
    ("laptop", "Apple", "MacBook Air 13 M2", "macOS 15", 1199),
    ("desktop", "Dell", "OptiPlex 7010", "Windows 11 Pro", 900),
    ("monitor", "Dell", "P2723DE", "", 420),
    ("phone", "Apple", "iPhone 15", "iOS 18", 829),
]
SOFTWARE = [
    ("Microsoft 365 E3", "Microsoft", 40, 432.0, 200),
    ("Adobe Acrobat Pro", "Adobe", 15, 239.88, 120),
    ("Zoom Workplace Pro", "Zoom", 20, 149.90, 45),
    ("JetBrains All Products", "JetBrains", 8, 779.0, 300),
    ("Slack Pro", "Salesforce", 30, 105.0, -10),
    ("1Password Business", "AgileBits", 40, 95.88, 25),
]


def seed(conn, n_employees: int = 24, n_devices: int = 40, rng_seed: int = 7) -> None:
    rng = random.Random(rng_seed)
    today = date.today()
    emp_ids = []
    for i in range(n_employees):
        first, last = FIRST[i % len(FIRST)], LAST[i % len(LAST)]
        emp_ids.append(service.create_employee(conn, {
            "employee_no": f"E{1001 + i}", "name": f"{first} {last}",
            "email": f"{first.lower()}.{last.lower()}{i}@example.com",
            "department": rng.choice(DEPTS), "location": rng.choice(["Hyderabad", "Bengaluru", "Remote"]),
        }))

    dev_ids = []
    for i in range(n_devices):
        dtype, mfr, model, os_, cost = rng.choice(MODELS)
        bought = today - timedelta(days=rng.randint(60, 1400))
        warranty_years = 3 if dtype in ("laptop", "desktop") else 1
        dev_ids.append(service.create_device(conn, {
            "asset_tag": f"AST-{10000 + i}", "serial": f"DEMO{rng.randint(10**7, 10**8 - 1)}",
            "device_type": dtype, "manufacturer": mfr, "model": model, "os": os_,
            "purchase_date": bought.isoformat(),
            "warranty_end": (bought + timedelta(days=365 * warranty_years)).isoformat(),
            "cost": cost,
        }))

    rng.shuffle(dev_ids)
    for emp, dev in zip(emp_ids[:-3], dev_ids):
        service.assign_device(conn, dev, emp, "initial allocation")
    # A bit of realistic history: one returned for repair, one retired.
    service.return_device(conn, dev_ids[0], "repair", "keyboard fault")
    service.set_device_status(conn, dev_ids[-1], "retired")

    for name, vendor, seats, price, expiry_in in SOFTWARE:
        lid = service.create_license(conn, {
            "software": name, "vendor": vendor, "seats_total": seats, "cost_per_seat": price,
            "expiry_date": (today + timedelta(days=expiry_in)).isoformat(),
        })
        for emp in rng.sample(emp_ids, k=min(len(emp_ids), max(1, int(seats * rng.uniform(0.55, 1.0))))):
            service.assign_seat(conn, lid, emp)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--db", default=DB_PATH)
    p.add_argument("--reset", action="store_true")
    a = p.parse_args()
    if a.reset and os.path.exists(a.db):
        os.remove(a.db)
    conn = connect(a.db)
    if conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0]:
        print("database already has data — use --reset to reseed")
        return
    seed(conn)
    print(f"seeded demo data into {a.db}")


if __name__ == "__main__":
    main()
