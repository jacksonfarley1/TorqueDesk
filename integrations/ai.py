"""INTEGRATION: AI customer explanation (class key, gpt-5.4-nano).

Business purpose: service advisors spend a lot of time explaining estimates to
customers. This writes a short, plain-English text the advisor can review and
send, explaining what each job is, why it matters, and the total.
"""
import requests
from flask import current_app

from integrations.nhtsa import IntegrationError

_cached_key = None  # ChatGPT key from the class key service, kept in memory only


def _get_openai_key() -> str:
    """Return the ChatGPT key.

    1. If OPENAI_API_KEY is set in .env, use it.
    2. Otherwise send CLASS_API_KEY to the class key service in the x-api-key
       header. It answers {"success": "<chatgpt key>"} or {"error": "..."}.
       The key is kept in memory (never written to disk or sent to the browser).
    """
    global _cached_key
    cfg = current_app.config
    if cfg.get("OPENAI_API_KEY"):
        return cfg["OPENAI_API_KEY"]
    if _cached_key:
        return _cached_key
    if not cfg.get("CLASS_API_KEY"):
        raise IntegrationError("AI explanations aren't set up. Add CLASS_API_KEY to the .env file.")

    try:
        resp = requests.get(cfg["KEY_SERVICE_URL"],
                            headers={"x-api-key": cfg["CLASS_API_KEY"]}, timeout=10)
        data = resp.json()
    except requests.Timeout:
        raise IntegrationError("The class key service took too long. Try again in a moment.")
    except (requests.RequestException, ValueError):
        current_app.logger.exception("Class key service failed")
        raise IntegrationError("Couldn't reach the class key service. Try again later.")

    if resp.status_code != 200 or not data.get("success"):
        current_app.logger.error("Class key service error: %s", data.get("error"))
        raise IntegrationError("The class key service rejected CLASS_API_KEY. "
                               "Generate a new one and update .env.")
    _cached_key = data["success"]
    return _cached_key

SYSTEM_PROMPT = (
    "You are a friendly service advisor at an independent auto repair shop. "
    "Write a short message (120-180 words) to the customer explaining their repair "
    "estimate in plain English. For each service, say in one sentence what it is and "
    "why it matters. Mention the total price exactly as given. If open recalls are "
    "listed, tell them recalls are repaired free at a dealer. Do not invent prices, "
    "parts, or problems that are not in the estimate. No markdown, no headings."
)


def _build_prompt(order, items, recommendations) -> str:
    lines = [
        f"Customer first name: {order['customer_name'].split()[0]}",
        f"Vehicle: {order['year']} {order['make'] if len(order['make']) <= 3 else order['make'].title()} {order['model']} at {order['mileage']:,} miles",
        "Services on the estimate:",
    ]
    lines += [f"- {i['name']}" for i in items]
    lines.append(f"Estimate total (tax included): ${order['total']:,.2f}")
    if order["recall_count"]:
        lines.append(f"Open NHTSA recalls for this model: {order['recall_count']}")
    if recommendations:
        lines.append("Also coming due (optional, mention briefly): "
                     + ", ".join(r["name"] for r in recommendations[:3]))
    return "\n".join(lines)


def explain_estimate(order, items, recommendations) -> str:
    """Send the estimate to the chat completions API and return the reply text."""
    global _cached_key
    cfg = current_app.config
    api_key = _get_openai_key()
    base_url = (cfg.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")

    try:
        resp = requests.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": cfg["OPENAI_MODEL"],
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": _build_prompt(order, items, recommendations)},
                ],
            },
            timeout=30,
        )
    except requests.Timeout:
        raise IntegrationError("The AI service took too long. Try again in a moment.")
    except requests.RequestException:
        current_app.logger.exception("AI request failed")
        raise IntegrationError("Couldn't reach the AI service. Try again later.")

    if resp.status_code == 401:
        _cached_key = None  # key was rotated: fetch a fresh one next time
    if resp.status_code != 200:
        current_app.logger.error("AI service error %s: %s", resp.status_code, resp.text[:300])
        raise IntegrationError("The AI service didn't accept the request. Try again in a moment.")

    try:
        text = (resp.json()["choices"][0]["message"]["content"] or "").strip()
    except (ValueError, KeyError, IndexError, TypeError):
        current_app.logger.error("Unexpected AI response: %s", resp.text[:300])
        raise IntegrationError("The AI service sent back something unexpected. Try again.")

    if not text:
        raise IntegrationError("The AI service returned an empty answer. Try again.")
    return text
