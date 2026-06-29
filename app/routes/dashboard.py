from flask import Blueprint, render_template
from flask_login import login_required

from app.extensions import db
from app.models import AuditLog, Client, LifecycleTemplate

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/")
@login_required
def index():
    clients = Client.query.order_by(Client.name).all()
    active_clients = [client for client in clients if client.is_active]
    templates = LifecycleTemplate.query.filter_by(is_active=True).count()
    recent_audit = (
        AuditLog.query.order_by(AuditLog.created_at.desc()).limit(8).all()
    )

    return render_template(
        "dashboard/index.html",
        clients=clients,
        active_client_count=len(active_clients),
        template_count=templates,
        recent_audit=recent_audit,
    )
