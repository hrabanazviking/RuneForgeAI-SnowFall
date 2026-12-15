"""Provider capability negotiation + conformance probing (SF-028).
Extends SF-012: probe results (real live turns), not declared flags,
decide the negotiated descriptor. Required-cap failure refuses at
connect before any user frame/audio is sent; preferred-cap failure is
logged and shown in plain language with a declared fallback. Every
dropped/downsampled frame, audio segment or transcript emits an event
and a UI line - no silent modality loss. Providers propose only;
Hugr Gate decides (Ruling 1). No vendor branching: higher layers read
capability names only. Config via Config/env only; no hardcoded IPs.
"""
from __future__ import annotations
import time
from dataclasses import dataclass, field
from snowfall.brain.providers import ProviderError

CAPABILITIES = ("native_audio_in","native_audio_out","video_input","image_input","tool_calling","barge_in","server_vad","live_transcript")
PLAIN = {
 "native_audio_in":"the provider cannot listen to audio directly",
 "native_audio_out":"the provider cannot speak audio directly",
 "video_input":"the provider cannot watch video frames",
 "image_input":"the provider cannot see images",
 "tool_calling":"the provider cannot call tools",
 "barge_in":"you cannot interrupt the agent while it is speaking",
 "server_vad":"the provider cannot detect when you start or stop speaking",
 "live_transcript":"no live transcript will appear while you speak"}
FALLBACKS = {
 "native_audio_in":"typed input and local transcription still work",
 "native_audio_out":"replies are shown as text and local speech still works",
 "video_input":"still images are used instead of a video stream",
 "image_input":"the agent works from text and the accessibility tree only",
 "tool_calling":"the agent answers in text without taking actions",
 "barge_in":"push-to-talk still works: press to stop and speak",
 "server_vad":"push-to-talk still works instead of automatic speech detection",
 "live_transcript":"the finished transcript is shown when you stop speaking"}

class CapabilityRefusal(Exception):
    code="capability_refusal"
    def __init__(self, missing, role=""):
        self.missing=tuple(missing); self.role=role
        names=", ".join(f"{c} ({PLAIN.get(c,c)})" for c in self.missing)
        super().__init__(f"session refused before any frame or audio was sent: provider for role {role} lacks required capability: {names}")

@dataclass
class NegotiatedDescriptor:
    role: str=""; available: bool=False
    declared: dict=field(default_factory=dict)
    probed: dict=field(default_factory=dict)
    capabilities: dict=field(default_factory=dict)
    session_limits: dict=field(default_factory=dict)
    retention: dict=field(default_factory=dict)
    cost: dict=field(default_factory=dict)
    probe_log: list=field(default_factory=list)
    latency_ms: float=0.0; error: str=""
    def has(self, cap): return bool(self.capabilities.get(cap))
    def to_dict(self):
        return {"role":self.role,"available":bool(self.available),"declared":dict(self.declared),"probed":dict(self.probed),"capabilities":dict(self.capabilities),"session_limits":dict(self.session_limits),"retention":dict(self.retention),"cost":dict(self.cost),"probe_log":list(self.probe_log),"latency_ms":round(float(self.latency_ms),3),"error":self.error}
    def display_lines(self):
        lines=[f"Provider ({self.role}): {'available' if self.available else 'unavailable'}"]
        for cap in CAPABILITIES: lines.append(f"  {cap}: {'yes' if self.has(cap) else 'no'}")
        if self.session_limits: lines.append(f"  session limits: {self.session_limits}")
        if self.retention: lines.append(f"  retention: {self.retention}")
        if self.cost: lines.append(f"  cost: {self.cost}")
        return lines


