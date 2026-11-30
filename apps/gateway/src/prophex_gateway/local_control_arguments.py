from __future__ import annotations

import argparse
from collections.abc import Callable

Command = Callable[[argparse.Namespace], int]


def _add_connection_overrides(
    parser: argparse.ArgumentParser, *, inherit_parent_value: bool = False
) -> None:
    default = argparse.SUPPRESS if inherit_parent_value else None
    parser.add_argument(
        "--gateway-port", type=int, default=default, help="Override PROPHEX_PORT for this command"
    )
    parser.add_argument("--host", default=default, help="Override PROPHEX_HOST for this command")


def build_parser(
    *, start: Command, stop: Command, status: Command, doctor: Command
) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prophex-local", description="Prophex local runtime control"
    )
    _add_connection_overrides(parser)
    subparsers = parser.add_subparsers(dest="command", required=True)
    start_parser = subparsers.add_parser("start", help="Start the local Gateway and Web UI")
    _add_connection_overrides(start_parser, inherit_parent_value=True)
    start_parser.add_argument("--no-web", action="store_true", help="Start only the Gateway")
    start_parser.add_argument("--timeout", type=float, default=60.0)
    start_parser.set_defaults(func=start)
    for name, help_text, command in [
        ("stop", "Stop managed local runtime processes", stop),
        ("status", "Show local runtime status", status),
        ("doctor", "Run read-only local runtime diagnostics", doctor),
    ]:
        command_parser = subparsers.add_parser(name, help=help_text)
        _add_connection_overrides(command_parser, inherit_parent_value=True)
        command_parser.set_defaults(func=command)
    return parser
