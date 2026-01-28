"""Manifest file loader.

This module provides functionality for loading and managing manifest files
that describe dataset structure and file URLs.
"""

from __future__ import annotations

import fnmatch
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import requests

logger = logging.getLogger(__name__)


class ManifestLoader:
    """Manifest file loader and manager.

    The manifest file contains file listings and URLs for accessing dataset
    files without requiring ListBucket permissions.

    Manifest Structure:
        {
            "version": "1.0",
            "dataset_name": "pusht",
            "created_at": "2024-01-15T10:30:00Z",
            "expires_at": "2024-01-15T11:30:00Z",  # Optional
            "base_url": "https://...",  # Optional
            "files": {
                "meta/info.json": {
                    "url": "https://...",
                    "size": 2048,
                    "type": "metadata"
                },
                ...
            },
            "metadata": {
                "total_files": 150,
                "total_size_bytes": 5368709120
            }
        }

    Example:
        >>> loader = ManifestLoader(
        ...     manifest_url="https://bucket.s3.amazonaws.com/manifest.json"
        ... )
        >>> loader.load()
        >>> url = loader.get_file_url("meta/info.json")
        >>> files = loader.list_files(pattern="data/chunk-*/*.parquet")
    """

    def __init__(
        self,
        manifest_url: Optional[str] = None,
        manifest_dict: Optional[dict] = None,
        manifest_path: Optional[Path | str] = None,
        timeout: int = 30,
    ):
        """Initialize ManifestLoader.

        Args:
            manifest_url: URL to manifest.json file
            manifest_dict: Pre-loaded manifest dictionary
            manifest_path: Local path to manifest file

        Raises:
            ValueError: If none of the sources is provided
        """
        self.manifest_url = manifest_url
        self.manifest_path = Path(manifest_path) if manifest_path else None
        self.timeout = timeout

        self.manifest: dict[str, Any] = {}
        self.files: dict[str, dict | str] = {}
        self._loaded = False

        if manifest_dict:
            self.manifest = manifest_dict
            self.files = manifest_dict.get("files", {})
            self._loaded = True

    def load(self) -> dict[str, Any]:
        """Load manifest from configured source.

        Returns:
            Loaded manifest dictionary

        Raises:
            ValueError: If no source is configured
            FileNotFoundError: If manifest file not found
            requests.HTTPError: If URL request fails
        """
        if self._loaded and self.manifest:
            return self.manifest

        if self.manifest_path:
            self._load_from_file()
        elif self.manifest_url:
            self._load_from_url()
        else:
            raise ValueError(
                "No manifest source configured. "
                "Provide manifest_url, manifest_dict, or manifest_path."
            )

        self._loaded = True
        logger.info(f"Loaded manifest with {len(self.files)} files")
        return self.manifest

    def _load_from_file(self) -> None:
        """Load manifest from local file."""
        if not self.manifest_path or not self.manifest_path.exists():
            raise FileNotFoundError(f"Manifest file not found: {self.manifest_path}")

        logger.info(f"Loading manifest from {self.manifest_path}")
        with open(self.manifest_path) as f:
            self.manifest = json.load(f)
        self.files = self.manifest.get("files", {})

    def _load_from_url(self) -> None:
        """Load manifest from URL."""
        if not self.manifest_url:
            raise ValueError("manifest_url not configured")

        logger.info(f"Loading manifest from {self.manifest_url}")
        response = requests.get(self.manifest_url, timeout=self.timeout)
        response.raise_for_status()

        self.manifest = response.json()
        self.files = self.manifest.get("files", {})

    def get_file_url(self, path: str) -> str:
        """Get URL for a file path.

        Args:
            path: Relative file path (e.g., "meta/info.json")

        Returns:
            Full URL to the file

        Raises:
            FileNotFoundError: If file not in manifest and no base_url
        """
        if not self._loaded:
            self.load()

        # Check in files dict
        if path in self.files:
            file_info = self.files[path]
            if isinstance(file_info, dict):
                if "url" in file_info:
                    return file_info["url"]
            elif isinstance(file_info, str):
                return file_info

        # Try base_url
        base_url = self.manifest.get("base_url")
        if base_url:
            return f"{base_url.rstrip('/')}/{path}"

        raise FileNotFoundError(f"File not found in manifest: {path}")

    def list_files(
        self,
        pattern: Optional[str] = None,
        file_type: Optional[str] = None,
    ) -> list[str]:
        """List files matching criteria.

        Args:
            pattern: Glob pattern (e.g., "data/chunk-*/*.parquet")
            file_type: File type filter ("metadata", "episodes", "data", "video")

        Returns:
            Sorted list of matching file paths
        """
        if not self._loaded:
            self.load()

        result: list[str] = []

        for path, info in self.files.items():
            # Type filter
            if file_type:
                file_type_value = info.get("type") if isinstance(info, dict) else None
                if file_type_value != file_type:
                    continue

            # Pattern filter
            if pattern and not fnmatch.fnmatch(path, pattern):
                continue

            result.append(path)

        return sorted(result)

    def get_files_by_type(self, file_type: str) -> list[str]:
        """Get files of a specific type.

        Args:
            file_type: Type identifier ("metadata", "episodes", "data", "video")

        Returns:
            List of file paths matching the type
        """
        return self.list_files(file_type=file_type)

    def get_file_info(self, path: str) -> dict:
        """Get file information from manifest.

        Args:
            path: Relative file path

        Returns:
            File info dictionary with url, size, type, etc.

        Raises:
            FileNotFoundError: If file not in manifest
        """
        if not self._loaded:
            self.load()

        if path not in self.files:
            raise FileNotFoundError(f"File not found in manifest: {path}")

        info = self.files[path]
        if isinstance(info, dict):
            return info
        else:
            return {"url": info}

    def is_expired(self) -> bool:
        """Check if presigned URLs have expired.

        Returns:
            True if manifest has expires_at and it's past
        """
        if not self._loaded:
            return False

        expires_at = self.manifest.get("expires_at")
        if not expires_at:
            return False

        try:
            # Handle ISO format with Z or +00:00
            if expires_at.endswith("Z"):
                expires_at = expires_at[:-1] + "+00:00"
            expiry = datetime.fromisoformat(expires_at)

            # Compare with current time
            now = datetime.now(expiry.tzinfo)
            return now >= expiry
        except (ValueError, TypeError):
            return False

    def refresh(self, url: Optional[str] = None) -> None:
        """Reload manifest from URL.

        Args:
            url: New URL to load from (uses existing if None)
        """
        if url:
            self.manifest_url = url

        if not self.manifest_url:
            raise ValueError("No manifest URL to refresh from")

        self._loaded = False
        self.load()
        logger.info("Manifest refreshed")

    @property
    def version(self) -> str:
        """Get manifest version."""
        return self.manifest.get("version", "unknown")

    @property
    def dataset_name(self) -> str:
        """Get dataset name."""
        return self.manifest.get("dataset_name", "unknown")

    @property
    def created_at(self) -> Optional[str]:
        """Get manifest creation time."""
        return self.manifest.get("created_at")

    @property
    def metadata(self) -> dict:
        """Get manifest metadata section."""
        return self.manifest.get("metadata", {})

    @property
    def total_files(self) -> int:
        """Get total file count."""
        return len(self.files)

    @property
    def total_size_bytes(self) -> int:
        """Get total size in bytes (if available in metadata)."""
        return self.metadata.get("total_size_bytes", 0)
