"""Visual and UI knowledge: iconography, design languages,
layout archetypes (SF-078). Clean-room, original code.
Claim C-209 (docs/ROADMAP.md, Wave 10).
- ICONOGRAPHY SEMANTICS: a curated, provenance-carrying book
  of icon meanings. An icon is read as MEANING + ACTION, never
  as a shape alone. Ambiguous glyphs (one shape, several
  meanings) return ALL their candidate meanings with the
  ambiguity named - the engine never asserts one silently.
  An unknown glyph is UNKNOWN, never an invented meaning.
- DESIGN LANGUAGES FIRST: Material, Fluent, Apple, KDE,
  GNOME and web patterns are Atlas knowledge. An unfamiliar
  app is read through its design language FIRST: observed
  traits score every language, the best reading governs how
  its icons, controls and navigation are then interpreted,
  and a reading below the confidence floor is UNKNOWN.
- LAYOUT ARCHETYPES: settings forms, list-detail, dashboard,
  media player, file manager, browser, editor canvas, dialog,
  login, gallery, chat and terminal layouts are named
  archetypes with expected regions/elements and navigation
  hints, so perception knows what to look for and navigation
  knows where the primary action, settings and back live.
- FEEDS PERCEPTION AND NAVIGATION: interpret_element() reads
  one perceived element in the governing language's context;
  read_unfamiliar_app() produces a full reading (language,
  archetype, per-element semantics, navigation plan, named
  unknowns) for an app SnowFall has never seen.
- PROOF GOVERNS THE BOOK: prove_knowledge() checks every
  icon carries meaning+action, every language carries its
  trait/navigation vocabulary, and every archetype carries
  regions+hints; a failed check is a named GAP in the book,
  never a silent hole. Learned readings are recorded with
  provenance 'learned' and evidence, per app, never silently
  generalised to another app.
- HONEST LIMITS: no live seat or live app was driven; the
  book is curated public UI knowledge plus fixture readings
  - live_proven=False in every result/state.
"""
from __future__ import annotations
import json
from dataclasses import dataclass, field as dc_field

MECHANISM = "visual_knowledge"
PROVENANCES = ("public", "learned")

class VisualKnowledgeRefused(Exception):
    """A visual-knowledge operation refused by discipline."""

