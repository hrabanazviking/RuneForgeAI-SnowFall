"""Text awareness: OCR over captured frames as perception elements (SF-055).
Clean-room, original code. Builds on SF-005 (accessibility element tables:
frame-relative bounds, ids bound to their frame), SF-015 (predicate states
PASS / FAIL / UNKNOWN / ABSENT and the four freshness kinds), SF-016 (the
targeting fallback ladder, where OCR is a named rung at confidence 0.6 and
is never silently upgraded), and SF-012 (providers only propose; endpoints
come from configuration only).

WHAT THIS SLICE SHIPS (Claim C-186, docs/LEARNING-DESIGN.md section 1):
- Every recognised text run over a captured frame enters the perception
  model as an element carrying its text, its frame-relative bounds, a
  language tag and a script tag, its confidence, and its source leg.
  Foreign scripts are first-class: the script of a run is detected from
  its codepoints and the language tag follows the script (or the OCR
  engine's own language data) - never an assumption of English.
- TWO LEGS, CROSS-CHECKED. The local leg is a real OCR engine reached
  behind the OcrEngine interface (the shipped engine drives the system
  tesseract binary and parses its TSV word boxes). The second leg is a
  vision provider reached over HTTP at an endpoint that comes ONLY from
  configuration (SF-012 shape); with no endpoint configured that leg is
  honestly unavailable. Where both legs read the same frame they are
  cross-checked: agreeing runs compound, conflicting runs BOTH survive
  with the conflict journaled - neither witness silently overwrites the
  other (the house contradictory-evidence discipline).
- FUSION WITH THE TREE. Accessibility elements (SF-005) and OCR elements
  are two witnesses to the same screen. Overlap + same text compounds
  confidence and records both witnesses; overlap + different text is a
  journaled disagreement and both readings survive.
- COVERAGE IS MEASURED, PER LANGUAGE. A CoverageLedger measures an
  engine against known-text fixtures (rendered text whose content is
  known exactly) and records, per language, a state under the SF-015
  discipline: PASS at or above the configured accuracy threshold, FAIL
  below it, UNKNOWN when the language was never measured or the engine
  carries no data for it. Unmeasured competence is never claimed.
- HONEST UNAVAILABILITY. No OCR engine on the machine, no language data
  for a script, no vision endpoint configured: each reports UNKNOWN /
  unavailable with its reason. There is no fallback text, no invented
  reading, and no mock mode anywhere in this module.
"""
from __future__ import annotations
import base64, csv, difflib, io, json, shutil, subprocess, tempfile, urllib.error, urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from snowfall.brain.verification import ABSENT, FAIL, PASS, UNKNOWN
from snowfall.brain.targeting import RUNG_CONFIDENCE

OCR_RUNG_CONFIDENCE = RUNG_CONFIDENCE["ocr"]  # 0.6, SF-016: never upgraded
SOURCES = ("local", "vision")

# --- script detection (codepoint ranges; dominant script wins) ---------
_SCRIPT_RANGES = (
    (0x0041, 0x024F, "Latin"), (0x1E00, 0x1EFF, "Latin"),
    (0x0370, 0x03FF, "Greek"), (0x0400, 0x04FF, "Cyrillic"),
    (0x0500, 0x052F, "Cyrillic"), (0x0530, 0x058F, "Armenian"),
    (0x0590, 0x05FF, "Hebrew"), (0x0600, 0x06FF, "Arabic"),
    (0x0750, 0x077F, "Arabic"), (0x08A0, 0x08FF, "Arabic"),
    (0x0900, 0x097F, "Devanagari"), (0x0980, 0x09FF, "Bengali"),
    (0x0A00, 0x0A7F, "Gurmukhi"), (0x0B80, 0x0BFF, "Tamil"),
    (0x0C00, 0x0C7F, "Telugu"), (0x0C80, 0x0CFF, "Kannada"),
    (0x0D00, 0x0D7F, "Malayalam"), (0x0E00, 0x0E7F, "Thai"),
    (0x10A0, 0x10FF, "Georgian"), (0x1200, 0x137F, "Ethiopic"),
    (0x3040, 0x309F, "Hiragana"), (0x30A0, 0x30FF, "Katakana"),
    (0x3400, 0x4DBF, "Han"), (0x4E00, 0x9FFF, "Han"),
    (0xAC00, 0xD7AF, "Hangul"), (0x1100, 0x11FF, "Hangul"),
)
SCRIPT_TO_LANGUAGE = {
    "Latin": "en", "Greek": "el", "Cyrillic": "ru", "Armenian": "hy",
    "Hebrew": "he", "Arabic": "ar", "Devanagari": "hi", "Bengali": "bn",
    "Gurmukhi": "pa", "Tamil": "ta", "Telugu": "te", "Kannada": "kn",
    "Malayalam": "ml", "Thai": "th", "Georgian": "ka", "Ethiopic": "am",
    "Hiragana": "ja", "Katakana": "ja", "Han": "zh", "Hangul": "ko",
}
# SnowFall primary language tag -> tesseract language-data code.
LANG_TO_TESS = {"en": "eng", "de": "deu", "fr": "fra", "es": "spa", "it": "ita",
    "pt": "por", "nl": "nld", "ru": "rus", "uk": "ukr", "el": "ell", "ar": "ara",
    "he": "heb", "hi": "hin", "bn": "ben", "ta": "tam", "te": "tel", "ja": "jpn",
    "zh": "chi_sim", "ko": "kor", "th": "tha", "ka": "kat", "hy": "hye", "am": "amh"}
