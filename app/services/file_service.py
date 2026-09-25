import asyncio
import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

import magic
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.logging import logger
from app.config.settings import settings
from app.models import UploadStatus
from app.repositories.file_repository import FileRepository
from app.schemas.entity_types import EntityType
from app.schemas.files import (
    BulkDeleteByEntityRequest,
    BulkDeleteByIdsRequest,
    BulkDeleteResponse,
    BulkDownloadUrlRequest,
    FileDownloadUrl,
    FileListResponse,
    FileRead,
    FileUploadRequest,
    UploadUrlResponse,
)
from app.services.filename_utils import generate_object_key
from app.services.minio_service import MinioStorageService

# OOXML formats (.docx/.xlsx/.pptx) are ZIP archives — python-magic sees them as application/zip.
_OOXML_MIMES = frozenset(
    {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }
)
_ZIP_MIMES = frozenset({"application/zip", "application/x-zip-compressed"})

# Legacy OLE2/CFB Office formats (.doc/.xls/.ppt).
_OLE2_DECLARED = frozenset(
    {
        "application/msword",
        "application/vnd.ms-excel",
        "application/vnd.ms-powerpoint",
    }
)
# libmagic may return one of these generic compound-file types instead of
# the specific Office subtype, depending on the libmagic version/database.
_OLE2_GENERIC = frozenset(
    {
        "application/vnd.ms-office",
        "application/x-ole-storage",
        "application/x-cfb",
        "application/CDFV2",
        "application/CDFV2-unknown",
        "application/CDFV2-corrupt",
        "application/octet-stream",
    }
)


