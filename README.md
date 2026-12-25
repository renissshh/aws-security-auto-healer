# AWS Security Auto-Healer

Detects risky AWS security changes and fixes them automatically.

> **Status:** In progress. The features below are planned and will be ticked off as they are built and tested.

## The problem

In AWS, one small mistake can expose a whole system. If SSH is open to the entire internet, attackers can keep trying to break into the server, and a public S3 bucket can leak private files. People may not notice these mistakes for hours, so this project detects them, fixes them automatically and records what happened.

## How it will work

```mermaid
flowchart LR
    A[Risky change] --> B[CloudTrail]
    B --> C[EventBridge]
    C --> D[Lambda]
    D --> E[Fix the resource]
    D --> F[DynamoDB audit log]
    D --> G[SNS email alert]
```

## Planned features

- [ ] Detect SSH open to the internet
- [ ] Close the open SSH rule automatically
- [ ] Detect and block public S3 buckets
- [ ] Dry-run mode and approved exceptions
- [ ] Audit log and email alerts
- [ ] Infrastructure as code with Terraform
- [ ] Automated tests and CI/CD

## Tech stack

AWS Lambda, EventBridge, CloudTrail, DynamoDB, SNS, SQS, Python, Terraform, GitHub Actions
In AWS, one small mistake can expose a whole system. If SSH is open to the entire internet, attackers can keep trying to break into the server, and a public S3 bucket can leak private files. People may not notice these mistakes for hours, so this project detects them, fixes them automatically and records what happened.