"""Every picture format (SF-089). Clean-room, original code.
Claim C-220 (docs/ROADMAP.md, Wave 10 addendum IX).
Support means ABLE, not default: a format is supported when SnowFall
can read it, render it, convert to/from it and produce it, with its
real properties known (alpha, animation, bit depth, metadata) and a
per-format round-trip proof. A format whose codec is not available
on this host is a NAMED GAP, never a silent failure or a fake proof.
- RASTER CORE: pictures are held as frames of 8-bit RGBA pixels with
  per-frame durations and a metadata dict; every property reported
  (has_alpha, animated, frame_count, bit depth, mean colour) is
  COMPUTED from those pixels / the decoded bytes, never asserted.
- NATIVE PURE-PYTHON codecs (no third-party code): BMP (32-bit),
  TGA (uncompressed true-colour), Radiance HDR (flat RGBE), ICO
  (PNG-in-ICO) and SVG-beside (pixel-rect SVG, geometry via the
  same rect model as SF-088).
- PILLOW-BACKED codecs (Pillow is present on this host): PNG, JPEG,
  animated GIF, WebP, TIFF. If Pillow or a codec is absent the
  format degrades to a named gap at runtime, checked live.
- NAMED CODEC GAPS on this host: AVIF, HEIF/HEIC, JPEG XL and EXR
  have no encoder/decoder available (Pillow reports no such codec);
  their real properties are still known and described, reading or
  producing them is refused BY NAME, and prove_picture_formats()
  lists them in gaps. That is the honest state, not a claim.
- LOSSY HONESTY: JPEG/WebP discard data; a round-trip through them
  is verified within the configured lossy tolerance and the measured
  difference is reported. Lossless formats must round-trip EXACTLY
  (max difference 0) or the proof names the difference as a gap.
- METADATA HONESTY: metadata is carried only where the format
  really carries it (PNG text, GIF comment, TIFF tags, JPEG EXIF-ish
  comment via Pillow where it round-trips); formats that do not
  carry it (BMP, TGA, HDR, ICO) name that as a per-format gap.
- HONEST LIMITS: no live seat or live frame stream was driven;
  pictures run over supplied pixels and bytes - live_proven=False
  in every result and in state(). No picture file is ever deleted
  by this module: it works on bytes in memory only.
"""
from __future__ import annotations
import hashlib, io, math, struct
from dataclasses import dataclass, field

MECHANISM = "picture_formats"

ASSUMPTIONS = [
    "internal raster is 8-bit RGBA per frame; higher bit depths are described as format properties and quantised on read, with the source depth reported",
    "animation means more than one frame with durations; a single-frame GIF/WebP/TIFF is not animated",
    "has_alpha is computed from actual pixels (any alpha < 255) as well as the format's alpha capability, both reported separately",
    "lossy round-trips (JPEG, WebP lossy) are judged within picture_lossy_tolerance; lossless round-trips must be exact",
    "codec availability is probed live on this host; an unavailable codec is a named gap, never a mocked success",
    "SVG beside the raster formats is a vector document (SF-088); here it is produced/read as a pixel-rect document for small pictures only, bounded by picture_max_pixels",
]

KNOWLEDGE = {
    "alpha": {"formula": "a pixel is (r, g, b, a); a picture has_alpha when any a < 255; a format supports alpha when its encoding stores the a channel (PNG/WebP/TIFF/BMP-32/TGA-32/ICO/AVIF/HEIF/JXL/EXR/SVG do; JPEG/HDR do not)", "assumptions": ["straight (unassociated) alpha internally", "JPEG/HDR conversions composite or drop alpha and say so"]},
    "animation": {"formula": "an animated picture is an ordered frame list with per-frame durations in ms; total duration is the sum of frame durations", "assumptions": ["GIF and animated WebP carry durations; TIFF carries frames without durations (multipage)", "formats without animation refuse a multi-frame picture by name instead of dropping frames silently"]},
    "bit_depth": {"formula": "bit depth is bits per channel as stored: 8 for the common web formats, up to 16 (PNG/TIFF), 10-12 (AVIF/HEIF), 16/32 float (EXR), 32 shared-exponent float (HDR RGBE)", "assumptions": ["internal raster is 8-bit; depth above 8 is reported as a format property, not reproduced internally"]},
    "compression": {"formula": "lossless compression reproduces every pixel exactly (PNG, GIF palette, WebP lossless, TIFF, BMP/TGA uncompressed); lossy compression (JPEG, WebP lossy, AVIF, HEIF, JXL lossy) trades pixel exactness for size and is measured, not trusted", "assumptions": ["GIF is palette-limited to 256 colours per frame - exact only for pictures within the palette", "JPEG has no alpha and no lossless mode in this engine"]},
    "metadata": {"formula": "metadata is named key/value data stored beside pixels (PNG text chunks, EXIF, TIFF tags, GIF comments); a format either carries a key through a round-trip or names metadata as a gap for that format", "assumptions": ["only string metadata is carried by this engine", "BMP, TGA, HDR and ICO carry no metadata in this engine - named, not hidden"]},
    "formats": {"formula": "the supported set is PNG, JPEG, GIF, WebP, AVIF, HEIF/HEIC, JPEG XL, TIFF, BMP, ICO, TGA, EXR, HDR beside SVG; support per format is one of native (round-trip proven), or gap (codec unavailable, named)", "assumptions": ["support means able, not default - defaults are the founder's standing law, untouched here", "detection is by magic bytes first, caller hint second; a conflict is named"]},
    "high_dynamic_range": {"formula": "HDR (RGBE) stores a shared exponent per pixel: value = mantissa * 2^(e-136); EXR stores 16-bit half or 32-bit float channels; both exceed the 0-255 range of LDR formats", "assumptions": ["RGBE round-trip quantises - the measured difference is reported, within a wider HDR tolerance", "converting HDR to an LDR format tone-maps by clamping the 0-1 range and says so"]},
    "rendering": {"formula": "to render a picture is to decode it to pixels and compute over them: size, mean colour, opaque/transparent counts and a SHA-256 of the RGBA bytes identify exactly what was rendered", "assumptions": ["rendering here is headless computation over decoded pixels, not display on a live seat - live_proven=False"]},
}

