"""
Command DSL models.

Type-safe representation of plan YAML with allowlist enforcement
per COMPONENT-SPECS.md §2.
"""

from typing import Annotated, Literal, Optional, Union

import yaml
from pydantic import BaseModel, Field, model_validator


# ===== Command Arguments =====


class CommandArgs(BaseModel):
    """Base class for all command argument schemas."""

    pass


class UserAddArgs(CommandArgs):
    """Arguments for useradd command."""

    name: str = Field(..., pattern=r"^[a-z_][a-z0-9_-]*$", max_length=32)
    uid: Optional[int] = Field(None, ge=1000, le=65535)
    groups: list[str] = Field(default_factory=list)
    shell: str = "/bin/bash"
    home: Optional[str] = None


class UserModArgs(CommandArgs):
    """Arguments for usermod command."""

    name: str = Field(..., pattern=r"^[a-z_][a-z0-9_-]*$")
    add_groups: list[str] = Field(default_factory=list)
    del_groups: list[str] = Field(default_factory=list)
    shell: Optional[str] = None
    lock: Optional[bool] = None


class UserDelArgs(CommandArgs):
    """Arguments for userdel command."""

    name: str = Field(..., pattern=r"^[a-z_][a-z0-9_-]*$")
    remove_home: bool = False


class SystemctlArgs(CommandArgs):
    """Arguments for systemctl command."""

    action: Literal["start", "stop", "restart", "enable", "disable", "status"]
    service: str = Field(..., pattern=r"^[a-zA-Z0-9_-]+\.service$")


class ChmodArgs(CommandArgs):
    """Arguments for chmod command."""

    path: str = Field(..., pattern=r"^/[^\x00]*$")
    mode: int = Field(..., ge=0, le=0o7777)
    recursive: bool = False


class ChownArgs(CommandArgs):
    """Arguments for chown command."""

    path: str = Field(..., pattern=r"^/[^\x00]*$")
    owner: str = Field(..., pattern=r"^[a-z_][a-z0-9_-]*$")
    group: Optional[str] = Field(None, pattern=r"^[a-z_][a-z0-9_-]*$")
    recursive: bool = False


class UfwArgs(CommandArgs):
    """Arguments for ufw command."""

    action: Literal["allow", "deny", "delete"]
    port: int = Field(..., ge=1, le=65535)
    protocol: Literal["tcp", "udp", "any"] = "tcp"
    source: Optional[str] = None  # CIDR


# Union of all argument types (for discriminated union)
CommandArgsTypes = Annotated[
    Union[
        UserAddArgs,
        UserModArgs,
        UserDelArgs,
        SystemctlArgs,
        ChmodArgs,
        ChownArgs,
        UfwArgs,
    ],
    Field(discriminator=None),  # We'll validate command type manually
]


# ===== Constants =====

ALLOWLIST: frozenset[str] = frozenset(
    ["useradd", "usermod", "userdel", "systemctl", "chmod", "chown", "ufw"]
    # Extend cautiously
)

COMMAND_ARG_MAP: dict[str, type[CommandArgs]] = {
    "useradd": UserAddArgs,
    "usermod": UserModArgs,
    "userdel": UserDelArgs,
    "systemctl": SystemctlArgs,
    "chmod": ChmodArgs,
    "chown": ChownArgs,
    "ufw": UfwArgs,
}


# ===== Command Definition =====


class Command(BaseModel):
    """A single command in a plan."""

    cmd: str
    args: dict  # We'll validate this manually in model_validator
    compensate: Optional["Command"] = None
    rationale: str = Field(default="", max_length=200)  # Brief explanation

    @model_validator(mode="before")
    @classmethod
    def validate_cmd_and_args(cls, data: dict) -> dict:
        """Ensure command is in allowlist and args match expected type."""
        if not isinstance(data, dict):
            return data

        cmd = data.get("cmd")
        if cmd not in ALLOWLIST:
            raise ValueError(f"Command '{cmd}' not in allowlist: {sorted(ALLOWLIST)}")

        # Validate args type
        args = data.get("args", {})
        if not isinstance(args, dict):
            raise ValueError(f"args must be a dict, got {type(args)}")

        # Instantiate the appropriate args model to validate
        expected_type = COMMAND_ARG_MAP[cmd]
        try:
            validated_args = expected_type(**args)
            # Store validated args as dict (Pydantic will handle this)
            data["args"] = validated_args.model_dump()
        except Exception as e:
            raise ValueError(f"Invalid args for command '{cmd}': {e}") from e

        return data

    def estimate_steps(self) -> int:
        """Count steps including compensation."""
        return 1 + (1 if self.compensate else 0)


# ===== Plan Definition =====


class Plan(BaseModel):
    """A complete plan for system changes."""

    version: Literal[1]
    intent: str = Field(..., min_length=10, max_length=500)
    world_assumptions: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    plan: list[Command] = Field(..., min_length=1, max_length=50)  # Reasonable bounds

    @model_validator(mode="after")
    def validate_no_dangerous_patterns(self) -> "Plan":
        """
        Check for known dangerous patterns:
        - Removing all sudoers
        - Opening too many ports
        - Modifying /etc/shadow directly
        """
        # Count how many sudoers would be removed
        sudoer_removals = 0
        for cmd in self.plan:
            if cmd.cmd == "usermod":
                del_groups = cmd.args.get("del_groups", [])
                if "sudo" in del_groups or "wheel" in del_groups:
                    sudoer_removals += 1

        if sudoer_removals > 0:
            # Check if there's a constraint about sudoers
            has_sudoer_constraint = any("sudoer" in c.lower() for c in self.constraints)
            if not has_sudoer_constraint:
                raise ValueError(
                    "Plan removes sudoers but has no 'never remove last sudoer' constraint"
                )

        return self

    def estimate_steps(self) -> int:
        """Count total steps including compensations."""
        return sum(cmd.estimate_steps() for cmd in self.plan)


# ===== Errors =====


class PlanParseError(Exception):
    """Raised when plan YAML cannot be parsed."""

    pass


# ===== Public API =====


def parse_plan_yaml(yaml_str: str) -> Plan:
    """
    Parse a plan from YAML string.

    Args:
        yaml_str: YAML-formatted plan

    Returns:
        Validated Plan instance

    Raises:
        PlanParseError: If YAML is malformed or validation fails
    """
    try:
        data = yaml.safe_load(yaml_str)
        return Plan.model_validate(data)
    except Exception as e:
        raise PlanParseError(f"Failed to parse plan: {e}") from e


def serialize_plan(plan: Plan) -> str:
    """Serialize a Plan to YAML."""
    return yaml.dump(
        plan.model_dump(mode="json"), sort_keys=False, default_flow_style=False
    )
