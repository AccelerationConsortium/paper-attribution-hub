# ---------------------------------------------------------------------------
# Amazon Bedrock Guardrails — Zero Trust AI firewall for prompt injection,
# credential/PII leakage, and optional contextual grounding.
# Works for both Bedrock models and external providers via ApplyGuardrail API.
# ---------------------------------------------------------------------------

resource "aws_bedrock_guardrail" "pas" {
  count = var.bedrock_guardrail_enabled ? 1 : 0

  name                      = "${local.name_prefix}-ai-guardrail"
  description               = "Zero Trust AI Guardrail for PAS (prompt injection, credential/PII protection)"
  blocked_input_messaging   = "Request blocked by PAS AI security policy."
  blocked_outputs_messaging = "Response blocked by PAS AI security policy."

  content_policy_config {
    filters_config {
      type            = "PROMPT_ATTACK"
      input_strength  = "HIGH"
      output_strength = "NONE"
    }
    filters_config {
      type            = "MISCONDUCT"
      input_strength  = "MEDIUM"
      output_strength = "MEDIUM"
    }
    filters_config {
      type            = "HATE"
      input_strength  = "MEDIUM"
      output_strength = "MEDIUM"
    }
    filters_config {
      type            = "VIOLENCE"
      input_strength  = "MEDIUM"
      output_strength = "MEDIUM"
    }
  }

  sensitive_information_policy_config {
    pii_entities_config {
      type   = "AWS_ACCESS_KEY"
      action = "BLOCK"
    }
    pii_entities_config {
      type   = "AWS_SECRET_KEY"
      action = "BLOCK"
    }
    pii_entities_config {
      type   = "PASSWORD"
      action = "ANONYMIZE"
    }
    pii_entities_config {
      type   = "CA_SOCIAL_INSURANCE_NUMBER"
      action = "ANONYMIZE"
    }
    pii_entities_config {
      type   = "US_SOCIAL_SECURITY_NUMBER"
      action = "ANONYMIZE"
    }

    regexes_config {
      name        = "AnthropicAPIKey"
      description = "Block Anthropic API keys from entering or leaving prompts"
      pattern     = "sk-ant-[A-Za-z0-9_-]{20,}"
      action      = "BLOCK"
    }
    regexes_config {
      name        = "SlackToken"
      description = "Block Slack bot/user tokens"
      pattern     = "xox[baprs]-[A-Za-z0-9-]{10,}"
      action      = "BLOCK"
    }
  }

  dynamic "contextual_grounding_policy_config" {
    for_each = var.bedrock_guardrail_grounding_enabled ? [1] : []
    content {
      filters_config {
        type      = "GROUNDING"
        threshold = 0.7
      }
      filters_config {
        type      = "RELEVANCE"
        threshold = 0.5
      }
    }
  }

  tags = merge(local.common_tags, { Name = "${local.name_prefix}-ai-guardrail" })
}

resource "aws_bedrock_guardrail_version" "pas" {
  count = var.bedrock_guardrail_enabled ? 1 : 0

  guardrail_arn = aws_bedrock_guardrail.pas[0].guardrail_arn
  description   = "Immutable PAS AI Guardrail version managed by Terraform"

  lifecycle {
    replace_triggered_by  = [aws_bedrock_guardrail.pas[count.index]]
    create_before_destroy = true
  }
}

resource "aws_dynamodb_table" "ai_budget" {
  name         = "${local.name_prefix}-ai-budget"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "actor_day"

  attribute {
    name = "actor_day"
    type = "S"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}

resource "aws_iam_role_policy" "ai_budget" {
  for_each = { api = aws_iam_role.ecs_task.id, worker = aws_iam_role.ecs_worker_task.id }
  name     = "${local.name_prefix}-ai-budget"
  role     = each.value
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "dynamodb:UpdateItem"
      Resource = aws_dynamodb_table.ai_budget.arn
    }]
  })
}