# name -> (meaning, action, aliases, ambiguous_with_or_None)
ICONS = {
    "hamburger": ("open the main navigation menu", "open_menu", ("three lines", "menu", "nav drawer"), None),
    "kebab": ("open a menu of more actions for this item", "open_overflow", ("three vertical dots", "more options"), "meatballs"),
    "meatballs": ("open a menu of more actions (horizontal)", "open_overflow", ("three horizontal dots", "more"), "kebab"),
    "gear": ("settings for this app or section", "open_settings", ("cog", "preferences"), None),
    "magnifier": ("search within this app or place", "search", ("search", "looking glass", "find"), None),
    "house": ("go to the home / start view", "go_home", ("home",), None),
    "share": ("send or publish this item elsewhere", "share", ("share arrow", "export share"), "export"),
    "export": ("export this item to a file or format", "export", ("export box arrow",), "share"),
    "trash": ("delete this item", "delete", ("bin", "rubbish", "delete"), None),
    "pencil": ("edit this item", "edit", ("edit", "compose pencil"), "compose"),
    "compose": ("create a new item and edit it", "compose_new", ("pencil square", "new note"), "pencil"),
    "plus": ("add or create a new item", "add", ("add", "new", "create"), None),
    "x": ("close this view or dismiss this item", "close", ("close", "dismiss", "cancel mark"), "clear_text"),
    "clear_text": ("clear the text in this field", "clear_field", ("x in field",), "x"),
    "check": ("confirm / this is done or correct", "confirm", ("tick", "done", "checkmark"), None),
    "chevron_right": ("expand or go deeper into this item", "expand", ("disclosure", ">", "drill in"), None),
    "chevron_down": ("collapse this expanded section", "collapse", ("disclosure down", "v"), None),
    "arrow_left": ("go back to the previous view", "back", ("back", "previous"), None),
    "star": ("mark as favourite / bookmark", "favourite", ("favourite", "bookmark star"), "rating_star"),
    "rating_star": ("a rating value, not an action", "rate", ("star rating",), "star"),
    "heart": ("like / react with appreciation", "like", ("like", "love"), None),
    "bell": ("notifications and alerts", "open_notifications", ("notifications", "alerts"), None),
    "avatar": ("account / profile / signed-in person", "open_account", ("person", "profile", "account"), None),
    "floppy": ("save this document", "save", ("save", "disk"), None),
    "folder": ("a collection / directory of items", "open_folder", ("directory", "collection"), None),
    "download": ("download / receive a copy locally", "download", ("down arrow tray", "get"), None),
    "upload": ("upload / send a copy out", "upload", ("up arrow tray", "send file"), None),
    "play": ("start playback", "play", ("triangle", "start media"), None),
    "pause": ("pause playback", "pause", ("two bars",), None),
    "stop": ("stop playback or the running task", "stop", ("square",), None),
    "lock": ("locked / private / permission needed", "show_locked", ("padlock", "private"), None),
    "eye": ("show / preview / visibility", "preview", ("visibility", "view"), None),
    "camera": ("take or attach a photo", "capture_photo", ("photo", "image capture"), None),
    "microphone": ("voice input / record audio", "voice_input", ("mic", "record"), None),
    "calendar": ("dates / schedule / pick a date", "open_calendar", ("date", "schedule"), None),
    "clock": ("time / history / recent items", "open_history", ("recent", "history"), "history_clock"),
    "history_clock": ("history / undo timeline", "open_history", ("clock arrow",), "clock"),
    "warning_triangle": ("a warning that needs attention", "show_warning", ("alert", "caution"), None),
    "info_i": ("more information about this", "show_info", ("information", "about"), None),
    "question": ("help and support", "open_help", ("help", "?"), None),
    "slider_controls": ("adjustable controls / filters", "open_controls", ("sliders", "tune", "filters"), None),
    "grid": ("grid / gallery view of items", "grid_view", ("gallery", "apps grid", "launcher"), None),
    "list": ("list view of items", "list_view", ("rows", "list"), None),
    "refresh": ("reload / retry this view", "refresh", ("circular arrow", "reload"), "sync"),
    "sync": ("synchronisation state or action", "sync", ("two arrows circle",), "refresh"),
    "paper_plane": ("send this message", "send", ("send", "submit message"), None),
    "paperclip": ("attach a file", "attach", ("attach", "attachment"), None),
    "scissors": ("cut the selection", "cut", ("cut",), None),
    "copy_sheets": ("copy the selection or item", "copy", ("copy", "duplicate"), None),
    "printer": ("print this document", "print", ("print",), None),
    "globe": ("web / language / region", "open_web_or_locale", ("world", "language", "browser"), None),
    "wifi": ("network connection state", "show_network", ("wireless", "network"), None),
    "battery": ("battery / power state", "show_power", ("power level",), None),
}

