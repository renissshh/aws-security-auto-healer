variable "region" {
  description = "AWS region to protect"
  type        = string
  default     = "ap-south-1"
}

variable "alert_email" {
  description = "Address that receives an email for every finding"
  type        = string
}

variable "trail_bucket_name" {
  description = "Globally unique name for the CloudTrail log bucket"
  type        = string
}

variable "test_bucket_name" {
  description = "Globally unique name for the demo bucket. Must start with auto-healer-test-"
  type        = string

  validation {
    condition     = startswith(var.test_bucket_name, "auto-healer-test-")
    error_message = "The healer may only change buckets that start with auto-healer-test-."
  }
}

variable "dry_run" {
  description = "When true, findings are only reported and nothing is changed"
  type        = bool
  default     = true
}

variable "github_subject" {
  description = "The only GitHub repository and branch allowed to deploy, in GitHub's OIDC subject format"
  type        = string
}
