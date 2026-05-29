# Image Service

A serverless image upload and storage service built with Python, AWS Lambda, API Gateway, S3, and DynamoDB. Designed for local development with [LocalStack](https://localstack.cloud/).

## Architecture

```
Client → API Gateway → Lambda (handler) → S3  (image blobs)
                                        → DynamoDB (metadata)
```

| Method | Path | Handler | Description |
|--------|------|---------|-------------|
| POST | `/images` | `upload.handler` | Upload image with metadata |
| GET | `/images` | `list_images.handler` | List images (filterable) |
| GET | `/images/{image_id}` | `get_image.handler` | Get metadata + presigned URL |
| GET | `/images/{image_id}/view` | `view_image.handler` | Stream raw image bytes (inline; `?download=1` to force-download) |
| DELETE | `/images/{image_id}` | `delete_image.handler` | Delete image |

## Prerequisites

- **Python 3.9+** for local development (the pinned test dependencies — `moto 5.x`, `pytest 9.x` — require it). Verified on 3.11 and 3.14.
- **Lambda runtime**: `python3.11` (set in `template.yaml`). Keep handler code compatible with whatever runtime you deploy to.
- Docker + Docker Compose (for LocalStack)
- [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html) (optional, only needed for `sam build` / `sam deploy` against real AWS)
- AWS CLI (for the `bootstrap.sh` script that creates the LocalStack bucket + table)

Pinned versions live in `requirements.txt` (runtime) and `requirements-dev.txt` (tests + local dev). The pins are exact (`==`) — bump them deliberately when you want to upgrade.

## Quick Start (Local with LocalStack)

```bash
# 1. Start LocalStack (S3 + DynamoDB on localhost:4566)
docker-compose up -d

# 2. Create the bucket + table (idempotent)
./scripts/bootstrap.sh

# 3. Install dependencies
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt

# 4. Run the HTTP shim that adapts HTTP requests to Lambda events
USE_LOCALSTACK=true \
LOCALSTACK_ENDPOINT=http://localhost:4566 \
S3_BUCKET=image-service-bucket \
DYNAMODB_TABLE=image-service-metadata \
AWS_REGION=us-east-1 AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test \
.venv/bin/python scripts/local_server.py
```

The handlers are now reachable at `http://localhost:8080/images`. After uploading one image, you can open `http://localhost:8080/images/<image_id>/view` directly in a browser tab to see it.

### Try it from Postman

Import `postman/image-service.postman_collection.json` and run the collection — it includes a 74-byte sample PNG, chains `image_id` from the upload response into the get/delete requests, and covers happy-path + 400/404 cases.

### Try it from the shell

```bash
USE_LOCALSTACK=true \
LOCALSTACK_ENDPOINT=http://localhost:4566 \
S3_BUCKET=image-service-bucket DYNAMODB_TABLE=image-service-metadata \
AWS_REGION=us-east-1 AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test \
.venv/bin/python scripts/smoke_localstack.py
```

This drives every handler end-to-end (upload → list → get → download via presigned URL → delete → 404) and asserts each step.

## Running Tests

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest tests/
```

Tests use `moto` to mock S3 and DynamoDB — **no Docker required** for the unit-test pass.

---

## API Reference

### POST /images — Upload image

Upload a base64-encoded image with metadata.

**Request body (JSON):**

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `filename` | string | ✅ | Must have a supported extension (`.jpg`, `.jpeg`, `.png`, `.gif`, `.webp`) |
| `image` | string | ✅ | Base64-encoded image bytes |
| `description` | string | ❌ | Free-text description |
| `tags` | string[] | ❌ | List of searchable tags |
| `uploader` | string | ❌ | Uploader identifier (default: `anonymous`) |

**Constraints:**
- Max raw image size: **~4.5 MB** (accounts for 6 MB API Gateway limit after base64 overhead)
- Supported formats: JPEG, PNG, GIF, WebP (validated by magic bytes, not just extension)

**Response 201:**
```json
{
  "image_id": "550e8400-e29b-41d4-a716-446655440000",
  "message": "Image uploaded successfully",
  "metadata": {
    "image_id": "550e8400-e29b-41d4-a716-446655440000",
    "filename": "sunset.jpg",
    "s3_key": "images/550e8400.../sunset.jpg",
    "content_type": "image/jpeg",
    "size_bytes": 204800,
    "upload_timestamp": "2024-01-15T10:30:00+00:00",
    "upload_date": "2024-01-15",
    "tags": ["nature", "sunset"],
    "description": "Golden hour at the beach",
    "uploader": "alice@example.com"
  }
}
```

**curl example:**
```bash
IMAGE_B64=$(base64 -w0 photo.jpg)
curl -X POST https://<api-id>.execute-api.us-east-1.amazonaws.com/prod/images \
  -H "Content-Type: application/json" \
  -d "{
    \"filename\": \"photo.jpg\",
    \"image\": \"$IMAGE_B64\",
    \"tags\": [\"nature\", \"sunset\"],
    \"description\": \"Golden hour\",
    \"uploader\": \"alice@example.com\"
  }"
