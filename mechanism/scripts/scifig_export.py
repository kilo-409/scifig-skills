"""Vector/raster export of a Scene through matplotlib, from the same geometry as
the SVG.  Using one geometry source keeps the editable SVG and the PDF/PNG from
drifting apart, which is the usual failure of 'export PNG, then redraw by hand'.
"""
from __future__ import annotations

import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyBboxPatch, Ellipse, Polygon, PathPatch
from matplotlib.path import Path

from scifig_core import Canvas, FontBook, MM_PER_PT

matplotlib.rcParams.update({
    "pdf.fonttype": 42,          # embed TrueType/CFF, keep text selectable
    "ps.fonttype": 42,
    "svg.fonttype": "none",      # text stays text if matplotlib writes SVG
    "pdf.compression": 6,
})


def split_marks(line: str):
    """'~TP53~ protein' -> [('TP53', True), (' protein', False)]"""
    parts = str(line).split("~")
    out = [(seg, i % 2 == 1) for i, seg in enumerate(parts) if seg]
    return out or [(str(line).replace("~", ""), False)]


def _path_from_points(points, s=1.0):
    verts = [(p[0] * s, p[1] * s) for p in points]
    codes = [Path.MOVETO] + [Path.LINETO] * (len(verts) - 1)
    return Path(verts, codes)


def draw_scene(cv: Canvas, fonts: FontBook, ax):
    ax.set_xlim(0, cv.w)
    ax.set_ylim(cv.h, 0)
    ax.set_axis_off()
    ax.set_position([0, 0, 1, 1])
    order = {"containers": 0, "nodes": 1, "edges": 2, "labels": 3}
    items = sorted(cv.items, key=lambda it: (order.get(it.layer, 2)))
    for it in items:
        a = it.attrs
        if it.kind == "rect":
            rx = a.get("rx") or 0
            style = "round,pad=0,rounding_size=%.3f" % rx if rx else "square,pad=0"
            p = FancyBboxPatch((a["x"], a["y"]), max(a["w"], 0.01), max(a["h"], 0.01),
                               boxstyle=style, linewidth=a["sw"],
                               edgecolor=a["stroke"], facecolor=a["fill"],
                               mutation_aspect=1)
            if a.get("dash"):
                p.set_linestyle((0, tuple(float(x) for x in a["dash"].split(","))))
            ax.add_patch(p)
        elif it.kind == "ellipse":
            ax.add_patch(Ellipse((a["cx"], a["cy"]), a["rx"] * 2, a["ry"] * 2,
                                 linewidth=a["sw"], edgecolor=a["stroke"],
                                 facecolor=a["fill"]))
        elif it.kind == "polygon":
            ax.add_patch(Polygon(a["points"], closed=a["closed"], linewidth=a["sw"],
                                 edgecolor=a["stroke"], facecolor=a["fill"],
                                 joinstyle="round"))
        elif it.kind == "path":
            patch = PathPatch(_path_from_points(a["points"] or []), fill=False,
                              linewidth=a["sw"], edgecolor=a["stroke"],
                              capstyle="butt", joinstyle="round")
            if a.get("dash"):
                patch.set_linestyle((0, tuple(float(x) for x in a["dash"].split(","))))
            ax.add_patch(patch)
        elif it.kind == "text":
            for line, bl in zip(a["lines"], a["baselines"]):
                if not line:
                    continue
                segs = split_marks(line)
                if len(segs) == 1:
                    txt, ital = segs[0]
                    fp = FontProperties(fname=fonts.font_for(txt, italic=ital)[0],
                                        size=a["size"],
                                        weight="bold" if a["bold"] else "normal")
                    ha = {"left": "left", "middle": "center", "right": "right"}[a["anchor"]]
                    ax.text(a["x"], bl, txt, fontproperties=fp, color=a["color"],
                            ha=ha, va="baseline", zorder=5)
                    continue
                total = sum(fonts.text_width_mm(t, a["size"], a["bold"]) for t, _ in segs)
                x0 = a["x"]
                if a["anchor"] == "middle":
                    x0 -= total / 2
                elif a["anchor"] == "right":
                    x0 -= total
                for txt, ital in segs:
                    fp = FontProperties(fname=fonts.font_for(txt, italic=ital)[0],
                                        size=a["size"],
                                        weight="bold" if a["bold"] else "normal")
                    ax.text(x0, bl, txt, fontproperties=fp, color=a["color"],
                            ha="left", va="baseline", zorder=5)
                    x0 += fonts.text_width_mm(txt, a["size"], a["bold"])


def export(cv: Canvas, fonts: FontBook, pdf_path: str | None, png_path: str | None,
           dpi: int = 600, eps_path: str | None = None,
           tiff_path: str | None = None, metadata: dict | None = None):
    out = {}
    fig = plt.figure(figsize=(cv.w / 25.4, cv.h / 25.4), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    draw_scene(cv, fonts, ax)
    meta = {"Title": cv.title or "scifig", "Creator": "scifig"}
    meta.update({k: str(v) for k, v in (metadata or {}).items()})
    if pdf_path:
        os.makedirs(os.path.dirname(pdf_path) or ".", exist_ok=True)
        fig.savefig(pdf_path, format="pdf", dpi=dpi, metadata=meta)
        out["pdf"] = pdf_path
    if png_path:
        os.makedirs(os.path.dirname(png_path) or ".", exist_ok=True)
        fig.savefig(png_path, format="png", dpi=dpi, facecolor="white")
        try:  # journals expect RGB, not RGBA
            from PIL import Image
            im = Image.open(png_path)
            if im.mode != "RGB":
                im.convert("RGB").save(png_path, dpi=(dpi, dpi))
        except Exception:
            pass
        out["png"] = png_path
    if eps_path:
        fig.savefig(eps_path, format="eps", dpi=dpi)
        out["eps"] = eps_path
    plt.close(fig)
    if tiff_path and png_path:
        from PIL import Image
        im = Image.open(png_path).convert("RGB")
        im.save(tiff_path, format="TIFF", compression="tiff_lzw", dpi=(dpi, dpi))
        out["tiff"] = tiff_path
    return out