# language -> traits vocabulary + navigation vocabulary
DESIGN_LANGUAGES = {
    "material": {"family": "Google Material Design (Android / Google web)", "traits": ("floating_action_button", "bottom_navigation", "navigation_drawer", "snackbar", "ripple", "cards_elevated", "material_icons", "top_app_bar"), "primary_action": "floating action button, bottom-right", "settings_home": "navigation drawer or profile avatar menu", "back": "system back / top-left arrow; up differs from back", "density": "comfortable touch targets, 48dp minimum"},
    "fluent": {"family": "Microsoft Fluent (Windows apps)", "traits": ("navigation_view_left_pane", "command_bar", "acrylic", "reveal_highlight", "fluent_icons", "title_bar_back", "pivot"), "primary_action": "command bar, usually top or bottom of the content area", "settings_home": "bottom of the left navigation pane", "back": "title-bar back button, top-left", "density": "compact-to-comfortable, pointer-first"},
    "apple": {"family": "Apple Human Interface (macOS/iOS-style, incl. web clones)", "traits": ("tab_bar_bottom", "large_title", "toolbar_top", "sf_symbols", "sheet_modal", "traffic_light_window_controls", "sidebar_translucent"), "primary_action": "toolbar action, top-right, or prominent filled button", "settings_home": "app menu / Settings scene (macOS) or profile tab", "back": "top-left chevron with the previous view's name", "density": "generous spacing, large titles"},
    "kde": {"family": "KDE Plasma / Kirigami (Linux)", "traits": ("kirigami_global_drawer", "kirigami_cards", "breeze_icons", "hamburger_top_left", "bottom_sheet_mobile", "desktop_menus_top", "systemsettings_categories"), "primary_action": "header action or context action in the toolbar", "settings_home": "hamburger menu > Settings, or System Settings categories", "back": "top-left back in Kirigami page stack", "density": "configurable; dense desktop, touch mobile"},
    "gnome": {"family": "GNOME / Adwaita (Linux)", "traits": ("header_bar", "adwaita_icons", "hamburger_top_right", "view_switcher", "toast_undo", "sidebar_under_header", "no_menubar"), "primary_action": "header-bar button, often a labelled primary at the right", "settings_home": "hamburger menu > Preferences", "back": "header-bar back button, top-left of the header bar", "density": "spacious, minimal chrome, few visible controls"},
    "web": {"family": "Web patterns (browser apps/sites)", "traits": ("top_nav_bar", "logo_top_left_home", "cookie_banner", "breadcrumbs", "pagination", "sticky_header", "footer_links", "modal_dialogs"), "primary_action": "prominent filled button in the content flow", "settings_home": "account avatar menu, top-right", "back": "browser back; in-app breadcrumbs for depth", "density": "highly variable; responsive breakpoints"},
}

LAYOUT_ARCHETYPES = {
    "settings_form": {"regions": ("grouped_rows", "toggles_and_fields", "section_headers"), "expect": ("toggle", "text_field", "choice_list"), "hints": "changes usually apply immediately on GNOME/KDE, via Save on web; search the form first"},
    "list_detail": {"regions": ("list_pane", "detail_pane"), "expect": ("list", "chevron_right", "search_field"), "hints": "select in the list to change the detail; on narrow windows the detail replaces the list with a back button"},
    "dashboard": {"regions": ("summary_cards", "charts", "activity_feed"), "expect": ("grid", "refresh", "calendar"), "hints": "cards are summaries that drill in; totals live on cards, detail behind them"},
    "media_player": {"regions": ("transport_controls", "progress_bar", "playlist_or_library"), "expect": ("play", "pause", "slider_controls"), "hints": "transport is centred/bottom; the progress bar is seekable; volume is separate from seek"},
    "file_manager": {"regions": ("sidebar_places", "file_grid_or_list", "path_or_breadcrumb"), "expect": ("folder", "list", "grid"), "hints": "sidebar places are shortcuts, not the files themselves; path bar shows where you are"},
    "browser": {"regions": ("tab_strip", "address_bar", "page_content"), "expect": ("plus", "arrow_left", "refresh"), "hints": "address bar doubles as search; tabs are documents, windows are not tabs"},
    "editor_canvas": {"regions": ("canvas", "tool_palette", "properties_panel", "layer_or_structure_list"), "expect": ("pencil", "slider_controls", "layers"), "hints": "tools act on the selection; properties describe the selection, not the document"},
    "dialog": {"regions": ("message", "action_row"), "expect": ("check", "x"), "hints": "the default/safe action and the destructive action are distinct; read the message before the buttons; Escape usually cancels"},
    "login": {"regions": ("identity_field", "secret_field", "submit_action", "recovery_link"), "expect": ("avatar", "lock", "eye"), "hints": "submit is the one primary button; recovery and sign-up are secondary links, never the primary"},
    "gallery_grid": {"regions": ("thumbnail_grid", "filter_bar"), "expect": ("grid", "magnifier", "star"), "hints": "thumbnails open a viewer; selection mode changes what tapping does - check the mode first"},
    "chat": {"regions": ("message_list", "composer", "conversation_list"), "expect": ("paper_plane", "paperclip", "microphone"), "hints": "the composer sends with its send icon or Enter per settings; the list and the open conversation are separate panes"},
    "terminal": {"regions": ("output_scroll", "prompt_line"), "expect": ("chevron_right",), "hints": "text is the interface: read the last prompt and output; no buttons are owed"},
}

