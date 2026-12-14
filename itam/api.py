"""FastAPI application for the IT Asset Management System."""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field

from . import __version__, service
from .db import connect

logging.basicConfig(level=os.getenv("ITAM_LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
STATIC = Path(__file__).parent / "static"


class EmployeeIn(BaseModel):
    employee_no: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    department: str = Field(min_length=1, max_length=80)
    location: str = ""


class DeviceIn(BaseModel):
    asset_tag: str = Field(min_length=1, max_length=32)
    serial: str = Field(min_length=1, max_length=64)
    device_type: Literal["laptop", "desktop", "monitor", "phone", "tablet", "other"]
    manufacturer: str
    model: str
    os: str = ""
    purchase_date: date
    warranty_end: date
    cost: float = Field(default=0, ge=0)
    notes: str = ""


class AssignIn(BaseModel):
    employee_id: int
    notes: str = ""


class ReturnIn(BaseModel):
    new_status: Literal["in-stock", "repair", "retired"] = "in-stock"
    notes: str = ""


class StatusIn(BaseModel):
    status: Literal["in-stock", "repair", "retired"]


class LicenseIn(BaseModel):
    software: str
    vendor: str
    license_type: str = "subscription"
    seats_total: int = Field(ge=0)
    cost_per_seat: float = Field(default=0, ge=0)
    expiry_date: date | None = None


class SeatIn(BaseModel):
    employee_id: int


def create_app(db_path: str | None = None) -> FastAPI:
    app = FastAPI(title="IT Asset Management System", version=__version__)
    conn = connect(db_path)

    # One SQLite connection is shared by the worker threads that run sync endpoints.
    # Serialise requests so concurrent dashboard calls can't interleave cursor reads.
    db_lock = asyncio.Lock()

    @app.middleware("http")
    async def _serialise_db(request, call_next):
        async with db_lock:
            return await call_next(request)

    @app.exception_handler(service.NotFound)
    async def _nf(_: Request, exc: service.NotFound) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.exception_handler(service.ITAMError)
    async def _biz(_: Request, exc: service.ITAMError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/api/dashboard")
    def dash() -> dict:
        return service.dashboard(conn)

    @app.get("/api/employees")
    def employees() -> list[dict]:
        return service.list_employees(conn)

    @app.post("/api/employees", status_code=201)
    def add_employee(e: EmployeeIn) -> dict:
        return {"id": service.create_employee(conn, e.model_dump())}

    @app.get("/api/devices")
    def devices(status: str | None = None, q: str | None = None) -> list[dict]:
        return service.list_devices(conn, status, q)

    @app.get("/api/devices/export.csv", response_class=PlainTextResponse)
    def export() -> PlainTextResponse:
        return PlainTextResponse(service.devices_csv(conn), media_type="text/csv",
                                 headers={"Content-Disposition": "attachment; filename=devices.csv"})

    @app.get("/api/devices/{device_id}")
    def device(device_id: int) -> dict:
        return service.get_device(conn, device_id)

    @app.post("/api/devices", status_code=201)
    def add_device(d: DeviceIn) -> dict:
        data = d.model_dump()
        data["purchase_date"] = d.purchase_date.isoformat()
        data["warranty_end"] = d.warranty_end.isoformat()
        return {"id": service.create_device(conn, data)}

    @app.post("/api/devices/{device_id}/assign")
    def assign(device_id: int, body: AssignIn) -> dict:
        service.assign_device(conn, device_id, body.employee_id, body.notes)
        return {"ok": True}

    @app.post("/api/devices/{device_id}/return")
    def ret(device_id: int, body: ReturnIn) -> dict:
        service.return_device(conn, device_id, body.new_status, body.notes)
        return {"ok": True}

    @app.patch("/api/devices/{device_id}/status")
    def status(device_id: int, body: StatusIn) -> dict:
        service.set_device_status(conn, device_id, body.status)
        return {"ok": True}

    @app.get("/api/warranty")
    def warranty(within_days: int = 90) -> list[dict]:
        return service.warranty_report(conn, within_days)

    @app.get("/api/licenses")
    def licenses() -> list[dict]:
        return service.list_licenses(conn)

    @app.post("/api/licenses", status_code=201)
    def add_license(body: LicenseIn) -> dict:
        data = body.model_dump()
        data["expiry_date"] = body.expiry_date.isoformat() if body.expiry_date else None
        return {"id": service.create_license(conn, data)}

    @app.post("/api/licenses/{license_id}/seats", status_code=201)
    def add_seat(license_id: int, body: SeatIn) -> dict:
        service.assign_seat(conn, license_id, body.employee_id)
        return {"ok": True}

    @app.delete("/api/licenses/{license_id}/seats/{employee_id}")
    def del_seat(license_id: int, employee_id: int) -> dict:
        service.release_seat(conn, license_id, employee_id)
        return {"ok": True}

    @app.get("/api/audit")
    def audit(limit: int = 50) -> list[dict]:
        return service.audit_log(conn, limit)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


app = create_app()
