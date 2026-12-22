# ---------------------------------------------------------------------------
# AWS WAFv2 — Edge protection & AI endpoint rate limiting on CloudFront
# Must be deployed in us-east-1 (scope = CLOUDFRONT).
# ---------------------------------------------------------------------------

resource "aws_wafv2_web_acl" "cloudfront" {
  count    = var.waf_enabled ? 1 : 0
  provider = aws.us-east-1

  name        = "${local.name_prefix}-cf-waf"
  description = "Zero Trust WAF and AI rate limiting for Paper Attribution System"
  scope       = "CLOUDFRONT"

  default_action {
    allow {}
  }

  # 1. Strict rate limit on LLM / AI-backed routes to prevent Wallet Exhaustion (DoW)
  rule {
    name     = "RateLimitAIEndpoints"
    priority = 10

    action {
      block {
        custom_response {
          response_code = 429
        }
      }
    }

    statement {
      rate_based_statement {
        limit              = var.waf_ai_rate_limit
        aggregate_key_type = "IP"

        scope_down_statement {
          or_statement {
            statement {
              byte_match_statement {
                search_string         = "/api/chat"
                positional_constraint = "STARTS_WITH"
                field_to_match {
                  uri_path {}
                }
                text_transformation {
                  priority = 0
                  type     = "LOWERCASE"
                }
              }
            }
            statement {
              byte_match_statement {
                search_string         = "/api/analytics/report"
                positional_constraint = "STARTS_WITH"
                field_to_match {
                  uri_path {}
                }
                text_transformation {
                  priority = 0
                  type     = "LOWERCASE"
                }
              }
            }
            statement {
              byte_match_statement {
                search_string         = "/api/retrieve/answer"
                positional_constraint = "STARTS_WITH"
                field_to_match {
                  uri_path {}
                }
                text_transformation {
                  priority = 0
                  type     = "LOWERCASE"
                }
              }
            }
            statement {
              byte_match_statement {
                search_string         = "/api/transfer"
                positional_constraint = "STARTS_WITH"
                field_to_match {
                  uri_path {}
                }
                text_transformation {
                  priority = 0
                  type     = "LOWERCASE"
                }
              }
            }
          }
        }
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${local.name_prefix}-waf-ai-rate-limit"
      sampled_requests_enabled   = true
    }
  }

  # 2. General API rate limit
  rule {
    name     = "RateLimitGeneralAPI"
    priority = 20

    action {
      block {
        custom_response {
          response_code = 429
        }
      }
    }

    statement {
      rate_based_statement {
        limit              = var.waf_api_rate_limit
        aggregate_key_type = "IP"

        scope_down_statement {
          byte_match_statement {
            search_string         = "/api/"
            positional_constraint = "STARTS_WITH"
            field_to_match {
              uri_path {}
            }
            text_transformation {
              priority = 0
              type     = "LOWERCASE"
            }
          }
        }
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${local.name_prefix}-waf-api-rate-limit"
      sampled_requests_enabled   = true
    }
  }

  # 3. AWS Managed Common Rule Set (SQLi/XSS/LFI/etc.)
  # Count SizeRestrictions_BODY to avoid false positives on large academic abstracts/chat payloads.
  rule {
    name     = "AWSManagedRulesCommonRuleSet"
    priority = 30

    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesCommonRuleSet"
        vendor_name = "AWS"

        rule_action_override {
          name = "SizeRestrictions_BODY"
          action_to_use {
            count {}
          }
        }
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${local.name_prefix}-waf-common"
      sampled_requests_enabled   = true
    }
  }

  # 4. AWS Managed Known Bad Inputs (Log4j, SSRF patterns, etc.)
  rule {
    name     = "AWSManagedRulesKnownBadInputsRuleSet"
    priority = 40

    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesKnownBadInputsRuleSet"
        vendor_name = "AWS"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${local.name_prefix}-waf-bad-inputs"
      sampled_requests_enabled   = true
    }
  }

  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = "${local.name_prefix}-cf-waf"
    sampled_requests_enabled   = true
  }

  tags = merge(local.common_tags, { Name = "${local.name_prefix}-cf-waf" })
}

# CloudWatch Alarm in us-east-1 for WAF blocked request spikes
resource "aws_cloudwatch_metric_alarm" "waf_blocked_high" {
  count    = var.waf_enabled ? 1 : 0
  provider = aws.us-east-1

  alarm_name          = "${local.name_prefix}-waf-blocked-high"
  alarm_description   = "CloudFront WAF blocked > 50 requests in 5 minutes"
  namespace           = "AWS/WAFV2"
  metric_name         = "BlockedRequests"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  comparison_operator = "GreaterThanThreshold"
  threshold           = 50
  treat_missing_data  = "notBreaching"

  dimensions = {
    WebACL = aws_wafv2_web_acl.cloudfront[0].name
    Region = "Global"
    Rule   = "ALL"
  }

  tags = local.common_tags
}