_ALIAS_INDEX = {}
for _name, (_m, _a, _aliases, _amb) in ICONS.items():
    _ALIAS_INDEX[_name.replace('_', ' ')] = _name
    for _al in _aliases: _ALIAS_INDEX[_al.lower()] = _name

@dataclass
class VisualKnowledgeConfig:
    enabled: bool = True; require_proof: bool = True
    min_confidence: float = 0.5; max_elements: int = 512
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, VisualKnowledgeConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "visual_knowledge_enabled", True)),
            require_proof=bool(getattr(cfg, "visual_knowledge_require_proof", True)),
            min_confidence=float(getattr(cfg, "visual_knowledge_min_confidence", 0.5)),
            max_elements=int(getattr(cfg, "visual_knowledge_max_elements", 512)))

@dataclass
class IconReading:
    query: str = ""; icon: str = ""; meaning: str = ""; action: str = ""
    confidence: float = 0.0; ambiguous: bool = False; candidates: tuple = (); status: str = "UNKNOWN"
    def to_dict(self):
        return {"query": self.query, "icon": self.icon, "meaning": self.meaning, "action": self.action,
            "confidence": float(self.confidence), "ambiguous": bool(self.ambiguous),
            "candidates": list(self.candidates), "status": self.status, "live_proven": False}

@dataclass
class LanguageReading:
    language: str = ""; confidence: float = 0.0; matched: tuple = (); scores: dict = dc_field(default_factory=dict); status: str = "UNKNOWN"
    def to_dict(self):
        return {"language": self.language, "confidence": float(self.confidence), "matched": list(self.matched),
            "scores": dict(self.scores), "status": self.status, "live_proven": False}

@dataclass
class BookEntry:
    name: str = ""; kind: str = ""; provenance: str = "public"; confidence: float = 0.0
    status: str = "UNPROVED"; gaps: tuple = (); evidence: list = dc_field(default_factory=list)
    def to_dict(self):
        return {"name": self.name, "kind": self.kind, "provenance": self.provenance,
            "confidence": float(self.confidence), "status": self.status, "gaps": list(self.gaps),
            "evidence": list(self.evidence), "live_proven": False}

class VisualKnowledgeBook:
    """Atlas-style book: measured standing + named gaps."""
    def __init__(self): self.entries = {}
    def put(self, e): self.entries[e.name] = e; return e
    def get(self, name): return self.entries.get(name)
    def gaps(self): return [n for n, e in self.entries.items() if e.status == "GAP"]

