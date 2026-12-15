"""SnowFall accessibility snapshot exchange (SF-005).
Clean-room, original code. Builds on SF-002 envelope/journal/results,
SF-003 target binding, SF-004 frame seq / geometry_version.

Flow (Wire section 10.1): brain -> client `ax.query` carrying a
`query_id` (and optionally a target); client -> brain `ax.result`
(answering that query_id) plus `ax.elements`, an element table bound to
a frame by that frame's `seq` (and geometry_version). Per element: a
short-lived id (table id + index `n`), role, name, bounds, available
actions, editable flag, sensitive flag. Element entries NEVER carry a
value: privacy by construction, not by redaction after the fact.

Pruning and cap (Wire 10.2): the tree is pruned to actionable nodes
(has actions or is editable) and informative nodes (named label / text /
heading / status class roles, or explicitly informative). A table holds
AT MOST the configured cap (Wire hard cap: 150 entries); a larger tree
is truncated to the cap and sets `truncated`. A RECEIVED table over the
cap is a conformance failure (ax_table_too_large). A table identical to
the previous one may instead set `unchanged`, meaning the prior table
still applies, rather than resending every entry.

TENSION 7 - RESOLVED HERE (recorded in PROJECT_MEMORY_MAP.md):
(a) Rect space: Wire section 10.2 is AUTHORITATIVE (per the T1
    precedent that the Wire schema governs) - element rects on the wire
    are FRAME-RELATIVE pixel rects, relative to the stated frame, NOT
    global coordinates, and must not be reused against a different frame
    without checking frame_seq. The system-wide declared space remains
    global logical coordinates; conversion happens ONLY at boundaries
    through the helpers in this module (frame_rect_to_global_logical,
    global_logical_to_frame_rect, frame_rect_to_global_pixels), each
    carrying the frame's scale explicitly. No unlabelled mixing.
(b) Secure fields: Wire section 10.3 is ADOPTED, the stronger rule over
    the roadmap's role+flag listing - secure text fields AND EVERYTHING
    BENEATH THEM are never listed and never read at all. There is no
    capability that overrides this. Non-secure SENSITIVE elements are
    still listed, as role + sensitive flag only (never a value).

Staleness: element ids live only inside their table. Resolving an id
from a superseded table returns a `stale` result (SF-002/T8 result
channel) and no action is taken on a guessed element: an id that does
not parse, names an unknown table, or is out of range is likewise stale.
"""
from __future__ import annotations
import hashlib, json
from dataclasses import dataclass, field
from snowfall.protocol.core import Journal, ProtocolError, make_result

AX_TABLE_TOO_LARGE = "ax_table_too_large"
SECURE_ROLES = {"password", "secure text field", "securefield", "password field"}
INFORMATIVE_ROLES = {"label", "static text", "text", "heading", "status", "alert", "title"}

@dataclass
class AXNode:
    """One node of a fixture / provider accessibility tree. `value` exists
    on the INPUT side only so tests can prove it never crosses; snapshot
    code never copies it into any entry, message, log, or journal line.
    `secure=True` (or a secure role) prunes the whole subtree (Wire 10.3)."""
    role: str; name: str = ""; bounds: tuple = (0, 0, 0, 0)
    actions: tuple = (); editable: bool = False; sensitive: bool = False
    secure: bool = False; value: str = ""; informative: bool = False
    children: tuple = ()

def _is_secure(node: AXNode) -> bool:
    return bool(node.secure) or node.role.strip().lower() in SECURE_ROLES

def _keep(node: AXNode) -> bool:
    if node.actions or node.editable: return True
    if node.informative: return True
    return bool(node.name) and node.role.strip().lower() in INFORMATIVE_ROLES

def _flatten(node: AXNode, out: list):
    """DFS pre-order; a secure node prunes itself AND its whole subtree."""
    if _is_secure(node): return
    if _keep(node): out.append(node)
    for child in node.children: _flatten(child, out)

# ---- coordinate conversion at boundaries (Tension 7a) ----
def frame_rect_to_global_logical(rect, frame_origin_logical, scale: float):
    """Frame-relative pixel rect -> global logical rect.
    global = origin_logical + pixels / scale (per axis, size likewise)."""
    if scale <= 0: raise ValueError("scale must be positive")
    x, y, w, h = rect; ox, oy = frame_origin_logical
    return (ox + x / scale, oy + y / scale, w / scale, h / scale)

def global_logical_to_frame_rect(rect, frame_origin_logical, scale: float):
    """Global logical rect -> frame-relative pixel rect (inverse)."""
    if scale <= 0: raise ValueError("scale must be positive")
    x, y, w, h = rect; ox, oy = frame_origin_logical
    return (round((x - ox) * scale), round((y - oy) * scale), round(w * scale), round(h * scale))

def frame_rect_to_global_pixels(rect, frame_origin_logical, scale: float):
    x, y, w, h = rect; ox, oy = frame_origin_logical
    return (round(ox * scale + x), round(oy * scale + y), w, h)

@dataclass
class AxConfig:
    element_cap: int = 150
    @classmethod
    def from_config(cls, cfg):
        if cfg is None: return cls()
        return cls(element_cap=int(getattr(cfg, "ax_element_cap", 150)))

