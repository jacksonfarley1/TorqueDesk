"""Configuration: every secret and business setting comes from environment variables.

python-dotenv copies the values from a local .env file into os.environ when the
app starts. .env is listed in .gitignore so secrets never reach GitHub; only
.env.example (with placeholder values) is committed.
"""
import os

from dotenv import load_dotenv

load_dotenv()  # reads .env in the project folder, if one exists


def _float(name: str, default: str) -> float:
    """Read a number from the environment, falling back to a safe default."""
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return float(default)


class Config:
    # Signs the session cookie (flash messages + CSRF token). Required.
    SECRET_KEY = os.environ.get("FLASK_SECRET_KEY")

    # Class AI key and model, used for the customer explanation feature.
    OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
    OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-5.4-nano")
    OPENAI_BASE_URL = os.environ.get("OPENAI_BASE_URL") or None  # optional

    # NHTSA public APIs (free, no key). URLs kept here so they are easy to change.
    VIN_API_URL = os.environ.get(
        "VIN_API_URL", "https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues"
    )
    RECALL_API_URL = os.environ.get(
        "RECALL_API_URL", "https://api.nhtsa.gov/recalls/recallsByVehicle"
    )

    # SQLite database file.
    DATABASE_PATH = os.environ.get("DATABASE_PATH", "torquedesk.db")

    # Shop pricing settings.
    LABOR_RATE = _float("LABOR_RATE", "125")            # dollars per labor hour
    PARTS_TAX_RATE = _float("PARTS_TAX_RATE", "0.09")    # sales tax on parts only
    SUPPLIES_RATE = _float("SUPPLIES_RATE", "0.08")      # shop supplies, % of labor
    SUPPLIES_CAP = _float("SUPPLIES_CAP", "40")          # shop supplies maximum


def check_config(config) -> None:
    """Stop at start-up with a clear message if the required secret is missing."""
    if not config.SECRET_KEY:
        raise RuntimeError(
            "FLASK_SECRET_KEY is not set. Copy .env.example to .env and fill it in."
        )
