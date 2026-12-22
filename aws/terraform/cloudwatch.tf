# ---------------------------------------------------------------------------
# CloudWatch — Log groups, alarms
# ---------------------------------------------------------------------------

# --- Backend application logs ---

resource "aws_cloudwatch_log_group" "backend" {
  name              = "/ecs/${local.name_prefix}-backend"
  retention_in_days = var.log_retention_days
  tags              = local.common_tags
}

# --- CPU utilization alarm ---

resource "aws_cloudwatch_metric_alarm" "backend_cpu_high" {
  alarm_name          = "${local.name_prefix}-cpu-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 3
  metric_name         = "CPUUtilization"
  namespace           = "AWS/ECS"
  period              = 60
  statistic           = "Average"
  threshold           = 85
  alarm_description   = "Backend service CPU > 85% for 3 minutes"
  alarm_actions       = [] # Add SNS topic ARN for email/chat notifications

  dimensions = {
    ClusterName = aws_ecs_cluster.main.name
    ServiceName = aws_ecs_service.backend.name
  }

  tags = local.common_tags
}

# --- Memory utilization alarm ---

resource "aws_cloudwatch_metric_alarm" "backend_memory_high" {
  alarm_name          = "${local.name_prefix}-memory-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 3
  metric_name         = "MemoryUtilization"
  namespace           = "AWS/ECS"
  period              = 60
  statistic           = "Average"
  threshold           = 85
  alarm_description   = "Backend service memory > 85% for 3 minutes"
  alarm_actions       = [] # Add SNS topic ARN for email/chat notifications

  dimensions = {
    ClusterName = aws_ecs_cluster.main.name
    ServiceName = aws_ecs_service.backend.name
  }

  tags = local.common_tags
}

# --- RDS CPU alarm ---

resource "aws_cloudwatch_metric_alarm" "rds_cpu_high" {
  alarm_name          = "${local.name_prefix}-rds-cpu-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 3
  metric_name         = "CPUUtilization"
  namespace           = "AWS/RDS"
  period              = 60
  statistic           = "Average"
  threshold           = 85
  alarm_description   = "RDS database CPU > 85% for 3 minutes"
  alarm_actions       = [] # Add SNS topic ARN for email/chat notifications

  dimensions = {
    DBInstanceIdentifier = aws_db_instance.main.identifier
  }

  tags = local.common_tags
}

# --- RDS free storage alarm ---

resource "aws_cloudwatch_metric_alarm" "rds_storage_low" {
  alarm_name          = "${local.name_prefix}-rds-storage-low"
  comparison_operator = "LessThanThreshold"
  evaluation_periods  = 2
  metric_name         = "FreeStorageSpace"
  namespace           = "AWS/RDS"
  period              = 300
  statistic           = "Average"
  threshold           = 5 * 1024 * 1024 * 1024 # 5 GB
  alarm_description   = "RDS free storage < 5 GB"
  alarm_actions       = [] # Add SNS topic ARN for email/chat notifications

  dimensions = {
    DBInstanceIdentifier = aws_db_instance.main.identifier
  }

  tags = local.common_tags
}

# ---------------------------------------------------------------------------
# Security & AI Security Monitoring (SNS + CloudWatch Metric Filters + Alarms)
# ---------------------------------------------------------------------------

resource "aws_sns_topic" "security_alerts" {
  name = "${local.name_prefix}-security-alerts"
  tags = local.common_tags
}

resource "aws_sns_topic_subscription" "security_alerts_email" {
  count     = var.security_alarm_email != "" ? 1 : 0
  topic_arn = aws_sns_topic.security_alerts.arn
  protocol  = "email"
  endpoint  = var.security_alarm_email
}

resource "aws_cloudwatch_log_metric_filter" "ai_guardrail_blocks" {
  name           = "${local.name_prefix}-ai-guardrail-blocks"
  log_group_name = aws_cloudwatch_log_group.backend.name
  pattern        = "{ $.event = \"AI_SECURITY_EVENT\" && $.action = \"guardrail_blocked\" }"

  metric_transformation {
    name          = "AIGuardrailBlockedCount"
    namespace     = "PAS/AISecurity"
    value         = "1"
    default_value = "0"
  }
}

resource "aws_cloudwatch_log_metric_filter" "ai_budget_exceeded" {
  name           = "${local.name_prefix}-ai-budget-exceeded"
  log_group_name = aws_cloudwatch_log_group.backend.name
  pattern        = "{ $.event = \"AI_SECURITY_EVENT\" && $.action = \"token_budget_exceeded\" }"

  metric_transformation {
    name          = "AITokenBudgetExceededCount"
    namespace     = "PAS/AISecurity"
    value         = "1"
    default_value = "0"
  }
}

resource "aws_cloudwatch_log_metric_filter" "model_integrity_failed" {
  name           = "${local.name_prefix}-model-integrity-failed"
  log_group_name = aws_cloudwatch_log_group.backend.name
  pattern        = "{ $.event = \"AI_SECURITY_EVENT\" && $.action = \"model_integrity_failed\" }"

  metric_transformation {
    name          = "ModelIntegrityFailedCount"
    namespace     = "PAS/AISecurity"
    value         = "1"
    default_value = "0"
  }
}

resource "aws_cloudwatch_metric_alarm" "ai_guardrail_blocks_high" {
  alarm_name          = "${local.name_prefix}-ai-guardrail-blocks-high"
  alarm_description   = "AI Guardrail blocked >= 10 prompts/responses in 5 minutes (possible prompt injection or abuse)"
  namespace           = "PAS/AISecurity"
  metric_name         = "AIGuardrailBlockedCount"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 10
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.security_alerts.arn]

  tags = local.common_tags
}

resource "aws_cloudwatch_metric_alarm" "ai_budget_exceeded" {
  alarm_name          = "${local.name_prefix}-ai-budget-exceeded"
  alarm_description   = "One or more users hit the daily AI token budget (possible wallet exhaustion attempt)"
  namespace           = "PAS/AISecurity"
  metric_name         = "AITokenBudgetExceededCount"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.security_alerts.arn]

  tags = local.common_tags
}

resource "aws_cloudwatch_metric_alarm" "model_integrity_failed" {
  alarm_name          = "${local.name_prefix}-model-integrity-failed"
  alarm_description   = "CRITICAL: Model artifact SHA-256 verification failed"
  namespace           = "PAS/AISecurity"
  metric_name         = "ModelIntegrityFailedCount"
  statistic           = "Sum"
  period              = 60
  evaluation_periods  = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.security_alerts.arn]

  tags = local.common_tags
}
