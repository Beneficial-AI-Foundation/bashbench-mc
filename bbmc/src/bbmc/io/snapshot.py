"""
OS state snapshot capture and parsing.

Implements the snapshot tool per COMPONENT-SPECS.md §6.
Captures concrete OS state via subprocess commands and parses into AbstractState.
"""

import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from bbmc.core.state import AbstractState, abstract_from_snapshot


class ConcreteSnapshot(BaseModel):
    """Raw OS data before abstraction."""

    users_passwd: str  # Raw /etc/passwd
    users_group: str  # Raw /etc/group
    systemctl_output: str  # systemctl list-units --output=json
    ufw_status: str  # ufw status numbered (or empty if not available)
    file_stats: dict[str, str]  # stat output for allowlisted paths
    packages: str  # dpkg -l or rpm -qa
    timestamp: datetime = Field(default_factory=datetime.now)


class SnapshotError(Exception):
    """Base exception for snapshot errors."""

    pass


class SnapshotTimeoutError(SnapshotError):
    """Raised when a command times out."""

    pass


class SnapshotPermissionError(SnapshotError):
    """Raised when insufficient privileges."""

    pass


def _run_command(
    cmd: list[str], timeout: int = 5, check: bool = True
) -> subprocess.CompletedProcess[str]:
    """
    Run a command with timeout and error handling.

    Args:
        cmd: Command and arguments as list
        timeout: Timeout in seconds
        check: Raise on non-zero exit code

    Returns:
        CompletedProcess with stdout/stderr

    Raises:
        SnapshotTimeoutError: If command times out
        SnapshotPermissionError: If permission denied
        SnapshotError: For other failures
    """
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=check,
        )
        return result
    except subprocess.TimeoutExpired as e:
        raise SnapshotTimeoutError(
            f"Command timed out after {timeout}s: {' '.join(cmd)}"
        ) from e
    except PermissionError as e:
        raise SnapshotPermissionError(
            f"Permission denied running: {' '.join(cmd)}"
        ) from e
    except subprocess.CalledProcessError as e:
        raise SnapshotError(
            f"Command failed with exit code {e.returncode}: {' '.join(cmd)}\n{e.stderr}"
        ) from e
    except Exception as e:
        raise SnapshotError(f"Unexpected error running {' '.join(cmd)}: {e}") from e


def _detect_package_manager() -> str | None:
    """
    Detect available package manager.

    Returns:
        'dpkg' if dpkg available, 'rpm' if rpm available, None otherwise
    """
    if shutil.which("dpkg"):
        return "dpkg"
    elif shutil.which("rpm"):
        return "rpm"
    return None


def _detect_firewall() -> str | None:
    """
    Detect available firewall tool.

    Returns:
        'ufw' if ufw available, 'iptables' if iptables available, None otherwise
    """
    if shutil.which("ufw"):
        return "ufw"
    elif shutil.which("iptables"):
        return "iptables"
    return None


def capture_state(
    allowlist_paths: list[Path], timeout_per_cmd: int = 5
) -> ConcreteSnapshot:
    """
    Capture OS state by running system commands.

    Queries:
    - /etc/passwd, /etc/group (users/groups)
    - systemctl list-units --type=service --output=json
    - ufw status numbered (or iptables if ufw not available)
    - stat -c '%n %a %U %G' <path> for each path in allowlist
    - dpkg -l (or rpm -qa on Red Hat)

    Args:
        allowlist_paths: Paths to query for file permissions
        timeout_per_cmd: Timeout for each subprocess call (seconds)

    Returns:
        ConcreteSnapshot with raw command outputs

    Raises:
        SnapshotTimeoutError: If any command exceeds timeout
        SnapshotPermissionError: If insufficient privileges
        SnapshotError: If command fails unexpectedly
    """
    # Capture /etc/passwd
    try:
        with open("/etc/passwd", encoding="utf-8") as f:
            users_passwd = f.read()
    except PermissionError as e:
        raise SnapshotPermissionError("Cannot read /etc/passwd") from e
    except Exception as e:
        raise SnapshotError(f"Failed to read /etc/passwd: {e}") from e

    # Capture /etc/group
    try:
        with open("/etc/group", encoding="utf-8") as f:
            users_group = f.read()
    except PermissionError as e:
        raise SnapshotPermissionError("Cannot read /etc/group") from e
    except Exception as e:
        raise SnapshotError(f"Failed to read /etc/group: {e}") from e

    # Capture systemctl output
    systemctl_result = _run_command(
        ["systemctl", "list-units", "--type=service", "--output=json", "--no-pager"],
        timeout=timeout_per_cmd,
    )
    systemctl_output = systemctl_result.stdout

    # Capture firewall status
    firewall_tool = _detect_firewall()
    if firewall_tool == "ufw":
        ufw_result = _run_command(
            ["ufw", "status", "numbered"], timeout=timeout_per_cmd, check=False
        )
        ufw_status = ufw_result.stdout
    elif firewall_tool == "iptables":
        # Try iptables as fallback (requires root)
        iptables_result = _run_command(
            ["iptables", "-L", "-n", "--line-numbers"],
            timeout=timeout_per_cmd,
            check=False,
        )
        ufw_status = iptables_result.stdout
    else:
        # No firewall tool available
        ufw_status = ""

    # Capture file stats
    file_stats: dict[str, str] = {}
    for path in allowlist_paths:
        if not path.exists():
            continue
        try:
            # Use stat to get mode, owner, group
            stat_result = _run_command(
                ["stat", "-c", "%n %a %U %G %s", str(path)],
                timeout=timeout_per_cmd,
                check=False,
            )
            if stat_result.returncode == 0:
                file_stats[str(path)] = stat_result.stdout.strip()
        except SnapshotError:
            # Skip files we can't stat
            continue

    # Capture package list
    pkg_manager = _detect_package_manager()
    if pkg_manager == "dpkg":
        pkg_result = _run_command(
            ["dpkg", "-l"],
            timeout=timeout_per_cmd * 2,  # Package queries can be slow
        )
        packages = pkg_result.stdout
    elif pkg_manager == "rpm":
        pkg_result = _run_command(["rpm", "-qa"], timeout=timeout_per_cmd * 2)
        packages = pkg_result.stdout
    else:
        packages = ""

    return ConcreteSnapshot(
        users_passwd=users_passwd,
        users_group=users_group,
        systemctl_output=systemctl_output,
        ufw_status=ufw_status,
        file_stats=file_stats,
        packages=packages,
    )