class FileService:
    def __init__(self, db: AsyncSession, storage: MinioStorageService):
        self.db = db
        self.storage = storage
        self.repo = FileRepository(db=db)

    @staticmethod
    def _refine_mime(detected: str, declared: str) -> str:
        # OOXML (.docx/.xlsx/.pptx): ZIP container detected, OOXML type declared
        if detected in _ZIP_MIMES and declared in _OOXML_MIMES:
            return declared
        # Legacy Office (.doc/.xls/.ppt): OLE2/CFB container detected, specific Office type declared
        if detected in _OLE2_GENERIC and declared in _OLE2_DECLARED:
            return declared
        return detected

    def _process_stream_chunks(self, bucket: str, object_key: str) -> tuple[str, str]:
        """Streams MinIO object chunks in a single pass to compute SHA-256 and detect MIME"""
        hasher = hashlib.sha256()
        mime_detector = magic.Magic(mime=True)
        detected_mime = None

        header_buffer = bytearray()
        MAGIC_BUFFER_SIZE = 4 * 1024

        for chunk in self.storage.stream_object_chunks(bucket, object_key):
            hasher.update(chunk)
            if detected_mime is None:
                header_buffer.extend(chunk)
                if len(header_buffer) >= MAGIC_BUFFER_SIZE:
                    detected_mime = mime_detector.from_buffer(bytes(header_buffer))

        if detected_mime is None:
            if header_buffer:
                detected_mime = mime_detector.from_buffer(bytes(header_buffer))
            else:
                detected_mime = "application/x-empty"

        checksum_sha256 = hasher.hexdigest()
        return detected_mime, checksum_sha256

    async def create_upload_url(self, payload: FileUploadRequest) -> UploadUrlResponse:
        """
        Validates declared file size, constructs object key, persists the initial record
        and generates a presigned S3 PUT URL expiring in 15 min.
        """
        if payload.declared_size_bytes > settings.MAX_FILE_SIZE_BYTES:
            max_mb = round(settings.MAX_FILE_SIZE_BYTES / (1024 * 1024), 2)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"File size exceeds maximum allowed limit of {max_mb} MB.",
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

    async def confirm_file_upload(self, file_id: uuid.UUID) -> FileRead:
        """
        Validates the completed upload in storage, performs MIME detection,
        SHA-256 integrity checks and updates the file record to completed.
        """
        file = await self.repo.get_by_id(file_id)
        if not file:
            raise HTTPException(
                detail="File not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if file.status == UploadStatus.COMPLETED:
            raise HTTPException(
                detail="File has already been confirmed and completed.",
                status_code=status.HTTP_409_CONFLICT,
            )

        stat = await asyncio.to_thread(
            self.storage.stat_object,
            file.bucket_name,
            file.object_key,
        )
        if not stat:
            await self.repo.mark_failed(file_id)
            raise HTTPException(
                detail="Upload not found in storage. Client did not complete upload.",
                status_code=status.HTTP_409_CONFLICT,
            )

        if stat.size > settings.MAX_FILE_SIZE_BYTES:
            await asyncio.to_thread(
                self.storage.delete_object,
                file.bucket_name,
                file.object_key,
            )
            await self.repo.mark_failed(file_id)
            max_mb = round(settings.MAX_FILE_SIZE_BYTES / (1024 * 1024), 2)
            raise HTTPException(
                detail=f"Actual uploaded file size ({round(stat.size / (1024 * 1024), 2)} MB)"
                f" exceeds maximum allowed limit of {max_mb} MB.",
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            )

        try:
            detected_mime, checksum = await asyncio.to_thread(
                self._process_stream_chunks, file.bucket_name, file.object_key
            )
        except Exception as exc:
            await self.repo.mark_failed(file_id)
            raise HTTPException(
                detail=f"Failed to process object stream: {str(exc)}",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        detected_mime = self._refine_mime(detected_mime, file.declared_content_type)

        if detected_mime != file.declared_content_type:
            await asyncio.to_thread(
                self.storage.delete_object,
                file.bucket_name,
                file.object_key,
            )
            await self.repo.mark_failed(file_id)
            raise HTTPException(
                detail=f"MIME mismatch. Declared '{file.declared_content_type}', but detected '{detected_mime}'.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        existing = await self.repo.find_completed_by_checksum(checksum, file_id)
        if existing:
            logger.info(
                f"Duplicate content detected: file {file_id} matches checksum of {existing.id}"
            )

        updated_file = await self.repo.complete_upload(
            file_id=file_id,
            file_size_bytes=stat.size,
            detected_content_type=detected_mime,
            checksum_sha256=checksum,
        )

        return updated_file

    async def get_file_data(self, file_id: uuid.UUID) -> FileRead:
        """Fetch metadata for a file record by its ID."""
        file = await self.repo.get_by_id(file_id)
        if not file:
            raise HTTPException(
                detail="File not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        return file

    async def get_download_url(self, file_id: uuid.UUID, inline: bool = False) -> str:
        """Validate completed status and generate a presigned download GET URL."""
        file = await self.repo.get_by_id(file_id)
        if not file or file.status != UploadStatus.COMPLETED:
            raise HTTPException(
                detail="File not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        return self.storage.generate_presigned_get_url(
            bucket=file.bucket_name,
            object_key=file.object_key,
            expires_seconds=settings.PRESIGNED_EXPIRY_SECONDS,
            filename=file.original_filename,
            content_type=file.detected_content_type,
            inline=inline,
        )

    async def get_bulk_download_urls(
        self, payload: BulkDownloadUrlRequest
    ) -> List[FileDownloadUrl]:
        """
        Fetches completed files and generates presigned URLs in a single loop.
        Skips missing or non-completed files and logs the number of missing files.
        """
        files = await self.repo.get_completed_by_ids(payload.file_ids)

        files_count = len(set(payload.file_ids))
        missing_count = files_count - len(files)
        if missing_count > 0:
            logger.warning(
                f"Bulk download: {missing_count} of {files_count} requested file(s) "
                "were skipped (not found or not in completed status)."
            )

        expires_at = datetime.now(timezone.utc) + timedelta(
            seconds=settings.PRESIGNED_EXPIRY_SECONDS
        )

        response_items = []

        for file in files:
            download_url = self.storage.generate_presigned_get_url(
                bucket=file.bucket_name,
                object_key=file.object_key,
                expires_seconds=settings.PRESIGNED_EXPIRY_SECONDS,
                filename=file.original_filename,
                content_type=file.detected_content_type,
                inline=payload.inline,
            )
            response_items.append(
                FileDownloadUrl(
                    file_id=file.id, download_url=download_url, expires_at=expires_at
                )
            )

        return response_items

    async def delete_file(self, file_id: uuid.UUID) -> None:
        """Look up file recors, delete the object from MinIO storage first, then
        remove the database row"""
        file = await self.repo.get_by_id(file_id)
        if not file:
            raise HTTPException(
                detail="File not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if file.status == UploadStatus.COMPLETED or file.object_key:
            deleted = await asyncio.to_thread(
                self.storage.delete_object, file.bucket_name, file.object_key
            )

            if not deleted:
                logger.warning(
                    f"Failed to delete MinIO object '{file.object_key}' in bucket '{file.bucket_name}' "
                    f"for file_id '{file_id}'. Aborting DB deletion to prevent orphaned objects."
                )
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to delete file from object storage. Please try again later.",
                )

        await self.repo.delete_file(file_id)

    async def list_filtered_files(
        self,
        entity_type: EntityType,
        entity_id: uuid.UUID,
        uploader_id: Optional[uuid.UUID] = None,
        status: Optional[UploadStatus] = UploadStatus.COMPLETED,
        limit: int = 20,
        offset: int = 0,
    ) -> FileListResponse:
        """Fetch all files matching filters with total count."""
        items, total_count = await self.repo.list_filtered_files(
            entity_type=entity_type,
            entity_id=entity_id,
            uploader_id=uploader_id,
            status=status,
            limit=limit,
            offset=offset,
        )

        return FileListResponse(
            items=[FileRead.model_validate(item) for item in items],
            total_count=total_count,
            limit=limit,
            offset=offset,
        )

    async def bulk_delete_by_files_ids(
        self, payload: BulkDeleteByIdsRequest
    ) -> BulkDeleteResponse:
        """
        Bulk remove objects from MinIO first, then remove successful items from DB.
        Keys that fail MinIO deletion are skipped in the DB delete to allow retries.
        """
        object_keys = await self.repo.get_object_keys_by_file_ids(payload.file_ids)
        if not object_keys:
            raise HTTPException(
                detail="No files found matching the provided IDs.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        failed_keys = await asyncio.to_thread(
            self.storage.bulk_delete_objects, settings.MINIO_BUCKET_NAME, object_keys
        )

        successful_keys = list(set(object_keys) - set(failed_keys))

        if failed_keys:
            logger.warning(
                f"Bulk delete encountered errors for {len(failed_keys)}/{len(object_keys)} objects."
            )

        if not successful_keys:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to delete files from object storage. Database records retained.",
            )

        await self.repo.bulk_delete_by_object_keys(successful_keys)

        return BulkDeleteResponse(
            successful_count=len(successful_keys),
            failed_keys=failed_keys,
        )

    async def bulk_delete_by_entity_ids(
        self, payload: BulkDeleteByEntityRequest
    ) -> BulkDeleteResponse:
        """
        Bulk remove objects belonging to entities from MinIO first,
        then remove successful items from the database.
        """
        object_keys = await self.repo.get_object_keys_by_entity_ids(
            entity_type=payload.entity_type, entity_ids=payload.entity_ids
        )
        if not object_keys:
            return BulkDeleteResponse(successful_count=0, failed_keys=[])

        failed_keys = await asyncio.to_thread(
            self.storage.bulk_delete_objects, settings.MINIO_BUCKET_NAME, object_keys
        )

        successful_keys = list(set(object_keys) - set(failed_keys))

        if failed_keys:
            logger.warning(
                f"Bulk cleanup encountered errors for {len(failed_keys)}/{len(object_keys)} objects."
            )

        if not successful_keys:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to delete files from object storage. Database records retained.",
            )

        await self.repo.bulk_delete_by_object_keys(successful_keys)

        return BulkDeleteResponse(
            successful_count=len(successful_keys),
            failed_keys=failed_keys,
        )