@dataclass
class ElementTable:
    table_id: str; frame_seq: int; frame_width: int; frame_height: int
    scale: float; geometry_version: int; elements: list
    truncated: bool = False; unchanged: bool = False; previous_table_id: str = ""
    def to_message(self) -> dict:
        return {"type": "ax.elements", "table_id": self.table_id,
                "frame_seq": self.frame_seq, "frame_width": self.frame_width,
                "frame_height": self.frame_height, "scale": self.scale,
                "geometry_version": self.geometry_version,
                "truncated": self.truncated, "unchanged": self.unchanged,
                "previous_table_id": self.previous_table_id,
                "elements": [dict(e) for e in self.elements]}

class AxSnapshotter:
    """Client side: answers ax.query with ax.result + ax.elements."""
    def __init__(self, config=None, journal=None):
        self.cfg = AxConfig.from_config(config); self.journal = journal or Journal()
        self.counter = 0; self.last_fingerprint = None; self.last_table_id = ""
    def handle_query(self, query: dict, root: AXNode, frame_seq: int,
                     frame_width: int, frame_height: int, scale: float = 1.0,
                     geometry_version: int = 0):
        query_id = query.get("query_id", "")
        flat: list = []; _flatten(root, flat)
        truncated = len(flat) > self.cfg.element_cap
        kept = flat[: self.cfg.element_cap]
        self.counter += 1; table_id = f"axt_{self.counter}"
        elements = []
        for n, node in enumerate(kept):
            elements.append({"id": f"{table_id}:{n}", "n": n, "role": node.role,
                             "name": node.name, "bounds": [int(v) for v in node.bounds],
                             "actions": list(node.actions), "editable": bool(node.editable),
                             "sensitive": bool(node.sensitive)})
        fingerprint = hashlib.sha256(json.dumps([{k: v for k, v in e.items() if k != "id"} for e in elements], sort_keys=True).encode()).hexdigest()  # ids embed the table id; content identity excludes them
        unchanged = (fingerprint == self.last_fingerprint)
        if unchanged:
            table = ElementTable(table_id=table_id, frame_seq=frame_seq,
                                 frame_width=frame_width, frame_height=frame_height,
                                 scale=scale, geometry_version=geometry_version,
                                 elements=[], truncated=False, unchanged=True,
                                 previous_table_id=self.last_table_id)
        else:
            table = ElementTable(table_id=table_id, frame_seq=frame_seq,
                                 frame_width=frame_width, frame_height=frame_height,
                                 scale=scale, geometry_version=geometry_version,
                                 elements=elements, truncated=truncated)
            self.last_fingerprint = fingerprint; self.last_table_id = table_id
        self.journal.log("ax_snapshot", f"query_id={query_id} table={table_id} frame_seq={frame_seq} elements={len(table.elements)} truncated={table.truncated} unchanged={table.unchanged}")
        result = {"type": "ax.result", "query_id": query_id, "table_id": table_id,
                  "frame_seq": frame_seq, "count": len(table.elements),
                  "truncated": table.truncated, "unchanged": table.unchanged}
        return result, table

def validate_table(message: dict, cap: int = 150):
    """Receiver-side conformance: a table over the cap fails (Wire 10.2)."""
    elements = message.get("elements", [])
    if len(elements) > cap:
        return ProtocolError(AX_TABLE_TOO_LARGE, f"ax.elements carries {len(elements)} entries, over the hard cap {cap}")
    for e in elements:
        if "value" in e:
            return ProtocolError("ax_value_leak", "element entry carries a value field; values never travel")
    return None

class SnapshotRegistry:
    """Brain side: holds only the CURRENT table. Ids from a superseded
    table resolve to a stale result - never an action on a guess."""
    def __init__(self, journal=None):
        self.journal = journal or Journal(); self.current: ElementTable | None = None
    def register(self, table: ElementTable):
        if table.unchanged and self.current is not None and table.previous_table_id == self.current.table_id:
            # Prior table still applies; rebind it to the new frame.
            self.current = ElementTable(table_id=self.current.table_id,
                frame_seq=table.frame_seq, frame_width=table.frame_width,
                frame_height=table.frame_height, scale=table.scale,
                geometry_version=table.geometry_version,
                elements=self.current.elements, truncated=self.current.truncated)
            return self.current
        self.current = table; return table
    def resolve(self, element_id: str, cmd_id: str = "cmd"):
        """Return (element, None) or (None, stale_result_dict)."""
        stale = make_result(cmd_id, "stale", "stale_target")
        if self.current is None or not isinstance(element_id, str) or ":" not in element_id:
            self.journal.log("ax_stale", f"element={element_id} reason=unparseable-or-no-table"); return None, stale
        table_id, _, n_text = element_id.rpartition(":")
        if table_id != self.current.table_id or not n_text.isdigit():
            self.journal.log("ax_stale", f"element={element_id} reason=superseded-table"); return None, stale
        n = int(n_text)
        if n < 0 or n >= len(self.current.elements):
            self.journal.log("ax_stale", f"element={element_id} reason=out-of-range"); return None, stale
        element = self.current.elements[n]
        if element.get("id") != element_id:
            self.journal.log("ax_stale", f"element={element_id} reason=id-mismatch"); return None, stale
        return element, None
