"""Manifest generation utilities.

This module provides functions for generating manifest files from existing
S3 datasets or local directories.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)


def generate_manifest_from_s3(
    bucket: str,
    dataset_path: str,
    output_file: Optional[str | Path] = None,
    include_size: bool = True,
    include_etag: bool = True,
    region_name: str = "us-east-1",
    aws_access_key_id: Optional[str] = None,
    aws_secret_access_key: Optional[str] = None,
    storage_configs: Optional[dict[str, dict]] = None,
    default_storage: Optional[str] = None,
) -> dict:
    """Generate manifest from S3 dataset.

    This function requires s3:ListBucket permission and is typically
    run by dataset administrators to create manifests for consumers.

    Args:
        bucket: S3 bucket name
        dataset_path: Dataset path prefix (e.g., "datasets/pusht")
        output_file: Output file path (None to skip file writing)
        include_size: Include file sizes in manifest
        include_etag: Include ETags for cache validation
        region_name: AWS region
        aws_access_key_id: AWS credentials (None for environment/IAM)
        aws_secret_access_key: AWS credentials
        storage_configs: Named storage backend configurations. When
            provided, manifest version is set to "1.1".
        default_storage: Name of the default storage backend.

    Returns:
        Generated manifest dictionary

    Example:
        >>> manifest = generate_manifest_from_s3(
        ...     bucket="my-bucket",
        ...     dataset_path="datasets/pusht",
        ...     output_file="manifest.json",
        ... )
    """
    try:
        import boto3
    except ImportError as e:
        raise ImportError(
            "boto3 is required for S3 manifest generation. "
            "Install with: pip install altio[s3]"
        ) from e

    s3_client = boto3.client(
        "s3",
        aws_access_key_id=aws_access_key_id,
        aws_secret_access_key=aws_secret_access_key,
        region_name=region_name,
    )

    prefix = dataset_path.rstrip("/") + "/"
    base_url = f"https://{bucket}.s3.{region_name}.amazonaws.com/{dataset_path}"

    logger.info(f"Scanning s3://{bucket}/{prefix}...")

    # List all objects
    paginator = s3_client.get_paginator("list_objects_v2")
    pages = paginator.paginate(Bucket=bucket, Prefix=prefix)

    files: dict = {}
    total_size = 0
    file_counts = {
        "metadata": 0,
        "episodes": 0,
        "data": 0,
        "video": 0,
        "other": 0,
    }

    for page in pages:
        if "Contents" not in page:
            continue

        for obj in page["Contents"]:
            key = obj["Key"]
            rel_path = key[len(prefix) :]

            if not rel_path:
                continue

            # Determine file type
            file_type = _classify_file(rel_path)
            file_counts[file_type] += 1

            # Build file info
            file_info: dict = {
                "url": f"{base_url}/{rel_path}",
                "type": file_type,
            }

            if include_size:
                file_info["size"] = obj["Size"]
                total_size += obj["Size"]

            if include_etag:
                file_info["etag"] = obj["ETag"].strip('"')

            files[rel_path] = file_info

    # Build manifest
    manifest = {
        "version": "1.1" if storage_configs else "1.0",
        "dataset_name": dataset_path.split("/")[-1],
        "created_at": datetime.utcnow().isoformat() + "Z",
        "base_url": base_url,
        "files": files,
        "metadata": {
            "total_files": len(files),
            "total_size_bytes": total_size,
            "file_counts": file_counts,
        },
    }

    if storage_configs:
        _apply_storage_configs(manifest, storage_configs, default_storage)

    # Write to file if requested
    if output_file:
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, "w") as f:
            json.dump(manifest, f, indent=2)

        logger.info(f"Manifest written to {output_path}")

    logger.info(
        f"Generated manifest: {len(files)} files, "
        f"{total_size / (1024**3):.2f} GB"
    )
    return manifest


def generate_manifest_from_local(
    base_path: str | Path,
    output_file: Optional[str | Path] = None,
    include_size: bool = True,
    base_url: Optional[str] = None,
    storage_configs: Optional[dict[str, dict]] = None,
    default_storage: Optional[str] = None,
) -> dict:
    """Generate manifest from local directory.

    Args:
        base_path: Root directory of the dataset
        output_file: Output file path
        include_size: Include file sizes
        base_url: Base URL to use in manifest (for later S3 upload)
        storage_configs: Named storage backend configurations. When
            provided, manifest version is set to "1.1".
        default_storage: Name of the default storage backend.

    Returns:
        Generated manifest dictionary
    """
    import glob

    base_path = Path(base_path).resolve()

    if not base_path.exists():
        raise FileNotFoundError(f"Path not found: {base_path}")

    logger.info(f"Scanning {base_path}...")

    files: dict = {}
    total_size = 0
    file_counts = {
        "metadata": 0,
        "episodes": 0,
        "data": 0,
        "video": 0,
        "other": 0,
    }

    # Find all files
    all_files = glob.glob(str(base_path / "**" / "*"), recursive=True)

    for file_path in all_files:
        file_path = Path(file_path)
        if not file_path.is_file():
            continue

        rel_path = str(file_path.relative_to(base_path))

        # Determine file type
        file_type = _classify_file(rel_path)
        file_counts[file_type] += 1

        # Build file info
        file_info: dict = {"type": file_type}

        if base_url:
            file_info["url"] = f"{base_url.rstrip('/')}/{rel_path}"

        if include_size:
            file_size = file_path.stat().st_size
            file_info["size"] = file_size
            total_size += file_size

        files[rel_path] = file_info

    # Build manifest
    manifest = {
        "version": "1.1" if storage_configs else "1.0",
        "dataset_name": base_path.name,
        "created_at": datetime.utcnow().isoformat() + "Z",
        "files": files,
        "metadata": {
            "total_files": len(files),
            "total_size_bytes": total_size,
            "file_counts": file_counts,
        },
    }

    if base_url:
        manifest["base_url"] = base_url

    if storage_configs:
        _apply_storage_configs(manifest, storage_configs, default_storage)

    # Write to file if requested
    if output_file:
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, "w") as f:
            json.dump(manifest, f, indent=2)

        logger.info(f"Manifest written to {output_path}")

    logger.info(
        f"Generated manifest: {len(files)} files, "
        f"{total_size / (1024**3):.2f} GB"
    )
    return manifest


def generate_presigned_manifest(
    bucket: str,
    dataset_path: str,
    output_file: Optional[str | Path] = None,
    expiration: int = 3600,
    region_name: str = "us-east-1",
    aws_access_key_id: Optional[str] = None,
    aws_secret_access_key: Optional[str] = None,
    storage_configs: Optional[dict[str, dict]] = None,
    default_storage: Optional[str] = None,
) -> dict:
    """Generate manifest with presigned URLs.

    Args:
        bucket: S3 bucket name
        dataset_path: Dataset path prefix
        output_file: Output file path
        expiration: URL expiration time in seconds (default: 1 hour)
        region_name: AWS region
        aws_access_key_id: AWS credentials
        aws_secret_access_key: AWS credentials
        storage_configs: Named storage backend configurations. When
            provided, manifest version is set to "1.1".
        default_storage: Name of the default storage backend.

    Returns:
        Manifest with presigned URLs
    """
    try:
        import boto3
    except ImportError as e:
        raise ImportError(
            "boto3 is required for presigned URL generation. "
            "Install with: pip install altio[s3]"
        ) from e

    from datetime import timedelta

    s3_client = boto3.client(
        "s3",
        aws_access_key_id=aws_access_key_id,
        aws_secret_access_key=aws_secret_access_key,
        region_name=region_name,
    )

    prefix = dataset_path.rstrip("/") + "/"

    logger.info(
        f"Generating presigned URLs for s3://{bucket}/{prefix} "
        f"(expiration: {expiration}s)"
    )

    # List all objects
    paginator = s3_client.get_paginator("list_objects_v2")
    pages = paginator.paginate(Bucket=bucket, Prefix=prefix)

    files: dict = {}

    for page in pages:
        if "Contents" not in page:
            continue

        for obj in page["Contents"]:
            key = obj["Key"]
            rel_path = key[len(prefix) :]

            if not rel_path:
                continue

            # Generate presigned URL
            presigned_url = s3_client.generate_presigned_url(
                "get_object",
                Params={"Bucket": bucket, "Key": key},
                ExpiresIn=expiration,
            )

            file_type = _classify_file(rel_path)

            files[rel_path] = {
                "url": presigned_url,
                "type": file_type,
                "size": obj["Size"],
            }

    expires_at = datetime.utcnow() + timedelta(seconds=expiration)

    manifest = {
        "version": "1.1" if storage_configs else "1.0",
        "dataset_name": dataset_path.split("/")[-1],
        "created_at": datetime.utcnow().isoformat() + "Z",
        "expires_at": expires_at.isoformat() + "Z",
        "files": files,
        "metadata": {
            "total_files": len(files),
        },
    }

    if storage_configs:
        _apply_storage_configs(manifest, storage_configs, default_storage)

    if output_file:
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, "w") as f:
            json.dump(manifest, f, indent=2)

        logger.info(f"Presigned manifest written to {output_path}")

    logger.info(f"Generated {len(files)} presigned URLs (valid until {expires_at})")
    return manifest


def _apply_storage_configs(
    manifest: dict,
    storage_configs: dict[str, dict],
    default_storage: Optional[str] = None,
) -> None:
    """Apply storage backend configurations to a manifest dict.

    Args:
        manifest: Manifest dictionary to modify in-place
        storage_configs: Named backend configurations
        default_storage: Default backend name. If None and there is
            exactly one backend, it is auto-selected as default.
    """
    if default_storage is None and len(storage_configs) == 1:
        default_storage = next(iter(storage_configs))

    storage: dict[str, Any] = {"backends": storage_configs}
    if default_storage is not None:
        storage["default"] = default_storage

    manifest["storage"] = storage


def _classify_file(rel_path: str) -> str:
    """Classify file by path."""
    if rel_path.startswith("meta/"):
        if "episodes" in rel_path:
            return "episodes"
        return "metadata"
    elif rel_path.startswith("data/"):
        return "data"
    elif rel_path.startswith("videos/"):
        return "video"
    return "other"
