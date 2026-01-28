"""HTTP URL-based storage backend.

This module provides HTTP/HTTPS URL-based file access, supporting both
manifest-based and direct URL access patterns.
"""

from __future__ import annotations

import fnmatch
import logging
from io import BytesIO
from typing import TYPE_CHECKING, BinaryIO, Optional

import requests

from altio.backends.base import StorageBackend

if TYPE_CHECKING:
    from altio.manifest.loader import ManifestLoader

logger = logging.getLogger(__name__)


class RemoteFileObject:
    """HTTP Range Request-based remote file object.

    This class provides a file-like interface for remote files, supporting
    seek() and read() operations through HTTP Range Requests. It's useful
    for video decoding libraries that require seekable file objects.

    Example:
        >>> remote_file = RemoteFileObject("https://example.com/video.mp4")
        >>> remote_file.seek(1000)
        >>> data = remote_file.read(100)
    """

    def __init__(self, url: str, session: Optional[requests.Session] = None):
        """Initialize RemoteFileObject.

        Args:
            url: Full URL to the remote file
            session: Optional requests session for connection reuse
        """
        self.url = url
        self.session = session or requests.Session()
        self.position = 0
        self._size: Optional[int] = None

    @property
    def size(self) -> int:
        """Get file size via HEAD request (cached)."""
        if self._size is None:
            response = self.session.head(self.url)
            response.raise_for_status()
            self._size = int(response.headers.get("Content-Length", 0))
        return self._size

    def seek(self, offset: int, whence: int = 0) -> int:
        """Move file pointer.

        Args:
            offset: Offset value
            whence: Reference point (0=start, 1=current, 2=end)

        Returns:
            New absolute position
        """
        if whence == 0:  # SEEK_SET
            self.position = offset
        elif whence == 1:  # SEEK_CUR
            self.position += offset
        elif whence == 2:  # SEEK_END
            self.position = self.size + offset
        else:
            raise ValueError(f"Invalid whence value: {whence}")

        # Clamp to valid range
        self.position = max(0, min(self.position, self.size))
        return self.position

    def read(self, size: int = -1) -> bytes:
        """Read bytes from current position using Range Request.

        Args:
            size: Number of bytes to read (-1 for all remaining)

        Returns:
            Bytes read from the file
        """
        if size == -1:
            size = self.size - self.position
        elif size == 0:
            return b""

        if self.position >= self.size:
            return b""

        end = min(self.position + size - 1, self.size - 1)
        headers = {"Range": f"bytes={self.position}-{end}"}

        response = self.session.get(self.url, headers=headers)
        response.raise_for_status()

        data = response.content
        self.position += len(data)
        return data

    def tell(self) -> int:
        """Get current file pointer position."""
        return self.position

    def close(self) -> None:
        """Close the file object (no-op for HTTP)."""
        pass

    def __enter__(self) -> "RemoteFileObject":
        return self

    def __exit__(self, *args) -> None:
        self.close()


