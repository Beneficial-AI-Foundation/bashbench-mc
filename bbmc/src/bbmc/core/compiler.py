"""
TLA+ Compiler: Compiles plans to Apalache-compatible TLA+ specifications.

This module implements the core compilation pipeline:
    (Plan, AbstractState, [Property]) → TLA+ spec + .cfg file

See COMPONENT-SPECS.md §4.2 for the complete algorithm.

The compiler generates bounded model checking specs that Apalache can verify.
"""

from pathlib import Path
from textwrap import dedent
from typing import TextIO

from .dsl import Command, Plan
from .ltl import Always
from .properties import Property
from .state import AbstractState


class CompilerError(Exception):
    """Raised when compilation fails."""

    pass


class TLACompiler:
    """Compiles plans to TLA+ specs."""

    def __init__(
        self,
        max_users: int = 100,
        max_services: int = 50,
        max_fw_rules: int = 200,
        max_files: int = 1000,
        max_packages: int = 500,
        max_depth: int = 64,
    ):
        self.max_users = max_users
        self.max_services = max_services
        self.max_fw_rules = max_fw_rules
        self.max_files = max_files
        self.max_packages = max_packages
        self.max_depth = max_depth

    def compile(
        self,
        plan: Plan,
        initial_state: AbstractState,
        properties: list[Property],
        output_path: Path,
    ) -> None:
        """
        Generate TLA+ spec and write to output_path.

        Args:
            plan: Validated plan
            initial_state: Current system state
            properties: Properties to check (with LTL AST)
            output_path: Where to write .tla file

        Raises:
            CompilerError: If compilation fails
        """
        try:
            with open(output_path, "w") as f:
                self._write_header(f)
                self._write_constants(f)
                self._write_variables(f)
                self._write_init(f, initial_state)
                self._write_actions(f, plan)
                self._write_next(f, plan)
                self._write_properties(f, properties)

            # Write .cfg file
            cfg_path = output_path.with_suffix(".cfg")
            self._write_config(properties, cfg_path)

        except Exception as e:
            raise CompilerError(f"Compilation failed: {e}") from e

    def _write_header(self, f: TextIO) -> None:
        """Generate TLA+ module header."""
        f.write(
            dedent(
                """
            ---- MODULE PlanModel ----
            EXTENDS Integers, Sequences, FiniteSets, TLC

            """
            )
        )

    def _write_constants(self, f: TextIO) -> None:
        """Define model constants (bounds for finite checking)."""
        f.write(
            dedent(
                f"""
            CONSTANTS
                MAX_USERS,      \\ Bound: {self.max_users}
                MAX_SERVICES,   \\ Bound: {self.max_services}
                MAX_FW_RULES,   \\ Bound: {self.max_fw_rules}
                MAX_FILES,      \\ Bound: {self.max_files}
                MAX_PACKAGES    \\ Bound: {self.max_packages}

            """
            )
        )

    def _write_variables(self, f: TextIO) -> None:
        """Define state variables with Apalache type annotations."""
        f.write(
            dedent(
                """
            VARIABLES
                users,           \\ Set of user records
                services,        \\ Set of service records
                firewall_rules,  \\ Set of firewall rules
                files,           \\ Map: path -> file metadata
                packages,        \\ Map: package name -> package info
                sudoers_count,   \\ Derived: count of users with sudo
                step             \\ Current plan step (0..Len(plan))

            vars == <<users, services, firewall_rules, files, packages, sudoers_count, step>>

            \\ Apalache type annotations
            \\ @type: Set({ name: Str, uid: Int, gid: Int, groups: Set(Str), shell: Str, home: Str });
            UsersType == users

            \\ @type: Set({ name: Str, state: Str, enabled: Bool, pid: Int });
            ServicesType == services

            \\ @type: Set({ port: Int, protocol: Str, action: Str, direction: Str, approved: Bool });
            FirewallRulesType == firewall_rules

            \\ @type: Str -> { path: Str, mode: Int, owner: Str, group: Str };
            FilesType == files

            \\ @type: Str -> { name: Str, version: Str, installed: Bool };
            PackagesType == packages

            """
            )
        )

    def _write_init(self, f: TextIO, state: AbstractState) -> None:
        """Serialize AbstractState to TLA+ Init predicate."""
        # Users
        user_records_list = []
        if state.users:
            for u in state.users.values():
                groups_str = ", ".join([f'"{g}"' for g in u.groups])
                record = (
                    f'[name |-> "{u.name}", uid |-> {u.uid}, gid |-> {u.gid}, '
                    f"groups |-> {{{groups_str}}}, "
                    f'shell |-> "{u.shell}", home |-> "{u.home}"]'
                )
                user_records_list.append(record)
        user_records = (
            ",\n        ".join(user_records_list) if user_records_list else ""
        )

        # Services
        service_records_list = []
        if state.services:
            for s in state.services.values():
                record = (
                    f'[name |-> "{s.name}", state |-> "{s.state}", '
                    f"enabled |-> {str(s.enabled).upper()}, "
                    f"pid |-> {s.pid if s.pid else 0}]"
                )
                service_records_list.append(record)
        service_records = (
            ",\n        ".join(service_records_list) if service_records_list else ""
        )

        # Firewall rules
        fw_records_list = []
        if state.firewall_rules:
            for r in state.firewall_rules:
                record = (
                    f'[port |-> {r.port}, protocol |-> "{r.protocol}", '
                    f'action |-> "{r.action}", direction |-> "{r.direction}", '
                    f"approved |-> {str(r.approved).upper()}]"
                )
                fw_records_list.append(record)
        fw_records = ",\n        ".join(fw_records_list) if fw_records_list else ""

        # Files (as function domain -> record)
        file_entries_list = []
        if state.files:
            for path, file_perm in state.files.items():
                entry = (
                    f'"{path}" :> [path |-> "{path}", mode |-> {file_perm.mode}, '
                    f'owner |-> "{file_perm.owner}", group |-> "{file_perm.group}"]'
                )
                file_entries_list.append(entry)
            file_entries = ",\n        ".join(file_entries_list)
        else:
            file_entries = '"/dev/null" :> [path |-> "/dev/null", mode |-> 0, owner |-> "root", group |-> "root"]'

        # Packages (as function)
        package_entries_list = []
        if state.packages:
            for name, pkg in state.packages.items():
                entry = (
                    f'"{name}" :> [name |-> "{name}", version |-> "{pkg.version}", '
                    f"installed |-> {str(pkg.installed).upper()}]"
                )
                package_entries_list.append(entry)
            package_entries = ",\n        ".join(package_entries_list)
        else:
            package_entries = '"dummy" :> [name |-> "dummy", version |-> "0.0.0", installed |-> FALSE]'

        # Build Init predicate
        init_lines = [
            "Init ==",
            "    /\\ users = {",
        ]

        if user_records:
            init_lines.append(f"        {user_records}")
        else:
            init_lines.append(
                '        [name |-> "root", uid |-> 0, gid |-> 0, groups |-> {"sudo"}, shell |-> "/bin/bash", home |-> "/root"]'
            )

        init_lines.extend(
            [
                "    }",
                "    /\\ services = {",
            ]
        )

        if service_records:
            init_lines.append(f"        {service_records}")

        init_lines.extend(
            [
                "    }",
                "    /\\ firewall_rules = {",
            ]
        )

        if fw_records:
            init_lines.append(f"        {fw_records}")

        init_lines.extend(
            [
                "    }",
                "    /\\ files = [",
                f"        {file_entries}",
                "    ]",
                "    /\\ packages = [",
                f"        {package_entries}",
                "    ]",
                '    /\\ sudoers_count = Cardinality({ u \\in users : "sudo" \\in u.groups })',
                "    /\\ step = 0",
                "",
            ]
        )

        f.write("\n".join(init_lines) + "\n")

    def _write_actions(self, f: TextIO, plan: Plan) -> None:
        """Generate TLA+ action for each command type."""
        for cmd_type in [
            "useradd",
            "usermod",
            "userdel",
            "systemctl",
            "chmod",
            "chown",
            "ufw",
        ]:
            action_code = self._compile_command_action(cmd_type)
            f.write(action_code)
            f.write("\n\n")

    def _compile_command_action(self, cmd_type: str) -> str:
        """Generate TLA+ action predicate for a command type."""
        if cmd_type == "useradd":
            return dedent(
                """
            \\ useradd action
            UserAdd(name_, uid_, gid_, groups_, shell_, home_) ==
                /\\ ~\\E u \\in users : u.name = name_  \\ Precondition: user doesn't exist
                /\\ users' = users \\union {[
                    name |-> name_,
                    uid |-> uid_,
                    gid |-> gid_,
                    groups |-> groups_,
                    shell |-> shell_,
                    home |-> home_
                ]}
                /\\ sudoers_count' = IF "sudo" \\in groups_
                                    THEN sudoers_count + 1
                                    ELSE sudoers_count
                /\\ step' = step + 1
                /\\ UNCHANGED <<services, firewall_rules, files, packages>>
            """
            )

        elif cmd_type == "usermod":
            return dedent(
                """
            \\ usermod action
            UserMod(name_, add_groups_, del_groups_) ==
                /\\ \\E u \\in users : u.name = name_  \\ Precondition: user exists
                /\\ LET old_user == CHOOSE u \\in users : u.name = name_
                       new_groups == (old_user.groups \\union add_groups_) \\ del_groups_
                       new_user == [old_user EXCEPT !.groups = new_groups]
                   IN
                    /\\ users' = (users \\ {old_user}) \\union {new_user}
                    /\\ sudoers_count' = Cardinality({ u \\in users' : "sudo" \\in u.groups })
                /\\ step' = step + 1
                /\\ UNCHANGED <<services, firewall_rules, files, packages>>
            """
            )

        elif cmd_type == "userdel":
            return dedent(
                """
            \\ userdel action
            UserDel(name_) ==
                /\\ \\E u \\in users : u.name = name_  \\ Precondition: user exists
                /\\ LET old_user == CHOOSE u \\in users : u.name = name_
                   IN
                    /\\ users' = users \\ {old_user}
                    /\\ sudoers_count' = Cardinality({ u \\in users' : "sudo" \\in u.groups })
                /\\ step' = step + 1
                /\\ UNCHANGED <<services, firewall_rules, files, packages>>
            """
            )

        elif cmd_type == "systemctl":
            return dedent(
                """
            \\ systemctl action
            SystemCtl(service_name_, action_) ==
                /\\ \\E s \\in services : s.name = service_name_
                /\\ LET old_svc == CHOOSE s \\in services : s.name = service_name_
                       new_state == CASE action_ = "start" -> "running"
                                      [] action_ = "stop" -> "stopped"
                                      [] action_ = "restart" -> "running"
                                      [] OTHER -> old_svc.state
                       new_enabled == CASE action_ = "enable" -> TRUE
                                        [] action_ = "disable" -> FALSE
                                        [] OTHER -> old_svc.enabled
                       new_svc == [old_svc EXCEPT !.state = new_state, !.enabled = new_enabled]
                   IN
                    /\\ services' = (services \\ {old_svc}) \\union {new_svc}
                /\\ step' = step + 1
                /\\ UNCHANGED <<users, firewall_rules, files, packages, sudoers_count>>
            """
            )

        elif cmd_type == "chmod":
            return dedent(
                """
            \\ chmod action
            Chmod(path_, mode_) ==
                /\\ path_ \\in DOMAIN files
                /\\ files' = [files EXCEPT ![path_].mode = mode_]
                /\\ step' = step + 1
                /\\ UNCHANGED <<users, services, firewall_rules, packages, sudoers_count>>
            """
            )

        elif cmd_type == "chown":
            return dedent(
                """
            \\ chown action
            Chown(path_, owner_, group_) ==
                /\\ path_ \\in DOMAIN files
                /\\ files' = [files EXCEPT ![path_].owner = owner_, ![path_].group = group_]
                /\\ step' = step + 1
                /\\ UNCHANGED <<users, services, firewall_rules, packages, sudoers_count>>
            """
            )

        elif cmd_type == "ufw":
            return dedent(
                """
            \\ ufw action
            Ufw(port_, protocol_, action_, approved_) ==
                /\\ firewall_rules' = firewall_rules \\union {[
                    port |-> port_,
                    protocol |-> protocol_,
                    action |-> action_,
                    direction |-> "in",
                    approved |-> approved_
                ]}
                /\\ step' = step + 1
                /\\ UNCHANGED <<users, services, files, packages, sudoers_count>>
            """
            )

        return ""

    def _write_next(self, f: TextIO, plan: Plan) -> None:
        """Generate Next predicate enumerating all possible actions."""
        actions = []
        for i, cmd in enumerate(plan.plan):
            action_call = self._encode_command_call(cmd, i)
            if action_call:
                actions.append(action_call)

        if actions:
            actions_disjunction = "\n    \\/ ".join(actions)
        else:
            actions_disjunction = "FALSE"  # No actions

        f.write(
            dedent(
                f"""
            Next ==
                \\/ {actions_disjunction}
                \\/ (step >= {len(plan.plan)} /\\ UNCHANGED vars)  \\ Terminal state

            Spec == Init /\\ [][Next]_vars

            """
            )
        )

    def _encode_command_call(self, cmd: Command, step_idx: int) -> str:
        """Generate TLA+ action invocation for a specific command instance."""
        args = cmd.args

        if cmd.cmd == "useradd":
            name = args.get("name", "unknown")
            uid = args.get("uid", 1000)
            groups_set = ", ".join(f'"{g}"' for g in args.get("groups", []))
            shell = args.get("shell", "/bin/bash")
            home = args.get("home", f"/home/{name}")
            return (
                f'(step = {step_idx} /\\ UserAdd("{name}", {uid}, {uid}, '
                f'{{{groups_set}}}, "{shell}", "{home}"))'
            )

        elif cmd.cmd == "usermod":
            name = args.get("name", "unknown")
            add_groups = ", ".join(f'"{g}"' for g in args.get("add_groups", []))
            del_groups = ", ".join(f'"{g}"' for g in args.get("del_groups", []))
            return f'(step = {step_idx} /\\ UserMod("{name}", {{{add_groups}}}, {{{del_groups}}}))'

        elif cmd.cmd == "userdel":
            name = args.get("name", "unknown")
            return f'(step = {step_idx} /\\ UserDel("{name}"))'

        elif cmd.cmd == "systemctl":
            service = args.get("service", "unknown.service")
            action = args.get("action", "status")
            return f'(step = {step_idx} /\\ SystemCtl("{service}", "{action}"))'

        elif cmd.cmd == "chmod":
            path = args.get("path", "/etc/unknown")
            mode = args.get("mode", 0o644)
            return f'(step = {step_idx} /\\ Chmod("{path}", {mode}))'

        elif cmd.cmd == "chown":
            path = args.get("path", "/etc/unknown")
            owner = args.get("owner", "root")
            group = args.get("group", "root")
            return f'(step = {step_idx} /\\ Chown("{path}", "{owner}", "{group}"))'

        elif cmd.cmd == "ufw":
            port = args.get("port", 22)
            protocol = args.get("protocol", "tcp")
            action = args.get("action", "allow")
            approved = args.get("approved", False)
            return f'(step = {step_idx} /\\ Ufw({port}, "{protocol}", "{action}", {str(approved).upper()}))'

        return ""

    def _write_properties(self, f: TextIO, properties: list[Property]) -> None:
        """Translate LTL properties to TLA+ invariants/temporals."""
        invariants = []
        temporals = []

        for prop in properties:
            tla_formula = prop.formula.to_tla()

            # Classify: invariants (Always) vs. temporals (Eventually, Until)
            if isinstance(prop.formula, Always):
                # Extract inner formula for invariant
                inner = prop.formula.formula.to_tla()
                invariants.append((prop.name, inner))
            else:
                # General temporal formula
                temporals.append((prop.name, tla_formula))

        # Write invariants
        for name, formula in invariants:
            f.write(f"{name}_Invariant == {formula}\n\n")

        # Write temporal properties
        for name, formula in temporals:
            f.write(f"{name}_Temporal == {formula}\n\n")

        f.write("====\n")

    def _write_config(self, properties: list[Property], cfg_path: Path) -> None:
        """Generate .cfg file for Apalache."""
        with open(cfg_path, "w") as f:
            f.write("SPECIFICATION Spec\n\n")

            # Add invariants
            for prop in properties:
                if isinstance(prop.formula, Always):
                    f.write(f"INVARIANT {prop.name}_Invariant\n")

            # Add temporal properties
            for prop in properties:
                if not isinstance(prop.formula, Always):
                    f.write(f"PROPERTY {prop.name}_Temporal\n")

            # Add constants
            f.write(
                dedent(
                    f"""

            CONSTANTS
                MAX_USERS = {self.max_users}
                MAX_SERVICES = {self.max_services}
                MAX_FW_RULES = {self.max_fw_rules}
                MAX_FILES = {self.max_files}
                MAX_PACKAGES = {self.max_packages}
            """
                )
            )
