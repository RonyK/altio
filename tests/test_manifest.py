"""Tests for manifest loader."""

import json
from pathlib import Path

import pytest
import responses

from altio.manifest.loader import ManifestLoader


class TestManifestLoader:
    """Tests for ManifestLoader."""

    @pytest.fixture
    def sample_manifest(self) -> dict:
        """Sample manifest data."""
        return {
            "version": "1.0",
            "dataset_name": "test_dataset",
            "created_at": "2024-01-15T10:30:00Z",
            "base_url": "https://bucket.s3.amazonaws.com/datasets/test",
            "files": {
                "meta/info.json": {
                    "url": "https://bucket.s3.amazonaws.com/datasets/test/meta/info.json",
                    "size": 1024,
                    "type": "metadata",
                },
                "meta/tasks.parquet": {
                    "url": "https://bucket.s3.amazonaws.com/datasets/test/meta/tasks.parquet",
                    "size": 2048,
                    "type": "metadata",
                },
                "data/chunk-000/file-000.parquet": {
                    "url": "https://bucket.s3.amazonaws.com/datasets/test/data/chunk-000/file-000.parquet",
                    "size": 10240,
                    "type": "data",
                },
            },
            "metadata": {
                "total_files": 3,
                "total_size_bytes": 13312,
            },
        }

    @pytest.fixture
    def manifest_file(self, tmp_path: Path, sample_manifest: dict) -> Path:
        """Create a manifest file."""
        manifest_path = tmp_path / "manifest.json"
        manifest_path.write_text(json.dumps(sample_manifest))
        return manifest_path

    def test_load_from_dict(self, sample_manifest: dict):
        """Test loading from dictionary."""
        loader = ManifestLoader(manifest_dict=sample_manifest)
        assert loader._loaded is True
        assert loader.dataset_name == "test_dataset"
        assert loader.total_files == 3

    def test_load_from_file(self, manifest_file: Path):
        """Test loading from local file."""
        loader = ManifestLoader(manifest_path=manifest_file)
        manifest = loader.load()

        assert manifest["version"] == "1.0"
        assert loader.dataset_name == "test_dataset"

    def test_get_file_url(self, sample_manifest: dict):
        """Test getting file URL."""
        loader = ManifestLoader(manifest_dict=sample_manifest)
        url = loader.get_file_url("meta/info.json")
        assert url == "https://bucket.s3.amazonaws.com/datasets/test/meta/info.json"

    def test_get_file_url_from_base_url(self, sample_manifest: dict):
        """Test falling back to base_url for unlisted files."""
        loader = ManifestLoader(manifest_dict=sample_manifest)
        url = loader.get_file_url("meta/stats.json")  # Not in files dict
        assert url == "https://bucket.s3.amazonaws.com/datasets/test/meta/stats.json"

    def test_get_file_url_not_found(self):
        """Test FileNotFoundError when no URL available."""
        manifest = {"version": "1.0", "files": {}}
        loader = ManifestLoader(manifest_dict=manifest)
        with pytest.raises(FileNotFoundError):
            loader.get_file_url("nonexistent.txt")

    def test_list_files(self, sample_manifest: dict):
        """Test listing all files."""
        loader = ManifestLoader(manifest_dict=sample_manifest)
        files = loader.list_files()
        assert len(files) == 3
        assert "meta/info.json" in files

    def test_list_files_with_pattern(self, sample_manifest: dict):
        """Test listing files with pattern."""
        loader = ManifestLoader(manifest_dict=sample_manifest)
        files = loader.list_files(pattern="meta/*.json")
        assert len(files) == 1
        assert "meta/info.json" in files

    def test_list_files_by_type(self, sample_manifest: dict):
        """Test listing files by type."""
        loader = ManifestLoader(manifest_dict=sample_manifest)
        metadata_files = loader.get_files_by_type("metadata")
        assert len(metadata_files) == 2

        data_files = loader.get_files_by_type("data")
        assert len(data_files) == 1

    def test_get_file_info(self, sample_manifest: dict):
        """Test getting file info."""
        loader = ManifestLoader(manifest_dict=sample_manifest)
        info = loader.get_file_info("meta/info.json")
        assert info["size"] == 1024
        assert info["type"] == "metadata"

    def test_is_expired_not_set(self, sample_manifest: dict):
        """Test is_expired when expires_at not set."""
        loader = ManifestLoader(manifest_dict=sample_manifest)
        assert loader.is_expired() is False

    def test_is_expired_past(self, sample_manifest: dict):
        """Test is_expired with past expiration."""
        sample_manifest["expires_at"] = "2020-01-01T00:00:00Z"
        loader = ManifestLoader(manifest_dict=sample_manifest)
        assert loader.is_expired() is True

    def test_is_expired_future(self, sample_manifest: dict):
        """Test is_expired with future expiration."""
        sample_manifest["expires_at"] = "2099-12-31T23:59:59Z"
        loader = ManifestLoader(manifest_dict=sample_manifest)
        assert loader.is_expired() is False

    def test_properties(self, sample_manifest: dict):
        """Test property accessors."""
        loader = ManifestLoader(manifest_dict=sample_manifest)
        assert loader.version == "1.0"
        assert loader.dataset_name == "test_dataset"
        assert loader.created_at == "2024-01-15T10:30:00Z"
        assert loader.total_files == 3
        assert loader.total_size_bytes == 13312

    @responses.activate
    def test_load_from_url(self, sample_manifest: dict):
        """Test loading manifest from URL."""
        url = "https://example.com/manifest.json"
        responses.add(
            responses.GET,
            url,
            json=sample_manifest,
            status=200,
        )

        loader = ManifestLoader(manifest_url=url)
        loader.load()

        assert loader.dataset_name == "test_dataset"
        assert loader.total_files == 3

    def test_no_source_error(self):
        """Test error when no source provided."""
        loader = ManifestLoader()
        with pytest.raises(ValueError, match="No manifest source"):
            loader.load()
