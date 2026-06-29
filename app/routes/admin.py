import json

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required

from app.utils import slugify
from app.extensions import db
from app.models import LifecycleTemplate
from app.services.aws_client import log_action

admin_bp = Blueprint("admin", __name__)


@admin_bp.route("/templates")
@login_required
def list_templates():
    templates = LifecycleTemplate.query.order_by(LifecycleTemplate.name).all()
    return render_template("admin/templates.html", templates=templates)


@admin_bp.route("/templates/new", methods=["GET", "POST"])
@login_required
def create_template():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        slug = request.form.get("slug", "").strip() or slugify(name)
        description = request.form.get("description", "").strip()
        rule_json = request.form.get("rule_definition", "").strip()

        if not name or not rule_json:
            flash("Name and rule JSON are required.", "danger")
            return render_template("admin/template_form.html", template=None)

        if LifecycleTemplate.query.filter_by(slug=slug).first():
            flash("A template with that slug already exists.", "danger")
            return render_template("admin/template_form.html", template=None)

        try:
            parsed = json.loads(rule_json)
            if "ID" not in parsed:
                raise ValueError("Rule JSON must include an 'ID' field.")
        except (json.JSONDecodeError, ValueError) as error:
            flash(f"Invalid rule JSON: {error}", "danger")
            return render_template("admin/template_form.html", template=None)

        template = LifecycleTemplate(
            name=name,
            slug=slug,
            description=description or None,
            rule_definition=json.dumps(parsed),
            is_system=False,
            is_active=request.form.get("is_active") == "on",
        )
        db.session.add(template)
        db.session.commit()

        log_action(
            "template.created",
            "lifecycle_template",
            resource_id=template.slug,
            details={"name": template.name},
        )
        flash(f"Template '{template.name}' created.", "success")
        return redirect(url_for("admin.list_templates"))

    return render_template("admin/template_form.html", template=None)


@admin_bp.route("/templates/<int:template_id>/edit", methods=["GET", "POST"])
@login_required
def edit_template(template_id):
    template = db.session.get(LifecycleTemplate, template_id)
    if not template:
        flash("Template not found.", "danger")
        return redirect(url_for("admin.list_templates"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        slug = request.form.get("slug", "").strip() or slugify(name)
        description = request.form.get("description", "").strip()
        rule_json = request.form.get("rule_definition", "").strip()

        if not name or not rule_json:
            flash("Name and rule JSON are required.", "danger")
            return render_template("admin/template_form.html", template=template)

        existing = LifecycleTemplate.query.filter_by(slug=slug).first()
        if existing and existing.id != template.id:
            flash("A template with that slug already exists.", "danger")
            return render_template("admin/template_form.html", template=template)

        try:
            parsed = json.loads(rule_json)
            if "ID" not in parsed:
                raise ValueError("Rule JSON must include an 'ID' field.")
        except (json.JSONDecodeError, ValueError) as error:
            flash(f"Invalid rule JSON: {error}", "danger")
            return render_template("admin/template_form.html", template=template)

        template.name = name
        template.slug = slug
        template.description = description or None
        template.rule_definition = json.dumps(parsed)
        template.is_active = request.form.get("is_active") == "on"
        db.session.commit()

        log_action(
            "template.updated",
            "lifecycle_template",
            resource_id=template.slug,
            details={"name": template.name},
        )
        flash(f"Template '{template.name}' updated.", "success")
        return redirect(url_for("admin.list_templates"))

    return render_template("admin/template_form.html", template=template)