```

---

### GET /images — List images

List images with optional filters. All parameters are combinable.

**Query parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `tag` | string | Filter to images containing this tag |
| `uploader` | string | Filter by uploader identifier |
| `date_from` | string | Inclusive start date `YYYY-MM-DD` |
| `date_to` | string | Inclusive end date `YYYY-MM-DD` |
| `content_type` | string | Filter by MIME type (e.g. `image/png`) |
| `limit` | integer | Max results per page (default 50, max 100) |
| `last_key` | string | Pagination token (`image_id`) from previous response |

**Response 200:**
```json
{
  "images": [ { "image_id": "...", "filename": "...", ... } ],
  "count": 12,
  "next_key": "550e8400-..."   // present only when more pages exist
}
```

**curl examples:**
```bash
BASE_URL="https://<api-id>.execute-api.us-east-1.amazonaws.com/prod"

# List all
curl "$BASE_URL/images"

# Filter by tag
curl "$BASE_URL/images?tag=sunset"

# Filter by uploader
curl "$BASE_URL/images?uploader=alice@example.com"

# Date range
curl "$BASE_URL/images?date_from=2024-01-01&date_to=2024-01-31"

# Combined: tag + date range
curl "$BASE_URL/images?tag=nature&date_from=2024-01-01"

# Pagination
curl "$BASE_URL/images?limit=10"
# Use next_key from response for next page:
curl "$BASE_URL/images?limit=10&last_key=<next_key>"
```

---

### GET /images/{image_id} — Get image

Returns image metadata and a presigned S3 URL for downloading.

**Response 200:**
```json
{
  "metadata": { "image_id": "...", "filename": "...", ... },
  "download_url": "https://s3.amazonaws.com/image-service-bucket/images/.../photo.jpg?X-Amz-...",
  "url_expires_in_seconds": 3600
}
```

**Response 404:**
```json
{ "error": "Image '550e8400-...' not found" }
```

**curl example:**
```bash
curl "$BASE_URL/images/550e8400-e29b-41d4-a716-446655440000"
# Then download the image:
curl -o downloaded.jpg "$(curl -s "$BASE_URL/images/<id>" | jq -r '.download_url')"
```

---

### GET /images/{image_id}/view — Stream image bytes

Returns the raw image bytes with the original `Content-Type`. Unlike `GET /images/{image_id}` (which hands back a presigned S3 URL), this endpoint streams the bytes through the Lambda so it works directly in a browser tab or Postman's response preview without a second hop.

**Query parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `download` | `1` / `true` / `yes` | Forces `Content-Disposition: attachment` so browsers prompt to save the file. Omit for inline display. |

**Response 200** — body is the binary image; key headers:

| Header | Example | Notes |
|--------|---------|-------|
| `Content-Type` | `image/png` | Copied from the metadata stored at upload time. |
| `Content-Length` | `204800` | Byte length of the image. |
| `Content-Disposition` | `inline; filename="sunset.jpg"` | Becomes `attachment; ...` when `download=1`. |
| `Cache-Control` | `private, max-age=3600` | Per-client cache hint. |

> **API Gateway note**: this handler returns `isBase64Encoded: true` so API Gateway un-base64s the body before sending it on the wire. The SAM template (`template.yaml`) already sets `BinaryMediaTypes: ["image/*"]`, which is the trigger that turns this on.

**Response 404:**
```json
{ "error": "Image '550e8400-...' not found" }
```

**Examples:**
```bash
# Inline view — open in a browser tab:
#   http://localhost:8080/images/<image_id>/view
curl -o received.png "$BASE_URL/images/550e8400-e29b-41d4-a716-446655440000/view"

