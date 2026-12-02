"""Read an external .pptx template and build slides that really inherit from it.

The other modules in this skill generate their own master.  Template adaptation is
the opposite problem: the master, layouts and theme belong to somebody else and
must survive untouched.  So this module

* parses the template: slide size, theme fonts and colours, every layout with its
  placeholders and their geometry;
* copies the template's parts byte for byte into the output package;
* writes only new slide parts, each pointing at one of the template's layouts and
  wiring its title/body into the placeholders that layout actually declares;
* falls back to a text box when a layout has no body placeholder, and records it.

That makes inheritance checkable: the hashes of the template parts in the output
must equal the hashes in the input.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
import zipfile
from xml.etree import ElementTree as ET

import scifig_pptx as P

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
Pn = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"

EMU_CM = 360000


def _emu_attr(el, name, default=0):
    try:
        return int(el.get(name) or default)
    except (TypeError, ValueError):
        return default


def _xfrm(ph):
    """Placeholder geometry: shape xfrm, else inherit from the layout/master later."""
    x = ph.find(f"{Pn}spPr/{A}xfrm")
    if x is None:
        x = ph.find(f".//{A}xfrm")
    if x is None:
        return None
    off = x.find(f"{A}off")
    ext = x.find(f"{A}ext")
    if off is None or ext is None:
        return None
    return {"x": _emu_attr(off, "x"), "y": _emu_attr(off, "y"),
            "cx": _emu_attr(ext, "cx"), "cy": _emu_attr(ext, "cy")}


def read_template(path):
    """Return the structure of a .pptx/.potx template."""
    z = zipfile.ZipFile(path)
    names = z.namelist()

    pres = ET.fromstring(z.read("ppt/presentation.xml"))
    sz = pres.find(f"{Pn}sldSz")
    info = {
        "path": path,
        "slide_size": {"cx": _emu_attr(sz, "cx", 12192000), "cy": _emu_attr(sz, "cy", 6858000)},
        "layouts": [], "theme": {"fonts": {}, "colors": {}},
        "master": None, "parts": [n for n in names if n.startswith("ppt/")],
    }

    # theme fonts / colours
    themes = sorted(n for n in names if re.fullmatch(r"ppt/theme/theme\d+\.xml", n))
    if themes:
        t = ET.fromstring(z.read(themes[0]))
        for tag, key in (("majorFont", "major"), ("minorFont", "minor")):
            el = t.find(f".//{A}fontScheme/{A}{tag}")
            if el is not None:
                lat = el.find(f"{A}latin")
                ea = el.find(f"{A}ea")
                info["theme"]["fonts"][key] = {
                    "latin": lat.get("typeface") if lat is not None else "",
                    "ea": ea.get("typeface") if ea is not None else ""}
        scheme = t.find(f".//{A}clrScheme")
        if scheme is not None:
            for ch in scheme:
                c = ch.find(f"{A}srgbClr")
                if c is not None:
                    info["theme"]["colors"][ch.tag.replace(A, "")] = c.get("val")
        info["theme_path"] = themes[0]

    masters = sorted(n for n in names if re.fullmatch(r"ppt/slideMasters/slideMaster\d+\.xml", n))
    info["master"] = masters[0] if masters else None

    # layouts, in master order when possible
    lay_names = sorted(n for n in names if re.fullmatch(r"ppt/slideLayouts/slideLayout\d+\.xml", n))
    order = []
    if info["master"]:
        m = ET.fromstring(z.read(info["master"]))
        rels = f"ppt/slideMasters/_rels/{os.path.basename(info['master'])}.rels"
        rmap = {}
        if rels in names:
            for rel in ET.fromstring(z.read(rels)):
                rmap[rel.get("Id")] = os.path.normpath(
                    os.path.join("ppt/slideMasters", rel.get("Target"))).replace("\\", "/")
        for lid in m.iter(f"{Pn}sldLayoutId"):
            tgt = rmap.get(lid.get(f"{R}id"))
            if tgt in lay_names:
                order.append(tgt)
    for n in lay_names:
        if n not in order:
            order.append(n)

    for n in order:
        root = ET.fromstring(z.read(n))
        cSld = root.find(f"{Pn}cSld")
        name = (cSld.get("name") if cSld is not None else "") or os.path.basename(n)
        phs = []
        for sp in root.iter(f"{Pn}sp"):
            ph = sp.find(f".//{Pn}ph")
            if ph is None:
                continue
            phs.append({"type": ph.get("type") or "body", "idx": ph.get("idx") or "0",
                        "geom": _xfrm(sp)})
        info["layouts"].append({"part": n, "type": root.get("type") or "",
                                "name": name, "placeholders": phs})
    return info


def pick_layout(tpl, need="content"):
    """Choose the template layout that actually carries the placeholders we need."""
    want = {"title": ("ctrTitle", "title"), "content": ("title", "body")}[need]
    for lay in tpl["layouts"]:
        types = {p["type"] for p in lay["placeholders"]}
        if want[0] in types and (need == "title" or ({"body", "obj"} & types)):
            return lay
    for lay in tpl["layouts"]:
        if want[0] in {p["type"] for p in lay["placeholders"]}:
            return lay
    return tpl["layouts"][0] if tpl["layouts"] else None


def layout_body_ph(lay):
    for p in lay.get("placeholders") or []:
        if p["type"] in ("body", "obj"):
            return p
    return None


def placeholder_geom(lay, kind):
    """Geometry the slide should use: the layout's own placeholder box."""
    for p in lay.get("placeholders") or []:
        if kind == "title" and p["type"] in ("title", "ctrTitle"):
            return p.get("geom")
        if kind == "body" and p["type"] in ("body", "obj"):
            return p.get("geom")
    return None


