"""DATA TIER: everything that touches the SQLite database lives in this file.

Every query uses ? placeholders (parameterized SQL), so user input is passed as
data and never pasted into the SQL text. That prevents SQL injection.
"""
import sqlite3
from pathlib import Path

from flask import current_app, g

SCHEMA_FILE = Path(__file__).with_name("schema.sql")


# ---------------------------------------------------------------- connection
def get_db() -> sqlite3.Connection:
    """Open one connection per request and reuse it (stored on Flask's g)."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE_PATH"])
        g.db.row_factory = sqlite3.Row          # rows behave like dicts
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(app) -> None:
    """Create the tables if needed and load starter data into an empty database."""
    app.teardown_appcontext(close_db)
    with app.app_context():
        db = get_db()
        db.executescript(SCHEMA_FILE.read_text())
        if db.execute("SELECT COUNT(*) FROM services").fetchone()[0] == 0:
            _seed(db)
        db.commit()


# ------------------------------------------------------------------ services
def list_services():
    return get_db().execute(
        "SELECT * FROM services ORDER BY category, name"
    ).fetchall()


def get_services_by_ids(ids):
    if not ids:
        return []
    marks = ",".join("?" for _ in ids)
    return get_db().execute(
        f"SELECT * FROM services WHERE id IN ({marks})", list(ids)
    ).fetchall()


def add_service(data) -> int:
    db = get_db()
    cur = db.execute(
        "INSERT INTO services (name, category, labor_hours, parts_cost, interval_miles)"
        " VALUES (?, ?, ?, ?, ?)",
        (data["name"], data["category"], data["labor_hours"],
         data["parts_cost"], data["interval_miles"]),
    )
    db.commit()
    return cur.lastrowid


def service_name_exists(name: str) -> bool:
    row = get_db().execute(
        "SELECT 1 FROM services WHERE LOWER(name) = LOWER(?)", (name,)
    ).fetchone()
    return row is not None


# --------------------------------------------------------------- work orders
ORDER_COLUMNS = (
    "customer_name", "phone", "email", "vin", "year", "make", "model", "trim",
    "mileage", "labor_rate", "labor_hours", "labor_total", "parts_total",
    "supplies_fee", "tax", "discount_pct", "discount", "total", "notes",
)


def create_work_order(order: dict, items) -> int:
    """Insert the ticket and its line items in one transaction."""
    db = get_db()
    cols = ", ".join(ORDER_COLUMNS)
    marks = ", ".join("?" for _ in ORDER_COLUMNS)
    with db:  # commits on success, rolls back if anything fails
        cur = db.execute(
            f"INSERT INTO work_orders ({cols}) VALUES ({marks})",
            [order[c] for c in ORDER_COLUMNS],
        )
        order_id = cur.lastrowid
        db.executemany(
            "INSERT INTO work_order_items (work_order_id, service_id, name, labor_hours, parts_cost)"
            " VALUES (?, ?, ?, ?, ?)",
            [(order_id, i["id"], i["name"], i["labor_hours"], i["parts_cost"]) for i in items],
        )
    return order_id


def get_work_order(order_id: int):
    return get_db().execute(
        "SELECT * FROM work_orders WHERE id = ?", (order_id,)
    ).fetchone()


def get_items(order_id: int):
    return get_db().execute(
        "SELECT * FROM work_order_items WHERE work_order_id = ? ORDER BY id", (order_id,)
    ).fetchall()


def list_work_orders(status: str | None = None, search: str | None = None):
    sql = "SELECT * FROM work_orders WHERE 1=1"
    params = []
    if status:
        sql += " AND status = ?"
        params.append(status)
    if search:
        sql += " AND (customer_name LIKE ? OR vin LIKE ? OR make LIKE ? OR model LIKE ?)"
        like = f"%{search}%"
        params += [like, like, like, like]
    sql += " ORDER BY id DESC"
    return get_db().execute(sql, params).fetchall()


def update_status(order_id: int, status: str, actual_hours=None, final_total=None) -> None:
    db = get_db()
    db.execute(
        "UPDATE work_orders SET status = ?,"
        " actual_labor_hours = COALESCE(?, actual_labor_hours),"
        " final_total = COALESCE(?, final_total),"
        " updated_at = datetime('now', 'localtime') WHERE id = ?",
        (status, actual_hours, final_total, order_id),
    )
    db.commit()


def save_recall_count(order_id: int, count: int) -> None:
    db = get_db()
    db.execute("UPDATE work_orders SET recall_count = ? WHERE id = ?", (count, order_id))
    db.commit()


def save_ai_summary(order_id: int, text: str) -> None:
    db = get_db()
    db.execute(
        "UPDATE work_orders SET ai_summary = ?, updated_at = datetime('now', 'localtime')"
        " WHERE id = ?",
        (text, order_id),
    )
    db.commit()


def service_history(vin: str, exclude_order_id: int | None = None):
    """Completed services for this VIN: which service, at what mileage."""
    return get_db().execute(
        "SELECT i.service_id, i.name, o.mileage, o.created_at"
        " FROM work_order_items i JOIN work_orders o ON o.id = i.work_order_id"
        " WHERE o.vin = ? AND o.status = 'Completed' AND o.id != ?"
        " ORDER BY o.mileage DESC",
        (vin, exclude_order_id or -1),
    ).fetchall()


def dashboard_stats():
    db = get_db()
    row = db.execute(
        "SELECT"
        " SUM(CASE WHEN status IN ('Quoted','Approved','In Progress') THEN 1 ELSE 0 END) AS open_count,"
        " SUM(CASE WHEN status = 'Quoted' THEN total ELSE 0 END) AS pending_value,"
        " SUM(CASE WHEN status = 'Completed' THEN final_total ELSE 0 END) AS revenue,"
        " AVG(CASE WHEN status = 'Completed' THEN final_total END) AS avg_ticket,"
        " SUM(CASE WHEN status IN ('Approved','In Progress','Completed') THEN 1 ELSE 0 END) AS approved,"
        " SUM(CASE WHEN status IN ('Approved','In Progress','Completed','Declined') THEN 1 ELSE 0 END) AS decided"
        " FROM work_orders"
    ).fetchone()
    return dict(row)


# --------------------------------------------------------------- sample data
def _seed(db) -> None:
    services = [
        # name, category, labor hrs, parts $, interval miles
        ("Full synthetic oil change", "Maintenance", 0.5, 69.00, 5000),
        ("Tire rotation", "Maintenance", 0.5, 0.00, 7500),
        ("Engine air filter", "Maintenance", 0.2, 28.00, 15000),
        ("Cabin air filter", "Maintenance", 0.3, 32.00, 15000),
        ("Brake fluid flush", "Maintenance", 1.0, 22.00, 30000),
        ("Coolant flush", "Maintenance", 1.2, 45.00, 60000),
        ("Spark plugs", "Maintenance", 1.1, 64.00, 60000),
        ("Serpentine belt", "Engine", 0.7, 48.00, 60000),
        ("Front brake pads and rotors", "Brakes", 1.8, 210.00, None),
        ("Rear brake pads and rotors", "Brakes", 1.6, 190.00, None),
        ("Battery replacement", "Electrical", 0.4, 189.00, None),
        ("Four-wheel alignment", "Tires", 1.0, 0.00, None),
        ("Check engine light diagnosis", "Diagnostics", 1.0, 0.00, None),
    ]
    db.executemany(
        "INSERT INTO services (name, category, labor_hours, parts_cost, interval_miles)"
        " VALUES (?, ?, ?, ?, ?)",
        services,
    )

    # Sample tickets for a demo customer, Jackson. The two completed Accord
    # visits give the maintenance recommendations some history to work from.
    accord = ("1HGCM82633A004352", 2003, "HONDA", "Accord", "EX-V6")
    bmw = ("WBA3B9C58FF589921", 2015, "BMW", "335i", "xDrive")
    camry = ("4T1B11HK4KU812345", 2019, "TOYOTA", "Camry", "SE")
    sample_orders = [
        # (vehicle, mileage, status, service names, created_at)
        (accord, 131400, "Completed", ["Full synthetic oil change", "Brake fluid flush",
                                       "Cabin air filter"], "2025-11-03 08:30:00"),
        (accord, 143100, "Completed", ["Full synthetic oil change", "Tire rotation",
                                       "Engine air filter"], "2026-06-12 09:15:00"),
        (camry, 61250, "Declined", ["Coolant flush", "Spark plugs"], "2026-11-18 14:05:00"),
        (bmw, 87900, "In Progress", ["Front brake pads and rotors", "Four-wheel alignment"],
         "2026-12-03 10:20:00"),
        (bmw, 87900, "Quoted", ["Battery replacement"], "2026-12-03 10:45:00"),
    ]
    from logic import calculate_estimate  # local import avoids a circular import
    for (vin, year, make, model, trim), mileage, status, names, created in sample_orders:
        marks = ",".join("?" for _ in names)
        rows = db.execute(f"SELECT * FROM services WHERE name IN ({marks})", names).fetchall()
        items = [dict(r) for r in rows]
        est = calculate_estimate(items, 125, 0.09, 0.08, 40, 0)
        done = status == "Completed"
        cur = db.execute(
            "INSERT INTO work_orders (customer_name, phone, email, vin, year, make, model, trim,"
            " mileage, labor_rate, labor_hours, labor_total, parts_total, supplies_fee, tax,"
            " discount_pct, discount, total, status, actual_labor_hours, final_total,"
            " created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("Jackson", "334-555-0142", "jackson@example.com", vin, year, make, model, trim,
             mileage, 125, est["labor_hours"], est["labor_total"], est["parts_total"],
             est["supplies_fee"], est["tax"], 0, 0, est["total"], status,
             est["labor_hours"] if done else None, est["total"] if done else None,
             created, created),
        )
        db.executemany(
            "INSERT INTO work_order_items (work_order_id, service_id, name, labor_hours, parts_cost)"
            " VALUES (?, ?, ?, ?, ?)",
            [(cur.lastrowid, i["id"], i["name"], i["labor_hours"], i["parts_cost"]) for i in items],
        )
