"""Streamable HTTP client for calling Twiggy Genie's 8 remote MCP tools.

Security note:
- Bearer tokens are passed via the `Authorization` header and are never logged,
  printed, or included inside exception messages returned to users.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

MCP_HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}


class MCPToolError(RuntimeError):
    """Raised when an MCP tool returns isError=True or a transport error occurs."""


def _parse_mcp_body(resp: httpx.Response) -> dict[str, Any]:
    content_type = resp.headers.get("content-type", "")
    if "application/json" in content_type:
        return resp.json()
    for line in resp.text.splitlines():
        if line.startswith("data: "):
            return json.loads(line[len("data: ") :])
    raise MCPToolError(f"Unexpected MCP response format (HTTP {resp.status_code}).")


def _sanitize_error_text(text: str, bearer_token: str) -> str:
    """Guarantee bearer tokens can never leak in error strings."""
    if bearer_token and bearer_token in text:
        return text.replace(bearer_token, "[REDACTED]")
    return text


class TwiggyMCPClient:
    """Calls the existing 8 authenticated MCP tools via Streamable HTTP `/mcp`."""

    def __init__(
        self,
        mcp_url: str,
        bearer_token: str,
        http_client: httpx.Client | None = None,
        timeout: float = 30.0,
    ) -> None:
        self._mcp_url = mcp_url
        self._bearer_token = bearer_token
        self._external_client = http_client
        self._timeout = timeout
        self._req_id = 0

    def _next_id(self) -> int:
        self._req_id += 1
        return self._req_id

    def _request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        headers = {
            **MCP_HEADERS,
            "Authorization": f"Bearer {self._bearer_token}",
        }
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": method,
        }
        if params is not None:
            payload["params"] = params

        try:
            if self._external_client is not None:
                resp = self._external_client.post(self._mcp_url, headers=headers, json=payload)
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    resp = client.post(self._mcp_url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise MCPToolError(
                _sanitize_error_text(
                    f"Could not reach the MCP server: {exc}",
                    self._bearer_token,
                )
            ) from exc

        if resp.status_code == 401:
            raise MCPToolError("Authentication failed (401). Please sign in again.")
        if resp.status_code >= 400:
            raise MCPToolError(
                _sanitize_error_text(
                    f"MCP server returned HTTP {resp.status_code}.",
                    self._bearer_token,
                )
            )

        body = _parse_mcp_body(resp)
        if "error" in body:
            err_msg = body["error"].get("message", "Unknown MCP error")
            raise MCPToolError(_sanitize_error_text(str(err_msg), self._bearer_token))
        return body

    def list_tools(self) -> list[dict[str, Any]]:
        body = self._request("tools/list")
        return list(body.get("result", {}).get("tools", []))

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """Invoke a named MCP tool and return parsed JSON result."""
        body = self._request(
            "tools/call",
            {"name": name, "arguments": arguments or {}},
        )
        result = body.get("result", {})
        content = result.get("content", [])
        text_val = content[0].get("text", "") if content else ""

        if result.get("isError"):
            raise MCPToolError(_sanitize_error_text(text_val, self._bearer_token))

        if not text_val:
            return {}
        try:
            parsed = json.loads(text_val)
            return parsed if isinstance(parsed, dict) else {"value": parsed}
        except json.JSONDecodeError:
            return {"text": text_val}
