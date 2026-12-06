"""INTEGRATION: NHTSA's free public vehicle APIs (no API key required).

  - vPIC VIN decoder: VIN in, year/make/model/engine out
  - Recalls API: year/make/model in, list of safety recalls out

Only Flask calls these. The browser never talks to NHTSA directly.
"""
import requests
from flask import current_app

TIMEOUT_SECONDS = 8


class IntegrationError(Exception):
    """Raised with a message that is safe to show to the user."""


def decode_vin(vin: str) -> dict:
    url = f"{current_app.config['VIN_API_URL']}/{vin}"
    try:
        resp = requests.get(url, params={"format": "json"}, timeout=TIMEOUT_SECONDS)
        resp.raise_for_status()
        result = resp.json()["Results"][0]
    except requests.Timeout:
        raise IntegrationError("The VIN lookup service took too long. Enter the vehicle details by hand.")
    except (requests.RequestException, ValueError, KeyError, IndexError):
        current_app.logger.exception("VIN decode failed")
        raise IntegrationError("The VIN lookup service is unavailable right now. Enter the vehicle details by hand.")

    # NHTSA returns ErrorCode "0" for a clean decode. Other codes can still
    # include a make/model, so we only give up if those are missing.
    if not result.get("Make") or not result.get("ModelYear"):
        raise IntegrationError("NHTSA couldn't match that VIN to a vehicle.")

    engine = []
    if result.get("DisplacementL"):
        try:
            engine.append(f"{float(result['DisplacementL']):.1f}L")
        except ValueError:
            pass
    if result.get("EngineCylinders"):
        engine.append(f"{result['EngineCylinders']}-cyl")

    return {
        "year": int(result["ModelYear"]),
        "make": result["Make"].upper(),
        "model": result.get("Model") or "",
        "trim": result.get("Trim") or "",
        "engine": " ".join(engine),
        "body": result.get("BodyClass") or "",
        "fuel": result.get("FuelTypePrimary") or "",
    }


def get_recalls(year: int, make: str, model: str) -> list[dict]:
    params = {"make": make, "model": model, "modelYear": year}
    try:
        resp = requests.get(current_app.config["RECALL_API_URL"], params=params,
                            timeout=TIMEOUT_SECONDS)
        # NHTSA answers 400 when it has no data for a make/model; treat as none.
        if resp.status_code == 400:
            return []
        resp.raise_for_status()
        results = resp.json().get("results", [])
    except requests.Timeout:
        raise IntegrationError("The recall service took too long. Try again in a minute.")
    except (requests.RequestException, ValueError):
        current_app.logger.exception("Recall lookup failed")
        raise IntegrationError("The recall service is unavailable right now. Try again later.")

    # Keep only the fields the page needs, and trim the long text.
    return [
        {
            "campaign": r.get("NHTSACampaignNumber", ""),
            "date": r.get("ReportReceivedDate", ""),
            "component": r.get("Component", "").title(),
            "summary": (r.get("Summary") or "")[:600],
            "remedy": (r.get("Remedy") or "")[:400],
            "park_it": bool(r.get("parkIt")),
        }
        for r in results
    ]
