"""Chart engine with per-mark provenance and artifact-level value recovery.

Core idea: every drawn mark gets a stable id (`mark-...`) and a record of the
source cell that produced it.  After export, the SVG is parsed back and each
mark's geometry is inverted through the recorded axes transform; the recovered
value must equal the source value.  A figure that cannot be read back this way is
not delivered as `success`.

Geometry is in millimetres (figure size) with matplotlib used only as the renderer.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile

import numpy as np
import pandas as pd

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.colors import Normalize

matplotlib.rcParams.update({"pdf.fonttype": 42, "ps.fonttype": 42,
                            "svg.fonttype": "none"})

INK = "#1A1A1A"
MUTED = "#4D5761"
GRID = "#E3E7EA"
PALETTE = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7",
           "#56B4E9", "#8C6D31", "#7F7F7F"]

STYLES = {
    "default": {"font_pt": 7.5, "title_pt": 8.5, "line_pt": 0.9, "axis_pt": 0.6,
                "tick_pt": 0.6, "tick_len": 2.6, "width_mm": 89, "height_mm": 66,
                "spine_top": False, "spine_right": False, "grid": True},
    "nature": {"font_pt": 7.0, "title_pt": 8.0, "line_pt": 0.75, "axis_pt": 0.5,
               "tick_pt": 0.5, "tick_len": 2.2, "width_mm": 89, "height_mm": 60,
               "spine_top": False, "spine_right": False, "grid": False},
    "cell": {"font_pt": 7.0, "title_pt": 8.0, "line_pt": 0.8, "axis_pt": 0.5,
             "tick_pt": 0.5, "tick_len": 2.0, "width_mm": 85, "height_mm": 60,
             "spine_top": False, "spine_right": False, "grid": False},
    "slides": {"font_pt": 9.0, "title_pt": 11.0, "line_pt": 1.2, "axis_pt": 0.8,
               "tick_pt": 0.8, "tick_len": 3.0, "width_mm": 160, "height_mm": 100,
               "spine_top": False, "spine_right": False, "grid": True},
}


class SpecError(Exception):
    pass


# --------------------------------------------------------------------- fonts
class FontBook:
    CJK = [("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "Noto Sans CJK SC"),
           ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "WenQuanYi Zen Hei"),
           ("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf", "Droid Sans Fallback")]
    LATIN = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
             "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]

    def __init__(self, workdir=None):
        self.workdir = workdir or tempfile.mkdtemp(prefix="chartfonts-")
        os.makedirs(self.workdir, exist_ok=True)
        self.notes = []
        self.cjk_file, self.cjk_family = self._cjk()
        self.latin_file = next((p for p in self.LATIN if os.path.exists(p)),
                               "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")

    def _cjk(self):
        try:
            if shutil.which("fc-match"):
                p = subprocess.run(["fc-match", "-f", "%{file}", ":lang=zh-cn"],
                                   capture_output=True, text=True, timeout=20).stdout.strip()
                if p and os.path.exists(p):
                    return self._extract(p)
        except Exception as exc:
            self.notes.append(f"fc-match failed: {exc}")
        for p, fam in self.CJK:
            if os.path.exists(p):
                return self._extract(p)
        self.notes.append("cjk_font_missing: Chinese labels will not render correctly")
        return self.latin_file, "DejaVu Sans"

    def _extract(self, path):
        if not path.lower().endswith(".ttc"):
            return path, os.path.basename(path).split(".")[0]
        try:
            from fontTools.ttLib import TTCollection
            coll = TTCollection(path, lazy=False)
            pick = next((f for f in coll.fonts
                         if "SC" in (f["name"].getDebugName(1) or "") and
                         "Mono" not in (f["name"].getDebugName(1) or "")), coll.fonts[0])
            fam = pick["name"].getDebugName(1) or "cjk"
            out = os.path.join(self.workdir, re.sub(r"[^A-Za-z0-9]+", "", fam) + ".otf")
            pick.save(out)
            return out, fam
        except Exception as exc:
            self.notes.append(f"ttc extract failed: {exc}")
            return path, os.path.basename(path).split(".")[0]

    def prop(self, text, size, bold=False):
        cjk = any(ord(c) > 0x2E80 for c in str(text))
        f = self.cjk_file if cjk else self.latin_file
        return FontProperties(fname=f, size=size, weight="bold" if bold else "normal")


# ---------------------------------------------------------------------- data
def load_table(path, sheet=None):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".csv", ".tsv", ".txt"):
        sep = "\t" if ext == ".tsv" else ","
        df, used = None, None
        for enc in ("utf-8-sig", "gb18030", "latin-1"):
            try:
                df = pd.read_csv(path, sep=sep, encoding=enc)
                used = enc
                break
            except Exception:
                continue
        if df is None:
            raise SpecError(f"cannot read table {path}")
    elif ext in (".xlsx", ".xls"):
        df = pd.read_excel(path, sheet_name=sheet or 0)
        used = "openpyxl"
    elif ext == ".json":
        df = pd.read_json(path)
        used = "json"
    else:
        raise SpecError(f"unsupported table type {ext}")
    df.columns = [str(c).strip() for c in df.columns]
    info = {"path": path, "sha256": hashlib.sha256(open(path, "rb").read()).hexdigest(),
            "rows": int(len(df)), "columns": list(df.columns),
            "encoding": used,
            "missing_per_column": {c: int(df[c].isna().sum()) for c in df.columns}}
    return df, info


def find_col(df, name):
    if name is None:
        return None
    if name in df.columns:
        return name
    low = {str(c).strip().lower(): c for c in df.columns}
    if str(name).strip().lower() in low:
        return low[str(name).strip().lower()]
    raise SpecError(f"column {name!r} not in table; available: {list(df.columns)}")


UNIT_RE = re.compile(r"[（(\[]\s*([^)）\]]+)\s*[)）\]]\s*$")


def header_unit(col):
    m = UNIT_RE.search(str(col))
    return m.group(1).strip() if m else None


def numeric(df, col):
    s = pd.to_numeric(df[col], errors="coerce")
    bad = int(s.isna().sum() - df[col].isna().sum())
    return s, bad


# --------------------------------------------------------------------- figure
def build(spec, fonts, out_dir):
    c = spec.get("chart") or spec
    style_name = c.get("style") or "default"
    st = dict(STYLES.get(style_name, STYLES["default"]))
    st.update(c.get("style_overrides") or {})
    size = c.get("size_mm") or [st["width_mm"], st["height_mm"]]
    w_mm, h_mm = float(size[0]), float(size[1])

    data_path = _resolve_data(c, spec)
    if data_path is None or not os.path.exists(data_path):
        raise SpecError(f"data file not found: {data_path}")
    df, dinfo = load_table(data_path, (c.get("data") or {}).get("sheet"))

    if c.get("pivot"):                      # long table -> wide matrix
        pv = c["pivot"]
        for k in ("index", "columns", "values"):
            if k not in pv:
                raise SpecError(f"pivot.{k} is required")
        wide = df.pivot_table(index=find_col(df, pv["index"]),
                              columns=find_col(df, pv["columns"]),
                              values=find_col(df, pv["values"]),
                              aggfunc=pv.get("aggfunc", "mean"), sort=False)
        first = list(pd.unique(df[find_col(df, pv["index"])]))
        wide = wide.reindex(first)
        wide = wide.reset_index()
        wide.columns = [str(x) for x in wide.columns]
        df = wide
        dinfo["pivot"] = {"from": dinfo["columns"], "to": list(df.columns),
                          "aggfunc": pv.get("aggfunc", "mean")}
        dinfo["rows"] = int(len(df))
        c = dict(c)
        c["x"] = dict(c.get("x") or {})
        c["x"]["column"] = str(wide.columns[0])
        if not c["x"].get("label"):
            c["x"]["label"] = pv["index"]
        c["y"] = dict(c.get("y") or {})
        c["y"]["columns"] = [x for x in df.columns if x != str(wide.columns[0])]
        c["y"]["labels"] = list(c["y"]["columns"])

    panels = c.get("panels") or [{"label": None, "chart": {}}]
    fig = plt.figure(figsize=(w_mm / 25.4, h_mm / 25.4), dpi=72)
    marks, manifests, issues, datasets = [], [], [], {}
    nrows, ncols = grid_shape(c, len(panels))
    base_df, base_info = df, dinfo
    datasets[data_path] = base_info
    for i, p in enumerate(panels):
        sub = dict(c)
        sub.update(p.get("chart") or {})
        dp = _resolve_data(sub, spec) or data_path
        if dp not in datasets:
            datasets[dp] = load_table(dp, (sub.get("data") or {}).get("sheet"))[1]
        pdf_, pinfo = (df, dinfo) if dp == data_path else load_table(
            dp, (sub.get("data") or {}).get("sheet"))
        if dp == data_path:
            pdf_ = df
        ax = fig.add_axes(_panel_rect(i, nrows, ncols, len(panels), c))
        m, man, iss = draw(ax, pdf_, sub, st, fonts, panel=p.get("label") or "")
        man["data"] = os.path.basename(dp)
        marks += m
        manifests.append(man)
        issues += iss
        if p.get("label"):
            ax.text(-0.16, 1.05, p["label"], transform=ax.transAxes,
                    fontproperties=fonts.prop(p["label"], st["title_pt"], True),
                    ha="left", va="bottom")
    fig.canvas.draw()
    return {"fig": fig, "marks": marks, "manifests": manifests, "issues": issues,
            "data": base_info, "datasets": datasets, "size_mm": [w_mm, h_mm],
            "style": style_name, "df": df}


def _resolve_data(c, spec):
    d = c.get("data")
    if isinstance(d, str):
        p = d
    else:
        p = (d or {}).get("path") or spec.get("data_path")
    if p and not os.path.isabs(p):
        for base in (spec.get("_input_dir"), os.path.dirname(spec.get("_spec_path", "")), "."):
            if base and os.path.exists(os.path.join(base, p)):
                return os.path.join(base, p)
    return p


def grid_shape(c, n):
    g = c.get("grid")
    if g:
        return int(g[0]), int(g[1])
    if n <= 1:
        return 1, 1
    if n <= 2:
        return 1, n
    if n <= 4:
        return 2, 2
    return 2, math.ceil(n / 2)


def _panel_rect(i, nrows, ncols, n, c):
    left, right = 0.14, 0.97
    bottom, top = 0.16, 0.90
    if n > 1:
        left = 0.15 if ncols > 1 else 0.18
    iw = (right - left) / ncols
    ih = (top - bottom) / nrows
    r, col = divmod(i, ncols)
    return [left + col * iw + 0.045, bottom + (nrows - 1 - r) * ih + 0.05,
            iw - 0.075, ih - 0.10]


# ---------------------------------------------------------------------- draw
def draw(ax, df, c, st, fonts, panel=""):
    ctype = (c.get("type") or "bar").lower()
    xcol = find_col(df, (c.get("x") or {}).get("column"))
    ys = c.get("y") or {}
    ycols = [find_col(df, col) for col in (ys.get("columns") or [])]
    if not ycols and xcol:
        ycols = [col for col in df.columns
                 if col != xcol and pd.api.types.is_numeric_dtype(df[col])]
    if not ycols:
        raise SpecError("no numeric y column resolved")
    labels = ys.get("labels") or [str(col) for col in ycols]
    if len(labels) != len(ycols):
        raise SpecError("y.labels length must match y.columns")
    err_map = {find_col(df, k): find_col(df, v)
               for k, v in ((c.get("error") or {}).get("columns") or {}).items()}

    marks, issues = [], []
    if xcol is None:
        x = np.arange(len(df))
        cats = [str(v) for v in df.index]
    else:
        cats = [str(v) for v in df[xcol]]
        order = (c.get("x") or {}).get("order")
        if order:
            idx = [cats.index(o) for o in order if o in cats]
            missing = [o for o in order if o not in cats]
            if missing:
                issues.append(f"x.order entries absent from data: {missing}")
            cats = [cats[i] for i in idx]
            x = np.arange(len(cats))
            df = df.iloc[idx]
        else:
            x = np.arange(len(cats))

    cmap = [s.get("color") or PALETTE[i % len(PALETTE)]
            for i, s in enumerate(c.get("series_colors") or [{}] * len(ycols))]

    if ctype in ("bar", "grouped_bar", "stacked_bar", "column"):
        _bar(ax, df, x, ycols, labels, ctype, err_map, marks, issues, fonts, st, panel, c)
    elif ctype in ("line", "line_plot"):
        _line(ax, df, x, ycols, labels, err_map, marks, issues, fonts, st, panel, c)
    elif ctype in ("scatter", "dot"):
        _scatter(ax, df, x, ycols, labels, marks, issues, fonts, st, panel, c)
    elif ctype == "box":
        _box(ax, df, x, ycols, labels, marks, issues, fonts, st, panel, c)
    elif ctype in ("heatmap", "matrix"):
        _heatmap(ax, df, xcol, ycols, labels, marks, issues, fonts, st, panel, c)
    else:
        raise SpecError(f"unsupported chart type {ctype!r}")

    # axes cosmetics -----------------------------------------------------
    xl = (c.get("x") or {}).get("label") or (xcol or "")
    yl = (c.get("y") or {}).get("label") or (labels[0] if len(labels) == 1 else "")
    unit = (c.get("y") or {}).get("unit") or header_unit(ycols[0])
    if yl and unit and f"({unit})" not in yl and f"（{unit}）" not in yl:
        yl = f"{yl} ({unit})"
    ax.set_xlabel(xl, fontproperties=fonts.prop(xl, st["font_pt"]), color=INK)
    ax.set_ylabel(yl, fontproperties=fonts.prop(yl, st["font_pt"]), color=INK)
    if xcol is not None and ctype not in ("heatmap", "matrix"):
        ax.set_xticks(x)
        rot = float((c.get("x") or {}).get("rotate") or 0)
        ax.set_xticklabels(cats, rotation=rot,
                           ha="right" if rot else "center",
                           fontproperties=fonts.prop("".join(cats), st["font_pt"]))
    for lab in ax.get_yticklabels():
        lab.set_fontproperties(fonts.prop(lab.get_text(), st["font_pt"]))
        lab.set_color(INK)
    for side in ("top", "right"):
        ax.spines[side].set_visible(bool(st.get(f"spine_{side}")))
    for side in ("left", "bottom"):
        ax.spines[side].set_linewidth(st["axis_pt"])
        ax.spines[side].set_color(INK)
    ax.tick_params(direction="out", length=st["tick_len"], width=st["tick_pt"],
                   colors=INK, labelcolor=INK)
    if st.get("grid"):
        ax.grid(axis="y", color=GRID, linewidth=0.4, zorder=0)
        ax.set_axisbelow(True)
    xlim = (c.get("x") or {}).get("lim")
    ylim = (c.get("y") or {}).get("lim")
    if xlim:
        ax.set_xlim(*xlim)
    if ylim:
        ax.set_ylim(*ylim)
    if (c.get("log") or {}).get("y"):
        ax.set_yscale("log")
    if (c.get("log") or {}).get("x"):
        ax.set_xscale("log")
    if c.get("title"):
        ax.set_title(c["title"], fontproperties=fonts.prop(c["title"], st["title_pt"], True),
                     color=INK, pad=5)
    if (len(ycols) > 1 or (c.get("legend") or {}).get("show") is True) and ax.get_legend_handles_labels()[0]:
        leg = ax.legend(frameon=False, prop=fonts.prop("".join(labels), st["font_pt"]),
                        handlelength=1.5, handletextpad=0.6,
                        loc=(c.get("legend") or {}).get("position", "best"),
                        ncol=int((c.get("legend") or {}).get("ncol", 1)))
        if leg is not None:
            leg.set_gid("legend")
            if (c.get("legend") or {}).get("title"):
                leg.set_title((c["legend"]["title"]),
                              prop=fonts.prop(c["legend"]["title"], st["font_pt"], True))
    _significance(ax, c, cats, fonts, st, marks)

    fig = ax.figure
    fig.canvas.draw()
    man = _manifest(ax, c, ycols, labels, cats, unit, panel, fig)
    return marks, man, issues


def is_bar_type(t):
    t = (t or "").lower()
    return t in ("bar", "column", "grouped_bar", "stacked_bar") or "bar" in t


def _mark(mark_id, panel, series, row, column, value, xv, extra=None):
    d = {"mark_id": mark_id, "panel": panel or None, "series": series,
         "row": None if row is None else int(row), "column": column,
         "value": None if value is None or (isinstance(value, float) and math.isnan(value))
         else float(value), "x": None if xv is None else str(xv)}
    if extra:
        d.update(extra)
    return d


def _finite(v):
    try:
        f = float(v)
        return None if math.isnan(f) or math.isinf(f) else f
    except Exception:
        return None


def _bar(ax, df, x, ycols, labels, ctype, err_map, marks, issues, fonts, st, panel, c):
    n = len(ycols)
    width = 0.78 / n if n > 1 else 0.62
    bottom = np.zeros(len(df))
    for i, col in enumerate(ycols):
        vals = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)
        pos = x + (i - (n - 1) / 2) * width if n > 1 else x
        err = None
        if col in err_map and err_map[col]:
            err = pd.to_numeric(df[err_map[col]], errors="coerce").to_numpy(dtype=float)
            (c.get("error") or {}).setdefault("semantics", "sd")
        if ctype == "stacked_bar":
            bottom_pre = bottom.copy()
            bars = ax.bar(pos, np.nan_to_num(vals), width, bottom=bottom,
                          label=labels[i], color=PALETTE[i % len(PALETTE)],
                          edgecolor="#333333", linewidth=0.4, zorder=3)
            bottom = bottom + np.nan_to_num(vals)
        else:
            bars = ax.bar(pos, np.nan_to_num(vals), width, label=labels[i],
                          color=PALETTE[i % len(PALETTE)], edgecolor="#333333",
                          linewidth=0.4, yerr=err, error_kw=dict(elinewidth=0.6,
                          capsize=2.0, capthick=0.6, ecolor="#333333"), zorder=3)
        for j, b in enumerate(bars):
            mid = f"m{panel or 1}_s{i}_p{j}"
            b.set_gid(f"mark-{mid}")
            if _finite(vals[j]) is None:
                issues.append(f"missing value at row {j} column {col!r}: no bar drawn")
                continue
            extra_extra = {"cum": float(bottom_pre[j] + vals[j])} if ctype == "stacked_bar" else {}
            marks.append(_mark(mid, panel, labels[i], df.index[j], col, vals[j],
                               None if c.get("x") is None else df.iloc[j].get(
                                   (c.get("x") or {}).get("column")),
                               dict({"error": _finite(err[j]) if err is not None else None,
                                     "error_semantics": (c.get("error") or {}).get("semantics")},
                                    **extra_extra)))
    if (c.get("x") or {}).get("order") is None and len(df) > 0:
        pass


def _line(ax, df, x, ycols, labels, err_map, marks, issues, fonts, st, panel, c):
    for i, col in enumerate(ycols):
        y = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)
        ax.plot(x, y, color=PALETTE[i % len(PALETTE)], linewidth=st["line_pt"],
                label=labels[i], zorder=3, solid_capstyle="round")
        err = None
        if col in err_map and err_map[col]:
            err = pd.to_numeric(df[err_map[col]], errors="coerce").to_numpy(dtype=float)
            ax.errorbar(x, y, yerr=err, fmt="none", ecolor="#333333",
                        elinewidth=0.6, capsize=2.0, capthick=0.6, zorder=4)
        for j in range(len(df)):
            if _finite(y[j]) is None:
                issues.append(f"missing value row {j} col {col!r}: point not drawn")
                continue
            mid = f"m{panel or 1}_s{i}_p{j}"
            pt, = ax.plot([x[j]], [y[j]], marker="o", linestyle="none", markersize=3.4,
                          color=PALETTE[i % len(PALETTE)], markeredgecolor="white",
                          markeredgewidth=0.4, zorder=5)
            pt.set_gid(f"mark-{mid}")
            marks.append(_mark(mid, panel, labels[i], df.index[j], col, y[j], x[j],
                               {"error": _finite(err[j]) if err is not None else None}))


def _scatter(ax, df, x, ycols, labels, marks, issues, fonts, st, panel, c):
    for i, col in enumerate(ycols):
        y = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)
        ax.plot(x, y, linestyle="none", marker="o", markersize=4.2,
                color=PALETTE[i % len(PALETTE)], markeredgecolor="white",
                markeredgewidth=0.4, label=labels[i], zorder=3)
        for j in range(len(df)):
            if _finite(y[j]) is None:
                issues.append(f"missing value row {j} col {col!r}")
                continue
            mid = f"m{panel or 1}_s{i}_p{j}"
            pt, = ax.plot([x[j]], [y[j]], marker="o", linestyle="none", markersize=4.2,
                          color=PALETTE[i % len(PALETTE)], markeredgecolor="white",
                          markeredgewidth=0.4, zorder=4)
            pt.set_gid(f"mark-{mid}")
            marks.append(_mark(mid, panel, labels[i], df.index[j], col, y[j], x[j]))


def _box(ax, df, x, ycols, labels, marks, issues, fonts, st, panel, c):
    for i, col in enumerate(ycols):
        data = pd.to_numeric(df[col], errors="coerce").dropna().to_numpy()
        bp = ax.boxplot([data], positions=[x[0] if len(x) else 0 + i], widths=0.45,
                        patch_artist=True, showfliers=True,
                        medianprops=dict(color="#333333", linewidth=0.9),
                        boxprops=dict(facecolor="#E9EEF2", edgecolor="#333333",
                                      linewidth=0.5),
                        whiskerprops=dict(color="#333333", linewidth=0.5),
                        capprops=dict(color="#333333", linewidth=0.5),
                        flierprops=dict(marker="o", markersize=2, markerfacecolor="none",
                                        markeredgecolor="#333333"))
        q = np.percentile(data, [25, 50, 75]) if len(data) else [np.nan] * 3
        mid = f"m{panel or 1}_s{i}"
        for j, art in enumerate(bp["boxes"]):
            art.set_gid(f"mark-{mid}")
        marks.append(_mark(mid, panel, labels[i], None, col, q[1], None,
                           {"q1": float(q[0]), "median": float(q[1]), "q3": float(q[2]),
                            "whisker_low": float(np.nanmin(data)) if len(data) else None,
                            "whisker_high": float(np.nanmax(data)) if len(data) else None,
                            "n": int(len(data))}))
        if not len(data):
            issues.append(f"no numeric values in column {col!r}")


def _heatmap(ax, df, xcol, ycols, labels, marks, issues, fonts, st, panel, c):
    mat = df[ycols].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
    vmin = c.get("vmin", np.nanmin(mat))
    vmax = c.get("vmax", np.nanmax(mat))
    cmap = c.get("cmap", "viridis")
    norm = Normalize(vmin=vmin, vmax=vmax)
    cm = plt.get_cmap(cmap)
    rows = df[xcol].astype(str).tolist() if xcol else [str(i) for i in df.index]
    for r in range(mat.shape[0]):
        for cidx in range(mat.shape[1]):
            v = mat[r, cidx]
            mid = f"m{panel or 1}_r{r}_c{cidx}"
            color = cm(norm(v)) if _finite(v) is not None else (1, 1, 1, 1)
            rect = plt.Rectangle((cidx - 0.5, r - 0.5), 1, 1, facecolor=color,
                                 edgecolor="white", linewidth=0.5, zorder=3)
            rect.set_gid(f"mark-{mid}")
            ax.add_patch(rect)
            marks.append(_mark(mid, panel, labels[cidx], df.index[r], ycols[cidx], v,
                               rows[r], {"row_label": rows[r], "col_label": labels[cidx],
                                         "cmap": cmap, "vmin": float(vmin),
                                         "vmax": float(vmax)}))
    ax.set_xlim(-0.5, mat.shape[1] - 0.5)
    ax.set_ylim(mat.shape[0] - 0.5, -0.5)
    if c.get("colorbar", True):
        sm = plt.cm.ScalarMappable(norm=norm, cmap=cm)
        sm.set_array([])
        cb = ax.figure.colorbar(sm, ax=ax, fraction=0.045, pad=0.025)
        cb.outline.set_linewidth(0.5)
        lab = c.get("colorbar_label") or (c.get("y") or {}).get("label") or ""
        if lab:
            cb.set_label(lab, fontproperties=fonts.prop(lab, st["font_pt"]), color=INK)
        for t in cb.ax.get_yticklabels():
            t.set_fontproperties(fonts.prop(t.get_text(), st["font_pt"]))
            t.set_color(INK)
        cb.ax.tick_params(width=0.5, length=2.0, color=INK)
    ax.set_xticks(range(mat.shape[1]))
    ax.set_xticklabels(labels, fontproperties=fonts.prop("".join(labels), st["font_pt"]))
    ax.set_yticks(range(mat.shape[0]))
    ax.set_yticklabels(rows, fontproperties=fonts.prop("".join(rows), st["font_pt"]))
    for lab in ax.get_xticklabels() + ax.get_yticklabels():
        lab.set_color(INK)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(length=0)


def _significance(ax, c, cats, fonts, st, marks):
    for k, s in enumerate(c.get("significance") or []):
        x1, x2 = s.get("x1"), s.get("x2")
        try:
            i1 = cats.index(str(x1)) if not isinstance(x1, (int, float)) else int(x1)
            i2 = cats.index(str(x2)) if not isinstance(x2, (int, float)) else int(x2)
        except ValueError:
            continue
        y = s.get("y")
        if y is None:
            y = ax.get_ylim()[1] * 0.95
        h = (ax.get_ylim()[1] - ax.get_ylim()[0]) * 0.018
        ax.plot([i1, i1, i2, i2], [y - h, y, y, y - h], color=INK, linewidth=0.6,
                clip_on=False, zorder=6)
        ax.text((i1 + i2) / 2, y + h * 0.4, s.get("text", "*"), ha="center", va="bottom",
                fontproperties=fonts.prop(s.get("text", "*"), st["font_pt"]), color=INK)


def _manifest(ax, c, ycols, labels, cats, unit, panel, fig):
    fig.canvas.draw()
    tr = ax.transData.transform
    H = fig.get_size_inches()[1] * 72
    x0 = tr((0, 0))
    x1 = tr((1, 0))
    y1 = tr((0, 1))
    ylim = ax.get_ylim()
    xlim = ax.get_xlim()
    ty = [(float(t.get_position()[1]), t.get_text()) for t in ax.get_yticklabels()
          if t.get_visible() and min(ylim) - 1e-9 <= t.get_position()[1] <= max(ylim) + 1e-9]
    tx = [(float(t.get_position()[0]), t.get_text()) for t in ax.get_xticklabels()
          if t.get_visible() and min(xlim) - 1e-9 <= t.get_position()[0] <= max(xlim) + 1e-9]
    ticks_y = [p for p, _ in ty]
    ticks_ylabels = [t for _, t in ty]
    ticks_x = [p for p, _ in tx]
    return {"panel": panel or None,
            "type": c.get("type"),
            "x_columns": (c.get("x") or {}).get("column"),
            "y_columns": ycols, "series_labels": labels,
            "categories": cats,
            "unit": unit,
            "xlabel": ax.get_xlabel(), "ylabel": ax.get_ylabel(),
            "xlim": [float(v) for v in ax.get_xlim()],
            "ylim": [float(v) for v in ax.get_ylim()],
            "xscale": ax.get_xscale(), "yscale": ax.get_yscale(),
            "yticks": list(zip(ticks_y, ticks_ylabels)),
            "xticks": tx,
            "transform": {"sx": (x1[0] - x0[0]), "ox": x0[0],
                          "sy": (y1[1] - x0[1]), "oy": x0[1], "H": H},
            "error": dict(c.get("error") or {}),
            "legend": [t.get_text() for t in (ax.get_legend().get_texts()
                                              if ax.get_legend() else [])]}


# ------------------------------------------------------------------- export
def export(fig, out_dir, fig_id, formats=("svg", "pdf", "png"), dpi=600, meta=None):
    os.makedirs(out_dir, exist_ok=True)
    arts = {}
    if "svg" in formats:
        p = os.path.join(out_dir, f"{fig_id}.svg")
        fig.savefig(p, format="svg", dpi=72)
        arts["svg"] = p
    if "pdf" in formats:
        p = os.path.join(out_dir, f"{fig_id}.pdf")
        fig.savefig(p, format="pdf", dpi=dpi, metadata=meta or {})
        arts["pdf"] = p
    if "png" in formats:
        p = os.path.join(out_dir, f"{fig_id}.png")
        fig.savefig(p, format="png", dpi=dpi, facecolor="white")
        try:
            from PIL import Image
            im = Image.open(p)
            if im.mode != "RGB":
                im.convert("RGB").save(p, dpi=(dpi, dpi))
        except Exception:
            pass
        arts["png"] = p
    if "tiff" in formats and "png" in arts:
        from PIL import Image
        p = os.path.join(out_dir, f"{fig_id}.tif")
        Image.open(arts["png"]).convert("RGB").save(p, compression="tiff_lzw",
                                                    dpi=(dpi, dpi))
        arts["tiff"] = p
    if "eps" in formats:
        p = os.path.join(out_dir, f"{fig_id}.eps")
        fig.savefig(p, format="eps", dpi=dpi)
        arts["eps"] = p
    return arts


# ------------------------------------------------------- svg value recovery
G_RE = re.compile(r'<g id="mark-([^"]+)">(.*?)</g>', re.S)
PATH_RE = re.compile(r'<path d="([^"]+)"')
CIRCLE_RE = re.compile(r"<circle[^>]*cx=\"([-\d.]+)\"[^>]*cy=\"([-\d.]+)\"")
USE_RE = re.compile(r"<use[^>]*x=\"([-\d.]+)\"[^>]*y=\"([-\d.]+)\"")
RECT_RE = re.compile(r"<rect[^>]*x=\"([-\d.]+)\"[^>]*y=\"([-\d.]+)\"[^>]*"
                     r'width="([-\d.]+)"[^>]*height="([-\d.]+)"[^>]*style="fill: (#[0-9A-Fa-f]{6})')


def _nums(d):
    return [float(v) for v in re.findall(r"-?\d+\.?\d*(?:[eE][-+]?\d+)?", d)]


FILL_RE = re.compile(r"fill:\s*(#[0-9A-Fa-f]{6}|rgb\([^)]*\))")


def _geom(block):
    """Bounding box (in SVG pts, y down) of the first drawable in a mark group."""
    fill = None
    fm = FILL_RE.search(block)
    if fm:
        fill = fm.group(1)
    m = PATH_RE.search(block)
    if m:
        v = _nums(m.group(1))
        xs, ys = v[0::2], v[1::2]
        if xs and ys:
            return {"xb": min(xs), "xe": max(xs), "yb": min(ys), "ye": max(ys),
                    "cx": (min(xs) + max(xs)) / 2, "cy": (min(ys) + max(ys)) / 2,
                    "fill": fill}
    m = CIRCLE_RE.search(block)
    if m:
        cx, cy = float(m.group(1)), float(m.group(2))
        return {"xb": cx, "xe": cx, "yb": cy, "ye": cy, "cx": cx, "cy": cy}
    m = USE_RE.search(block)
    if m:
        cx, cy = float(m.group(1)), float(m.group(2))
        return {"xb": cx, "xe": cx, "yb": cy, "ye": cy, "cx": cx, "cy": cy}
    m = RECT_RE.search(block)
    if m:
        x, y, w, h = (float(m.group(i)) for i in range(1, 5))
        return {"xb": x, "xe": x + w, "yb": y, "ye": y + h, "cx": x + w / 2,
                "cy": y + h / 2, "fill": m.group(5)}
    return None


def recover(svg_path, marks, manifests):
    """Read the exported SVG back and invert each mark to a data value."""
    svg = open(svg_path, encoding="utf-8").read()
    blocks = {m.group(1): m.group(2) for m in G_RE.finditer(svg)}
    rows = []
    by_panel = {}
    for man in manifests:
        by_panel[man.get("panel") or ""] = man
    for mk in marks:
        mid = mk["mark_id"]
        block = blocks.get(mid)
        man = by_panel.get(mk.get("panel") or "", {})
        rec = {"mark_id": mid, "series": mk["series"], "row": mk["row"],
               "column": mk["column"], "source_value": mk["value"]}
        if block is None:
            rec.update({"status": "not_exported", "recovered": None})
            rows.append(rec)
            continue
        g = _geom(block)
        if g is None:
            rec.update({"status": "unparsed_geometry", "recovered": None})
            rows.append(rec)
            continue
        tr = man.get("transform") or {}
        val = None
        try:
            if mk.get("row_label") is not None:      # heatmap cell
                val = _heatmap_value(g, mk, man)
            elif is_bar_type(man.get("type")):
                v = mk.get("cum") if mk.get("cum") is not None else mk["value"]
                edge = g["yb"] if (v is None or v >= 0) else g["ye"]
                val = _inv_y(tr, edge, man.get("yscale"))
            else:                                     # points / lines
                val = _inv_y(tr, g["cy"], man.get("yscale"))
        except Exception as exc:
            rec.update({"status": f"recover_failed: {exc}", "recovered": None})
            rows.append(rec)
            continue
        if val is None:
            rec.update({"status": "unrecovered", "recovered": None})
            rows.append(rec)
            continue
        ylim = man.get("ylim") or [None, None]
        outside = False
        if mk.get("row_label") is None:
            outside = (ylim[0] is not None and val < ylim[0] - 1e-9) or \
                      (ylim[1] is not None and val > ylim[1] + 1e-9)
        tol = 0.01 if mk.get("row_label") is not None else 2e-3
        err = None if mk["value"] in (None, 0) else abs(val - mk["value"]) / abs(mk["value"])
        rec.update({"recovered": round(val, 6), "rel_error": None if err is None else round(err, 6),
                    "status": "outside_axis" if outside else
                    ("match" if (err is not None and err <= tol) or
                     (err is None and abs(val - mk["value"]) < 1e-6) else "mismatch"),
                    "bbox": {k: round(g[k], 2) for k in ("xb", "xe", "yb", "ye")},
                    "panel": mk.get("panel")})
        rows.append(rec)
    matched = sum(1 for r in rows if r["status"] == "match")
    return {"svg": os.path.basename(svg_path), "marks_total": len(rows),
            "marks_matched": matched,
            "max_rel_error": max([r.get("rel_error") or 0 for r in rows], default=0),
            "rows": rows}


def _inv_y(tr, y_svg, scale):
    """Invert SVG y to a data value; supports linear and log y axes."""
    v = (tr["H"] - y_svg - tr["oy"]) / tr["sy"]
    if (scale or "linear") == "log":
        v = 10 ** v
    return v


def _heatmap_value(g, mk, man):
    fill = g.get("fill")
    if not fill:
        return None
    import matplotlib.colors as mcolors
    rgb = mcolors.to_rgb(fill)
    cm = plt.get_cmap(mk.get("cmap", "viridis"))
    vmin, vmax = mk.get("vmin", 0), mk.get("vmax", 1)
    xs = np.linspace(0, 1, 2048)
    cols = cm(xs)[:, :3]
    d = ((cols - np.array(rgb)) ** 2).sum(1)
    return float(vmin + xs[int(np.argmin(d))] * (vmax - vmin))
