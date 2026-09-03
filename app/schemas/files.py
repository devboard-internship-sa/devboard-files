import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config.settings import settings
from app.models import UploadStatus


class FileUploadRequest(BaseModel):
    original_filename: str = Field(..., max_length=255)
    declared_content_type: str = Field(..., max_length=100)
    entity_type: str = Field(..., max_length=50)
    entity_id: uuid.UUID
    uploader_id: uuid.UUID
    declared_size_bytes: int = Field(
        ...,
        gt=0,
        le=settings.MAX_FILE_SIZE_BYTES,
        description="Declared file size in bytes (maximum 5MB allowed)",
    )
    metadata: Optional[Dict[str, Any]] = Field(
        default_factory=dict,
    )

    @field_validator("original_filename")
    @classmethod
    def sanitize_filename(cls, v: str) -> str:
        clean_name = v.strip().replace("\\", "/").split("/")[-1]
        if not clean_name:
            raise ValueError("Invalid original filename.")
        return clean_name


class UploadUrlResponse(BaseModel):
    file_id: uuid.UUID
    upload_url: str
    expires_at: datetime


class FileDownloadUrl(BaseModel):
    file_id: uuid.UUID
    download_url: str
    expires_at: datetime


class FileRead(BaseModel):
    id: uuid.UUID
    original_filename: str
    detected_content_type: Optional[str] = None
    file_size_bytes: Optional[int] = None
    status: UploadStatus
    entity_type: str
    entity_id: uuid.UUID
    uploader_id: uuid.UUID
    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        validation_alias="metadata_",
    )
    created_at: datetime

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class FileListResponse(BaseModel):
    items: List[FileRead]
    total_count: int
    limit: int
    offset: int


class BulkDeleteByIdsRequest(BaseModel):
    file_ids: List[uuid.UUID]


class BulkDeleteByEntityRequest(BaseModel):
    entity_type: str = Field(..., max_length=50)
    entity_ids: List[uuid.UUID]


class BulkDownloadUrlRequest(BaseModel):
    file_ids: List[uuid.UUID] = Field(..., min_length=1, max_length=100)
    inline: bool = Field(default=True)