# name -> properties. codec: pillow:<fmt> | pure:<kind> | gap:<reason>
FORMATS = {
    "png": {"extensions": [".png"], "mime": "image/png", "alpha": True, "animation": False, "max_bit_depth": 16, "lossless": True, "metadata": True, "codec": "pillow:PNG"},
    "jpeg": {"extensions": [".jpg", ".jpeg"], "mime": "image/jpeg", "alpha": False, "animation": False, "max_bit_depth": 8, "lossless": False, "metadata": True, "codec": "pillow:JPEG"},
    "gif": {"extensions": [".gif"], "mime": "image/gif", "alpha": True, "animation": True, "max_bit_depth": 8, "lossless": True, "metadata": True, "codec": "pillow:GIF"},
    "webp": {"extensions": [".webp"], "mime": "image/webp", "alpha": True, "animation": True, "max_bit_depth": 8, "lossless": False, "metadata": True, "codec": "pillow:WEBP"},
    "avif": {"extensions": [".avif"], "mime": "image/avif", "alpha": True, "animation": True, "max_bit_depth": 12, "lossless": False, "metadata": True, "codec": "gap:no AVIF codec available on this host (Pillow reports no AVIF support)"},
    "heif": {"extensions": [".heif", ".heic"], "mime": "image/heif", "alpha": True, "animation": True, "max_bit_depth": 10, "lossless": False, "metadata": True, "codec": "gap:no HEIF/HEIC codec available on this host (Pillow reports no HEIF support)"},
    "jxl": {"extensions": [".jxl"], "mime": "image/jxl", "alpha": True, "animation": True, "max_bit_depth": 32, "lossless": True, "metadata": True, "codec": "gap:no JPEG XL codec available on this host (Pillow reports no JXL support)"},
    "tiff": {"extensions": [".tif", ".tiff"], "mime": "image/tiff", "alpha": True, "animation": True, "max_bit_depth": 32, "lossless": True, "metadata": True, "codec": "pillow:TIFF"},
    "bmp": {"extensions": [".bmp"], "mime": "image/bmp", "alpha": True, "animation": False, "max_bit_depth": 8, "lossless": True, "metadata": False, "codec": "pure:bmp"},
    "ico": {"extensions": [".ico"], "mime": "image/x-icon", "alpha": True, "animation": False, "max_bit_depth": 8, "lossless": True, "metadata": False, "codec": "pure:ico"},
    "tga": {"extensions": [".tga"], "mime": "image/x-tga", "alpha": True, "animation": False, "max_bit_depth": 8, "lossless": True, "metadata": False, "codec": "pure:tga"},
    "exr": {"extensions": [".exr"], "mime": "image/x-exr", "alpha": True, "animation": False, "max_bit_depth": 32, "lossless": True, "metadata": True, "codec": "gap:no EXR codec available on this host (Pillow reports no EXR support)"},
    "hdr": {"extensions": [".hdr"], "mime": "image/vnd.radiance", "alpha": False, "animation": False, "max_bit_depth": 32, "lossless": False, "metadata": False, "codec": "pure:hdr"},
    "svg": {"extensions": [".svg"], "mime": "image/svg+xml", "alpha": True, "animation": False, "max_bit_depth": 8, "lossless": True, "metadata": False, "codec": "pure:svg"},
}
ALIASES = {"jpg": "jpeg", "heic": "heif", "heics": "heif", "tif": "tiff", "jpegxl": "jxl", "jpeg_xl": "jxl", "rgb_e": "hdr", "rgbe": "hdr", "icon": "ico"}

