"""MCP entry point (SF-008): stdio JSON-lines entry. Tools are listed;
actuating calls are gate-bound and never self-approved here (SF-009
builds the full gate). Clean-room, original code."""
from __future__ import annotations
import json, sys
TOOLS = [{"name": "snowfall_status", "description": "Report brain/session status (no actuation)."}, {"name": "snowfall_propose", "description": "Propose an action; execution requires a Hugr Gate verdict (SF-009)."}]
def handle(msg: dict) -> dict:
    m = msg.get("method", "")
    if m == "initialize": return {"jsonrpc": "2.0", "id": msg.get("id"), "result": {"serverInfo": {"name": "snowfall", "version": "0.1.0"}, "capabilities": {"tools": {}}}}
    if m == "tools/list": return {"jsonrpc": "2.0", "id": msg.get("id"), "result": {"tools": TOOLS}}
    if m == "tools/call":
        name = (msg.get("params") or {}).get("name", "")
        if name == "snowfall_status": return {"jsonrpc": "2.0", "id": msg.get("id"), "result": {"content": [{"type": "text", "text": "snowfall mcp: no live session in this entry process"}]}}
        return {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32001, "message": "actuation requires a Hugr Gate verdict; not executed"}}
    return {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32601, "message": f"unknown method {m!r}"}}
def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line: continue
        try: msg = json.loads(line)
        except Exception: continue
        sys.stdout.write(json.dumps(handle(msg)) + "\n"); sys.stdout.flush()
    return 0
if __name__ == "__main__": sys.exit(main())
