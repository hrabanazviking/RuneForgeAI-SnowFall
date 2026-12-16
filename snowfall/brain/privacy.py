"""SF-045: the privacy surface - "what leaves your computer".

The plain-language privacy account is GENERATED from the actual
provider registry (built from the live config, SF-012/SF-028) and the
config schema, so it cannot drift from the code: add a provider to the
registry and the account changes; the shipped docs/PRIVACY.md is
checked against a fresh generation by the SF-045 battery.

Facts the account states, all grounded in shipped behaviour:
- which providers receive frames, audio, or transcripts, per role;
- frames are never saved by default (SF-004 keeps pixels only in the
  in-flight pipeline; the journal carries metadata, SF-008);
- logs hold action text and timings, not images (SF-008/SF-011/SF-015);
- keys sit in the OS keyring and are held by the brain only (SF-029);
- a local-only configuration sends nothing off the machine.

The running session's data posture (SessionPosture) is built from the
same registry + account machinery, so the in-app posture view and the
document agree field for field by construction - and the battery
proves it for cloud, hybrid, and local configurations.
"""
from __future__ import annotations

import dataclasses
import urllib.parse

from .providers import ROLES, is_local_host, parse_provider_spec

# What each provider role can receive, grounded in the HttpProvider
# surface (SF-012): complete() carries text/transcripts,
# send_frame_payload() carries frames, transcribe() carries audio,
# the realtime lane carries all three.
ROLE_DATA = {
    "planner": ("frames", "transcripts", "task text"),
    "decider": ("frames", "task text"),
    "realtime": ("frames", "audio", "transcripts"),
    "transcriber": ("audio",),
}
GATE_DATA = ("action text and timings",)  # never images, never secrets (SF-009/SF-011)

FRAMES_SAVED_BY_DEFAULT = False
LOGS_HOLD = "action text and timings, not images"
KEYS_WHERE = "the OS keyring; held by the brain only, never written to logs or sent to the client"


def _host_of(endpoint):
    e = str(endpoint or "").strip()
    if not e:
        return ""
    p = urllib.parse.urlparse(e if "://" in e else "//" + e)
    return p.hostname or ""


@dataclasses.dataclass(frozen=True)
class RegistryEntry:
    name: str            # role name, or "hugr_gate"
    vendor: str = ""
    model: str = ""
    endpoint: str = ""
    host: str = ""
    local: bool = True
    configured: bool = False
    receives: tuple = ()

    def to_dict(self):
        return {"name": self.name, "vendor": self.vendor, "model": self.model,
                "endpoint": self.endpoint, "host": self.host,
                "local": bool(self.local), "configured": bool(self.configured),
                "receives": list(self.receives)}


def registry_from_config(config):
    """The actual provider registry for a config: one entry per SF-012
    role (configured or not) plus the Hugr Gate entry when a gate
    address is configured. Locality is decided by the SF-012
    is_local_host check on the endpoint host - never by vendor name."""
    entries = []
    for role in ROLES:
        spec = getattr(config, f"provider_{role}", "") or ""
        endpoint = getattr(config, f"provider_{role}_endpoint", "") or ""
        parsed = parse_provider_spec(spec) if str(spec).strip() else None
        host = _host_of(endpoint)
        entries.append(RegistryEntry(
            name=role,
            vendor=parsed[0] if parsed else "",
            model=parsed[1] if parsed else "",
            endpoint=endpoint, host=host,
            local=is_local_host(host) if host else True,
            configured=bool(parsed),
            receives=ROLE_DATA[role] if parsed else ()))
    gate_url = getattr(config, "hugr_gate_url", "") or ""
    if str(gate_url).strip():
        host = _host_of(gate_url)
        entries.append(RegistryEntry(
            name="hugr_gate", vendor="hugr-gate", model="",
            endpoint=gate_url, host=host,
            local=is_local_host(host) if host else True,
            configured=True, receives=GATE_DATA))
    return tuple(entries)


def profile_of(entries):
    """local-only / hybrid / cloud from the configured entries only."""
    conf = [e for e in entries if e.configured]
    if not conf:
        return "local-only"
    if all(e.local for e in conf):
        return "local-only"
    if all(not e.local for e in conf):
        return "cloud"
    return "hybrid"