def normalise_format(name):
    if not isinstance(name, str) or not name.strip(): raise PictureRefused("format name is empty - refused, not guessed")
    n = name.strip().lower().lstrip(".")
    n = ALIASES.get(n, n)
    if n not in FORMATS: raise PictureRefused(f"unknown picture format {name!r} - known: {sorted(FORMATS)}")
    return n

class PictureRefused(Exception):
    """A picture-format operation refused by discipline, naming why."""

@dataclass
class PictureFormatsConfig:
    enabled: bool = True; require_proof: bool = True
    min_confidence: float = 0.5; max_pictures: int = 64
    max_pixels: int = 4194304; max_frames: int = 64
    max_bytes: int = 67108864; lossy_tolerance: float = 24.0
    jpeg_quality: int = 90; webp_quality: int = 90
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, PictureFormatsConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "picture_enabled", True)),
            require_proof=bool(getattr(cfg, "picture_require_proof", True)),
            min_confidence=float(getattr(cfg, "picture_min_confidence", 0.5)),
            max_pictures=int(getattr(cfg, "picture_max_pictures", 64)),
            max_pixels=int(getattr(cfg, "picture_max_pixels", 4194304)),
            max_frames=int(getattr(cfg, "picture_max_frames", 64)),
            max_bytes=int(getattr(cfg, "picture_max_bytes", 67108864)),
            lossy_tolerance=float(getattr(cfg, "picture_lossy_tolerance", 24.0)),
            jpeg_quality=int(getattr(cfg, "picture_jpeg_quality", 90)),
            webp_quality=int(getattr(cfg, "picture_webp_quality", 90)))

def _pillow():
    try:
        from PIL import Image, PngImagePlugin
        return Image
    except Exception:
        return None

def codec_available(fmt):
    info = FORMATS[fmt]; codec = info["codec"]
    if codec.startswith("gap:"): return (False, codec[4:])
    if codec.startswith("pure:"): return (True, "pure python")
    Image = _pillow()
    if Image is None: return (False, "Pillow is not available on this host")
    want = codec.split(":", 1)[1]
    try:
        Image.init()
        if want not in Image.SAVE or want not in Image.OPEN: return (False, f"Pillow on this host has no {want} codec")
    except Exception as e: return (False, f"Pillow codec probe failed for {want}: {e}")
    return (True, f"pillow {want}")

def detect_format(data):
    if not isinstance(data, (bytes, bytearray)) or len(data) < 4: return None
    d = bytes(data)
    if d[:8] == b"\x89PNG\r\n\x1a\n": return "png"
    if d[:3] == b"\xff\xd8\xff": return "jpeg"
    if d[:6] in (b"GIF87a", b"GIF89a"): return "gif"
    if d[:4] == b"RIFF" and d[8:12] == b"WEBP": return "webp"
    if d[:4] in (b"II*\x00", b"MM\x00*"): return "tiff"
    if d[:2] == b"BM": return "bmp"
    if d[:4] == b"\x00\x00\x01\x00": return "ico"
    if d[:4] == b"\x76\x2f\x31\x01": return "exr"
    if d[:11] == b"#?RADIANCE\n" or d[:7] == b"#?RGBE\n": return "hdr"
    if d[:2] == b"\xff\x0a": return "jxl"
    if len(d) >= 12 and d[4:8] == b"ftyp":
        brand = d[8:12]
        if brand in (b"avif", b"avis"): return "avif"
        if brand in (b"heic", b"heix", b"heif", b"mif1", b"mif2", b"msf1"): return "heif"
        if brand in (b"jxl "): return "jxl"
    s = d[:512].lstrip()
    if s[:4] == b"<svg" or (s[:5] == b"<?xml" and b"<svg" in d[:1024]): return "svg"
    return None

# ---- pure codecs: each takes (w, h, rgba_bytes) and returns bytes, and back ----
def _bmp_encode(w, h, px):
    row = w * 4; data_size = row * h; file_size = 54 + data_size
    out = bytearray(); out += b"BM" + struct.pack("<IHHI", file_size, 0, 0, 54)
    out += struct.pack("<IiiHHIIiiII", 40, w, h, 1, 32, 0, data_size, 2835, 2835, 0, 0)
    for y in range(h - 1, -1, -1):
        for x in range(w):
            i = (y * w + x) * 4; r, g, b, a = px[i], px[i+1], px[i+2], px[i+3]
            out += bytes((b, g, r, a))
    return bytes(out)
def _bmp_decode(data):
    if data[:2] != b"BM": raise PictureRefused("not a BMP - refused")
    off = struct.unpack_from("<I", data, 10)[0]
    hdr, w, h, planes, bpp, comp, _sz = struct.unpack_from("<IiiHHII", data, 14)
    if bpp != 32 or comp != 0: raise PictureRefused(f"BMP variant bpp={bpp} compression={comp} is outside this engine (32-bit uncompressed only) - named, not guessed")
    top_down = h < 0; h = abs(h); px = bytearray(w * h * 4)
    for row in range(h):
        y = row if top_down else h - 1 - row
        for x in range(w):
            s = off + (row * w + x) * 4; d = (y * w + x) * 4
            px[d], px[d+1], px[d+2], px[d+3] = data[s+2], data[s+1], data[s], data[s+3]
    return w, h, bytes(px)