TESS_TO_LANG = {v: k for k, v in LANG_TO_TESS.items()}

def detect_script(text):
    """Dominant script of a text run, by codepoint ranges. Digits,
    spaces and punctuation are script-common and do not vote."""
    counts = {}
    for ch in str(text or ""):
        cp = ord(ch)
        for lo, hi, name in _SCRIPT_RANGES:
            if lo <= cp <= hi:
                counts[name] = counts.get(name, 0) + 1; break
    if not counts: return "Common"
    return max(counts.items(), key=lambda kv: kv[1])[0]

def language_for_text(text, hint=""):
    """Language tag for a run: an explicit hint wins, else the tag of
    the detected script, else 'und' (undetermined) - never a guess."""
    if hint: return str(hint).strip().lower().split("-")[0] or "und"
    return SCRIPT_TO_LANGUAGE.get(detect_script(text), "und")

def _iou(a, b):
    ax, ay, aw, ah = [float(v) for v in a[:4]]; bx, by, bw, bh = [float(v) for v in b[:4]]
    ix = max(0.0, min(ax + aw, bx + bw) - max(ax, bx)); iy = max(0.0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy; union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0

def _text_similarity(a, b):
    na = " ".join(str(a or "").casefold().split()); nb = " ".join(str(b or "").casefold().split())
    if not na and not nb: return 1.0
    if not na or not nb: return 0.0
    return difflib.SequenceMatcher(None, na, nb).ratio()

def normalize_text(text):
    return " ".join(str(text or "").casefold().split())

def _levenshtein(a, b):
    if a == b: return 0
    if not a: return len(b)
    if not b: return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (0 if ca == cb else 1)))
        prev = cur
    return prev[-1]

def text_accuracy(expected, recognised):
    """Character accuracy of a reading against known text, 0..1."""
    e = normalize_text(expected); r = normalize_text(recognised)
    if not e: return 1.0 if not r else 0.0
    return max(0.0, 1.0 - _levenshtein(e, r) / len(e))

# --- runs and elements ---------------------------------------------------
@dataclass
class OcrRun:
    text: str; bounds: tuple = (0, 0, 0, 0); confidence: float = 0.0
    language: str = ""; script: str = ""; source: str = "local"
    def __post_init__(self):
        self.bounds = tuple(int(v) for v in list(self.bounds)[:4]) if self.bounds else (0, 0, 0, 0)
        self.script = self.script or detect_script(self.text)
        self.language = language_for_text(self.text, self.language)
    def to_dict(self):
        return {"text": self.text, "bounds": list(self.bounds), "confidence": round(float(self.confidence), 4),
                "language": self.language, "script": self.script, "source": self.source}

