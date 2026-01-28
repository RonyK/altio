"""Storage backend abstract interface.

This module defines the abstract interface that all storage backends must implement.
The StorageBackend class provides a unified API for accessing files from various
storage providers (S3, GCS, Azure, Local filesystem, etc.).
"""

from abc import ABC, abstractmethod
from typing import BinaryIO, Optional


class StorageBackend(ABC):
    """Abstract interface for storage access.

    All storage backends must implement this interface, enabling the Strategy Pattern
    for runtime backend selection. This abstraction allows LeRobotDataset and other
    consumers to work with any storage provider through a consistent API.

    Design Principles:
        - Strategy Pattern: Encapsulates storage access methods
        - Dependency Inversion: High-level modules depend on this abstraction
        - Open/Closed: New backends can be added without modifying existing code
    """

    @abstractmethod
    def read_bytes(
        self,
        path: str,
        byte_range: Optional[tuple[int, int]] = None,
    ) -> bytes:
        """Read file contents as bytes.

        Args:
            path: Relative file path (e.g., "data/chunk-000/file-000.parquet")
            byte_range: Optional (start, end) byte range for Range Request.
                        Both values are inclusive.

        Returns:
            File contents as bytes

        Raises:
            FileNotFoundError: If the file does not exist
            PermissionError: If access is denied
        """
        pass

    @abstractmethod
    def list_files(
        self,
        prefix: str,
        pattern: Optional[str] = None,
    ) -> list[str]:
        """List files under a given prefix.

        Args:
            prefix: Path prefix to search (e.g., "meta/episodes/")
            pattern: Optional glob pattern for filtering (e.g., "*.parquet")

        Returns:
            List of relative file paths matching the criteria

        Raises:
            NotImplementedError: If the backend does not support listing
                                (e.g., HttpUrlBackend without manifest)
        """
        pass

    @abstractmethod
    def exists(self, path: str) -> bool:
        """Check if a file exists.

        Args:
            path: Relative file path

        Returns:
            True if the file exists, False otherwise
        """
        pass

    @abstractmethod
    def get_url(self, path: str) -> str:
        """Get the accessible URL or path for a file.

        This method returns a URL that can be used for logging, caching keys,
        or direct access (if publicly accessible).

        Args:
            path: Relative file path

        Returns:
            Full URL or path string (e.g., "s3://bucket/key", "https://...", "file://...")
        """
        pass

    @abstractmethod
    def get_metadata(self, path: str) -> dict:
        """Get file metadata.

        Args:
            path: Relative file path

        Returns:
            Metadata dictionary containing:
                - size: File size in bytes (int)
                - etag: ETag for cache validation (str, optional)
                - last_modified: Last modification time (datetime, optional)
                - content_type: MIME type (str, optional)

        Raises:
            FileNotFoundError: If the file does not exist
        """
        pass

    @abstractmethod
    def open_stream(self, path: str, mode: str = "rb") -> BinaryIO:
        """Open a file as a streaming binary object.

        This method returns a file-like object that supports read() and seek()
        operations, enabling efficient streaming for large files like videos.

        Args:
            path: Relative file path
            mode: File mode (default "rb" for read binary)

        Returns:
            A file-like object supporting read() and optionally seek()

        Note:
            The returned object may or may not support seek() depending on
            the backend implementation. For backends that don't natively
            support seeking (like HTTP streaming), a wrapper with Range
            Request support may be provided.
        """
        pass
