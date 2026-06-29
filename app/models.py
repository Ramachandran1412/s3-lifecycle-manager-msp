import json
from datetime import datetime, timezone

from flask_login import UserMixin

from app.extensions import db


class MspUser(UserMixin):
    """Single admin user backed by environment credentials."""

    def __init__(self, user_id):
        self.id = user_id


class Client(db.Model):
    __tablename__ = "clients"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    slug = db.Column(db.String(80), unique=True, nullable=False)
    aws_account_id = db.Column(db.String(12))
    access_mode = db.Column(db.String(20), nullable=False, default="assume_role")
    role_arn = db.Column(db.String(256))
    external_id = db.Column(db.String(128))
    aws_profile = db.Column(db.String(80))
    default_region = db.Column(db.String(32), default="us-east-1")
    storage_lens_config_id = db.Column(db.String(128))
    notes = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    audit_logs = db.relationship("AuditLog", back_populates="client", lazy="dynamic")

    def access_label(self):
        if self.access_mode == "assume_role":
            return f"Role: {self.role_arn or 'not set'}"
        return f"Profile: {self.aws_profile or 'default'}"


class LifecycleTemplate(db.Model):
    __tablename__ = "lifecycle_templates"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    slug = db.Column(db.String(80), unique=True, nullable=False)
    description = db.Column(db.Text)
    rule_definition = db.Column(db.Text, nullable=False)
    is_system = db.Column(db.Boolean, default=False, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    def get_rule(self):
        return json.loads(self.rule_definition)

    def rule_id(self):
        return self.get_rule().get("ID", self.slug)


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id"), nullable=True)
    actor = db.Column(db.String(80), nullable=False)
    action = db.Column(db.String(80), nullable=False)
    resource_type = db.Column(db.String(40), nullable=False)
    resource_id = db.Column(db.String(256))
    details = db.Column(db.Text)
    status = db.Column(db.String(20), default="success", nullable=False)
    created_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    client = db.relationship("Client", back_populates="audit_logs")

    def details_dict(self):
        if not self.details:
            return {}
        return json.loads(self.details)


DEFAULT_TEMPLATES = [
    {
        "name": "Delete after 30 days",
        "slug": "delete_30_days",
        "description": "Permanently delete all objects after 30 days.",
        "rule": {
            "ID": "DeleteAfter30Days",
            "Status": "Enabled",
            "Filter": {"Prefix": ""},
            "Expiration": {"Days": 30},
        },
    },
    {
        "name": "Delete after 90 days",
        "slug": "delete_90_days",
        "description": "Permanently delete all objects after 90 days.",
        "rule": {
            "ID": "DeleteAfter90Days",
            "Status": "Enabled",
            "Filter": {"Prefix": ""},
            "Expiration": {"Days": 90},
        },
    },
    {
        "name": "Glacier after 30 days",
        "slug": "glacier_30_days",
        "description": "Transition objects to Glacier after 30 days.",
        "rule": {
            "ID": "MoveToGlacier30Days",
            "Status": "Enabled",
            "Filter": {"Prefix": ""},
            "Transitions": [{"Days": 30, "StorageClass": "GLACIER"}],
        },
    },
    {
        "name": "Deep Archive after 90 days",
        "slug": "deep_archive_90_days",
        "description": "Transition objects to Deep Archive after 90 days.",
        "rule": {
            "ID": "MoveToDeepArchive90Days",
            "Status": "Enabled",
            "Filter": {"Prefix": ""},
            "Transitions": [{"Days": 90, "StorageClass": "DEEP_ARCHIVE"}],
        },
    },
]