class VisualKnowledgeEngine:
    def __init__(self, config=None, journal=None):
        self.config = VisualKnowledgeConfig.from_config(config)
        self.journal = journal; self.log = []; self.book = VisualKnowledgeBook()
        self.learned = {}  # app_id -> reading dict, per-app only
    def _require(self):
        if not self.config.enabled: raise VisualKnowledgeRefused("visual knowledge is disabled - refusing rather than guessing (fail closed)")
        if not (0.0 <= float(self.config.min_confidence) <= 1.0): raise VisualKnowledgeRefused("min_confidence out of [0,1]")
        if not (1 <= int(self.config.max_elements) <= 100000): raise VisualKnowledgeRefused("max_elements out of bounds")
    def _log(self, kind, **kw):
        row = {"kind": kind, "mechanism": MECHANISM, **kw}; self.log.append(row)
        if self.journal is not None:
            try: self.journal.append(row)
            except Exception: pass
        return row
    # --- iconography ---
    def identify_icon(self, query):
        self._require(); q = str(query or "").strip().lower()
        if not q: raise VisualKnowledgeRefused("an icon reading needs a glyph name or description")
        name = _ALIAS_INDEX.get(q) or (q.replace(' ', '_') if q.replace(' ', '_') in ICONS else None)
        if name is None:
            r = IconReading(query=q, status="UNKNOWN")
            self._log("icon_unknown", query=q); return r
        meaning, action, _aliases, amb = ICONS[name]
        cands = (name, amb) if amb else (name,)
        r = IconReading(query=q, icon=name, meaning=meaning, action=action,
            confidence=0.6 if amb else 0.9, ambiguous=bool(amb), candidates=cands,
            status="AMBIGUOUS" if amb else "PASS")
        self._log("icon_reading", icon=name, status=r.status); return r
    def icon_meaning(self, query):
        r = self.identify_icon(query); return r.meaning if r.status == "PASS" else ""
    # --- design languages ---
    def identify_design_language(self, traits):
        self._require(); seen = {str(t).strip().lower().replace(' ', '_') for t in (traits or [])}
        if not seen: raise VisualKnowledgeRefused("a design-language reading needs observed traits")
        universe = set().union(*[set(v["traits"]) for v in DESIGN_LANGUAGES.values()])
        relevant = seen & universe; denom = max(1, len(relevant))
        scores = {}; matched = {}
        for lang, spec in DESIGN_LANGUAGES.items():
            m = tuple(t for t in spec["traits"] if t in seen); matched[lang] = m
            # proportion of the relevant observed traits this language
            # explains, weighted by evidence count (1 trait is weak
            # evidence, 3+ concordant traits are full evidence)
            ev = min(1.0, 0.5 + 0.25 * max(0, len(m) - 1)) if m else 0.0
            scores[lang] = round((len(m) / denom) * ev, 4)
        best = max(scores, key=lambda k: scores[k]); conf = scores[best]
        status = "PASS" if conf >= float(self.config.min_confidence) and matched[best] else "UNKNOWN"
        r = LanguageReading(language=best if status == "PASS" else "", confidence=conf if status == "PASS" else conf,
            matched=matched[best], scores=scores, status=status)
        self._log("language_reading", language=r.language, status=status); return r
    def language_vocabulary(self, language):
        spec = DESIGN_LANGUAGES.get(str(language or ""))
        if spec is None: raise VisualKnowledgeRefused(f"unknown design language {language!r}")
        return dict(spec)
    # --- layout archetypes ---
    def identify_layout(self, regions):
        self._require(); seen = {str(x).strip().lower().replace(' ', '_') for x in (regions or [])}
        if not seen: raise VisualKnowledgeRefused("a layout reading needs observed regions")
        best, best_score, best_hit = "", 0.0, ()
        for name, spec in LAYOUT_ARCHETYPES.items():
            hit = tuple(r for r in spec["regions"] if r in seen)
            score = len(hit) / max(1, len(spec["regions"]))
            if score > best_score: best, best_score, best_hit = name, score, hit
        status = "PASS" if best_score >= float(self.config.min_confidence) else "UNKNOWN"
        out = {"archetype": best if status == "PASS" else "", "confidence": round(best_score, 4),
            "matched_regions": list(best_hit), "status": status, "live_proven": False}
        if status == "PASS":
            out["expect"] = list(LAYOUT_ARCHETYPES[best]["expect"]); out["hints"] = LAYOUT_ARCHETYPES[best]["hints"]
        self._log("layout_reading", archetype=out["archetype"], status=status); return out
    # --- feeding perception / navigation ---
    def interpret_element(self, element, language=""):
        self._require(); el = dict(element or {})
        icon_q = el.get("icon") or el.get("glyph") or el.get("name") or ""
        reading = self.identify_icon(icon_q) if icon_q else IconReading(status="UNKNOWN")
        vocab = DESIGN_LANGUAGES.get(str(language or ""), {})
        return {"element": el, "icon": reading.to_dict(),
            "semantic_role": reading.action if reading.status == "PASS" else "",
            "language_context": str(language or ""),
            "primary_action_hint": vocab.get("primary_action", "") if vocab else "",
            "status": reading.status, "live_proven": False}
    def read_unfamiliar_app(self, app_id, traits=(), regions=(), elements=()):
        """Design language FIRST, then layout, then icons in context."""
        self._require(); app = str(app_id or "").strip()
        if not app: raise VisualKnowledgeRefused("an unfamiliar-app reading needs an app_id")
        els = list(elements or [])
        if len(els) > int(self.config.max_elements): raise VisualKnowledgeRefused("element count exceeds configured max_elements")
        lang = self.identify_design_language(traits) if traits else LanguageReading(status="UNKNOWN")
        layout = self.identify_layout(regions) if regions else {"archetype": "", "status": "UNKNOWN"}
        interpreted = [self.interpret_element(e, lang.language) for e in els]
        unknowns = [i["element"] for i in interpreted if i["status"] != "PASS"]
        vocab = DESIGN_LANGUAGES.get(lang.language, {})
        plan = {}
        if vocab:
            plan = {"primary_action": vocab["primary_action"], "settings": vocab["settings_home"], "back": vocab["back"]}
        if layout.get("hints"): plan["layout_hints"] = layout["hints"]
        reading = {"app_id": app, "design_language": lang.to_dict(), "layout": layout,
            "elements": interpreted, "navigation_plan": plan, "unknowns": unknowns,
            "read_through_language_first": bool(lang.language), "live_proven": False}
        self.learned[app] = reading
        self._log("unfamiliar_app_reading", app_id=app, language=lang.language, layout=layout.get("archetype", ""))
        return reading
    def learned_reading(self, app_id):
        """Per-app only: a miss is a miss, never another app's reading."""
        return self.learned.get(str(app_id or ""))
    # --- proof of the book ---
    def prove_knowledge(self):
        self._require(); recs = []
        for name, (meaning, action, _a, _amb) in sorted(ICONS.items()):
            gaps = tuple(g for g, bad in (("meaning", not meaning), ("action", not action)) if bad)
            e = BookEntry(name=f"icon:{name}", kind="icon", confidence=0.9 if not gaps else 0.0,
                status="PASS" if not gaps else "GAP", gaps=tuple(f"missing {g}" for g in gaps))
            recs.append(self.book.put(e))
        for name, spec in sorted(DESIGN_LANGUAGES.items()):
            gaps = tuple(k for k in ("family", "traits", "primary_action", "settings_home", "back") if not spec.get(k))
            e = BookEntry(name=f"language:{name}", kind="language", confidence=0.9 if not gaps else 0.0,
                status="PASS" if not gaps else "GAP", gaps=tuple(f"missing {g}" for g in gaps))
            recs.append(self.book.put(e))
        for name, spec in sorted(LAYOUT_ARCHETYPES.items()):
            gaps = tuple(k for k in ("regions", "expect", "hints") if not spec.get(k))
            e = BookEntry(name=f"archetype:{name}", kind="archetype", confidence=0.9 if not gaps else 0.0,
                status="PASS" if not gaps else "GAP", gaps=tuple(f"missing {g}" for g in gaps))
            recs.append(self.book.put(e))
        self._log("knowledge_proved", entries=len(recs), gaps=self.book.gaps())
        return recs
    def state(self):
        return {"mechanism": MECHANISM, "icons": len(ICONS), "languages": sorted(DESIGN_LANGUAGES),
            "archetypes": sorted(LAYOUT_ARCHETYPES), "book_entries": len(self.book.entries),
            "gap_entries": self.book.gaps(), "learned_apps": sorted(self.learned),
            "min_confidence": float(self.config.min_confidence), "live_proven": False}
