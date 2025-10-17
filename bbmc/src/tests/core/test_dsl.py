"""Tests for DSL models."""

import pytest

from bbmc.core.dsl import (
    Command,
    Plan,
    SystemctlArgs,
    UserAddArgs,
    parse_plan_yaml,
    serialize_plan,
)


class TestCommandArgs:
    """Tests for command argument models."""

    def test_useradd_args(self):
        """Test UserAddArgs validation."""
        args = UserAddArgs(name="alice", uid=1001, groups=["sudo"])
        assert args.name == "alice"
        assert args.uid == 1001

    def test_useradd_invalid_name(self):
        """Test UserAddArgs with invalid name."""
        with pytest.raises(Exception):  # Pydantic ValidationError
            UserAddArgs(name="INVALID", uid=1001)

    def test_systemctl_args(self):
        """Test SystemctlArgs validation."""
        args = SystemctlArgs(action="restart", service="nginx.service")
        assert args.action == "restart"
        assert args.service == "nginx.service"


class TestCommand:
    """Tests for Command model."""

    def test_valid_command(self):
        """Test creating valid command."""
        cmd = Command(
            cmd="useradd",
            args={"name": "alice", "uid": 1001, "groups": []},
            rationale="Add new user",
        )
        assert cmd.cmd == "useradd"
        assert cmd.args["name"] == "alice"

    def test_command_not_in_allowlist(self):
        """Test command not in allowlist."""
        with pytest.raises(ValueError, match="not in allowlist"):
            Command(cmd="rm", args={})

    def test_command_invalid_args(self):
        """Test command with wrong arg type."""
        with pytest.raises(ValueError, match="Invalid args"):
            Command(cmd="useradd", args={"name": "INVALID"})  # Invalid name pattern

    def test_command_estimate_steps(self):
        """Test step estimation."""
        cmd = Command(cmd="useradd", args={"name": "alice", "groups": []})
        assert cmd.estimate_steps() == 1

        cmd_with_compensate = Command(
            cmd="useradd",
            args={"name": "alice", "groups": []},
            compensate=Command(cmd="userdel", args={"name": "alice"}),
        )
        assert cmd_with_compensate.estimate_steps() == 2


class TestPlan:
    """Tests for Plan model."""

    def test_valid_plan(self):
        """Test creating valid plan."""
        plan = Plan(
            version=1,
            intent="Add user alice with sudo privileges",
            constraints=["never remove last sudoer"],
            plan=[
                Command(
                    cmd="useradd",
                    args={"name": "alice", "groups": ["sudo"]},
                    rationale="Create admin user",
                )
            ],
        )
        assert plan.version == 1
        assert len(plan.plan) == 1

    def test_plan_removes_sudoer_without_constraint(self):
        """Test plan that removes sudoer without constraint."""
        with pytest.raises(ValueError, match="removes sudoers"):
            Plan(
                version=1,
                intent="Remove sudo from alice",
                plan=[
                    Command(
                        cmd="usermod",
                        args={
                            "name": "alice",
                            "add_groups": [],
                            "del_groups": ["sudo"],
                        },
                    )
                ],
            )

    def test_plan_removes_sudoer_with_constraint(self):
        """Test plan that removes sudoer WITH constraint."""
        plan = Plan(
            version=1,
            intent="Remove sudo from alice",
            constraints=["never remove last sudoer"],
            plan=[
                Command(
                    cmd="usermod",
                    args={"name": "alice", "add_groups": [], "del_groups": ["sudo"]},
                )
            ],
        )
        assert len(plan.plan) == 1


class TestPlanParsing:
    """Tests for plan parsing and serialization."""

    def test_parse_valid_yaml(self):
        """Test parsing valid YAML plan."""
        yaml_str = """
version: 1
intent: Add user alice
constraints:
  - never remove last sudoer
plan:
  - cmd: useradd
    args:
      name: alice
      groups:
        - sudo
    rationale: Create admin user
"""
        plan = parse_plan_yaml(yaml_str)
        assert plan.version == 1
        assert len(plan.plan) == 1

    def test_serialize_plan(self):
        """Test serializing plan to YAML."""
        plan = Plan(
            version=1,
            intent="Add user alice",
            plan=[Command(cmd="useradd", args={"name": "alice", "groups": []})],
        )
        yaml_str = serialize_plan(plan)
        assert "version: 1" in yaml_str
        assert "useradd" in yaml_str

    def test_round_trip(self):
        """Test parse → serialize → parse round-trip."""
        original = Plan(
            version=1,
            intent="Add user alice with sudo",
            plan=[
                Command(
                    cmd="useradd",
                    args={"name": "alice", "groups": ["sudo"]},
                    rationale="Admin user",
                )
            ],
        )
        yaml_str = serialize_plan(original)
        parsed = parse_plan_yaml(yaml_str)

        assert parsed.version == original.version
        assert parsed.intent == original.intent
        assert len(parsed.plan) == len(original.plan)
