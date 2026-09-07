import uuid
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import File, UploadStatus


class FileRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_id(self, file_id: uuid.UUID | str) -> Optional[File]:
        result = await self.db.execute(select(File).where(File.id == file_id))
        return result.scalar_one_or_none()

    async def get_completed_by_ids(self, file_ids: List[uuid.UUID]) -> List[File]:
        """Fetch all completed files for a given list of UUIDs."""
        result = await self.db.execute(
            select(File).where(
                File.id.in_(file_ids),
                File.status == UploadStatus.COMPLETED,
            )
        )
        return list(result.scalars().all())

    async def create(
        self,
        file_id: uuid.UUID,
        bucket_name: str,
        object_key: str,
        data: Dict[str, Any],
    ) -> File:
        payload_data = data.copy()
        payload_data.pop("declared_size_bytes", None)

        if "metadata" in payload_data:
            payload_data["metadata_"] = payload_data.pop("metadata") or {}

        file = File(
            id=file_id,
            bucket_name=bucket_name,
            object_key=object_key,
            status=UploadStatus.PENDING,
            **payload_data,
        )
        self.db.add(file)
        await self.db.commit()
        await self.db.refresh(file)
        return file

    async def mark_failed(self, file_id: uuid.UUID) -> None:
        await self.db.execute(
            update(File)
            .where(File.id == file_id)
            .values(status=UploadStatus.FAILED, updated_at=func.now())
        )
        await self.db.commit()

    async def complete_upload(
        self,
        file_id: uuid.UUID,
        file_size_bytes: int,
        detected_content_type: str,
        checksum_sha256: str,
    ) -> Optional[File]:
        await self.db.execute(
            update(File)
            .where(File.id == file_id, File.status == UploadStatus.PENDING)
            .values(
                status=UploadStatus.COMPLETED,
                file_size_bytes=file_size_bytes,
                detected_content_type=detected_content_type,
                checksum_sha256=checksum_sha256,
                updated_at=func.now(),
            )
        )

        await self.db.commit()
        return await self.get_by_id(file_id)

    async def find_completed_by_checksum(
        self, checksum: str, exclude_file_id: uuid.UUID | str
    ) -> File:
        result = await self.db.execute(
            select(File).where(
                File.id != exclude_file_id,
                File.checksum_sha256 == checksum,
                File.status == UploadStatus.COMPLETED,
            )
        )
        return result.scalars().first()

    async def delete_file(self, file_id: uuid.UUID) -> bool:
        result = await self.db.execute(delete(File).where(File.id == file_id))
        await self.db.commit()
        return result.rowcount > 0

    async def get_object_keys_by_file_ids(self, file_ids: List[uuid.UUID]) -> List[str]:
        """Fetch distinct object keys for the given file_ids."""
        result = await self.db.execute(
            select(File.object_key).where(File.id.in_(file_ids)).distinct()
        )
        return list(result.scalars().all())

    async def get_object_keys_by_entity_ids(
        self, entity_type: str, entity_ids: List[uuid.UUID]
    ) -> List[str]:
        """Fetch distinct object keys for the given entity_type and entity_ids."""
        result = await self.db.execute(
            select(File.object_key)
            .where(File.entity_type == entity_type, File.entity_id.in_(entity_ids))
            .distinct()
        )
        return list(result.scalars().all())

    async def bulk_delete_by_object_keys(self, object_keys: List[str]) -> int:
        """Delete file records matching the provided object keys."""
        if not object_keys:
            return 0

        result = await self.db.execute(
            delete(File).where(File.object_key.in_(object_keys))
        )
        await self.db.commit()
        return result.rowcount

    async def list_filtered_files(
        self,
        entity_type: str,
        entity_id: uuid.UUID,
        uploader_id: Optional[uuid.UUID] = None,
        status: Optional[UploadStatus] = UploadStatus.COMPLETED,
        limit: int = 20,
        offset: int = 0,
    ) -> Tuple[List[File], int]:
        """
        Builds filtered query using indices (entity_type, entity_id, uploader_id, status)
        and returns both the page items and the total matching count.
        """
        filters = [
            File.entity_type == entity_type,
            File.entity_id == entity_id,
        ]

        if status is not None:
            filters.append(File.status == status)

        if uploader_id is not None:
            filters.append(File.uploader_id == uploader_id)

        count_query = select(func.count()).select_from(File).where(*filters)
        total_count = await self.db.execute(count_query)

        items_query = (
            select(File)
            .where(*filters)
            .order_by(File.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        items = await self.db.execute(items_query)

        return list(items.scalars().all()), total_count.scalar_one()