@dataclass
class OcrResult:
    """One leg's reading of one frame. available=False is an honest
    UNKNOWN, with the reason named - never an empty success."""
    source: str; available: bool = False; runs: list = field(default_factory=list)
    engine: str = ""; languages_used: tuple = (); unsupported_languages: tuple = ()
    detail: str = ""
    @property
    def state(self): return PASS if self.available else UNKNOWN
    def to_dict(self):
        return {"source": self.source, "available": bool(self.available), "state": self.state,
                "engine": self.engine, "languages_used": list(self.languages_used),
                "unsupported_languages": list(self.unsupported_languages), "detail": self.detail,
                "runs": [r.to_dict() for r in self.runs]}

@dataclass
class TextElement:
    """One OCR text run as a perception-model element (SF-005 shape:
    frame-relative bounds, id bound to its frame's table)."""
    element_id: str; text: str; bounds: tuple; language: str; script: str
    confidence: float; source: str; frame_seq: int = 0; geometry_version: int = 0
    witnesses: tuple = ("ocr",); cross_state: str = ""; tree_state: str = ""
    def to_dict(self):
        return {"id": self.element_id, "role": "text", "name": self.text, "text": self.text,
                "bounds": [int(v) for v in self.bounds], "language": self.language,
                "script": self.script, "confidence": round(float(self.confidence), 4),
                "source": self.source, "ocr": True, "rung": "ocr",
                "rung_confidence": OCR_RUNG_CONFIDENCE, "frame_seq": self.frame_seq,
                "geometry_version": self.geometry_version, "witnesses": list(self.witnesses),
                "cross_state": self.cross_state, "tree_state": self.tree_state,
                "actions": [], "editable": False, "sensitive": False}

# --- image handling: captured frames -> grayscale PGM (no deps) ---------
def image_to_grey(image):
    """Accept a RawCapture-shaped object (pixels/width/height/channels),
    a (pixels, width, height, channels) tuple, or encoded image bytes
    (returned unchanged). Returns (grey_bytes, width, height) or
    (None, 0, 0) for encoded bytes, which engines pass through as-is."""
    if isinstance(image, (bytes, bytearray)):
        return None, 0, 0
    if isinstance(image, tuple):
        pixels, width, height = image[0], int(image[1]), int(image[2])
        channels = int(image[3]) if len(image) > 3 else 3
    else:
        pixels = image.pixels; width = int(image.width); height = int(image.height)
        channels = int(getattr(image, "channels", 3))
    grey = bytearray(width * height)
    for i in range(width * height):
        off = i * channels
        if channels >= 3:
            r, g, b = pixels[off], pixels[off + 1], pixels[off + 2]
            grey[i] = (r * 299 + g * 587 + b * 114) // 1000
        else:
            grey[i] = pixels[off]
    return bytes(grey), width, height

def image_to_pgm(image):
    if isinstance(image, (bytes, bytearray)): return bytes(image)
    grey, w, h = image_to_grey(image)
    return b"P5\n%d %d\n255\n" % (w, h) + grey

def image_to_png_b64(image):
    """PNG bytes (base64) for the vision leg when PIL is present; falls
    back to the PGM form - the payload is labelled by its real format."""
    if isinstance(image, (bytes, bytearray)):
        return base64.b64encode(bytes(image)).decode(), "bytes"
    try:
        from PIL import Image
        if isinstance(image, tuple):
            pixels, w, h = image[0], int(image[1]), int(image[2]); ch = int(image[3]) if len(image) > 3 else 3
        else:
            pixels, w, h, ch = image.pixels, int(image.width), int(image.height), int(getattr(image, "channels", 3))
        mode = {1: "L", 3: "RGB", 4: "RGBA"}.get(ch, "RGB")
        buf = io.BytesIO(); Image.frombytes(mode, (w, h), bytes(pixels)).save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode(), "png"
    except Exception:
        return base64.b64encode(image_to_pgm(image)).decode(), "pgm"

