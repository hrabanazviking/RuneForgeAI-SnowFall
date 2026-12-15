"""MCP surface with identical gating (SF-019; SF-037 full product).
Clean-room, original code. Admission disciplines shaped on the house
survey patterns (Tviheimr / Samverk / Heimdall): a caller is admitted
only with a credential, admission never implies approval, and the
judge is separate from every caller.

The brain exposes the SAME gated action surface as an MCP server:
every actuating call becomes a Proposal(source='mcp') through the
SF-009 Gatekeeper, so an external caller receives exactly the verdict
an internal surface would: allow / confirm / deny / escalate - except
that a confirm verdict is never handed back to the caller. It is
resolved with the HUMAN through the shared SF-011 confirmation
component (ConfirmationManager): the caller waits and receives only
the FINAL verdict (allow after human approval + execution, or deny).
No MCP method, tool, argument or response path lets a caller approve
its own request: there is no approve tool, caller-supplied approval
flags are stripped and ignored, and Gatekeeper.approve is reached
only from the human confirmation result inside this module.

Transports: stdio (local process, SF-008 behaviour preserved) or
loopback HTTP with a bearer token. The token, endpoint host/port,
non-loopback opt-in and TLS paths come ONLY from config / environment
/ keyring-style configuration (Config mcp_* fields, SNOWFALL_MCP_*);
no address or token is hardcoded and the token is never logged
(HTTP handler logging is suppressed and headers are never recorded).
Binding beyond loopback is off by default: it requires the explicit
mcp_allow_nonloopback configuration AND encrypted transport (TLS
cert + key configured); validate_bind refuses otherwise and says why.
Connecting over HTTP without the bearer token fails (401 / error).

Interruption (SF-018): the server registers an 'mcp' component with
the InterruptController; an interrupt cancels in-flight MCP-requested
actions through the same shared cleanup as planner-requested ones -
in-flight entries are cancelled, never executed after the interrupt.
"""
from __future__ import annotations
import hmac, ipaddress, json, os, sys, threading

TOOLS = [{"name": "snowfall_status", "description": "Report brain/session status (no actuation)."}, {"name": "snowfall_propose", "description": "Propose an action; execution requires a Hugr Gate verdict (SF-009)."}]
GAME_TOOL = {"name": "snowfall_game_dispatch", "description": "Dispatch one Game-profile action through SnowFall's own SF-035 fast lane / gate route with identical gating (SF-037)."}
LOOPBACK_NAMES = frozenset(("localhost",))
SELF_APPROVAL_KEYS = frozenset(("approve", "approved", "approval", "confirm", "confirmed", "human_approved", "self_approve", "grant", "remember"))

class McpBindError(ValueError):
    """Binding refused by the admission rules; the message says why."""

class McpAuthError(Exception):
    """No valid bearer credential was presented."""

def is_loopback_host(host):
    h = str(host or "").strip().lower()
    if h in LOOPBACK_NAMES: return True
    try: ip = ipaddress.ip_address(h)
    except ValueError: return False
    return bool(ip.is_loopback)

def validate_bind(host, config=None):
    h = str(host or getattr(config, "mcp_host", "") or "localhost")
    if is_loopback_host(h):
        return {"host": h, "loopback": True, "tls": False}
    allow = bool(getattr(config, "mcp_allow_nonloopback", False)) if config is not None else False
    cert = str(getattr(config, "mcp_tls_cert", "") or "") if config is not None else ""
    key = str(getattr(config, "mcp_tls_key", "") or "") if config is not None else ""
    if not allow:
        raise McpBindError(f"refusing to bind MCP beyond loopback (host={h!r}): non-loopback binding is off by default; enable it explicitly with mcp_allow_nonloopback / SNOWFALL_MCP_ALLOW_NONLOOPBACK and configure encrypted transport (mcp_tls_cert + mcp_tls_key)")
    if not (cert and key):
        raise McpBindError(f"refusing to bind MCP beyond loopback (host={h!r}): non-loopback binding requires encrypted transport; configure mcp_tls_cert and mcp_tls_key (SNOWFALL_MCP_TLS_CERT / SNOWFALL_MCP_TLS_KEY)")
    return {"host": h, "loopback": False, "tls": True, "cert": cert, "key": key}

