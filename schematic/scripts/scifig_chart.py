"""Data-driven charts: the table is the source of truth.

The chart spec names columns, never values.  Values are read from the CSV, so a
data correction propagates on re-render, and the legend is generated from the same
column list that is plotted -- the two cannot disagree.
"""
from __future__ import annotations

import hashlib
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.font_manager import FontProperties

from scifig_core import PALETTE, INK, MUTED

matplotlib.rcParams.update({"pdf.fonttype": 42, "ps.fonttype": 42,
                           "svg.fonttype": "none"})


def _read_table(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".csv", ".tsv", ".txt"):
        sep = "\t" if ext == ".tsv" else ","
        for enc in ("utf-8-sig", "gb18030", "latin-1"):
            try:
                return pd.read_csv(path, sep=sep, encoding=enc)
            except Exception:
                continue
    if ext in (".xlsx", ".xls"):
        return pd.read_excel(path)
    raise ValueError(f"unsupported table format: {path}")


def render(chart: dict, out_dir: str, fonts, dpi=600, formats=("svg", "pdf", "png")):
    data_path = chart["data"]
    df = _read_table(data_path)
    xcol = chart.get("x")
    series = chart.get("series") or []
    errors, warnings = [], []
    if xcol and xcol not in df.columns:
        errors.append(f"x column {xcol!r} not in table {list(df.columns)}")
    for s in series:
        if s["column"] not in df.columns:
            errors.append(f"series column {s['column']!r} not in table {list(df.columns)}")
    if not series:
        num = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and c != xcol]
        series = [{"column": c, "label": c} for c in num]
        warnings.append("no series declared; plotted all numeric columns")
    if errors:
        return {"status": "failed", "errors": errors, "artifacts": {}, "mapping": {}}

    labels = [s.get("label") or s["column"] for s in series]
    if len(set(labels)) != len(labels):
        errors.append(f"duplicate series labels would make the legend ambiguous: {labels}")
    colors = [s.get("color") or PALETTE[i % len(PALETTE)] for i, s in enumerate(series)]
    for i, s in enumerate(series):
        s["_color"] = colors[i]
        s["_label"] = labels[i]

    size_pt = float(chart.get("font_pt", 7.2))
    w_mm = float(chart.get("width_mm", 85))
    h_mm = float(chart.get("height_mm", 62))
    fig, ax = plt.subplots(figsize=(w_mm / 25.4, h_mm / 25.4))
    fig.subplots_adjust(left=0.16, right=0.97, top=0.94, bottom=0.17)

    def fp(bold=False):
        from scifig_core import FontBook
        f = fonts.cjk_file if chart.get("cjk", True) else fonts.latin_file
        return FontProperties(fname=f, size=size_pt, weight="bold" if bold else "normal")

    x = df[xcol] if xcol else np.arange(len(df))
    kind = chart.get("chart_type", "bar")
    n = len(series)
    width = 0.8 / max(n, 1)
    for i, s in enumerate(series):
        y = pd.to_numeric(df[s["column"]], errors="coerce")
        kw = dict(color=s["_color"], label=s["_label"], linewidth=0.9,
                  markersize=3.0, markeredgewidth=0.6)
        if kind == "bar":
            pos = np.arange(len(df)) + (i - (n - 1) / 2) * width if n > 1 else np.arange(len(df))
            ax.bar(pos, y, width=width * 0.92, color=s["_color"], edgecolor="black",
                   linewidth=0.45, label=s["_label"], zorder=3)
            ax.set_xticks(np.arange(len(df)))
            ax.set_xticklabels([str(v) for v in df[xcol]] if xcol else list(range(len(df))),
                               fontproperties=fp())
        elif kind == "line":
            ax.plot(x, y, marker="o", **kw)
            if pd.api.types.is_numeric_dtype(x) and len(df) <= 12:
                ax.set_xticks(list(df[xcol]))
                ax.set_xticklabels([f"{v:g}" for v in df[xcol]], fontproperties=fp())
        else:
            ax.plot(x, y, linestyle="none", marker="o", markersize=4,
                    markeredgecolor="black", markeredgewidth=0.4,
                    color=s["_color"], label=s["_label"])
        err_col = (chart.get("error") or {}).get("columns", {}).get(s["column"])
        if err_col and err_col in df.columns:
            ax.errorbar(x if kind != "bar" else
                        (np.arange(len(df)) + (i - (n - 1) / 2) * width if n > 1 else np.arange(len(df))),
                        y, yerr=pd.to_numeric(df[err_col], errors="coerce"),
                        fmt="none", ecolor=INK, elinewidth=0.5, capsize=1.6, capthick=0.5, zorder=4)

    ax.set_xlabel(chart.get("xlabel", xcol or ""), fontproperties=fp())
    ax.set_ylabel(chart.get("ylabel", ""), fontproperties=fp())
    if chart.get("title"):
        ax.set_title(chart["title"], fontproperties=fp(bold=True), pad=4)
    if chart.get("log_y"):
        ax.set_yscale("log")
    for lab in ax.get_xticklabels() + ax.get_yticklabels():
        lab.set_fontproperties(fp())
    ax.tick_params(direction="out", length=2.4, width=0.6, labelsize=size_pt)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_linewidth(0.6)
    ax.grid(axis="y", color="#E6EAED", linewidth=0.4, zorder=0)
    ax.set_axisbelow(True)
    if len(series) > 1 or chart.get("legend", True):
        leg = ax.legend(frameon=False, fontsize=size_pt, handlelength=1.6,
                        loc=chart.get("legend_loc", "best"))
        for t in leg.get_texts():
            t.set_fontproperties(fp())
    fig.canvas.draw()

    base = chart.get("figure_id", "figure")
    os.makedirs(out_dir, exist_ok=True)
    arts = {}
    if "svg" in formats:
        p = os.path.join(out_dir, f"{base}.svg")
        fig.savefig(p, format="svg")
        arts["svg"] = p
    if "pdf" in formats:
        p = os.path.join(out_dir, f"{base}.pdf")
        fig.savefig(p, format="pdf", metadata={"Title": chart.get("title", base)})
        arts["pdf"] = p
    if "png" in formats:
        p = os.path.join(out_dir, f"{base}.png")
        fig.savefig(p, format="png", dpi=dpi, facecolor="white")
        arts["png"] = p
    if "tiff" in formats and "png" in arts:
        from PIL import Image
        p = os.path.join(out_dir, f"{base}.tif")
        Image.open(arts["png"]).convert("RGB").save(p, compression="tiff_lzw", dpi=(dpi, dpi))
        arts["tiff"] = p
    plt.close(fig)

    mapping = {"data": {"path": data_path,
                        "sha256": hashlib.sha256(open(data_path, "rb").read()).hexdigest(),
                        "rows": int(len(df)), "columns": list(df.columns)},
               "x": xcol,
               "series": [{"column": s["column"], "legend_label": s["_label"],
                           "color": s["_color"]} for s in series],
               "legend_entries": labels,
               "units": {"x": chart.get("xlabel", ""), "y": chart.get("ylabel", "")}}
    return {"status": "success" if not errors else "failed", "errors": errors,
            "warnings": warnings, "artifacts": arts, "mapping": mapping,
            "canvas_mm": [w_mm, h_mm]}
