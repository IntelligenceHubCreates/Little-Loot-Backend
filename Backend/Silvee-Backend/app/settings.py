from typing import Literal, Optional
from pydantic import field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    postgres_server: str
    postgres_port: int
    postgres_user: str
    postgres_password: str
    postgres_db: str
    # Cloudinary is no longer used for new uploads (media moved to AWS S3 + CloudFront);
    # kept optional so old env values don't break start-up.
    cloudinary_api_secret: str = ""
    cloudinary_api_key: str = ""
    cloudinary_cloud_name: str = ""
    # Media storage (app/shared/storage.py)
    media_bucket: str = "littleloot-media"
    media_region: str = "ap-south-1"
    media_base_url: str = "https://media.littlelootgifts.com"
    secret_key: str
    algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    # Matches the website session (NextAuth maxAge 30 days). Was 24h, which left users
    # "logged in" on the site with a dead backend token (401 on every action).
    access_token_expire_minutes: int = 43200  # 30 days

    @field_validator("secret_key")
    @classmethod
    def secret_key_must_be_strong(cls, v: str) -> str:
        if len(v) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters")
        return v

    # RazorPay Configuration
    razorpay_key_id: str
    razorpay_key_secret: str
    razorpay_webhook_secret: str

    # Email (Resend) — required for forgot-password emails
    resend_api_key: Optional[str] = None
    resend_from_email: str = "orders@littlelootgifts.com"   # must be on the Resend-verified domain
    # Customer-facing inbox: shown in email footers and used as Reply-To
    support_email: str = "little.loot0914@gmail.com"

    # Where reverse pickups (damage reports) are delivered — the store address.
    # Override with RETURN_WAREHOUSE_* env vars if it changes.
    return_warehouse_name: str    = "Little Loot"
    return_warehouse_phone: str   = "9346952257"
    return_warehouse_line1: str   = "Door No. 77-5-324, Ground Floor, Vanga Vari Street"
    return_warehouse_line2: str   = "Chowtra"
    return_warehouse_city: str    = "Guntur"
    return_warehouse_state: str   = "Andhra Pradesh"
    return_warehouse_pincode: str = "522003"
    frontend_url: str = "http://localhost:3000"

    class Config:
        env_file = ".env"


settings = Settings()