class McpSurface:
    """Interrupt subscriber tracking in-flight MCP-requested actions."""
    def __init__(self):
        self.name = "mcp"; self.inflight = {}; self.cancelled = []; self.interrupts = []
    def begin(self, command_id):
        ev = threading.Event(); self.inflight[str(command_id)] = ev; return ev
    def finish(self, command_id):
        self.inflight.pop(str(command_id), None)
    def is_cancelled(self, command_id):
        ev = self.inflight.get(str(command_id)); return bool(ev is not None and ev.is_set())
    def cancel_event(self, command_id):
        return self.inflight.get(str(command_id))
    def on_interrupt(self, interrupt, report=None):
        self.interrupts.append(getattr(interrupt, "level", str(interrupt)))
        hit = []
        for cid, ev in list(self.inflight.items()):
            ev.set(); hit.append(cid); self.cancelled.append(cid)
        return {"component": "mcp", "honoured": getattr(interrupt, "level", ""), "cancelled": hit}

def _final_from_gate_result(res, command_id):
    if not isinstance(res, dict): return {"command_id": command_id, "verdict": "deny", "executed": False, "status": "denied", "reason": "bad_gate_result"}
    if res.get("executed"): verdict = "allow"
    elif res.get("status") == "ok": verdict = "allow"
    elif res.get("status") in ("escalated",): verdict = "escalate"
    elif res.get("verdict") in ("allow", "deny", "escalate"): verdict = res["verdict"]
    elif res.get("status") in ("denied", "rejected", "dropped_paused"): verdict = "deny"
    else: verdict = "deny"
    return {"command_id": command_id, "verdict": verdict, "executed": bool(res.get("executed")), "status": res.get("status", verdict), "reason": str(res.get("reason", "") or "")}

