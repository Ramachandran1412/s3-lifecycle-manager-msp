import json
from pathlib import Path

from flask import Flask

from app.auth import auth_bp
from app.config import Config
from app.extensions import db, login_manager
from app.models import DEFAULT_TEMPLATES, LifecycleTemplate
from app.routes.admin import admin_bp
from app.routes.audit import audit_bp
from app.routes.buckets import buckets_bp
from app.routes.clients import clients_bp
from app.routes.dashboard import dashboard_bp


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    login_manager.init_app(app)

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(clients_bp, url_prefix="/clients")
    app.register_blueprint(buckets_bp, url_prefix="/clients/<int:client_id>/buckets")
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(audit_bp, url_prefix="/audit")

    @app.context_processor
    def inject_config():
        return {"config": app.config}

    with app.app_context():
        Path(app.instance_path).mkdir(parents=True, exist_ok=True)
        db_path = Path(app.config["SQLALCHEMY_DATABASE_URI"].replace("sqlite:///", ""))
        db_path.parent.mkdir(parents=True, exist_ok=True)
        db.create_all()
        _seed_default_templates()

    return app


def _seed_default_templates():
    for template_data in DEFAULT_TEMPLATES:
        existing = LifecycleTemplate.query.filter_by(
            slug=template_data["slug"]
        ).first()
        if existing:
            continue
        db.session.add(
            LifecycleTemplate(
                name=template_data["name"],
                slug=template_data["slug"],
                description=template_data["description"],
                rule_definition=json.dumps(template_data["rule"]),
                is_system=True,
            )
        )
    db.session.commit()
