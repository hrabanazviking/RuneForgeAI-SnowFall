"""SF-089 battery: every picture format (C-220).
Real code paths: every format in the ROADMAP list is registered with
its real properties (alpha, animation, bit depth, metadata); native
formats are read, rendered (computed mean / counts / SHA-256 over
decoded pixels), converted and produced, and proven by per-format
round-trip (lossless exact, lossy within the configured tolerance,
measured not asserted); animated GIF/WebP/TIFF keep their frames;
PNG/GIF metadata round-trips where the format really carries it;
AVIF, HEIF/HEIC, JPEG XL and EXR are named codec gaps on this host -
refused by name, never faked; detection is by magic bytes, conflicts
and undetectable bytes are refused; config via TOML/env only, bounds
fail closed. Fixture numbers; live_proven=False throughout."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.picture_formats import PictureFormatsEngine, PictureRefused, PictureFormatsConfig, detect_format, normalise_format, FORMATS
from snowfall.config import load_config

def eng(**kw): return PictureFormatsEngine(PictureFormatsConfig(**kw))
def rows_a(): return [[((x*32)%256,(y*42)%256,100,255) for x in range(8)] for y in range(6)]
def rows_b(): return [[(200,(y*42)%256,(x*32)%256,255) for x in range(8)] for y in range(6)]
def flat(rows):
    out=bytearray()
    for r in rows:
        for px in r: out+=bytes(px)
    return bytes(out)
def still(e, **kw): return e.create_picture(8,6,pixels=rows_a(),metadata={"snowfall_proof":"sf089"},**kw)["picture_id"]
def anim(e): return e.create_picture(8,6,frames=[flat(rows_a()),flat(rows_b())],durations_ms=[100,200],metadata={"snowfall_proof":"sf089"})["picture_id"]
NATIVE=["png","jpeg","gif","webp","tiff","bmp","ico","tga","hdr","svg"]
GAPS=["avif","heif","jxl","exr"]

class KnowledgeAndRegistryTests(unittest.TestCase):
    def test_all_eight_topics_with_assumptions(self):
        e=eng(); topics=e.topics()["topics"]
        self.assertEqual(topics,["alpha","animation","bit_depth","compression","formats","high_dynamic_range","metadata","rendering"])
        for t in topics:
            k=e.knowledge(t); self.assertTrue(k["formula"]); self.assertTrue(k["assumptions"]); self.assertFalse(k["live_proven"])
    def test_unknown_topic_refused(self):
        with self.assertRaises(PictureRefused): eng().knowledge("teleportation")
    def test_every_roadmap_format_registered(self):
        names={f["format"] for f in eng().formats()["formats"]}
        self.assertEqual(names,set(NATIVE+GAPS))
        self.assertEqual(eng().formats()["count"],14)
    def test_real_properties_known(self):
        e=eng()
        self.assertFalse(e.format_info("jpeg")["alpha"]); self.assertTrue(e.format_info("png")["alpha"])
        self.assertTrue(e.format_info("gif")["animation"]); self.assertFalse(e.format_info("bmp")["animation"])
        self.assertGreaterEqual(e.format_info("tiff")["max_bit_depth"],16); self.assertEqual(e.format_info("jpeg")["max_bit_depth"],8)
        self.assertFalse(e.format_info("bmp")["metadata"]); self.assertTrue(e.format_info("png")["metadata"])
    def test_aliases_normalised_and_unknown_refused(self):
        self.assertEqual(normalise_format("jpg"),"jpeg"); self.assertEqual(normalise_format(".heic"),"heif"); self.assertEqual(normalise_format("tif"),"tiff")
        with self.assertRaises(PictureRefused): normalise_format("xyz")
    def test_native_and_gap_support_honest(self):
        e=eng()
        for f in e.formats()["formats"]:
            if f["format"] in NATIVE: self.assertEqual(f["support"],"native",f)
            else: self.assertEqual(f["support"],"gap",f)
        gaptext=" ".join(eng().gaps()["gaps"])
        for g in GAPS: self.assertIn(g,gaptext)

class ReadRenderTests(unittest.TestCase):
    def test_create_and_render_computed(self):
        e=eng(); pid=still(e); r=e.render(pid)
        self.assertEqual((r["width"],r["height"]),(8,6)); self.assertEqual(r["opaque_pixels"],48); self.assertFalse(r["has_alpha"]); self.assertFalse(r["live_proven"])
        self.assertEqual(len(r["sha256"]),64)
    def test_alpha_computed_from_pixels(self):
        e=eng(); rows=rows_a(); rows[0][0]=(10,20,30,0)
        pid=e.create_picture(8,6,pixels=rows)["picture_id"]; r=e.render(pid)
        self.assertTrue(r["has_alpha"]); self.assertEqual(r["fully_transparent_pixels"],1)
    def test_detection_by_magic_bytes(self):
        e=eng(); pid=still(e)
        for fmt,want in (("png","png"),("jpeg","jpeg"),("gif","gif"),("webp","webp"),("tiff","tiff"),("bmp","bmp"),("ico","ico"),("hdr","hdr"),("svg","svg")):
            data=e.encode(pid,fmt)["data"]; self.assertEqual(detect_format(data),want,fmt)
    def test_inspect_reports_real_properties(self):
        e=eng(); pid=still(e); data=e.encode(pid,"png")["data"]; ins=e.inspect_bytes(data)
        self.assertEqual(ins["format"],"png"); self.assertEqual((ins["width"],ins["height"]),(8,6)); self.assertFalse(ins["animated"]); self.assertTrue(ins["format_supports_alpha"])
    def test_conflict_and_undetectable_refused(self):
        e=eng(); pid=still(e); data=e.encode(pid,"png")["data"]
        with self.assertRaises(PictureRefused): e.decode(data,format_hint="jpeg")
        with self.assertRaises(PictureRefused): e.decode(b"not a picture at all")
        with self.assertRaises(PictureRefused): e.decode(b"")
    def test_tga_needs_hint_and_reads_with_it(self):
        e=eng(); pid=still(e); data=e.encode(pid,"tga")["data"]
        with self.assertRaises(PictureRefused): e.decode(data)
        back=e.decode(data,format_hint="tga"); self.assertEqual(back["source_format"],"tga")

class RoundTripTests(unittest.TestCase):
    def test_lossless_roundtrips_exact(self):
        e=eng(); pid=still(e)
        for fmt in ("png","bmp","tga","ico","svg","tiff"):
            r=e.roundtrip(fmt,pid); self.assertEqual(r["status"],"PASS",(fmt,r)); self.assertEqual(r["max_abs_diff"],0,(fmt,r))
    def test_lossy_roundtrips_within_measured_tolerance(self):
        e=eng(); pid=still(e)
        for fmt in ("jpeg","webp"):
            r=e.roundtrip(fmt,pid); self.assertEqual(r["status"],"PASS",(fmt,r)); self.assertLessEqual(r["mean_abs_diff"],24.0)
    def test_hdr_roundtrip_within_rgbe_tolerance(self):
        e=eng(); r=e.roundtrip("hdr",still(e)); self.assertEqual(r["status"],"PASS",r); self.assertLessEqual(r["mean_abs_diff"],32.0)
    def test_gif_roundtrip_for_palette_sized_fixture(self):
        e=eng(); r=e.roundtrip("gif",anim(e)); self.assertEqual(r["status"],"PASS",r)
    def test_every_format_proof_names_gaps(self):
        proof=eng().prove_picture_formats()
        self.assertEqual(set(proof["proven"]),set(NATIVE))
        joined=" ".join(proof["gaps"])
        for g in GAPS: self.assertIn(g,joined)
        self.assertFalse(proof["live_proven"])
    def test_gap_formats_refused_by_name_never_faked(self):
        e=eng(); pid=still(e)
        for fmt in GAPS:
            with self.assertRaises(PictureRefused,msg=fmt): e.encode(pid,fmt)
            r=e.roundtrip(fmt,pid); self.assertEqual(r["status"],"GAP"); self.assertTrue(r["gaps"])
    def test_avif_magic_detected_but_read_refused_as_gap(self):
        fake=b"\x00\x00\x00\x18ftypavif"+b"\x00"*16
        self.assertEqual(detect_format(fake),"avif")
        with self.assertRaises(PictureRefused): eng().decode(fake)

class AnimationAlphaMetadataTests(unittest.TestCase):
    def test_animated_gif_keeps_frames_and_durations(self):
        e=eng(); enc=e.encode(anim(e),"gif"); back=e.decode(enc["data"])
        self.assertEqual(back["frame_count"],2); self.assertTrue(back["animated"]); self.assertEqual(back["durations_ms"],[100,200]); self.assertEqual(back["total_duration_ms"],300)
    def test_animated_webp_and_tiff_keep_frames(self):
        e=eng()
        for fmt in ("webp","tiff"):
            back=e.decode(e.encode(anim(e),fmt)["data"]); self.assertEqual(back["frame_count"],2,fmt); self.assertTrue(back["animated"],fmt)
    def test_animation_refused_for_still_only_formats(self):
        e=eng()
        for fmt in ("png","bmp","jpeg"):
            with self.assertRaises(PictureRefused,msg=fmt): e.encode(anim(e),fmt)
    def test_png_and_gif_metadata_roundtrip(self):
        e=eng(); pid=still(e)
        for fmt in ("png","gif"):
            back=e.decode(e.encode(pid,fmt)["data"],format_hint=fmt); self.assertEqual(back["metadata"].get("snowfall_proof"),"sf089",fmt)
    def test_metadata_gap_named_on_encode(self):
        e=eng(); enc=e.encode(still(e),"bmp"); self.assertTrue(any("metadata" in n for n in enc["notes"]))
    def test_alpha_gap_named_for_jpeg(self):
        e=eng(); rows=rows_a(); rows[0][0]=(1,2,3,0); pid=e.create_picture(8,6,pixels=rows)["picture_id"]
        enc=e.encode(pid,"jpeg"); self.assertTrue(any("alpha" in n for n in enc["notes"]))
    def test_conversion_matrix_spot_checks(self):
        e=eng(); pid=still(e)
        for fmt in NATIVE:
            c=e.convert_picture(pid,fmt); self.assertEqual(c["status"],"PASS",(fmt,c)); self.assertFalse(c["live_proven"])
    def test_bounds_fail_closed(self):
        e=eng(max_pixels=100)
        with self.assertRaises(PictureRefused): e.create_picture(20,20)
        e2=eng(max_frames=1)
        with self.assertRaises(PictureRefused): e2.create_picture(2,2,frames=[b"\x00"*16,b"\x00"*16])
    def test_state_honest(self):
        e=eng(); still(e); s=e.state(); self.assertFalse(s["live_proven"]); self.assertEqual(s["picture_count"],1); self.assertEqual(len(s["formats"]),14)

class ConfigTests(unittest.TestCase):
    def test_config_toml_env_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as dd:
            p=Path(dd)/"c.toml"; p.write_text("[picture]\njpeg_quality = 70\n")
            cfg=load_config(p); self.assertEqual(cfg.picture_jpeg_quality,70)
            e=PictureFormatsEngine(cfg); self.assertEqual(e.config.jpeg_quality,70)
            os.environ["SNOWFALL_PICTURE_JPEG_QUALITY"]="55"
            try: self.assertEqual(load_config(p).picture_jpeg_quality,55)
            finally: del os.environ["SNOWFALL_PICTURE_JPEG_QUALITY"]
            p.write_text("[picture]\njpeg_quality = 101\n")
            with self.assertRaises(ValueError): load_config(p)
            p.write_text("[picture]\nmax_pixels = 10\n")
            with self.assertRaises(ValueError): load_config(p)
    def test_engine_from_full_config(self):
        with tempfile.TemporaryDirectory() as dd:
            p=Path(dd)/"c.toml"; p.write_text("[picture]\nlossy_tolerance = 12.5\n")
            e=PictureFormatsEngine(load_config(p)); self.assertEqual(e.config.lossy_tolerance,12.5)

if __name__=="__main__": unittest.main()
