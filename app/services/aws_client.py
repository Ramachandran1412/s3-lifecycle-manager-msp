import json
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError
from flask import current_app
from flask_login import current_user

from app.extensions import db
from app.models import AuditLog


def log_action(
    action,
    resource_type,
    resource_id=None,
    client_id=None,
    details=None,
    status="success",
):
    actor = current_user.id if current_user.is_authenticated else "system"
    entry = AuditLog(
        client_id=client_id,
        actor=actor,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details=json.dumps(details or {}),
        status=status,
    )
    db.session.add(entry)
    db.session.commit()
    return entry


def get_boto3_session(client):
    if client.access_mode == "profile":
        return boto3.Session(
            profile_name=client.aws_profile or None,
            region_name=client.default_region,
        )

    sts = boto3.client("sts")
    assume_kwargs = {
        "RoleArn": client.role_arn,
        "RoleSessionName": f"msp-s3-lifecycle-{client.slug}",
    }
    if client.external_id:
        assume_kwargs["ExternalId"] = client.external_id

    response = sts.assume_role(**assume_kwargs)
    credentials = response["Credentials"]
    return boto3.Session(
        aws_access_key_id=credentials["AccessKeyId"],
        aws_secret_access_key=credentials["SecretAccessKey"],
        aws_session_token=credentials["SessionToken"],
        region_name=client.default_region,
    )


def get_aws_clients(client):
    session = get_boto3_session(client)
    s3 = session.client("s3")
    cloudwatch = session.client(
        "cloudwatch",
        region_name=current_app.config.get("S3_STORAGE_LENS_REGION", "us-east-1"),
    )
    return s3, cloudwatch


def test_client_connection(client):
    session = get_boto3_session(client)
    sts = session.client("sts")
    sts.get_caller_identity()
    return True


def format_connection_error(error):
    if isinstance(error, ClientError):
        code = error.response.get("Error", {}).get("Code", "ClientError")
        message = error.response.get("Error", {}).get("Message", str(error))
        return f"{code}: {message}"
    return str(error)
