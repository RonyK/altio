"""Tests for HTTP URL backend."""

import pytest
import responses

from altio.backends.http_url import HttpUrlBackend, RemoteFileObject


class TestHttpUrlBackend:
    """Tests for HttpUrlBackend."""

    @pytest.fixture
    def sample_manifest(self) -> dict:
        """Sample manifest data."""
        return {
            "version": "1.0",
            "dataset_name": "test",
            "base_url": "https://bucket.s3.amazonaws.com/test",
            "files": {
                "meta/info.json": {
                    "url": "https://bucket.s3.amazonaws.com/test/meta/info.json",
                    "size": 16,
                    "type": "metadata",
                },
                "data/file.parquet": {
                    "url": "https://bucket.s3.amazonaws.com/test/data/file.parquet",
                    "size": 1024,
                    "type": "data",
                },
            },
        }

    def test_init_with_manifest_dict(self, sample_manifest: dict):
        """Test initialization with manifest dictionary."""
        backend = HttpUrlBackend(manifest_dict=sample_manifest)
        assert backend.manifest == sample_manifest

    def test_init_with_base_url(self):
        """Test initialization with base URL."""
        backend = HttpUrlBackend(base_url="https://example.com/data")
        assert backend.base_url == "https://example.com/data"

    def test_init_no_source_error(self):
        """Test error when no source provided."""
        with pytest.raises(ValueError, match="is required"):
            HttpUrlBackend()

    @responses.activate
    def test_read_bytes(self, sample_manifest: dict):
        """Test reading file contents."""
        responses.add(
            responses.GET,
            "https://bucket.s3.amazonaws.com/test/meta/info.json",
            body=b'{"name": "test"}',
            status=200,
        )

        backend = HttpUrlBackend(manifest_dict=sample_manifest)
        data = backend.read_bytes("meta/info.json")
        assert data == b'{"name": "test"}'

    @responses.activate
    def test_read_bytes_with_range(self, sample_manifest: dict):
        """Test reading with byte range."""
        responses.add(
            responses.GET,
            "https://bucket.s3.amazonaws.com/test/meta/info.json",
            body=b'{"name',
            status=206,
        )

        backend = HttpUrlBackend(manifest_dict=sample_manifest)
        data = backend.read_bytes("meta/info.json", byte_range=(0, 5))

        # Verify Range header was sent
        assert responses.calls[0].request.headers["Range"] == "bytes=0-5"

    @responses.activate
    def test_read_bytes_not_found(self, sample_manifest: dict):
        """Test FileNotFoundError for 404."""
        responses.add(
            responses.GET,
            "https://bucket.s3.amazonaws.com/test/meta/info.json",
            status=404,
        )

        backend = HttpUrlBackend(manifest_dict=sample_manifest)
        with pytest.raises(FileNotFoundError):
            backend.read_bytes("meta/info.json")

    @responses.activate
    def test_read_bytes_permission_denied(self, sample_manifest: dict):
        """Test PermissionError for 403."""
        responses.add(
            responses.GET,
            "https://bucket.s3.amazonaws.com/test/meta/info.json",
            status=403,
        )

        backend = HttpUrlBackend(manifest_dict=sample_manifest)
        with pytest.raises(PermissionError):
            backend.read_bytes("meta/info.json")

    def test_list_files(self, sample_manifest: dict):
        """Test listing files from manifest."""
        backend = HttpUrlBackend(manifest_dict=sample_manifest)
        files = backend.list_files(prefix="meta/")
        assert "meta/info.json" in files

    def test_list_files_with_pattern(self, sample_manifest: dict):
        """Test listing files with pattern."""
        backend = HttpUrlBackend(manifest_dict=sample_manifest)
        files = backend.list_files(prefix="", pattern="*.parquet")
        assert "data/file.parquet" in files
        assert "meta/info.json" not in files

    def test_list_files_no_manifest_error(self):
        """Test error when listing without manifest."""
        backend = HttpUrlBackend(base_url="https://example.com")
        with pytest.raises(NotImplementedError, match="requires a manifest"):
            backend.list_files(prefix="")

    @responses.activate
    def test_exists_true(self, sample_manifest: dict):
        """Test exists returns True for existing file."""
        responses.add(
            responses.HEAD,
            "https://bucket.s3.amazonaws.com/test/meta/info.json",
            status=200,
        )

        backend = HttpUrlBackend(manifest_dict=sample_manifest)
        assert backend.exists("meta/info.json") is True

    @responses.activate
    def test_exists_false(self, sample_manifest: dict):
        """Test exists returns False for missing file."""
        responses.add(
            responses.HEAD,
            "https://bucket.s3.amazonaws.com/test/missing.txt",
            status=404,
        )

        backend = HttpUrlBackend(manifest_dict=sample_manifest)
        assert backend.exists("missing.txt") is False

    def test_get_url(self, sample_manifest: dict):
        """Test getting file URL."""
        backend = HttpUrlBackend(manifest_dict=sample_manifest)
        url = backend.get_url("meta/info.json")
        assert url == "https://bucket.s3.amazonaws.com/test/meta/info.json"

    def test_get_url_from_base_url(self):
        """Test URL generation from base_url."""
        backend = HttpUrlBackend(base_url="https://example.com/data")
        url = backend.get_url("file.txt")
        assert url == "https://example.com/data/file.txt"

    def test_get_metadata_from_manifest(self, sample_manifest: dict):
        """Test getting metadata from manifest."""
        backend = HttpUrlBackend(manifest_dict=sample_manifest)
        meta = backend.get_metadata("meta/info.json")
        assert meta["size"] == 16
        assert meta["type"] == "metadata"

    def test_is_expired_false(self, sample_manifest: dict):
        """Test is_expired returns False when no expiration."""
        backend = HttpUrlBackend(manifest_dict=sample_manifest)
        assert backend.is_expired() is False

    def test_is_expired_true(self, sample_manifest: dict):
        """Test is_expired returns True for past expiration."""
        sample_manifest["expires_at"] = "2020-01-01T00:00:00Z"
        backend = HttpUrlBackend(manifest_dict=sample_manifest)
        assert backend.is_expired() is True


