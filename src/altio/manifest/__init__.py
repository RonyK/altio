"""Manifest handling for altio.

This module provides functionality for loading and managing manifest files
that describe dataset structure without requiring ListBucket permissions.
"""

from altio.manifest.loader import ManifestLoader

__all__ = ["ManifestLoader"]
