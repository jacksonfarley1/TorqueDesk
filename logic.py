"""APPLICATION TIER — business logic.

Plain Python with no Flask and no database code, so every rule here can be
unit-tested on its own (see tests/test_logic.py).
"""
import re
from datetime import date

# ------------------------------------------------------------------- statuses
STATUSES = ["Quoted", "Approved", "In Progress", "Completed", "Declined"]

# Which moves are allowed from each status. Anything else is rejected.
ALLOWED_TRANSITIONS = {
    "Quoted": {"Approved", "Declined"},
    "Approved": {"In Progress", "Declined"},
    "In Progress": {"Completed"},
    "Completed": set(),
    "Declined": {"Quoted"},          # customer changed their mind: re-open
}


def can_transition(current: str, new: str) -> bool:
    return new in ALLOWED_TRANSITIONS.get(current, set())


# ------------------------------------------------------------------------ VIN
# Every VIN sold in North America since 1981 has a check digit in position 9,
# calculated from the other 16 characters. Checking it catches typos before
# we call the NHTSA API.
_VIN_VALUES = {
    **{str(d): d for d in range(10)},
    "A": 1, "B": 2, "C": 3, "D": 4, "E": 5, "F": 6, "G": 7, "H": 8,
    "J": 1, "K": 2, "L": 3, "M": 4, "N": 5, "P": 7, "R": 9,
    "S": 2, "T": 3, "U": 4, "V": 5, "W": 6, "X": 7, "Y": 8, "Z": 9,
}
_VIN_WEIGHTS = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]
_VIN_PATTERN = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")   # no I, O or Q


def vin_check_digit(vin: str) -> str:
    total = sum(_VIN_VALUES[ch] * w for ch, w in zip(vin, _VIN_WEIGHTS))
    remainder = total % 11
    return "X" if remainder == 10 else str(remainder)


def validate_vin(raw: str):
    """Return (clean_vin, None) if valid, or (None, error message)."""
    vin = (raw or "").strip().upper().replace(" ", "")
    if len(vin) != 17:
        return None, "A VIN must be exactly 17 characters."
    if not _VIN_PATTERN.match(vin):
        return None, "A VIN can only contain letters and numbers, and never I, O, or Q."
    if vin[8] != vin_check_digit(vin):
        return None, "That VIN doesn't pass the check-digit test. Please re-check it for typos."
    return vin, None


# ------------------------------------------------------------------- estimate
def money(value: float) -> float:
    return round(value + 1e-9, 2)


def calculate_estimate(items, labor_rate, tax_rate, supplies_rate, supplies_cap,
                       discount_pct=0.0, labor_hours_override=None):
    """Price a repair ticket.

    labor     = book hours x shop labor rate
    supplies  = supplies_rate x labor, capped at supplies_cap
    tax       = tax_rate x parts (labor is not taxed)
    discount  = discount_pct % off labor only
    total     = labor + parts + supplies + tax - discount

    labor_hours_override is used at completion, when the tech's actual hours
    replace the book hours.
    """
    book_hours = sum(float(i["labor_hours"]) for i in items)
    hours = book_hours if labor_hours_override is None else float(labor_hours_override)
    parts = sum(float(i["parts_cost"]) for i in items)

    labor_total = money(hours * labor_rate)
    supplies = money(min(labor_total * supplies_rate, supplies_cap))
    tax = money(parts * tax_rate)
    discount = money(labor_total * discount_pct / 100)
    total = money(labor_total + parts + supplies + tax - discount)

    return {
        "labor_hours": round(hours, 2),
        "labor_total": labor_total,
        "parts_total": money(parts),
        "supplies_fee": supplies,
        "tax": tax,
        "discount": discount,
        "total": total,
    }


