"""Local filesystem storage backend.

This module provides local filesystem access for development and testing,
or for accessing datasets stored on local or mounted network drives.
"""

from __future__ import annotations

import glob as glob_module
import logging
import os
from pathlib import Path
from typing import BinaryIO, Optional

from altio.backends.base import StorageBackend

logger = logging.getLogger(__name__)


class LocalFileSystemBackend(StorageBackend):
    """Local filesystem storage backend.

    This backend provides access to local files, useful for:
    - Development and testing
    - Datasets on local drives
    - Mounted network filesystems (NFS, CIFS, etc.)

    Example:
        >>> backend = LocalFileSystemBackend("/data/datasets/pusht")
        >>> data = backend.read_bytes("meta/info.json")
        >>> files = backend.list_files("data/", "*.parquet")
    """

    def __init__(self, base_path: str | Path):
        """Initialize LocalFileSystemBackend.

        Args:
            base_path: Root directory path for the dataset
        """
        self.base_path = Path(base_path).resolve()

        if not self.base_path.exists():
            raise FileNotFoundError(f"Base path does not exist: {self.base_path}")
        if not self.base_path.is_dir():
            raise NotADirectoryError(f"Base path is not a directory: {self.base_path}")

    def _full_path(self, path: str) -> Path:
        """Get full path from relative path."""
        full = (self.base_path / path).resolve()

        # Security check: prevent path traversal
        if not str(full).startswith(str(self.base_path)):
            raise ValueError(f"Path traversal detected: {path}")

        return full

    def read_bytes(
        self,
        path: str,
        byte_range: Optional[tuple[int, int]] = None,
    ) -> bytes:
        """Read file contents as bytes.

        Args:
            path: Relative file path
            byte_range: Optional (start, end) byte range (inclusive)

        Returns:
            File contents as bytes
        """
        file_path = self._full_path(path)

        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {path}")

        logger.debug(f"Reading {file_path}")

        with open(file_path, "rb") as f:
            if byte_range:
                start, end = byte_range
                f.seek(start)
                return f.read(end - start + 1)
            return f.read()

    def list_files(
        self,
        prefix: str,
        pattern: Optional[str] = None,
    ) -> list[str]:
        """List files under a prefix.

        Args:
            prefix: Path prefix to search
            pattern: Optional glob pattern (e.g., "*.parquet")

        Returns:
            List of relative file paths
        """
        search_path = self._full_path(prefix)

        if not search_path.exists():
            return []

        # Build glob pattern
        if pattern:
            glob_pattern = str(search_path / "**" / pattern)
        else:
            glob_pattern = str(search_path / "**" / "*")

        # Find all matching files
        matches = glob_module.glob(glob_pattern, recursive=True)

        # Filter to files only and convert to relative paths
        files: list[str] = []
        for match in matches:
            match_path = Path(match)
            if match_path.is_file():
                rel_path = str(match_path.relative_to(self.base_path))
                files.append(rel_path)

        return sorted(files)

    def exists(self, path: str) -> bool:
        """Check if file exists."""
        try:
            file_path = self._full_path(path)
            return file_path.exists() and file_path.is_file()
        except ValueError:
            return False

    def get_url(self, path: str) -> str:
        """Get file:// URL."""
        file_path = self._full_path(path)
        return f"file://{file_path}"

    def get_metadata(self, path: str) -> dict:
        """Get file metadata from filesystem."""
        file_path = self._full_path(path)

        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {path}")

        stat = file_path.stat()
        return {
            "size": stat.st_size,
            "last_modified": stat.st_mtime,
            "created": stat.st_ctime,
        }

    def open_stream(self, path: str, mode: str = "rb") -> BinaryIO:
        """Open file as a stream.

        Args:
            path: Relative file path
            mode: File mode (default "rb")

        Returns:
            File object
        """
        file_path = self._full_path(path)

        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {path}")

        return open(file_path, mode)
