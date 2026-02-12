import json
import socket
import urllib.error
import urllib.request
from typing import Any, Dict, Optional


class MCPError(RuntimeError):
    pass


class XHSMCPClient:
    def __init__(self, base_url: str, request_timeout_seconds: int = 90):
        self.base_url = base_url
        self.request_timeout_seconds = request_timeout_seconds
        self.session_id: Optional[str] = None
        self._request_id = 1

    def _post(self, payload: Dict[str, Any], include_session: bool = True) -> Dict[str, Any]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if include_session and self.session_id:
            headers["Mcp-Session-Id"] = self.session_id

        req = urllib.request.Request(
            self.base_url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.request_timeout_seconds) as resp:
                body = resp.read().decode("utf-8")
                data = json.loads(body) if body else {}
                return {"status": resp.status, "headers": dict(resp.headers), "data": data}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise MCPError(f"HTTP {exc.code} from MCP: {detail}") from exc
        except socket.timeout as exc:
            raise MCPError(f"MCP request timeout after {self.request_timeout_seconds}s") from exc

    def initialize(self) -> None:
        payload = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "xhs-web-collector", "version": "0.1.0"},
            },
        }
        self._request_id += 1
        result = self._post(payload, include_session=False)
        session_id = result["headers"].get("Mcp-Session-Id")
        if not session_id:
            raise MCPError("MCP initialize did not return Mcp-Session-Id")
        self.session_id = session_id

        init_notify = {
            "jsonrpc": "2.0",
            "method": "notifications/initialized",
            "params": {},
        }
        self._post(init_notify, include_session=True)

    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Any:
        if not self.session_id:
            self.initialize()

        payload = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": arguments,
            },
        }
        self._request_id += 1
        result = self._post(payload, include_session=True)
        data = result["data"]

        if "error" in data:
            raise MCPError(f"MCP tool error ({tool_name}): {data['error']}")

        content = data.get("result", {}).get("content", [])
        if not content:
            return {}

        text_part = content[0].get("text", "")
        text_part = text_part.strip()
        if not text_part:
            return {}

        try:
            return json.loads(text_part)
        except json.JSONDecodeError:
            return {"text": text_part}
