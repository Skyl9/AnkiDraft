"""Enregistrement idempotent des groupes d'endpoints FastMCP."""

from collections.abc import Callable

from mcp.server.mcpserver import MCPServer

_endpoint_registrars: list[Callable[[MCPServer], None]] = []


def register_endpoint_group(registrar: Callable[[MCPServer], None]) -> None:
    """Ajoute un groupe d'endpoints qui sera enregistré au démarrage du serveur."""
    if registrar not in _endpoint_registrars:
        _endpoint_registrars.append(registrar)


def register_all_endpoints(mcp: MCPServer) -> None:
    """Enregistre chaque groupe une fois sur une instance donnée de FastMCP."""
    if mcp.__dict__.get("_endpoints_registered", False):
        return

    for registrar in tuple(_endpoint_registrars):
        registrar(mcp)

    mcp.__dict__["_endpoints_registered"] = True
