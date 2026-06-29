from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required

from app.utils import slugify
from app.extensions import db
from app.models import Client
from app.services.aws_client import format_connection_error, log_action, test_client_connection

clients_bp = Blueprint("clients", __name__)


def _get_client_or_404(client_id):
    return db.session.get(Client, client_id)


@clients_bp.route("/")
@login_required
def list_clients():
    clients = Client.query.order_by(Client.name).all()
    return render_template("clients/list.html", clients=clients)


@clients_bp.route("/new", methods=["GET", "POST"])
@login_required
def create_client():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        slug = request.form.get("slug", "").strip() or slugify(name)
        access_mode = request.form.get("access_mode", "assume_role")

        if not name:
            flash("Client name is required.", "danger")
            return render_template("clients/form.html", client=None)

        if Client.query.filter_by(slug=slug).first():
            flash("A client with that slug already exists.", "danger")
            return render_template("clients/form.html", client=None)

        client = Client(
            name=name,
            slug=slug,
            aws_account_id=request.form.get("aws_account_id", "").strip() or None,
            access_mode=access_mode,
            role_arn=request.form.get("role_arn", "").strip() or None,
            external_id=request.form.get("external_id", "").strip() or None,
            aws_profile=request.form.get("aws_profile", "").strip() or None,
            default_region=request.form.get("default_region", "us-east-1").strip(),
            storage_lens_config_id=(
                request.form.get("storage_lens_config_id", "").strip() or None
            ),
            notes=request.form.get("notes", "").strip() or None,
            is_active=request.form.get("is_active") == "on",
        )
        db.session.add(client)
        db.session.commit()

        log_action(
            "client.created",
            "client",
            resource_id=str(client.id),
            client_id=client.id,
            details={"name": client.name, "slug": client.slug},
        )
        flash(f"Client '{client.name}' created.", "success")
        return redirect(url_for("clients.list_clients"))

    return render_template("clients/form.html", client=None)


@clients_bp.route("/<int:client_id>/edit", methods=["GET", "POST"])
@login_required
def edit_client(client_id):
    client = _get_client_or_404(client_id)
    if not client:
        flash("Client not found.", "danger")
        return redirect(url_for("clients.list_clients"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        slug = request.form.get("slug", "").strip() or slugify(name)

        if not name:
            flash("Client name is required.", "danger")
            return render_template("clients/form.html", client=client)

        existing = Client.query.filter_by(slug=slug).first()
        if existing and existing.id != client.id:
            flash("A client with that slug already exists.", "danger")
            return render_template("clients/form.html", client=client)

        client.name = name
        client.slug = slug
        client.aws_account_id = request.form.get("aws_account_id", "").strip() or None
        client.access_mode = request.form.get("access_mode", "assume_role")
        client.role_arn = request.form.get("role_arn", "").strip() or None
        client.external_id = request.form.get("external_id", "").strip() or None
        client.aws_profile = request.form.get("aws_profile", "").strip() or None
        client.default_region = request.form.get("default_region", "us-east-1").strip()
        client.storage_lens_config_id = (
            request.form.get("storage_lens_config_id", "").strip() or None
        )
        client.notes = request.form.get("notes", "").strip() or None
        client.is_active = request.form.get("is_active") == "on"
        db.session.commit()

        log_action(
            "client.updated",
            "client",
            resource_id=str(client.id),
            client_id=client.id,
            details={"name": client.name},
        )
        flash(f"Client '{client.name}' updated.", "success")
        return redirect(url_for("clients.list_clients"))

    return render_template("clients/form.html", client=client)


@clients_bp.route("/<int:client_id>/test", methods=["POST"])
@login_required
def test_connection(client_id):
    client = _get_client_or_404(client_id)
    if not client:
        flash("Client not found.", "danger")
        return redirect(url_for("clients.list_clients"))

    try:
        test_client_connection(client)
        log_action(
            "client.connection_test",
            "client",
            resource_id=str(client.id),
            client_id=client.id,
            details={"result": "success"},
        )
        flash(f"Connection to '{client.name}' succeeded.", "success")
    except Exception as error:
        message = format_connection_error(error)
        log_action(
            "client.connection_test",
            "client",
            resource_id=str(client.id),
            client_id=client.id,
            details={"result": "failed", "error": message},
            status="failed",
        )
        flash(f"Connection failed: {message}", "danger")

    return redirect(url_for("clients.list_clients"))
