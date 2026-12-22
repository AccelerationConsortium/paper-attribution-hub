# ---------------------------------------------------------------------------
# Application Load Balancer — terminates HTTPS, forwards to ECS on port 8000
# ---------------------------------------------------------------------------

resource "aws_lb" "main" {
  name               = "${local.name_prefix}-alb"
  internal           = false
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb.id]
  subnets            = aws_subnet.public[*].id

  enable_deletion_protection = var.environment == "prod"

  tags = merge(local.common_tags, { Name = "${local.name_prefix}-alb" })
}

# --- Target group ---

resource "aws_lb_target_group" "backend" {
  name        = "${local.name_prefix}-backend-tg"
  port        = 8000
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = aws_vpc.main.id

  health_check {
    enabled             = true
    path                = "/health"
    protocol            = "HTTP"
    port                = "traffic-port"
    interval            = 30
    timeout             = 5
    healthy_threshold   = 3
    unhealthy_threshold = 3
    matcher             = "200"
  }

  # Allow tasks up to 120s to start (alembic + data seeding before health pass)
  deregistration_delay = 30

  tags = local.common_tags
}

# Shared secret injected by CloudFront and verified by ALB listeners so direct
# origin requests bypassing CloudFront/WAF are rejected with 403.
resource "random_password" "origin_verify" {
  length  = 32
  special = false
}

# --- HTTP listener ---

resource "aws_lb_listener" "http" {
  # Wait for the edge to send the verification header before enforcing it.
  depends_on = [aws_cloudfront_distribution.frontend]

  load_balancer_arn = aws_lb.main.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type = var.api_domain != "" ? "redirect" : "fixed-response"

    dynamic "redirect" {
      for_each = var.api_domain != "" ? [1] : []
      content {
        port        = "443"
        protocol    = "HTTPS"
        status_code = "HTTP_301"
      }
    }

    dynamic "fixed_response" {
      for_each = var.api_domain == "" ? [1] : []
      content {
        content_type = "application/json"
        message_body = "{\"detail\":\"Direct origin access is forbidden\"}"
        status_code  = "403"
      }
    }
  }
}

resource "aws_lb_listener_rule" "http_origin_verify" {
  count        = var.api_domain == "" ? 1 : 0
  listener_arn = aws_lb_listener.http.arn
  priority     = 10

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.backend.arn
  }

  condition {
    http_header {
      http_header_name = "X-Origin-Verify"
      values           = [random_password.origin_verify.result]
    }
  }
}

# --- HTTPS listener ---

resource "aws_lb_listener" "https" {
  # Wait for the edge to send the verification header before enforcing it.
  depends_on = [aws_cloudfront_distribution.frontend]

  count = var.api_domain != "" ? 1 : 0

  load_balancer_arn = aws_lb.main.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = aws_acm_certificate.api[0].arn

  default_action {
    type = "fixed-response"

    fixed_response {
      content_type = "application/json"
      message_body = "{\"detail\":\"Direct origin access is forbidden\"}"
      status_code  = "403"
    }
  }
}

resource "aws_lb_listener_rule" "https_origin_verify" {
  count        = var.api_domain != "" ? 1 : 0
  listener_arn = aws_lb_listener.https[0].arn
  priority     = 10

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.backend.arn
  }

  condition {
    http_header {
      http_header_name = "X-Origin-Verify"
      values           = [random_password.origin_verify.result]
    }
  }
}
