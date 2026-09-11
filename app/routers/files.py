import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.database import get_db
from app.config.internal import verify_internal_service_key
from app.config.minio import get_storage_service
from app.models.file import UploadStatus
from app.schemas.entity_types import EntityType
from app.schemas.files import (
    BulkDownloadUrlRequest,
    FileDownloadUrl,
    FileListResponse,
    FileRead,
    FileUploadRequest,
    UploadUrlResponse,
)
from app.services.file_service import FileService
from app.services.minio_service import MinioStorageService

router = APIRouter(
    prefix="/api/files",
    tags=["Files"],
    dependencies=[Depends(verify_internal_service_key)],
)


@router.get("", response_model=FileListResponse, status_code=status.HTTP_200_OK)
async def list_files(
    entity_type: EntityType = Query(
        ...,
        description="Filter by owner entity type (e.g., 'ticket', 'comment')",
    ),
    entity_id: uuid.UUID = Query(
        ...,
        description="Filter by owner entity UUID",
    ),
    uploader_id: Optional[uuid.UUID] = Query(
        default=None,
        description="Filter by the user who uploaded the file",
    ),
    status: Optional[UploadStatus] = Query(
        default=UploadStatus.COMPLETED,
        description="Filter by upload status (defaults to completed)",
    ),
    limit: int = Query(
        default=20,
        ge=1,
        le=100,
        description="Maximum number of items to return (1-100)",
    ),
    offset: int = Query(
        default=0,
        ge=0,
        description="Number of items to skip for pagination",
    ),
    db: AsyncSession = Depends(get_db),
    storage: MinioStorageService = Depends(get_storage_service),
):
    """Retrieve all file records filtered by entity, status, and uploader."""
    file_service = FileService(db, storage)
    return await file_service.list_filtered_files(
        entity_type=entity_type,
        entity_id=entity_id,
        uploader_id=uploader_id,
        status=status,
        limit=limit,
        offset=offset,
    )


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
    "/download-urls",
    response_model=List[FileDownloadUrl],
    status_code=status.HTTP_200_OK,
)
async def get_bulk_download_urls(
    payload: BulkDownloadUrlRequest,
    db: AsyncSession = Depends(get_db),
    storage: MinioStorageService = Depends(get_storage_service),
):
    """
    Generate presigned URLs for multiple files in a single call.
    """
    file_service = FileService(db, storage)
    return await file_service.get_bulk_download_urls(payload=payload)


@router.post(
    "/{file_id}/confirm", response_model=FileRead, status_code=status.HTTP_200_OK
)
async def confirm_file_upload(
    file_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    storage: MinioStorageService = Depends(get_storage_service),
):
    """Confirm direct client upload completion, run size and MIME checks"""
    file_service = FileService(db, storage)
    return await file_service.confirm_file_upload(file_id=file_id)


@router.get("/{file_id}", response_model=FileRead, status_code=status.HTTP_200_OK)
async def get_file_data(
    file_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    storage: MinioStorageService = Depends(get_storage_service),
):
    """Retrieve database metadata for a file record."""
    file_service = FileService(db, storage)
    return await file_service.get_file_data(file_id=file_id)


@router.delete(
    "/{file_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response
)
async def delete_file(
    file_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    storage: MinioStorageService = Depends(get_storage_service),
):
    """Delete a file from storage first, then remove its database metadata."""
    file_service = FileService(db, storage)
    await file_service.delete_file(file_id=file_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{file_id}/download",
    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    response_class=RedirectResponse,
)
async def download_file(
    file_id: uuid.UUID,
    inline: bool = Query(
        default=False,
        description="If true, attempts inline display (only permitted for safe types like images/PDF). Defaults to false.",
    ),
    db: AsyncSession = Depends(get_db),
    storage: MinioStorageService = Depends(get_storage_service),
):
    """Redirect client to a presigned GET URL to view or download the file."""
    file_service = FileService(db, storage)
    download_url = await file_service.get_download_url(file_id=file_id, inline=inline)
    return RedirectResponse(
        url=download_url,
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    )
