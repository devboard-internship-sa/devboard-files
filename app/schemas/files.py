import os
import re
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config.settings import settings
from app.models import UploadStatus
from app.schemas.entity_types import EntityType
from app.schemas.mime_types import ALLOWED_MIME_TYPES

SAFE_FILENAME_REGEX = re.compile(r"^[a-zA-Z0-9._-]+$")


class FileUploadRequest(BaseModel):
    original_filename: str = Field(..., max_length=255)
    declared_content_type: str = Field(..., max_length=100)
    entity_type: EntityType = Field(..., max_length=50)
    entity_id: uuid.UUID
    uploader_id: uuid.UUID
    declared_size_bytes: int = Field(
        ...,
        gt=0,
        le=settings.MAX_FILE_SIZE_BYTES,
    )
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict, max_length=255)

    @field_validator("original_filename")
    @classmethod
    def sanitize_filename(cls, v: str) -> str:
        clean_name = os.path.basename(v.strip().replace("\\", "/"))

        if not clean_name or clean_name in (".", ".."):
            raise ValueError("Invalid original filename.")

        if not SAFE_FILENAME_REGEX.match(clean_name):
            raise ValueError(
                "Filename contains unsafe characters. "
                "Only letters, numbers, dots, hyphens, and underscores are allowed."
            )

        return clean_name

    @field_validator("declared_content_type")
    @classmethod
    def validate_declared_content_type(cls, v: str) -> str:
        clean_mime = v.split(";")[0].strip().lower()

        if clean_mime not in ALLOWED_MIME_TYPES:
            raise ValueError(
                f"Unsupported content type '{v}'. Allowed types are: {', '.join(sorted(ALLOWED_MIME_TYPES))}"
            )
        return clean_mime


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
    entity_type: EntityType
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
    file_ids: List[uuid.UUID] = Field(..., min_length=1, max_length=100)


class BulkDeleteByEntityRequest(BaseModel):
    entity_type: EntityType = Field(..., max_length=50)
    entity_ids: List[uuid.UUID] = Field(..., min_length=1, max_length=100)


class BulkDeleteResponse(BaseModel):
    successful_count: int
    failed_keys: List[str] = Field(default_factory=list)


class BulkDownloadUrlRequest(BaseModel):
    file_ids: List[uuid.UUID] = Field(..., min_length=1, max_length=100)
    inline: bool = Field(default=True)
