import uuid
from typing import Any, Dict, Optional

from sqlalchemy import select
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
