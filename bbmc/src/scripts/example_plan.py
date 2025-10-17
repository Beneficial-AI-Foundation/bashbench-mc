"""
Example: Generate a TLA+ spec from a simple plan.

This demonstrates the TLA+ compiler in action.
"""

from pathlib import Path

from bbmc.core.compiler import TLACompiler
from bbmc.core.dsl import Plan, Command
from bbmc.core.ltl import LTL, CompareOp, CountSudoers
from bbmc.core.properties import Property
from bbmc.core.state import AbstractState, User

ARTIFACTS = Path("..") / "artifacts"
ARTIFACTS.mkdir(exist_ok=True)


def main() -> None:
    """Generate a TLA+ spec from a simple plan."""
    # Create a simple initial state
    initial_state = AbstractState(
        users={
            "root": User(
                name="root",
                uid=0,
                gid=0,
                groups=frozenset(["sudo"]),
                shell="/bin/bash",
                home="/root",
            )
        },
        services={},
        firewall_rules=frozenset(),
        files={},
        packages={},
    )

    # Create a simple plan: add user alice
    plan = Plan(
        version=1,
        intent="Add user alice with sudo privileges",
        constraints=["never remove last sudoer"],
        plan=[
            Command(
                cmd="useradd",
                args={
                    "name": "alice",
                    "uid": 1001,
                    "groups": ["sudo"],
                    "shell": "/bin/bash",
                    "home": "/home/alice",
                },
                rationale="Create new admin user",
            )
        ],
    )

    # Define property: never lock out admin
    property_never_lockout = Property(
        name="never_lock_out_admin",
        formula=LTL.always(LTL.atom(CountSudoers(op=CompareOp.GE, threshold=1))),
        description="At least one sudoer must exist at all times",
    )

    # Compile to TLA+
    compiler = TLACompiler()
    output_path = ARTIFACTS / "example_plan.tla"
    output_path.parent.mkdir(parents=True, exist_ok=True)  # Ensure artifacts/ exists
    compiler.compile(plan, initial_state, [property_never_lockout], output_path)

    print(f"TLA+ spec generated at: {output_path}")
    print(f"Config file generated at: {output_path.with_suffix('.cfg')}")
    print("\nGenerated TLA+ spec:\n")
    print(output_path.read_text())


if __name__ == "__main__":
    main()
