# Architecture

## Layers

| Layer | File | Responsibility |
|---|---|---|
| HTTP | `itam/api.py` | Routing, request validation (Pydantic), mapping errors to status codes |
| Domain | `itam/service.py` | All business rules and writes, plus the audit log |
| Storage | `itam/db.py` | Schema, constraints, connection |
| UI | `itam/static/` | Dashboard that calls the REST API |

Every write goes through `service.py`, so the rules hold whether a change comes from the UI, the API or a script.

## Data model

```mermaid
erDiagram
    EMPLOYEES ||--o{ ASSIGNMENTS : "has"
    DEVICES ||--o{ ASSIGNMENTS : "history"
    LICENSES ||--o{ LICENSE_SEATS : "seats"
    EMPLOYEES ||--o{ LICENSE_SEATS : "holds"
    EMPLOYEES { text employee_no UK  text name  text email UK  text department  int active }
    DEVICES { text asset_tag UK  text serial UK  text device_type  text status  text purchase_date  text warranty_end  real cost }
    ASSIGNMENTS { int device_id  int employee_id  text assigned_at  text returned_at }
    LICENSES { text software  text vendor  int seats_total  real cost_per_seat  text expiry_date }
    LICENSE_SEATS { int license_id PK  int employee_id PK  text assigned_at }
```

A partial unique index enforces **one open assignment per device** at the database level:

```sql
CREATE UNIQUE INDEX ux_open_assignment ON assignments(device_id) WHERE returned_at IS NULL;
```

## Device lifecycle

```mermaid
stateDiagram-v2
    [*] --> in_stock
    in_stock --> assigned : assign (active employee)
    assigned --> in_stock : return
    assigned --> repair : return (fault)
    assigned --> retired : return (end of life)
    repair --> in_stock : repaired
    in_stock --> retired
    repair --> retired
```

## Calculated metrics

- **Warranty state:** `expired` if `warranty_end < today`, `expiring` if it falls within N days. Retired devices are excluded.
- **License utilisation:** `seats_used / seats_total`. Unused cost is `free seats × cost per seat`.
- **Asset value:** the sum of device cost, excluding retired devices.
