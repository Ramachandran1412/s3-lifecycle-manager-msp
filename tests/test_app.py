import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from botocore.exceptions import ClientError

from app import create_app
from app.extensions import db
from app.models import Client, LifecycleTemplate
from app.services import lifecycle as lifecycle_service
from app.services import metrics as metrics_service


class FakeS3Client:
    def __init__(self):
        self.lifecycle_configuration = None

    def list_buckets(self):
        return {"Buckets": [{"Name": "example-bucket"}]}

    def get_bucket_location(self, Bucket):
        return {"LocationConstraint": None}

    def get_bucket_lifecycle_configuration(self, Bucket):
        return {
            "Rules": [
                {
                    "ID": "ExistingCustomRule",
                    "Status": "Enabled",
                    "Filter": {"Prefix": "logs/"},
                    "Expiration": {"Days": 365},
                }
            ]
        }

    def put_bucket_lifecycle_configuration(self, Bucket, LifecycleConfiguration):
        self.lifecycle_configuration = LifecycleConfiguration


class FakeSTSClient:
    def get_caller_identity(self):
        return {"Account": "123456789012", "Arn": "arn:aws:sts::123456789012:assumed-role/test"}


class FakePaginator:
    def __init__(self, metrics):
        self.metrics = metrics

    def paginate(self, **kwargs):
        return [{"Metrics": self.metrics.get((kwargs["Namespace"], kwargs["MetricName"]), [])}]


class FakeCloudWatchClient:
    def __init__(self):
        self.metrics = {
            ("AWS/S3/Storage-Lens", "StorageBytes"): [
                {
                    "Dimensions": [
                        {"Name": "bucket_name", "Value": "example-bucket"},
                        {"Name": "storage_class", "Value": "AllStorageTypes"},
                    ]
                }
            ],
            ("AWS/S3/Storage-Lens", "ObjectCount"): [
                {
                    "Dimensions": [
                        {"Name": "bucket_name", "Value": "example-bucket"},
                        {"Name": "storage_class", "Value": "AllStorageTypes"},
                    ]
                }
            ],
        }
        self.values = {
            ("AWS/S3/Storage-Lens", "StorageBytes"): 1073741824,
            ("AWS/S3/Storage-Lens", "ObjectCount"): 42,
        }

    def get_paginator(self, name):
        return FakePaginator(self.metrics)

    def get_metric_statistics(self, **kwargs):
        return {
            "Datapoints": [
                {
                    "Timestamp": datetime(2026, 6, 24, tzinfo=timezone.utc),
                    "Average": self.values[(kwargs["Namespace"], kwargs["MetricName"])],
                }
            ]
        }


