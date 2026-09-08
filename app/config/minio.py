from functools import lru_cache

from minio import Minio

from app.config.settings import settings
from app.services.minio_service import MinioStorageService


@lru_cache
def get_storage_service() -> MinioStorageService:
    internal_client = Minio(
        endpoint=settings.MINIO_ENDPOINT,
        access_key=settings.MINIO_ACCESS_KEY.get_secret_value(),
        secret_key=settings.MINIO_SECRET_KEY.get_secret_value(),
        secure=settings.MINIO_SECURE,
        region="us-east-1",
    )

    # Public signer client for generating valid presigned URLs for localhost/clients
    signer_client = Minio(
        endpoint=settings.MINIO_PUBLIC_ENDPOINT,
        access_key=settings.MINIO_ACCESS_KEY.get_secret_value(),
        secret_key=settings.MINIO_SECRET_KEY.get_secret_value(),
        secure=settings.MINIO_SECURE,
        region="us-east-1",
    )

    return MinioStorageService(client=internal_client, signer_client=signer_client)
