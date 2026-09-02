import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import settings
from app.repositories.file_repository import FileRepository
from app.schemas.files import FileUploadRequest, UploadUrlResponse
from app.services.filename_utils import generate_object_key
from app.services.minio_service import MinioStorageService


class FileService:
    def __init__(self, db: AsyncSession, storage: MinioStorageService):
        self.db = db
        self.storage = storage
        self.repo = FileRepository(db=db)

    async def create_upload_url(self, payload: FileUploadRequest) -> UploadUrlResponse:
        """
        Validates declared file size, constructs object key, persists the initial record
        and generates a presigned S3 PUT URL expiring in 15 min.
        """
        if payload.declared_size_bytes > settings.MAX_FILE_SIZE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"File size exceeds maximum allowed limit of {settings.MAX_FILE_SIZE_BYTES} MB.",
            )
        
        file_id = uuid.uuid4()
        object_key = generate_object_key(
            entity_type=payload.entity_type,
            entity_id=str(payload.entity_id),
            original_filename=payload.original_filename,
            file_id=file_id,
        )

        await self.repo.create(
            file_id=file_id,
            bucket_name=settings.MINIO_BUCKET_NAME,
            object_key=object_key,
            data=payload.model_dump(),
        )

        upload_url = self.storage.generate_presigned_put_url(
            bucket=settings.MINIO_BUCKET_NAME,
            object_key=object_key,
            expires_seconds=settings.PRESIGNED_EXPIRY_SECONDS,
        )

        expires_at = datetime.now(timezone.utc) + timedelta(
            seconds=settings.PRESIGNED_EXPIRY_SECONDS
        )

        return UploadUrlResponse(
            file_id=file_id,
            upload_url=upload_url,
            expires_at=expires_at,
        )
