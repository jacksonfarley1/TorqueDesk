-- DATA TIER: three tables.
--   services          the shop's menu of jobs (labor hours + parts cost)
--   work_orders       one estimate / repair ticket per vehicle visit
--   work_order_items  the services on each ticket (prices copied at the time of the quote)

CREATE TABLE IF NOT EXISTS services (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL UNIQUE,
    category        TEXT    NOT NULL,
    labor_hours     REAL    NOT NULL,          -- book time
    parts_cost      REAL    NOT NULL,          -- customer price for parts
    interval_miles  INTEGER                    -- maintenance interval, NULL if not routine
);

CREATE TABLE IF NOT EXISTS work_orders (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_name       TEXT    NOT NULL,
    phone               TEXT    NOT NULL,
    email               TEXT,
    vin                 TEXT    NOT NULL,
    year                INTEGER NOT NULL,
    make                TEXT    NOT NULL,
    model               TEXT    NOT NULL,
    trim                TEXT,
    mileage             INTEGER NOT NULL,
    labor_rate          REAL    NOT NULL,
    labor_hours         REAL    NOT NULL,
    labor_total         REAL    NOT NULL,
    parts_total         REAL    NOT NULL,
    supplies_fee        REAL    NOT NULL,
    tax                 REAL    NOT NULL,
    discount_pct        REAL    NOT NULL DEFAULT 0,
    discount            REAL    NOT NULL DEFAULT 0,
    total               REAL    NOT NULL,
    status              TEXT    NOT NULL DEFAULT 'Quoted',
    actual_labor_hours  REAL,                  -- entered when the job is completed
    final_total         REAL,                  -- recalculated at completion
    recall_count        INTEGER,               -- NULL until the recall check runs
    notes               TEXT,
    ai_summary          TEXT,                  -- saved customer explanation
    created_at          TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at          TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS work_order_items (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    work_order_id   INTEGER NOT NULL REFERENCES work_orders(id) ON DELETE CASCADE,
    service_id      INTEGER REFERENCES services(id),
    name            TEXT    NOT NULL,
    labor_hours     REAL    NOT NULL,
    parts_cost      REAL    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_orders_vin ON work_orders(vin);
