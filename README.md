# TorqueDesk

**Repair estimates, recall checks and service history for small independent auto shops.**

Small repair shops still write a lot of estimates by hand or in spreadsheets. Service advisors key in the vehicle details themselves (and make typos), add up labor and parts by hand, forget to mention maintenance that's coming due, and spend time on the phone explaining what each job is. TorqueDesk handles all of that in one place:

- **Write an estimate in about a minute.** Paste the VIN and NHTSA fills in the year, make and model. Pick services from the shop's menu and a live price preview shows labor, parts, shop supplies, tax and discount.
- **Get accurate totals every time.** The Flask server prices every ticket in Python, using the shop's labor rate and tax settings.
- **Sell the work that's due.** The app checks the car's service history at the shop and lists the maintenance that's overdue.
- **Check for open safety recalls.** One click queries NHTSA's recall database and flags any "park it" recalls.
- **Explain the estimate to the customer.** AI drafts a plain-English text message the advisor reviews and sends.
- **Track each job.** Tickets move from Quoted to Approved to In Progress to Completed (or Declined). The final bill uses the tech's actual labor hours.
- **Export to a spreadsheet.** All tickets download as a CSV for Excel or QuickBooks.

![Architecture](docs/architecture.png)

## Tech stack

| Tier | What | Files |
|---|---|---|
| Presentation | Jinja templates with a shared `base.html`, custom CSS (responsive for phone and computer), vanilla JavaScript | `templates/`, `static/` |
| Application | Flask routes, business rules, outside-service integrations | `app.py`, `logic.py`, `integrations/` |
| Data | SQLite (create, read, update) using parameterized queries | `db.py`, `schema.sql` |
| Config | Environment variables loaded from `.env` with python-dotenv | `config.py`, `.env.example` |

**Integrations**
- [NHTSA vPIC VIN decoder](https://vpic.nhtsa.dot.gov/api/): free public API, no key needed
- [NHTSA Recalls API](https://www.nhtsa.gov/nhtsa-datasets-and-apis): free public API, no key needed
- AI API (`gpt-5.4-nano`, class key): writes the customer explanation
- CSV export (`/export.csv`)

## Install and run

Requires Python 3.10 or newer.

```bash
git clone https://github.com/<your-username>/torquedesk.git
cd torquedesk

python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate

pip install -r requirements.txt

# Create your .env from the template, then edit it
cp .env.example .env            # Windows: copy .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"   # paste the result into FLASK_SECRET_KEY

flask --app app run
```

Open http://127.0.0.1:5000. The SQLite database (`torquedesk.db`) is created on the first run and loaded with a starter service menu and a few sample tickets.

To run the unit tests:

```bash
python -m pytest
```

## Environment variables

| Variable | Required | What it does |
|---|---|---|
| `FLASK_SECRET_KEY` | **Yes** | Signs the session cookie used for flash messages and the CSRF token. The app refuses to start without it. |
| `OPENAI_API_KEY` | For AI | Class API key used for customer explanations. Without it, the rest of the app still works and the AI button shows a friendly message. |
| `OPENAI_MODEL` | No | Defaults to `gpt-5.4-nano`. |
| `OPENAI_BASE_URL` | No | Only needed if the class key uses a different endpoint. |
| `VIN_API_URL`, `RECALL_API_URL` | No | NHTSA endpoints. The defaults are already set. |
| `DATABASE_PATH` | No | SQLite file. Defaults to `torquedesk.db`. |
| `LABOR_RATE`, `PARTS_TAX_RATE`, `SUPPLIES_RATE`, `SUPPLIES_CAP` | No | Shop pricing. Defaults are $125/hr, 9% tax on parts, and shop supplies at 8% of labor capped at $40. |

`.env` is listed in `.gitignore` and is never committed. `.env.example` shows every variable name with a placeholder value.

## Routes

| Method | Route | Purpose |
|---|---|---|
| GET | `/` | Dashboard with stats, status filters, search and the work-order list |
| GET, POST | `/orders/new` | Estimate form. The POST validates the input, prices the ticket and saves it |
| GET | `/orders/<id>` | Ticket with totals, recommendations, recalls and AI explanation |
| POST | `/orders/<id>/status` | Move a ticket through its workflow. Completion records actual hours |
| GET, POST | `/services` | View the service menu and add a service |
| GET | `/export.csv` | Download all tickets as CSV |
| GET | `/api/vin/<vin>` | JSON. Validates the VIN, then decodes it through NHTSA |
| GET | `/api/orders/<id>/recalls` | JSON. Gets recalls from NHTSA and saves the count |
| POST | `/api/orders/<id>/explain` | JSON. Gets the AI explanation and saves it to the ticket |

## Security

- **No secrets in code.** Every key comes from environment variables, `.env` is git-ignored, and the app won't start without a secret key.
- **Validation in two places.** JavaScript checks input in the browser for speed, and `logic.py` checks everything again on the server. The VIN must also pass the check-digit test.
- **Friendly error handling.** Bad input shows a message instead of crashing. 400, 404 and 500 errors get friendly pages (or JSON for `/api/` routes). If an outside service times out or goes down, the user sees a message, the error is logged, and the rest of the app keeps working.
- **SQL injection protection.** Every query uses `?` placeholders.
- **CSRF protection.** Every POST must carry a random per-session token.
- **XSS protection.** Jinja auto-escapes all output, and JavaScript inserts API text with `textContent`, never `innerHTML`.
- **Security headers.** A Content-Security-Policy with `connect-src 'self'` means the browser can only call this Flask server, so every outside API call has to go through Flask. The app also sends `X-Frame-Options: DENY` and `nosniff`.
- **Locked-down workflow.** Status changes are checked against an allowed-transitions table, so a Quoted ticket can't jump straight to Completed.
- **Prices set by the server.** Totals are always calculated by the server. The JavaScript preview is for display only.

## Project structure

```
torquedesk/
├── app.py               # routes, CSRF, security headers, error pages
├── logic.py             # business rules (no Flask, unit-tested)
├── db.py                # all SQLite access + sample data
├── schema.sql           # table definitions
├── config.py            # reads environment variables
├── integrations/
│   ├── nhtsa.py         # VIN decode + recalls
│   └── ai.py            # customer explanation
├── templates/           # base.html + pages
├── static/css, js, img
├── tests/test_logic.py
├── docs/architecture.png
├── .env.example
├── .gitignore
├── requirements.txt
└── CHECKLIST.md
```
