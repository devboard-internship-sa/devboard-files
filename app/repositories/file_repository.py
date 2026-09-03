import uuid
from typing import Any, Dict, Optional

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import File, UploadStatus


class FileRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_id(self, file_id: uuid.UUID | str) -> Optional[File]:
        result = await self.db.execute(select(File).where(File.id == file_id))
        return result.scalar_one_or_none()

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
            update(File).where(File.id == file_id).values(status=UploadStatus.FAILED)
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
            .where(File.id == file_id)
            .values(
                status=UploadStatus.COMPLETED,
                file_size_bytes=file_size_bytes,
                detected_content_type=detected_content_type,
                checksum_sha256=checksum_sha256,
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
