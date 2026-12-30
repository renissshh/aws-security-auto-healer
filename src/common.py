"""Parts shared by both healers: the approval tag, the audit log and the email."""

import os
from datetime import datetime, timezone

import boto3

TAG = "auto-healer"


def is_dry_run():
    return os.environ.get("DRY_RUN", "true").lower() != "false"


def choose_action(tags):
    """Decide what to do from the resource's tag: fix it, allow it or only report it."""
    value = {tag["Key"]: tag["Value"] for tag in tags}.get(TAG)
    if value == "exception":
        return "EXCEPTION"
    if value == "enabled" and not is_dry_run():
        return "FIX"
    return "REPORT_ONLY"


def handle_finding(event, resource, problem, action, fix):
    """Log the finding, fix it if allowed, then log the result and send an email."""
    detail = event["detail"]
    user = detail.get("userIdentity", {})
    changed_at = detail["eventTime"]
    item = {
        "id": f"{event['id']}#{resource}",
        "resource": resource,
        "problem": problem,
        "changed_by": user.get("userName") or user.get("arn", "unknown").split("/")[-1],
        "changed_at": changed_at,
        "status": "DETECTED",
    }
    table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    # Saved before the fix, so there is a record even if the fix fails.
    table.put_item(Item=item)

    if action == "FIX":
        item["status"] = "FIXED" if fix() else "ALREADY_FIXED"
        finished = datetime.now(timezone.utc)
        started = datetime.fromisoformat(changed_at.replace("Z", "+00:00"))
        item["finished_at"] = finished.isoformat()
        item["seconds_to_fix"] = str(round((finished - started).total_seconds(), 1))
    else:
        item["status"] = action
    table.put_item(Item=item)

    message = "\n".join(f"{key}: {value}" for key, value in item.items())
    print(message.replace("\n", " | "))
    boto3.client("sns").publish(
        TopicArn=os.environ["TOPIC_ARN"],
        Subject=f"Auto-Healer {item['status']}: {problem}"[:100],
        Message=message,
    )
    return item["status"]
