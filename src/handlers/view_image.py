"""GET /images/{image_id}/view — stream image bytes directly.

Returns the image binary (not JSON) with the original Content-Type, so it
renders inline in a browser. Pass ?download=1 to force a download dialog.
"""
import base64
import logging

from utils.aws_clients import S3_BUCKET, DYNAMODB_TABLE, get_s3_client, get_dynamodb_resource
from utils.json_encoder import dumps as json_dumps

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def _json(status: int, body: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json_dumps(body),
    }


def handler(event, context):
    path_params = event.get("pathParameters") or {}
    image_id = path_params.get("image_id")
    if not image_id:
        return _json(400, {"error": "Missing path parameter: image_id"})

    qs = event.get("queryStringParameters") or {}
    force_download = str(qs.get("download", "")).lower() in ("1", "true", "yes")

    table = get_dynamodb_resource().Table(DYNAMODB_TABLE)
    try:
        result = table.get_item(Key={"image_id": image_id})
    except Exception as exc:
        logger.error("DynamoDB get_item failed: %s", exc)
        return _json(500, {"error": "Failed to retrieve image metadata"})

    item = result.get("Item")
    if not item:
        return _json(404, {"error": f"Image '{image_id}' not found"})

    s3 = get_s3_client()
    try:
        obj = s3.get_object(Bucket=S3_BUCKET, Key=item["s3_key"])
        body = obj["Body"].read()
    except Exception as exc:
        logger.error("S3 get_object failed: %s", exc)
        return _json(500, {"error": "Failed to fetch image bytes"})

    headers = {
        "Content-Type": item.get("content_type", "application/octet-stream"),
        "Content-Length": str(len(body)),
        "Cache-Control": "private, max-age=3600",
    }
    disposition = "attachment" if force_download else "inline"
    headers["Content-Disposition"] = f'{disposition}; filename="{item.get("filename", image_id)}"'

    return {
        "statusCode": 200,
        "headers": headers,
        "body": base64.b64encode(body).decode(),
        "isBase64Encoded": True,
    }