class TestRemoteFileObject:
    """Tests for RemoteFileObject."""

    @responses.activate
    def test_size(self):
        """Test getting file size via HEAD."""
        responses.add(
            responses.HEAD,
            "https://example.com/file.bin",
            headers={"Content-Length": "1000"},
            status=200,
        )

        remote = RemoteFileObject("https://example.com/file.bin")
        assert remote.size == 1000

    @responses.activate
    def test_seek_and_tell(self):
        """Test seek and tell operations."""
        responses.add(
            responses.HEAD,
            "https://example.com/file.bin",
            headers={"Content-Length": "1000"},
            status=200,
        )

        remote = RemoteFileObject("https://example.com/file.bin")

        # SEEK_SET
        pos = remote.seek(100)
        assert pos == 100
        assert remote.tell() == 100

        # SEEK_CUR
        pos = remote.seek(50, 1)
        assert pos == 150

        # SEEK_END
        pos = remote.seek(-100, 2)
        assert pos == 900

    @responses.activate
    def test_read(self):
        """Test reading data with Range Request."""
        responses.add(
            responses.HEAD,
            "https://example.com/file.bin",
            headers={"Content-Length": "100"},
            status=200,
        )
        responses.add(
            responses.GET,
            "https://example.com/file.bin",
            body=b"hello",
            status=206,
        )

        remote = RemoteFileObject("https://example.com/file.bin")
        data = remote.read(5)
        assert data == b"hello"
        assert remote.tell() == 5

        # Verify Range header
        assert responses.calls[1].request.headers["Range"] == "bytes=0-4"

    def test_context_manager(self):
        """Test using as context manager."""
        remote = RemoteFileObject("https://example.com/file.bin")
        with remote as f:
            assert f is remote
