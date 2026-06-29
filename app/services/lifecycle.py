from botocore.exceptions import ClientError

from app.models import LifecycleTemplate


def get_managed_rule_ids(templates=None):
    if templates is None:
        templates = LifecycleTemplate.query.filter_by(is_active=True).all()
    return {template.rule_id() for template in templates}


def get_existing_lifecycle_rules(s3, bucket_name):
    try:
        response = s3.get_bucket_lifecycle_configuration(Bucket=bucket_name)
        return response.get("Rules", [])
    except ClientError as error:
        error_code = error.response.get("Error", {}).get("Code")
        if error_code == "NoSuchLifecycleConfiguration":
            return []
        raise


def merge_lifecycle_rules(existing_rules, selected_templates, managed_ids=None):
    if managed_ids is None:
        managed_ids = get_managed_rule_ids()

    preserved_rules = [
        rule for rule in existing_rules if rule.get("ID") not in managed_ids
    ]
    selected_rules = [template.get_rule() for template in selected_templates]
    return preserved_rules + selected_rules


def preview_lifecycle_change(existing_rules, selected_templates):
    merged = merge_lifecycle_rules(existing_rules, selected_templates)
    existing_ids = {rule.get("ID") for rule in existing_rules}
    merged_ids = {rule.get("ID") for rule in merged}

    return {
        "before": existing_rules,
        "after": merged,
        "added": sorted(merged_ids - existing_ids),
        "removed": sorted(existing_ids - merged_ids),
        "preserved": sorted(
            id_
            for id_ in existing_ids & merged_ids
            if id_ not in {template.rule_id() for template in selected_templates}
        ),
    }
