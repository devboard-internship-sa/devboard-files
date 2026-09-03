import json
import urllib
from datetime import timedelta
from typing import Generator, List, Optional

from minio import Minio, S3Error
from minio.datatypes import Object
from minio.deleteobjects import DeleteObject

from app.config.logging import logger


class MinioStorageService:
    def __init__(self, client: Minio):
        self.client = client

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

                is_wildcard_principal = False
                if principal == "*" or (
                    isinstance(principal, dict) and principal.get("AWS") == "*"
                ):
                    is_wildcard_principal = True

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
        return self.client.presigned_put_object(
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
        inline: bool = False,
    ) -> str:
        """
        Generates a presigned URL for secure object downloads.
        Overrides Content-Disposition so the downloaded file uses original_filename.
        """

        extra_query_params = {}
        if filename:
            disposition_type = "inline" if inline else "attachment"
            safe_filename = filename.replace('"', '\\"')
            encoded_filename = urllib.parse.quote(filename)

            extra_query_params["response-content-disposition"] = (
                f"{disposition_type}; filename=\"{safe_filename}\"; filename*=UTF-8''{encoded_filename}"
            )

        return self.client.presigned_get_object(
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
            if e.code in ["NoSuchKey", "NotFound"]:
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
            logger.info(f"Failed to delete object '{object_key}': {e}")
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
