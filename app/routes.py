"""The web pages of the review app: the list, one application, recording a decision, the export.

Input:  HTTP requests from the staff member's browser
Output: HTML pages, redirects and decisions.csv

Pages:
  GET  /                                  list of applications, with filters
  GET  /applications/<id>                 the application, rule results, the DRAFT, decision history
  POST /applications/<id>/decisions       record a decision (a new row; earlier ones are kept)
  GET  /decisions.csv                     download every decision

Applicant text is shown through Jinja, which escapes HTML, so "<script>" appears as text.
No template uses |safe.
"""
from contextlib import closing
from pathlib import Path

from flask import Flask, Response, abort, redirect, render_template, request, url_for

from app import db
from app.data import ReviewData, build_rows, filter_rows
from brasswork.config import DECISION_LABELS

# Free-text fields shown in a scrollable box because they can be very long.
LONG_TEXT_FIELDS = ("experience", "project_idea")


def create_app(data: ReviewData, db_path: Path) -> Flask:
    """Build the Flask app around already-loaded data and the decisions database file."""
    app = Flask(__name__)  # templates are found in app/templates
    db.connect(db_path).close()  # create the table now, so a bad path fails at start-up, not later

    def open_db():
        """A database connection that is closed again at the end of the `with` block."""
        return closing(db.connect(db_path))

    @app.context_processor
    def shared_values() -> dict:
        """Values every template can use."""
        return {"decision_labels": DECISION_LABELS, "area_names": data.area_names}

    @app.get("/")
    def application_list() -> str:
        """The list page. Filters come from the URL, e.g. /?area=ELEC&decision=none"""
        filters = {name: request.args.get(name, "") for name in ("search", "area", "rules", "review", "decision")}
        with open_db() as connection:
            latest = db.latest_decisions(connection)
        rows = build_rows(data, latest)
        shown = filter_rows(rows, **filters)
        return render_template("list.html", rows=shown, total=len(rows), filters=filters)

    def show_application(application_id: str, errors: list[str] | None = None,
                         form: dict | None = None, status: int = 200) -> tuple[str, int]:
        """The detail page; also used to show the form again with error messages."""
        if application_id not in data.applications:
            abort(404)
        with open_db() as connection:
            decisions = db.history(connection, application_id)
        page = render_template(
            "detail.html",
            application_id=application_id,
            application=data.applications[application_id],
            line_number=data.line_numbers[application_id],
            rule_rows=data.rule_rows.get(application_id, []),
            draft=data.drafts.get(application_id),
            replaced=data.replaced.get(application_id, []),
            decisions=decisions,
            long_text_fields=LONG_TEXT_FIELDS,
            errors=errors or [],
            form=form or {},
            saved=request.args.get("saved") == "1",
        )
        return page, status

    @app.get("/applications/<application_id>")
    def application_detail(application_id: str) -> tuple[str, int]:
        """One application with everything a reviewer needs."""
        return show_application(application_id)

    @app.post("/applications/<application_id>/decisions")
    def record_decision(application_id: str):
        """Save the staff member's decision, then go back to the page (so a refresh doesn't save it twice)."""
        if application_id not in data.applications:
            abort(404)
        form = {name: request.form.get(name, "") for name in ("decision", "reason", "reviewer")}
        problems = db.check_decision(**form)
        if problems:  # show the form again with what they typed, and say what's wrong
            return show_application(application_id, errors=problems, form=form, status=400)
        with open_db() as connection:
            db.add_decision(connection, application_id, **form)
        return redirect(url_for("application_detail", application_id=application_id, saved=1))

    @app.get("/decisions.csv")
    def export_decisions() -> Response:
        """Download every decision ever recorded as decisions.csv (UTF-8)."""
        with open_db() as connection:
            text = db.decisions_csv(connection)
        return Response(text, mimetype="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=decisions.csv"})

    return app