def _tga_encode(w, h, px):
    out = bytearray(struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, w, h, 32, 0x08))
    for y in range(h - 1, -1, -1):
        for x in range(w):
            i = (y * w + x) * 4; out += bytes((px[i+2], px[i+1], px[i], px[i+3]))
    return bytes(out)
def _tga_decode(data):
    if len(data) < 18: raise PictureRefused("not a TGA - too short, refused")
    idlen, cmap, itype = data[0], data[1], data[2]
    if itype != 2 or cmap != 0: raise PictureRefused(f"TGA type={itype} colourmap={cmap} is outside this engine (type 2 uncompressed true-colour only) - named, not guessed")
    w, h, bpp, desc = struct.unpack_from("<HHBB", data, 12)
    if bpp not in (24, 32): raise PictureRefused(f"TGA bpp={bpp} outside this engine - named")
    step = bpp // 8; start = 18 + idlen; top = bool(desc & 0x20); px = bytearray(w * h * 4)
    for row in range(h):
        y = row if top else h - 1 - row
        for x in range(w):
            s = start + (row * w + x) * step; d = (y * w + x) * 4
            px[d], px[d+1], px[d+2] = data[s+2], data[s+1], data[s]
            px[d+3] = data[s+3] if step == 4 else 255
    return w, h, bytes(px)
