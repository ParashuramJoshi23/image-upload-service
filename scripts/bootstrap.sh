#!/usr/bin/env bash
# Create the S3 bucket and DynamoDB table this service needs, in LocalStack.
# Idempotent — safe to run repeatedly.
set -euo pipefail

ENDPOINT="${LOCALSTACK_ENDPOINT:-http://localhost:4566}"
BUCKET="${S3_BUCKET:-image-service-bucket}"
TABLE="${DYNAMODB_TABLE:-image-service-metadata}"

export AWS_ACCESS_KEY_ID="${AWS_ACCESS_KEY_ID:-test}"
export AWS_SECRET_ACCESS_KEY="${AWS_SECRET_ACCESS_KEY:-test}"
export AWS_DEFAULT_REGION="${AWS_REGION:-us-east-1}"

echo "Waiting for LocalStack at $ENDPOINT..."
until curl -sf "$ENDPOINT/_localstack/health" > /dev/null; do sleep 1; done

echo "Creating S3 bucket: $BUCKET"
if aws --endpoint-url="$ENDPOINT" s3api head-bucket --bucket "$BUCKET" > /dev/null 2>&1; then
  echo "  already exists"
else
  aws --endpoint-url="$ENDPOINT" s3 mb "s3://$BUCKET"
fi

echo "Creating DynamoDB table: $TABLE"
if aws --endpoint-url="$ENDPOINT" dynamodb describe-table --table-name "$TABLE" > /dev/null 2>&1; then
  echo "  already exists"
else
  aws --endpoint-url="$ENDPOINT" dynamodb create-table \
    --table-name "$TABLE" \
    --attribute-definitions AttributeName=image_id,AttributeType=S \
    --key-schema AttributeName=image_id,KeyType=HASH \
    --billing-mode PAY_PER_REQUEST > /dev/null
fi

echo "Done."
