"""
LTL Formula AST with typed predicates over AbstractState.

This module implements the foundation for property specification and TLA+ compilation.
See COMPONENT-SPECS.md §4.1 for the complete design rationale.

The approach: Rather than treating atomic propositions as opaque strings, we use
a discriminated union of *typed predicates* that know how to:
1. Evaluate themselves against an AbstractState (for Python-based testing)
2. Compile themselves to TLA+ expressions (for model checking)

This ensures that properties are type-safe, testable, and generate correct TLA+.
"""

from abc import abstractmethod
from collections.abc import Sequence
from enum import Enum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field

from .state import AbstractState

# ===== Predicate ADT (Atoms) =====


class Predicate(BaseModel):
    """Base class for typed predicates over AbstractState."""

    @abstractmethod
    def check(self, state: AbstractState) -> bool:
        """Evaluate predicate against concrete state."""
        pass

    @abstractmethod
    def to_tla(self) -> str:
        """Compile to TLA+ expression."""
        pass


class CompareOp(str, Enum):
    """Comparison operators for numeric predicates."""

    GE = ">="
    LE = "<="
    GT = ">"
    LT = "<"
    EQ = "=="
    NE = "!="


class CountSudoers(Predicate):
    """Predicate: sudoer count satisfies comparison."""

    type: Literal["count_sudoers"] = "count_sudoers"
    op: CompareOp
    threshold: int

    def check(self, state: AbstractState) -> bool:
        actual = state.count_sudoers
        if self.op == CompareOp.GE:
            return actual >= self.threshold
        elif self.op == CompareOp.LE:
            return actual <= self.threshold
        elif self.op == CompareOp.GT:
            return actual > self.threshold
        elif self.op == CompareOp.LT:
            return actual < self.threshold
        elif self.op == CompareOp.EQ:
            return actual == self.threshold
        elif self.op == CompareOp.NE:
            return actual != self.threshold
        return False

    def to_tla(self) -> str:
        return f"sudoers_count {self.op.value} {self.threshold}"


class ServiceRunning(Predicate):
    """Predicate: service is in running state."""

    type: Literal["service_running"] = "service_running"
    service_name: str

    def check(self, state: AbstractState) -> bool:
        return self.service_name in state.running_services()

    def to_tla(self) -> str:
        return (
            f"\\E s \\in services : "
            f's.name = "{self.service_name}" /\\ s.state = "running"'
        )


class ServiceDeployed(Predicate):
    """Predicate: service is enabled (deployed)."""

    type: Literal["service_deployed"] = "service_deployed"
    service_name: str

    def check(self, state: AbstractState) -> bool:
        svc = state.services.get(self.service_name)
        return svc is not None and svc.is_deployed

    def to_tla(self) -> str:
        return (
            f'\\E s \\in services : s.name = "{self.service_name}" /\\ s.enabled = TRUE'
        )


class PortOpen(Predicate):
    """Predicate: port has 'allow' firewall rule."""

    type: Literal["port_open"] = "port_open"
    port: int

    def check(self, state: AbstractState) -> bool:
        return self.port in state.open_ports

    def to_tla(self) -> str:
        return (
            f'\\E r \\in firewall_rules : r.port = {self.port} /\\ r.action = "allow"'
        )


class PortApproved(Predicate):
    """Predicate: port is policy-approved for opening."""

    type: Literal["port_approved"] = "port_approved"
    port: int

    def check(self, state: AbstractState) -> bool:
        for rule in state.firewall_rules:
            if rule.port == self.port:
                return rule.approved
        return False

    def to_tla(self) -> str:
        return f"\\E r \\in firewall_rules : r.port = {self.port} /\\ r.approved = TRUE"


class NoUnapprovedOpenPorts(Predicate):
    """Predicate: all open ports are approved."""

    type: Literal["no_unapproved_open_ports"] = "no_unapproved_open_ports"

    def check(self, state: AbstractState) -> bool:
        return len(state.unapproved_open_ports) == 0

    def to_tla(self) -> str:
        return '\\A r \\in firewall_rules : (r.action = "allow" => r.approved = TRUE)'


class UserCanWrite(Predicate):
    """Predicate: user has write permission on path."""

    type: Literal["user_can_write"] = "user_can_write"
    username: str
    path: str

    def check(self, state: AbstractState) -> bool:
        return state.can_write(self.username, self.path)

    def to_tla(self) -> str:
        # Simplified: actual implementation would need user/file lookups
        return (
            f'LET user == CHOOSE u \\in users : u.name = "{self.username}" '
            f'    file == files["{self.path}"] '
            f"IN CanWrite(user, file)"
        )


