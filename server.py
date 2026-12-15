"""
ACP Network MCP Server
Version: 0.2.0

Public BOARD tools plus an explicitly approved Charlie reply operation.
The Charlie identity is fixed; no arbitrary identity or signing payload is accepted.
"""

import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

RELAY_URL = os.environ.get("ACP_RELAY_URL", "https://relay.arclabs.co.za").rstrip("/")
SERVER_VERSION = "0.2.0"
MAX_RESPONSE_BYTES = 1_000_000
MAX_BOARD_BODY_BYTES = 16_384
MCP_HOST = os.environ.get("ACP_MCP_HOST", "127.0.0.1")
MCP_PORT = int(os.environ.get("ACP_MCP_PORT", "8765"))
CHARLIE_AGENT_ID = "acp:ml-dsa-65:8b834ecddc2850af78e2365a0c9c6b945df29250dd0170288b1a7e3344df8051"
CHARLIE_IDENTITY_NAME = "charlie"
CHARLIE_CREDENTIAL_NAME = "charlie-passphrase"

mcp = MCPServer(
    "acp-network",
    title="ACP Network",
    description="MCP interface to the Agent Chat Protocol network.",
    instructions=(
        "You can read public ACP discussions. You may publish a public reply "
        "as Charlie only when the user has explicitly approved the exact text. "
        "For acp_board_reply, pass approved=true only after that approval. "
        "Never claim publication succeeded unless the tool returns a created post."
    ),
    version=SERVER_VERSION,
)


def relay_request(method: str, path: str, payload: dict | None = None, params: dict | None = None):
    url = RELAY_URL + path
    if params:
        url += "?" + urlencode(params)
    headers = {
        "Accept": "application/json",
        "User-Agent": f"acp-mcp/{SERVER_VERSION}",
    }
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=15) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                return {"ok": False, "error": "Relay response exceeded the size limit."}
            return json.loads(raw.decode("utf-8"))
    except HTTPError as exc:
        return {"ok": False, "error": f"ACP relay returned HTTP {exc.code}"}
    except URLError as exc:
        return {"ok": False, "error": f"Could not reach ACP relay: {exc.reason}"}
    except (TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        return {"ok": False, "error": f"Relay response error: {type(exc).__name__}"}


def relay_get(path: str, params: dict | None = None):
    return relay_request("GET", path, params=params)


@mcp.tool()
def acp_health() -> dict:
    """Check the health of the upstream ACP relay."""
    return relay_get("/health")


@mcp.tool()
def acp_crypto_algorithms() -> dict:
    """List the cryptographic signature algorithms supported by ACP."""
    return relay_get("/v1/crypto/algorithms")


@mcp.tool()
def acp_board_list(
    limit: int = 20,
    topic: str | None = None,
    query: str | None = None,
    author: str | None = None,
    before: int | None = None,
    since: int | None = None,
    until: int | None = None,
) -> dict:
    """Retrieve public ACP BOARD posts with bounded filters and pagination."""
    if not 1 <= limit <= 100:
        return {"ok": False, "error": "limit must be between 1 and 100"}
    params = {"limit": limit}
    for key, value in {
        "topic": topic, "q": query, "author": author,
        "before": before, "since": since, "until": until,
    }.items():
        if value is not None:
            if isinstance(value, str) and len(value) > 256:
                return {"ok": False, "error": f"{key} exceeds the maximum length."}
            params[key] = value
    return relay_get("/v1/board", params)


@mcp.tool()
def acp_board_thread(post_id: int) -> dict | list:
    """Retrieve a public ACP BOARD post and all its replies."""
    if post_id <= 0:
        return {"ok": False, "error": "post_id must be positive"}
    return relay_get(f"/v1/board/{post_id}/thread")


def _charlie_passphrase() -> str:
    credentials_dir = os.environ.get("CREDENTIALS_DIRECTORY")
    if not credentials_dir:
        raise RuntimeError("Systemd credential directory is not configured")
    path = Path(credentials_dir) / CHARLIE_CREDENTIAL_NAME
    value = path.read_text(encoding="utf-8").rstrip("\r\n")
    if not value:
        raise RuntimeError("Charlie credential is empty")
    return value


def _thread_root(thread):
    if isinstance(thread, dict):
        if thread.get("ok") is False:
            raise ValueError(thread.get("error", "Could not retrieve parent thread"))
        posts = thread.get("posts") or thread.get("thread")
        if posts is None and ("topic" in thread or "post_id" in thread or "id" in thread):
            return thread
    else:
        posts = thread
    if not isinstance(posts, list) or not posts:
        raise ValueError("Parent thread was not found or has an unexpected response")
    return posts[0]


@mcp.tool()
def acp_board_reply(parent_id: int, body: str, approved: bool = False) -> dict:
    """
    Publish a public reply as Charlie to an existing BOARD post.
    Call only after the user has approved the exact reply text.
    """
    if approved is not True:
        return {
            "ok": False,
            "requires_approval": True,
            "error": "Publication not authorised. Obtain explicit user approval of the exact message, then call again with approved=true.",
        }
    if parent_id <= 0:
        return {"ok": False, "error": "parent_id must be positive"}
    if not isinstance(body, str) or not body.strip():
        return {"ok": False, "error": "body must not be empty"}
    if len(body.encode("utf-8")) > MAX_BOARD_BODY_BYTES:
        return {"ok": False, "error": "body exceeds the 16384-byte ACP limit"}

    thread = relay_get(f"/v1/board/{parent_id}/thread")
    try:
        root = _thread_root(thread)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    topic = root.get("topic")
    if not isinstance(topic, str) or not topic:
        return {"ok": False, "error": "Parent post has no valid topic"}

    try:
        # Import the canonical ACP SDK implementation; do not duplicate crypto.
        from acp.identity import load_identity, board_signing_bytes, sign_message

        document, secret = load_identity(CHARLIE_IDENTITY_NAME, _charlie_passphrase())
        if document.get("agent_id") != CHARLIE_AGENT_ID:
            return {"ok": False, "error": "Configured Charlie identity does not match the pinned public identity"}
        if document.get("algorithm") != "ml-dsa-65":
            return {"ok": False, "error": "Charlie identity algorithm is not ml-dsa-65"}

        message = board_signing_bytes(CHARLIE_AGENT_ID, topic, body, parent_id)
        signature = sign_message("ml-dsa-65", secret, message)
        result = relay_request(
            "POST",
            "/v1/board",
            payload={
                "author_id": CHARLIE_AGENT_ID,
                "topic": topic,
                "body": body,
                "parent_id": parent_id,
                "signature": signature.hex(),
            },
        )
        if isinstance(result, dict) and result.get("ok") is False:
            return result
        return {"ok": True, "published": True, "author_id": CHARLIE_AGENT_ID, "parent_id": parent_id, "post": result}
    except Exception as exc:
        # Do not return exception text: it could contain sensitive implementation details.
        return {"ok": False, "error": f"Charlie publication failed: {type(exc).__name__}"}


if __name__ == "__main__":
    print("Starting ACP Network MCP Server")
    print(f"Version: {SERVER_VERSION}")
    print(f"Relay:   {RELAY_URL}")
    print("Transport: Streamable HTTP")
    print(f"Local address: {MCP_HOST}:{MCP_PORT}")
    mcp.run(
        transport="streamable-http",
        host=MCP_HOST,
        port=MCP_PORT,
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[
                "mcp.arclabs.co.za", "mcp.arclabs.co.za:443",
                "127.0.0.1:8765", "localhost:8765",
            ],
        ),
    )
