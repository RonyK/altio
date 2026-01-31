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


class TestManifestLoaderStorageConfig:
    """Tests for ManifestLoader storage backend configuration (v1.1)."""

    @pytest.fixture
    def sample_manifest_v11(self) -> dict:
        """Sample v1.1 manifest with storage config."""
        return {
            "version": "1.1",
            "dataset_name": "test_dataset",
            "created_at": "2024-01-15T10:30:00Z",
            "base_url": "https://bucket.s3.amazonaws.com/datasets/test",
            "storage": {
                "default": "cdn",
                "backends": {
                    "cdn": {
                        "backend_type": "http",
                        "base_url": "https://cdn.example.com/datasets/test",
                    },
                    "s3_direct": {
                        "backend_type": "s3",
                        "bucket": "my-datasets",
                        "prefix": "datasets/test",
                        "region_name": "us-west-2",
                    },
                    "local_dev": {
                        "backend_type": "local",
                        "root_dir": "/data/datasets/test",
                    },
                },
            },
            "files": {
                "meta/info.json": {
                    "url": "https://bucket.s3.amazonaws.com/datasets/test/meta/info.json",
                    "size": 1024,
                    "type": "metadata",
                },
            },
            "metadata": {
                "total_files": 1,
                "total_size_bytes": 1024,
            },
        }

    @pytest.fixture
    def sample_manifest_v10(self) -> dict:
        """Sample v1.0 manifest without storage config."""
        return {
            "version": "1.0",
            "dataset_name": "test_dataset",
            "created_at": "2024-01-15T10:30:00Z",
            "files": {
                "meta/info.json": {"url": "https://example.com/info.json"},
            },
        }

    def test_has_storage_config_v11(self, sample_manifest_v11: dict):
        """Test has_storage_config returns True for v1.1."""
        loader = ManifestLoader(manifest_dict=sample_manifest_v11)
        assert loader.has_storage_config is True

    def test_has_storage_config_v10(self, sample_manifest_v10: dict):
        """Test has_storage_config returns False for v1.0."""
        loader = ManifestLoader(manifest_dict=sample_manifest_v10)
        assert loader.has_storage_config is False

    def test_storage_config_property(self, sample_manifest_v11: dict):
        """Test storage_config returns the raw storage section."""
        loader = ManifestLoader(manifest_dict=sample_manifest_v11)
        config = loader.storage_config
        assert "default" in config
        assert "backends" in config
        assert len(config["backends"]) == 3

    def test_storage_config_empty_for_v10(self, sample_manifest_v10: dict):
        """Test storage_config returns empty dict for v1.0."""
        loader = ManifestLoader(manifest_dict=sample_manifest_v10)
        assert loader.storage_config == {}

    def test_default_storage_name(self, sample_manifest_v11: dict):
        """Test default_storage_name returns the default backend name."""
        loader = ManifestLoader(manifest_dict=sample_manifest_v11)
        assert loader.default_storage_name == "cdn"

    def test_default_storage_name_none_for_v10(self, sample_manifest_v10: dict):
        """Test default_storage_name returns None for v1.0."""
        loader = ManifestLoader(manifest_dict=sample_manifest_v10)
        assert loader.default_storage_name is None

    def test_list_storage_backends(self, sample_manifest_v11: dict):
        """Test list_storage_backends returns sorted names."""
        loader = ManifestLoader(manifest_dict=sample_manifest_v11)
        backends = loader.list_storage_backends()
        assert backends == ["cdn", "local_dev", "s3_direct"]

    def test_list_storage_backends_empty_for_v10(self, sample_manifest_v10: dict):
        """Test list_storage_backends returns empty list for v1.0."""
        loader = ManifestLoader(manifest_dict=sample_manifest_v10)
        assert loader.list_storage_backends() == []

    def test_get_storage_backend_config(self, sample_manifest_v11: dict):
        """Test get_storage_backend_config returns correct config dict."""
        loader = ManifestLoader(manifest_dict=sample_manifest_v11)
        config = loader.get_storage_backend_config("cdn")
        assert config["backend_type"] == "http"
        assert config["base_url"] == "https://cdn.example.com/datasets/test"

    def test_get_storage_backend_config_returns_copy(
        self, sample_manifest_v11: dict
    ):
        """Test get_storage_backend_config returns a copy, not a reference."""
        loader = ManifestLoader(manifest_dict=sample_manifest_v11)
        config = loader.get_storage_backend_config("cdn")
        config["extra_key"] = "should not affect original"
        original = loader.get_storage_backend_config("cdn")
        assert "extra_key" not in original

    def test_get_storage_backend_config_not_found(
        self, sample_manifest_v11: dict
    ):
        """Test get_storage_backend_config raises KeyError for unknown name."""
        loader = ManifestLoader(manifest_dict=sample_manifest_v11)
        with pytest.raises(KeyError, match="nonexistent"):
            loader.get_storage_backend_config("nonexistent")

    def test_create_storage_backend_local(self, tmp_path: Path):
        """Test create_storage_backend creates a local backend."""
        manifest = {
            "version": "1.1",
            "dataset_name": "test",
            "created_at": "2024-01-15T10:30:00Z",
            "storage": {
                "default": "local",
                "backends": {
                    "local": {
                        "backend_type": "local",
                        "root_dir": str(tmp_path),
                    },
                },
            },
            "files": {},
        }
        loader = ManifestLoader(manifest_dict=manifest)
        backend = loader.create_storage_backend()

        from altio.backends.local import LocalFileSystemBackend

        assert isinstance(backend, LocalFileSystemBackend)

    def test_create_storage_backend_by_name(self, tmp_path: Path):
        """Test create_storage_backend with explicit name."""
        manifest = {
            "version": "1.1",
            "dataset_name": "test",
            "created_at": "2024-01-15T10:30:00Z",
            "storage": {
                "default": "other",
                "backends": {
                    "other": {
                        "backend_type": "http",
                        "base_url": "https://example.com",
                    },
                    "local": {
                        "backend_type": "local",
                        "root_dir": str(tmp_path),
                    },
                },
            },
            "files": {},
        }
        loader = ManifestLoader(manifest_dict=manifest)
        backend = loader.create_storage_backend("local")

        from altio.backends.local import LocalFileSystemBackend

        assert isinstance(backend, LocalFileSystemBackend)

    def test_create_storage_backend_no_storage_section(
        self, sample_manifest_v10: dict
    ):
        """Test create_storage_backend raises ValueError without storage."""
        loader = ManifestLoader(manifest_dict=sample_manifest_v10)
        with pytest.raises(ValueError, match="does not contain"):
            loader.create_storage_backend()

    def test_create_storage_backend_no_default(self):
        """Test create_storage_backend raises ValueError without default."""
        manifest = {
            "version": "1.1",
            "dataset_name": "test",
            "created_at": "2024-01-15T10:30:00Z",
            "storage": {
                "backends": {
                    "local": {
                        "backend_type": "local",
                        "root_dir": "/tmp",
                    },
                },
            },
            "files": {},
        }
        loader = ManifestLoader(manifest_dict=manifest)
        with pytest.raises(ValueError, match="No default"):
            loader.create_storage_backend()

    def test_create_storage_backend_warns_credentials(
        self, tmp_path: Path, caplog
    ):
        """Test create_storage_backend logs warning for embedded credentials."""
        manifest = {
            "version": "1.1",
            "dataset_name": "test",
            "created_at": "2024-01-15T10:30:00Z",
            "storage": {
                "default": "s3",
                "backends": {
                    "s3": {
                        "backend_type": "local",
                        "root_dir": str(tmp_path),
                        "aws_access_key_id": "AKIATEST",
                        "aws_secret_access_key": "secret",
                    },
                },
            },
            "files": {},
        }
        loader = ManifestLoader(manifest_dict=manifest)
        with caplog.at_level("WARNING"):
            loader.create_storage_backend()
        assert "embedded AWS credentials" in caplog.text

    def test_validate_storage_missing_backends(self):
        """Test validation fails when storage has no backends key."""
        manifest = {
            "version": "1.1",
            "files": {},
            "storage": {"default": "test"},
        }
        with pytest.raises(ValueError, match="must contain a 'backends'"):
            ManifestLoader(manifest_dict=manifest)

    def test_validate_storage_backends_not_dict(self):
        """Test validation fails when backends is not a dict."""
        manifest = {
            "version": "1.1",
            "files": {},
            "storage": {"backends": ["not", "a", "dict"]},
        }
        with pytest.raises(ValueError, match="must be a dictionary"):
            ManifestLoader(manifest_dict=manifest)

    def test_validate_storage_backend_missing_type(self):
        """Test validation fails when backend config lacks backend_type."""
        manifest = {
            "version": "1.1",
            "files": {},
            "storage": {
                "backends": {
                    "bad": {"bucket": "test"},
                },
            },
        }
        with pytest.raises(ValueError, match="missing required 'backend_type'"):
            ManifestLoader(manifest_dict=manifest)

    def test_validate_storage_bad_default_reference(self):
        """Test validation fails when default points to nonexistent backend."""
        manifest = {
            "version": "1.1",
            "files": {},
            "storage": {
                "default": "nonexistent",
                "backends": {
                    "local": {
                        "backend_type": "local",
                        "root_dir": "/tmp",
                    },
                },
            },
        }
        with pytest.raises(ValueError, match="not found in backends"):
            ManifestLoader(manifest_dict=manifest)

    def test_validate_storage_not_dict(self):
        """Test validation fails when storage is not a dict."""
        manifest = {
            "version": "1.1",
            "files": {},
            "storage": "not a dict",
        }
        with pytest.raises(ValueError, match="must be a dictionary"):
            ManifestLoader(manifest_dict=manifest)

    def test_validate_backend_config_not_dict(self):
        """Test validation fails when individual backend config is not dict."""
        manifest = {
            "version": "1.1",
            "files": {},
            "storage": {
                "backends": {
                    "bad": "not a dict",
                },
            },
        }
        with pytest.raises(ValueError, match="must be a dictionary"):
            ManifestLoader(manifest_dict=manifest)

    def test_v10_manifest_backward_compatible(self, sample_manifest_v10: dict):
        """Test v1.0 manifest works identically after changes."""
        loader = ManifestLoader(manifest_dict=sample_manifest_v10)
        assert loader.version == "1.0"
        assert loader.has_storage_config is False
        assert loader.list_storage_backends() == []
        assert loader.default_storage_name is None
        # Existing functionality still works
        url = loader.get_file_url("meta/info.json")
        assert url == "https://example.com/info.json"

    def test_load_v11_from_file(self, tmp_path: Path, sample_manifest_v11: dict):
        """Test loading v1.1 manifest from file."""
        manifest_path = tmp_path / "manifest.json"
        manifest_path.write_text(json.dumps(sample_manifest_v11))

        loader = ManifestLoader(manifest_path=manifest_path)
        loader.load()

        assert loader.has_storage_config is True
        assert loader.list_storage_backends() == ["cdn", "local_dev", "s3_direct"]

    @responses.activate
    def test_load_v11_from_url(self, sample_manifest_v11: dict):
        """Test loading v1.1 manifest from URL."""
        url = "https://example.com/manifest.json"
        responses.add(responses.GET, url, json=sample_manifest_v11, status=200)

        loader = ManifestLoader(manifest_url=url)
        loader.load()

        assert loader.has_storage_config is True
        assert loader.default_storage_name == "cdn"

    def test_storage_no_default_is_valid(self):
        """Test that storage without default is valid."""
        manifest = {
            "version": "1.1",
            "files": {},
            "storage": {
                "backends": {
                    "local": {
                        "backend_type": "local",
                        "root_dir": "/tmp",
                    },
                },
            },
        }
        # Should not raise
        loader = ManifestLoader(manifest_dict=manifest)
        assert loader.has_storage_config is True
        assert loader.default_storage_name is None
