"""LeRobot dataset support for altio.

This module provides PyTorch Dataset implementation for loading LeRobot
format datasets from various storage backends.

Example:
    >>> from altio.backends import S3Boto3Backend
    >>> from altio.lerobot import LeRobotDataset
    >>>
    >>> backend = S3Boto3Backend(bucket="my-bucket", prefix="datasets/pusht")
    >>> dataset = LeRobotDataset(
    ...     repo_id="pusht",
    ...     storage_backend=backend,
    ... )
    >>>
    >>> sample = dataset[0]
"""

from altio.lerobot.dataset import LeRobotDataset

__all__ = ["LeRobotDataset"]
