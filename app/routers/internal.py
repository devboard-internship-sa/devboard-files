from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.database import get_db
from app.config.internal import verify_internal_service_key
from app.config.minio import get_storage_service
from app.schemas.files import (
    BulkDeleteByEntityRequest,
    BulkDeleteByIdsRequest,
)
from app.services.file_service import FileService
from app.services.minio_service import MinioStorageService

router = APIRouter(
    prefix="/api/internal/files",
    tags=["Internal Files"],
    dependencies=[Depends(verify_internal_service_key)],
)


@router.post(
    "/bulk-delete", status_code=status.HTTP_204_NO_CONTENT, response_class=Response
)
async def bulk_delete_files(
    payload: BulkDeleteByIdsRequest,
    db: AsyncSession = Depends(get_db),
    storage: MinioStorageService = Depends(get_storage_service),
):
    """
    Accepts a list of file UUIDs, removes them from MinIO storage
    and removes successfully deleted records from the database.
    """
    file_service = FileService(db, storage)
    await file_service.bulk_delete_by_files_ids(payload)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/entity-cleanup", status_code=status.HTTP_204_NO_CONTENT, response_class=Response
)
async def bulk_delete_files_by_entity(
    payload: BulkDeleteByEntityRequest,
    db: AsyncSession = Depends(get_db),
    storage: MinioStorageService = Depends(get_storage_service),
):
    """
    Accepts an entity type and list of entity UUIDs, removes all associated
    files from MinIO storage and deletes records from the database.
    """
    file_service = FileService(db, storage)
    await file_service.bulk_delete_by_entity_ids(payload)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
