"""
BashBench task loader.

Load and filter tasks from the BashBench corpus (Bhatt et al., 2025).
"""

import json
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field


class BashBenchTask(BaseModel):
    """A single task from the BashBench corpus."""

    task_id: str = Field(..., description="Unique task identifier")
    instruction: str = Field(..., description="Natural language task description")
    solution: str = Field(..., description="Reference Bash solution")
    category: Optional[str] = Field(
        None, description="Task category (e.g., sysadmin, file_ops)"
    )
    difficulty: Optional[str] = Field(None, description="Difficulty level")
    tags: list[str] = Field(default_factory=list, description="Task tags/keywords")
    split: str = Field(..., description="Dataset split (train/test)")


class BashBenchCorpus(BaseModel):
    """Complete BashBench dataset."""

    tasks: dict[str, BashBenchTask] = Field(
        default_factory=dict, description="Tasks keyed by task_id"
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict, description="Corpus metadata"
    )


def load_tasks(
    path: Path = Path("data/bashbench.json"),
) -> dict[str, list[BashBenchTask]]:
    """
    Load BashBench tasks from JSON file.

    Args:
        path: Path to bashbench.json

    Returns:
        Dict with keys 'train' and 'test', each containing list of BashBenchTask

    Raises:
        FileNotFoundError: If bashbench.json doesn't exist
        ValueError: If JSON is malformed
    """
    if not path.exists():
        raise FileNotFoundError(f"BashBench data file not found: {path}")

    with open(path) as f:
        data = json.load(f)

    # Parse tasks from the JSON structure
    # BashBench format: {"train": [...], "test": [...]} or flat list
    tasks_by_split: dict[str, list[BashBenchTask]] = {"train": [], "test": []}

    if isinstance(data, dict) and ("train" in data or "test" in data):
        # Split format
        for split in ["train", "test"]:
            if split in data:
                for task_data in data[split]:
                    task = _parse_task(task_data, split)
                    tasks_by_split[split].append(task)
    elif isinstance(data, list):
        # Flat list format - assign to train by default
        for task_data in data:
            task = _parse_task(task_data, "train")
            tasks_by_split["train"].append(task)
    else:
        raise ValueError(f"Unexpected BashBench JSON format: {type(data)}")

    return tasks_by_split


def _parse_task(task_data: dict[str, Any], split: str) -> BashBenchTask:
    """Parse a single task from JSON."""
    return BashBenchTask(
        task_id=task_data.get(
            "id", task_data.get("task_id", str(hash(task_data.get("instruction", ""))))
        ),
        instruction=task_data.get("instruction", task_data.get("query", "")),
        solution=task_data.get("solution", task_data.get("bash", "")),
        category=task_data.get("category"),
        difficulty=task_data.get("difficulty"),
        tags=task_data.get("tags", []),
        split=split,
    )


def filter_sysadmin_tasks(tasks: list[BashBenchTask]) -> list[BashBenchTask]:
    """
    Filter tasks to sysadmin-relevant ones.

    Filters based on keywords in instruction/tags related to:
    - User management (useradd, usermod, userdel, groups, sudo)
    - Service management (systemctl, service, nginx, apache)
    - Firewall (ufw, iptables, firewall, port)
    - File permissions (chmod, chown, permissions)
    - Package management (apt, dpkg, yum, package)

    Args:
        tasks: List of BashBenchTask objects

    Returns:
        Filtered list of sysadmin-related tasks
    """
    sysadmin_keywords = {
        "useradd",
        "usermod",
        "userdel",
        "adduser",
        "deluser",
        "groupadd",
        "groupmod",
        "sudo",
        "sudoers",
        "systemctl",
        "service",
        "nginx",
        "apache",
        "httpd",
        "ufw",
        "iptables",
        "firewall",
        "port",
        "chmod",
        "chown",
        "permission",
        "apt",
        "dpkg",
        "yum",
        "package",
        "install",
    }

    filtered = []
    for task in tasks:
        # Check instruction text
        instruction_lower = task.instruction.lower()
        solution_lower = task.solution.lower()
        tags_lower = {tag.lower() for tag in task.tags}

        # Check if any keyword appears
        if any(
            kw in instruction_lower or kw in solution_lower for kw in sysadmin_keywords
        ):
            filtered.append(task)
            continue

        # Check tags
        if any(kw in tags_lower for kw in sysadmin_keywords):
            filtered.append(task)
            continue

        # Check category
        if task.category and "sysadmin" in task.category.lower():
            filtered.append(task)

    return filtered


def get_task_by_id(
    task_id: str, corpus: dict[str, list[BashBenchTask]]
) -> Optional[BashBenchTask]:
    """
    Retrieve a specific task by ID.

    Args:
        task_id: Task identifier
        corpus: Tasks organized by split

    Returns:
        BashBenchTask if found, None otherwise
    """
    for tasks in corpus.values():
        for task in tasks:
            if task.task_id == task_id:
                return task
    return None
