import base64
import json

import pytest

from conftest import JPEG_B64, JPEG_BYTES, make_upload_event, make_path_event


@pytest.fixture(autouse=True)
def setup(full_aws):
    pass


def call_upload(event):
    from handlers.upload import handler
    return handler(event, {})


def call_view(image_id: str, download: bool = False):
    from handlers.view_image import handler
    event = make_path_event(image_id)
    if download:
        event["queryStringParameters"] = {"download": "1"}
    return handler(event, {})


# ─── happy path ───────────────────────────────────────────────────────────────

def test_view_returns_200_with_image_bytes(full_aws):
    up = json.loads(call_upload(make_upload_event())["body"])
    resp = call_view(up["image_id"])

    assert resp["statusCode"] == 200
    assert resp["isBase64Encoded"] is True
    assert resp["headers"]["Content-Type"] == "image/jpeg"
    # Decoded body matches the original upload bytes
    decoded = base64.b64decode(resp["body"])
    assert decoded == JPEG_BYTES


def test_view_returns_inline_disposition_by_default(full_aws):
    up = json.loads(call_upload(make_upload_event())["body"])
    resp = call_view(up["image_id"])
    assert resp["headers"]["Content-Disposition"].startswith("inline;")
    assert 'filename="photo.jpg"' in resp["headers"]["Content-Disposition"]


def test_view_with_download_flag_returns_attachment(full_aws):
    up = json.loads(call_upload(make_upload_event())["body"])
    resp = call_view(up["image_id"], download=True)
    assert resp["headers"]["Content-Disposition"].startswith("attachment;")
    assert 'filename="photo.jpg"' in resp["headers"]["Content-Disposition"]


def test_view_content_length_matches_bytes(full_aws):
    up = json.loads(call_upload(make_upload_event())["body"])
    resp = call_view(up["image_id"])
    assert int(resp["headers"]["Content-Length"]) == len(JPEG_BYTES)


# ─── not found / bad input ────────────────────────────────────────────────────

def test_view_nonexistent_image_returns_404(full_aws):
    resp = call_view("00000000-0000-0000-0000-000000000000")
    assert resp["statusCode"] == 404
    assert "not found" in json.loads(resp["body"])["error"]


def test_view_missing_path_param_returns_400(full_aws):
    from handlers.view_image import handler
    resp = handler({"pathParameters": {}}, {})
    assert resp["statusCode"] == 400


def test_view_null_path_params_returns_400(full_aws):
    from handlers.view_image import handler
    resp = handler({"pathParameters": None}, {})
    assert resp["statusCode"] == 400
