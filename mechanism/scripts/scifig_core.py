"""Core scene model, font resolution and SVG writer for scientific schematics.

Design constraints (see references/design_notes.md):
  * geometry in millimetres, origin top-left; all outputs share one scene so the
    editable SVG and the PDF/PNG exports cannot drift apart;
  * text stays text in SVG/PDF (never outlined), so a label can be edited in place;
  * every drawn element carries its provenance in a data-* attribute.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
from dataclasses import dataclass, field, asdict
from typing import Iterable

MM_PER_PT = 25.4 / 72.0


def strip_marks(text: str) -> str:
    """Remove inline style marks: ~italic~ and ^bold^."""
    return str(text).replace("~", "").replace("^", "")
PT_PER_MM = 72.0 / 25.4

INK = "#1A1A1A"
MUTED = "#5A6472"
HAIR = "#C8CFD6"
PAPER = "#FFFFFF"

# Colour-blind safe categorical palette (Okabe-Ito, grey added for neutral).
PALETTE = ["#0072B2", "#E69F00", "#009E73", "#D55E00",
           "#CC79A7", "#56B4E9", "#8C6D31", "#7F7F7F"]
TINTS = {"#0072B2": "#E3F0F8", "#E69F00": "#FDF1DC", "#009E73": "#E2F3EE",
         "#D55E00": "#FBE8E0", "#CC79A7": "#F7E8F1", "#56B4E9": "#E6F4FB",
         "#8C6D31": "#F0EADD", "#7F7F7F": "#EFEFEF"}


# --------------------------------------------------------------------------- fonts
class FontBook:
    """Resolve a real font file for CJK + Latin, extract it from .ttc if needed."""

    CJK_CANDIDATES = [
        ("Noto Sans CJK SC", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        ("Source Han Sans SC", "/usr/share/fonts/opentype/source-han-sans/SourceHanSansSC-Regular.otf"),
        ("Noto Sans SC", "/usr/share/fonts/truetype/noto/NotoSansSC-Regular.otf"),
        ("WenQuanYi Zen Hei", "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
        ("Droid Sans Fallback", "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"),
        ("AR PL UMing CN", "/usr/share/fonts/truetype/arphic/uming.ttc"),
    ]
    LATIN_CANDIDATES = ["DejaVu Sans", "Liberation Sans", "Arial", "Helvetica"]

    def __init__(self, workdir: str | None = None):
        self.workdir = workdir or tempfile.mkdtemp(prefix="scifig-fonts-")
        os.makedirs(self.workdir, exist_ok=True)
        self.notes: list[str] = []
        self.cjk_file, self.cjk_family = self._resolve_cjk()
        self.latin_file, self.latin_family = self._resolve_latin()
        self._w_cache: dict[tuple, float] = {}
        self._file_cache: dict[tuple, str | None] = {}

    # -- resolution ---------------------------------------------------------
    def _resolve_cjk(self):
        try:  # prefer a face that really covers 中
            if shutil.which("fc-match"):
                out = subprocess.run(["fc-match", "-f", "%{file}", ":lang=zh-cn"],
                                     capture_output=True, text=True, timeout=20).stdout.strip()
                if out and os.path.exists(out):
                    return self._maybe_extract(out)
        except Exception as exc:  # pragma: no cover - environment dependent
            self.notes.append(f"fc-match failed: {exc}")
        for fam, path in self.CJK_CANDIDATES:
            if os.path.exists(path):
                return self._maybe_extract(path)
        self.notes.append("no CJK font found; Chinese labels will not render correctly")
        return None, None

    def _resolve_latin(self):
        try:
            if shutil.which("fc-match"):
                out = subprocess.run(["fc-match", "-f", "%{file}", ":lang=en"],
                                     capture_output=True, text=True, timeout=20).stdout.strip()
                if out and os.path.exists(out):
                    return out, os.path.basename(out).split(".")[0]
        except Exception:
            pass
        return "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVu Sans"

    def _maybe_extract(self, path: str):
        """Return (font_path, family). Extract the SC face out of a .ttc."""
        if not path.lower().endswith(".ttc"):
            return path, self._family_of(path)
        try:
            from fontTools.ttLib import TTCollection
            coll = TTCollection(path, lazy=False)
            chosen = None
            for f in coll.fonts:
                fam = f["name"].getDebugName(1) or ""
                if "SC" in fam and "Mono" not in fam:
                    chosen, cname = f, fam
                    break
            if chosen is None:
                chosen, cname = coll.fonts[0], coll.fonts[0]["name"].getDebugName(1)
            out = os.path.join(self.workdir, re.sub(r"[^A-Za-z0-9]+", "", cname or "cjk") + ".otf")
            chosen.save(out)
            self.notes.append(f"extracted {cname} from {os.path.basename(path)} -> {out}")
            return out, cname
        except Exception as exc:
            self.notes.append(f"ttc extraction failed ({exc}); using {path}")
            return path, self._family_of(path)

    @staticmethod
    def _family_of(path: str) -> str:
        try:
            from fontTools.ttLib import TTFont
            f = TTFont(path, lazy=True)
            return f["name"].getDebugName(1) or os.path.basename(path)
        except Exception:
            return os.path.basename(path).split(".")[0]

    # -- measurement --------------------------------------------------------
    def font_for(self, text: str, bold: bool = False, italic: bool = False):
        if text and any(ord(c) > 0x2E80 for c in text):
            if italic:
                f = self._italic_file(self.cjk_family)
                if f:
                    return f, self.cjk_family
            return self.cjk_file, self.cjk_family
        if italic:
            f = self._italic_file(self.latin_family)
            if f:
                return f, self.latin_family
        return self.latin_file, self.latin_family

    def _italic_file(self, family: str):
        """Italic sibling of the resolved regular face; None when the family has none.

        Matching by file name keeps the italic in the same design as the roman text
        (asking matplotlib for style="italic" happily falls back to another family).
        CJK faces have no italic convention, so Chinese text stays roman.
        """
        key = ("italic", family)
        if key in self._file_cache:
            return self._file_cache[key]
        if family != self.latin_family:
            self._file_cache[key] = None
            return None
        path = None
        reg = self.latin_file
        if reg and os.path.exists(reg):
            d = os.path.dirname(reg)
            base, ext = os.path.splitext(os.path.basename(reg))
            stems = []
            for a, b in (("-Regular", "-Italic"), ("-Regular", "-Oblique"),
                         ("Regular", "Italic"), ("", "-Italic"), ("", "-Oblique")):
                if base.endswith(a):
                    stems.append(base[: len(base) - len(a)] + b if a else base + b)
            for st in dict.fromkeys(stems):
                for e in (ext, ".ttf", ".otf"):
                    q = os.path.join(d, st + e)
                    if os.path.exists(q):
                        path = q
                        break
                if path:
                    break
        self._file_cache[key] = path
        return path

    def text_width_mm(self, text: str, size_pt: float, bold: bool = False) -> float:
        text = strip_marks(text)
        key = (text, round(size_pt, 2), bold)
        if key in self._w_cache:
            return self._w_cache[key]
        if not text:
            return 0.0
        try:
            from matplotlib.textpath import TextPath
            from matplotlib.font_manager import FontProperties
            fpath, _ = self.font_for(text, bold)
            fp = FontProperties(fname=fpath, size=size_pt)
            w = TextPath((0, 0), text, size=size_pt, prop=fp).get_extents().width
        except Exception:
            w = 0.5 * size_pt * len(text)  # conservative fallback
        w_mm = w * MM_PER_PT
        self._w_cache[key] = w_mm
        return w_mm

    def ascent_mm(self, size_pt: float) -> float:
        return 0.80 * size_pt * MM_PER_PT

    def line_height_mm(self, size_pt: float) -> float:
        return 1.32 * size_pt * MM_PER_PT

    # -- wrapping -----------------------------------------------------------
    def wrap(self, text: str, max_w_mm: float, size_pt: float, bold: bool = False) -> list[str]:
        out: list[str] = []
        for para in str(text).split("\n"):
            if not para:
                out.append("")
                continue
            out.extend(self._wrap_one(para, max_w_mm, size_pt, bold))
        return out

    def _wrap_one(self, para, max_w_mm, size_pt, bold):
        if self.text_width_mm(para, size_pt, bold) <= max_w_mm:
            return [para]
        if "~" not in para and "^" not in para:
            return self._wrap_plain(para, max_w_mm, size_pt, bold)
        return self._wrap_marked(para, max_w_mm, size_pt, bold)

    def _wrap_marked(self, para, max_w_mm, size_pt, bold):
        """Wrap text that carries ~italic~ marks, keeping the marks on their tokens."""
        atoms = re.findall(r"[A-Za-z0-9_\-\.\+\u00b0\u03bc%/~^]+|\s+|.", para)
        lines, cur = [], ""
        for a in atoms:
            cand = cur + a
            if cur and self.text_width_mm(cand.strip(), size_pt, bold) > max_w_mm:
                lines.append(cur.rstrip())
                cur = a.lstrip()
            else:
                cur = cand
        if cur.strip():
            lines.append(cur.rstrip())
        return [ln for ln in lines] or [para]

    def _wrap_plain(self, para, max_w_mm, size_pt, bold):
        # split into atoms: CJK glyphs stand alone, Latin words stay whole
        atoms = re.findall(r"[A-Za-z0-9_\-\.\+\u00b0\u03bc%/]+|\s+|.", para)
        lines, cur = [], ""
        for a in atoms:
            cand = cur + a
            if cur and self.text_width_mm(cand.strip(), size_pt, bold) > max_w_mm:
                lines.append(cur.rstrip())
                cur = a.lstrip()
            else:
                cur = cand
        if cur.strip():
            lines.append(cur.rstrip())
        # hard-break any single atom still too wide
        fixed = []
        for ln in lines:
            while self.text_width_mm(ln, size_pt, bold) > max_w_mm and len(ln) > 1:
                cut = len(ln)
                while cut > 1 and self.text_width_mm(ln[:cut], size_pt, bold) > max_w_mm:
                    cut -= 1
                fixed.append(ln[:cut])
                ln = ln[cut:]
            fixed.append(ln)
        return fixed


# --------------------------------------------------------------------------- scene
@dataclass
class Item:
    kind: str
    id: str
    layer: str = "nodes"
    parent: str | None = None
    attrs: dict = field(default_factory=dict)

    def to_json(self):
        return {"kind": self.kind, "id": self.id, "layer": self.layer,
                "parent": self.parent, **self.attrs}


class Canvas:
    def __init__(self, w_mm: float, h_mm: float, title: str = "", desc: str = ""):
        self.w, self.h = float(w_mm), float(h_mm)
        self.title, self.desc = title, desc
        self.items: list[Item] = []
        self.meta: dict = {}
        self._n = 0

    def nid(self, prefix="it"):
        self._n += 1
        return f"{prefix}{self._n:03d}"

    # -- primitives ---------------------------------------------------------
    def rect(self, x, y, w, h, fill="none", stroke=INK, sw=0.5, rx=0.0,
             layer="nodes", parent=None, id=None, meta=None, dash=None, opacity=None):
        it = Item("rect", id or self.nid("r"), layer, parent,
                  {"x": x, "y": y, "w": w, "h": h, "rx": rx, "fill": fill,
                   "stroke": stroke, "sw": sw, "dash": dash, "opacity": opacity,
                   "meta": meta or {}})
        self.items.append(it)
        return it

    def ellipse(self, cx, cy, rx, ry, fill="none", stroke=INK, sw=0.5,
                layer="nodes", parent=None, id=None, meta=None):
        it = Item("ellipse", id or self.nid("e"), layer, parent,
                  {"cx": cx, "cy": cy, "rx": rx, "ry": ry, "fill": fill,
                   "stroke": stroke, "sw": sw, "dash": None, "opacity": None,
                   "meta": meta or {}})
        self.items.append(it)
        return it

    def polygon(self, points, fill="none", stroke=INK, sw=0.4, closed=True,
                layer="nodes", parent=None, id=None, meta=None):
        it = Item("polygon", id or self.nid("p"), layer, parent,
                  {"points": [list(p) for p in points], "closed": closed,
                   "fill": fill, "stroke": stroke, "sw": sw, "dash": None,
                   "opacity": None, "meta": meta or {}})
        self.items.append(it)
        return it

    def path(self, d, points=None, fill="none", stroke=INK, sw=0.4, dash=None,
             layer="edges", parent=None, id=None, meta=None):
        it = Item("path", id or self.nid("d"), layer, parent,
                  {"d": d, "points": points, "fill": fill, "stroke": stroke,
                   "sw": sw, "dash": dash, "opacity": None, "meta": meta or {}})
        self.items.append(it)
        return it

    def text(self, x, y_top, lines, size=7.0, bold=False, color=INK,
             anchor="middle", layer="labels", parent=None, id=None, meta=None,
             width=None):
        """y_top = top of the text block; baselines are computed here once."""
        if isinstance(lines, str):
            lines = [lines]
        lh = size * 1.32 * MM_PER_PT
        asc = 0.80 * size * MM_PER_PT
        baselines = [y_top + asc + i * lh for i in range(len(lines))]
        it = Item("text", id or self.nid("t"), layer, parent,
                  {"x": x, "baselines": baselines, "lines": list(lines),
                   "size": size, "bold": bold, "color": color, "anchor": anchor,
                   "width": width, "height": len(lines) * lh, "meta": meta or {}})
        self.items.append(it)
        return it

    # -- svg ----------------------------------------------------------------
    def to_svg(self) -> str:
        s = PT_PER_MM
        W, H = self.w * s, self.h * s
        head = [
            '<?xml version="1.0" encoding="UTF-8" standalone="no"?>',
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
            f'version="1.1" width="{self.w:.3f}mm" height="{self.h:.3f}mm" '
            f'viewBox="0 0 {W:.3f} {H:.3f}">',
            f"<title>{_esc(self.title)}</title>",
            f"<desc>{_esc(self.desc)}</desc>",
        ]
        meta = json.dumps(self.meta, ensure_ascii=False, indent=1)
        head.append(f"<metadata><scifig:provenance xmlns:scifig=\"https://scifig.local/ns\">"
                    f"{_esc(meta)}</scifig:provenance></metadata>")
        head.append(f'<rect id="canvas-bg" x="0" y="0" width="{W:.3f}" height="{H:.3f}" fill="{PAPER}"/>')

        out = list(head)
        for layer in ("containers", "nodes", "edges", "labels"):
            items = [i for i in self.items if i.layer == layer]
            if not items:
                continue
            out.append(f'<g id="layer-{layer}" inkscape:groupmode="layer" '
                       f'inkscape:label="{layer}" class="layer-{layer}">')
            open_parent = None
            for it in items:
                if it.parent != open_parent:
                    if open_parent:
                        out.append("</g>")
                    if it.parent:
                        out.append(f'<g id="{_esc(it.parent)}" class="grp">')
                    open_parent = it.parent
                out.append(self._item_svg(it, s))
            if open_parent:
                out.append("</g>")
            out.append("</g>")
        out.append("</svg>")
        return "\n".join(out)

    def _item_svg(self, it: Item, s: float) -> str:
        a, m = it.attrs, it.attrs.get("meta") or {}
        data = "".join(
            f' data-{k}="{_esc(str(v))}"' for k, v in
            {"role": m.get("role", it.kind), "ref": m.get("ref", ""),
             "evidence": m.get("evidence", "")}.items() if v not in ("", None))
        if it.kind == "rect":
            dash = f' stroke-dasharray="{a["dash"]}"' if a.get("dash") else ""
            op = f' fill-opacity="{a["opacity"]}"' if a.get("opacity") is not None else ""
            return (f'<rect id="{_esc(it.id)}" x="{a["x"]*s:.3f}" y="{a["y"]*s:.3f}" '
                    f'width="{max(a["w"]*s,0.01):.3f}" height="{max(a["h"]*s,0.01):.3f}" '
                    f'rx="{a["rx"]*s:.3f}" fill="{a["fill"]}" fill-opacity="1" stroke="{a["stroke"]}" '
                    f'stroke-width="{a["sw"]:.3f}"{dash}{op}{data}/>')
        if it.kind == "ellipse":
            return (f'<ellipse id="{_esc(it.id)}" cx="{a["cx"]*s:.3f}" cy="{a["cy"]*s:.3f}" '
                    f'rx="{a["rx"]*s:.3f}" ry="{a["ry"]*s:.3f}" fill="{a["fill"]}" '
                    f'stroke="{a["stroke"]}" stroke-width="{a["sw"]:.3f}"{data}/>')
        if it.kind == "polygon":
            pts = " ".join(f"{p[0]*s:.3f},{p[1]*s:.3f}" for p in a["points"])
            tag = "polygon" if a["closed"] else "polyline"
            return (f'<{tag} id="{_esc(it.id)}" points="{pts}" fill="{a["fill"]}" '
                    f'stroke="{a["stroke"]}" stroke-width="{a["sw"]:.3f}" '
                    f'stroke-linejoin="round"{data}/>')
        if it.kind == "path":
            dash = f' stroke-dasharray="{a["dash"]}"' if a.get("dash") else ""
            return (f'<path id="{_esc(it.id)}" d="{a["d"]}" fill="{a["fill"]}" '
                    f'stroke="{a["stroke"]}" stroke-width="{a["sw"]:.3f}" '
                    f'stroke-linejoin="round" stroke-linecap="butt"{dash}{data}/>')
        if it.kind == "text":
            anchor = {"left": "start", "middle": "middle", "right": "end"}[a["anchor"]]
            weight = ' font-weight="bold"' if a["bold"] else ""
            fam = self._family_for(a["lines"])
            spans = []
            for i, (line, bl) in enumerate(zip(a["lines"], a["baselines"])):
                dy = "" if i == 0 else f' dy="{a["size"]*1.32:.3f}"'
                parts = str(line).split("~")
                wrote = False
                for j, seg in enumerate(parts):
                    if not seg:
                        continue
                    ital = ' font-style="italic"' if j % 2 else ""
                    xa = f' x="{a["x"]*s:.3f}"' if not wrote else ""
                    d_attr = dy if not wrote else ""
                    spans.append(f'<tspan{xa}{d_attr}{ital}>{_esc(seg)}</tspan>')
                    wrote = True
                if not wrote:
                    spans.append(f'<tspan x="{a["x"]*s:.3f}"{dy}></tspan>')
            return (f'<text id="{_esc(it.id)}" x="{a["x"]*s:.3f}" y="{a["baselines"][0]*s:.3f}" '
                    f'font-family="{_esc(fam)}" font-size="{a["size"]:.2f}"{weight} '
                    f'fill="{a["color"]}" text-anchor="{anchor}" xml:space="preserve"{data}>'
                    + "".join(spans) + "</text>")
        return ""

    def _family_for(self, lines):
        joined = "".join(lines)
        if any(ord(c) > 0x2E80 for c in joined):
            return self.meta.get("font_cjk", "Noto Sans CJK SC")
        return self.meta.get("font_latin", "DejaVu Sans")

    def write_svg(self, path: str):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(self.to_svg())

    def bounds(self):
        xs, ys, xe, ye = [], [], [], []
        for it in self.items:
            a = it.attrs
            if it.kind == "rect":
                xs.append(a["x"]); ys.append(a["y"])
                xe.append(a["x"] + a["w"]); ye.append(a["y"] + a["h"])
            elif it.kind == "ellipse":
                xs.append(a["cx"] - a["rx"]); ys.append(a["cy"] - a["ry"])
                xe.append(a["cx"] + a["rx"]); ye.append(a["cy"] + a["ry"])
            elif it.kind in ("path", "polygon") and a.get("points"):
                for p in a["points"]:
                    xs.append(p[0]); ys.append(p[1])
            elif it.kind == "text":
                w = a.get("width") or 10
                xs.append(a["x"] - (w / 2 if a["anchor"] == "middle" else 0))
                xe.append(a["x"] + (w / 2 if a["anchor"] == "middle" else w))
                ys.append(a["baselines"][0] - a["size"] * 0.8 * MM_PER_PT)
                ye.append(a["baselines"][-1] + a["size"] * 0.3 * MM_PER_PT)
        if not xs:
            return (0, 0, self.w, self.h)
        return (min(xs), min(ys), max(xe), max(ye))


def _esc(s: str) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def norm_text(s: str) -> str:
    """Normalise text for quote matching: NFKC, unify dashes/quotes, drop spaces."""
    s = unicodedata.normalize("NFKC", str(s))
    s = s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = s.replace("\u00a0", " ").replace("\ufeff", "")
    s = re.sub(r"[\u2018\u2019\u201c\u201d]", "'", s)
    return re.sub(r"\s+", "", s).lower()


def polyline_d(points: list[list[float]], s: float = PT_PER_MM) -> str:
    if not points:
        return ""
    d = f"M {points[0][0]*s:.3f} {points[0][1]*s:.3f}"
    for p in points[1:]:
        d += f" L {p[0]*s:.3f} {p[1]*s:.3f}"
    return d
