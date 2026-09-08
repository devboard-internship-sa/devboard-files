import json
from datetime import timedelta
from typing import Generator, List, Optional
from urllib.parse import quote

from minio import Minio, S3Error
from minio.datatypes import Object
from minio.deleteobjects import DeleteObject

from app.config.logging import logger
from app.schemas.mime_types import INLINE_SAFE_MIME_TYPES


class MinioStorageService:
    def __init__(self, client: Minio, signer_client: Optional[Minio] = None):
        self.client = client
        self.signer_client = signer_client or client

    def verify_bucket_security(self, bucket_name: str) -> None:
        """
        Ensures the bucket exists and confirms it has no public read access policy set.
        """
        if not self.client.bucket_exists(bucket_name):
            logger.info(f"Bucket '{bucket_name}' not found. Creating bucket...")
            self.client.make_bucket(bucket_name)

        try:
            policy_str = self.client.get_bucket_policy(bucket_name)
            policy = json.loads(policy_str)

            for statement in policy.get("Statement", []):
                effect = statement.get("Effect")
                principal = statement.get("Principal")
                actions = statement.get("Action", [])

                if isinstance(actions, str):
                    actions = [actions]

                principal_values = []
                if isinstance(principal, str):
                    principal_values = [principal]
                elif isinstance(principal, list):
                    principal_values = principal
                elif isinstance(principal, dict):
                    for v in principal.values():
                        if isinstance(v, list):
                            principal_values.extend(v)
                        elif isinstance(v, str):
                            principal_values.append(v)

                is_wildcard_principal = "*" in principal_values

                has_read_action = any(
                    act in ["s3:GetObject", "s3:*", "*"] for act in actions
                )

                if effect == "Allow" and is_wildcard_principal and has_read_action:
                    raise RuntimeError(
                        f"CRITICAL: Bucket '{bucket_name}' has a public-read policy enabled."
                    )
        except S3Error as e:
            if e.code != "NoSuchBucketPolicy":
                raise e

    def generate_presigned_put_url(
        self, bucket: str, object_key: str, expires_seconds: int = 900
    ) -> str:
        """
        Generates a presigned URL for direct client PUT uploads.
        """
        return self.signer_client.presigned_put_object(
            bucket_name=bucket,
            object_name=object_key,
            expires=timedelta(seconds=expires_seconds),
        )

    def generate_presigned_get_url(
        self,
        bucket: str,
        object_key: str,
        expires_seconds: int = 900,
        filename: Optional[str] = None,
        content_type: Optional[str] = None,
        inline: bool = False,
    ) -> str:
        """
        Generates a presigned URL for secure object downloads/previews.
        - Enforces server-detected response-content-type.
        - Restricts inline preview to explicitly safe MIME types.
        """

        extra_query_params = {}

        safe_content_type = content_type or "application/octet-stream"
        extra_query_params["response-content-type"] = safe_content_type

        can_render_inline = inline and (safe_content_type in INLINE_SAFE_MIME_TYPES)
        disposition_type = "inline" if can_render_inline else "attachment"

        if filename:
            safe_filename = filename.replace('"', '\\"')
            encoded_filename = quote(filename)
            extra_query_params["response-content-disposition"] = (
                f"{disposition_type}; filename=\"{safe_filename}\"; filename*=UTF-8''{encoded_filename}"
            )
        else:
            extra_query_params["response-content-disposition"] = disposition_type

        return self.signer_client.presigned_get_object(
            bucket_name=bucket,
            object_name=object_key,
            expires=timedelta(seconds=expires_seconds),
            extra_query_params=extra_query_params if extra_query_params else None,
        )

    def stat_object(self, bucket: str, object_key: str) -> Optional[Object]:
        """
        Returns size and metadata info for an object, or None if it doesn't exist.
        """
        try:
            return self.client.stat_object(bucket_name=bucket, object_name=object_key)
        except S3Error as e:
            is_404_status = (
                getattr(e, "response", None) is not None
                and getattr(e.response, "status", None) == 404
            )
            if (
                e.code
                in [
                    "NoSuchKey",
                    "NotFound",
                    "NoSuchBucket",
                    "ResourceNotFound",
                    "ObjectNotFound",
                ]
                or is_404_status
            ):
                return None
            raise e

    def delete_object(self, bucket: str, object_key: str) -> bool:
        """
        Removes a single object from MinIO.
        """
        try:
            self.client.remove_object(bucket_name=bucket, object_name=object_key)
            return True
        except Exception as e:
            logger.warning(f"Failed to delete object '{object_key}': {e}")
            return False

    def bulk_delete_objects(self, bucket: str, object_keys: List[str]) -> List[str]:
        """
        Executes bulk removal of objects from MinIO using the sync client.
        Returns a list of object keys that failed to delete.
        """
        if not object_keys:
            return []

        delete_list = [DeleteObject(key) for key in object_keys]
        failed_keys = []

        try:
            errors = self.client.remove_objects(
                bucket_name=bucket, delete_object_list=delete_list
            )
            for err in errors:
                logger.info(f"Failed bulk deletion for key {err.name}: {err.message}")
                failed_keys.append(err.name)
        except Exception as e:
            logger.info(f"Critical exception during bulk object deletion: {e}")
            return object_keys

        return failed_keys

    def stream_object_chunks(
        self, bucket: str, object_key: str, chunk_size: int = 64 * 1024
    ) -> Generator[bytes, None, None]:
        """
        Generator yielding fixed-size byte chunks without reading the full object into memory.
        Used for single-pass hashing or magic-byte validation.
        """
        response = None
        try:
            response = self.client.get_object(
                bucket_name=bucket, object_name=object_key
            )
            for chunk in response.stream(chunk_size):
                yield chunk
        finally:
            if response:
                response.close()
                response.release_conn()
