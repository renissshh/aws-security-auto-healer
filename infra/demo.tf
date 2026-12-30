# Safe things to break on purpose. No server uses this group and the bucket is empty.

data "aws_vpc" "default" {
  default = true
}

resource "aws_security_group" "test" {
  name        = "auto-healer-test"
  description = "Auto-Healer test group"
  vpc_id      = data.aws_vpc.default.id
  tags        = { auto-healer = "enabled" }
}

resource "aws_s3_bucket" "test" {
  bucket = var.test_bucket_name
  tags   = { auto-healer = "enabled" }
}
