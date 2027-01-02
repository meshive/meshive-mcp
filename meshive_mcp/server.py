"""MCPServer assembly + HTTP app.

Stateless + JSON response mode: no sessions, no SSE streams. The server becomes a plain HTTP service
and can scale horizontally and restart freely. The price is that it can't send server→client notifications, which a
tools-only v1 doesn't need.
"""
from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

import meshive
import pydantic_core
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from mcp.server.transport_security import RequestBodyLimitMiddleware, TransportSecurityMiddleware, TransportSecuritySettings
from mcp.types import INVALID_REQUEST, PARSE_ERROR, CallToolResult
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import __version__, oauth
from .errors import invalid_argument, tool_error
from .instructions import INSTRUCTIONS
from .settings import settings
from .tools import register_all

# Fits a 256 KiB task script after JSON escaping, plus its other arguments. Parsing and validating a body can take many
# times its size, so this also scales how much memory one request can use.
MAX_REQUEST_BODY_BYTES = 1024 * 1024
# Well above any real request. They are checked before parsing, because what a body costs depends on its shape.
MAX_JSON_TOKENS = 8192
MAX_JSON_DEPTH = 32
# A request keeps its memory until it ends, even after its client has left, so work in progress needs its own limit.
MAX_REQUESTS = 32
# Nearly every request is smaller than this, so limiting the larger ones leaves ordinary tool calls alone.
LARGE_BODY_BYTES = 64 * 1024
MAX_LARGE_BODIES = 3
# Well above what any tool takes. It bounds validation, which reports every bad item of a list.
MAX_ARGUMENT_VALUES = 4096

SERVER_BUSY = -32000
MAX_LOGGED_USER_AGENT = 200
request_log = logging.getLogger("meshive_mcp.requests")
_NOT_BRACKETS = bytes(set(range(256)) - set(b"[]{}"))


class RefuseStreams:
    """Reject `GET /mcp` (standalone SSE) and `DELETE /mcp` (session termination) with 405.

    The SDK opens an SSE stream on GET even in stateless mode and holds the connection. For a server that sends
    no notifications, open streams only pile up idle load-balancer connections. The spec allows 405.
    """

    def __init__(self, app: ASGIApp, path: str = "/mcp") -> None:
        self.app = app
        self.path = path.rstrip("/")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].rstrip("/") == self.path and scope["method"] in ("GET", "DELETE"):
            response = PlainTextResponse("Method Not Allowed", status_code=405, headers={"Allow": "POST"})
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


