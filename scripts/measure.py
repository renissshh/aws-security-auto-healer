"""Break the two test resources many times and measure how fast the healers fix them.

Usage: python scripts/measure.py [runs]
Needs the AWS CLI, signed in. Only touches the test security group and the empty test bucket.

The time runs from the change (CloudTrail's eventTime) until the fix is finished.
CloudTrail drops fractions of a second, so real times can be up to 1 second shorter.
"""

import csv
import json
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent.parent
REGION = "ap-south-1"
TABLE = "auto-healer-findings"
TIMEOUT = 180
BLOCK = "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true"


def aws(*args, check=True):
    command = ["aws", *args, "--region", REGION, "--output", "json"]
    result = subprocess.run(command, capture_output=True, text=True)
    if check and result.returncode:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout) if result.stdout.strip() else None


class SSH:
    name = "Open SSH rule"

    def __init__(self):
        groups = aws("ec2", "describe-security-groups", "--group-names", "auto-healer-test")
        self.group = groups["SecurityGroups"][0]["GroupId"]

    def open_rules(self):
        filters = f"Name=group-id,Values={self.group}"
        rules = aws("ec2", "describe-security-group-rules", "--filters", filters)
        return [r["SecurityGroupRuleId"] for r in rules["SecurityGroupRules"] if not r["IsEgress"]]

    def is_safe(self):
        return not self.open_rules()

    def break_it(self):
        aws("ec2", "authorize-security-group-ingress", "--group-id", self.group,
            "--protocol", "tcp", "--port", "22", "--cidr", "0.0.0.0/0")

    def clean_up(self):
        for rule in self.open_rules():
            aws("ec2", "revoke-security-group-ingress", "--group-id", self.group,
                "--security-group-rule-ids", rule)


class S3:
    name = "S3 protection off"

    def __init__(self):
        buckets = [b["Name"] for b in aws("s3api", "list-buckets")["Buckets"]]
        self.bucket = next(b for b in buckets if b.startswith("auto-healer-test-"))

    def is_safe(self):
        block = aws("s3api", "get-public-access-block", "--bucket", self.bucket, check=False)
        return bool(block) and all(block["PublicAccessBlockConfiguration"].values())

    def break_it(self):
        aws("s3api", "delete-public-access-block", "--bucket", self.bucket)

    def clean_up(self):
        aws("s3api", "put-public-access-block", "--bucket", self.bucket,
            "--public-access-block-configuration", BLOCK)


def measure(resource, runs):
    fixed = 0
    for run in range(1, runs + 1):
        if not resource.is_safe():
            raise RuntimeError(f"{resource.name}: test resource is not clean, stopping")
        try:
            resource.break_it()
            deadline = time.time() + TIMEOUT
            while not resource.is_safe() and time.time() < deadline:
                time.sleep(1)
            fixed += resource.is_safe()
        finally:
            if not resource.is_safe():
                resource.clean_up()
        print(f"{resource.name}: {run}/{runs}", flush=True)
        time.sleep(2)
    return fixed


def main():
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    resources = [SSH(), S3()]
    with ThreadPoolExecutor() as pool:
        fixed = list(pool.map(lambda resource: measure(resource, runs), resources))
    time.sleep(5)

    items = aws("dynamodb", "scan", "--table-name", TABLE, "--consistent-read")["Items"]
    items = [i for i in items if i["changed_at"]["S"] >= started and i["status"]["S"] == "FIXED"]
    items.sort(key=lambda i: i["changed_at"]["S"])

    print(f"\n{'Problem':<20}{'Fixed':>8}{'Median':>9}{'Fastest':>9}{'Slowest':>9}")
    rows = []
    for resource, count in zip(resources, fixed):
        key = "SSH" if isinstance(resource, SSH) else "S3"
        times = [float(i["seconds_to_fix"]["S"]) for i in items if i["problem"]["S"].startswith(key)]
        rows += [(resource.name, n, seconds) for n, seconds in enumerate(times, 1)]
        if len(times) != count:
            print(f"WARNING: {resource.name} has {len(times)} log entries for {count} fixes")
        if times:
            print(f"{resource.name:<20}{f'{count}/{runs}':>8}{statistics.median(times):>8.1f}s"
                  f"{min(times):>8.1f}s{max(times):>8.1f}s")

    output = ROOT / "results" / "fix-times.csv"
    output.parent.mkdir(exist_ok=True)
    with output.open("w", newline="") as file:
        csv.writer(file).writerows([("problem", "run", "seconds_to_fix"), *rows])
    print(f"\nSaved to {output.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
