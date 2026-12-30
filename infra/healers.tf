# One small Lambda per problem, each with its own role and only the permissions it needs.

locals {
  healers = {
    ssh = {
      rule_name   = "auto-healer-sg-change"
      source      = "aws.ec2"
      detail      = { eventSource = ["ec2.amazonaws.com"], eventName = ["AuthorizeSecurityGroupIngress", "ModifySecurityGroupRules"] }
      permissions = data.aws_iam_policy_document.ssh.json
    }
    s3 = {
      rule_name = "auto-healer-s3-change"
      source    = "aws.s3"
      detail = {
        eventSource       = ["s3.amazonaws.com"]
        eventName         = ["PutBucketPublicAccessBlock", "DeleteBucketPublicAccessBlock"]
        requestParameters = { bucketName = [{ prefix = "auto-healer-test-" }] }
      }
      permissions = data.aws_iam_policy_document.s3.json
    }
  }
}

data "aws_iam_policy_document" "ssh" {
  statement {
    sid       = "ReadSecurityGroups" # AWS does not support narrowing these two actions
    actions   = ["ec2:DescribeSecurityGroups", "ec2:DescribeSecurityGroupRules"]
    resources = ["*"]
  }

  statement {
    sid       = "RemoveInboundRulesFromEnabledGroups"
    actions   = ["ec2:RevokeSecurityGroupIngress"]
    resources = ["arn:aws:ec2:${var.region}:${data.aws_caller_identity.current.account_id}:security-group/*"]

    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/auto-healer"
      values   = ["enabled"]
    }
  }
}

data "aws_iam_policy_document" "s3" {
  statement {
    sid       = "RestorePublicAccessBlock"
    actions   = ["s3:GetBucketPublicAccessBlock", "s3:PutBucketPublicAccessBlock", "s3:GetBucketTagging"]
    resources = ["arn:aws:s3:::auto-healer-test-*"]
  }
}

data "aws_iam_policy_document" "assume_lambda" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "shared" {
  for_each = local.healers

  statement {
    sid       = "WriteOwnLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.healer[each.key].arn}:*"]
  }
  statement {
    sid       = "SaveFindings"
    actions   = ["dynamodb:PutItem"]
    resources = [aws_dynamodb_table.findings.arn]
  }
  statement {
    sid       = "SendAlerts"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]
  }
  statement {
    sid       = "KeepFailedEvents"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.failed.arn]
  }
}

resource "aws_iam_role" "healer" {
  for_each           = local.healers
  name               = "auto-healer-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.assume_lambda.json
}

resource "aws_iam_role_policy" "shared" {
  for_each = local.healers
  name     = "log-and-alert"
  role     = aws_iam_role.healer[each.key].id
  policy   = data.aws_iam_policy_document.shared[each.key].json
}

resource "aws_iam_role_policy" "healer" {
  for_each = local.healers
  name     = "find-and-fix"
  role     = aws_iam_role.healer[each.key].id
  policy   = each.value.permissions
}

resource "aws_cloudwatch_log_group" "healer" {
  for_each          = local.healers
  name              = "/aws/lambda/auto-healer-${each.key}"
  retention_in_days = 30
}

data "archive_file" "code" {
  type        = "zip"
  source_dir  = "${path.module}/../src"
  output_path = "${path.module}/build/code.zip"
  excludes    = ["__pycache__"]
}

resource "aws_lambda_function" "healer" {
  for_each         = local.healers
  function_name    = "auto-healer-${each.key}"
  role             = aws_iam_role.healer[each.key].arn
  runtime          = "python3.12"
  handler          = "${each.key}_healer.lambda_handler"
  filename         = data.archive_file.code.output_path
  source_code_hash = data.archive_file.code.output_base64sha256
  timeout          = 30
  memory_size      = 512

  environment {
    variables = {
      DRY_RUN    = tostring(var.dry_run)
      TABLE_NAME = aws_dynamodb_table.findings.name
      TOPIC_ARN  = aws_sns_topic.alerts.arn
    }
  }

  # After the first apply, GitHub Actions deploys the code and Terraform manages everything else.
  lifecycle {
    ignore_changes = [filename, source_code_hash]
  }

  depends_on = [aws_iam_role_policy.shared, aws_iam_role_policy.healer]
}

# If a run keeps failing, the event is kept in a queue instead of being lost.
resource "aws_lambda_function_event_invoke_config" "healer" {
  for_each               = local.healers
  function_name          = aws_lambda_function.healer[each.key].function_name
  maximum_retry_attempts = 2

  destination_config {
    on_failure {
      destination = aws_sqs_queue.failed.arn
    }
  }
}

resource "aws_cloudwatch_event_rule" "healer" {
  for_each = local.healers
  name     = each.value.rule_name

  event_pattern = jsonencode({
    source      = [each.value.source]
    detail-type = ["AWS API Call via CloudTrail"]
    detail      = each.value.detail
  })
}

resource "aws_cloudwatch_event_target" "healer" {
  for_each  = local.healers
  rule      = aws_cloudwatch_event_rule.healer[each.key].name
  target_id = "healer"
  arn       = aws_lambda_function.healer[each.key].arn
}

resource "aws_lambda_permission" "eventbridge" {
  for_each      = local.healers
  statement_id  = "AllowEventBridge"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.healer[each.key].function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.healer[each.key].arn
}
