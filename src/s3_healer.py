"""Turns a bucket's public access protection back on when someone weakens it."""

import boto3
from botocore.exceptions import ClientError

from common import choose_action, handle_finding

FULLY_BLOCKED = {
    "BlockPublicAcls": True,
    "IgnorePublicAcls": True,
    "BlockPublicPolicy": True,
    "RestrictPublicBuckets": True,
}


def is_protected(s3, bucket):
    """Return True if all four public access blocks are on."""
    try:
        response = s3.get_public_access_block(Bucket=bucket)
    except ClientError as error:
        if error.response["Error"]["Code"] == "NoSuchPublicAccessBlockConfiguration":
            return False
        raise
    return response["PublicAccessBlockConfiguration"] == FULLY_BLOCKED


def get_tags(s3, bucket):
    try:
        return s3.get_bucket_tagging(Bucket=bucket)["TagSet"]
    except ClientError as error:
        if error.response["Error"]["Code"] == "NoSuchTagSet":
            return []
        raise


def block_public_access(s3, bucket):
    s3.put_public_access_block(Bucket=bucket, PublicAccessBlockConfiguration=FULLY_BLOCKED)
    return True


def lambda_handler(event, context):
    detail = event["detail"]
    if detail.get("errorCode"):  # AWS refused the change, so nothing changed
        return []

    bucket = detail["requestParameters"]["bucketName"]
    s3 = boto3.client("s3")
    if is_protected(s3, bucket):
        print(f"Public access is fully blocked on {bucket}")
        return []

    status = handle_finding(
        event,
        resource=bucket,
        problem="S3 public access protection is off",
        action=choose_action(get_tags(s3, bucket)),
        fix=lambda: block_public_access(s3, bucket),
    )
    return [status]
