import secrets

from fastapi import Header, HTTPException, status

from app.config.settings import settings


async def verify_internal_service_key(
    x_internal_service_key: str = Header(..., alias="X-Internal-Service-Key"),
):
    """FastAPI dependency to verify internal microservice requests."""
    is_valid = secrets.compare_digest(
        x_internal_service_key, settings.INTERNAL_SERVICE_SECRET.get_secret_value()
    )
    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing internal service key",
        )
