"""Caching module for altio.

This module provides local disk caching for downloaded files,
reducing network I/O for frequently accessed data.
"""

from altio.cache.local import LocalCache

__all__ = ["LocalCache"]