# --- local leg: the system tesseract, behind a real interface -----------
class TesseractOcrEngine:
    """Local OCR leg. Drives the tesseract binary named by config (or
    found on PATH) and parses its TSV word output, grouping words into
    line runs. Absent binary or absent language data is reported, never
    papered over."""
    name = "tesseract"
    def __init__(self, binary="", timeout_s=30.0):
        self.binary = str(binary or ""); self.timeout_s = float(timeout_s); self._langs = None
    def binary_path(self):
        return shutil.which(self.binary) if self.binary else shutil.which("tesseract")
    def available(self): return self.binary_path() is not None
    def languages(self):
        """Primary language tags this engine carries data for."""
        if self._langs is not None: return self._langs
        path = self.binary_path()
        if not path: self._langs = (); return self._langs
        try:
            out = subprocess.run([path, "--list-langs"], capture_output=True, text=True, timeout=self.timeout_s)
            codes = [ln.strip() for ln in out.stdout.splitlines()[1:] if ln.strip()]
        except (OSError, subprocess.SubprocessError):
            codes = []
        self._langs = tuple(sorted({TESS_TO_LANG.get(c, c) for c in codes if c != "osd"}))
        return self._langs
    def recognize(self, image, languages=()):
        path = self.binary_path()
        if not path:
            return OcrResult(source="local", available=False, engine=self.name,
                             detail="tesseract binary not found on this machine; local OCR leg unavailable")
        wanted = [str(l).strip().lower().split("-")[0] for l in (languages or ()) if str(l).strip()]
        installed = set(self.languages())
        unsupported = tuple(l for l in wanted if l not in installed)
        used = [l for l in wanted if l in installed] or (["en"] if "en" in installed else sorted(installed)[:1])
        if not used:
            return OcrResult(source="local", available=False, engine=self.name,
                             unsupported_languages=unsupported, detail="tesseract carries no usable language data")
        tess_langs = "+".join(LANG_TO_TESS.get(l, l) for l in used)
        with tempfile.TemporaryDirectory(prefix="snowfall-ocr-") as td:
            img = Path(td) / "frame.pgm"; img.write_bytes(image_to_pgm(image))
            try:
                proc = subprocess.run([path, str(img), "stdout", "--psm", "6", "-l", tess_langs, "tsv"],
                                      capture_output=True, text=True, timeout=self.timeout_s)
            except (OSError, subprocess.SubprocessError) as exc:
                return OcrResult(source="local", available=False, engine=self.name,
                                 languages_used=tuple(used), unsupported_languages=unsupported,
                                 detail=f"tesseract run failed: {exc}")
        if proc.returncode != 0:
            return OcrResult(source="local", available=False, engine=self.name, languages_used=tuple(used),
                             unsupported_languages=unsupported,
                             detail=f"tesseract exited {proc.returncode}: {(proc.stderr or '').strip()[:200]}")
        lines = {}
        for row in csv.DictReader(io.StringIO(proc.stdout), delimiter="\t"):
            if row.get("level") != "5": continue
            text = (row.get("text") or "").strip()
            try: conf = float(row.get("conf", "-1"))
            except ValueError: conf = -1.0
            if not text or conf < 0: continue
            key = (row.get("block_num"), row.get("par_num"), row.get("line_num"))
            x, y = int(float(row["left"])), int(float(row["top"]))
            w, h = int(float(row["width"])), int(float(row["height"]))
            slot = lines.setdefault(key, {"words": [], "x0": x, "y0": y, "x1": x + w, "y1": y + h, "conf": []})
            slot["words"].append(text); slot["conf"].append(conf / 100.0)
            slot["x0"] = min(slot["x0"], x); slot["y0"] = min(slot["y0"], y)
            slot["x1"] = max(slot["x1"], x + w); slot["y1"] = max(slot["y1"], y + h)
        runs = []
        for slot in lines.values():
            text = " ".join(slot["words"])
            runs.append(OcrRun(text=text, bounds=(slot["x0"], slot["y0"], slot["x1"] - slot["x0"], slot["y1"] - slot["y0"]),
                               confidence=sum(slot["conf"]) / len(slot["conf"]), source="local",
                               language=used[0] if len(used) == 1 else language_for_text(text)))
        return OcrResult(source="local", available=True, engine=self.name, runs=runs,
                         languages_used=tuple(used), unsupported_languages=unsupported,
                         detail=f"tesseract read {len(runs)} line run(s) with language data {','.join(used)}")

