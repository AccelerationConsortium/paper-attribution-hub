# ---------------------------------------------------------------------------
# IAM — ECS execution/task roles, GitHub OIDC deploy role
# ---------------------------------------------------------------------------

# =============================================
# ECS Execution Role (Fargate agent pulls images, reads secrets)
# =============================================

resource "aws_iam_role" "ecs_execution" {
  name = "${local.name_prefix}-ecs-execution"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = "ecs-tasks.amazonaws.com"
        }
        Action = "sts:AssumeRole"
      }
    ]
  })
  tags = local.common_tags
}

# AWS-managed policy for ECS task execution (ECR pull + CloudWatch logs)
resource "aws_iam_role_policy_attachment" "ecs_execution_base" {
  role       = aws_iam_role.ecs_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# Custom policy: read SSM parameters and Secrets Manager secrets
resource "aws_iam_role_policy" "ecs_execution_secrets" {
  name = "${local.name_prefix}-ecs-execution-secrets"
  role = aws_iam_role.ecs_execution.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "ssm:GetParameters",
          "ssm:GetParametersByPath",
        ]
        Resource = [
          aws_ssm_parameter.anthropic_api_key.arn,
          aws_ssm_parameter.kimi_api_key.arn,
          aws_ssm_parameter.semantic_scholar_api_key.arn,
          aws_ssm_parameter.openalex_mailto.arn,
          aws_ssm_parameter.zotero_api_key.arn,
        ]
      },
      {
        Effect   = "Allow"
        Action   = ["kms:Decrypt"]
        Resource = ["*"]
        Condition = {
          StringEquals = {
            "kms:ViaService" = [
              "ssm.${var.aws_region}.amazonaws.com",
              "secretsmanager.${var.aws_region}.amazonaws.com",
            ]
          }
        }
      }
    ]
  })
}

# =============================================
# ECS Task Role (the running application's permissions)
# =============================================

resource "aws_iam_role" "ecs_task" {
  name = "${local.name_prefix}-ecs-task"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = "ecs-tasks.amazonaws.com"
        }
        Action = "sts:AssumeRole"
      }
    ]
  })
  tags = local.common_tags
}

# Allow the backend API to access only API-owned S3 prefixes (least privilege)
resource "aws_iam_role_policy" "ecs_task_s3" {
  name = "${local.name_prefix}-ecs-task-s3"
  role = aws_iam_role.ecs_task.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "ReadWriteApiPrefixes"
        Effect = "Allow"
        Action = [
          "s3:PutObject",
          "s3:GetObject",
          "s3:DeleteObject",
        ]
        Resource = [
          "${aws_s3_bucket.artifacts.arn}/reviews/*",
          "${aws_s3_bucket.artifacts.arn}/exports/*",
          "${aws_s3_bucket.artifacts.arn}/workspace-backups/*",
        ]
      },
      {
        Sid    = "ReadOnlyModelAndPipelineArtifacts"
        Effect = "Allow"
        Action = [
          "s3:GetObject",
        ]
        Resource = [
          "${aws_s3_bucket.artifacts.arn}/model-snapshots/*",
          "${aws_s3_bucket.artifacts.arn}/pipeline-runs/*",
          "${aws_s3_bucket.artifacts.arn}/manifests/*",
        ]
      },
      {
        Sid      = "ListArtifactsBucket"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = [aws_s3_bucket.artifacts.arn]
      },
    ]
  })
}

# Allow the backend API to call Amazon Bedrock and Bedrock Guardrails via IAM (SigV4)
resource "aws_iam_role_policy" "ecs_task_bedrock" {
  name = "${local.name_prefix}-ecs-task-bedrock"
  role = aws_iam_role.ecs_task.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [
        {
          Sid    = "BedrockInvokeModels"
          Effect = "Allow"
          Action = [
            "bedrock:InvokeModel",
            "bedrock:InvokeModelWithResponseStream",
          ]
          Resource = [
            "arn:aws:bedrock:*::foundation-model/*",
            "arn:aws:bedrock:${var.aws_region}:${data.aws_caller_identity.current.account_id}:inference-profile/*",
          ]
        }
      ],
      var.bedrock_guardrail_enabled ? [
        {
          Sid      = "BedrockApplyGuardrail"
          Effect   = "Allow"
          Action   = ["bedrock:ApplyGuardrail"]
          Resource = [aws_bedrock_guardrail.pas[0].guardrail_arn]
        }
      ] : []
    )
  })
}

# =============================================
# ECS Worker Task Role (dedicated least-privilege role for ETL & model evolution)
# Explicitly separated from API task role: no DynamoDB Slack table or frontend S3 access.
# =============================================

resource "aws_iam_role" "ecs_worker_task" {
  name = "${local.name_prefix}-ecs-worker-task"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = "ecs-tasks.amazonaws.com"
        }
        Action = "sts:AssumeRole"
      }
    ]
  })
  tags = local.common_tags
}

resource "aws_iam_role_policy" "ecs_worker_task_s3" {
  name = "${local.name_prefix}-ecs-worker-task-s3"
  role = aws_iam_role.ecs_worker_task.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "ReadWriteWorkerPrefixes"
        Effect = "Allow"
        Action = [
          "s3:PutObject",
          "s3:GetObject",
        ]
        Resource = [
          "${aws_s3_bucket.artifacts.arn}/model-snapshots/*",
          "${aws_s3_bucket.artifacts.arn}/pipeline-runs/*",
          "${aws_s3_bucket.artifacts.arn}/manifests/*",
          "${aws_s3_bucket.artifacts.arn}/etl-runs/*",
          "${aws_s3_bucket.artifacts.arn}/database-backups/*",
          "${aws_s3_bucket.artifacts.arn}/logs/*",
          "${aws_s3_bucket.artifacts.arn}/raw/*",
        ]
      },
      {
        Sid      = "ListArtifactsBucket"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = [aws_s3_bucket.artifacts.arn]
      },
    ]
  })
}

