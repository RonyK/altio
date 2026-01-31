"""CLI for manifest generation.

This module provides command-line interface for generating manifest files.
"""

from __future__ import annotations

import argparse
import logging
import sys


def setup_logging(verbose: bool) -> None:
    """Setup logging configuration."""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )


def cmd_generate_s3(args: argparse.Namespace) -> int:
    """Generate manifest from S3."""
    from altio.utils.generate import generate_manifest_from_s3

    try:
        generate_manifest_from_s3(
            bucket=args.bucket,
            dataset_path=args.dataset_path,
            output_file=args.output,
            include_size=not args.no_size,
            include_etag=not args.no_etag,
            region_name=args.region,
        )
        return 0
    except Exception as e:
        logging.error(f"Failed to generate manifest: {e}")
        return 1


def cmd_generate_local(args: argparse.Namespace) -> int:
    """Generate manifest from local directory."""
    from altio.utils.generate import generate_manifest_from_local

    try:
        generate_manifest_from_local(
            base_path=args.path,
            output_file=args.output,
            include_size=not args.no_size,
            base_url=args.base_url,
        )
        return 0
    except Exception as e:
        logging.error(f"Failed to generate manifest: {e}")
        return 1


def cmd_generate_presigned(args: argparse.Namespace) -> int:
    """Generate manifest with presigned URLs."""
    from altio.utils.generate import generate_presigned_manifest

    try:
        generate_presigned_manifest(
            bucket=args.bucket,
            dataset_path=args.dataset_path,
            output_file=args.output,
            expiration=args.expiration,
            region_name=args.region,
        )
        return 0
    except Exception as e:
        logging.error(f"Failed to generate presigned manifest: {e}")
        return 1


def cmd_validate(args: argparse.Namespace) -> int:
    """Validate a manifest file."""
    import json
    from pathlib import Path

    manifest_path = Path(args.file)

    if not manifest_path.exists():
        logging.error(f"Manifest file not found: {manifest_path}")
        return 1

    try:
        with open(manifest_path) as f:
            manifest = json.load(f)

        # Basic validation
        required_fields = ["version", "dataset_name", "created_at", "files"]
        missing = [f for f in required_fields if f not in manifest]

        if missing:
            logging.error(f"Missing required fields: {missing}")
            return 1

        files = manifest.get("files", {})
        if not files:
            logging.error("No files in manifest")
            return 1

        # Check required dataset files
        required_files = ["meta/info.json", "meta/tasks.parquet"]
        missing_files = [f for f in required_files if f not in files]

        if missing_files:
            logging.warning(f"Missing standard files: {missing_files}")

        print(f"Manifest: {manifest.get('dataset_name', 'unknown')}")
        print(f"Version: {manifest.get('version', 'unknown')}")
        print(f"Files: {len(files)}")
        print(f"Created: {manifest.get('created_at', 'unknown')}")

        if "expires_at" in manifest:
            print(f"Expires: {manifest['expires_at']}")

        if "metadata" in manifest:
            meta = manifest["metadata"]
            if "total_size_bytes" in meta:
                size_gb = meta["total_size_bytes"] / (1024**3)
                print(f"Total size: {size_gb:.2f} GB")

        # Validate storage section
        if "storage" in manifest:
            storage = manifest["storage"]
            if not isinstance(storage, dict):
                logging.error("'storage' must be a dictionary")
                return 1

            backends = storage.get("backends")
            if not isinstance(backends, dict):
                logging.error("'storage' section missing valid 'backends'")
                return 1

            default_name = storage.get("default")
            if default_name and default_name not in backends:
                logging.error(
                    f"Default backend '{default_name}' not found in backends"
                )
                return 1

            print(f"\nStorage backends: {len(backends)}")
            for name, config in backends.items():
                bt = config.get("backend_type", "unknown")
                is_default = " (default)" if name == default_name else ""
                print(f"  - {name}: {bt}{is_default}")

        print("\nValidation passed!")
        return 0

    except json.JSONDecodeError as e:
        logging.error(f"Invalid JSON: {e}")
        return 1
    except Exception as e:
        logging.error(f"Validation failed: {e}")
        return 1


def main() -> int:
    """Main entry point for CLI."""
    parser = argparse.ArgumentParser(
        description="altio manifest management tool",
        prog="altio-manifest",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable verbose output",
    )

    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # Generate from S3
    s3_parser = subparsers.add_parser(
        "generate-s3",
        help="Generate manifest from S3 dataset",
    )
    s3_parser.add_argument("--bucket", "-b", required=True, help="S3 bucket name")
    s3_parser.add_argument(
        "--dataset-path",
        "-d",
        required=True,
        help="Dataset path (e.g., datasets/pusht)",
    )
    s3_parser.add_argument(
        "--output",
        "-o",
        default="manifest.json",
        help="Output file path",
    )
    s3_parser.add_argument(
        "--region",
        "-r",
        default="us-east-1",
        help="AWS region",
    )
    s3_parser.add_argument(
        "--no-size",
        action="store_true",
        help="Don't include file sizes",
    )
    s3_parser.add_argument(
        "--no-etag",
        action="store_true",
        help="Don't include ETags",
    )
    s3_parser.set_defaults(func=cmd_generate_s3)

    # Generate from local
    local_parser = subparsers.add_parser(
        "generate-local",
        help="Generate manifest from local directory",
    )
    local_parser.add_argument("path", help="Dataset directory path")
    local_parser.add_argument(
        "--output",
        "-o",
        default="manifest.json",
        help="Output file path",
    )
    local_parser.add_argument(
        "--base-url",
        help="Base URL for files (for S3 upload)",
    )
    local_parser.add_argument(
        "--no-size",
        action="store_true",
        help="Don't include file sizes",
    )
    local_parser.set_defaults(func=cmd_generate_local)

    # Generate presigned
    presigned_parser = subparsers.add_parser(
        "generate-presigned",
        help="Generate manifest with presigned URLs",
    )
    presigned_parser.add_argument("--bucket", "-b", required=True, help="S3 bucket")
    presigned_parser.add_argument(
        "--dataset-path",
        "-d",
        required=True,
        help="Dataset path",
    )
    presigned_parser.add_argument(
        "--output",
        "-o",
        default="manifest_presigned.json",
        help="Output file",
    )
    presigned_parser.add_argument(
        "--expiration",
        "-e",
        type=int,
        default=3600,
        help="URL expiration in seconds",
    )
    presigned_parser.add_argument(
        "--region",
        "-r",
        default="us-east-1",
        help="AWS region",
    )
    presigned_parser.set_defaults(func=cmd_generate_presigned)

    # Validate
    validate_parser = subparsers.add_parser(
        "validate",
        help="Validate a manifest file",
    )
    validate_parser.add_argument("file", help="Manifest file to validate")
    validate_parser.set_defaults(func=cmd_validate)

    args = parser.parse_args()

    setup_logging(args.verbose)

    if not args.command:
        parser.print_help()
        return 1

    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
