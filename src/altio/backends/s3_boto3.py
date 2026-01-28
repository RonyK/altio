"""S3 boto3 storage backend.

This module provides direct S3 access using boto3, suitable for environments
where ListBucket and GetObject permissions are available.
"""

from __future__ import annotations

import fnmatch
import logging
from typing import TYPE_CHECKING, BinaryIO, Optional

from altio.backends.base import StorageBackend

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

logger = logging.getLogger(__name__)


class S3Boto3Backend(StorageBackend):
    """S3 storage backend using boto3.

    This backend provides direct S3 access for standard environments where
    ListBucket and GetObject permissions are available.

    Advantages:
        - Dynamic file discovery (glob patterns)
        - Native AWS SDK performance
        - Automatic retry and error handling

    Required IAM Permissions:
        - s3:ListBucket
        - s3:GetObject

    Example:
        >>> backend = S3Boto3Backend(
        ...     bucket="my-bucket",
        ...     prefix="datasets/pusht",
        ...     region_name="us-east-1",
        ... )
        >>> data = backend.read_bytes("meta/info.json")
    """

    def __init__(
        self,
        bucket: str,
        prefix: str = "",
        aws_access_key_id: Optional[str] = None,
        aws_secret_access_key: Optional[str] = None,
        region_name: str = "us-east-1",
    ):
        """Initialize S3Boto3Backend.

        Args:
            bucket: S3 bucket name
            prefix: Dataset path prefix (e.g., "datasets/pusht/").
                    Trailing slash is handled automatically.
            aws_access_key_id: AWS access key (None to use environment/IAM role)
            aws_secret_access_key: AWS secret key (None to use environment/IAM role)
            region_name: AWS region
        """
        try:
            import boto3
        except ImportError as e:
            raise ImportError(
                "boto3 is required for S3Boto3Backend. "
                "Install with: pip install altio[s3]"
            ) from e

        self.bucket = bucket
        self.prefix = prefix.rstrip("/") + "/" if prefix else ""

        self.s3_client: S3Client = boto3.client(
            "s3",
            aws_access_key_id=aws_access_key_id,
            aws_secret_access_key=aws_secret_access_key,
            region_name=region_name,
        )
        self._region_name = region_name

    def _full_key(self, path: str) -> str:
        """Get full S3 key from relative path."""
        return self.prefix + path

    def read_bytes(
        self,
        path: str,
        byte_range: Optional[tuple[int, int]] = None,
    ) -> bytes:
        """Read file contents from S3.

        Args:
            path: Relative file path
            byte_range: Optional (start, end) byte range (inclusive)

        Returns:
            File contents as bytes
        """
        from botocore.exceptions import ClientError

        key = self._full_key(path)
        kwargs: dict = {"Bucket": self.bucket, "Key": key}

        if byte_range:
            start, end = byte_range
            kwargs["Range"] = f"bytes={start}-{end}"

        try:
            logger.debug(f"Reading s3://{self.bucket}/{key}")
            response = self.s3_client.get_object(**kwargs)
            return response["Body"].read()
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code", "")
            if error_code == "NoSuchKey":
                raise FileNotFoundError(f"File not found: {path}") from e
            if error_code in ("AccessDenied", "403"):
                raise PermissionError(f"Access denied: {path}") from e
            raise

    def list_files(
        self,
        prefix: str,
        pattern: Optional[str] = None,
    ) -> list[str]:
        """List files under a prefix.

        Args:
            prefix: Path prefix to search (e.g., "meta/episodes/")
            pattern: Optional glob pattern (e.g., "*.parquet")

        Returns:
            List of relative file paths
        """
        full_prefix = self._full_key(prefix)

        paginator = self.s3_client.get_paginator("list_objects_v2")
        pages = paginator.paginate(Bucket=self.bucket, Prefix=full_prefix)

        files: list[str] = []
        for page in pages:
            if "Contents" not in page:
                continue

            for obj in page["Contents"]:
                # Remove our prefix to get relative path
                rel_path = obj["Key"][len(self.prefix) :]

                # Apply pattern filter
                if pattern is None or fnmatch.fnmatch(rel_path, pattern):
                    files.append(rel_path)

        return sorted(files)

    def exists(self, path: str) -> bool:
        """Check if a file exists using HEAD request."""
        from botocore.exceptions import ClientError

        key = self._full_key(path)
        try:
            self.s3_client.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError:
            return False

    def get_url(self, path: str) -> str:
        """Get S3 URL for the file."""
        key = self._full_key(path)
        return f"s3://{self.bucket}/{key}"

    def get_metadata(self, path: str) -> dict:
        """Get file metadata using HEAD request."""
        from botocore.exceptions import ClientError

        key = self._full_key(path)
        try:
            response = self.s3_client.head_object(Bucket=self.bucket, Key=key)
            return {
                "size": response["ContentLength"],
                "etag": response["ETag"],
                "last_modified": response["LastModified"],
                "content_type": response.get("ContentType"),
            }
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code", "")
            if error_code in ("NoSuchKey", "404"):
                raise FileNotFoundError(f"File not found: {path}") from e
            raise

    def open_stream(self, path: str, mode: str = "rb") -> BinaryIO:
        """Open S3 object as a streaming body.

        Note:
            The returned StreamingBody supports read() but limited seek().
            For full seek support, consider downloading to a local file.
        """
        key = self._full_key(path)
        response = self.s3_client.get_object(Bucket=self.bucket, Key=key)
        return response["Body"]

    def generate_presigned_url(self, path: str, expiration: int = 3600) -> str:
        """Generate a presigned URL for the file.

        Args:
            path: Relative file path
            expiration: URL validity period in seconds (default: 1 hour)

        Returns:
            Presigned URL string
        """
        key = self._full_key(path)
        return self.s3_client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expiration,
        )