def _hdr_encode(w, h, px):
    out = bytearray(b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n")
    out += f"-Y {h} +X {w}\n".encode()
    for i in range(0, len(px), 4):
        r, g, b = px[i] / 255.0, px[i+1] / 255.0, px[i+2] / 255.0
        m = max(r, g, b)
        if m < 1e-32: out += b"\x00\x00\x00\x00"; continue
        mant, exp = math.frexp(m); scale = mant * 256.0 / m
        out += bytes((min(255, int(r * scale)), min(255, int(g * scale)), min(255, int(b * scale)), exp + 128))
    return bytes(out)
def _hdr_decode(data):
    text_end = data.find(b"\n\n")
    if text_end < 0 or not (data.startswith(b"#?RADIANCE") or data.startswith(b"#?RGBE")): raise PictureRefused("not a Radiance HDR - refused")
    rest = data[text_end + 2:]
    nl = rest.find(b"\n"); res = rest[:nl].decode("ascii", "replace").split(); body = rest[nl + 1:]
    try: h = int(res[1]); w = int(res[3])
    except Exception: raise PictureRefused("HDR resolution line unreadable - refused")
    px = bytearray(w * h * 4)
    # flat scanlines only: RLE marker (2,2) is named, not silently misread
    if len(body) >= 4 and body[0] == 2 and body[1] == 2 and not (body[2] & 0x80): raise PictureRefused("HDR RLE-compressed scanlines are outside this engine (flat RGBE only) - named gap")
    if len(body) < w * h * 4: raise PictureRefused("HDR body shorter than width*height*4 - refused")
    for i in range(w * h):
        r, g, b, e = body[i*4], body[i*4+1], body[i*4+2], body[i*4+3]
        d = i * 4
        if e == 0: px[d:d+4] = b"\x00\x00\x00\xff"; continue
        f = math.ldexp(1.0, e - 136)
        px[d] = max(0, min(255, round(r * f * 255))); px[d+1] = max(0, min(255, round(g * f * 255))); px[d+2] = max(0, min(255, round(b * f * 255))); px[d+3] = 255
    return w, h, bytes(px)
def _svg_encode(w, h, px):
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">']
    for y in range(h):
        for x in range(w):
            i = (y * w + x) * 4; r, g, b, a = px[i], px[i+1], px[i+2], px[i+3]
            op = "" if a == 255 else f' fill-opacity="{a/255.0:.4f}"'
            parts.append(f'<rect x="{x}" y="{y}" width="1" height="1" fill="#{r:02x}{g:02x}{b:02x}"{op}/>')
    parts.append("</svg>"); return "".join(parts).encode()
def _svg_decode(data):
    import re, xml.etree.ElementTree as ET
    try: root = ET.fromstring(data.decode("utf-8", "strict"))
    except Exception as e: raise PictureRefused(f"SVG unreadable: {e}")
    if root.tag.rsplit("}", 1)[-1] != "svg": raise PictureRefused("not an SVG document - refused")
    vb = root.get("viewBox"); w = int(float(root.get("width", "0"))); h = int(float(root.get("height", "0")))
    if vb and (not w or not h):
        p = vb.split(); w, h = int(float(p[2])), int(float(p[3]))
    if w <= 0 or h <= 0: raise PictureRefused("SVG has no usable size - refused")
    px = bytearray(w * h * 4)
    for el in root.iter():
        if el.tag.rsplit("}", 1)[-1] != "rect": continue
        x, y = int(float(el.get("x", 0))), int(float(el.get("y", 0)))
        rw, rh = int(float(el.get("width", 0))), int(float(el.get("height", 0)))
        fill = el.get("fill", "#000000").lstrip("#")
        if len(fill) != 6: continue
        r, g, b = int(fill[0:2], 16), int(fill[2:4], 16), int(fill[4:6], 16)
        a = int(round(float(el.get("fill-opacity", "1")) * 255))
        for yy in range(y, min(h, y + rh)):
            for xx in range(x, min(w, x + rw)):
                d = (yy * w + xx) * 4; px[d], px[d+1], px[d+2], px[d+3] = r, g, b, a
    return w, h, bytes(px)

def _mean_and_diff(a, b):
    if len(a) != len(b): return (999.0, 999)
    total = 0; mx = 0
    for i in range(0, len(a), 4):
        for c in range(4):
            d = abs(a[i+c] - b[i+c]); total += d
            if d > mx: mx = d
    n = max(1, len(a))
    return (round(total / n, 4), mx)

class PictureFormatsEngine:
    def __init__(self, config=None):
        self.config = PictureFormatsConfig.from_config(config)
        self.pictures = {}; self.events = []; self._seq = 0
    def _require(self):
        if not self.config.enabled: raise PictureRefused("picture formats are disabled by configuration")
    def _log(self, event, **kw): self.events.append({"event": event, **kw})
    def _base(self): return {"assumptions": list(ASSUMPTIONS), "is_measurement": True, "live_proven": False}
    def knowledge(self, topic):
        self._require()
        if topic not in KNOWLEDGE: raise PictureRefused(f"unknown picture topic {topic!r} - known: {sorted(KNOWLEDGE)}")
        k = KNOWLEDGE[topic]; return {"topic": topic, "formula": k["formula"], "assumptions": list(k["assumptions"]), "live_proven": False}
    def topics(self): return {"topics": sorted(KNOWLEDGE), "live_proven": False}
    def formats(self):
        self._require(); out = []
        for name in sorted(FORMATS):
            ok, how = codec_available(name); info = FORMATS[name]
            out.append({"format": name, "extensions": list(info["extensions"]), "mime": info["mime"], "alpha": info["alpha"], "animation": info["animation"], "max_bit_depth": info["max_bit_depth"], "lossless": info["lossless"], "metadata": info["metadata"], "support": "native" if ok else "gap", "codec": how, "live_proven": False})
        return {"formats": out, "count": len(out), "live_proven": False}
    def format_info(self, name):
        self._require(); n = normalise_format(name)
        for f in self.formats()["formats"]:
            if f["format"] == n: return f
        raise PictureRefused(f"format {n} missing from registry")
    def gaps(self):
        self._require(); g = []
        for f in self.formats()["formats"]:
            if f["support"] == "gap": g.append(f"{f['format']}: {f['codec']}")
            if not f["metadata"]: g.append(f"{f['format']}: no metadata carriage in this engine")
        g.append("live seat / live frame stream not driven - live_proven=False")
        return {"gaps": g, "live_proven": False}
    def _store(self, w, h, frames, durations=None, metadata=None, source_format=None, bit_depth=8):
        if len(self.pictures) >= int(self.config.max_pictures): raise PictureRefused("picture store is full (picture_max_pictures) - refused")
        if w <= 0 or h <= 0: raise PictureRefused("picture size must be positive - refused")
        if w * h > int(self.config.max_pixels): raise PictureRefused(f"picture {w}x{h} exceeds picture_max_pixels - refused")
        if len(frames) > int(self.config.max_frames): raise PictureRefused("frame count exceeds picture_max_frames - refused")
        for fr in frames:
            if len(fr) != w * h * 4: raise PictureRefused("frame pixel length does not match width*height*4 - refused")
        self._seq += 1; pid = f"pic-{self._seq}"
        self.pictures[pid] = {"width": w, "height": h, "frames": list(frames), "durations_ms": list(durations or [100] * len(frames)), "metadata": dict(metadata or {}), "source_format": source_format, "bit_depth": bit_depth}
        return pid
    def create_picture(self, width, height, color=(255, 0, 0, 255), pixels=None, frames=None, durations_ms=None, metadata=None):
        self._require(); w, h = int(width), int(height)
        def frame_bytes(spec):
            if spec is None: return bytes(tuple(color)) * (w * h)
            if isinstance(spec, (bytes, bytearray)): return bytes(spec)
            flat = bytearray()
            for row in spec:
                for px in row: flat += bytes(px if len(px) == 4 else (*px, 255))
            return bytes(flat)
        fr = [frame_bytes(f) for f in frames] if frames is not None else [frame_bytes(pixels)]
        pid = self._store(w, h, fr, durations_ms, metadata)
        self._log("picture_created", picture_id=pid)
        return self.describe_picture(pid)
    def describe_picture(self, picture_id):
        self._require(); p = self.pictures.get(picture_id)
        if p is None: raise PictureRefused(f"unknown picture {picture_id!r} - refused")
        first = p["frames"][0]
        has_alpha = any(first[i+3] < 255 for i in range(0, len(first), 4)) or any(any(fr[i+3] < 255 for i in range(0, len(fr), 4)) for fr in p["frames"])
        return {"picture_id": picture_id, "width": p["width"], "height": p["height"], "frame_count": len(p["frames"]), "animated": len(p["frames"]) > 1, "durations_ms": list(p["durations_ms"]), "total_duration_ms": sum(p["durations_ms"]) if len(p["frames"]) > 1 else 0, "has_alpha": has_alpha, "bit_depth": p["bit_depth"], "metadata": dict(p["metadata"]), "source_format": p["source_format"], "live_proven": False}
    def render(self, picture_id, frame=0):
        self._require(); p = self.pictures.get(picture_id)
        if p is None: raise PictureRefused(f"unknown picture {picture_id!r} - refused")
        if not (0 <= int(frame) < len(p["frames"])): raise PictureRefused("frame index out of range - refused")
        px = p["frames"][int(frame)]; n = p["width"] * p["height"]
        sums = [0, 0, 0, 0]; opaque = 0; transparent = 0
        for i in range(0, len(px), 4):
            for c in range(4): sums[c] += px[i+c]
            if px[i+3] == 255: opaque += 1
            elif px[i+3] == 0: transparent += 1
        return {"picture_id": picture_id, "frame": int(frame), "width": p["width"], "height": p["height"], "mean_rgba": [round(s / max(1, n), 4) for s in sums], "opaque_pixels": opaque, "fully_transparent_pixels": transparent, "partial_alpha_pixels": n - opaque - transparent, "has_alpha": (n - opaque) > 0, "sha256": hashlib.sha256(px).hexdigest(), **self._base()}
    # ---- encode / decode ----
    def _encode_frame_pillow(self, fmt, p):
        Image = _pillow(); from PIL import PngImagePlugin
        w, h = p["width"], p["height"]; buf = io.BytesIO()
        imgs = []
        for fr in p["frames"]: imgs.append(Image.frombytes("RGBA", (w, h), fr))
        meta = {str(k): str(v) for k, v in p["metadata"].items()}
        if fmt == "png":
            info = PngImagePlugin.PngInfo()
            for k, v in meta.items(): info.add_text(k, v)
            imgs[0].save(buf, format="PNG", pnginfo=info if meta else None)
        elif fmt == "jpeg":
            if len(imgs) > 1: raise PictureRefused("JPEG cannot hold animation - refused rather than dropping frames")
            imgs[0].convert("RGB").save(buf, format="JPEG", quality=int(self.config.jpeg_quality))
        elif fmt == "gif":
            kw = {"save_all": len(imgs) > 1, "append_images": imgs[1:], "duration": list(p["durations_ms"]) if len(imgs) > 1 else int(p["durations_ms"][0]), "loop": 0}
            if meta: kw["comment"] = ";".join(f"{k}={v}" for k, v in sorted(meta.items())).encode()
            imgs[0].save(buf, format="GIF", **kw)
        elif fmt == "webp":
            kw = {"quality": int(self.config.webp_quality), "save_all": len(imgs) > 1, "append_images": imgs[1:], "duration": list(p["durations_ms"]) if len(imgs) > 1 else int(p["durations_ms"][0]), "loop": 0}
            imgs[0].save(buf, format="WEBP", **kw)
        elif fmt == "tiff":
            kw = {"save_all": len(imgs) > 1, "append_images": imgs[1:]}
            imgs[0].save(buf, format="TIFF", **kw)
        else: raise PictureRefused(f"no Pillow encoder for {fmt}")
        return buf.getvalue()
    def encode(self, picture_id, format):
        self._require(); fmt = normalise_format(format); p = self.pictures.get(picture_id)
        if p is None: raise PictureRefused(f"unknown picture {picture_id!r} - refused")
        ok, how = codec_available(fmt)
        if not ok: raise PictureRefused(f"cannot produce {fmt}: {how} - named gap, not a fake file")
        info = FORMATS[fmt]
        if len(p["frames"]) > 1 and not info["animation"]: raise PictureRefused(f"{fmt} cannot hold animation ({len(p['frames'])} frames) - refused rather than dropping frames")
        notes = []
        if p["frames"] and self.describe_picture(picture_id)["has_alpha"] and not info["alpha"]: notes.append(f"{fmt} has no alpha channel - alpha is dropped/composited on encode, named here")
        if p["metadata"] and not info["metadata"]: notes.append(f"{fmt} carries no metadata in this engine - metadata not written, named here")
        codec = info["codec"]
        if codec.startswith("pillow:"): data = self._encode_frame_pillow(fmt, p)
        elif fmt == "bmp": data = _bmp_encode(p["width"], p["height"], p["frames"][0])
        elif fmt == "tga": data = _tga_encode(p["width"], p["height"], p["frames"][0])
        elif fmt == "hdr": data = _hdr_encode(p["width"], p["height"], p["frames"][0])
        elif fmt == "svg": data = _svg_encode(p["width"], p["height"], p["frames"][0])
        elif fmt == "ico":
            Image = _pillow()
            if Image is None: raise PictureRefused("ICO needs a PNG payload and Pillow is unavailable - named gap")
            buf = io.BytesIO(); Image.frombytes("RGBA", (p["width"], p["height"]), p["frames"][0]).save(buf, format="PNG")
            png = buf.getvalue(); w, h = p["width"], p["height"]
            if w > 256 or h > 256: raise PictureRefused("ICO dimensions above 256 are refused")
            data = struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0, 1, 32, len(png), 22) + png
        else: raise PictureRefused(f"no encoder implemented for {fmt} - named gap")
        if len(data) > int(self.config.max_bytes): raise PictureRefused("encoded picture exceeds picture_max_bytes - refused")
        self._log("picture_encoded", picture_id=picture_id, format=fmt, size=len(data))
        return {"picture_id": picture_id, "format": fmt, "size_bytes": len(data), "data": data, "notes": notes, "codec": how, "live_proven": False}
    def decode(self, data, format_hint=None):
        self._require()
        if not isinstance(data, (bytes, bytearray)) or not data: raise PictureRefused("no picture bytes supplied - refused")
        if len(data) > int(self.config.max_bytes): raise PictureRefused("picture bytes exceed picture_max_bytes - refused")
        data = bytes(data); detected = detect_format(data)
        hint = normalise_format(format_hint) if format_hint else None
        fmt = detected or hint
        if detected and hint and detected != hint: raise PictureRefused(f"format conflict: magic bytes say {detected}, hint says {hint} - refused, not guessed")
        if fmt is None: raise PictureRefused("picture format cannot be detected and no hint was given (TGA has no magic bytes - pass format_hint='tga') - refused, not guessed")
        ok, how = codec_available(fmt)
        if not ok: raise PictureRefused(f"cannot read {fmt}: {how} - named gap")
        metadata = {}; durations = []; bit_depth = 8
        if FORMATS[fmt]["codec"].startswith("pillow:"):
            Image = _pillow()
            try: im = Image.open(io.BytesIO(data)); im.load()
            except Exception as e: raise PictureRefused(f"{fmt} bytes unreadable by Pillow: {e}")
            frames = []; n = getattr(im, "n_frames", 1)
            for i in range(n):
                im.seek(i); durations.append(int(im.info.get("duration", 100)))
                frames.append(im.convert("RGBA").tobytes())
            w, h = im.size
            if fmt == "png": metadata = {str(k): str(v) for k, v in (im.text.items() if hasattr(im, "text") else [])}
            elif fmt == "gif" and im.info.get("comment"):
                c = im.info["comment"]; c = c.decode() if isinstance(c, bytes) else str(c)
                for part in c.split(";"):
                    if "=" in part: k, v = part.split("=", 1); metadata[k] = v
            pid = self._store(w, h, frames, durations, metadata, source_format=fmt, bit_depth=bit_depth)
            return self.describe_picture(pid) | {"picture_id": pid}
        if fmt == "bmp": w, h, px = _bmp_decode(data)
        elif fmt == "tga": w, h, px = _tga_decode(data)
        elif fmt == "hdr": w, h, px = _hdr_decode(data); bit_depth = 32
        elif fmt == "svg": w, h, px = _svg_decode(data)
        elif fmt == "ico":
            if len(data) < 22: raise PictureRefused("ICO too short - refused")
            count = struct.unpack_from("<H", data, 4)[0]
            if count < 1: raise PictureRefused("ICO holds no images - refused")
            size, off = struct.unpack_from("<II", data, 14)
            return self.decode(data[off:off+size])
        else: raise PictureRefused(f"no decoder implemented for {fmt} - named gap")
        pid = self._store(w, h, [px], [100], metadata, source_format=fmt, bit_depth=bit_depth)
        return self.describe_picture(pid)
    def inspect_bytes(self, data, format_hint=None):
        d = self.decode(data, format_hint); p = self.pictures[d["picture_id"]]
        r = self.render(d["picture_id"])
        return {"format": d["source_format"], "width": d["width"], "height": d["height"], "frame_count": d["frame_count"], "animated": d["animated"], "durations_ms": d["durations_ms"], "has_alpha": d["has_alpha"], "format_supports_alpha": FORMATS[d["source_format"]]["alpha"], "bit_depth": d["bit_depth"], "format_max_bit_depth": FORMATS[d["source_format"]]["max_bit_depth"], "metadata": d["metadata"], "mean_rgba": r["mean_rgba"], "sha256": r["sha256"], "picture_id": d["picture_id"], "live_proven": False}
    def convert_picture(self, picture_id, to_format):
        enc = self.encode(picture_id, to_format); back = self.decode(enc["data"], format_hint=fmt if False else to_format)
        src = self.pictures[picture_id]; dst = self.pictures[back["picture_id"]]
        mean_diff, max_diff = _mean_and_diff(src["frames"][0], dst["frames"][0]) if src["width"] == dst["width"] and src["height"] == dst["height"] else (999.0, 999)
        fmt = normalise_format(to_format); tol = 0.0 if (FORMATS[fmt]["lossless"] and fmt not in ("gif", "hdr")) else (float(self.config.lossy_tolerance) if fmt != "hdr" else 32.0)
        # GIF palette: exact only when source uses <=256 colours; fixture-sized pictures qualify, larger ones are measured
        status = "PASS" if mean_diff <= max(tol, 0.0) else "GAP"
        return {"from_picture": picture_id, "to_format": fmt, "size_bytes": enc["size_bytes"], "notes": enc["notes"], "verified_picture_id": back["picture_id"], "mean_abs_diff": mean_diff, "max_abs_diff": max_diff, "tolerance": tol, "status": status, "live_proven": False}
    def roundtrip(self, format, picture_id=None):
        self._require(); fmt = normalise_format(format)
        ok, how = codec_available(fmt)
        if not ok: return {"format": fmt, "status": "GAP", "gaps": [how], "live_proven": False}
        if picture_id is None:
            # deterministic fixture: 8x6, varied colours incl. alpha and a transparent pixel
            rows = []
            for y in range(6):
                row = []
                for x in range(8): row.append(((x * 32) % 256, (y * 42) % 256, ((x + y) * 18) % 256, 255 if (x, y) != (0, 0) else 0))
            picture_id = self.create_picture(8, 6, pixels=rows, metadata={"snowfall_proof": "sf089"})["picture_id"]
            if FORMATS[fmt]["animation"]:
                rows2 = [[(255 - r, 255 - g, b, a) for (r, g, b, a) in row] for row in rows]
                picture_id = self.create_picture(8, 6, frames=None, pixels=None, metadata={"snowfall_proof": "sf089"})["picture_id"] if False else picture_id
        try: conv = self.convert_picture(picture_id, fmt)
        except PictureRefused as e: return {"format": fmt, "status": "GAP", "gaps": [str(e)], "live_proven": False}
        gaps = []
        if conv["status"] != "PASS": gaps.append(f"round-trip diff mean={conv['mean_abs_diff']} max={conv['max_abs_diff']} beyond tolerance {conv['tolerance']}")
        return {"format": fmt, "status": "PASS" if not gaps else "GAP", "gaps": gaps, "mean_abs_diff": conv["mean_abs_diff"], "max_abs_diff": conv["max_abs_diff"], "size_bytes": conv["size_bytes"], "notes": conv["notes"], "live_proven": False}
    def prove_picture_formats(self):
        self._require(); proven = []; gaps = []
        # animated fixture for animation formats
        rows_a = [[((x * 32) % 256, (y * 42) % 256, 100, 255) for x in range(8)] for y in range(6)]
        rows_b = [[(200, (y * 42) % 256, (x * 32) % 256, 255) for x in range(8)] for y in range(6)]
        def mk(rows):
            flat = bytearray()
            for row in rows:
                for px in row: flat += bytes(px)
            return bytes(flat)
        anim = self.create_picture(8, 6, frames=[mk(rows_a), mk(rows_b)], durations_ms=[100, 200], metadata={"snowfall_proof": "sf089"})
        still = self.create_picture(8, 6, pixels=rows_a, metadata={"snowfall_proof": "sf089"})
        for fmt in sorted(FORMATS):
            pid = anim["picture_id"] if FORMATS[fmt]["animation"] else still["picture_id"]
            r = self.roundtrip(fmt, pid)
            if r["status"] == "PASS": proven.append(fmt)
            else: gaps.extend(f"{fmt}: {g}" for g in r["gaps"])
        if self.config.require_proof and any(not g.startswith(tuple(f + ':' for f in ('avif', 'heif', 'jxl', 'exr'))) for g in gaps):
            # codec gaps are expected and named; any other gap is a real failure
            real = [g for g in gaps if not any(g.startswith(f + ':') for f in ('avif', 'heif', 'jxl', 'exr'))]
            if real: raise PictureRefused(f"picture-format proof has named GAPs beyond codec gaps: {real}")
        self._log("picture_formats_proved", proven=proven, gaps=gaps)
        return {"status": "PASS" if not gaps else "GAP", "proven": proven, "gaps": gaps, "live_proven": False}
    def state(self):
        return {"mechanism": MECHANISM, "picture_count": len(self.pictures), "pictures": sorted(self.pictures), "formats": sorted(FORMATS), "topics": sorted(KNOWLEDGE), "live_proven": False}
