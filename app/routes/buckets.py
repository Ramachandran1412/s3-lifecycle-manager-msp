from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required

from app.extensions import db
from app.models import Client, LifecycleTemplate
from app.services.aws_client import format_connection_error, get_aws_clients, log_action
from app.services.lifecycle import (
    get_existing_lifecycle_rules,
    merge_lifecycle_rules,
    preview_lifecycle_change,
)
from app.services.metrics import get_buckets

buckets_bp = Blueprint("buckets", __name__)


def _get_client_or_404(client_id):
    return db.session.get(Client, client_id)


@buckets_bp.route("/")
@login_required
def index(client_id):
    client = _get_client_or_404(client_id)
    if not client:
        flash("Client not found.", "danger")
        return redirect(url_for("clients.list_clients"))

    include_stats = request.args.get("include_stats") == "1"
    templates = LifecycleTemplate.query.filter_by(is_active=True).order_by(
        LifecycleTemplate.name
    ).all()
    buckets = []
    error_message = None

    try:
        s3, cloudwatch = get_aws_clients(client)
        buckets = get_buckets(
            s3,
            cloudwatch,
            include_stats=include_stats,
            storage_lens_config_id=client.storage_lens_config_id,
        )
    except Exception as error:
        error_message = format_connection_error(error)
        flash(f"Unable to load buckets: {error_message}", "danger")

    return render_template(
        "buckets/index.html",
        client=client,
        buckets=buckets,
        templates=templates,
        include_stats=include_stats,
        error_message=error_message,
    )


@buckets_bp.route("/preview", methods=["POST"])
@login_required
def preview(client_id):
    client = _get_client_or_404(client_id)
    if not client:
        flash("Client not found.", "danger")
        return redirect(url_for("clients.list_clients"))

    bucket_name = request.form.get("bucket", "").strip()
    selected_slugs = request.form.getlist("rules")

    templates = LifecycleTemplate.query.filter(
        LifecycleTemplate.slug.in_(selected_slugs),
        LifecycleTemplate.is_active.is_(True),
    ).all()

    if not bucket_name:
        flash("Bucket name is required.", "danger")
        return redirect(url_for("buckets.index", client_id=client_id))

    if not templates:
        flash("Select at least one lifecycle template.", "warning")
        return redirect(url_for("buckets.index", client_id=client_id))

    try:
        s3, _ = get_aws_clients(client)
        existing_rules = get_existing_lifecycle_rules(s3, bucket_name)
        preview_data = preview_lifecycle_change(existing_rules, templates)
    except Exception as error:
        flash(f"Preview failed: {format_connection_error(error)}", "danger")
        return redirect(url_for("buckets.index", client_id=client_id))

    return render_template(
        "buckets/preview.html",
        client=client,
        bucket_name=bucket_name,
        templates=templates,
        preview=preview_data,
        selected_slugs=selected_slugs,
    )


@buckets_bp.route("/apply", methods=["POST"])
@login_required
def apply(client_id):
    client = _get_client_or_404(client_id)
    if not client:
        flash("Client not found.", "danger")
        return redirect(url_for("clients.list_clients"))

    bucket_name = request.form.get("bucket", "").strip()
    selected_slugs = request.form.getlist("rules")
    confirm = request.form.get("confirm") == "yes"

    templates = LifecycleTemplate.query.filter(
        LifecycleTemplate.slug.in_(selected_slugs),
        LifecycleTemplate.is_active.is_(True),
    ).all()

    if not bucket_name:
        flash("Bucket name is required.", "danger")
        return redirect(url_for("buckets.index", client_id=client_id))

    if not templates:
        flash("Select at least one lifecycle template.", "warning")
        return redirect(url_for("buckets.index", client_id=client_id))

    if not confirm:
        flash("Confirm the change before applying lifecycle rules.", "warning")
        return redirect(url_for("buckets.index", client_id=client_id))

    try:
        s3, _ = get_aws_clients(client)
        existing_rules = get_existing_lifecycle_rules(s3, bucket_name)
        lifecycle_rules = merge_lifecycle_rules(existing_rules, templates)

        s3.put_bucket_lifecycle_configuration(
            Bucket=bucket_name,
            LifecycleConfiguration={"Rules": lifecycle_rules},
        )

        log_action(
            "lifecycle.applied",
            "bucket",
            resource_id=bucket_name,
            client_id=client.id,
            details={
                "templates": [template.slug for template in templates],
                "rule_ids": [rule.get("ID") for rule in lifecycle_rules],
            },
        )
        flash(f"Lifecycle rules applied to '{bucket_name}'.", "success")
    except Exception as error:
        log_action(
            "lifecycle.applied",
            "bucket",
            resource_id=bucket_name,
            client_id=client.id,
            details={"templates": selected_slugs, "error": str(error)},
            status="failed",
        )
        flash(f"Apply failed: {format_connection_error(error)}", "danger")

    return redirect(url_for("buckets.index", client_id=client_id))


@buckets_bp.route("/bulk-apply", methods=["POST"])
@login_required
def bulk_apply(client_id):
    client = _get_client_or_404(client_id)
    if not client:
        flash("Client not found.", "danger")
        return redirect(url_for("clients.list_clients"))

    bucket_names = request.form.getlist("buckets")
    selected_slugs = request.form.getlist("rules")

    templates = LifecycleTemplate.query.filter(
        LifecycleTemplate.slug.in_(selected_slugs),
        LifecycleTemplate.is_active.is_(True),
    ).all()

    if not bucket_names:
        flash("Select at least one bucket.", "warning")
        return redirect(url_for("buckets.index", client_id=client_id))

    if not templates:
        flash("Select at least one lifecycle template.", "warning")
        return redirect(url_for("buckets.index", client_id=client_id))

    successes = []
    failures = []

    try:
        s3, _ = get_aws_clients(client)
        for bucket_name in bucket_names:
            try:
                existing_rules = get_existing_lifecycle_rules(s3, bucket_name)
                lifecycle_rules = merge_lifecycle_rules(existing_rules, templates)
                s3.put_bucket_lifecycle_configuration(
                    Bucket=bucket_name,
                    LifecycleConfiguration={"Rules": lifecycle_rules},
                )
                successes.append(bucket_name)
                log_action(
                    "lifecycle.bulk_applied",
                    "bucket",
                    resource_id=bucket_name,
                    client_id=client.id,
                    details={"templates": [t.slug for t in templates]},
                )
            except Exception as error:
                failures.append((bucket_name, format_connection_error(error)))
                log_action(
                    "lifecycle.bulk_applied",
                    "bucket",
                    resource_id=bucket_name,
                    client_id=client.id,
                    details={"error": str(error)},
                    status="failed",
                )
    except Exception as error:
        flash(f"Bulk apply failed: {format_connection_error(error)}", "danger")
        return redirect(url_for("buckets.index", client_id=client_id))

    if successes:
        flash(
            f"Applied rules to {len(successes)} bucket(s): {', '.join(successes)}.",
            "success",
        )
    if failures:
        failure_summary = "; ".join(f"{name}: {msg}" for name, msg in failures)
        flash(f"Failed on {len(failures)} bucket(s): {failure_summary}", "danger")

    return redirect(url_for("buckets.index", client_id=client_id))
