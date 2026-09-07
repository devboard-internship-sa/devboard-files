import hashlib
import secrets

from fastapi import Header, HTTPException, status

from app.config.settings import settings


async def verify_internal_service_key(
    x_internal_service_key: str = Header(..., alias="X-Internal-Service-Key"),
):
    """FastAPI dependency to verify internal microservice requests."""
    provided_hash = hashlib.sha256(x_internal_service_key.encode("utf-8")).digest()
    expected_hash = hashlib.sha256(
        settings.INTERNAL_SERVICE_SECRET.get_secret_value().encode("utf-8")
    ).digest()

    is_valid = secrets.compare_digest(provided_hash, expected_hash)
    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing internal service key",
        )
