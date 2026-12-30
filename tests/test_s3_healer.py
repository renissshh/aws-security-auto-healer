import pytest
from botocore.exceptions import ClientError

import s3_healer
from s3_healer import FULLY_BLOCKED

EVENT = "s3-unblock-event.json"


class FakeS3:
    def __init__(self, block=None, tag="enabled"):
        self.block, self.tag, self.fixed = block, tag, []

    def get_public_access_block(self, Bucket):
        if self.block is None:
            code = "NoSuchPublicAccessBlockConfiguration"
            raise ClientError({"Error": {"Code": code}}, "GetPublicAccessBlock")
        return {"PublicAccessBlockConfiguration": self.block}

    def get_bucket_tagging(self, Bucket):
        if self.tag is None:
            raise ClientError({"Error": {"Code": "NoSuchTagSet"}}, "GetBucketTagging")
        return {"TagSet": [{"Key": "auto-healer", "Value": self.tag}]}

    def put_public_access_block(self, Bucket, PublicAccessBlockConfiguration):
        self.fixed.append((Bucket, PublicAccessBlockConfiguration))


@pytest.mark.parametrize("block", [None, {**FULLY_BLOCKED, "BlockPublicPolicy": False}])
def test_missing_or_partial_block_is_restored(aws, load_event, block):
    s3 = aws.clients["s3"] = FakeS3(block)
    assert s3_healer.lambda_handler(load_event(EVENT), None) == ["FIXED"]
    assert s3.fixed == [("auto-healer-test-example", FULLY_BLOCKED)]
    assert [item["status"] for item in aws.saved] == ["DETECTED", "FIXED"]
    assert len(aws.emails) == 1


def test_our_own_fix_does_not_start_a_loop(aws, load_event):
    s3 = aws.clients["s3"] = FakeS3(FULLY_BLOCKED)
    assert s3_healer.lambda_handler(load_event(EVENT), None) == []
    assert s3.fixed == [] and aws.emails == []


@pytest.mark.parametrize("tag, status", [("exception", "EXCEPTION"), (None, "REPORT_ONLY")])
def test_only_enabled_buckets_are_changed(aws, load_event, tag, status):
    s3 = aws.clients["s3"] = FakeS3(tag=tag)
    assert s3_healer.lambda_handler(load_event(EVENT), None) == [status]
    assert s3.fixed == []


def test_refused_change_is_ignored(aws, load_event):
    event = load_event(EVENT)
    event["detail"]["errorCode"] = "AccessDenied"
    assert s3_healer.lambda_handler(event, None) == []
