output "test_security_group" {
  value = aws_security_group.test.id
}

output "test_bucket" {
  value = aws_s3_bucket.test.id
}
