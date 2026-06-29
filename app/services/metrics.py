import os
from datetime import datetime, timedelta, timezone

from botocore.exceptions import ClientError
from flask import current_app, has_app_context

STORAGE_LENS_NAMESPACE = "AWS/S3/Storage-Lens"
S3_CLOUDWATCH_NAMESPACE = "AWS/S3"
STORAGE_LENS_METRIC_DAYS = 14


def format_bucket_metrics(storage_bytes, object_count, metrics_source):
    return {
        "size_gb": round(storage_bytes / (1024 ** 3), 2),
        "object_count": int(object_count),
        "metrics_source": metrics_source,
    }


def _get_storage_lens_metric_value(
    cloudwatch,
    bucket_name,
    metric_name,
    storage_lens_config_id=None,
):
    dimensions = [{"Name": "bucket_name", "Value": bucket_name}]
    if storage_lens_config_id:
        dimensions.append(
            {"Name": "configuration_id", "Value": storage_lens_config_id}
        )

    paginator = cloudwatch.get_paginator("list_metrics")
    metric_pages = paginator.paginate(
        Namespace=STORAGE_LENS_NAMESPACE,
        MetricName=metric_name,
        Dimensions=dimensions,
    )

    metrics = [
        metric
        for page in metric_pages
        for metric in page.get("Metrics", [])
    ]
    if not metrics:
        return None

    all_storage_metrics = [
        metric
        for metric in metrics
        if any(
            dimension["Name"] == "storage_class"
            and dimension["Value"].lower()
            in {"allstoragetypes", "allstorageclasses"}
            for dimension in metric.get("Dimensions", [])
        )
    ]
    metrics_to_query = all_storage_metrics or metrics

    end_time = datetime.now(timezone.utc)
    start_time = end_time - timedelta(days=STORAGE_LENS_METRIC_DAYS)
    values = []

    for metric in metrics_to_query:
        response = cloudwatch.get_metric_statistics(
            Namespace=STORAGE_LENS_NAMESPACE,
            MetricName=metric_name,
            Dimensions=metric["Dimensions"],
            StartTime=start_time,
            EndTime=end_time,
            Period=86400,
            Statistics=["Average"],
        )
        datapoints = response.get("Datapoints", [])
        if datapoints:
            latest = max(datapoints, key=lambda point: point["Timestamp"])
            values.append(latest["Average"])

    if not values:
        return None
    if all_storage_metrics:
        return values[0]
    return sum(values)


def _get_s3_daily_metric_value(cloudwatch, bucket_name, metric_name):
    paginator = cloudwatch.get_paginator("list_metrics")
    metric_pages = paginator.paginate(
        Namespace=S3_CLOUDWATCH_NAMESPACE,
        MetricName=metric_name,
        Dimensions=[{"Name": "BucketName", "Value": bucket_name}],
    )

    metrics = [
        metric
        for page in metric_pages
        for metric in page.get("Metrics", [])
    ]
    if not metrics:
        return None

    end_time = datetime.now(timezone.utc)
    start_time = end_time - timedelta(days=STORAGE_LENS_METRIC_DAYS)
    values = []

    for metric in metrics:
        response = cloudwatch.get_metric_statistics(
            Namespace=S3_CLOUDWATCH_NAMESPACE,
            MetricName=metric_name,
            Dimensions=metric["Dimensions"],
            StartTime=start_time,
            EndTime=end_time,
            Period=86400,
            Statistics=["Average"],
        )
        datapoints = response.get("Datapoints", [])
        if datapoints:
            latest = max(datapoints, key=lambda point: point["Timestamp"])
            values.append(latest["Average"])

    if not values:
        return None
    return sum(values)


def get_bucket_metrics(cloudwatch, bucket_name, storage_lens_config_id=None):
    if storage_lens_config_id is not None:
        config_id = storage_lens_config_id
    elif has_app_context():
        config_id = current_app.config.get("S3_STORAGE_LENS_CONFIG_ID")
    else:
        config_id = os.environ.get("S3_STORAGE_LENS_CONFIG_ID")

    try:
        storage_bytes = _get_storage_lens_metric_value(
            cloudwatch, bucket_name, "StorageBytes", config_id
        )
        object_count = _get_storage_lens_metric_value(
            cloudwatch, bucket_name, "ObjectCount", config_id
        )
        if storage_bytes is not None and object_count is not None:
            return format_bucket_metrics(
                storage_bytes, object_count, "S3 Storage Lens"
            )

        storage_bytes = _get_s3_daily_metric_value(
            cloudwatch, bucket_name, "BucketSizeBytes"
        )
        object_count = _get_s3_daily_metric_value(
            cloudwatch, bucket_name, "NumberOfObjects"
        )
        if storage_bytes is not None and object_count is not None:
            return format_bucket_metrics(
                storage_bytes, object_count, "S3 daily CloudWatch metrics"
            )
    except Exception as error:
        return {
            "size_gb": "N/A",
            "object_count": "N/A",
            "metrics_source": f"Metrics error: {error}",
        }

    return {
        "size_gb": "N/A",
        "object_count": "N/A",
        "metrics_source": "No CloudWatch metrics found",
    }


def get_buckets(s3, cloudwatch, include_stats=False, storage_lens_config_id=None):
    buckets = []
    response = s3.list_buckets()

    for bucket in response["Buckets"]:
        bucket_name = bucket["Name"]
        try:
            region = s3.get_bucket_location(Bucket=bucket_name)["LocationConstraint"]
            if region is None:
                region = "us-east-1"

            if include_stats:
                stats = get_bucket_metrics(
                    cloudwatch, bucket_name, storage_lens_config_id
                )
            else:
                stats = {
                    "size_gb": "Not loaded",
                    "object_count": "Not loaded",
                    "metrics_source": "Not loaded",
                }

            try:
                from app.services.lifecycle import get_existing_lifecycle_rules

                lifecycle_rules = get_existing_lifecycle_rules(s3, bucket_name)
                lifecycle_rule_ids = [
                    rule.get("ID", "Unnamed rule") for rule in lifecycle_rules
                ]
            except ClientError:
                lifecycle_rule_ids = ["Unable to read"]

            buckets.append(
                {
                    "name": bucket_name,
                    "region": region,
                    "size_gb": stats["size_gb"],
                    "object_count": stats["object_count"],
                    "metrics_source": stats["metrics_source"],
                    "lifecycle_rule_ids": lifecycle_rule_ids,
                }
            )
        except Exception as error:
            buckets.append(
                {
                    "name": bucket_name,
                    "region": "Unknown",
                    "size_gb": "Error",
                    "object_count": "Error",
                    "metrics_source": str(error),
                    "lifecycle_rule_ids": ["Unable to read"],
                }
            )

    return buckets
