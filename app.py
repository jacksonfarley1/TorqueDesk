"""APPLICATION TIER — Flask routes (the "controller").

Each route takes a request from the browser, uses logic.py for the business
rules, db.py for the data, and integrations/ for outside services, then sends
back an HTML page or JSON.
"""
try:
    # Use Windows trusted certificates so HTTPS works on school/work networks.
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass
import csv
import hmac
import io
import secrets

from flask import (Flask, Response, abort, flash, jsonify, redirect,
                   render_template, request, session, url_for)

import db
import logic
from config import Config, check_config
from integrations import ai, nhtsa
from integrations.nhtsa import IntegrationError


def create_app(config_object=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_object)
    check_config(config_object)
    db.init_db(app)

    # ------------------------------------------------------------ security
    def csrf_token() -> str:
        """One random token per session, put in every form and fetch call."""
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return session["csrf_token"]

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def check_csrf():
        """Reject any POST that doesn't carry this session's token.

        Stops another website from tricking a logged-in browser into
        submitting forms to this app (cross-site request forgery).
        """
        if request.method == "POST":
            sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
            if not hmac.compare_digest(sent, session.get("csrf_token", "")):
                abort(400, description="Your session expired. Refresh the page and try again.")

    @app.after_request
    def security_headers(resp):
        # connect-src 'self' means the browser's JavaScript may only call this
        # Flask server, so every outside API call has to go through Flask.
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"
        )
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        return resp

    # ------------------------------------------------------- template helpers
    @app.template_filter("money")
    def money_filter(value):
        return "—" if value is None else f"${value:,.2f}"

    @app.template_filter("make")
    def make_filter(value):
        """HONDA -> Honda, but keep short brand names like BMW and GMC in capitals."""
        return value if len(value) <= 3 else value.title()

    @app.template_filter("miles")
    def miles_filter(value):
        return f"{value:,} mi"

    @app.context_processor
    def shop_settings():
        return {"settings": app.config, "statuses": logic.STATUSES}

    # -------------------------------------------------------------- pages
    @app.get("/")
    def dashboard():
        status = request.args.get("status") or None
        if status not in logic.STATUSES:
            status = None
        search = (request.args.get("q") or "").strip()[:50] or None
        orders = db.list_work_orders(status, search)
        stats = db.dashboard_stats()
        stats["approval_rate"] = (
            round(100 * stats["approved"] / stats["decided"]) if stats["decided"] else None
        )
        return render_template("dashboard.html", orders=orders, stats=stats,
                               status=status, search=search or "")

    @app.route("/orders/new", methods=["GET", "POST"])
    def new_order():
        catalog = db.list_services()
        if request.method == "GET":
            return render_template("order_form.html", catalog=catalog, form={},
                                   selected=set(), errors=[])

        # Only accept service IDs that are real numbers.
        service_ids = {int(s) for s in request.form.getlist("services") if s.isdigit()}
        data, errors = logic.validate_order_form(request.form, service_ids)
        items = [dict(r) for r in db.get_services_by_ids(service_ids)]
        if service_ids and len(items) != len(service_ids):
            errors.append("One of the selected services no longer exists.")

        if errors:
            return render_template("order_form.html", catalog=catalog, form=request.form,
                                   selected=service_ids, errors=errors), 400

        cfg = app.config
        estimate = logic.calculate_estimate(
            items, cfg["LABOR_RATE"], cfg["PARTS_TAX_RATE"],
            cfg["SUPPLIES_RATE"], cfg["SUPPLIES_CAP"], data["discount_pct"],
        )
        order_id = db.create_work_order({**data, **estimate, "labor_rate": cfg["LABOR_RATE"]},
                                        items)
        flash(f"Estimate #{order_id} created for {data['customer_name']}.", "success")
        return redirect(url_for("order_detail", order_id=order_id))

    @app.get("/orders/<int:order_id>")
    def order_detail(order_id):
        order = db.get_work_order(order_id) or abort(404)
        items = db.get_items(order_id)
        recs = logic.maintenance_recommendations(
            order["mileage"], db.list_services(),
            db.service_history(order["vin"], exclude_order_id=order_id),
            selected_ids={i["service_id"] for i in items},
        )
        allowed = sorted(logic.ALLOWED_TRANSITIONS[order["status"]],
                         key=logic.STATUSES.index)
        return render_template("order_detail.html", order=order, items=items,
                               recs=recs, allowed=allowed)

    @app.post("/orders/<int:order_id>/status")
    def change_status(order_id):
        order = db.get_work_order(order_id) or abort(404)
        new_status = request.form.get("status", "")
        if not logic.can_transition(order["status"], new_status):
            flash(f"A {order['status']} ticket can't be moved to '{new_status}'.", "error")
            return redirect(url_for("order_detail", order_id=order_id))

        actual_hours = final_total = None
        if new_status == "Completed":
            actual_hours, error = logic.parse_actual_hours(request.form.get("actual_hours"))
            if error:
                flash(error, "error")
                return redirect(url_for("order_detail", order_id=order_id))
            cfg = app.config
            final = logic.calculate_estimate(
                db.get_items(order_id), order["labor_rate"], cfg["PARTS_TAX_RATE"],
                cfg["SUPPLIES_RATE"], cfg["SUPPLIES_CAP"], order["discount_pct"],
                labor_hours_override=actual_hours,
            )
            final_total = final["total"]

        db.update_status(order_id, new_status, actual_hours, final_total)
        flash(f"Ticket #{order_id} is now {new_status}.", "success")
        return redirect(url_for("order_detail", order_id=order_id))

    @app.route("/services", methods=["GET", "POST"])
    def services():
        errors, form = [], {}
        if request.method == "POST":
            form = request.form
            data, errors = logic.validate_service_form(form)
            if not errors and db.service_name_exists(data["name"]):
                errors.append("A service with that name already exists.")
            if not errors:
                db.add_service(data)
                flash(f"Added “{data['name']}” to the service menu.", "success")
                return redirect(url_for("services"))
        return render_template("services.html", catalog=db.list_services(),
                               errors=errors, form=form), (400 if errors else 200)

    @app.get("/export.csv")
    def export_csv():
        """File integration: download every ticket as a spreadsheet-ready CSV."""
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Ticket", "Created", "Status", "Customer", "Phone", "VIN", "Year",
                         "Make", "Model", "Mileage", "Labor hrs", "Labor", "Parts",
                         "Supplies", "Tax", "Discount", "Estimate", "Final"])
        for o in db.list_work_orders():
            writer.writerow([o["id"], o["created_at"], o["status"], o["customer_name"],
                             o["phone"], o["vin"], o["year"], o["make"], o["model"],
                             o["mileage"], o["labor_hours"], o["labor_total"],
                             o["parts_total"], o["supplies_fee"], o["tax"], o["discount"],
                             o["total"], o["final_total"] or ""])
        return Response(buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=work_orders.csv"})

    # ------------------------------------------------------- JSON endpoints
    # The page's JavaScript calls these. They call the outside services.
    @app.get("/api/vin/<vin>")
    def api_decode_vin(vin):
        clean, error = logic.validate_vin(vin)
        if error:
            return jsonify(ok=False, error=error), 400
        try:
            return jsonify(ok=True, vehicle=nhtsa.decode_vin(clean))
        except IntegrationError as exc:
            return jsonify(ok=False, error=str(exc)), 502

    @app.get("/api/orders/<int:order_id>/recalls")
    def api_recalls(order_id):
        order = db.get_work_order(order_id) or abort(404)
        try:
            recalls = nhtsa.get_recalls(order["year"], order["make"], order["model"])
        except IntegrationError as exc:
            return jsonify(ok=False, error=str(exc)), 502
        db.save_recall_count(order_id, len(recalls))
        return jsonify(ok=True, count=len(recalls), recalls=recalls)

    @app.post("/api/orders/<int:order_id>/explain")
    def api_explain(order_id):
        order = db.get_work_order(order_id) or abort(404)
        items = db.get_items(order_id)
        recs = logic.maintenance_recommendations(
            order["mileage"], db.list_services(),
            db.service_history(order["vin"], exclude_order_id=order_id),
            selected_ids={i["service_id"] for i in items},
        )
        try:
            text = ai.explain_estimate(order, items, recs)
        except IntegrationError as exc:
            return jsonify(ok=False, error=str(exc)), 502
        db.save_ai_summary(order_id, text)
        return jsonify(ok=True, text=text)

    # ------------------------------------------------------- error pages
    def _error(code, title, message):
        if request.path.startswith("/api/"):
            return jsonify(ok=False, error=message), code
        return render_template("error.html", code=code, title=title, message=message), code

    @app.errorhandler(400)
    def bad_request(err):
        return _error(400, "Something was off with that request", err.description)

    @app.errorhandler(404)
    def not_found(_err):
        return _error(404, "Page not found", "That page or ticket doesn't exist.")

    @app.errorhandler(500)
    def server_error(_err):
        return _error(500, "Something went wrong", "The error has been logged. Please try again.")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=False)