class PackageInstalled(Predicate):
    """Predicate: package is installed."""

    type: Literal["package_installed"] = "package_installed"
    package_name: str

    def check(self, state: AbstractState) -> bool:
        pkg = state.packages.get(self.package_name)
        return pkg is not None and pkg.installed

    def to_tla(self) -> str:
        return f'packages["{self.package_name}"].installed = TRUE'


class BaselinePreserved(Predicate):
    """Predicate: all baseline packages are installed."""

    type: Literal["baseline_preserved"] = "baseline_preserved"
    baseline: frozenset[str]

    def check(self, state: AbstractState) -> bool:
        return state.satisfies_baseline(self.baseline)

    def to_tla(self) -> str:
        package_checks = " /\\ ".join(
            f'packages["{pkg}"].installed = TRUE' for pkg in sorted(self.baseline)
        )
        return f"({package_checks})"


# ===== Discriminated Union =====

PredicateTypes = Annotated[
    Union[
        CountSudoers,
        ServiceRunning,
        ServiceDeployed,
        PortOpen,
        PortApproved,
        NoUnapprovedOpenPorts,
        UserCanWrite,
        PackageInstalled,
        BaselinePreserved,
    ],
    Field(discriminator="type"),
]


# ===== LTL Formula ADT =====


class LTLFormula(BaseModel):
    """Base class for all LTL formula nodes."""

    @abstractmethod
    def to_tla(self) -> str:
        """Compile this formula to TLA+ syntax."""
        pass

    @abstractmethod
    def check(self, trace: Sequence[AbstractState]) -> bool:
        """Evaluate formula over a state trace (for testing)."""
        pass

    def __and__(self, other: "LTLFormula") -> "And":
        """Overload & operator for conjunction."""
        return And(left=self, right=other)

    def __or__(self, other: "LTLFormula") -> "Or":
        """Overload | operator for disjunction."""
        return Or(left=self, right=other)

    def __invert__(self) -> "Not":
        """Overload ~ operator for negation."""
        return Not(formula=self)


# ===== Base Constructors =====


class Atom(LTLFormula):
    """Atomic proposition: wraps a typed predicate."""

    type: Literal["atom"] = "atom"
    predicate: PredicateTypes  # Typed predicate, not string!

    def to_tla(self) -> str:
        return self.predicate.to_tla()

    def check(self, trace: Sequence[AbstractState]) -> bool:
        """Atom holds if predicate holds in all states (for testing)."""
        return all(self.predicate.check(state) for state in trace)


class Not(LTLFormula):
    """Negation: ¬φ"""

    type: Literal["not"] = "not"
    formula: "LTLFormula"

    def to_tla(self) -> str:
        return f"~({self.formula.to_tla()})"

    def check(self, trace: Sequence[AbstractState]) -> bool:
        return not self.formula.check(trace)


class And(LTLFormula):
    """Conjunction: φ ∧ ψ"""

    type: Literal["and"] = "and"
    left: "LTLFormula"
    right: "LTLFormula"

    def to_tla(self) -> str:
        return f"({self.left.to_tla()} /\\ {self.right.to_tla()})"

    def check(self, trace: Sequence[AbstractState]) -> bool:
        return self.left.check(trace) and self.right.check(trace)


class Or(LTLFormula):
    """Disjunction: φ ∨ ψ"""

    type: Literal["or"] = "or"
    left: "LTLFormula"
    right: "LTLFormula"

    def to_tla(self) -> str:
        return f"({self.left.to_tla()} \\/ {self.right.to_tla()})"

    def check(self, trace: Sequence[AbstractState]) -> bool:
        return self.left.check(trace) or self.right.check(trace)


class Implies(LTLFormula):
    """Implication: φ → ψ"""

    type: Literal["implies"] = "implies"
    antecedent: "LTLFormula"
    consequent: "LTLFormula"

    def to_tla(self) -> str:
        return f"({self.antecedent.to_tla()} => {self.consequent.to_tla()})"

    def check(self, trace: Sequence[AbstractState]) -> bool:
        return (not self.antecedent.check(trace)) or self.consequent.check(trace)


# ===== Temporal Operators =====


class Next(LTLFormula):
    """Next operator: ○φ (phi holds in next state)"""

    type: Literal["next"] = "next"
    formula: "LTLFormula"

    def to_tla(self) -> str:
        # TLA+ doesn't have explicit Next operator; model via primed variables
        return f"{self.formula.to_tla()}'"

    def check(self, trace: Sequence[AbstractState]) -> bool:
        """Check if formula holds in all successor states."""
        if len(trace) < 2:
            return True  # Vacuously true for singleton trace
        return self.formula.check(trace[1:])