class MspAppTests(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(self.db_fd)

        self.app = create_app()
        self.app.config.update(
            {
                "TESTING": True,
                "SQLALCHEMY_DATABASE_URI": f"sqlite:///{self.db_path}",
                "MSP_ADMIN_PASSWORD": "test-password",
                "WTF_CSRF_ENABLED": False,
            }
        )

        self.client = self.app.test_client()

        with self.app.app_context():
            db.drop_all()
            db.create_all()
            from app.models import DEFAULT_TEMPLATES

            for template_data in DEFAULT_TEMPLATES:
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

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
        os.unlink(self.db_path)

    def login(self):
        self.client.post(
            "/login",
            data={"username": "admin", "password": "test-password"},
            follow_redirects=True,
        )

    def test_login_required_for_dashboard(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)

    def test_login_and_dashboard(self):
        self.login()
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Dashboard", response.data)

    def test_create_client(self):
        self.login()
        response = self.client.post(
            "/clients/new",
            data={
                "name": "Acme Corp",
                "slug": "acme-corp",
                "access_mode": "assume_role",
                "role_arn": "arn:aws:iam::123456789012:role/MSP-S3Lifecycle",
                "external_id": "acme-secret",
                "default_region": "us-east-1",
                "is_active": "on",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Acme Corp", response.data)

        with self.app.app_context():
            client = Client.query.filter_by(slug="acme-corp").first()
            self.assertIsNotNone(client)
            self.assertEqual(client.role_arn, "arn:aws:iam::123456789012:role/MSP-S3Lifecycle")

    def test_merge_lifecycle_rules_preserves_custom_rules(self):
        with self.app.app_context():
            templates = LifecycleTemplate.query.filter(
                LifecycleTemplate.slug.in_(["delete_90_days"])
            ).all()
            existing_rules = [
                {
                    "ID": "ExistingCustomRule",
                    "Status": "Enabled",
                    "Filter": {"Prefix": "logs/"},
                    "Expiration": {"Days": 365},
                },
                {
                    "ID": "DeleteAfter30Days",
                    "Status": "Enabled",
                    "Filter": {"Prefix": ""},
                    "Expiration": {"Days": 30},
                },
            ]

            merged = lifecycle_service.merge_lifecycle_rules(existing_rules, templates)
            self.assertEqual(
                [rule["ID"] for rule in merged],
                ["ExistingCustomRule", "DeleteAfter90Days"],
            )

    def test_get_buckets_without_stats(self):
        fake_s3 = FakeS3Client()
        fake_cloudwatch = FakeCloudWatchClient()

        buckets = metrics_service.get_buckets(fake_s3, fake_cloudwatch, include_stats=False)
        self.assertEqual(buckets[0]["size_gb"], "Not loaded")
        self.assertEqual(buckets[0]["lifecycle_rule_ids"], ["ExistingCustomRule"])

    def test_get_buckets_with_storage_lens_stats(self):
        fake_s3 = FakeS3Client()
        fake_cloudwatch = FakeCloudWatchClient()

        buckets = metrics_service.get_buckets(fake_s3, fake_cloudwatch, include_stats=True)
        self.assertEqual(buckets[0]["size_gb"], 1.0)
        self.assertEqual(buckets[0]["object_count"], 42)

    def test_apply_lifecycle_via_preview_flow(self):
        self.login()

        with self.app.app_context():
            db.session.add(
                Client(
                    name="Acme",
                    slug="acme",
                    access_mode="profile",
                    aws_profile="default",
                    default_region="us-east-1",
                )
            )
            db.session.commit()
            client_id = Client.query.filter_by(slug="acme").first().id

        fake_s3 = FakeS3Client()

        def fake_get_aws_clients(client):
            return fake_s3, FakeCloudWatchClient()

        with patch("app.routes.buckets.get_aws_clients", fake_get_aws_clients):
            preview = self.client.post(
                f"/clients/{client_id}/buckets/preview",
                data={"bucket": "example-bucket", "rules": ["delete_30_days"]},
            )
            self.assertEqual(preview.status_code, 200)
            self.assertIn(b"Preview lifecycle change", preview.data)

            apply_response = self.client.post(
                f"/clients/{client_id}/buckets/apply",
                data={
                    "bucket": "example-bucket",
                    "rules": ["delete_30_days"],
                    "confirm": "yes",
                },
                follow_redirects=True,
            )

        self.assertEqual(apply_response.status_code, 200)
        self.assertEqual(
            [rule["ID"] for rule in fake_s3.lifecycle_configuration["Rules"]],
            ["ExistingCustomRule", "DeleteAfter30Days"],
        )

    def test_no_lifecycle_configuration_returns_empty_rules(self):
        error = ClientError(
            {
                "Error": {
                    "Code": "NoSuchLifecycleConfiguration",
                    "Message": "No lifecycle configuration exists",
                }
            },
            "GetBucketLifecycleConfiguration",
        )

        class NoLifecycleS3Client(FakeS3Client):
            def get_bucket_lifecycle_configuration(self, Bucket):
                raise error

        self.assertEqual(
            lifecycle_service.get_existing_lifecycle_rules(NoLifecycleS3Client(), "example-bucket"),
            [],
        )

    def test_connection_test_uses_sts(self):
        self.login()

        with self.app.app_context():
            db.session.add(
                Client(
                    name="Acme",
                    slug="acme-sts",
                    access_mode="profile",
                    aws_profile="default",
                )
            )
            db.session.commit()
            client_id = Client.query.filter_by(slug="acme-sts").first().id

        with patch("app.services.aws_client.get_boto3_session") as session_factory:
            session = session_factory.return_value
            session.client.return_value = FakeSTSClient()

            response = self.client.post(
                f"/clients/{client_id}/test",
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"succeeded", response.data)


if __name__ == "__main__":
    unittest.main()
