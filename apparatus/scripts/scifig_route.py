"""Apparatus and technical-route layer.

Two图的语法 handled here:

* **apparatus** — units with declared ports, pipes between ports, a medium per
  pipe (liquid / gas / light / signal / heat / data).  The checks are the ones
  that catch the documented failure mode "管路按常识补齐": a pipe to a port that
  does not exist, two pipes into one single-use port, a unit nobody connects,
  a pipe whose evidence sentence does not name both of its ends.
* **technical route** — numbered stages carrying goal / method / input / output,
  with dependencies that must point backwards and whose inputs must already be
  produced upstream.

Both normalise into the generic entity/relation model so the existing layout,
evidence gate and exporters keep working unchanged.
"""
from __future__ import annotations

MEDIA = {
    "liquid":  {"label": "液体", "color": "#0072B2", "dash": None,   "sw": 1.0},
    "gas":     {"label": "气体", "color": "#56B4E9", "dash": "2,1.2", "sw": 1.0},
    "solid":   {"label": "固体", "color": "#8C6D31", "dash": "4,1.4", "sw": 1.0},
    "light":   {"label": "光路", "color": "#E69F00", "dash": "1.4,1", "sw": 0.9},
    "beam":    {"label": "光束", "color": "#E69F00", "dash": "1.4,1", "sw": 0.9},
    "signal":  {"label": "信号", "color": "#009E73", "dash": "3,1,1,1", "sw": 0.8},
    "heat":    {"label": "热流", "color": "#D55E00", "dash": "1,1", "sw": 1.0},
    "data":    {"label": "数据", "color": "#7F7F7F", "dash": "1,1.2", "sw": 0.7},
    "vacuum":  {"label": "真空", "color": "#CC79A7", "dash": "2,1", "sw": 1.0},
}

MEDIA_ALIASES = {"fluid": "liquid", "solution": "liquid", "water": "liquid",
                 "air": "gas", "nitrogen": "gas", "argon": "gas",
                 "laser": "beam", "optic": "beam", "optical": "beam",
                 "electric": "signal", "electrical": "signal", "wire": "signal",
                 "control": "signal", "ethernet": "data", "digital": "data"}


def canon_medium(m):
    m = str(m or "liquid").strip().lower().replace(" ", "_")
    return MEDIA_ALIASES.get(m, m if m in MEDIA else "liquid")


# --------------------------------------------------------------- apparatus
def _port_key(comp, port):
    return f"{comp}:{port}" if port else comp


def normalize_apparatus(spec):
    """components/connections -> entities/relations, preserving provenance."""
    comps = spec.get("components") or []
    conns = spec.get("connections") or []
    ents, rels = [], []
    for c in comps:
        e = {"id": c.get("id"), "label": c.get("label") or c.get("name") or c.get("id"),
             "type": c.get("type") or "unit", "evidence": c.get("evidence", {}),
             "pos": c.get("pos"), "shape": c.get("shape", "rect")}
        for k in ("ports", "icon", "font_pt", "width_mm", "height_mm", "note"):
            if k in c:
                e[k] = c[k]
        if c.get("step") is not None:
            e["step"] = c["step"]
        ents.append(e)
    for k in conns:
        m = canon_medium(k.get("medium"))
        fu, fp = _split_endpoint(k.get("from"))
        tu, tp = _split_endpoint(k.get("to"))
        r = {"id": k.get("id"), "from": fu, "to": tu,
             "type": m, "label": k.get("label", ""), "evidence": k.get("evidence", {}),
             "from_port": k.get("from_port") or fp,
             "to_port": k.get("to_port") or tp,
             "medium": m}
        rels.append(r)
    if ents:
        spec["entities"] = ents
    if rels:
        spec["relations"] = rels
    return spec


def _split_endpoint(end):
    """'U1:P1' -> ('U1','P1'); 'U1' -> ('U1', None)."""
    s = str(end or "")
    if ":" in s:
        a, b = s.split(":", 1)
        return a.strip(), b.strip()
    if "." in s and s.rsplit(".", 1)[0].isalnum():
        a, b = s.rsplit(".", 1)
        return a.strip(), b.strip()
    return s.strip(), None


