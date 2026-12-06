"""Unit tests for the business rules. Run with:  python -m pytest"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import logic  # noqa: E402

OIL = {"id": 1, "name": "Oil change", "labor_hours": 0.5, "parts_cost": 69.0, "interval_miles": 5000}
BRAKES = {"id": 2, "name": "Front brakes", "labor_hours": 1.8, "parts_cost": 210.0, "interval_miles": None}
ROTATE = {"id": 3, "name": "Tire rotation", "labor_hours": 0.5, "parts_cost": 0.0, "interval_miles": 7500}


def test_valid_vin_passes_check_digit():
    vin, err = logic.validate_vin(" 1hgcm82633a004352 ")
    assert err is None and vin == "1HGCM82633A004352"


def test_vin_typo_fails_check_digit():
    _, err = logic.validate_vin("1HGCM82633A004353")
    assert "check-digit" in err


def test_vin_rejects_letter_o():
    _, err = logic.validate_vin("1HGCM82633A0O4352")
    assert "I, O, or Q" in err


def test_estimate_math():
    est = logic.calculate_estimate([OIL, BRAKES], labor_rate=125, tax_rate=0.09,
                                   supplies_rate=0.08, supplies_cap=40, discount_pct=10)
    assert est["labor_hours"] == 2.3
    assert est["labor_total"] == 287.50          # 2.3 x 125
    assert est["parts_total"] == 279.00
    assert est["supplies_fee"] == 23.00          # 8% of 287.50
    assert est["tax"] == 25.11                   # 9% of parts only
    assert est["discount"] == 28.75              # 10% of labor
    assert est["total"] == 585.86


def test_supplies_fee_is_capped():
    big_job = [{"labor_hours": 10, "parts_cost": 0}]
    est = logic.calculate_estimate(big_job, 125, 0.09, 0.08, 40)
    assert est["supplies_fee"] == 40


def test_actual_hours_override():
    est = logic.calculate_estimate([BRAKES], 125, 0.09, 0.08, 40, labor_hours_override=2.5)
    assert est["labor_total"] == 312.50


def test_recommendations_use_history():
    history = [{"service_id": 1, "mileage": 143100}, {"service_id": 3, "mileage": 143100}]
    recs = logic.maintenance_recommendations(148500, [OIL, BRAKES, ROTATE], history)
    names = [r["name"] for r in recs]
    assert names == ["Oil change"]               # 5,400 mi since oil; rotation not due yet
    assert recs[0]["overdue_by"] == 400


def test_recommendations_skip_selected_services():
    recs = logic.maintenance_recommendations(148500, [OIL, ROTATE], [], selected_ids={1})
    assert [r["name"] for r in recs] == ["Tire rotation"]


def test_status_rules():
    assert logic.can_transition("Quoted", "Approved")
    assert not logic.can_transition("Quoted", "Completed")
    assert not logic.can_transition("Completed", "Quoted")


def test_order_form_collects_errors():
    form = {"customer_name": "J", "phone": "123", "vin": "BAD", "year": "abc",
            "make": "", "model": "", "mileage": "-5"}
    _, errors = logic.validate_order_form(form, set())
    assert len(errors) >= 6
