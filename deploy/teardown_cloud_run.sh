#!/usr/bin/env bash
# EVAC-GRID 赛后/赠金到期前一键清理 Cloud Run 资源，确保零意外账单
set -euo pipefail

PROJECT_ID="${GOOGLE_CLOUD_PROJECT:-aqiao-518116}"
REGION="${GOOGLE_CLOUD_LOCATION:-us-central1}"
SERVICE_NAME="${CLOUD_RUN_SERVICE:-evac-grid}"

echo ">>> Deleting Cloud Run service ${SERVICE_NAME} in ${PROJECT_ID}/${REGION}..."
gcloud run services delete "${SERVICE_NAME}" \
  --project "${PROJECT_ID}" \
  --region "${REGION}" \
  --quiet

echo ">>> Cleanup complete."