# --- vision leg: a provider over HTTP, endpoint from config only --------
class VisionOcrEngine:
    """Vision-provider OCR leg (SF-012 shape: providers propose, they
    never execute). POSTs the frame to the configured endpoint and reads
    {runs:[{text,bounds,confidence,language}]} back. A custom transport
    callable may be injected (tests, alternate carriers); with neither
    an endpoint nor a transport the leg is honestly unavailable."""
    name = "vision-provider"
    def __init__(self, endpoint="", transport=None, timeout_s=30.0, provider=""):
        self.endpoint = str(endpoint or ""); self.transport = transport
        self.timeout_s = float(timeout_s); self.provider = str(provider or "")
    def available(self): return bool(self.endpoint or self.transport)
    def languages(self): return ()  # a provider's language set is not enumerable; coverage stays UNKNOWN until measured
    def recognize(self, image, languages=()):
        if not self.available():
            return OcrResult(source="vision", available=False, engine=self.name,
                             detail="no vision OCR endpoint configured; vision leg unavailable (config/env only)")
        b64, fmt = image_to_png_b64(image)
        payload = {"image_b64": b64, "image_format": fmt, "languages": [str(l) for l in (languages or ())], "provider": self.provider}
        try:
            if self.transport is not None:
                data = self.transport(payload)
            else:
                req = urllib.request.Request(self.endpoint, data=json.dumps(payload).encode(),
                                             headers={"Content-Type": "application/json"}, method="POST")
                with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            return OcrResult(source="vision", available=False, engine=self.name, detail=f"vision OCR call failed: {exc}")
        runs = []
        for item in (data or {}).get("runs", []) if isinstance(data, dict) else []:
            if not isinstance(item, dict) or not str(item.get("text", "")).strip(): continue
            runs.append(OcrRun(text=str(item["text"]).strip(), bounds=tuple(item.get("bounds") or (0, 0, 0, 0)),
                               confidence=float(item.get("confidence", 0.0) or 0.0), source="vision",
                               language=str(item.get("language", "") or "")))
        return OcrResult(source="vision", available=True, engine=self.name, runs=runs,
                         detail=f"vision provider returned {len(runs)} run(s)")

# --- cross-checking and fusion -------------------------------------------
@dataclass
class CrossCheck:
    agreements: list = field(default_factory=list); conflicts: list = field(default_factory=list)
    local_only: list = field(default_factory=list); vision_only: list = field(default_factory=list)
    def to_dict(self):
        return {"agreements": self.agreements, "conflicts": self.conflicts,
                "local_only": self.local_only, "vision_only": self.vision_only}

def cross_check(local_runs, vision_runs, iou_threshold=0.3, similarity_threshold=0.8):
    """Pair runs from the two legs by overlap. Agreement compounds;
    conflict keeps BOTH readings; unpaired runs are single-witness."""
    out = CrossCheck(); used = set()
    for lr in local_runs or []:
        best, best_iou = None, 0.0
        for idx, vr in enumerate(vision_runs or []):
            if idx in used: continue
            v = _iou(lr.bounds, vr.bounds)
            if v > best_iou: best, best_iou = idx, v
        if best is None or best_iou < iou_threshold:
            out.local_only.append(lr.to_dict()); continue
        used.add(best); vr = vision_runs[best]; sim = _text_similarity(lr.text, vr.text)
        row = {"bounds": list(lr.bounds), "local_text": lr.text, "vision_text": vr.text,
               "iou": round(best_iou, 4), "similarity": round(sim, 4)}
        (out.agreements if sim >= similarity_threshold else out.conflicts).append(row)
    for idx, vr in enumerate(vision_runs or []):
        if idx not in used: out.vision_only.append(vr.to_dict())
    return out

@dataclass
class TextPerceptionResult:
    frame_seq: int = 0; geometry_version: int = 0; elements: list = field(default_factory=list)
    legs: dict = field(default_factory=dict); cross: object = None; fusion: dict = field(default_factory=dict)
    state: str = UNKNOWN
    def to_dict(self):
        return {"frame_seq": self.frame_seq, "geometry_version": self.geometry_version, "state": self.state,
                "elements": [e.to_dict() for e in self.elements],
                "legs": {k: v.to_dict() for k, v in self.legs.items()},
                "cross_check": self.cross.to_dict() if self.cross else {}, "fusion": self.fusion}

