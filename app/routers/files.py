from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.database import get_db
from app.config.minio import get_storage_service
from app.schemas.files import FileUploadRequest, UploadUrlResponse
from app.services.file_service import FileService
from app.services.minio_service import MinioStorageService

router = APIRouter(prefix="/api/files", tags=["Files"])


@router.post(
    "/upload-url", response_model=UploadUrlResponse, status_code=status.HTTP_201_CREATED
)
async def create_upload_url(
    payload: FileUploadRequest,
    db: AsyncSession = Depends(get_db),
    storage: MinioStorageService = Depends(get_storage_service),
):
    """
    Validates request payload and size constraints, initializes a pending
    file record in the database and returns a time-limited presigned PUT URL
    allowing the client to upload file bytes directly to MinIO.
    """
    file_service = FileService(db, storage)
    return await file_service.create_upload_url(payload=payload)
