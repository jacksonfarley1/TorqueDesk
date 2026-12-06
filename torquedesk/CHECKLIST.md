# Requirements Checklist: TorqueDesk

## Presentation Tier (Client Side)
- [x] HTML pages built with Flask/Jinja templates, using a shared base layout. All pages extend `templates/base.html`.
- [x] Custom CSS styling with a consistent color scheme and typography. `static/css/style.css` uses one palette and type scale defined as CSS variables. No framework is used.
- [x] JavaScript used in a meaningful way. `static/js/app.js` validates forms before they're sent (including the VIN check digit), shows a live price preview, decodes the VIN, checks recalls and requests the AI explanation. Server-side validation is also in `logic.py`.
- [x] Usable on both a computer and a phone screen. Responsive layout: a hamburger menu and stacked ticket cards on phones.

## Application Tier (Server Side)
- [x] A Flask application with at least three routes, at least one accepting POST. It has 9 routes, with POST on `/orders/new`, `/orders/<id>/status`, `/services` and `/api/orders/<id>/explain`.
- [x] Business logic written in Python, in `logic.py`: estimate pricing (labor, supplies cap, tax on parts, discount), VIN check-digit validation, mileage-based maintenance recommendations, the status-workflow rules, and the final bill from actual hours.
- [x] Input validation and error handling. Invalid input shows friendly messages. There are custom 400/404/500 pages, and outside-service failures return friendly JSON errors.

## Data Tier
- [x] Data is saved and loaded between sessions in **SQLite** (`db.py`, `schema.sql`). Records are created (tickets, services), read, and updated (status, final total, recall count, AI explanation).

## Configuration and Security
- [x] All secrets are loaded from environment variables (`config.py`, python-dotenv).
- [x] A `.env` file is used locally, listed in `.gitignore`, and never committed.
- [x] A `.env.example` file shows the variable names with placeholder values.
- [x] No calls to external services from JavaScript. All of them go through Flask, and the Content-Security-Policy `connect-src 'self'` enforces this.

## Integration
- [x] AI API (`gpt-5.4-nano`, class key) writes a plain-English estimate explanation for the customer (`integrations/ai.py`).
- [x] **Bonus: third-party API other than AI.** The NHTSA VIN decoder and NHTSA Recalls API (`integrations/nhtsa.py`).
- [x] CSV export of all work orders (`/export.csv`).

## GitHub Repository and Documentation
- [x] Code is in a new GitHub repository created for this project.
- [x] The repository is public, or the instructor has been added as a collaborator.
- [x] `README.md` explains what the app does, how to install and run it, and the environment variables it needs.

## Bonus Points
- [x] Database (+5): SQLite, with create, read and update
- [x] Third-party non-AI API (+5): NHTSA vPIC and Recalls
