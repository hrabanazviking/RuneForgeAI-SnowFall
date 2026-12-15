"""Microphone capture + push-to-talk partial transcripts (SF-020).

MicCapture chunks PCM16 audio from a source into fixed-duration chunks
(config: client_mic_chunk_ms). While push-to-talk is HELD, each chunk
is handed to the transcriber immediately and its partial text flows
onward (to the brain) while the user is still speaking - partials are
provisional, exactly like SF-013's speculative plan partials; the
final transcript is emitted on release. Sources: a real capture
command (parecord/arecord, config-named, no shell) in production, and
WAV files / generated fixtures through the identical chunking path in
tests - the fixture is a real WAV read with the stdlib wave module,
chunked by the same code the live source uses.
"""
from __future__ import annotations
import io, math, struct, subprocess, wave

class WavFixtureSource:
    """Real WAV bytes -> PCM16 chunk stream (test fixture + file input)."""
    def __init__(self, data: bytes):
        with wave.open(io.BytesIO(data), "rb") as w:
            if w.getsampwidth() != 2 or w.getnchannels() != 1:
                raise ValueError("fixture WAV must be mono 16-bit PCM")
            self.sample_rate = w.getframerate(); self.pcm = w.readframes(w.getnframes())
        self._pos = 0
    def read(self, nbytes: int) -> bytes:
        out = self.pcm[self._pos:self._pos + nbytes]; self._pos += len(out); return out
    def reset(self): self._pos = 0

def make_speech_like_wav(seconds: float = 1.2, sample_rate: int = 16000) -> bytes:
    """Generated fixture: amplitude-modulated multi-tone 'speech-like'
    signal (formant-ish bursts), a real WAV the chunker/transcriber
    path consumes exactly like microphone audio."""
    frames = int(seconds * sample_rate); pcm = bytearray()
    for i in range(frames):
        t = i / sample_rate
        burst = 0.5 + 0.5 * math.sin(2 * math.pi * 3.0 * t)
        v = burst * (0.6 * math.sin(2 * math.pi * 220 * t) + 0.4 * math.sin(2 * math.pi * 440 * t))
        pcm += struct.pack("<h", int(12000 * v))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sample_rate); w.writeframes(bytes(pcm))
    return buf.getvalue()

class CommandMicSource:
    """Production source: a configured capture command (e.g. parecord)
    streaming raw PCM16 on stdout. Started/stopped as a plain child
    process - never a service."""
    def __init__(self, argv, sample_rate: int = 16000):
        self.argv = list(argv); self.sample_rate = sample_rate; self.process = None
    def start(self):
        self.process = subprocess.Popen(self.argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return self
    def read(self, nbytes: int) -> bytes:
        if self.process is None or self.process.stdout is None: return b""
        return self.process.stdout.read(nbytes) or b""
    def stop(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try: self.process.wait(timeout=3)
            except subprocess.TimeoutExpired: self.process.kill(); self.process.wait(timeout=3)
        self.process = None

class EnergyTranscriber:
    """Deterministic local stand-in transcriber used when no provider
    transcriber is bound: reports speech-energy partials. It is NOT a
    speech recogniser and never pretends to be - partials carry
    kind='energy' so downstream knows exactly what produced them.
    Production binds SF-012's transcriber role instead."""
    def transcribe_chunk(self, pcm: bytes, index: int, final: bool = False) -> dict:
        n = max(1, len(pcm) // 2)
        samples = struct.unpack(f"<{len(pcm)//2}h", pcm[:len(pcm) - (len(pcm) % 2)]) if pcm else (0,)
        rms = math.sqrt(sum(s * s for s in samples) / n) if samples else 0.0
        return {"text": "", "kind": "energy", "rms": round(rms, 1), "voiced": rms > 300.0,
                "chunk": index, "final": final}

class PushToTalk:
    """Hold-to-talk state machine. press() starts capture; while held,
    pump() pulls one chunk at a time and emits a partial per chunk via
    on_partial; release() emits the final transcript via on_final and
    stops capture. Partials therefore provably flow BEFORE release."""
    def __init__(self, source, transcriber=None, chunk_ms: int = 200, sample_rate: int = 16000,
                 on_partial=None, on_final=None, journal=None):
        self.source = source; self.transcriber = transcriber or EnergyTranscriber()
        self.chunk_ms = int(chunk_ms); self.sample_rate = int(sample_rate)
        self.on_partial = on_partial; self.on_final = on_final; self.journal = journal
        self.held = False; self.partials = []; self.final = None; self._index = 0
        self.bytes_captured = 0
    @property
    def chunk_bytes(self): return int(self.sample_rate * self.chunk_ms / 1000) * 2
    def press(self):
        if self.held: return False
        self.held = True; self.partials = []; self.final = None; self._index = 0; self.bytes_captured = 0
        if hasattr(self.source, "start"): self.source.start()
        if self.journal: self.journal.log("ptt_press", f"chunk_ms={self.chunk_ms}", "client")
        return True
    def pump(self):
        """Capture + transcribe exactly one chunk. None when not held
        or the source is exhausted."""
        if not self.held: return None
        pcm = self.source.read(self.chunk_bytes)
        if not pcm: return None
        self.bytes_captured += len(pcm)
        partial = self.transcriber.transcribe_chunk(pcm, self._index)
        partial = dict(partial); partial["while_speaking"] = True
        self.partials.append(partial); self._index += 1
        if self.on_partial: self.on_partial(partial)
        return partial
    def pump_all(self):
        out = []
        while True:
            p = self.pump()
            if p is None: break
            out.append(p)
        return out
    def release(self):
        if not self.held: return None
        self.held = False
        texts = [p.get("text", "") for p in self.partials if p.get("text")]
        self.final = {"text": " ".join(texts).strip(), "kind": self.partials[-1]["kind"] if self.partials else "energy",
                      "chunks": self._index, "bytes": self.bytes_captured, "final": True,
                      "partials_seen": len(self.partials)}
        if hasattr(self.source, "stop"): self.source.stop()
        if self.journal: self.journal.log("ptt_release", f"chunks={self._index} bytes={self.bytes_captured}", "client")
        if self.on_final: self.on_final(self.final)
        return self.final
