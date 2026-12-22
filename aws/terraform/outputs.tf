# ---------------------------------------------------------------------------
# Outputs — values needed for CI/CD and manual configuration
# ---------------------------------------------------------------------------

output "api_endpoint" {
  description = "Same-origin API base URL through CloudFront"
  value       = "${var.frontend_domain != "" ? "https://${var.frontend_domain}" : "https://${aws_cloudfront_distribution.frontend.domain_name}"}/api"
}

output "frontend_url" {
  description = "Frontend URL (CloudFront or custom domain)"
  value       = var.frontend_domain != "" ? "https://${var.frontend_domain}" : "https://${aws_cloudfront_distribution.frontend.domain_name}"
}

output "rds_endpoint" {
  description = "RDS instance endpoint (hostname)"
  value       = aws_db_instance.main.address
}

output "rds_port" {
  description = "RDS instance port"
  value       = aws_db_instance.main.port
}

output "ecr_repository_url" {
  description = "ECR repository URL for pushing Docker images"
  value       = aws_ecr_repository.backend.repository_url
}

output "ecs_cluster_name" {
  description = "ECS cluster name (for CI/CD)"
  value       = aws_ecs_cluster.main.name
}

output "ecs_service_name" {
  description = "ECS service name (for CI/CD)"
  value       = aws_ecs_service.backend.name
}

output "worker_task_definition_arn" {
  description = "Task definition used by scheduled and event-driven ETL workers"
  value       = aws_ecs_task_definition.worker.arn
}

output "worker_security_group_id" {
  description = "Security group for one-off and scheduled worker tasks"
  value       = aws_security_group.worker.id
}

output "private_subnet_ids" {
  description = "Private subnets used by scheduled and one-off worker tasks"
  value       = aws_subnet.private[*].id
}

output "worker_failure_queue_url" {
  description = "SQS queue receiving scheduling and non-zero worker task failures"
  value       = aws_sqs_queue.worker_failures.url
}

output "cloudfront_distribution_id" {
  description = "CloudFront distribution ID (for cache invalidation)"
  value       = aws_cloudfront_distribution.frontend.id
}

output "frontend_bucket_name" {
  description = "S3 bucket name for frontend deployment"
  value       = aws_s3_bucket.frontend.id
}

output "artifacts_bucket_name" {
  description = "S3 bucket name for artifacts storage"
  value       = aws_s3_bucket.artifacts.id
}

output "alb_dns_name" {
  description = "ALB DNS name (use if no custom API domain configured)"
  value       = aws_lb.main.dns_name
}

output "github_actions_role_arn" {
  description = "ARN of the IAM role for GitHub Actions (for OIDC setup)"
  value       = var.github_org != "" ? aws_iam_role.github_actions[0].arn : null
}

output "ssm_parameter_prefix" {
  description = "SSM parameter path prefix for API keys"
  value       = "/${local.name_prefix}"
}

output "waf_web_acl_arn" {
  description = "CloudFront WAFv2 Web ACL ARN (null when waf_enabled = false)"
  value       = var.waf_enabled ? aws_wafv2_web_acl.cloudfront[0].arn : null
}

output "bedrock_guardrail_id" {
  description = "Amazon Bedrock Guardrail ID for AI input/output screening"
  value       = var.bedrock_guardrail_enabled ? aws_bedrock_guardrail.pas[0].guardrail_id : null
}

output "bedrock_guardrail_version" {
  description = "Immutable Amazon Bedrock Guardrail version"
  value       = var.bedrock_guardrail_enabled ? aws_bedrock_guardrail_version.pas[0].version : null
}

output "security_alerts_topic_arn" {
  description = "SNS topic ARN for CloudWatch AI and infrastructure security alarms"
  value       = aws_sns_topic.security_alerts.arn
}

output "worker_task_role_arn" {
  description = "Dedicated least-privilege IAM role ARN for scheduled ETL/model workers"
  value       = aws_iam_role.ecs_worker_task.arn
}