def apparatus_checks(spec):
    items = []
    comps = {c.get("id"): c for c in spec.get("components") or []}
    conns = spec.get("connections") or spec.get("relations") or []
    if not comps:
        return items

    used_from, used_to = {}, {}
    partial = []
    problems = {"unknown_unit": [], "unknown_port": [], "double_booked": [],
                "self_loop": [], "quote_missing_end": []}
    for k in conns:
        fu, fp = _split_endpoint(k.get("from"))
        tu, tp = _split_endpoint(k.get("to"))
        if fu not in comps or tu not in comps:
            problems["unknown_unit"].append(k.get("id"))
            continue
        if fu == tu:
            problems["self_loop"].append(k.get("id"))
        for unit, port, table in ((fu, fp, used_from), (tu, tp, used_to)):
            if port is None:
                continue
            declared = [str(p.get("id") if isinstance(p, dict) else p)
                        for p in (comps[unit].get("ports") or [])]
            if declared and port not in declared:
                problems["unknown_port"].append(f"{k.get('id')}:{unit}.{port}")
            multi = any(isinstance(p, dict) and str(p.get("id")) == port and p.get("multi")
                        for p in (comps[unit].get("ports") or []))
            if canon_medium(k.get("medium")) not in ("liquid", "gas", "solid"):
                multi = True   # a beam or a signal does not consume a fluid port
            key = (unit, port)
            table[key] = table.get(key, 0) + 1
            if table[key] > 1 and not multi:
                problems["double_booked"].append(f"{unit}.{port}")
        ev = (k.get("evidence") or {}).get("quote", "")
        if ev:
            def named(unit):
                lab = str(comps[unit].get("label") or unit)
                cands = {lab, lab.split("(")[0].strip(), lab.split("（")[0].strip()}
                cands |= {t for t in lab.replace("_", " ").split() if len(t) >= 2}
                core = "".join(ch for ch in lab if "\u4e00" <= ch <= "\u9fff")
                if len(core) >= 3:
                    n = 3
                    cands |= {core[i:i + n] for i in range(len(core) - n + 1)}
                return any(c and c in ev for c in cands)

            nf, nt = named(fu), named(tu)
            if not nf and not nt:
                problems["quote_missing_end"].append(k.get("id"))
            elif not (nf and nt):
                partial.append(k.get("id"))

    def add(name, key, text, sev="fail"):
        ids = problems[key]
        items.append({"check": name, "status": "pass" if not ids else sev,
                      "detail": text if not ids else f"{text}: {sorted(set(ids))[:6]}",
                      "severity": sev})

    add("apparatus.connection_endpoints", "unknown_unit",
        "every pipe connects two units that exist")
    add("apparatus.port_declared", "unknown_port",
        "every pipe lands on a port the unit declares")
    add("apparatus.port_single_use", "double_booked",
        "no single-use port receives two pipes")
    add("apparatus.no_self_loop", "self_loop", "no unit pipes into itself")
    add("apparatus.pipe_traceable", "quote_missing_end",
        "each pipe's evidence sentence names at least one of its ends")
    items.append({"check": "apparatus.pipe_naming",
                  "status": "pass" if not partial else "warn",
                  "detail": ("每条管路的证据句都同时点到了两端"
                             if not partial else
                             f"pipe(s) {sorted(set(partial))[:6]} 的证据句只点到一端，"
                             f"另一端靠推断，建议补引文"),
                  "severity": "warn"})

    # connectivity: a unit no pipe touches is either a source/sink or a mistake
    touched = set()
    for k in conns:
        touched.add(_split_endpoint(k.get("from"))[0])
        touched.add(_split_endpoint(k.get("to"))[0])
    isolated = sorted(set(comps) - touched)
    items.append({"check": "apparatus.connectivity",
                  "status": "pass" if not isolated else "warn",
                  "detail": ("every unit takes part in the flow" if not isolated else
                             f"unit(s) {isolated} are not connected to anything; confirm they "
                             f"are standalone instruments or add the missing pipe"),
                  "severity": "warn"})

    # medium styles must stay distinguishable
    seen, dup = {}, []
    for k in conns:
        m = canon_medium(k.get("medium"))
        sig = (MEDIA[m]["color"], MEDIA[m]["dash"], MEDIA[m]["sw"])
        if sig in seen and seen[sig] != m:
            dup.append(f"{seen[sig]}/{m}")
        seen[sig] = m
    items.append({"check": "apparatus.medium_distinct",
                  "status": "pass" if not dup else "fail",
                  "detail": (f"{len(seen)} medium style(s), all distinguishable"
                             if not dup else
                             f"media sharing one line style: {sorted(set(dup))}"),
                  "severity": "fail"})

    # step numbering
    items += step_checks(spec)
    return items


def step_checks(spec):
    steps = []
    for c in spec.get("components") or []:
        if c.get("step") is not None:
            steps.append((c.get("step"), c.get("id")))
    for e in spec.get("entities") or []:
        if e.get("step") is not None and not any(s[1] == e.get("id") for s in steps):
            steps.append((e.get("step"), e.get("id")))
    if not steps:
        return []
    nums = [s[0] for s in steps]
    items = []
    ok_seq = nums == list(range(1, len(nums) + 1))
    items.append({"check": "steps.contiguous",
                  "status": "pass" if ok_seq else "fail",
                  "detail": (f"steps numbered 1..{len(nums)} without gaps"
                             if ok_seq else
                             f"step numbers {sorted(nums)} are not a contiguous 1..n sequence"),
                  "severity": "fail"})
    dup = {n for n in nums if nums.count(n) > 1}
    items.append({"check": "steps.unique",
                  "status": "pass" if not dup else "fail",
                  "detail": "每个步骤号唯一" if not dup else f"重复的步骤号: {sorted(dup)}",
                  "severity": "fail"})
    return items