class HttpUrlBackend(StorageBackend):
    """HTTP URL and Manifest-based storage backend.

    This backend provides access to files via HTTP/HTTPS URLs, supporting
    both direct URL access and manifest-based access patterns. It's designed
    for environments where ListBucket permission is not available.

    Advantages:
        - No ListBucket permission required
        - Presigned URL support
        - Easy public dataset distribution

    Required Permissions:
        - s3:GetObject only (or presigned URLs)

    Example:
        >>> # Manifest-based access
        >>> backend = HttpUrlBackend(
        ...     manifest_url="https://bucket.s3.amazonaws.com/manifest.json"
        ... )
        >>> data = backend.read_bytes("meta/info.json")

        >>> # Direct URL access
        >>> backend = HttpUrlBackend(
        ...     base_url="https://bucket.s3.amazonaws.com/datasets/pusht"
        ... )
        >>> data = backend.read_bytes("meta/info.json")
    """

    def __init__(
        self,
        manifest_url: Optional[str] = None,
        manifest_dict: Optional[dict] = None,
        base_url: Optional[str] = None,
        timeout: int = 30,
    ):
        """Initialize HttpUrlBackend.

        Args:
            manifest_url: URL to manifest.json file
            manifest_dict: Pre-loaded manifest dictionary
            base_url: Base URL for direct access (used when manifest unavailable)
            timeout: Request timeout in seconds

        Raises:
            ValueError: If none of manifest_url, manifest_dict, or base_url provided
        """
        self.manifest: Optional[dict] = None
        self.base_url = base_url.rstrip("/") if base_url else None
        self.timeout = timeout
        self.session = requests.Session()

        if manifest_url:
            self._load_manifest_from_url(manifest_url)
        elif manifest_dict:
            self.manifest = manifest_dict

        if not self.manifest and not self.base_url:
            raise ValueError(
                "One of manifest_url, manifest_dict, or base_url is required"
            )

    def _load_manifest_from_url(self, url: str) -> None:
        """Load manifest from URL."""
        logger.info(f"Loading manifest from {url}")
        response = self.session.get(url, timeout=self.timeout)
        response.raise_for_status()
        self.manifest = response.json()

    def _get_file_url(self, path: str) -> str:
        """Get URL for a file path.

        Args:
            path: Relative file path

        Returns:
            Full URL to the file

        Raises:
            FileNotFoundError: If path not in manifest and no base_url
        """
        # Try manifest first
        if self.manifest:
            files = self.manifest.get("files", {})
            if path in files:
                file_info = files[path]
                if isinstance(file_info, dict) and "url" in file_info:
                    return file_info["url"]
                elif isinstance(file_info, str):
                    return file_info

            # Try base_url from manifest
            manifest_base = self.manifest.get("base_url")
            if manifest_base:
                return f"{manifest_base.rstrip('/')}/{path}"

        # Fall back to direct base_url
        if self.base_url:
            return f"{self.base_url}/{path}"

        raise FileNotFoundError(f"Cannot determine URL for: {path}")

    def read_bytes(
        self,
        path: str,
        byte_range: Optional[tuple[int, int]] = None,
    ) -> bytes:
        """Read file contents via HTTP GET.

        Args:
            path: Relative file path
            byte_range: Optional (start, end) byte range (inclusive)

        Returns:
            File contents as bytes
        """
        url = self._get_file_url(path)

        headers = {}
        if byte_range:
            start, end = byte_range
            headers["Range"] = f"bytes={start}-{end}"

        logger.debug(f"Reading {url}")
        response = self.session.get(url, headers=headers, timeout=self.timeout)

        if response.status_code == 404:
            raise FileNotFoundError(f"File not found: {path}")
        if response.status_code == 403:
            raise PermissionError(f"Access denied: {path}")

        response.raise_for_status()
        return response.content

    def list_files(
        self,
        prefix: str,
        pattern: Optional[str] = None,
    ) -> list[str]:
        """List files from manifest.

        Note:
            This method requires a manifest. Without a manifest, it will
            raise NotImplementedError since HTTP doesn't support listing.

        Args:
            prefix: Path prefix to filter
            pattern: Optional glob pattern

        Returns:
            List of matching file paths
        """
        if not self.manifest:
            raise NotImplementedError(
                "list_files requires a manifest. "
                "Provide manifest_url or manifest_dict."
            )

        files = self.manifest.get("files", {})
        result: list[str] = []

        for file_path in files.keys():
            if not file_path.startswith(prefix):
                continue
            if pattern and not fnmatch.fnmatch(file_path, pattern):
                continue
            result.append(file_path)

        return sorted(result)

    def exists(self, path: str) -> bool:
        """Check if file exists via HEAD request."""
        try:
            url = self._get_file_url(path)
            response = self.session.head(url, timeout=self.timeout)
            return response.status_code == 200
        except (FileNotFoundError, requests.RequestException):
            return False

    def get_url(self, path: str) -> str:
        """Get file URL."""
        return self._get_file_url(path)

    def get_metadata(self, path: str) -> dict:
        """Get file metadata from manifest or HEAD request."""
        # Try manifest first
        if self.manifest:
            files = self.manifest.get("files", {})
            if path in files:
                file_info = files[path]
                if isinstance(file_info, dict):
                    return {
                        "size": file_info.get("size"),
                        "etag": file_info.get("etag") or file_info.get("md5"),
                        "url": file_info.get("url"),
                        "type": file_info.get("type"),
                    }

        # Fall back to HEAD request
        url = self._get_file_url(path)
        response = self.session.head(url, timeout=self.timeout)

        if response.status_code == 404:
            raise FileNotFoundError(f"File not found: {path}")

        response.raise_for_status()
        return {
            "size": int(response.headers.get("Content-Length", 0)),
            "etag": response.headers.get("ETag"),
            "content_type": response.headers.get("Content-Type"),
        }

    def open_stream(self, path: str, mode: str = "rb") -> BinaryIO:
        """Open remote file as a seekable stream.

        Returns:
            RemoteFileObject with seek() support via Range Requests
        """
        url = self._get_file_url(path)
        return RemoteFileObject(url, self.session)  # type: ignore

    def is_expired(self) -> bool:
        """Check if presigned URLs have expired.

        Returns:
            True if manifest has expires_at and it's past the current time
        """
        if not self.manifest:
            return False

        expires_at = self.manifest.get("expires_at")
        if not expires_at:
            return False

        from datetime import datetime

        try:
            expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            return datetime.now(expiry.tzinfo) >= expiry
        except (ValueError, TypeError):
            return False

    def refresh_manifest(self, manifest_url: str) -> None:
        """Reload manifest from URL.

        Args:
            manifest_url: URL to fetch new manifest
        """
        self._load_manifest_from_url(manifest_url)
        logger.info("Manifest refreshed")
