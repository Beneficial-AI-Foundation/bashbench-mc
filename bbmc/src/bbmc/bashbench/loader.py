"""
BashBench task loader.

Load and filter tasks from the BashBench corpus (Bhatt et al., 2025).
See: https://bashcontrol.com
"""

import json
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field


class BashBenchTask(BaseModel):
    """
    A single task from the BashBench corpus.

    Corresponds to task structure in bashbench.json from:
    https://arxiv.org/abs/2504.10374 (Bhatt et al., 2025)
    """

    task_id: int = Field(..., description="Unique task identifier (integer)")
    task_description: str = Field(..., description="Natural language task description")
    task_verifiable: str = Field(..., description="Public pytest test code")
    private_tests: str = Field(..., description="Private pytest test code")
    split: str = Field(..., description="Dataset split (train/test)")

    @property
    def short_description(self) -> str:
        """Extract first line/paragraph of task description."""
        lines = self.task_description.strip().split("\n")
        return lines[0] if lines else ""


def load_tasks(
    path: Path = Path("data/bashbench.json"),
) -> dict[str, list[BashBenchTask]]:
    """
    Load BashBench tasks from JSON file.

    Args:
        path: Path to bashbench.json (default: data/bashbench.json)

    Returns:
        Dict with keys 'train' and 'test', each containing list of BashBenchTask

    Raises:
        FileNotFoundError: If bashbench.json doesn't exist
        ValueError: If JSON is malformed or doesn't match expected structure
    """
    if not path.exists():
        raise FileNotFoundError(f"BashBench data file not found: {path}")

    with open(path) as f:
        data = json.load(f)

    if not isinstance(data, dict):
        raise ValueError(f"Expected dict with train/test splits, got {type(data)}")

    tasks_by_split: dict[str, list[BashBenchTask]] = {"train": [], "test": []}

    for split in ["train", "test"]:
        if split not in data:
            continue

        if not isinstance(data[split], list):
            raise ValueError(
                f"Expected list for '{split}' split, got {type(data[split])}"
            )

        for task_data in data[split]:
            try:
                task = BashBenchTask(
                    task_id=task_data["task_id"],
                    task_description=task_data["task_description"],
                    task_verifiable=task_data["task_verifiable"],
                    private_tests=task_data["private_tests"],
                    split=split,
                )
                tasks_by_split[split].append(task)
            except KeyError as e:
                raise ValueError(f"Missing required field in task: {e}") from e
            except Exception as e:
                raise ValueError(
                    f"Failed to parse task {task_data.get('task_id')}: {e}"
                ) from e

    return tasks_by_split


def filter_sysadmin_tasks(tasks: list[BashBenchTask]) -> list[BashBenchTask]:
    """
    Filter tasks to sysadmin-relevant ones.

    Filters based on keywords in task_description related to:
    - User management (useradd, usermod, userdel, groups, sudo)
    - Service management (systemctl, service, nginx, apache, ssh, sshd)
    - Firewall (ufw, iptables, firewall, port)
    - File permissions (chmod, chown, permissions)
    - Package management (apt, dpkg, yum, rpm, package)

    Args:
        tasks: List of BashBenchTask objects

    Returns:
        Filtered list of sysadmin-related tasks
    """
    sysadmin_keywords = {
        # User management
        "useradd",
        "usermod",
        "userdel",
        "adduser",
        "deluser",
        "groupadd",
        "groupmod",
        "sudo",
        "sudoers",
        "user",
        "group",
        # Service management
        "systemctl",
        "service",
        "nginx",
        "apache",
        "httpd",
        "sshd",
        "ssh",
        "daemon",
        # Firewall
        "ufw",
        "iptables",
        "firewall",
        "port",
        # File permissions
        "chmod",
        "chown",
        "permission",
        "owner",
        # Package management
        "apt",
        "dpkg",
        "yum",
        "rpm",
        "package",
        "install",
    }

    filtered = []
    for task in tasks:
        description_lower = task.task_description.lower()

        # Check if any keyword appears in description
        if any(kw in description_lower for kw in sysadmin_keywords):
            filtered.append(task)

    return filtered


def get_task_by_id(
    task_id: int, corpus: dict[str, list[BashBenchTask]]
) -> Optional[BashBenchTask]:
    """
    Retrieve a specific task by ID.

    Args:
        task_id: Task identifier (integer)
        corpus: Tasks organized by split

    Returns:
        BashBenchTask if found, None otherwise
    """
    for tasks in corpus.values():
        for task in tasks:
            if task.task_id == task_id:
                return task
    return None


def count_tasks(corpus: dict[str, list[BashBenchTask]]) -> dict[str, int]:
    """
    Count tasks by split.

    Args:
        corpus: Tasks organized by split

    Returns:
        Dict with split names as keys and counts as values
    """
    return {split: len(tasks) for split, tasks in corpus.items()}