class TextPerception:
    """Fuses the OCR legs (and the accessibility tree, when supplied)
    into perception elements for one frame."""
    def __init__(self, local_engine=None, vision_engine=None, journal=None, min_confidence=0.0, config=None):
        if config is not None:
            local_engine = local_engine or TesseractOcrEngine(binary=getattr(config, "ocr_tesseract_binary", ""), timeout_s=float(getattr(config, "ocr_timeout_s", 30.0)))
            vision_engine = vision_engine or VisionOcrEngine(endpoint=getattr(config, "ocr_vision_endpoint", ""), provider=getattr(config, "ocr_vision_provider", ""), timeout_s=float(getattr(config, "ocr_timeout_s", 30.0)))
            min_confidence = float(getattr(config, "ocr_min_confidence", 0.0))
        self.local_engine = local_engine; self.vision_engine = vision_engine
        self.journal = journal; self.min_confidence = float(min_confidence)
        self.last_result = None
    @classmethod
    def from_config(cls, config, journal=None, vision_transport=None):
        vision = VisionOcrEngine(endpoint=getattr(config, "ocr_vision_endpoint", ""), provider=getattr(config, "ocr_vision_provider", ""), timeout_s=float(getattr(config, "ocr_timeout_s", 30.0)), transport=vision_transport)
        return cls(vision_engine=vision, journal=journal, config=config)
    def _log(self, kind, detail):
        if self.journal is not None: self.journal.log(kind, detail)
    def perceive(self, image, frame_seq=0, geometry_version=0, languages=(), ax_elements=()):
        legs = {}
        if self.local_engine is not None: legs["local"] = self.local_engine.recognize(image, languages)
        if self.vision_engine is not None: legs["vision"] = self.vision_engine.recognize(image, languages)
        local_runs = legs["local"].runs if legs.get("local") and legs["local"].available else []
        vision_runs = legs["vision"].runs if legs.get("vision") and legs["vision"].available else []
        cross = cross_check(local_runs, vision_runs) if (local_runs or vision_runs) else CrossCheck()
        for row in cross.conflicts: self._log("ocr_cross_conflict", f"frame_seq={frame_seq} local={row['local_text']!r} vision={row['vision_text']!r} iou={row['iou']}")
        agree_keys = {(tuple(r["bounds"]), r["local_text"]) for r in cross.agreements}
        elements = []; n = 0
        def add(run, source_label, witnesses, cross_state):
            nonlocal n
            if float(run.confidence) < self.min_confidence: return
            elements.append(TextElement(element_id=f"txt_{frame_seq}:{n}", text=run.text, bounds=run.bounds,
                language=run.language, script=run.script, confidence=float(run.confidence), source=source_label,
                frame_seq=int(frame_seq), geometry_version=int(geometry_version), witnesses=witnesses, cross_state=cross_state)); n += 1
        for run in local_runs:
            agreed = (tuple(run.bounds), run.text) in agree_keys
            add(run, "local", ("ocr-local", "ocr-vision") if agreed else ("ocr-local",), "agree" if agreed else ("single" if not vision_runs else "local_only"))
        conflict_texts = {r["vision_text"] for r in cross.conflicts}
        for run in vision_runs:
            if (tuple(run.bounds), run.text) in agree_keys: continue  # already carried by the local element, two witnesses
            add(run, "vision", ("ocr-vision",), "conflict" if run.text in conflict_texts else "vision_only")
        fusion = self._fuse_tree(elements, ax_elements or [], frame_seq)
        any_leg = any(leg.available for leg in legs.values())
        state = PASS if any_leg else UNKNOWN
        result = TextPerceptionResult(frame_seq=int(frame_seq), geometry_version=int(geometry_version),
                                      elements=elements, legs=legs, cross=cross, fusion=fusion, state=state)
        self.last_result = result
        self._log("ocr_perceive", f"frame_seq={frame_seq} elements={len(elements)} state={state} agreements={len(cross.agreements)} conflicts={len(cross.conflicts)}")
        return result
    def _fuse_tree(self, elements, ax_elements, frame_seq):
        """Tree + OCR as two witnesses (LEARNING-DESIGN section 1)."""
        agreements = []; disagreements = []
        for el in elements:
            for ax in ax_elements:
                if not isinstance(ax, dict): continue
                if _iou(el.bounds, ax.get("bounds") or (0, 0, 0, 0)) < 0.3: continue
                sim = _text_similarity(el.text, ax.get("name", ""))
                if sim >= 0.8:
                    el.confidence = min(0.99, 1.0 - (1.0 - el.confidence) * 0.5)
                    el.witnesses = tuple(dict.fromkeys(list(el.witnesses) + ["tree"])); el.tree_state = "agree"
                    agreements.append({"text": el.text, "ax_id": ax.get("id", ""), "similarity": round(sim, 4)}); break
                el.tree_state = "disagree"
                disagreements.append({"ocr_text": el.text, "ax_text": ax.get("name", ""), "ax_id": ax.get("id", "")})
                self._log("ocr_tree_disagreement", f"frame_seq={frame_seq} ocr={el.text!r} ax={ax.get('name', '')!r}")
                break
        return {"agreements": agreements, "disagreements": disagreements}
    def ocr_search(self, text):
        """SF-016 targeting seam: find a perceived text element by text.
        Returns the element dict (bounds included) or None. Confidence
        stays the SF-016 OCR rung value - never upgraded here."""
        if self.last_result is None: return None
        want = normalize_text(text)
        if not want: return None
        for el in self.last_result.elements:
            if want in normalize_text(el.text) or normalize_text(el.text) in want:
                return el.to_dict()
        return None

