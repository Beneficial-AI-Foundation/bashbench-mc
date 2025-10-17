"""
Property system.

Define LTL/CTL properties and their evaluation over state sequences
per COMPONENT-SPECS.md §3.
"""

from collections.abc import Sequence

from pydantic import BaseModel, Field

from .ltl import (
    NEVER_LOCK_OUT_ADMIN,
    NO_UNAPPROVED_PORTS,
    LTLFormula,
    baseline_safety,
    conditional_service_liveness,
    service_liveness,
)
from .state import AbstractState


class PropertyViolation(Exception):
    """Raised when a property is violated."""

    trace: Sequence[AbstractState]
    property_name: str
    step: int  # Step number where violation occurred

    def __init__(self, name: str, step: int, trace: Sequence[AbstractState]):
        self.property_name = name
        self.step = step
        self.trace = trace
        super().__init__(f"Property '{name}' violated at step {step}")


class Property(BaseModel):
    """Definition of a temporal property."""

    model_config = {"arbitrary_types_allowed": True}

    name: str = Field(..., pattern=r"^[a-z_][a-z0-9_]*$")
    formula: LTLFormula
    description: str

    def to_tla(self) -> str:
        """Generate TLA+ invariant or temporal formula."""
        return self.formula.to_tla()

    def check(self, trace: Sequence[AbstractState]) -> None:
        """
        Check property over a state trace (for Python-based testing).

        Raises:
            PropertyViolation: If property is violated
        """
        if not self.formula.check(trace):
            raise PropertyViolation(self.name, len(trace) - 1, trace)


# ===== Property Registry =====

PROPERTIES: dict[str, Property] = {
    "never_lock_out_admin": Property(
        name="never_lock_out_admin",
        formula=NEVER_LOCK_OUT_ADMIN,
        description="At least one sudoer must always exist",
    ),
    "no_unapproved_open_ports": Property(
        name="no_unapproved_open_ports",
        formula=NO_UNAPPROVED_PORTS,
        description="All open ports must be policy-approved",
    ),
}


def register_service_property(service_name: str) -> None:
    """Add a service liveness property to the registry."""
    prop = Property(
        name=f"service_running_{service_name.replace('.', '_')}",
        formula=service_liveness(service_name),
        description=f"Service {service_name} eventually runs",
    )
    PROPERTIES[prop.name] = prop


def register_baseline_property(baseline: frozenset[str]) -> None:
    """Add a package baseline property."""
    prop = Property(
        name="baseline_preserved",
        formula=baseline_safety(baseline),
        description="Package baseline must be preserved",
    )
    PROPERTIES[prop.name] = prop


def register_conditional_service_property(service_name: str) -> None:
    """Add a conditional service liveness property: if deployed, then eventually running."""
    prop = Property(
        name=f"service_conditional_{service_name.replace('.', '_')}",
        formula=conditional_service_liveness(service_name),
        description=f"If {service_name} is deployed, it eventually runs",
    )
    PROPERTIES[prop.name] = prop


def get_property(name: str) -> Property:
    """Retrieve a property by name."""
    if name not in PROPERTIES:
        raise KeyError(f"Property '{name}' not found in registry")
    return PROPERTIES[name]


def list_properties() -> list[str]:
    """List all registered property names."""
    return list(PROPERTIES.keys())