def build_account(config, registry=None):
    """The structured privacy account for a config. `registry` may be
    injected (the drift test does exactly this); by default it is built
    from the config itself, so the account follows the code."""
    entries = tuple(registry) if registry is not None else registry_from_config(config)
    profile = profile_of(entries)
    off = [e for e in entries if e.configured and not e.local]
    return {
        "profile": profile,
        "sends_off_machine": bool(off),
        "local_only_claim": profile == "local-only",
        "providers": [e.to_dict() for e in entries],
        "frames_saved_by_default": FRAMES_SAVED_BY_DEFAULT,
        "logs_hold": LOGS_HOLD,
        "keys_where": KEYS_WHERE,
        "keyring_service": getattr(config, "provider_keyring_service", "") or "snowfall",
        "live_audio_streaming_enabled": bool(getattr(config, "voice_live_audio_streaming_enabled", False)),
    }


def generate_markdown(account):
    """Plain-language rendering of the structured account. Pure
    function of the account dict - same registry in, same text out."""
    lines = ["# What leaves your computer", "",
             "This document is generated from SnowFall's actual provider registry and "
             "configuration. If the configuration changes, this document changes with it.", ""]
    prof = account["profile"]
    if account["local_only_claim"]:
        lines += ["## Your current setup: local-only", "",
                  "Every provider in this configuration runs on this machine (or none is "
                  "configured at all). **Nothing is sent off this machine.**", ""]
    elif prof == "hybrid":
        lines += ["## Your current setup: hybrid", "",
                  "Some providers run on this machine and some are remote. The remote "
                  "ones listed below receive the data named beside them; the local "
                  "ones receive nothing from off this machine.", ""]
    else:
        lines += ["## Your current setup: cloud", "",
                  "The providers in this configuration are remote. Each one receives "
                  "only the data named beside it below.", ""]
    lines += ["## Who receives what", ""]
    for p in account["providers"]:
        if not p["configured"]:
            lines.append(f"- **{p['name']}**: not configured - receives nothing.")
        else:
            where = "on this machine" if p["local"] else f"remote ({p['host']})"
            label = f"{p['vendor']}:{p['model']}" if p["model"] else p["vendor"]
            lines.append(f"- **{p['name']}** ({label}, {where}): receives "
                         + ", ".join(p["receives"]) + ".")
    lines += ["", "## What never leaves, and what is never kept", "",
              "- **Frames are never saved by default.** Screen images exist only "
              "while they are being used; they are not written to disk.",
              f"- **Logs hold {account['logs_hold']}.** You can read everything "
              "SnowFall did - as words and timings, not as pictures of your screen.",
              f"- **Keys sit in {account['keys_where']}.** They are stored in the "
              f"OS keyring (service \"{account['keyring_service']}\").",
              "- **Raw microphone audio is not streamed to a live provider** "
              + ("(enabled in this configuration)." if account["live_audio_streaming_enabled"]
                 else "unless you turn that setting on; in this configuration it is off. "
                      "Providers receive transcripts, not your voice."), ""]
    return "\n".join(lines)


class SessionPosture:
    """The running session's data posture, shown on demand. Built from
    the same registry + account machinery as the document, over the
    session's live config, so view and document cannot disagree."""

    def __init__(self, config, registry=None, vr_wearing_line=None):
        self.account = build_account(config, registry=registry)
        self.vr_wearing_line = vr_wearing_line

    @classmethod
    def from_session(cls, session, vr_session=None):
        cfg = getattr(session, "config", None)
        if cfg is None:
            raise ValueError("session carries no config to read posture from")
        line = None
        if vr_session is not None:
            line = vr_session.wearing_line()
        return cls(cfg, vr_wearing_line=line)

    def to_dict(self):
        return dict(self.account)

    def render_text(self):
        a = self.account
        out = [f"Data posture: {a['profile']}",
               f"Sends off this machine: {'yes' if a['sends_off_machine'] else 'no'}",
               f"Frames saved by default: {'yes' if a['frames_saved_by_default'] else 'no'}",
               f"Logs hold: {a['logs_hold']}",
               f"Keys: {a['keys_where']}"]
        for p in a["providers"]:
            if p["configured"]:
                out.append(f"  {p['name']}: {'local' if p['local'] else 'remote ' + p['host']} "
                           f"receives {', '.join(p['receives'])}")
            else:
                out.append(f"  {p['name']}: not configured")
        if self.vr_wearing_line:
            out.append(self.vr_wearing_line)
        return "\n".join(out)
