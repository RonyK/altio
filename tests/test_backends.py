"""Tests for storage backends."""

import tempfile
from pathlib import Path

import pytest

from altio.backends.base import StorageBackend
from altio.backends.local import LocalFileSystemBackend
from altio.backends.factory import StorageBackendFactory, StorageConfig


class TestLocalFileSystemBackend:
    """Tests for LocalFileSystemBackend."""

    @pytest.fixture
    def temp_dataset(self, tmp_path: Path):
        """Create a temporary dataset structure."""
        # Create directory structure
        (tmp_path / "meta").mkdir()
        (tmp_path / "data" / "chunk-000").mkdir(parents=True)

        # Create test files
        (tmp_path / "meta" / "info.json").write_text('{"name": "test"}')
        (tmp_path / "meta" / "tasks.parquet").write_bytes(b"parquet_data")
        (tmp_path / "data" / "chunk-000" / "file-000.parquet").write_bytes(
            b"data_content"
        )

        return tmp_path

    def test_read_bytes(self, temp_dataset: Path):
        """Test reading file contents."""
        backend = LocalFileSystemBackend(temp_dataset)
        data = backend.read_bytes("meta/info.json")
        assert data == b'{"name": "test"}'

    def test_read_bytes_with_range(self, temp_dataset: Path):
        """Test reading partial file with byte range."""
        backend = LocalFileSystemBackend(temp_dataset)
        data = backend.read_bytes("meta/info.json", byte_range=(0, 5))
        assert data == b'{"name'

    def test_read_bytes_file_not_found(self, temp_dataset: Path):
        """Test FileNotFoundError for missing file."""
        backend = LocalFileSystemBackend(temp_dataset)
        with pytest.raises(FileNotFoundError):
            backend.read_bytes("nonexistent.txt")

    def test_list_files(self, temp_dataset: Path):
        """Test listing files."""
        backend = LocalFileSystemBackend(temp_dataset)
        files = backend.list_files("meta/")
        assert "meta/info.json" in files
        assert "meta/tasks.parquet" in files

    def test_list_files_with_pattern(self, temp_dataset: Path):
        """Test listing files with glob pattern."""
        backend = LocalFileSystemBackend(temp_dataset)
        files = backend.list_files("data/", "*.parquet")
        assert len(files) == 1
        assert "data/chunk-000/file-000.parquet" in files

    def test_exists(self, temp_dataset: Path):
        """Test file existence check."""
        backend = LocalFileSystemBackend(temp_dataset)
        assert backend.exists("meta/info.json") is True
        assert backend.exists("nonexistent.txt") is False

    def test_get_url(self, temp_dataset: Path):
        """Test URL generation."""
        backend = LocalFileSystemBackend(temp_dataset)
        url = backend.get_url("meta/info.json")
        assert url.startswith("file://")
        assert "meta/info.json" in url

    def test_get_metadata(self, temp_dataset: Path):
        """Test metadata retrieval."""
        backend = LocalFileSystemBackend(temp_dataset)
        meta = backend.get_metadata("meta/info.json")
        assert "size" in meta
        assert meta["size"] == 16  # len('{"name": "test"}')

    def test_open_stream(self, temp_dataset: Path):
        """Test opening file as stream."""
        backend = LocalFileSystemBackend(temp_dataset)
        with backend.open_stream("meta/info.json") as f:
            data = f.read()
        assert data == b'{"name": "test"}'

    def test_path_traversal_prevention(self, temp_dataset: Path):
        """Test that path traversal is blocked."""
        backend = LocalFileSystemBackend(temp_dataset)
        with pytest.raises(ValueError, match="Path traversal"):
            backend.read_bytes("../../../etc/passwd")

    def test_init_nonexistent_path(self):
        """Test initialization with nonexistent path."""
        with pytest.raises(FileNotFoundError):
            LocalFileSystemBackend("/nonexistent/path")


class TestStorageBackendFactory:
    """Tests for StorageBackendFactory."""

    def test_create_local_backend(self, tmp_path: Path):
        """Test creating local backend via factory."""
        config = StorageConfig(
            backend_type="local",
            root_dir=str(tmp_path),
        )
        backend = StorageBackendFactory.create(config)
        assert isinstance(backend, LocalFileSystemBackend)

    def test_create_from_dict(self, tmp_path: Path):
        """Test creating backend from dictionary."""
        config_dict = {
            "backend_type": "local",
            "root_dir": str(tmp_path),
        }
        backend = StorageBackendFactory.create_from_dict(config_dict)
        assert isinstance(backend, LocalFileSystemBackend)

    def test_unsupported_backend_type(self):
        """Test error for unsupported backend type."""
        config = StorageConfig(backend_type="invalid_type")
        with pytest.raises(ValueError, match="Unsupported backend type"):
            StorageBackendFactory.create(config)

    def test_missing_required_params(self):
        """Test error when required params are missing."""
        config = StorageConfig(backend_type="local")  # Missing root_dir
        with pytest.raises(ValueError, match="requires 'root_dir'"):
            StorageBackendFactory.create(config)

    def test_list_backends(self):
        """Test listing available backends."""
        backends = StorageBackendFactory.list_backends()
        assert "s3" in backends
        assert "http" in backends
        assert "local" in backends

    def test_register_custom_backend(self, tmp_path: Path):
        """Test registering a custom backend."""

        class CustomBackend(StorageBackend):
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def read_bytes(self, path, byte_range=None):
                return b""

            def list_files(self, prefix, pattern=None):
                return []

            def exists(self, path):
                return False

            def get_url(self, path):
                return ""

            def get_metadata(self, path):
                return {}

            def open_stream(self, path, mode="rb"):
                raise NotImplementedError

        StorageBackendFactory.register_backend("custom", CustomBackend)
        assert "custom" in StorageBackendFactory.list_backends()