# --------------------------------------------------- maintenance recommendations
def maintenance_recommendations(mileage, catalog, history, selected_ids=()):
    """Decide which routine services are due, using the car's service history.

    For each service with an interval:
      - done here before  -> due when (current miles - last miles) >= interval
      - never done here   -> due when current miles >= interval (we have no record)
    Services already on this ticket are skipped.
    """
    last_done = {}
    for row in history:                      # history is sorted newest first
        last_done.setdefault(row["service_id"], row["mileage"])

    recs = []
    for svc in catalog:
        interval = svc["interval_miles"]
        if not interval or svc["id"] in selected_ids:
            continue
        if svc["id"] in last_done:
            since = mileage - last_done[svc["id"]]
            basis = f"last done here at {last_done[svc['id']]:,} mi"
        else:
            since = mileage
            basis = "no record of it at this shop"
        if since >= interval:
            recs.append({
                "id": svc["id"],
                "name": svc["name"],
                "overdue_by": since - interval,
                "interval": interval,
                "basis": basis,
                "has_record": svc["id"] in last_done,
            })
    # Services we have a record for come first (we know they're overdue),
    # then the ones we have no history for.
    return sorted(recs, key=lambda r: (r["has_record"], r["overdue_by"]), reverse=True)


# --------------------------------------------------------------- form checks
_PHONE_PATTERN = re.compile(r"^\+?[\d\s().-]{10,20}$")
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _number(form, field, label, errors, minimum=None, maximum=None, integer=False):
    raw = (form.get(field) or "").replace(",", "").strip()
    try:
        value = int(raw) if integer else float(raw)
    except ValueError:
        errors.append(f"{label} must be a number.")
        return None
    if minimum is not None and value < minimum:
        errors.append(f"{label} must be at least {minimum}.")
    if maximum is not None and value > maximum:
        errors.append(f"{label} must be {maximum:,} or less.")
    return value


def validate_order_form(form, service_ids):
    """Server-side validation for a new work order.

    The JavaScript checks the same things first for speed, but this is the
    check that counts, because anyone can turn JavaScript off or send a
    request without using the form.
    """
    errors = []
    data = {}

    data["customer_name"] = (form.get("customer_name") or "").strip()
    if not 2 <= len(data["customer_name"]) <= 80:
        errors.append("Customer name must be 2 to 80 characters.")

    data["phone"] = (form.get("phone") or "").strip()
    if not _PHONE_PATTERN.match(data["phone"]) or len(re.sub(r"\D", "", data["phone"])) < 10:
        errors.append("Enter a phone number with at least 10 digits.")

    data["email"] = (form.get("email") or "").strip() or None
    if data["email"] and not _EMAIL_PATTERN.match(data["email"]):
        errors.append("That email address doesn't look right.")

    vin, vin_error = validate_vin(form.get("vin"))
    data["vin"] = vin
    if vin_error:
        errors.append(vin_error)

    this_year = date.today().year
    data["year"] = _number(form, "year", "Model year", errors, 1981, this_year + 1, integer=True)
    data["make"] = (form.get("make") or "").strip().upper()
    data["model"] = (form.get("model") or "").strip()
    data["trim"] = (form.get("trim") or "").strip() or None
    if not data["make"] or not data["model"]:
        errors.append("Make and model are required. Use Decode VIN or type them in.")

    data["mileage"] = _number(form, "mileage", "Mileage", errors, 0, 999999, integer=True)
    data["discount_pct"] = _number(form, "discount_pct", "Labor discount", errors, 0, 20) \
        if (form.get("discount_pct") or "").strip() else 0.0

    data["notes"] = (form.get("notes") or "").strip()[:500] or None

    if not service_ids:
        errors.append("Choose at least one service.")

    return data, errors


def validate_service_form(form):
    errors = []
    data = {
        "name": (form.get("name") or "").strip(),
        "category": (form.get("category") or "").strip(),
    }
    if not 3 <= len(data["name"]) <= 60:
        errors.append("Service name must be 3 to 60 characters.")
    if not 3 <= len(data["category"]) <= 30:
        errors.append("Category must be 3 to 30 characters.")
    data["labor_hours"] = _number(form, "labor_hours", "Labor hours", errors, 0, 40)
    data["parts_cost"] = _number(form, "parts_cost", "Parts cost", errors, 0, 20000)
    if (form.get("interval_miles") or "").strip():
        data["interval_miles"] = _number(form, "interval_miles", "Interval", errors,
                                         1000, 200000, integer=True)
    else:
        data["interval_miles"] = None
    return data, errors


def parse_actual_hours(raw):
    """Validate the actual labor hours typed in when a job is completed."""
    try:
        hours = float((raw or "").strip())
    except ValueError:
        return None, "Actual labor hours must be a number."
    if not 0 <= hours <= 80:
        return None, "Actual labor hours must be between 0 and 80."
    return hours, None
