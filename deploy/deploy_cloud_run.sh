#!/usr/bin/env bash
# EVAC-GRID 一键部署至 Google Cloud Run（标准服务身份 + Secret Manager + GCS 跨实例原子审批 + global 模型端点）
# 最小 IAM 要求（需预先授予 Cloud Run 运行服务账号）：
#   1. roles/aiplatform.user             （调用 Vertex AI Google 自家 Gemini 模型）
#   2. roles/bigquery.jobUser            （查询 bigquery-public-data.geo_openstreetmap 公开表）
#   3. roles/secretmanager.secretAccessor（读取 Secret Manager 中的 CARD_SIGNING_SECRET）
#   4. roles/storage.objectUser          （仅限 APPROVAL_GCS_BUCKET 桶级，用于 if_generation_match=0 跨实例原子审批）
set -euo pipefail

PROJECT_ID="${GOOGLE_CLOUD_PROJECT:-aqiao-518116}"
CLOUD_RUN_REGION="${CLOUD_RUN_REGION:-us-central1}"
# Gemini 4 Neon / Carbon 官方端点位置独立于 Cloud Run 区域（支持 global / us / eu），默认 global
VERTEX_LOCATION="${GOOGLE_CLOUD_LOCATION:-global}"
SERVICE_NAME="${CLOUD_RUN_SERVICE:-evac-grid}"
SERVICE_ACCOUNT="${CLOUD_RUN_SERVICE_ACCOUNT:-}"
# 仅传 Secret Manager 中的 Secret 名称引用，严禁将真实密钥值作为命令行参数或硬编码默认值
CARD_SIGNING_SECRET_NAME="${CARD_SIGNING_SECRET_NAME:-evac-grid-card-signing-secret}"
# 跨实例原子首次批准记录所使用的 GCS 桶名称（需由运维/Codex 预先在项目内创建）
APPROVAL_GCS_BUCKET="${APPROVAL_GCS_BUCKET:?Please set APPROVAL_GCS_BUCKET to an existing GCS bucket name}"

echo ">>> Deploying ${SERVICE_NAME} to Cloud Run (project=${PROJECT_ID}, run_region=${CLOUD_RUN_REGION}, vertex_location=${VERTEX_LOCATION}, bucket=${APPROVAL_GCS_BUCKET})..."

SA_ARGS=()
if [[ -n "${SERVICE_ACCOUNT}" ]]; then
  SA_ARGS=(--service-account "${SERVICE_ACCOUNT}")
fi

gcloud run deploy "${SERVICE_NAME}" \
  --project "${PROJECT_ID}" \
  --region "${CLOUD_RUN_REGION}" \
  --source . \
  --allow-unauthenticated \
  --cpu 1 \
  --memory 1Gi \
  --max-instances 3 \
  --concurrency 20 \
  --timeout 120 \
  "${SA_ARGS[@]}" \
  --set-env-vars "GOOGLE_GENAI_USE_VERTEXAI=1,GOOGLE_CLOUD_PROJECT=${PROJECT_ID},GOOGLE_CLOUD_LOCATION=${VERTEX_LOCATION},VERTEX_MODEL_FAST=gemini-4-neon,VERTEX_MODEL_DEEP=gemini-4-carbon,RATE_LIMIT_PER_MINUTE=20,APPROVAL_GCS_BUCKET=${APPROVAL_GCS_BUCKET}" \
  --set-secrets "CARD_SIGNING_SECRET=${CARD_SIGNING_SECRET_NAME}:latest"

echo ">>> Deployment complete."
echo ">>> Verify service identity has ONLY: roles/aiplatform.user, roles/bigquery.jobUser, roles/secretmanager.secretAccessor, and bucket-scoped roles/storage.objectUser."