class McpServer:
    def __init__(self, gatekeeper=None, executor=None, confirmation_manager=None, config=None, token=None, interrupt_controller=None, game_session=None, secret_store=None):
        self.gatekeeper = gatekeeper; self.executor = executor
        self.confirmation_manager = confirmation_manager; self.config = config
        if token is None: token = getattr(config, "mcp_token", "") if config is not None else ""
        if not token: token = os.environ.get("SNOWFALL_MCP_TOKEN", "")
        if not token:
            # SF-037: keyring is the third and last token source (SF-029
            # store interface); the value is compared, never logged.
            try:
                store = secret_store
                if store is None:
                    from snowfall.brain.providers import default_secret_store
                    store = default_secret_store(config)
                token = store.get("mcp", "bearer_token") or ""
            except Exception:
                token = ""
        self._token = str(token or "")
        self.surface = McpSurface(); self.controller = interrupt_controller; self.game_session = game_session
        if interrupt_controller is not None:
            interrupt_controller.register_component("mcp", self.surface)
    # -- admission --
    def authenticate(self, provided):
        if not self._token: return False
        return hmac.compare_digest(str(provided or ""), self._token)
    def require_auth(self, provided):
        if not self.authenticate(provided): raise McpAuthError("unauthorized: a valid bearer token is required (SNOWFALL_MCP_TOKEN / config mcp token)")
    # -- core dispatch --
    def handle_message(self, msg, provided_token=None, transport="stdio", require_auth=False):
        if transport == "http" or require_auth:
            try: self.require_auth(provided_token)
            except McpAuthError as exc:
                return {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32002, "message": str(exc)}}
        return self._dispatch(msg)
    def _dispatch(self, msg):
        m = msg.get("method", "")
        if m == "initialize": return {"jsonrpc": "2.0", "id": msg.get("id"), "result": {"serverInfo": {"name": "snowfall", "version": "0.1.0"}, "capabilities": {"tools": {}}}}
        if m == "tools/list": return {"jsonrpc": "2.0", "id": msg.get("id"), "result": {"tools": self._tools()}}
        if m == "tools/call":
            name = (msg.get("params") or {}).get("name", "")
            if name == "snowfall_status": return {"jsonrpc": "2.0", "id": msg.get("id"), "result": {"content": [{"type": "text", "text": self._status_text()}]}}
            if name == "snowfall_propose":
                if self.gatekeeper is None:
                    return {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32001, "message": "actuation requires a Hugr Gate verdict; not executed"}}
                final = self.propose((msg.get("params") or {}).get("arguments") or {})
                return {"jsonrpc": "2.0", "id": msg.get("id"), "result": {"content": [{"type": "text", "text": json.dumps(final, sort_keys=True)}], "structuredContent": final}}
            if name == "snowfall_game_dispatch":
                if self.game_session is None:
                    return {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32001, "message": "game profile unavailable: no live Game session in this server (fail closed)"}}
                final = self.game_dispatch((msg.get("params") or {}).get("arguments") or {})
                return {"jsonrpc": "2.0", "id": msg.get("id"), "result": {"content": [{"type": "text", "text": json.dumps(final, sort_keys=True)}], "structuredContent": final}}
            return {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32601, "message": f"unknown tool {name!r}; MCP callers cannot approve their own requests - confirmations are decided by the human only"}}
        return {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32601, "message": f"unknown method {m!r}"}}
    def _tools(self):
        tools = list(TOOLS)
        if self.game_session is not None: tools.append(GAME_TOOL)
        return tools
    # -- SF-037: Game profile through the same gating --
    def game_dispatch(self, args):
        args = dict(args or {})
        for k in [k for k in list(args) if str(k).lower() in SELF_APPROVAL_KEYS]: args.pop(k, None)
        payload = dict(args.get("payload") or {})
        for k in [k for k in list(payload) if str(k).lower() in SELF_APPROVAL_KEYS]: payload.pop(k, None)
        name = str(args.get("name") or args.get("command_id") or "game-action")
        action = {"name": name, "verb": str(args.get("verb", "move")), "payload": payload,
                  "leaves_game": bool(args.get("leaves_game")), "detail": str(args.get("detail") or "")}
        gs = self.game_session
        # The GameSession is SnowFall's own SF-035 surface: fast lane for
        # observe/navigate, gate route (with the shared human confirm
        # resolution SF-037 added there) for everything above navigate.
        if getattr(gs, "confirmation_manager", None) is None and self.confirmation_manager is not None:
            gs.confirmation_manager = self.confirmation_manager
        if getattr(gs, "gatekeeper", None) is None and self.gatekeeper is not None:
            gs.gatekeeper = self.gatekeeper
        res = gs.dispatch(action)
        cid = f"{getattr(gs, 'session_id', 'game')}-{name}"
        executed = bool(res.get("executed") or res.get("ok"))
        if executed: verdict = "allow"
        elif res.get("gate_outcome") == "escalated": verdict = "escalate"
        else: verdict = "deny"
        return {"command_id": cid, "verdict": verdict, "executed": executed,
                "status": "ok" if executed else str(res.get("reason") or res.get("gate_outcome") or "denied"),
                "reason": str(res.get("reason") or ""), "route": str(res.get("route") or ""),
                "class": str(res.get("class") or ""), "gate_outcome": str(res.get("gate_outcome") or ""),
                "latency_ms": res.get("latency_ms")}
    def _status_text(self):
        if self.gatekeeper is None: return "snowfall mcp: no live session in this entry process"
        try: st = self.gatekeeper.gate_status()
        except Exception: st = {}
        return f"snowfall mcp: gate reachable={st.get('reachable')} acting_paused={st.get('acting_paused')} game={self.game_session is not None}"
    # -- the gated propose path --
    def propose(self, args):
        args = dict(args or {})
        stripped = [k for k in list(args) if str(k).lower() in SELF_APPROVAL_KEYS]
        for k in stripped: args.pop(k, None)
        from snowfall.brain.gate import Proposal
        prop = Proposal(command_id=str(args.get("command_id", "")), verb=str(args.get("verb", "")), task_id=str(args.get("task_id", "")), source="mcp", target=args.get("target"), payload=dict(args.get("payload") or {}), class_hint=str(args.get("class_hint", "")))
        mode = str(args.get("mode", "drive"))
        cid = prop.command_id
        self.surface.begin(cid)
        def run(pr):
            if self.surface.is_cancelled(cid) or (self.controller is not None and getattr(self.controller, "stopped", False)):
                return {"cancelled": True, "did": cid}
            rec = (self.executor or (lambda p: {"recorded": p.command_id}))(pr)
            if self.surface.is_cancelled(cid):
                return {"cancelled": True, "did": cid}
            return rec
        try:
            res = self.gatekeeper.execute_with_gate(prop, run, mode=mode)
            if self.surface.is_cancelled(cid):
                return {"command_id": cid, "verdict": "deny", "executed": False, "status": "cancelled", "reason": "interrupted"}
            if isinstance(res, dict) and isinstance(res.get("record"), dict) and res["record"].get("cancelled"):
                return {"command_id": cid, "verdict": "deny", "executed": False, "status": "cancelled", "reason": "interrupted"}
            if isinstance(res, dict) and res.get("status") == "confirm_pending":
                return self._resolve_confirm(prop, run, mode, res)
            return _final_from_gate_result(res, cid)
        finally:
            self.surface.finish(cid)
    def _resolve_confirm(self, prop, run, mode, res):
        cid = prop.command_id
        if self.confirmation_manager is None:
            return {"command_id": cid, "verdict": "deny", "executed": False, "status": "denied", "reason": "confirmation_surface_unavailable"}
        pend = self.gatekeeper.confirmations.get(cid)
        final_class = pend.final_class if pend is not None else prop.final_class
        from snowfall.brain.confirmations import request_for
        req = request_for(cid, prop.verb, dict(prop.payload or {}), application="mcp", final_class=final_class)
        result = self.confirmation_manager.confirm(req)
        if self.surface.is_cancelled(cid):
            return {"command_id": cid, "verdict": "deny", "executed": False, "status": "cancelled", "reason": "interrupted"}
        if not result.approved:
            return {"command_id": cid, "verdict": "deny", "executed": False, "status": "denied", "reason": f"human_confirmation_{result.outcome}"}
        if not self.gatekeeper.approve(cid, prop):
            return {"command_id": cid, "verdict": "deny", "executed": False, "status": "denied", "reason": "approval_failed"}
        res2 = self.gatekeeper.confirm_and_execute(prop, run, mode=mode)
        if isinstance(res2, dict) and isinstance(res2.get("record"), dict) and res2["record"].get("cancelled"):
            return {"command_id": cid, "verdict": "deny", "executed": False, "status": "cancelled", "reason": "interrupted"}
        return _final_from_gate_result(res2, cid)

