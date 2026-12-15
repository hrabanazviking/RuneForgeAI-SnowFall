"""Overlay surface model (SF-022). Clean-room, original code.

The overlay is a SEPARATE PROCESS (snowfall/overlay/__main__.py,
supervised by the client like SF-020's overlay child) that only
renders. This module is its render model: ghost cursor, element
highlights, annotations, numbered badges/labels, mode badge, the
confirmation countdown display and an always-available stop button,
plus the degradation banner.

Compositor strategy (documented fallback):
- wlroots compositors (sway, Hyprland, ...): a wlr-layer-shell surface
  on the OVERLAY layer, input region empty (input-transparent),
  keyboard interactivity NONE (focus-free), capture-excluded.
- GNOME (Mutter) / KDE (KWin) fallback: layer-shell is unavailable, so
  the overlay uses an override-redirect / stays-on-top transparent
  window with the same three invariants enforced by construction:
  input_transparent=True (empty input region / click-through),
  takes_focus=False, excluded_from_capture=True (the compositor's
  capture path is asked to omit this surface; SnowFall's OWN capture
  pipeline always omits it - see own_capture()).
The invariants are properties of the model, asserted by the battery on
every rendered frame, on both strategies.

Proof posture (SF-020/SF-021 honest gap, carried): no live interactive
Wayland session in detached runs. PROVEN headless: the render model,
the external-vs-own-capture split (external screenshots INCLUDE the
overlay; SnowFall's own captured frames EXCLUDE it), focus never
moving, the real overlay subprocess lifecycle. STILL OWED: a live
layer-shell surface on a real wlroots seat + the GNOME/KDE fallback
windows on live sessions.
"""
from __future__ import annotations
import time

STRATEGIES = ("layer-shell", "gnome-fallback", "kde-fallback")
LAYER_SHELL_LAYER = "overlay"

def strategy_for(compositor=""):
    c = str(compositor or "").strip().lower()
    if c in ("gnome", "mutter"): return "gnome-fallback"
    if c in ("kde", "kwin", "plasma"): return "kde-fallback"
    return "layer-shell"

class CountdownDisplay:
    """The confirmation countdown as shown on the overlay. Cancel is a
    first-class surface: cancelling resolves the linked gate prompt as
    DENIED (via the callback wired to the SF-018 controller registry -
    no second cleanup path is created here)."""
    def __init__(self, prompt_id="", command_id="", summary="", seconds=0.0, on_cancel=None):
        self.prompt_id = str(prompt_id); self.command_id = str(command_id)
        self.summary = str(summary); self.seconds = float(seconds)
        self.remaining = float(seconds); self.state = "idle"  # idle|running|expired|cancelled
        self.on_cancel = on_cancel; self.started_mono = None
    def start(self, now=None):
        self.started_mono = time.monotonic() if now is None else float(now)
        self.remaining = self.seconds; self.state = "running"; return self
    def tick(self, now=None):
        if self.state != "running": return self.remaining
        now = time.monotonic() if now is None else float(now)
        self.remaining = max(0.0, self.seconds - (now - self.started_mono))
        if self.remaining <= 0.0: self.state = "expired"
        return self.remaining
    def cancel(self, by="countdown_display"):
        if self.state in ("cancelled", "expired"): return self.state
        self.state = "cancelled"
        if self.on_cancel is not None: self.on_cancel(self, by)
        return self.state
    def to_dict(self):
        return {"prompt_id": self.prompt_id, "command_id": self.command_id, "summary": self.summary,
                "seconds": self.seconds, "remaining": round(self.remaining, 3), "state": self.state}

class OverlayState:
    """Everything the overlay renders. The stop button is ALWAYS
    present while the overlay lives (visible in every frame)."""
    def __init__(self, compositor="", mode="dry-run"):
        self.strategy = strategy_for(compositor); self.compositor = str(compositor or "")
        self.mode = str(mode); self.ghost_cursor = None  # (x, y)
        self.highlights = []   # [{x,y,w,h,label}]
        self.annotations = []  # [{x,y,text}]
        self.badges = []       # [{n,x,y,label}] numbered badges/labels
        self.countdown = None  # CountdownDisplay
        self.banner = ""      # degradation banner text; empty = none
        self.stop_button = {"id": "stop", "label": "STOP", "always_available": True, "visible": True}
        self.focus_owner = "fixture"  # who holds focus; overlay NEVER takes it
        self.seq = 0
    # -- invariants, true on every frame by construction --
    @property
    def input_transparent(self): return True
    @property
    def takes_focus(self): return False
    @property
    def excluded_from_capture(self): return True
    def set_mode(self, mode): self.mode = str(mode); return self
    def move_ghost_cursor(self, x, y): self.ghost_cursor = (float(x), float(y)); return self
    def highlight(self, x, y, w, h, label=""):
        self.highlights.append({"x": float(x), "y": float(y), "w": float(w), "h": float(h), "label": str(label)}); return self
    def annotate(self, x, y, text):
        self.annotations.append({"x": float(x), "y": float(y), "text": str(text)}); return self
    def badge(self, n, x, y, label=""):
        self.badges.append({"n": int(n), "x": float(x), "y": float(y), "label": str(label)}); return self
    def show_countdown(self, countdown): self.countdown = countdown; return self
    def clear_countdown(self): self.countdown = None; return self
    def show_banner(self, text): self.banner = str(text); return self
    def clear_banner(self): self.banner = ""; return self
    def render_frame(self):
        """One rendered frame: a plain dict of draw layers. The frame
        itself carries the invariant flags so any consumer (screenshot
        compositor, battery) can assert them from the frame."""
        self.seq += 1
        return {"seq": self.seq, "strategy": self.strategy, "layer": LAYER_SHELL_LAYER if self.strategy == "layer-shell" else "override-redirect-top",
                "input_transparent": True, "takes_focus": False, "excluded_from_capture": True,
                "focus_owner": self.focus_owner,
                "ghost_cursor": list(self.ghost_cursor) if self.ghost_cursor else None,
                "highlights": [dict(h) for h in self.highlights],
                "annotations": [dict(a) for a in self.annotations],
                "badges": [dict(b) for b in self.badges],
                "mode_badge": {"mode": self.mode, "text": f"SnowFall: {self.mode}"},
                "countdown": self.countdown.to_dict() if self.countdown is not None else None,
                "banner": self.banner,
                "stop_button": dict(self.stop_button)}

def external_screenshot(desktop_frame, overlay_frame):
    """A screenshot taken OUTSIDE SnowFall (compositor screenshot):
    the overlay IS visible in it."""
    return {"source": "external", "desktop": desktop_frame, "overlay": overlay_frame,
            "overlay_visible": overlay_frame is not None}

def own_capture(desktop_frame, overlay_frame=None):
    """SnowFall's OWN captured frame: the overlay is EXCLUDED, always -
    the agent never sees its own ghost cursor, badges or countdown."""
    return {"source": "snowfall-capture", "desktop": desktop_frame, "overlay": None,
            "overlay_visible": False}
