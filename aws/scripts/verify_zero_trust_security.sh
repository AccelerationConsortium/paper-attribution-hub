#!/usr/bin/env bash
# Run against the initialized Terraform state for the deployed PAS environment.
set -euo pipefail
environment="${1:-dev}"
region="${AWS_REGION:-ca-central-1}"
tf_dir="$(cd "$(dirname "$0")/../terraform" && pwd)"
output() { terraform -chdir="$tf_dir" output -raw "$1"; }
prefix="paper-attribution-${environment}"
topic="$(output security_alerts_topic_arn)"
[[ "$topic" == *":sns:$region:"*":$prefix-security-alerts" ]] || { echo "Wrong environment or region" >&2; exit 1; }

echo "Checking public API and direct origin"
curl -fsS --max-time 15 "$(output frontend_url)/api/health" | jq -e '.status == "ok"' >/dev/null
origin="$(output alb_dns_name)"
if code=$(curl -sS --connect-timeout 5 --max-time 10 -o /dev/null -w '%{http_code}' "http://$origin/health"); then
  [[ "$code" == 403 ]] || { echo "Unexpected origin response $code" >&2; exit 1; }
else
  result=$?
  [[ "$result" == 28 ]] || exit "$result"
fi

echo "Checking deployed CloudFront WAF and immutable guardrail"
distribution="$(output cloudfront_distribution_id)"
waf="$(output waf_web_acl_arn)"
aws cloudfront get-distribution --id "$distribution" --output json |
  jq -e --arg waf "$waf" '.Distribution | .Status == "Deployed" and .DistributionConfig.WebACLId == $waf and ($waf | length > 0)' >/dev/null
guard="$(output bedrock_guardrail_id)"
version="$(output bedrock_guardrail_version)"
[[ "$version" =~ ^[1-9][0-9]*$ ]]
aws bedrock get-guardrail --region "$region" --guardrail-identifier "$guard" --guardrail-version "$version" --output json |
  jq -e --arg version "$version" '.status == "READY" and .version == $version' >/dev/null

echo "Checking live ECS configuration"
task=$(aws ecs describe-services --region "$region" --cluster "$(output ecs_cluster_name)" --services "$(output ecs_service_name)" --query 'services[0].taskDefinition' --output text)
aws ecs describe-task-definition --region "$region" --task-definition "$task" --output json |
  jq -e --arg id "$guard" --arg ver "$version" --arg table "$prefix-ai-budget" '
    .taskDefinition.containerDefinitions[] | select(.name=="backend") | .environment | map({key:.name,value:.value}) | from_entries |
    .PAS_BEDROCK_GUARDRAIL_ID==$id and .PAS_BEDROCK_GUARDRAIL_VERSION==$ver and
    .PAS_AI_GUARDRAIL_FAIL_CLOSED=="true" and .PAS_AI_BUDGET_TABLE==$table' >/dev/null
aws dynamodb describe-table --region "$region" --table-name "$prefix-ai-budget" --query 'Table.TableStatus' --output text | grep -qx ACTIVE

echo "Checking security alarm actions"
aws sns get-topic-attributes --region "$region" --topic-arn "$topic" >/dev/null
aws cloudwatch describe-alarms --region "$region" --alarm-names "$prefix-ai-guardrail-blocks-high" "$prefix-ai-budget-exceeded" "$prefix-model-integrity-failed" --output json |
  jq -e --arg topic "$topic" '.MetricAlarms | length == 3 and all(.ActionsEnabled and (.AlarmActions | index($topic) != null))' >/dev/null
echo "PAS security checks passed"
