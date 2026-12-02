"""Case ingestion: materials -> machine-readable brief with locatable text.

Nothing here interprets the science.  It only makes the evidence quotable, so that
every label drawn later can point back to a page and a passage instead of to the
model's memory.  When a PDF has no text layer the extractor says so; it never
invents text.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess

TEXT_EXT = {".md", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml", ".tex", ".bib"}
IMG_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp"}
DATA_EXT = {".csv", ".tsv", ".xlsx", ".xls"}


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def pdf_pages(path: str):
    """Per-page text via pdftotext.  Returns (pages, method, note)."""
    if not shutil.which("pdftotext"):
        return [], "unavailable", "pdftotext not installed; PDF text could not be extracted"
    try:
        n = subprocess.run(["pdfinfo", path], capture_output=True, text=True, timeout=60)
        m = re.search(r"Pages:\s+(\d+)", n.stdout or "")
        npages = int(m.group(1)) if m else None
    except Exception:
        npages = None
    pages, method, note = [], "pdftotext", ""
    if npages is None:
        out = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True,
                             text=True, timeout=120)
        pages = [{"n": 1, "text": out.stdout}]
        if not out.stdout.strip():
            note = "no text layer extracted (scanned PDF?)"
        return pages, method, note
    for i in range(1, npages + 1):
        out = subprocess.run(["pdftotext", "-layout", "-f", str(i), "-l", str(i), path, "-"],
                             capture_output=True, text=True, timeout=120)
        pages.append({"n": i, "text": out.stdout})
    if sum(len(p["text"].strip()) for p in pages) < 40 * npages:
        note = "very little text extracted; PDF may be image-only (OCR would be needed)"
    return pages, method, note


SKIP_NAMES = {"case.json", "task.md", "spec.json", "figure_spec.json",
              "result.json", "checks.json", "validation.json", "scene.json",
              "sources.json", "evidence.csv", "numbers.csv", "source_text.md",
              "change_log.json", "chart_spec.json"}


def ingest(input_dir: str, case_path: str | None = None, task_path: str | None = None,
           exclude_dirs=()):
    """Collect materials.  Never re-ingest our own output: a figure that quotes a
    number from its own previous render would validate trivially."""
    sources, files = [], []
    excl = {os.path.abspath(d) for d in exclude_dirs if d}
    for root, dirs, names in os.walk(input_dir):
        dirs[:] = [d for d in dirs if os.path.abspath(os.path.join(root, d)) not in excl
                   and d not in ("out", "output", "__pycache__", ".git", "figures",
                                 "checks", "evidence")]
        for nm in sorted(names):
            p = os.path.join(root, nm)
            if os.path.abspath(root) in excl or nm in SKIP_NAMES:
                continue
            if os.path.getsize(p) > 40 * 1024 * 1024:
                continue
            rel = os.path.relpath(p, input_dir)
            files.append(rel)
    for rel in files:
        p = os.path.join(input_dir, rel)
        ext = os.path.splitext(rel)[1].lower()
        if ext == ".pdf":
            pages, method, note = pdf_pages(p)
            sources.append({"path": rel, "kind": "pdf", "sha256": sha256(p),
                            "method": method, "note": note,
                            "pages": pages})
        elif ext in TEXT_EXT:
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    txt = fh.read()
            except Exception as exc:
                txt = ""
                note = f"unreadable: {exc}"
            sources.append({"path": rel, "kind": "text", "sha256": sha256(p),
                            "method": "utf-8", "note": "", "pages": [{"n": 1, "text": txt}]})
        elif ext in IMG_EXT:
            sources.append({"path": rel, "kind": "image", "sha256": sha256(p),
                            "method": "none", "note": "image material: visual reference only",
                            "pages": []})

    case = {}
    if case_path and os.path.exists(case_path):
        try:
            with open(case_path, encoding="utf-8") as fh:
                case = json.load(fh)
        except Exception as exc:
            case = {"_error": f"case.json unreadable: {exc}"}
    task = ""
    if task_path and os.path.exists(task_path):
        with open(task_path, encoding="utf-8", errors="replace") as fh:
            task = fh.read()

    brief = {
        "case_id": case.get("case_id") or case.get("id") or _guess_id(case_path, input_dir),
        "task_md": task,
        "input_files": files,
        "sources": [{k: v for k, v in s.items() if k != "pages"} for s in sources],
        "source_index": {s["path"]: s for s in sources},
        "output_contract": case.get("output_contract") or case.get("outputs") or {},
        "constraints": detect_constraints(task + "\n" + json.dumps(case, ensure_ascii=False)),
        "case_raw": case,
        "notes": [],
    }
    for s in sources:
        if s.get("note"):
            brief["notes"].append(f"{s['path']}: {s['note']}")
    return brief


def _guess_id(case_path, input_dir):
    if case_path:
        try:
            with open(case_path, encoding="utf-8") as fh:
                d = json.load(fh)
            for k in ("case_id", "id", "name", "title"):
                if isinstance(d.get(k), str):
                    return d[k]
        except Exception:
            pass
    return os.path.basename(os.path.dirname(os.path.abspath(input_dir))) or "case"


def detect_constraints(text: str) -> dict:
    """Pull figure-level requirements out of the task statement."""
    c = {}

    def grab(pat, key, cast=str):
        m = re.search(pat, text, re.I)
        if m:
            try:
                c[key] = cast(m.group(1))
            except Exception:
                c[key] = m.group(1)

    grab(r"(\d{2,4})\s*dpi", "dpi", int)
    grab(r"(\d{2,3}(?:\.\d)?)\s*mm\s*(?:wide|宽|width)", "width_mm", float)
    grab(r"(?:width|宽)[^\d]{0,8}(\d{2,3}(?:\.\d)?)\s*mm", "width_mm", float)
    grab(r"figure\s*0*(\d+)", "figure_number", int)
    grab(r"图\s*0*(\d+)", "figure_number", int)
    fmts = [f.lower() for f in re.findall(r"\b(SVG|PDF|EPS|TIFF|TIF|PNG)\b", text, re.I)]
    if fmts:
        c["formats"] = sorted(set("tif" if f == "tif" else f for f in fmts))
    m = re.search(r"single[- ]column|单栏", text, re.I)
    if m:
        c["column"] = "single"
    m = re.search(r"double[- ]column|双栏|通栏", text, re.I)
    if m:
        c["column"] = "double"
    return c


def corpus_text(brief: dict, path: str | None = None) -> str:
    """All extracted text, optionally for one source."""
    out = []
    for s in brief["source_index"].values():
        if path and s["path"] != path:
            continue
        for pg in s.get("pages", []):
            out.append(pg["text"])
    return "\n".join(out)


def page_text(brief: dict, path: str, page: int | None):
    s = brief["source_index"].get(path)
    if not s:
        for k, v in brief["source_index"].items():
            if os.path.basename(k) == os.path.basename(path):
                s = v
                break
    if not s:
        return None
    pages = s.get("pages", [])
    if not pages:
        return None
    if page is None:
        return "\n".join(p["text"] for p in pages)
    for p in pages:
        if p["n"] == page:
            return p["text"]
    return None


def write_source_dump(brief: dict, path: str):
    """Human/agent-readable dump with page markers for precise quoting."""
    with open(path, "w", encoding="utf-8") as fh:
        for s in brief["source_index"].values():
            fh.write(f"\n===== {s['path']} ({s['kind']}, sha256:{s['sha256'][:12]}) =====\n")
            for pg in s.get("pages", []):
                fh.write(f"\n----- {s['path']}#p{pg['n']} -----\n{pg['text']}\n")