class OmitContentLength:
    """Send responses without Content-Length, so uvicorn frames them with chunked transfer encoding.

    The HTTPS scanning in Norton on Windows (and in Avast, by user reports) treats an AI agent's request as MCP traffic
    by its path or by its MCP protocol and session headers, on any URL. It then marks a response that isn't chunked as
    `Transfer-Encoding: chunked` but leaves the body unchunked, so clients fail on an invalid chunk or wait for an end
    that never comes. Responses that are already chunked pass through intact. A proxy that buffers responses puts the
    length back, so don't buffer them.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_without_length(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [h for h in message.get("headers", []) if h[0].lower() != b"content-length"]
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_without_length)


def _too_complex(body: bytes) -> bool:
    """Tell whether JSON has more structure than any real request, at a small fraction of the cost of parsing it."""
    text = body.replace(b"\\\\", b"").replace(b'\\"', b"")  # The quotes that are left only delimit strings.
    if text.count(b'"') > 4 * MAX_JSON_TOKENS:
        return True
    structure = b"".join(text.split(b'"')[::2])
    brackets = structure.translate(None, _NOT_BRACKETS)
    if len(brackets) + structure.count(b",") > MAX_JSON_TOKENS:
        return True
    depth = 0
    for bracket in brackets:
        depth += 1 if bracket in b"[{" else -1
        if depth > MAX_JSON_DEPTH:
            return True
    return False


def _error(status: int, code: int, message: str, headers: dict[str, str] | None = None) -> JSONResponse:
    """A JSON-RPC error, so that MCP clients show the message instead of a bare HTTP status."""
    return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": code, "message": message}}, status, headers)


def _busy() -> JSONResponse:
    return _error(503, SERVER_BUSY, "Server busy. Retry in a few seconds.", {"Retry-After": "1"})


def _refusal_on_reading(body: bytes) -> JSONResponse | None:
    """Parse strictly, and refuse what's left of what the SDK shouldn't see.

    The SDK's newest protocol path parses with `json.loads`, which also decodes UTF-16 and a BOM. `_too_complex` can't read
    those, so nothing `pydantic_core.from_json` refuses may reach the SDK. No tool asks for input, so `inputResponses`,
    which is validated before any tool runs, has no use here, and only parsing finds it: its key can be escaped.
    """
    try:
        request = pydantic_core.from_json(body)
    except ValueError:
        return _error(400, PARSE_ERROR, "The request isn't UTF-8 JSON.")
    params = request.get("params") if isinstance(request, dict) else None
    if isinstance(params, dict) and "inputResponses" in params:
        return _error(400, INVALID_REQUEST, "This server doesn't take inputResponses.")
    return None


def _may_be_large(scope: Scope) -> bool:
    headers = Headers(scope=scope)
    length = headers.get("content-length")
    return length is None or "transfer-encoding" in headers or int(length) > LARGE_BODY_BYTES


async def _read_and_drop(receive: Receive) -> None:
    """Read a refused body without keeping it, so that the client gets to read the refusal."""
    left = MAX_REQUEST_BODY_BYTES
    while left > 0:
        message = await receive()
        if message["type"] != "http.request" or not message.get("more_body"):
            return
        left -= len(message.get("body", b""))


def _error_code(result: CallToolResult) -> str:
    """The code the agent got. Never raises: a call must not fail over its log line."""
    try:
        # Only an error about the response's size comes without structured content.
        return str((result.structured_content or json.loads(result.content[0].text))["code"])
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return "tool_error"


def _refusal_code(request: Request, refusal: Response) -> str:
    """Why a tool call was refused before the tool ran. The status can't tell: some clients get the refusal as a 200."""
    challenge = refusal.headers.get("www-authenticate", "")
    if 'error="insufficient_scope"' in challenge:
        return "insufficient_scope"
    if challenge:
        return "invalid_token" if "authorization" in request.headers else "sign_in_required"
    return "rate_limited" if refusal.status_code == 429 else "authorization_unavailable"


