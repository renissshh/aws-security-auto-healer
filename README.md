# AWS Security Auto-Healer

[![Checks and deploy](https://github.com/renissshh/aws-security-auto-healer/actions/workflows/checks.yml/badge.svg)](https://github.com/renissshh/aws-security-auto-healer/actions/workflows/checks.yml)

Notices risky AWS security changes and fixes them within seconds, without anyone watching.

## Results

I broke two test resources on purpose, 20 times each. All 40 problems were fixed automatically.

| Problem | Fixed | Median time | Fastest | Slowest |
|---|---|---|---|---|
| SSH opened to the whole internet | 20 / 20 | **3.0 s** | 1.6 s | 3.7 s |
| S3 public access protection turned off | 20 / 20 | **7.6 s** | 3.5 s | 10.0 s |

Time runs from the change until the fix is finished. CloudTrail drops fractions of a second, so real times can be up to 1 second shorter. Raw data: [results/fix-times.csv](results/fix-times.csv). Script: [scripts/measure.py](scripts/measure.py).

## See it working

I opened RDP (port 3389) to the internet on a test security group. The rule was removed and this email arrived (user name hidden):

![Alert email: SSH or RDP open to the internet, status FIXED, 4.1 seconds](docs/alert-email.png)

The same fix in the Lambda log, shortened:

```text
problem: SSH or RDP open to the internet | changed_at: 2026-12-31T14:53:03Z | status: FIXED | seconds_to_fix: 4.1
```

Every push is tested first and deployed only if the checks pass:

![GitHub Actions run: python, terraform and deploy all passed](docs/github-checks.png)

## The problem

In AWS, one small mistake can expose a whole system. If SSH is open to the entire internet, attackers can keep trying to break into the server, and a public S3 bucket can leak private files. People may not notice these mistakes for hours, so this project detects them, fixes them automatically and records what happened.

## How it works

```mermaid
flowchart LR
    A[Risky change] --> B[CloudTrail]
    B --> C[EventBridge]
    C --> D{Lambda<br/>checks the tag}
    D -->|enabled| E[Fix it]
    D -->|exception| F[Allow it]
    D -->|no tag| G[Only report it]
    E & F & G --> H[(DynamoDB log)]
    E & F & G --> I[SNS email]
    D -.->|keeps failing| J[SQS queue + alarm]
```

1. **CloudTrail** records the change.
2. **EventBridge** picks out the event and starts the right Lambda.
3. **Lambda** asks AWS for the resource's current settings and decides whether they are risky.
4. The `auto-healer` tag on the resource decides what happens next.
5. The finding is saved in **DynamoDB**: what, who, when and how long the fix took. An **SNS** email goes out.

## Design decisions

**Check the current settings, not the event.** My first version read the rule from the event. When I tested it, I found that it missed rules that were *edited* to open SSH, because AWS sends a different event for those. Now the event only says which group changed, and the Lambda asks AWS for its rules as they are.

**Changes are opt-in.** Only resources tagged `auto-healer = enabled` are changed. For security groups, IAM enforces this too, so a bug in the code cannot touch other groups. For S3, IAM limits changes to buckets named `auto-healer-test-*`.

**Each Lambda has its own role.** The SSH healer cannot touch S3, and the S3 healer cannot touch security groups.

**Save first, then fix.** The finding is logged before the fix, so there is a record even if the fix fails. Events that keep failing go to a queue, and an alarm sends an email.

**No AWS keys in GitHub.** GitHub Actions uses OIDC to get short-lived credentials. That role accepts only this repository's `main` branch and can only update these two functions.

## Project layout

| Path | Contents |
|---|---|
| [src](src) | The two healers and their shared code |
| [infra](infra) | All AWS resources, in Terraform |
| [tests](tests) | 27 tests that run without an AWS account |
| [events](events) | Example events, with account details replaced |
| [.github/workflows](.github/workflows) | Tests on every push, then deployment |

## Run the tests

```
pip install -r requirements-dev.txt
python -m pytest
```

## Set it up in your own account

You need Terraform 1.10 or newer and the AWS CLI, signed in.

```
cd infra
cp terraform.tfvars.example terraform.tfvars   # then fill in your own values
terraform init
terraform apply
```

Confirm the subscription email from AWS to receive alerts. `dry_run` is on by default, so nothing is changed until you set it to `false`.

To remove everything, empty the CloudTrail log bucket and run `terraform destroy`.

## Limits

- It reacts to changes. It does not scan for problems that already existed.
- It covers one region (Mumbai) and three kinds of problem: open SSH, open RDP and weakened S3 public access protection.
- RDP detection (port 3389) was added after the measurements above, so those times cover SSH and S3 only.
- For S3, it protects the public access block. It does not inspect bucket policies or files.
- Anyone who can edit tags can mark a resource as an exception, so tagging rights need care.
- It has been tested on demo resources, not in production.

## Tech stack

AWS Lambda, EventBridge, CloudTrail, DynamoDB, SNS, SQS, CloudWatch, IAM, Python, Terraform, GitHub Actions