def _parse_passwd_group(passwd: str, group: str) -> list[dict[str, Any]]:
    """
    Parse /etc/passwd and /etc/group into user dictionaries.

    Args:
        passwd: Contents of /etc/passwd
        group: Contents of /etc/group

    Returns:
        List of user dicts with keys: name, uid, gid, groups, shell, home
    """
    # Parse groups first to build membership map
    group_membership: dict[str, list[str]] = {}  # user -> [groups]
    for line in group.strip().split("\n"):
        if not line or line.startswith("#"):
            continue
        parts = line.split(":")
        if len(parts) < 4:
            continue
        group_name = parts[0]
        members = parts[3].split(",") if parts[3] else []
        for member in members:
            if member:
                group_membership.setdefault(member, []).append(group_name)

    # Parse passwd entries
    users = []
    for line in passwd.strip().split("\n"):
        if not line or line.startswith("#"):
            continue
        parts = line.split(":")
        if len(parts) < 7:
            continue

        username = parts[0]
        uid = int(parts[2])
        gid = int(parts[3])
        home = parts[5]
        shell = parts[6]

        # Get additional groups from group file
        groups = group_membership.get(username, [])

        users.append(
            {
                "name": username,
                "uid": uid,
                "gid": gid,
                "groups": groups,
                "shell": shell,
                "home": home,
            }
        )

    return users


def _parse_systemctl_json(systemctl_json: str) -> list[dict[str, Any]]:
    """
    Parse systemctl JSON output into service dictionaries.

    Args:
        systemctl_json: JSON output from systemctl list-units

    Returns:
        List of service dicts with keys: unit, active, sub, enabled, pid
    """
    if not systemctl_json.strip():
        return []

    try:
        services = json.loads(systemctl_json)
        # Extract relevant fields
        result = []
        for svc in services:
            # Note: 'enabled' is not in list-units output, would need separate query
            # For now, assume not enabled unless explicitly checked
            result.append(
                {
                    "unit": svc.get("unit", ""),
                    "active": svc.get("active", ""),
                    "sub": svc.get("sub", ""),
                    "enabled": False,  # Would need `systemctl is-enabled` per service
                    "pid": svc.get("pid"),
                }
            )
        return result
    except json.JSONDecodeError as e:
        raise SnapshotError(f"Failed to parse systemctl JSON: {e}") from e


def _parse_ufw_status(ufw_status: str) -> list[dict[str, Any]]:
    """
    Parse ufw status output into firewall rule dictionaries.

    Args:
        ufw_status: Output from 'ufw status numbered'

    Returns:
        List of firewall rule dicts with keys: port, protocol, action, direction
    """
    if not ufw_status.strip():
        return []

    rules = []
    for line in ufw_status.split("\n"):
        # Skip header and empty lines
        if not line.strip() or "Status:" in line or "To" in line or "[" not in line:
            continue

        # Parse lines like: "[ 1] 22/tcp                     ALLOW IN    Anywhere"
        # or "[ 2] 80                         ALLOW OUT   Anywhere"
        # Simple heuristic: look for port/protocol and ALLOW/DENY
        if "ALLOW" in line or "DENY" in line:
            action = "allow" if "ALLOW" in line else "deny"
            direction = "in" if " IN " in line else "out" if " OUT " in line else "both"

            # Extract port/protocol (e.g., "22/tcp" or just "80")
            # The port/protocol is typically the second token after the [N]
            parts = line.split()
            for i, part in enumerate(parts):
                # Skip the [N] part
                if part.startswith("["):
                    continue
                if part in ["ALLOW", "DENY", "IN", "OUT", "Anywhere"]:
                    continue

                # Try to parse as port or port/protocol
                if "/" in part:
                    port_proto = part.split("/")
                    try:
                        port = int(port_proto[0])
                        protocol = port_proto[1] if len(port_proto) > 1 else "tcp"
                        rules.append(
                            {
                                "port": port,
                                "protocol": protocol,
                                "action": action,
                                "direction": direction,
                                "approved": False,  # Would need policy config
                            }
                        )
                        break  # Found the port, move to next line
                    except (ValueError, IndexError):
                        continue
                else:
                    # Try parsing as bare port number
                    try:
                        port = int(part)
                        rules.append(
                            {
                                "port": port,
                                "protocol": "tcp",  # Default to tcp
                                "action": action,
                                "direction": direction,
                                "approved": False,
                            }
                        )
                        break  # Found the port, move to next line
                    except ValueError:
                        continue

    return rules