# Force download (Content-Disposition: attachment):
curl -OJ "$BASE_URL/images/550e8400-e29b-41d4-a716-446655440000/view?download=1"
```

In Postman: the response renders as an image in the **Preview** tab. To save it to disk, use **Save Response → Save to file** in the response pane.

---

### DELETE /images/{image_id} — Delete image

Removes image metadata from DynamoDB first, then deletes the object from S3.

**Response 200:**
```json
{ "message": "Image deleted successfully", "image_id": "550e8400-..." }
```

**Response 404:**
```json
{ "error": "Image '550e8400-...' not found" }
```

**curl example:**
```bash
curl -X DELETE "$BASE_URL/images/550e8400-e29b-41d4-a716-446655440000"
```

---

## Deployment (AWS)

```bash
sam build
sam deploy --guided
# Follow prompts — the API URL is printed in Outputs
```

## Project Structure

```
image-service/
├── src/
│   ├── handlers/
│   │   ├── upload.py        # POST /images
│   │   ├── list_images.py   # GET /images
│   │   ├── get_image.py     # GET /images/{image_id}
│   │   ├── view_image.py    # GET /images/{image_id}/view
│   │   └── delete_image.py  # DELETE /images/{image_id}
│   └── utils/
│       ├── aws_clients.py   # boto3 client factories
│       ├── validators.py    # magic-bytes + field validation
│       └── json_encoder.py  # Decimal-safe JSON encoder
├── tests/                   # 42 moto-backed unit tests
│   ├── conftest.py          # moto fixtures (function-scoped)
│   ├── test_upload.py
│   ├── test_list_images.py
│   ├── test_get_image.py
│   ├── test_view_image.py
│   └── test_delete_image.py
├── scripts/
│   ├── bootstrap.sh         # create S3 bucket + DynamoDB table in LocalStack
│   ├── local_server.py      # HTTP shim — HTTP → Lambda event → handler
│   └── smoke_localstack.py  # end-to-end driver, exits non-zero on failure
├── postman/
│   └── image-service.postman_collection.json
├── template.yaml            # SAM / CloudFormation IaC
├── docker-compose.yml       # LocalStack
├── requirements.txt
├── requirements-dev.txt
└── setup.cfg
```

## Design Notes

- **Magic-bytes validation**: uploaded bytes are inspected (not just the filename/Content-Type) before writing to S3, preventing arbitrary file uploads.
- **Delete ordering**: DynamoDB item is removed first, so no new presigned URLs can be generated for a deleted image. If S3 deletion then fails, the object is orphaned but not discoverable; an S3 lifecycle rule on the `images/` prefix provides a safety net.
- **Pagination**: the list endpoint accepts a `last_key` token and respects DynamoDB's `LastEvaluatedKey` to handle tables larger than a single 1 MB scan page.
- **Decimal serialization**: DynamoDB returns numeric values as `decimal.Decimal`; all responses pass through `DecimalEncoder` to produce standard JSON integers/floats.
- **Binary response from Lambda**: `view_image.handler` returns `{"body": <b64>, "isBase64Encoded": true, "headers": {"Content-Type": "image/png", ...}}`. API Gateway needs `BinaryMediaTypes: ["image/*"]` (set in `template.yaml`) to detect this and write raw bytes on the wire. The local HTTP shim (`scripts/local_server.py`) mirrors the same convention so the dev path matches prod.
