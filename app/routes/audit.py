from flask import Blueprint, render_template, request
from flask_login import login_required

from app.models import AuditLog, Client

audit_bp = Blueprint("audit", __name__)


@audit_bp.route("/")
@login_required
def index():
    client_id = request.args.get("client_id", type=int)
    query = AuditLog.query.order_by(AuditLog.created_at.desc())

    if client_id:
        query = query.filter_by(client_id=client_id)

    logs = query.limit(100).all()
    clients = Client.query.order_by(Client.name).all()

    return render_template(
        "audit/index.html",
        logs=logs,
        clients=clients,
        selected_client_id=client_id,
    )
