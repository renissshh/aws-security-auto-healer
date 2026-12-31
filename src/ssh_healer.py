"""Finds SSH and RDP rules that are open to the whole internet and removes them."""

import boto3
from botocore.exceptions import ClientError

from common import choose_action, handle_finding

SSH_PORT = 22
RDP_PORT = 3389
OPEN_TO_WORLD = {"0.0.0.0/0", "::/0"}


def is_risky(rule):
    """Return True if this rule opens SSH or RDP to the whole internet."""
    if rule["IsEgress"]:
        return False

    source = rule.get("CidrIpv4") or rule.get("CidrIpv6")
    if source not in OPEN_TO_WORLD:
        return False

    protocol = rule["IpProtocol"]
    if protocol == "-1":  # -1 means all traffic, so SSH and RDP are included
        return True

    if protocol != "tcp":
        return False

    ssh_open = rule["FromPort"] <= SSH_PORT <= rule["ToPort"]
    rdp_open = rule["FromPort"] <= RDP_PORT <= rule["ToPort"]
    return ssh_open or rdp_open


def get_group_id(event):
    """Return the ID of the security group that changed, or None."""
    detail = event["detail"]
    if detail.get("errorCode"):  # AWS refused the change, so nothing changed
        return None

    if detail["eventName"] == "ModifySecurityGroupRules":
        request = detail["requestParameters"]["ModifySecurityGroupRulesRequest"]
        return request["GroupId"]

    return detail["responseElements"]["securityGroupRuleSet"]["items"][0]["groupId"]


def find_risky_rules(ec2, group_id):
    """Ask AWS for the group's rules as they are now and return the risky ones."""
    pages = ec2.get_paginator("describe_security_group_rules").paginate(
        Filters=[{"Name": "group-id", "Values": [group_id]}]
    )
    return [rule for page in pages for rule in page["SecurityGroupRules"] if is_risky(rule)]


def remove_rule(ec2, group_id, rule_id):
    """Remove one rule. Return False if it was already gone."""
    try:
        ec2.revoke_security_group_ingress(GroupId=group_id, SecurityGroupRuleIds=[rule_id])
    except ClientError as error:
        if error.response["Error"]["Code"] == "InvalidSecurityGroupRuleId.NotFound":
            return False
        raise
    return True


def lambda_handler(event, context):
    group_id = get_group_id(event)
    if group_id is None:
        return []

    ec2 = boto3.client("ec2")
    risky_rules = find_risky_rules(ec2, group_id)
    if not risky_rules:
        print(f"No open SSH or RDP rules in {group_id}")
        return []

    group = ec2.describe_security_groups(GroupIds=[group_id])["SecurityGroups"][0]
    action = choose_action(group.get("Tags", []))
    results = []
    for rule in risky_rules:
        rule_id = rule["SecurityGroupRuleId"]
        results.append(
            handle_finding(
                event,
                resource=f"{group_id}/{rule_id}",
                problem="SSH or RDP open to the internet",
                action=action,
                fix=lambda: remove_rule(ec2, group_id, rule_id),
            )
        )
    return results