def _parse_stat_output(file_stats: dict[str, str]) -> list[dict[str, Any]]:
    """
    Parse stat output into file permission dictionaries.

    Args:
        file_stats: Map of path -> stat output line

    Returns:
        List of file dicts with keys: path, mode, owner, group, size_bytes
    """
    files = []
    for path, stat_line in file_stats.items():
        # stat output: "path mode owner group size"
        parts = stat_line.split()
        if len(parts) < 4:
            continue

        try:
            files.append(
                {
                    "path": parts[0],
                    "mode": int(parts[1], 8),  # Octal string to int
                    "owner": parts[2],
                    "group": parts[3],
                    "size_bytes": int(parts[4]) if len(parts) > 4 else None,
                }
            )
        except (ValueError, IndexError):
            continue

    return files


def _parse_dpkg_list(dpkg_output: str) -> list[dict[str, Any]]:
    """
    Parse dpkg -l output into package dictionaries.

    Args:
        dpkg_output: Output from 'dpkg -l'

    Returns:
        List of package dicts with keys: name, version, installed
    """
    if not dpkg_output.strip():
        return []

    packages = []
    for line in dpkg_output.split("\n"):
        # Skip header lines
        if not line.strip() or line.startswith("Desired") or line.startswith("|"):
            continue
        if line.startswith("++"):
            continue

        # dpkg -l format: "ii  package-name  version  arch  description"
        parts = line.split()
        if len(parts) < 3:
            continue

        status = parts[0]
        name = parts[1]
        version = parts[2]

        # 'ii' means installed
        installed = status.startswith("ii")

        packages.append({"name": name, "version": version, "installed": installed})

    return packages


def _parse_rpm_list(rpm_output: str) -> list[dict[str, Any]]:
    """
    Parse rpm -qa output into package dictionaries.

    Args:
        rpm_output: Output from 'rpm -qa'

    Returns:
        List of package dicts with keys: name, version, installed
    """
    if not rpm_output.strip():
        return []

    packages = []
    for line in rpm_output.split("\n"):
        if not line.strip():
            continue

        # rpm -qa format: "package-name-version-release.arch"
        # Try to split name from version (heuristic: last '-' before numbers)
        parts = line.rsplit("-", 2)
        if len(parts) >= 2:
            name = parts[0]
            version = "-".join(parts[1:])
        else:
            name = line
            version = "unknown"

        packages.append({"name": name, "version": version, "installed": True})

    return packages


def parse_snapshot(snapshot: ConcreteSnapshot) -> AbstractState:
    """
    Parse raw snapshot into AbstractState.

    Uses existing parsers from state.py:
    - _parse_users (via _parse_passwd_group)
    - _parse_services (via _parse_systemctl_json)
    - _parse_firewall (via _parse_ufw_status)
    - _parse_files (via _parse_stat_output)
    - _parse_packages (via _parse_dpkg_list or _parse_rpm_list)

    Args:
        snapshot: Raw OS data

    Returns:
        AbstractState ready for model checking

    Raises:
        ValueError: If parsing fails
        StateAbstractionError: If abstraction fails
    """
    try:
        # Parse users from passwd/group
        users = _parse_passwd_group(snapshot.users_passwd, snapshot.users_group)

        # Parse services from systemctl JSON
        services = _parse_systemctl_json(snapshot.systemctl_output)

        # Parse firewall rules
        firewall = _parse_ufw_status(snapshot.ufw_status)

        # Parse file stats
        files = _parse_stat_output(snapshot.file_stats)

        # Parse packages
        if "ii " in snapshot.packages:  # dpkg format
            packages = _parse_dpkg_list(snapshot.packages)
        else:  # rpm format
            packages = _parse_rpm_list(snapshot.packages)

        # Build snapshot dict for abstract_from_snapshot
        snapshot_dict = {
            "users": users,
            "services": services,
            "firewall": firewall,
            "files": files,
            "packages": packages,
        }

        return abstract_from_snapshot(snapshot_dict)

    except Exception as e:
        raise ValueError(f"Failed to parse snapshot: {e}") from e