resource "aws_iam_role_policy" "ecs_worker_task_bedrock" {
  name = "${local.name_prefix}-ecs-worker-task-bedrock"
  role = aws_iam_role.ecs_worker_task.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [
        {
          Sid    = "BedrockInvokeModels"
          Effect = "Allow"
          Action = [
            "bedrock:InvokeModel",
          ]
          Resource = [
            "arn:aws:bedrock:*::foundation-model/*",
            "arn:aws:bedrock:${var.aws_region}:${data.aws_caller_identity.current.account_id}:inference-profile/*",
          ]
        }
      ],
      var.bedrock_guardrail_enabled ? [
        {
          Sid      = "BedrockApplyGuardrail"
          Effect   = "Allow"
          Action   = ["bedrock:ApplyGuardrail"]
          Resource = [aws_bedrock_guardrail.pas[0].guardrail_arn]
        }
      ] : []
    )
  })
}

resource "aws_iam_role_policy" "admin_frontend_assets" {
  name = "${local.name_prefix}-admin-frontend-assets"
  role = aws_iam_role.ecs_task.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = ["s3:GetObject"], Resource = ["${aws_s3_bucket.frontend.arn}/protected-legacy/*"] }]
  })
}

# =============================================
# GitHub Actions OIDC (passwordless CI/CD auth)
# =============================================

resource "aws_iam_openid_connect_provider" "github" {
  count = var.github_org != "" && var.github_oidc_provider_arn == "" ? 1 : 0

  url             = "https://token.actions.githubusercontent.com"
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = ["6938fd4d98bab03faadb97b34396831e3780aea1"]

  tags = local.common_tags
}

locals {
  github_oidc_provider_arn = var.github_oidc_provider_arn != "" ? var.github_oidc_provider_arn : try(aws_iam_openid_connect_provider.github[0].arn, null)
}

resource "aws_iam_role" "github_actions" {
  count = var.github_org != "" ? 1 : 0
  name  = "${local.name_prefix}-github-actions"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Federated = local.github_oidc_provider_arn
        }
        Action = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          }
          StringLike = {
            "token.actions.githubusercontent.com:sub" = var.github_oidc_subject != "" ? var.github_oidc_subject : "repo:${var.github_org}/${var.github_repo}:ref:refs/heads/main"
          }
        }
      }
    ]
  })

  tags = local.common_tags
}

# GitHub Actions deploy policy: ECR push, ECS deploy, S3 sync, CloudFront invalidate
resource "aws_iam_role_policy" "github_actions" {
  count = var.github_org != "" ? 1 : 0
  name  = "${local.name_prefix}-github-actions-deploy"
  role  = aws_iam_role.github_actions[0].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        # ECR: push Docker images
        Effect = "Allow"
        Action = [
          "ecr:GetAuthorizationToken",
          "ecr:BatchCheckLayerAvailability",
          "ecr:GetDownloadUrlForLayer",
          "ecr:BatchGetImage",
          "ecr:PutImage",
          "ecr:InitiateLayerUpload",
          "ecr:UploadLayerPart",
          "ecr:CompleteLayerUpload",
        ]
        Resource = "*"
      },
      {
        # ECS: update service, register/deregister task definitions
        Effect = "Allow"
        Action = [
          "ecs:UpdateService",
          "ecs:DescribeServices",
          "ecs:DescribeTaskDefinition",
          "ecs:RegisterTaskDefinition",
          "ecs:DeregisterTaskDefinition",
          "ecs:ListTaskDefinitions",
        ]
        Resource = "*"
      },
      {
        # S3: sync frontend dist/
        Effect = "Allow"
        Action = [
          "s3:PutObject",
          "s3:GetObject",
          "s3:ListBucket",
          "s3:DeleteObject",
        ]
        Resource = [
          aws_s3_bucket.frontend.arn,
          "${aws_s3_bucket.frontend.arn}/*",
        ]
      },
      {
        # CloudFront: invalidate cache
        Effect   = "Allow"
        Action   = ["cloudfront:CreateInvalidation"]
        Resource = [aws_cloudfront_distribution.frontend.arn]
      },
      {
        # PassRole: allow ECS to assume task execution/task roles on deploy
        Effect = "Allow"
        Action = [
          "iam:PassRole",
        ]
        Resource = [
          aws_iam_role.ecs_execution.arn,
          aws_iam_role.ecs_task.arn,
          aws_iam_role.ecs_worker_task.arn,
          "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${local.name_prefix}-institution-task",
        ]
      },
      {
        # Allow describing ECS clusters (needed by deploy action)
        Effect = "Allow"
        Action = [
          "ecs:DescribeClusters",
          "ecs:ListClusters",
        ]
        Resource = "*"
      },
    ]
  })
}

resource "aws_iam_role_policy" "reader_pairing" {
  name = "${local.name_prefix}-reader-pairing"
  role = aws_iam_role.ecs_task.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"], Resource = "arn:aws:dynamodb:${var.aws_region}:${data.aws_caller_identity.current.account_id}:table/${var.pas_slack_table}" }]
  })
}
