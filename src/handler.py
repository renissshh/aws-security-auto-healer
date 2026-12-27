SSH_PORT = 22
OPEN_TO_WORLD = {"0.0.0.0/0", "::/0"}


def is_risky(rule):
    """Return True if this rule opens SSH to the whole internet."""
    if rule.get("isEgress"):
        return False

    source = rule.get("cidrIpv4") or rule.get("cidrIpv6")
    if source not in OPEN_TO_WORLD:
        return False

    protocol = rule.get("ipProtocol")
    if protocol == "-1":  # -1 means all traffic, so SSH is included
        return True

    return protocol == "tcp" and rule["fromPort"] <= SSH_PORT <= rule["toPort"]


def find_risky_rules(event):
    """Return the risky rules found in a CloudTrail event."""
    response = event["detail"].get("responseElements") or {}
    rules = response.get("securityGroupRuleSet", {}).get("items", [])
    return [rule for rule in rules if is_risky(rule)]