def run_conformance_probe(provider):
    d=NegotiatedDescriptor(role=provider.role)
    if not provider.endpoint:
        d.error="no_endpoint_configured"; return d
    t0=time.monotonic()
    try: body=provider.models_raw()
    except ProviderError as exc:
        d.error=f"{exc.code}: {exc}"; return d
    declared=body.get("capabilities") if isinstance(body.get("capabilities"),dict) else {}
    d.declared={c: bool(declared.get(c, False)) for c in CAPABILITIES}
    if declared.get("native_audio"): d.declared["native_audio_in"]=True; d.declared["native_audio_out"]=True
    if declared.get("vision"): d.declared["image_input"]=True
    if declared.get("tool_use"): d.declared["tool_calling"]=True
    d.session_limits=dict(body.get("session_limits") or {})
    d.retention=dict(body.get("retention") or {})
    d.cost=dict(body.get("cost") or {})
    probed={c: False for c in CAPABILITIES}
    def log(cap, ok, evidence): d.probe_log.append({"capability":cap,"ok":bool(ok),"evidence":str(evidence)})
    try:
        r=provider.chat_raw({"model":provider.model,"messages":[{"role":"user","content":"snowfall conformance probe"}],"stream":False})
        ok=isinstance(r.get("choices"),list) and bool(r["choices"]); log("text_turn",ok,"chat turn returned choices" if ok else "no choices"); d.available=bool(ok)
    except Exception as exc: log("text_turn",False,exc)
    try:
        r=provider.chat_raw({"model":provider.model,"messages":[{"role":"user","content":"probe tool"}],"tools":[{"type":"function","function":{"name":"probe_tool","parameters":{"type":"object","properties":{}}}}],"stream":False})
        msg=(r.get("choices") or [{}])[0].get("message") or {}
        probed["tool_calling"]=bool(msg.get("tool_calls")); log("tool_calling",probed["tool_calling"],"tool_calls in reply" if probed["tool_calling"] else "no tool_calls in reply")
    except Exception as exc: log("tool_calling",False,exc)
    try:
        r=provider.chat_raw({"model":provider.model,"messages":[{"role":"user","content":[{"type":"text","text":"probe image"},{"type":"image_url","image_url":{"url":"data:image/png;base64,iVBORw0KGgo="}}]}],"stream":False})
        probed["image_input"]=bool(r.get("choices")); log("image_input",probed["image_input"],"image turn accepted")
    except Exception as exc: log("image_input",False,exc)
    try:
        r=provider.chat_raw({"model":provider.model,"messages":[{"role":"user","content":[{"type":"text","text":"probe video"},{"type":"video_url","video_url":{"url":"data:video/mp4;base64,AAAA"}}]}],"stream":False})
        probed["video_input"]=bool(r.get("choices")); log("video_input",probed["video_input"],"video turn accepted")
    except Exception as exc: log("video_input",False,exc)
    try:
        r=provider.transcribe_raw({"model":provider.model,"audio_b64":"UklGRg==","format":"wav"})
        probed["native_audio_in"]=isinstance(r.get("text"),str); log("native_audio_in",probed["native_audio_in"],"transcription returned text")
    except Exception as exc: log("native_audio_in",False,exc)
    try:
        r=provider.speech({"model":provider.model,"input":"snowfall probe","voice":"probe"})
        probed["native_audio_out"]=isinstance(r.get("audio_b64"),str) and bool(r.get("audio_b64")); log("native_audio_out",probed["native_audio_out"],"speech returned audio")
    except Exception as exc: log("native_audio_out",False,exc)
    try:
        r=provider.realtime_session({"model":provider.model})
        granted=r.get("granted") or {}
        for cap in ("server_vad","barge_in","live_transcript"):
            probed[cap]=bool(granted.get(cap)); log(cap,probed[cap],"realtime session granted" if probed[cap] else "realtime session did not grant")
        if isinstance(r.get("session_limit_s"),(int,float)): d.session_limits.setdefault("session_s", r["session_limit_s"])
    except Exception as exc:
        for cap in ("server_vad","barge_in","live_transcript"): log(cap,False,exc)
    d.probed=probed; d.capabilities=dict(probed); d.latency_ms=(time.monotonic()-t0)*1000.0
    return d

