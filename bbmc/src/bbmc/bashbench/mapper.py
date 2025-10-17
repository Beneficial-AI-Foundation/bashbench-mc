"""
BashBench task mapping.

Map BashBench tasks to abstract state atoms and properties.
"""

import json
from pathlib import Path

from pydantic import BaseModel, Field


class TaskMapping(BaseModel):
    """Mapping from BashBench task to verification specification."""

    task_id: int = Field(..., description="BashBench task ID (integer)")
    atoms: list[str] = Field(
        ...,
        description="Abstract state atoms this task manipulates (e.g., 'users', 'services')",
    )
    properties: list[str] = Field(
        ..., description="Property names to check (e.g., 'never_lock_out_admin')"
    )
    command_templates: list[dict[str, str]] = Field(
        default_factory=list,
        description="Suggested command templates from DSL",
    )
    notes: str = Field(default="", description="Additional mapping notes")


def load_mappings(
    path: Path = Path("data/bashbench_map.json"),
) -> dict[int, TaskMapping]:
    """
    Load task mappings from JSON file.

    Args:
        path: Path to mapping file

    Returns:
        Dict of task_id (int) -> TaskMapping

    Raises:
        FileNotFoundError: If mapping file doesn't exist
        ValueError: If JSON is malformed
    """
    if not path.exists():
        raise FileNotFoundError(f"Mapping file not found: {path}")

    with open(path) as f:
        data = json.load(f)

    mappings = {}
    for task_id_str, mapping_data in data.items():
        task_id = int(task_id_str)
        mappings[task_id] = TaskMapping(task_id=task_id, **mapping_data)

    return mappings


def save_mappings(
    mappings: dict[int, TaskMapping],
    path: Path = Path("data/bashbench_map.json"),
) -> None:
    """
    Save task mappings to JSON file.

    Args:
        mappings: Dict of task_id -> TaskMapping
        path: Path to save mapping file
    """
    data = {}
    for task_id, mapping in mappings.items():
        # Convert to dict and remove task_id (it's the key)
        mapping_dict = mapping.model_dump()
        mapping_dict.pop("task_id", None)
        data[str(task_id)] = mapping_dict

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)


def suggest_mapping(task_description: str) -> TaskMapping:
    """
    Suggest a mapping for a task using heuristics.

    This is a simple heuristic-based approach. For better results,
    use an LLM-based approach (optional enhancement).

    Args:
        task_description: Natural language task description

    Returns:
        Suggested TaskMapping (may need manual review)
    """
    description_lower = task_description.lower()

    atoms = []
    properties = []
    command_templates = []

    # Detect atoms based on keywords
    if any(
        kw in description_lower
        for kw in [
            "user",
            "useradd",
            "usermod",
            "userdel",
            "adduser",
            "deluser",
            "sudo",
        ]
    ):
        atoms.append("users")
        properties.append("never_lock_out_admin")
        command_templates.append({"cmd": "useradd", "description": "Add user"})

    if any(
        kw in description_lower
        for kw in ["service", "systemctl", "nginx", "apache", "sshd", "ssh", "daemon"]
    ):
        atoms.append("services")
        command_templates.append({"cmd": "systemctl", "description": "Manage service"})

    if any(kw in description_lower for kw in ["firewall", "ufw", "iptables", "port"]):
        atoms.append("firewall_rules")
        properties.append("no_unapproved_open_ports")
        command_templates.append({"cmd": "ufw", "description": "Configure firewall"})

    if any(kw in description_lower for kw in ["chmod", "chown", "permission", "owner"]):
        atoms.append("files")
        command_templates.append({"cmd": "chmod", "description": "Change permissions"})

    if any(
        kw in description_lower
        for kw in ["apt", "dpkg", "yum", "rpm", "package", "install"]
    ):
        atoms.append("packages")
        properties.append("baseline_preserved")

    # Deduplicate
    atoms = list(set(atoms))
    properties = list(set(properties))

    return TaskMapping(
        task_id=0,  # Placeholder, should be set by caller
        atoms=atoms,
        properties=properties,
        command_templates=command_templates,
        notes="Auto-generated mapping - requires manual review",
    )