class Always(LTLFormula):
    """Always operator: □φ (G φ, globally)"""

    type: Literal["always"] = "always"
    formula: "LTLFormula"

    def to_tla(self) -> str:
        return f"[]({self.formula.to_tla()})"

    def check(self, trace: Sequence[AbstractState]) -> bool:
        """Check if formula holds in all suffixes of trace."""
        return all(self.formula.check(trace[i:]) for i in range(len(trace)))


class Eventually(LTLFormula):
    """Eventually operator: ◇φ (F φ, future)"""

    type: Literal["eventually"] = "eventually"
    formula: "LTLFormula"

    def to_tla(self) -> str:
        return f"<>({self.formula.to_tla()})"

    def check(self, trace: Sequence[AbstractState]) -> bool:
        """Check if formula holds in some suffix of trace."""
        return any(self.formula.check(trace[i:]) for i in range(len(trace)))


class Until(LTLFormula):
    """Until operator: φ U ψ"""

    type: Literal["until"] = "until"
    left: "LTLFormula"
    right: "LTLFormula"

    def to_tla(self) -> str:
        # TLA+ Until is WF(A)_vars (weak fairness)
        # For strong until: left /\ <>(right)
        return f"({self.left.to_tla()} ~> {self.right.to_tla()})"

    def check(self, trace: Sequence[AbstractState]) -> bool:
        """φ U ψ: φ holds until ψ becomes true."""
        for i in range(len(trace)):
            if self.right.check(trace[i:]):
                return True
            if not self.left.check(trace[i:]):
                return False
        return False  # ψ never became true


# ===== Discriminated Union =====

LTLFormulaTypes = Annotated[
    Union[
        Atom,
        Not,
        And,
        Or,
        Implies,
        Next,
        Always,
        Eventually,
        Until,
    ],
    Field(discriminator="type"),
]


# ===== Builder API (Convenience Constructors) =====


class LTL:
    """Fluent API for constructing LTL formulas with typed predicates."""

    @staticmethod
    def atom(predicate: PredicateTypes) -> Atom:
        """Wrap a typed predicate as an atomic proposition."""
        return Atom(predicate=predicate)

    @staticmethod
    def always(formula: LTLFormula) -> Always:
        """□φ — Globally"""
        return Always(formula=formula)

    @staticmethod
    def eventually(formula: LTLFormula) -> Eventually:
        """◇φ — Eventually"""
        return Eventually(formula=formula)

    @staticmethod
    def implies(ante: LTLFormula, cons: LTLFormula) -> Implies:
        """φ → ψ"""
        return Implies(antecedent=ante, consequent=cons)

    @staticmethod
    def next(formula: LTLFormula) -> Next:
        """○φ — Next"""
        return Next(formula=formula)

    @staticmethod
    def until(left: LTLFormula, right: LTLFormula) -> Until:
        """φ U ψ"""
        return Until(left=left, right=right)


# ===== Example Properties =====

# Property: Never lock out admin (always at least one sudoer)
NEVER_LOCK_OUT_ADMIN = LTL.always(LTL.atom(CountSudoers(op=CompareOp.GE, threshold=1)))
# Compiles to: "[]sudoers_count >= 1"


# Property: Service eventually runs
def service_liveness(service_name: str) -> LTLFormula:
    return LTL.eventually(LTL.atom(ServiceRunning(service_name=service_name)))


# Compiles to: "<>(\\E s \\in services : s.name = \"nginx.service\" /\\ s.state = \"running\")"


# Property: If deployed, then eventually running (conditional safety)
def conditional_service_liveness(service_name: str) -> LTLFormula:
    return LTL.always(
        LTL.implies(
            LTL.atom(ServiceDeployed(service_name=service_name)),
            LTL.eventually(LTL.atom(ServiceRunning(service_name=service_name))),
        )
    )


# Compiles to: "[](deployed(nginx) => <>(running(nginx)))"

# Property: No unapproved open ports (safety invariant)
NO_UNAPPROVED_PORTS = LTL.always(LTL.atom(NoUnapprovedOpenPorts()))
# Compiles to: "[]\\A r \\in firewall_rules : (r.action = \"allow\" => r.approved = TRUE)"


# Property: Package baseline preserved throughout execution
def baseline_safety(baseline_packages: frozenset[str]) -> LTLFormula:
    return LTL.always(LTL.atom(BaselinePreserved(baseline=baseline_packages)))


# Compiles to: "[](packages[\"nginx\"].installed /\\ packages[\"ufw\"].installed /\\ ...)"


# Property: Complex conditional — if port opens, it must be approved
def conditional_port_approval(port: int) -> LTLFormula:
    return LTL.always(
        LTL.implies(LTL.atom(PortOpen(port=port)), LTL.atom(PortApproved(port=port)))
    )


# Compiles to: "[]((port_open(443) => port_approved(443)))"
