"""Media storage on AWS: S3 bucket `littleloot-media`, served by CloudFront at
settings.media_base_url (resized copies at <base>/w/<width>/<key>).

File names: <folder>/<readable-name>-<6 hex>.<ext>, e.g.
products/cat-lunch-box/cat-lunch-box-teal-3f9a1c.png. The random tail keeps
every upload unique, so a cached copy can never show an old photo.
"""
import logging
import re
import secrets

import boto3
from botocore.config import Config

from app.settings import settings

logger = logging.getLogger(__name__)

_s3 = boto3.client(
    "s3",
    region_name=settings.media_region,
    endpoint_url=f"https://s3.{settings.media_region}.amazonaws.com",
    config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"},
                  retries={"max_attempts": 5, "mode": "standard"}),
)

CACHE_CONTROL = "public, max-age=31536000, immutable"

EXT_TYPES = {
    "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp",
    "gif": "image/gif", "mp4": "video/mp4", "webm": "video/webm", "mov": "video/quicktime",
    "pdf": "application/pdf",
}
TYPE_EXTS = {
    "image/png": "png", "image/jpeg": "jpg", "image/jpg": "jpg", "image/webp": "webp", "image/gif": "gif",
    "video/mp4": "mp4", "video/webm": "webm", "video/quicktime": "mov", "application/pdf": "pdf",
}


def slugify(text: str, maxlen: int = 60) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:maxlen].rstrip("-")


def _ext(filename: str, content_type: str) -> str:
    ext = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
    if ext == "jpeg":
        ext = "jpg"
    if ext in EXT_TYPES:
        return ext
    return TYPE_EXTS.get((content_type or "").lower(), "bin")


def make_key(folder: str, filename: str = "", content_type: str = "", name: str = "") -> str:
    """folder like 'products/cat-lunch-box'; name is the readable part (falls back to the file name)."""
    ext = _ext(filename, content_type)
    base = slugify(name) or slugify((filename or "").rsplit(".", 1)[0]) or "file"
    folder = "/".join(p for p in (slugify(x, 80) for x in folder.split("/")) if p)
    return f"{folder}/{base}-{secrets.token_hex(3)}.{ext}"


def public_url(key: str) -> str:
    return f"{settings.media_base_url.rstrip('/')}/{key}"


def put_bytes(data: bytes, folder: str, filename: str = "", content_type: str = "", name: str = "") -> dict:
    """Upload bytes; returns {"url", "public_id"} (public_id = the S3 key)."""
    key = make_key(folder, filename, content_type, name)
    ctype = EXT_TYPES.get(key.rsplit(".", 1)[-1], content_type or "application/octet-stream")
    _s3.put_object(Bucket=settings.media_bucket, Key=key, Body=data,
                   ContentType=ctype, CacheControl=CACHE_CONTROL)
    logger.info("Media uploaded: %s (%d bytes)", key, len(data))
    return {"url": public_url(key), "public_id": key}


def presign_upload(folder: str, filename: str, content_type: str, max_bytes: int, name: str = "") -> dict:
    """Short-lived form the browser POSTs the file to (straight to S3).
    The policy pins the exact key, content type and size limit."""
    key = make_key(folder, filename, content_type, name)
    ctype = EXT_TYPES.get(key.rsplit(".", 1)[-1], content_type)
    post = _s3.generate_presigned_post(
        Bucket=settings.media_bucket,
        Key=key,
        Fields={"Content-Type": ctype, "Cache-Control": CACHE_CONTROL},
        Conditions=[
            {"Content-Type": ctype},
            {"Cache-Control": CACHE_CONTROL},
            ["content-length-range", 1, max_bytes],
        ],
        ExpiresIn=900,
    )
    return {"upload_url": post["url"], "fields": post["fields"], "key": key, "url": public_url(key)}
