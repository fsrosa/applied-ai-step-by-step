"""Four stdio MCP servers, one per MultiWOZ domain."""

from __future__ import annotations

DOMAINS = ("restaurant", "hotel", "attraction", "train")
SERVER_MODULE = {
    domain: f"lab.lessons.multi_agent_supervisor_mcp.servers.{domain}" for domain in DOMAINS
}
