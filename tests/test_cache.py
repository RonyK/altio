"""Tests for local cache."""

from pathlib import Path

import pytest

from altio.cache.local import LocalCache


class TestLocalCache:
    """Tests for LocalCache."""

    @pytest.fixture
    def cache(self, tmp_path: Path):
        """Create a temporary cache."""
        cache = LocalCache(tmp_path / "cache", max_size_gb=0.001)  # 1MB
        yield cache
        cache.close()

    def test_put_and_get(self, cache: LocalCache):
        """Test storing and retrieving data."""
        cache.put("test/file.txt", b"hello world")
        result = cache.get("test/file.txt")
        assert result == b"hello world"

    def test_get_missing(self, cache: LocalCache):
        """Test getting non-cached item returns None."""
        result = cache.get("nonexistent/file.txt")
        assert result is None

    def test_has(self, cache: LocalCache):
        """Test checking if item is cached."""
        assert cache.has("test.txt") is False
        cache.put("test.txt", b"data")
        assert cache.has("test.txt") is True

    def test_contains(self, cache: LocalCache):
        """Test 'in' operator."""
        cache.put("test.txt", b"data")
        assert "test.txt" in cache
        assert "other.txt" not in cache

    def test_delete(self, cache: LocalCache):
        """Test deleting cached item."""
        cache.put("test.txt", b"data")
        assert cache.has("test.txt") is True

        deleted = cache.delete("test.txt")
        assert deleted is True
        assert cache.has("test.txt") is False

    def test_delete_nonexistent(self, cache: LocalCache):
        """Test deleting non-cached item."""
        deleted = cache.delete("nonexistent.txt")
        assert deleted is False

    def test_clear(self, cache: LocalCache):
        """Test clearing all cached data."""
        cache.put("file1.txt", b"data1")
        cache.put("file2.txt", b"data2")
        assert cache.count >= 2

        cache.clear()
        assert cache.has("file1.txt") is False
        assert cache.has("file2.txt") is False

    def test_metadata(self, cache: LocalCache):
        """Test storing and retrieving metadata."""
        metadata = {"etag": "abc123", "size": 100}
        cache.put("test.txt", b"data", metadata=metadata)

        retrieved = cache.get_metadata("test.txt")
        assert retrieved == metadata

    def test_is_valid_with_etag(self, cache: LocalCache):
        """Test cache validation with ETag."""
        cache.put("test.txt", b"data", metadata={"etag": "abc123"})

        assert cache.is_valid("test.txt", etag="abc123") is True
        assert cache.is_valid("test.txt", etag="different") is False

    def test_is_valid_without_etag(self, cache: LocalCache):
        """Test cache validation without ETag."""
        cache.put("test.txt", b"data")
        assert cache.is_valid("test.txt") is True

    def test_stats(self, cache: LocalCache):
        """Test getting cache statistics."""
        cache.put("test.txt", b"some data here")
        stats = cache.stats()

        assert "size_bytes" in stats
        assert "size_gb" in stats
        assert "count" in stats
        assert "directory" in stats
        assert stats["size_bytes"] > 0

    def test_context_manager(self, tmp_path: Path):
        """Test using cache as context manager."""
        with LocalCache(tmp_path / "cache2") as cache:
            cache.put("test.txt", b"data")
            assert cache.get("test.txt") == b"data"