def template_hashes(path):
    z = zipfile.ZipFile(path)
    out = {}
    for n in z.namelist():
        if re.match(r"ppt/(theme|slideMasters|slideLayouts)/", n):
            out[n] = hashlib.sha256(z.read(n)).hexdigest()[:16]
    return out


def build_on_template(template_path, slides, out_pptx, notes=True):
    """Write a deck whose slides inherit from the template's own parts.

    slides: [{"shapes": [...], "notes": str, "layout_part": "ppt/slideLayouts/slideX.xml"}]
    """
    tpl = read_template(template_path)
    tmp = tempfile.mkdtemp(prefix="tpl_")
    try:
        with zipfile.ZipFile(template_path) as z:
            z.extractall(tmp)
        # drop the template's own slides: the deck gets ours, the template keeps its
        # master/layouts/theme untouched
        for n in list(os.listdir(os.path.join(tmp, "ppt"))):
            if n in ("slides", "notesSlides", "notesMasters"):
                shutil.rmtree(os.path.join(tmp, "ppt", n), ignore_errors=True)
        media_dir = os.path.join(tmp, "ppt", "media")
        os.makedirs(media_dir, exist_ok=True)

        n = len(slides)
        ct_path = os.path.join(tmp, "[Content_Types].xml")
        ct = open(ct_path, encoding="utf-8").read()
        ct = re.sub(r'<Override PartName="/ppt/(slides|notesSlides)/[^"]+"[^/]*/>', "", ct)
        add = []
        for i in range(n):
            add.append(f'<Override PartName="/ppt/slides/slide{i+1}.xml" '
                       f'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>')
            if notes:
                add.append(f'<Override PartName="/ppt/notesSlides/notesSlide{i+1}.xml" '
                           f'ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>')
        if notes and "notesMaster" not in ct:
            add.append('<Override PartName="/ppt/notesMasters/notesMaster1.xml" '
                       'ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"/>')
        ct = ct.replace("</Types>", "\n".join(add) + "\n</Types>")
        open(ct_path, "w", encoding="utf-8").write(ct)

        # presentation.xml: keep sldSz and the master list, replace the slide list
        pres_path = os.path.join(tmp, "ppt", "presentation.xml")
        pres = open(pres_path, encoding="utf-8").read()
        sld_ids = "".join(f'<p:sldId id="{256 + i}" r:id="rId{100 + i}"/>' for i in range(n))
        if "<p:sldIdLst>" in pres:
            pres = re.sub(r"<p:sldIdLst>.*?</p:sldIdLst>",
                          f"<p:sldIdLst>{sld_ids}</p:sldIdLst>", pres, flags=re.S)
        elif "<p:sldMasterIdLst>" in pres:
            pres = pres.replace("</p:sldMasterIdLst>",
                                f"</p:sldMasterIdLst><p:sldIdLst>{sld_ids}</p:sldIdLst>")
        if notes and "notesMasterIdLst" not in pres:
            nid = '<p:notesMasterIdLst><p:notesMasterId r:id="rId900"/></p:notesMasterIdLst>'
            pres = pres.replace("<p:sldIdLst>", nid + "<p:sldIdLst>", 1)
        open(pres_path, "w", encoding="utf-8").write(pres)

        prels_path = os.path.join(tmp, "ppt", "_rels", "presentation.xml.rels")
        prels = open(prels_path, encoding="utf-8").read() if os.path.exists(prels_path) else (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"></Relationships>')
        extra = []
        for i in range(n):
            extra.append(f'<Relationship Id="rId{100 + i}" Type="http://schemas.openxmlformats.org/'
                         f'officeDocument/2006/relationships/slide" Target="slides/slide{i+1}.xml"/>')
        if notes:
            extra.append('<Relationship Id="rId900" Type="http://schemas.openxmlformats.org/'
                         'officeDocument/2006/relationships/notesMaster" '
                         'Target="notesMasters/notesMaster1.xml"/>')
            for i in range(n):
                extra.append(f'<Relationship Id="rId{200 + i}" Type="http://schemas.openxmlformats.org/'
                             f'officeDocument/2006/relationships/notesSlide" '
                             f'Target="notesSlides/notesSlide{i+1}.xml"/>')
        prels = prels.replace("</Relationships>", "".join(extra) + "</Relationships>")
        os.makedirs(os.path.dirname(prels_path), exist_ok=True)
        open(prels_path, "w", encoding="utf-8").write(prels)

        os.makedirs(os.path.join(tmp, "ppt", "slides", "_rels"), exist_ok=True)
        used_media = []
        for i, s in enumerate(slides, start=1):
            media = s.get("media") or []
            lay_target = "../slideLayouts/" + os.path.basename(s["layout_part"])
            pairs = [("rId1", "slideLayout", lay_target)]
            for j, (mp, _rid) in enumerate(media):
                base = f"tplimg{i}_{j}{os.path.splitext(mp)[1] or '.png'}"
                shutil.copyfile(mp, os.path.join(media_dir, base))
                used_media.append(base)
                pairs.append((f"rId{2 + j}", "image", f"../media/{base}"))
            sl_path = os.path.join(tmp, "ppt", "slides", f"slide{i}.xml")
            open(sl_path, "w", encoding="utf-8").write(P.slide_xml(s["shapes"]))
            rel = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
            for rid, typ, tgt in pairs:
                rel.append(f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/'
                           f'officeDocument/2006/relationships/{typ}" Target="{tgt}"/>')
            rel.append("</Relationships>")
            open(os.path.join(tmp, "ppt", "slides", "_rels", f"slide{i}.xml.rels"), "w",
                 encoding="utf-8").write("".join(rel))

            if notes:
                nd = os.path.join(tmp, "ppt", "notesSlides")
                os.makedirs(os.path.join(nd, "_rels"), exist_ok=True)
                open(os.path.join(nd, f"notesSlide{i}.xml"), "w", encoding="utf-8").write(
                    P.notes_xml(s.get("notes", "")))
                open(os.path.join(nd, "_rels", f"notesSlide{i}.xml.rels"), "w", encoding="utf-8").write(
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/'
                    '2006/relationships/notesMaster" Target="../notesMasters/notesMaster1.xml"/>'
                    f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/'
                    f'2006/relationships/slide" Target="../slides/slide{i}.xml"/>'
                    "</Relationships>")
        if notes:
            nm = os.path.join(tmp, "ppt", "notesMasters")
            os.makedirs(os.path.join(nm, "_rels"), exist_ok=True)
            open(os.path.join(nm, "notesMaster1.xml"), "w", encoding="utf-8").write(
                P.notes_master_xml())
            themes = [n for n in os.listdir(os.path.join(tmp, "ppt", "theme"))] \
                if os.path.isdir(os.path.join(tmp, "ppt", "theme")) else []
            tgt = f"../theme/{themes[0]}" if themes else "../theme/theme1.xml"
            open(os.path.join(nm, "_rels", "notesMaster1.xml.rels"), "w", encoding="utf-8").write(
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                f'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/'
                f'2006/relationships/theme" Target="{tgt}"/></Relationships>')

        if os.path.exists(out_pptx):
            os.remove(out_pptx)
        with zipfile.ZipFile(out_pptx, "w", zipfile.ZIP_DEFLATED) as z:
            for root, _, files in os.walk(tmp):
                for f in files:
                    full = os.path.join(root, f)
                    z.write(full, os.path.relpath(full, tmp))
        return out_pptx, used_media
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
