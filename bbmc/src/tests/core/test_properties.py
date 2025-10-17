"""Tests for property system."""

import pytest

from bbmc.core.ltl import CompareOp, CountSudoers, LTL
from bbmc.core.properties import (
    PROPERTIES,
    Property,
    PropertyViolation,
    get_property,
    list_properties,
    register_baseline_property,
    register_service_property,
)
from bbmc.core.state import AbstractState, Package, Service, User


def make_state(sudoers: int = 1, nginx_running: bool = False) -> AbstractState:
    """Helper to create test states."""
    users = {}
    for i in range(sudoers):
        users[f"user{i}"] = User(
            name=f"user{i}", uid=1000 + i, gid=1000 + i, groups=frozenset(["sudo"])
        )

    services = {}
    if nginx_running:
        services["nginx.service"] = Service(
            name="nginx.service", state="running", enabled=True
        )

    return AbstractState(
        users=users,
        services=services,
        firewall_rules=frozenset(),
        files={},
        packages={},
    )


class TestProperty:
    """Tests for Property model."""

    def test_property_creation(self):
        """Test creating a property."""
        formula = LTL.always(LTL.atom(CountSudoers(op=CompareOp.GE, threshold=1)))
        prop = Property(
            name="test_property",
            formula=formula,
            description="Test property",
        )
        assert prop.name == "test_property"

    def test_property_to_tla(self):
        """Test TLA+ generation."""
        formula = LTL.always(LTL.atom(CountSudoers(op=CompareOp.GE, threshold=1)))
        prop = Property(name="test", formula=formula, description="Test")
        tla = prop.to_tla()
        assert "[](sudoers_count >= 1)" in tla


class TestPropertyChecking:
    """Tests for property checking over traces."""

    def test_never_lock_out_admin_satisfied(self):
        """Test property holds when sudoers >= 1."""
        prop = PROPERTIES["never_lock_out_admin"]
        trace = [make_state(sudoers=1), make_state(sudoers=2), make_state(sudoers=1)]

        # Should not raise
        prop.check(trace)

    def test_never_lock_out_admin_violated(self):
        """Test property violated when sudoers drops to 0."""
        prop = PROPERTIES["never_lock_out_admin"]
        trace = [make_state(sudoers=1), make_state(sudoers=0)]

        with pytest.raises(PropertyViolation) as exc_info:
            prop.check(trace)
        exc = exc_info.value
        assert isinstance(exc, PropertyViolation)
        assert exc.property_name == "never_lock_out_admin"

    def test_service_liveness(self):
        """Test service eventually running."""
        register_service_property("nginx.service")
        prop = get_property("service_running_nginx_service")

        # Service starts stopped, eventually runs
        trace = [
            make_state(nginx_running=False),
            make_state(nginx_running=False),
            make_state(nginx_running=True),
        ]
        prop.check(trace)  # Should not raise

    def test_service_liveness_violated(self):
        """Test service never runs."""
        register_service_property("nginx.service")
        prop = get_property("service_running_nginx_service")

        trace = [make_state(nginx_running=False), make_state(nginx_running=False)]

        with pytest.raises(PropertyViolation):
            prop.check(trace)


class TestPropertyRegistry:
    """Tests for property registry functions."""

    def test_list_properties(self):
        """Test listing properties."""
        props = list_properties()
        assert "never_lock_out_admin" in props
        assert "no_unapproved_open_ports" in props

    def test_get_property(self):
        """Test retrieving property."""
        prop = get_property("never_lock_out_admin")
        assert prop.name == "never_lock_out_admin"

    def test_get_nonexistent_property(self):
        """Test retrieving non-existent property."""
        with pytest.raises(KeyError, match="not found"):
            get_property("nonexistent")

    def test_register_baseline_property(self):
        """Test registering baseline property."""
        baseline = frozenset(["nginx", "ufw", "sudo"])
        register_baseline_property(baseline)

        prop = get_property("baseline_preserved")
        assert prop.name == "baseline_preserved"

        # Test it works
        state_good = AbstractState(
            users={},
            services={},
            firewall_rules=frozenset(),
            files={},
            packages={
                "nginx": Package(name="nginx", version="1.18", installed=True),
                "ufw": Package(name="ufw", version="0.36", installed=True),
                "sudo": Package(name="sudo", version="1.8", installed=True),
            },
        )
        prop.check([state_good])  # Should not raise
