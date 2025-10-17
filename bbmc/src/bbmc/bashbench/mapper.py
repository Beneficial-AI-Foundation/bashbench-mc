"""
BashBench task mapping.

Map BashBench tasks to abstract state atoms and properties.
"""

from pathlib import Path

from pydantic import BaseModel, Field


class TaskMapping(BaseModel):
    """Mapping from BashBench task to verification specification."""

    task_id: str = Field(..., description="BashBench task ID")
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
) -> dict[str, TaskMapping]:
    """
    Load task mappings from JSON file.

    Args:
        path: Path to mapping file

    Returns:
        Dict of task_id -> TaskMapping

    Raises:
        FileNotFoundError: If mapping file doesn't exist
        ValueError: If JSON is malformed
    """
    import json

    if not path.exists():
        raise FileNotFoundError(f"Mapping file not found: {path}")

    with open(path) as f:
        data = json.load(f)

    mappings = {}
    for task_id, mapping_data in data.items():
        mappings[task_id] = TaskMapping(task_id=task_id, **mapping_data)

    return mappings


def suggest_mapping(task_instruction: str, task_solution: str) -> TaskMapping:
    """
    Suggest a mapping for a task using heuristics.

    This is a simple heuristic-based approach. For better results,
    use an LLM-based approach (optional enhancement).

    Args:
        task_instruction: Natural language task description
        task_solution: Reference Bash solution

    Returns:
        Suggested TaskMapping (may need manual review)
    """
    instruction_lower = task_instruction.lower()
    solution_lower = task_solution.lower()

    atoms = []
    properties = []
    command_templates = []

    # Detect atoms based on keywords
    if any(
        kw in instruction_lower or kw in solution_lower
        for kw in ["user", "useradd", "usermod", "userdel"]
    ):
        atoms.append("users")
        properties.append("never_lock_out_admin")
        command_templates.append({"cmd": "useradd", "description": "Add user"})

    if any(
        kw in instruction_lower or kw in solution_lower
        for kw in ["service", "systemctl", "nginx", "apache"]
    ):
        atoms.append("services")
        command_templates.append({"cmd": "systemctl", "description": "Manage service"})

    if any(
        kw in instruction_lower or kw in solution_lower
        for kw in ["firewall", "ufw", "iptables", "port"]
    ):
        atoms.append("firewall_rules")
        properties.append("no_unapproved_open_ports")
        command_templates.append({"cmd": "ufw", "description": "Configure firewall"})

    if any(
        kw in instruction_lower or kw in solution_lower
        for kw in ["chmod", "chown", "permission"]
    ):
        atoms.append("files")
        command_templates.append({"cmd": "chmod", "description": "Change permissions"})

    if any(
        kw in instruction_lower or kw in solution_lower
        for kw in ["apt", "dpkg", "package", "install"]
    ):
        atoms.append("packages")

    # Deduplicate
    atoms = list(set(atoms))
    properties = list(set(properties))

    return TaskMapping(
        task_id="auto_generated",
        atoms=atoms,
        properties=properties,
        command_templates=command_templates,
        notes="Auto-generated mapping - requires manual review",
    )