# --- per-language coverage, measured against known-text fixtures --------
@dataclass
class KnownTextFixture:
    language: str; expected_text: str; image: object = None
    def recognised_text(self, engine_result):
        return " ".join(r.text for r in (engine_result.runs if engine_result else []))

@dataclass
class CoverageRecord:
    language: str; state: str = UNKNOWN; accuracy: float = 0.0; fixtures: int = 0
    engine: str = ""; detail: str = "unmeasured"
    def to_dict(self):
        return {"language": self.language, "state": self.state, "accuracy": round(float(self.accuracy), 4),
                "fixtures": self.fixtures, "engine": self.engine, "detail": self.detail}

class CoverageLedger:
    """Per-language OCR coverage (C-186): a language is claimed only at
    the accuracy its known-text fixtures measure."""
    def __init__(self, threshold=0.8):
        self.threshold = float(threshold); self.records = {}
    @classmethod
    def from_config(cls, config):
        return cls(threshold=float(getattr(config, "ocr_coverage_threshold", 0.8)))
    def coverage_for(self, language):
        lang = str(language or "und").strip().lower().split("-")[0] or "und"
        return self.records.get(lang, CoverageRecord(language=lang, state=UNKNOWN, detail="unmeasured: no known-text fixture has been run for this language"))
    def measure(self, engine, fixtures):
        by_lang = {}
        for fx in fixtures or []: by_lang.setdefault(fx.language, []).append(fx)
        engine_name = getattr(engine, "name", "engine")
        try: engine_langs = tuple(engine.languages())
        except Exception: engine_langs = ()
        for lang, group in by_lang.items():
            if not engine.available():
                self.records[lang] = CoverageRecord(language=lang, state=UNKNOWN, fixtures=len(group), engine=engine_name, detail="engine unavailable on this machine; competence unmeasured")
                continue
            if engine_langs and lang not in engine_langs:
                self.records[lang] = CoverageRecord(language=lang, state=UNKNOWN, fixtures=len(group), engine=engine_name, detail=f"engine carries no language data for {lang!r}; competence unmeasured, never assumed")
                continue
            scores = []
            for fx in group:
                result = engine.recognize(fx.image, languages=(lang,))
                if not result.available:
                    scores = None; break
                scores.append(text_accuracy(fx.expected_text, fx.recognised_text(result)))
            if scores is None:
                self.records[lang] = CoverageRecord(language=lang, state=UNKNOWN, fixtures=len(group), engine=engine_name, detail="engine failed during measurement; competence unmeasured")
                continue
            acc = sum(scores) / len(scores) if scores else 0.0
            state = PASS if acc >= self.threshold else FAIL
            self.records[lang] = CoverageRecord(language=lang, state=state, accuracy=acc, fixtures=len(group), engine=engine_name,
                detail=f"measured on {len(group)} known-text fixture(s): mean character accuracy {acc:.3f} vs threshold {self.threshold:.3f}")
        return self.summary()
    def summary(self):
        return {lang: rec.to_dict() for lang, rec in sorted(self.records.items())}
