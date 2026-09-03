import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.database import get_db
from app.config.minio import get_storage_service
from app.schemas.files import FileRead, FileUploadRequest, UploadUrlResponse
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
    """Validate upload request, create pending file entry and return presigned PUT URL."""
    file_service = FileService(db, storage)
    return await file_service.create_upload_url(payload=payload)


@router.post(
    "/{file_id}/confirm", response_model=FileRead, status_code=status.HTTP_200_OK
)
async def confirm_file_upload(
    file_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    storage: MinioStorageService = Depends(get_storage_service),
):
    """Confirm direct client upload completion and run security scans"""
    file_service = FileService(db, storage)
    return await file_service.confirm_file_upload(file_id=file_id)
