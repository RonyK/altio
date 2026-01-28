"""LeRobot dataset implementation.

This module provides a PyTorch Dataset implementation for loading LeRobot
format datasets from various storage backends.
"""

from __future__ import annotations

import json
import logging
from io import BytesIO
from pathlib import Path
from typing import Any, Callable, Optional

from altio.backends.base import StorageBackend
from altio.cache.local import LocalCache

logger = logging.getLogger(__name__)


def _check_torch_available():
    """Check if torch is available."""
    try:
        import torch  # noqa: F401

        return True
    except ImportError:
        return False


def _check_pandas_available():
    """Check if pandas and pyarrow are available."""
    try:
        import pandas  # noqa: F401
        import pyarrow  # noqa: F401

        return True
    except ImportError:
        return False


class LeRobotDataset:
    """LeRobot dataset loader with pluggable storage backend.

    This class provides a PyTorch Dataset interface for loading LeRobot
    format datasets. It supports various storage backends through the
    StorageBackend abstraction.

    Key Features:
        - Pluggable storage backends (S3, HTTP/URL, Local)
        - Lazy loading for large datasets
        - Local disk caching
        - Episode filtering

    Example:
        >>> from altio.backends import S3Boto3Backend
        >>> from altio.lerobot import LeRobotDataset
        >>>
        >>> backend = S3Boto3Backend(bucket="my-bucket", prefix="datasets/pusht")
        >>> dataset = LeRobotDataset(
        ...     repo_id="pusht",
        ...     storage_backend=backend,
        ...     cache_dir="~/.cache/altio",
        ... )
        >>>
        >>> sample = dataset[0]
        >>> print(sample["observation.state"].shape)

    With PyTorch DataLoader:
        >>> from torch.utils.data import DataLoader
        >>> loader = DataLoader(dataset, batch_size=32, num_workers=4)
        >>> for batch in loader:
        ...     observations = batch["observation.state"]
    """

    def __init__(
        self,
        repo_id: str,
        storage_backend: StorageBackend,
        cache_dir: Optional[str | Path] = None,
        cache_size_gb: float = 50.0,
        episodes: Optional[list[int]] = None,
        image_transforms: Optional[Callable] = None,
    ):
        """Initialize LeRobotDataset.

        Args:
            repo_id: Dataset identifier (e.g., "pusht", "aloha_sim_insertion")
            storage_backend: Storage backend instance for data access
            cache_dir: Local cache directory (default: ~/.cache/altio/{repo_id})
            cache_size_gb: Maximum cache size in gigabytes
            episodes: List of episode indices to load (None for all)
            image_transforms: Optional transform function for images
        """
        if not _check_pandas_available():
            raise ImportError(
                "pandas and pyarrow are required for LeRobotDataset. "
                "Install with: pip install altio[lerobot]"
            )

        self.repo_id = repo_id
        self.storage = storage_backend
        self.episodes_filter = episodes
        self.image_transforms = image_transforms

        # Setup cache
        if cache_dir is None:
            cache_dir = Path.home() / ".cache" / "altio" / repo_id
        self.cache = LocalCache(cache_dir, max_size_gb=cache_size_gb)

        # Metadata placeholders
        self.info: dict[str, Any] = {}
        self.tasks: Any = None  # pandas DataFrame
        self.stats: dict[str, Any] = {}
        self.episodes_df: Any = None  # pandas DataFrame
        self.data: Any = None  # pandas DataFrame

        # Load dataset
        self._load_metadata()
        self._load_dataset()

    def _read_cached(self, path: str) -> bytes:
        """Read file with caching."""
        # Check cache first
        cached = self.cache.get(path)
        if cached is not None:
            return cached

        # Download from storage
        logger.debug(f"Downloading: {path}")
        data = self.storage.read_bytes(path)

        # Store in cache
        self.cache.put(path, data)
        return data

    def _load_metadata(self) -> None:
        """Load dataset metadata files."""
        import pandas as pd
        import pyarrow.parquet as pq

        logger.info("Loading metadata...")

        # info.json
        info_data = self._read_cached("meta/info.json")
        self.info = json.loads(info_data.decode("utf-8"))

        # tasks.parquet
        tasks_data = self._read_cached("meta/tasks.parquet")
        self.tasks = pq.read_table(BytesIO(tasks_data)).to_pandas()

        # stats.json
        try:
            stats_data = self._read_cached("meta/stats.json")
            self.stats = json.loads(stats_data.decode("utf-8"))
        except FileNotFoundError:
            logger.warning("stats.json not found, skipping")
            self.stats = {}

        # Load episodes metadata
        self.episodes_df = self._load_episodes()

        logger.info(
            f"Loaded metadata: {self.info.get('total_episodes', 0)} episodes, "
            f"{self.info.get('total_frames', 0)} frames"
        )

    def _load_episodes(self) -> Any:
        """Load all episode metadata files."""
        import pandas as pd
        import pyarrow.parquet as pq

        # List episode files
        episode_files = self.storage.list_files(
            prefix="meta/episodes/",
            pattern="*.parquet",
        )

        if not episode_files:
            raise FileNotFoundError("No episode files found in meta/episodes/")

        logger.debug(f"Found {len(episode_files)} episode files")

        # Load all episode files
        dfs = []
        for file_path in sorted(episode_files):
            data = self._read_cached(file_path)
            df = pq.read_table(BytesIO(data)).to_pandas()
            dfs.append(df)

        episodes = pd.concat(dfs, ignore_index=True)

        # Remove stats columns if present
        stats_cols = [col for col in episodes.columns if col.startswith("stats/")]
        if stats_cols:
            episodes = episodes.drop(columns=stats_cols)

        return episodes

    def _load_dataset(self) -> None:
        """Load data files with optional episode filtering."""
        import pandas as pd
        import pyarrow.parquet as pq

        logger.info("Loading dataset...")

        # List data files
        data_files = self.storage.list_files(
            prefix="data/",
            pattern="*.parquet",
        )

        if not data_files:
            raise FileNotFoundError("No data files found in data/")

        logger.debug(f"Found {len(data_files)} data files")

        # Filter files if specific episodes requested
        if self.episodes_filter:
            needed_files = self._get_files_for_episodes(self.episodes_filter)
            data_files = [f for f in data_files if f in needed_files]
            logger.debug(f"Filtered to {len(data_files)} files for episodes")

        # Load data files
        dfs = []
        for file_path in sorted(data_files):
            data = self._read_cached(file_path)
            df = pq.read_table(BytesIO(data)).to_pandas()

            # Filter episodes if specified
            if self.episodes_filter:
                df = df[df["episode_index"].isin(self.episodes_filter)]

            if len(df) > 0:
                dfs.append(df)

        if not dfs:
            raise ValueError("No data loaded after filtering")

        self.data = pd.concat(dfs, ignore_index=True)
        logger.info(f"Loaded {len(self.data)} frames")

    def _get_files_for_episodes(self, episode_indices: list[int]) -> set[str]:
        """Get data file paths needed for specified episodes."""
        needed_files = set()

        data_path_template = self.info.get(
            "data_path",
            "data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet",
        )

        for ep_idx in episode_indices:
            if ep_idx >= len(self.episodes_df):
                continue

            ep = self.episodes_df.iloc[ep_idx]

            # Try to get chunk/file indices from episodes_df
            chunk_idx = ep.get("data/chunk_index", 0)
            file_idx = ep.get("data/file_index", 0)

            path = data_path_template.format(
                chunk_index=chunk_idx,
                file_index=file_idx,
            )
            needed_files.add(path)

        return needed_files

    def __len__(self) -> int:
        """Get number of samples."""
        return len(self.data)

    def __getitem__(self, idx: int) -> dict[str, Any]:
        """Get a sample by index.

        Args:
            idx: Sample index

        Returns:
            Dictionary containing observation, action, and metadata
        """
        if not _check_torch_available():
            raise ImportError(
                "torch is required for __getitem__. "
                "Install with: pip install altio[lerobot]"
            )

        import torch

        row = self.data.iloc[idx]
        features = self.info.get("features", {})

        item: dict[str, Any] = {}

        for key in features:
            if key not in row.index:
                continue

            feature_info = features[key]
            value = row[key]

            # Handle different feature types
            dtype = feature_info.get("dtype", "")

            if key in ("index", "episode_index", "frame_index", "task_index"):
                item[key] = torch.tensor(int(value))
            elif key == "timestamp":
                item[key] = torch.tensor(float(value))
            elif dtype in ("video", "image"):
                # Video/image handling would go here
                # For now, skip or handle specially
                pass
            else:
                # Numeric arrays
                if isinstance(value, (list, tuple)):
                    item[key] = torch.tensor(value)
                elif hasattr(value, "__array__"):  # numpy array
                    item[key] = torch.tensor(value)
                else:
                    item[key] = torch.tensor([value])

        # Add task string
        if "task_index" in row.index:
            task_idx = int(row["task_index"])
            if task_idx < len(self.tasks):
                task_row = self.tasks.iloc[task_idx]
                if "task" in task_row.index:
                    item["task"] = task_row["task"]

        return item

    @property
    def num_episodes(self) -> int:
        """Get number of episodes."""
        if self.episodes_filter:
            return len(self.episodes_filter)
        return self.info.get("total_episodes", len(self.episodes_df))

    @property
    def num_frames(self) -> int:
        """Get number of frames."""
        return len(self.data)

    @property
    def fps(self) -> int:
        """Get frames per second."""
        return self.info.get("fps", 30)

    @property
    def features(self) -> dict:
        """Get feature definitions."""
        return self.info.get("features", {})

    def __repr__(self) -> str:
        return (
            f"LeRobotDataset(\n"
            f"  repo_id='{self.repo_id}',\n"
            f"  episodes={self.num_episodes},\n"
            f"  frames={self.num_frames},\n"
            f"  fps={self.fps}\n"
            f")"
        )
