"""Tests for state abstraction models."""

from bbmc.core.state import (
    AbstractState,
    FilePermission,
    FirewallRule,
    Package,
    Service,
    User,
    abstract_from_snapshot,
    diff_states,
)


class TestUser:
    """Tests for User model."""

    def test_user_creation(self):
        """Test basic user creation."""
        user = User(
            name="alice", uid=1001, gid=1001, groups=frozenset(["sudo", "docker"])
        )
        assert user.name == "alice"
        assert user.uid == 1001
        assert user.is_sudoer is True

    def test_user_not_sudoer(self):
        """Test user without sudo privileges."""
        user = User(name="bob", uid=1002, gid=1002, groups=frozenset(["users"]))
        assert user.is_sudoer is False

    def test_user_can_write_as_owner(self):
        """Test write permission as file owner."""
        user = User(name="alice", uid=1001, gid=1001)
        file = FilePermission(path="/tmp/test", mode=0o644, owner="alice", group="root")
        assert user.can_write(file) is True

    def test_user_can_write_as_group(self):
        """Test write permission via group."""
        user = User(name="alice", uid=1001, gid=1001, groups=frozenset(["devs"]))
        file = FilePermission(path="/tmp/test", mode=0o664, owner="root", group="devs")
        assert user.can_write(file) is True

    def test_user_cannot_write(self):
        """Test no write permission."""
        user = User(name="alice", uid=1001, gid=1001)
        file = FilePermission(path="/tmp/test", mode=0o444, owner="root", group="root")
        assert user.can_write(file) is False


class TestService:
    """Tests for Service model."""

    def test_service_running(self):
        """Test running service."""
        svc = Service(name="nginx.service", state="running", enabled=True, pid=1234)
        assert svc.is_deployed is True
        assert svc.state == "running"

    def test_service_stopped_but_enabled(self):
        """Test stopped but enabled service."""
        svc = Service(name="nginx.service", state="stopped", enabled=True)
        assert svc.is_deployed is True


class TestAbstractState:
    """Tests for AbstractState model."""

    def test_empty_state(self):
        """Test creation of empty state."""
        state = AbstractState(
            users={}, services={}, firewall_rules=frozenset(), files={}, packages={}
        )
        assert state.count_sudoers == 0
        assert len(state.open_ports) == 0

    def test_count_sudoers(self):
        """Test sudoer counting."""
        state = AbstractState(
            users={
                "root": User(name="root", uid=0, gid=0, groups=frozenset(["sudo"])),
                "alice": User(
                    name="alice", uid=1001, gid=1001, groups=frozenset(["sudo"])
                ),
                "bob": User(
                    name="bob", uid=1002, gid=1002, groups=frozenset(["users"])
                ),
            },
            services={},
            firewall_rules=frozenset(),
            files={},
            packages={},
        )
        assert state.count_sudoers == 2

    def test_open_ports(self):
        """Test open ports detection."""
        state = AbstractState(
            users={},
            services={},
            firewall_rules=frozenset(
                [
                    FirewallRule(
                        port=22, protocol="tcp", action="allow", direction="in"
                    ),
                    FirewallRule(
                        port=443, protocol="tcp", action="allow", direction="in"
                    ),
                    FirewallRule(
                        port=80, protocol="tcp", action="deny", direction="in"
                    ),
                ]
            ),
            files={},
            packages={},
        )
        assert state.open_ports == frozenset([22, 443])

    def test_unapproved_open_ports(self):
        """Test unapproved port detection."""
        state = AbstractState(
            users={},
            services={},
            firewall_rules=frozenset(
                [
                    FirewallRule(
                        port=22,
                        protocol="tcp",
                        action="allow",
                        direction="in",
                        approved=True,
                    ),
                    FirewallRule(
                        port=443,
                        protocol="tcp",
                        action="allow",
                        direction="in",
                        approved=False,
                    ),
                ]
            ),
            files={},
            packages={},
        )
        assert state.unapproved_open_ports == frozenset([443])

    def test_satisfies_baseline(self):
        """Test package baseline checking."""
        state = AbstractState(
            users={},
            services={},
            firewall_rules=frozenset(),
            files={},
            packages={
                "nginx": Package(name="nginx", version="1.18", installed=True),
                "ufw": Package(name="ufw", version="0.36", installed=True),
                "curl": Package(name="curl", version="7.68", installed=False),
            },
        )
        assert state.satisfies_baseline(frozenset(["nginx", "ufw"])) is True
        assert state.satisfies_baseline(frozenset(["nginx", "curl"])) is False


class TestAbstractFromSnapshot:
    """Tests for snapshot abstraction."""

    def test_minimal_snapshot(self):
        """Test parsing minimal valid snapshot."""
        snapshot = {
            "users": [
                {
                    "name": "root",
                    "uid": 0,
                    "gid": 0,
                    "groups": ["sudo"],
                    "shell": "/bin/bash",
                    "home": "/root",
                }
            ],
            "services": [],
            "firewall": [],
            "files": [],
            "packages": [],
        }
        state = abstract_from_snapshot(snapshot)
        assert "root" in state.users
        assert state.users["root"].is_sudoer is True

    def test_service_parsing(self):
        """Test service state parsing."""
        snapshot = {
            "users": [],
            "services": [
                {
                    "unit": "nginx.service",
                    "active": "active",
                    "sub": "running",
                    "enabled": True,
                    "pid": 1234,
                }
            ],
            "firewall": [],
            "files": [],
            "packages": [],
        }
        state = abstract_from_snapshot(snapshot)
        assert "nginx.service" in state.services
        assert state.services["nginx.service"].state == "running"


class TestDiffStates:
    """Tests for state diff computation."""

    def test_user_added(self):
        """Test detecting added user."""
        s1 = AbstractState(
            users={"root": User(name="root", uid=0, gid=0)},
            services={},
            firewall_rules=frozenset(),
            files={},
            packages={},
        )
        s2 = AbstractState(
            users={
                "root": User(name="root", uid=0, gid=0),
                "alice": User(name="alice", uid=1001, gid=1001),
            },
            services={},
            firewall_rules=frozenset(),
            files={},
            packages={},
        )
        diff = diff_states(s1, s2)
        assert "alice" in diff["users_added"]
        assert len(diff["users_removed"]) == 0

    def test_service_changed(self):
        """Test detecting service state change."""
        s1 = AbstractState(
            users={},
            services={
                "nginx.service": Service(
                    name="nginx.service", state="stopped", enabled=False
                )
            },
            firewall_rules=frozenset(),
            files={},
            packages={},
        )
        s2 = AbstractState(
            users={},
            services={
                "nginx.service": Service(
                    name="nginx.service", state="running", enabled=True
                )
            },
            firewall_rules=frozenset(),
            files={},
            packages={},
        )
        diff = diff_states(s1, s2)
        assert "nginx.service" in diff["services_changed"]
