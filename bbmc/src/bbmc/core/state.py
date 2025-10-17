"""
Abstract state models.

Implements the abstraction function α: ConcreteOS → AbstractState
per COMPONENT-SPECS.md §1.
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, computed_field


class User(BaseModel):
    """Represents a system user in abstract state."""

    name: str = Field(..., pattern=r"^[a-z_][a-z0-9_-]*$", max_length=32)
    uid: int = Field(..., ge=0, le=65535)
    gid: int = Field(..., ge=0, le=65535)
    groups: frozenset[str] = Field(default_factory=frozenset)
    shell: str = Field(default="/bin/bash")
    home: str = Field(default="/home")

    @computed_field
    @property
    def is_sudoer(self) -> bool:
        """Check if user is in sudo or wheel group."""
        return "sudo" in self.groups or "wheel" in self.groups

    def can_write(self, file_perm: "FilePermission") -> bool:
        """Check write permission based on owner/group/mode."""
        if file_perm.owner == self.name:
            return bool(file_perm.mode & 0o200)  # Owner write bit
        if file_perm.group in self.groups:
            return bool(file_perm.mode & 0o020)  # Group write bit
        return bool(file_perm.mode & 0o002)  # Other write bit


class Service(BaseModel):
    """Represents a systemd service."""

    name: str = Field(..., pattern=r"^[a-zA-Z0-9_-]+\.service$")
    state: Literal["running", "stopped", "failed", "unknown"]
    enabled: bool
    pid: Optional[int] = Field(None, ge=1)

    @computed_field
    @property
    def is_deployed(self) -> bool:
        """Service is considered deployed if enabled."""
        return self.enabled


class FirewallRule(BaseModel):
    """Represents a firewall rule (ufw or iptables)."""

    port: int = Field(..., ge=1, le=65535)
    protocol: Literal["tcp", "udp", "any"]
    action: Literal["allow", "deny"]
    direction: Literal["in", "out", "both"] = "in"
    source: Optional[str] = None  # CIDR notation
    approved: bool = False  # From policy config

    def __hash__(self) -> int:
        return hash((self.port, self.protocol, self.action, self.direction))


class FilePermission(BaseModel):
    """Represents file metadata relevant to security."""

    path: str = Field(..., pattern=r"^/[^\x00]*$")  # Absolute paths only
    mode: int = Field(..., ge=0, le=0o7777)
    owner: str
    group: str
    size_bytes: Optional[int] = Field(None, ge=0)

    @computed_field
    @property
    def mode_octal(self) -> str:
        """Human-readable octal mode string."""
        return oct(self.mode)[2:].zfill(4)


class Package(BaseModel):
    """Represents an installed package."""

    name: str = Field(..., pattern=r"^[a-z0-9+.-]+$")
    version: str
    installed: bool


class AbstractState(BaseModel):
    """Complete abstract system state."""

    model_config = {"frozen": True}  # Immutable

    users: Mapping[str, User]  # Keyed by username
    services: Mapping[str, Service]  # Keyed by service name
    firewall_rules: frozenset[FirewallRule]
    files: Mapping[str, FilePermission]  # Keyed by path
    packages: Mapping[str, Package]  # Keyed by package name
    timestamp: datetime = Field(default_factory=datetime.now)

    @computed_field
    @property
    def count_sudoers(self) -> int:
        """Count users with sudo privileges."""
        return sum(1 for u in self.users.values() if u.is_sudoer)

    @computed_field
    @property
    def open_ports(self) -> frozenset[int]:
        """Set of ports with 'allow' rules."""
        return frozenset(
            r.port
            for r in self.firewall_rules
            if r.action == "allow" and r.direction in ("in", "both")
        )

    @computed_field
    @property
    def unapproved_open_ports(self) -> frozenset[int]:
        """Ports that are open but not policy-approved."""
        return frozenset(
            r.port
            for r in self.firewall_rules
            if r.action == "allow" and not r.approved
        )

    def running_services(self) -> frozenset[str]:
        """Names of services currently running."""
        return frozenset(
            name for name, svc in self.services.items() if svc.state == "running"
        )

    def can_write(self, user: str, path: str) -> bool:
        """Check if user can write to path."""
        if user not in self.users or path not in self.files:
            return False
        return self.users[user].can_write(self.files[path])

    def satisfies_baseline(self, baseline: frozenset[str]) -> bool:
        """Check if all baseline packages are installed."""
        return baseline.issubset(
            {name for name, pkg in self.packages.items() if pkg.installed}
        )


# ===== Errors =====


class StateAbstractionError(Exception):
    """Raised when concrete state cannot be abstracted."""

    pass


# ===== Helper Parsers =====


def _parse_users(users_raw: list[dict[str, Any]]) -> dict[str, User]:
    """
    Parse /etc/passwd + /etc/group into User objects.

    Input format:
    [
        {
            "name": "alice",
            "uid": 1001,
            "gid": 1001,
            "groups": ["sudo", "docker"],
            "shell": "/bin/bash",
            "home": "/home/alice"
        },
        ...
    ]
    """
    return {
        u["name"]: User(
            name=u["name"],
            uid=u["uid"],
            gid=u["gid"],
            groups=frozenset(u.get("groups", [])),
            shell=u.get("shell", "/bin/bash"),
            home=u.get("home", "/home"),
        )
        for u in users_raw
    }


def _parse_services(services_raw: list[dict[str, Any]]) -> dict[str, Service]:
    """
    Parse `systemctl list-units --type=service --output=json`.

    Input format:
    [
        {
            "unit": "nginx.service",
            "load": "loaded",
            "active": "active",
            "sub": "running",
            "description": "A high performance web server"
        },
        ...
    ]
    """
    result = {}
    for svc in services_raw:
        name = svc["unit"]
        # Map systemctl states to our abstract states
        active = svc.get("active", "")
        sub = svc.get("sub", "")

        if active == "active" and sub == "running":
            state = "running"
        elif active == "active" and sub == "exited":
            state = "stopped"
        elif active == "failed":
            state = "failed"
        else:
            state = "unknown"

        # Check if enabled (must be separately queried)
        enabled = svc.get("enabled", False)

        result[name] = Service(
            name=name, state=state, enabled=enabled, pid=svc.get("pid")
        )
    return result


def _parse_firewall(firewall_raw: list[dict[str, Any]]) -> frozenset[FirewallRule]:
    """
    Parse ufw/iptables output into FirewallRule objects.

    Input format:
    [
        {
            "port": 443,
            "protocol": "tcp",
            "action": "allow",
            "direction": "in",
            "source": None,
            "approved": True
        },
        ...
    ]
    """
    return frozenset(
        FirewallRule(
            port=rule["port"],
            protocol=rule.get("protocol", "tcp"),
            action=rule["action"],
            direction=rule.get("direction", "in"),
            source=rule.get("source"),
            approved=rule.get("approved", False),
        )
        for rule in firewall_raw
    )


def _parse_files(files_raw: list[dict[str, Any]]) -> dict[str, FilePermission]:
    """
    Parse stat output into FilePermission objects.

    Input format:
    [
        {
            "path": "/etc/nginx/nginx.conf",
            "mode": 0o644,
            "owner": "root",
            "group": "root",
            "size_bytes": 1024
        },
        ...
    ]
    """
    return {
        f["path"]: FilePermission(
            path=f["path"],
            mode=f["mode"],
            owner=f["owner"],
            group=f["group"],
            size_bytes=f.get("size_bytes"),
        )
        for f in files_raw
    }


def _parse_packages(packages_raw: list[dict[str, Any]]) -> dict[str, Package]:
    """
    Parse package manager output into Package objects.

    Input format:
    [
        {
            "name": "nginx",
            "version": "1.18.0-6ubuntu14.3",
            "installed": true
        },
        ...
    ]
    """
    return {
        pkg["name"]: Package(
            name=pkg["name"], version=pkg["version"], installed=pkg["installed"]
        )
        for pkg in packages_raw
    }


# ===== Public API =====


def abstract_from_snapshot(snapshot_json: dict[str, Any]) -> AbstractState:
    """
    Convert a raw JSON snapshot into an AbstractState.

    Args:
        snapshot_json: Dict with keys ['users', 'services', 'firewall', 'files', 'packages']

    Returns:
        Validated AbstractState instance

    Raises:
        StateAbstractionError: If snapshot is malformed or validation fails
    """
    try:
        # Parse users from /etc/passwd format
        users = _parse_users(snapshot_json.get("users", []))

        # Parse systemctl output
        services = _parse_services(snapshot_json.get("services", []))

        # Parse ufw/iptables output
        firewall_rules = _parse_firewall(snapshot_json.get("firewall", []))

        # Parse stat output
        files = _parse_files(snapshot_json.get("files", []))

        # Parse package manager output
        packages = _parse_packages(snapshot_json.get("packages", []))

        return AbstractState(
            users=users,
            services=services,
            firewall_rules=firewall_rules,
            files=files,
            packages=packages,
        )
    except Exception as e:
        raise StateAbstractionError(f"Failed to abstract state: {e}") from e


def diff_states(s1: AbstractState, s2: AbstractState) -> dict[str, Any]:
    """
    Compute a human-readable diff between two states.

    Returns:
        Dict with keys ['users_added', 'users_removed', 'users_modified',
                        'services_changed', 'firewall_added', 'firewall_removed',
                        'files_changed', 'packages_changed']
    """
    # Users
    s1_user_names = set(s1.users.keys())
    s2_user_names = set(s2.users.keys())

    users_added = list(s2_user_names - s1_user_names)
    users_removed = list(s1_user_names - s2_user_names)

    users_modified = [
        name
        for name in s1_user_names & s2_user_names
        if s1.users[name] != s2.users[name]
    ]

    # Services
    s1_service_names = set(s1.services.keys())
    s2_service_names = set(s2.services.keys())

    services_changed = [
        name
        for name in s1_service_names & s2_service_names
        if s1.services[name] != s2.services[name]
    ]
    services_added = list(s2_service_names - s1_service_names)
    services_removed = list(s1_service_names - s2_service_names)

    # Firewall
    firewall_added = list(s2.firewall_rules - s1.firewall_rules)
    firewall_removed = list(s1.firewall_rules - s2.firewall_rules)

    # Files
    s1_file_paths = set(s1.files.keys())
    s2_file_paths = set(s2.files.keys())

    files_changed = [
        path
        for path in s1_file_paths & s2_file_paths
        if s1.files[path] != s2.files[path]
    ]
    files_added = list(s2_file_paths - s1_file_paths)
    files_removed = list(s1_file_paths - s2_file_paths)

    # Packages
    s1_pkg_names = set(s1.packages.keys())
    s2_pkg_names = set(s2.packages.keys())

    packages_changed = [
        name
        for name in s1_pkg_names & s2_pkg_names
        if s1.packages[name] != s2.packages[name]
    ]
    packages_added = list(s2_pkg_names - s1_pkg_names)
    packages_removed = list(s1_pkg_names - s2_pkg_names)

    return {
        "users_added": users_added,
        "users_removed": users_removed,
        "users_modified": users_modified,
        "services_added": services_added,
        "services_removed": services_removed,
        "services_changed": services_changed,
        "firewall_added": firewall_added,
        "firewall_removed": firewall_removed,
        "files_added": files_added,
        "files_removed": files_removed,
        "files_changed": files_changed,
        "packages_added": packages_added,
        "packages_removed": packages_removed,
        "packages_changed": packages_changed,
    }