def handle(msg: dict, gatekeeper=None, executor=None, confirmation_manager=None, config=None, interrupt_controller=None, game_session=None) -> dict:
    """SF-008-compatible entry: bare handle() with no gatekeeper keeps the
    original stub behaviour (tools/list + status, actuation refused)."""
    srv = McpServer(gatekeeper=gatekeeper, executor=executor, confirmation_manager=confirmation_manager, config=config, interrupt_controller=interrupt_controller, game_session=game_session)
    return srv.handle_message(msg)

def make_http_server(server: McpServer, host=None, port=None, config=None):
    """Real loopback HTTP transport (stdlib only). Bearer auth on every
    request; the token is compared, never logged. Non-loopback binds go
    through validate_bind and are refused unless explicitly configured
    with encrypted transport."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    cfg = config if config is not None else server.config
    h = str(host or getattr(cfg, "mcp_host", "") or getattr(server.config, "mcp_host", "") or "localhost")
    p = int(port if port is not None else (getattr(cfg, "mcp_port", 0) or 0))
    info = validate_bind(h, cfg)
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, code, obj):
            body = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_POST(self):
            auth = self.headers.get("Authorization", "")
            provided = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
            if not server.authenticate(provided):
                self._send(401, {"jsonrpc": "2.0", "id": None, "error": {"code": -32002, "message": "unauthorized: bearer token required"}}); return
            try: n = int(self.headers.get("Content-Length") or 0)
            except ValueError: n = 0
            try: msg = json.loads(self.rfile.read(n) or b"{}")
            except Exception: self._send(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}); return
            self._send(200, server.handle_message(msg, provided_token=provided, transport="http"))
        def do_GET(self):
            self._send(404, {"error": "not found"})
    httpd = ThreadingHTTPServer((h, p), H)
    if info.get("tls"):
        import ssl
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(info["cert"], info["key"]); httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
    return httpd

def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line: continue
        try: msg = json.loads(line)
        except Exception: continue
        sys.stdout.write(json.dumps(handle(msg)) + "\n"); sys.stdout.flush()
    return 0
if __name__ == "__main__": sys.exit(main())
