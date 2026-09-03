import os
import re
import uuid
from datetime import datetime, timezone


def generate_object_key(
    entity_type: str, entity_id: str, original_filename: str, file_id: uuid.UUID
) -> str:
    """
    Builds a collision-safe path:
    {entity_type}/{entity_id}/{year}/{month}/{file_id}_{sanitized_filename}
    """
    now = datetime.now(timezone.utc)
    year = now.strftime("%Y")
    month = now.strftime("%m")

    base_name, ext = os.path.splitext(original_filename)

    sanitized_name = re.sub(r"[^a-zA-Z0-9_\-]", "_", base_name).strip("_")
    sanitized_name = re.sub(r"_+", "_", sanitized_name) or "file"

    sanitized_ext = re.sub(r"[^a-zA-Z0-9]", "", ext).lower()
    clean_ext = f".{sanitized_ext}" if sanitized_ext else ""

    return (
        f"{entity_type}/{entity_id}/{year}/{month}/"
        f"{file_id}/{sanitized_name}{clean_ext}"
    )