class AdmitRequests:
    """Refuse a `POST /mcp` that would cost too much, before the SDK parses it.

    The SDK validates what it's sent item by item, so a small body can take far more memory and CPU than its size, and
    it keeps going after a client disconnects, so a proxy that counts open requests can't bound the work. Large bodies
    count from when they arrive, because reading them takes memory too. Requests over a limit are refused rather than
    queued, because a queue would hold the bodies just the same.
    """

    def __init__(self, app: ASGIApp, path: str = "/mcp", security=None, tools: frozenset[str] = frozenset()) -> None:
        self.app = app
        self.path = path.rstrip("/")
        self.tools = tools
        self.security = TransportSecurityMiddleware(security) if security else None
        self.read_body = RequestBodyLimitMiddleware(self.log_tool_call, MAX_REQUEST_BODY_BYTES)
        self.active = 0
        self.active_large = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].rstrip("/") != self.path or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return

        large = _may_be_large(scope)
        if large and self.active_large >= MAX_LARGE_BODIES:
            await _read_and_drop(receive)
            await _busy()(scope, receive, send)
            return
        self.active_large += large
        try:
            await self.read_body(scope, receive, send)
        finally:
            self.active_large -= large

    async def log_tool_call(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Write one line per tool call. A failed one is usually an HTTP 200, so an access log can't show it."""
        entry: dict[str, Any] = {}
        started = time.monotonic()

        async def note_status(message: Message) -> None:
            if message["type"] == "http.response.start":
                entry["status"] = message["status"]
            await send(message)

        logged = oauth.tool_call.set(entry)
        try:
            await self.admit(scope, receive, note_status)
        finally:
            oauth.tool_call.reset(logged)
            if "tool" in entry:
                # What the caller sent (arguments, unknown tool names) and error texts stay out: they can hold user data.
                request_log.info(json.dumps({
                    "kind": "request", **entry, "duration_ms": round((time.monotonic() - started) * 1000),
                    "user_agent": Headers(scope=scope).get("user-agent", "")[:MAX_LOGGED_USER_AGENT]}))

    async def admit(self, scope: Scope, receive: Receive, send: Send) -> None:
        message = await receive()
        if message["type"] != "http.request" or message.get("more_body"):
            return  # The client left before the body ended.

        body = message.get("body", b"")
        if _too_complex(body):
            refusal = _error(400, INVALID_REQUEST, "The request has too many values or is nested too deeply.")
            await refusal(scope, receive, send)
            return
        if self.active >= MAX_REQUESTS:
            await _busy()(scope, receive, send)
            return

        pending = [message]

        async def replay() -> Message:
            return pending.pop() if pending else await receive()

        self.active += 1
        try:
            refusal = _refusal_on_reading(body)
            rpc = None
            if not refusal and settings.oauth_resource:
                request = Request(scope)
                refusal = await self.security.validate_request(request, is_post=True) if self.security else None
                if not refusal:
                    rpc = pydantic_core.from_json(body)
                    refusal = await oauth.admit(request, rpc)
                    if refusal and isinstance(rpc, dict) and rpc.get("method") == "tools/call":
                        params = rpc.get("params")
                        name = params.get("name") if isinstance(params, dict) else None
                        oauth.tool_call.get().update(
                            tool=name if isinstance(name, str) and name in self.tools else "unknown",
                            tool_code=_refusal_code(request, refusal))
            if (not refusal and not settings.oauth_resource and any(
                    h.lower().startswith(("bearer mshoa_", "bearer mshod_")) for h in Headers(scope=scope).getlist("authorization"))):
                refusal = _error(401, -32001, "The OAuth connection is unavailable.", {"Cache-Control": "no-store"})
            if refusal:
                await refusal(scope, receive, send)
            elif isinstance(rpc, dict) and rpc.get("method") == "tools/list":
                await self.app(scope, replay, oauth.tool_list_sender(send))
            else:
                await self.app(scope, replay, send)
        finally:
            self.active -= 1


class ArgumentLimitedServer(MCPServer):
    async def call_tool(self, name: str, arguments: dict[str, Any], context: Any = None) -> Any:
        """Note for the log which tool ran and the code it failed with."""
        entry = oauth.tool_call.get()
        if entry is None:  # Not over HTTP.
            return await self._call_tool(name, arguments, context)
        entry["tool"] = name if self._tool_manager.get_tool(name) else "unknown"
        entry["tool_code"] = "unexpected_error"
        try:
            result = await self._call_tool(name, arguments, context)
        except UnexpectedToolError:
            raise
        except ToolError:  # Tools return their own errors, so this is a refusal of the name or the arguments.
            entry["tool_code"] = "invalid_argument"
            raise
        if getattr(result, "is_error", False):
            entry["tool_code"] = _error_code(result)
        else:
            del entry["tool_code"]
        return result

    async def _call_tool(self, name: str, arguments: dict[str, Any], context: Any) -> Any:
        """Refuse a call that asks for a preview the tool doesn't have, and one with too many argument values, before the
        SDK validates them.

        Validation reports every bad item of a list, and the SDK puts all of that into the error it returns and logs.
        """
        tool = self._tool_manager.get_tool(name)
        # The SDK drops arguments a tool doesn't take, so a preview asked for with confirm=false would do the write.
        if (tool and "confirm" in arguments and "confirm" not in tool.parameters.get("properties", {})
                and not tool.annotations.read_only_hint):
            raise tool_error("no_preview", f"{name} takes no `confirm` and has no preview: it runs as soon as it is called. "
                             "Nothing was sent.",
                             "Make sure the user wants this, including what its description says is lost, then call it again "
                             "without `confirm`.")
        # The SDK parses a string given for a field that isn't a plain string, so count what it would see.
        parsed = tool.fn_metadata.pre_parse_json(arguments) if tool else arguments
        count, pending = 0, list(parsed.values())
        while pending:
            value = pending.pop()
            count += 1
            if count > MAX_ARGUMENT_VALUES:
                raise invalid_argument(f"A tool call can't have more than {MAX_ARGUMENT_VALUES} argument values.")
            if isinstance(value, dict):
                pending.extend(value.values())
            elif isinstance(value, list):
                pending.extend(value)
        selected = oauth.current_tool.set(name)
        action = oauth.action_inputs.set((oauth.console_only(name, parsed), parsed.get("operation_id")))
        try:
            return await super().call_tool(name, arguments, context)
        finally:
            oauth.action_inputs.reset(action)
            oauth.current_tool.reset(selected)



def create_server() -> MCPServer:
    server = ArgumentLimitedServer(
        name="meshive",
        title="Meshive GPU Cloud",
        version=__version__,
        instructions=INSTRUCTIONS,
        website_url="https://meshive.ai",
        # Tools don't change while the server runs, so there is nothing to subscribe to. Serving `subscriptions/listen`
        # would hold an idle stream per client, and a client behind a buffering proxy would wait out its own timeout.
        subscriptions=False,
    )
    register_all(server)

    @server.custom_route("/.well-known/openai-apps-challenge", methods=["GET"], include_in_schema=False)
    async def openai_apps_challenge(_: Request) -> PlainTextResponse:
        token = settings.openai_apps_challenge
        return PlainTextResponse(token, status_code=200 if token else 404, headers={"Cache-Control": "no-store"})

    @server.custom_route("/.well-known/oauth-protected-resource", methods=["GET"], include_in_schema=False)
    @server.custom_route("/.well-known/oauth-protected-resource/mcp", methods=["GET"], include_in_schema=False)
    async def resource_metadata(_: Request):
        if not settings.oauth_resource:
            return JSONResponse({}, 404)
        return JSONResponse(oauth.metadata())

    @server.custom_route("/healthz", methods=["GET"], include_in_schema=False)
    async def healthz(_: Request) -> JSONResponse:
        # For verifying deployments: which MCP commit runs with which SDK (version, commit). Revisions are baked in at image build (Dockerfile, ci.yml).
        return JSONResponse({"status": "ok", "version": __version__,
                             "revision": os.environ.get("MESHIVE_MCP_REVISION") or None,
                             "sdk_version": meshive.__version__,
                             "sdk_revision": os.environ.get("MESHIVE_SDK_REVISION") or None})

    return server


def create_http_app(server: MCPServer | None = None) -> Starlette:
    server = server or create_server()
    if settings.allowed_hosts:
        security = TransportSecuritySettings(enable_dns_rebinding_protection=True,
                                             allowed_hosts=settings.allowed_hosts)
    else:
        # Behind the ingress, Host is the public domain, so the default check blocks requests. The ingress handles protection.
        security = TransportSecuritySettings(enable_dns_rebinding_protection=False)
    app = server.streamable_http_app(
        streamable_http_path="/mcp",
        json_response=True,
        stateless_http=True,
        transport_security=security,
    )
    app.add_middleware(RefuseStreams)
    app.add_middleware(AdmitRequests, security=security,
                       tools=frozenset(tool.name for tool in server._tool_manager.list_tools()))
    # Last added runs outermost, so this also covers every refusal above.
    app.add_middleware(OmitContentLength)
    return app
