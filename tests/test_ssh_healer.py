import pytest
from botocore.exceptions import ClientError

import ssh_healer

GROUP = "sg-0123456789abcdef0"
RULE = "sgr-0123456789abcdef0"
OPEN_SSH = {
    "SecurityGroupRuleId": RULE,
    "IsEgress": False,
    "IpProtocol": "tcp",
    "FromPort": 22,
    "ToPort": 22,
    "CidrIpv4": "0.0.0.0/0",
}


class FakeEC2:
    def __init__(self, rules=(OPEN_SSH,), tag="enabled", error=None):
        self.rules, self.error, self.removed = list(rules), error, []
        self.tags = [{"Key": "auto-healer", "Value": tag}] if tag else []

    def get_paginator(self, name):
        assert name == "describe_security_group_rules"
        return self

    def paginate(self, Filters):
        assert Filters == [{"Name": "group-id", "Values": [GROUP]}]
        return [{"SecurityGroupRules": self.rules}]

    def describe_security_groups(self, GroupIds):
        assert GroupIds == [GROUP]
        return {"SecurityGroups": [{"Tags": self.tags}]}

    def revoke_security_group_ingress(self, GroupId, SecurityGroupRuleIds):
        if self.error:
            raise ClientError({"Error": {"Code": self.error}}, "RevokeSecurityGroupIngress")
        self.removed += SecurityGroupRuleIds


@pytest.mark.parametrize(
    "change, risky",
    [
        ({}, True),
        ({"CidrIpv4": None, "CidrIpv6": "::/0"}, True),
        ({"FromPort": 0, "ToPort": 65535}, True),
        ({"IpProtocol": "-1", "FromPort": -1, "ToPort": -1}, True),
        ({"CidrIpv4": "203.0.113.10/32"}, False),
        ({"FromPort": 443, "ToPort": 443}, False),
        ({"FromPort": 3389, "ToPort": 3389}, True),
        ({"IpProtocol": "udp"}, False),
        ({"IsEgress": True}, False),
    ],
)
def test_is_risky(change, risky):
    assert ssh_healer.is_risky({**OPEN_SSH, **change}) is risky


@pytest.mark.parametrize("name", ["open-ssh-event.json", "edited-ssh-event.json"])
def test_new_and_edited_rules_are_removed_logged_and_emailed(aws, load_event, name):
    ec2 = aws.clients["ec2"] = FakeEC2()
    assert ssh_healer.lambda_handler(load_event(name), None) == ["FIXED"]
    assert ec2.removed == [RULE]
    assert [item["status"] for item in aws.saved] == ["DETECTED", "FIXED"]
    assert aws.saved[-1]["changed_by"] == "example-admin"
    assert float(aws.saved[-1]["seconds_to_fix"]) > 0
    assert len(aws.emails) == 1


def test_every_risky_rule_is_removed(aws, load_event):
    second = {**OPEN_SSH, "SecurityGroupRuleId": "sgr-second", "CidrIpv4": None, "CidrIpv6": "::/0"}
    ec2 = aws.clients["ec2"] = FakeEC2([OPEN_SSH, second])
    ssh_healer.lambda_handler(load_event("open-ssh-event.json"), None)
    assert ec2.removed == [RULE, "sgr-second"]
    assert len({item["id"] for item in aws.saved}) == 2


@pytest.mark.parametrize(
    "tag, status", [("exception", "EXCEPTION"), (None, "REPORT_ONLY"), ("typo", "REPORT_ONLY")]
)
def test_only_enabled_groups_are_changed(aws, load_event, tag, status):
    ec2 = aws.clients["ec2"] = FakeEC2(tag=tag)
    assert ssh_healer.lambda_handler(load_event("open-ssh-event.json"), None) == [status]
    assert ec2.removed == []


@pytest.mark.parametrize("value", [None, "true", "typo"])
def test_dry_run_changes_nothing(aws, load_event, monkeypatch, value):
    monkeypatch.delenv("DRY_RUN")
    if value:
        monkeypatch.setenv("DRY_RUN", value)
    ec2 = aws.clients["ec2"] = FakeEC2()
    assert ssh_healer.lambda_handler(load_event("open-ssh-event.json"), None) == ["REPORT_ONLY"]
    assert ec2.removed == []


def test_safe_rules_are_left_alone(aws, load_event):
    ec2 = aws.clients["ec2"] = FakeEC2([{**OPEN_SSH, "FromPort": 443, "ToPort": 443}])
    assert ssh_healer.lambda_handler(load_event("open-ssh-event.json"), None) == []
    assert ec2.removed == [] and aws.saved == [] and aws.emails == []


def test_refused_change_is_ignored(aws, load_event):
    event = load_event("open-ssh-event.json")
    event["detail"].update(errorCode="Client.UnauthorizedOperation", responseElements=None)
    assert ssh_healer.lambda_handler(event, None) == []


def test_rule_that_is_already_gone_is_not_an_error(aws, load_event):
    aws.clients["ec2"] = FakeEC2(error="InvalidSecurityGroupRuleId.NotFound")
    assert ssh_healer.lambda_handler(load_event("open-ssh-event.json"), None) == ["ALREADY_FIXED"]


def test_failed_fix_is_logged_and_raised(aws, load_event):
    aws.clients["ec2"] = FakeEC2(error="UnauthorizedOperation")
    with pytest.raises(ClientError):
        ssh_healer.lambda_handler(load_event("open-ssh-event.json"), None)
    assert [item["status"] for item in aws.saved] == ["DETECTED"]
