# NOTE: no `from __future__ import annotations` here — slowapi's @limiter.limit
# needs real annotations on the endpoint.
"""Upload permissions for the browser: it gets a short-lived, single-file S3
form from here and sends the file straight to the media bucket."""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app.limiter import limiter
from app.shared import storage
from app.users.utils import JWTBearer

media_router = APIRouter(prefix="/api/media", tags=["Media"])

IMAGE_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/webp", "image/gif"}
VIDEO_TYPES = {"video/mp4", "video/webm", "video/quicktime"}
MB = 1024 * 1024

Kind = Literal["product-image", "product-color", "product-video", "reel-cover", "reel-video",
               "story", "store"]


class UploadRequest(BaseModel):
    kind: Kind
    filename: str = ""
    content_type: str
    product: Optional[str] = None   # product name -> products/<product-slug>/
    label: Optional[str] = None     # colour name, customer name, reel title...


def _plan(kind: str, product: str, label: str, filename: str):
    """-> (folder, readable name, is_video)"""
    p = storage.slugify(product or "") or "unsorted"
    lab = storage.slugify(label or "", 40)
    if kind == "product-image":
        return f"products/{p}", p, False
    if kind == "product-color":
        return f"products/{p}", f"{p}-{lab}" if lab else p, False
    if kind == "product-video":
        return f"products/{p}", f"{p}-video", True
    if kind == "reel-cover":
        return "reels", f"{lab}-cover" if lab else "reel-cover", False
    if kind == "reel-video":
        return "reels", lab or "reel", True
    if kind == "store":
        return "store", lab or "store", False
    return "stories", lab or "story", None   # story: photo or video


def _check_type(ctype: str, is_video):
    ctype = (ctype or "").lower()
    if is_video is True and ctype not in VIDEO_TYPES:
        raise HTTPException(status_code=400, detail="Please upload an MP4, WebM or MOV video")
    if is_video is False and ctype not in IMAGE_TYPES:
        raise HTTPException(status_code=400, detail="Please upload a PNG, JPG, WebP or GIF image")
    if is_video is None and ctype not in IMAGE_TYPES | VIDEO_TYPES:
        raise HTTPException(status_code=400, detail="Please upload a photo or a video")
    return ctype in VIDEO_TYPES


@media_router.post("/upload-url")
def admin_upload_url(body: UploadRequest, user=Depends(JWTBearer())):
    if not user or user.get("role") != 1:
        raise HTTPException(status_code=401, detail="Unauthorised")
    folder, name, is_video = _plan(body.kind, body.product, body.label, body.filename)
    video = _check_type(body.content_type, is_video)
    return storage.presign_upload(folder, body.filename, body.content_type,
                                  max_bytes=(200 if video else 15) * MB, name=name)


class StoryUploadRequest(BaseModel):
    filename: str = ""
    content_type: str
    name: Optional[str] = None      # customer's name, for a readable file name


@media_router.post("/story-upload-url")
@limiter.limit("20/hour")
def story_upload_url(request: Request, body: StoryUploadRequest):
    """Customers sharing a story (no login needed). Stories stay hidden until an admin approves them."""
    video = _check_type(body.content_type, None)
    return storage.presign_upload("stories/submitted", body.filename, body.content_type,
                                  max_bytes=(50 if video else 15) * MB, name=body.name or "story")
