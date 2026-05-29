"""End-to-end smoke test for image-service against LocalStack.

Invokes each Lambda handler directly with API-Gateway-shaped events,
then verifies S3 + DynamoDB state via the presigned download URL.

Requires: USE_LOCALSTACK=true, and the bucket/table already created.
"""
import base64
import io
import json
import os
import struct
import sys
import urllib.request
import zlib

# Make src/ importable when running from the repo root.
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from handlers import upload, list_images, get_image, delete_image  # noqa: E402


def make_png(width=2, height=2, color=(255, 0, 0, 255)) -> bytes:
    """Build a tiny valid PNG by hand — avoids a Pillow dep."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)  # 8-bit RGBA
    raw = b""
    for _ in range(height):
        raw += b"\x00" + bytes(color) * width  # filter byte + RGBA pixels
    idat = zlib.compress(raw)
    return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def invoke(label, handler, event):
    print(f"\n=== {label} ===")
    resp = handler(event, None)
    body = json.loads(resp["body"])
    print(f"  status: {resp['statusCode']}")
    print(f"  body  : {json.dumps(body, indent=2)[:600]}")
    return resp["statusCode"], body


def main():
    assert os.environ.get("USE_LOCALSTACK") == "true", "set USE_LOCALSTACK=true"
    png = make_png()
    png_b64 = base64.b64encode(png).decode()
    print(f"Generated PNG: {len(png)} bytes")

    # 1. UPLOAD
    status, body = invoke(
        "POST /images (upload)",
        upload.handler,
        {"body": json.dumps({
            "filename": "smoke.png",
            "image": png_b64,
            "tags": ["smoke", "test"],
            "description": "LocalStack smoke test",
            "uploader": "smoke@example.com",
        })},
    )
    assert status == 201, f"upload failed: {body}"
    image_id = body["image_id"]
    assert body["metadata"]["content_type"] == "image/png"
    assert body["metadata"]["size_bytes"] == len(png)

    # 2. UPLOAD a second (different tag) to exercise filtering
    other = make_png(color=(0, 255, 0, 255))
    invoke("POST /images (second upload)", upload.handler, {"body": json.dumps({
        "filename": "other.png",
        "image": base64.b64encode(other).decode(),
        "tags": ["other"],
        "uploader": "smoke@example.com",
    })})

    # 3. LIST all
    status, body = invoke("GET /images (list all)", list_images.handler, {})
    assert status == 200
    assert body["count"] >= 2, f"expected >=2 images, got {body['count']}"

    # 4. LIST filtered by tag
    status, body = invoke(
        "GET /images?tag=smoke",
        list_images.handler,
        {"queryStringParameters": {"tag": "smoke"}},
    )
    assert status == 200
    assert any(img["image_id"] == image_id for img in body["images"])

    # 5. GET single + verify presigned URL actually downloads the right bytes
    status, body = invoke(
        f"GET /images/{image_id}",
        get_image.handler,
        {"pathParameters": {"image_id": image_id}},
    )
    assert status == 200
    presigned = body["download_url"]
    # LocalStack returns localhost.localstack.cloud — rewrite to localhost for
    # this local script.
    presigned = presigned.replace("localhost.localstack.cloud", "localhost")
    with urllib.request.urlopen(presigned) as r:
        fetched = r.read()
    print(f"  presigned download: {len(fetched)} bytes, matches upload: {fetched == png}")
    assert fetched == png, "downloaded bytes do not match uploaded bytes"

    # 6. DELETE
    status, body = invoke(
        f"DELETE /images/{image_id}",
        delete_image.handler,
        {"pathParameters": {"image_id": image_id}},
    )
    assert status == 200

    # 7. GET after delete -> 404
    status, body = invoke(
        f"GET /images/{image_id} (after delete)",
        get_image.handler,
        {"pathParameters": {"image_id": image_id}},
    )
    assert status == 404

    print("\nALL SMOKE CHECKS PASSED")


if __name__ == "__main__":
    main()
