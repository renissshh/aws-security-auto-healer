output "test_security_group" {
  value = aws_security_group.test.id
}

output "test_bucket" {
  value = aws_s3_bucket.test.id
}

output "deploy_role_arn" {
  description = "Save this as the AWS_ROLE_ARN secret in GitHub"
  value       = aws_iam_role.deploy.arn
}