@dataclass
class Requirement:
    required: tuple=()
    preferred: tuple=()
    def __post_init__(self):
        for c in tuple(self.required)+tuple(self.preferred):
            if c not in CAPABILITIES: raise ValueError(f"unknown capability {c!r}")

class NegotiatedSession:
    def __init__(self, provider, descriptor, requirement, events=None):
        self.provider=provider; self.descriptor=descriptor; self.requirement=requirement
        self.events=events if events is not None else []
        self.degraded={}; self.sent=[]
    def ui_lines(self):
        lines=self.descriptor.display_lines()
        for cap,fb in self.degraded.items(): lines.append(f"Degraded: {PLAIN.get(cap,cap)} - fallback: {fb}")
        for e in self.events:
            if e.get("kind")=="modality_loss": lines.append(f"Lost {e['modality']}: {e['detail']} (event recorded, nothing silently dropped)")
        return lines
    def _emit(self, ev): self.events.append(ev); return ev
    def degrade(self, cap, reason="configuration changed"):
        if cap not in CAPABILITIES: raise ValueError(f"unknown capability {cap!r}")
        if cap in self.degraded: return None
        fb=FALLBACKS[cap]; self.degraded[cap]=fb; self.descriptor.capabilities[cap]=False
        return self._emit({"kind":"capability_degraded","capability":cap,"reason":reason,"plain_language":PLAIN[cap],"fallback":fb,"user_message":f"{PLAIN[cap].capitalize()}; {fb}."})
    def reconfigure(self, drop=()):
        return [e for e in (self.degrade(c,"dropped mid-configuration") for c in drop) if e]
    def record_loss(self, modality, detail):
        return self._emit({"kind":"modality_loss","modality":modality,"detail":str(detail)})
    def send_frame(self, frame_b64, kind="video"):
        cap="video_input" if kind=="video" else "image_input"
        if not self.descriptor.has(cap) or cap in self.degraded:
            self.record_loss("frame", f"{kind} frame not sent: {PLAIN[cap]}"); return {"sent":False,"loss_event":True}
        body=self.provider.send_frame_payload({"model":self.provider.model,"frame_b64":frame_b64,"kind":kind})
        self.sent.append(("frame",kind)); return {"sent":True,"response":body}
    def send_audio(self, audio_b64):
        if not self.descriptor.has("native_audio_in") or "native_audio_in" in self.degraded:
            self.record_loss("audio","audio segment not sent: "+PLAIN["native_audio_in"]); return {"sent":False,"loss_event":True}
        body=self.provider.transcribe_raw({"model":self.provider.model,"audio_b64":audio_b64,"format":"wav"})
        self.sent.append(("audio",)); return {"sent":True,"response":body}
    def note_transcript(self, text, partial=False):
        if "live_transcript" in self.degraded and partial:
            self.record_loss("transcript","partial transcript downsampled to final-only after live_transcript was dropped")
        return {"recorded":True,"partial":bool(partial)}

def negotiate(provider, requirement=None):
    req=requirement or Requirement()
    d=run_conformance_probe(provider)
    if not d.available:
        exc=CapabilityRefusal(list(req.required) or ["text_turn"], role=provider.role); exc.descriptor=d; raise exc
    missing=[c for c in req.required if not d.has(c)]
    if missing: raise CapabilityRefusal(missing, role=provider.role)
    sess=NegotiatedSession(provider, d, req)
    for cap in req.preferred:
        if not d.has(cap): sess.degrade(cap, reason="preferred capability not probed on this provider")
    return sess

def requirements_from_config(config):
    req_s=str(getattr(config,"provider_required_capabilities","") or "")
    pref_s=str(getattr(config,"provider_preferred_capabilities","") or "")
    parse=lambda s: tuple(x.strip() for x in s.split(",") if x.strip())
    return Requirement(required=parse(req_s), preferred=parse(pref_s))