# ------------------------------------------------------------------- route
def normalize_route(spec):
    """stages -> stage cards (entities) + dependencies (relations)."""
    stages = spec.get("stages") or []
    if not stages:
        return spec
    lines_of = {}
    ents = []
    for i, st in enumerate(stages):
        lines = []
        if st.get("goal"):
            lines.append(f"目标：{st['goal']}")
        if st.get("method"):
            lines.append(f"方法：{st['method']}")
        if st.get("input"):
            lines.append("输入：" + "、".join(st["input"]))
        if st.get("output"):
            lines.append("产出：" + "、".join(st["output"]))
        if st.get("milestone"):
            lines.append(f"里程碑：{st['milestone']}")
        sid = st.get("id") or f"S{i+1}"
        title = st.get("label") or st.get("name") or sid
        lines_of[sid] = [title] + lines
        ents.append({"id": sid, "label": title,
                     "type": "stage", "lines": [title] + lines,
                     "evidence": st.get("evidence", {}), "pos": st.get("pos"),
                     "width_mm": st.get("width_mm"), "height_mm": st.get("height_mm")})
    rels = []
    for i, st in enumerate(stages):
        sid = st.get("id") or f"S{i+1}"
        for j, dep in enumerate(st.get("depends_on") or []):
            rels.append({"id": f"{sid}-D{j+1}", "from": dep, "to": sid, "type": "sequence",
                         "label": st.get("dep_label", ""),
                         "evidence": st.get("evidence", {})})
    spec["entities"] = ents
    if rels:
        spec["relations"] = rels
    return spec


def route_checks(spec):
    stages = spec.get("stages") or []
    if not stages:
        return []
    items = []
    ids = [st.get("id") or f"S{i+1}" for i, st in enumerate(stages)]
    idx = {sid: i for i, sid in enumerate(ids)}
    missing = [sid for sid, st in zip(ids, stages)
               if not st.get("goal") or not st.get("output")]
    items.append({"check": "route.stage_complete",
                  "status": "pass" if not missing else "warn",
                  "detail": ("每个阶段都写了目标与产出" if not missing else
                             f"阶段 {missing} 缺目标或产出，读者无法判断阶段完成条件"),
                  "severity": "warn"})
    bad_dep = [f"{st.get('id')}->{d}" for st in stages
               for d in (st.get("depends_on") or [])
               if d not in idx or idx[d] >= idx[st.get("id") or "S" + str(stages.index(st) + 1)]]
    items.append({"check": "route.dependency_order",
                  "status": "pass" if not bad_dep else "fail",
                  "detail": ("依赖全部指向前序阶段" if not bad_dep else
                             f"依赖指向自身或后序阶段: {bad_dep}"),
                  "severity": "fail"})
    produced, external = {}, set()
    for i, st in enumerate(stages):
        for x in st.get("output") or []:
            produced.setdefault(str(x), i)
        for x in st.get("input") or []:
            if str(x) not in produced:
                external.add(str(x))
    early = []
    for i, st in enumerate(stages):
        for x in st.get("input") or []:
            j = produced.get(str(x))
            if j is not None and j >= i:
                early.append(f"{st.get('id')} 需要 {x}，但它由 {ids[j]} 产出")
    items.append({"check": "route.input_available",
                  "status": "pass" if not early else "fail",
                  "detail": ("每个阶段的输入要么来自外部，要么由上序阶段产出"
                             if not early else "；".join(early[:4])),
                  "severity": "fail"})
    cyc = _cycle(ids, stages)
    items.append({"check": "route.acyclic",
                  "status": "pass" if not cyc else "fail",
                  "detail": "阶段依赖无环" if not cyc else f"依赖成环: {cyc}",
                  "severity": "fail"})
    return items


def _cycle(ids, stages):
    graph = {}
    for i, st in enumerate(stages):
        sid = st.get("id") or f"S{i+1}"
        graph[sid] = list(st.get("depends_on") or [])
    colour, found = {}, []

    def dfs(u, stack):
        colour[u] = 1
        for v in graph.get(u, []):
            if colour.get(v) == 1:
                found.append("->".join(stack + [u, v]))
            elif colour.get(v) is None and v in graph:
                dfs(v, stack + [u])
        colour[u] = 2

    for u in graph:
        if colour.get(u) is None:
            dfs(u, [])
    return found


def dispatch(spec):
    """Normalise whichever vocabulary the spec uses."""
    if spec.get("components") or spec.get("connections"):
        return normalize_apparatus(spec)
    if spec.get("stages"):
        return normalize_route(spec)
    return spec


def all_checks(spec):
    items = []
    if spec.get("components") or spec.get("connections"):
        items += apparatus_checks(spec)
    if spec.get("stages"):
        items += route_checks(spec)
    return items
