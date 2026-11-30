#!/usr/bin/env -S uv run --quiet --script
# /// script
# dependencies = ["msgpack"]
# ///
"""Read a Shapr3D .shapr file directly: sketches (mm) and the history tree with op parameters.

usage: shapr_dump.py FILE.shapr [sketches|history|names|all] [--json] [--resolve]

A .shapr is a zip holding `.metadata` (JSON) and `workspace` (SQLite).
  SketchControllers : sketch name + plane (center, normal, U direction), metres
  SketchCurves.Data : JSON, metres; type 0 line, 1 arc, 2 circle
  HistoryTreeNodes  : Properties is MessagePack. type 0 root [ordered op ids];
                      type 2 op [ver, ver, name, opName, [param node ids]] (one ver before ~v70);
                      type 4 variable [name, 1, value node id] (a param naming it prints as name = value);
                      type 3 param [[[kind, payload]]] with kind 12 measure [[unit, 1], v]
                      (unit 1 metre, 2 radian), 9 list of refs, 7 name ref, 10 sketch ref,
                      1 bool, 2 enum, 0 none.
  HistoryNames      : NameID -> Type + JSON Data (bodies, faces, edges the ops refer to). Chains of
                      wrappedName / originals / fins lead back to the sketch curves (type 2 curveID) and
                      to the op that made a face (callKey.nodeID); `resolve` prints that per op.
  PersistedCalls    : per op, the frames it ran with (metres): an extrude lists [sketch plane, cap, cap]
                      as (origin, normal, u); two caps either side of the plane = symmetric extrude; a
                      revolve lists its axis frame; a mirror its 4x4 matrix. Printed under each op.
Verified against Shapr3D 26.91 (HistoryVersion 87).
"""
import json, sqlite3, sys, tempfile, zipfile, os, math, io
import msgpack

MM = 1000.0
SCALE_KEYS = {"x", "y", "z", "radius", "length", "width", "height", "majorRadius", "minorRadius"}
CURVE_TYPES = {0: "line", 1: "arc", 2: "circle", 3: "ellipse", 4: "spline"}

def mm(obj):
    """Scale every length-like number from metres to mm, recursively."""
    if isinstance(obj, dict):
        return {k: (round(v * MM, 4) if k in SCALE_KEYS and isinstance(v, (int, float)) else mm(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [mm(v) for v in obj]
    return obj

def open_workspace(path):
    """A .shapr zip, or a bare `workspace` SQLite file out of the app's local cache (no metadata)."""
    if not zipfile.is_zipfile(path):
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True), {}
    tmp = tempfile.mkdtemp(prefix="shapr_")
    with zipfile.ZipFile(path) as z:
        z.extractall(tmp)
    meta = json.load(open(os.path.join(tmp, ".metadata")))
    return sqlite3.connect(os.path.join(tmp, "workspace")), meta

def sketches(c):
    out = []
    for sid, name, hidden, order, cx, cy, cz, nx, ny, nz, ux, uy, uz in c.execute(
            "select SketchID, Name, IsHidden, OrderInList, PlaneCenterX, PlaneCenterY, PlaneCenterZ, "
            "PlaneNormX, PlaneNormY, PlaneNormZ, PlaneUDirX, PlaneUDirY, PlaneUDirZ from SketchControllers order by SketchID"):
        curves = []
        for cid, data in c.execute("select CurveID, Data from SketchCurves where SketchID=? order by CurveID", (sid,)):
            d = json.loads(data)
            d["kind"] = CURVE_TYPES.get(d.get("type"), f"type{d.get('type')}")
            curves.append({"id": cid, **mm(d)})
        out.append({"id": sid, "name": name, "hidden": bool(hidden),
                    "plane": {"center": [cx * MM, cy * MM, cz * MM], "normal": [nx, ny, nz], "u": [ux, uy, uz]},
                    "curves": curves})
    return out

def decode_param(p, names, sketch_names):
    """One parameter node payload -> readable value."""
    def one(kind, payload=None):
        if kind == 12:
            (unit, _), v = payload
            if unit == 2:
                return f"{math.degrees(v):.4g} deg"
            return f"{v * MM:.4g} mm"
        if kind == 10: return f"sketch {payload} ({sketch_names.get(payload, '?')})"
        if kind == 7:  return f"name {payload} ({names.get(payload, '?')})"
        if kind == 9:  return [one(*item[0]) if isinstance(item, list) and item and isinstance(item[0], list) else item for item in payload]
        if kind == 1:  return bool(payload)
        if kind == 2:  return f"enum {payload}"
        if kind == 0:  return None
        return {"kind": kind, "payload": payload}
    try:
        return [one(*entry) for entry in p[0]] if p and p[0] else None
    except Exception:
        return {"raw": p}

def name_table(c):
    names = {}
    for nid, typ, data, ver in c.execute("select NameID, Type, Data, Version from HistoryNames"):
        try:
            d = json.loads(data)
        except Exception:
            d = {}
        short = {k: d[k] for k in ("bodyID", "qualifier", "identifier") if k in d and d[k] is not None}
        names[nid] = f"type {typ} {short}" if short else f"type {typ}"
    return names

def history(c):
    if not c.execute("select 1 from sqlite_master where name='HistoryTreeNodes'").fetchone():
        return [], {}   # mesh-only imports from before the history tree existed
    nodes = {}
    for nid, typ, props in c.execute("select HistoryTreeNodeID, HistoryTreeNodeType, Properties from HistoryTreeNodes"):
        # some 2024 files pad the blob; read the first object only
        nodes[nid] = (typ, msgpack.Unpacker(io.BytesIO(props), raw=False, strict_map_key=False).unpack() if props else None)
    roots = [n for n, (t, _) in nodes.items() if t == 0]
    variables = {p[0]: nodes[p[2]][1] for t, p in nodes.values() if t == 4 and isinstance(p, list) and len(p) > 2 and p[2] in nodes}
    names = name_table(c)
    sketch_names = {sid: nm for sid, nm in c.execute("select SketchID, Name from SketchControllers")}
    ops = []
    fr = frames(c); leaves = name_leaves(c); curves = curve_table(c)
    opname = {oid: p[-3] for oid, (t, p) in nodes.items() if t == 2 and isinstance(p, list) and len(p) >= 4}
    for root in roots:
        order = nodes[root][1]
        order = order[0] if isinstance(order, list) and order and isinstance(order[0], list) else []
        for oid in order:
            typ, p = nodes.get(oid, (None, None))
            if typ != 2 or not isinstance(p, list) or len(p) < 4:
                continue
            resolved = {}
            for pid in p[-1]:
                ptyp, pp = nodes.get(pid, (None, None))
                if ptyp != 3 or not pp or not pp[0]: continue
                for r in refs_in(pp[0]):
                    ls = leaves(r)
                    resolved[r] = {"ops": sorted({opname.get(n, n) for k, n in ls if k == "op"}, key=str),
                                   "planes": [x for k, x in ls if k == "plane"],
                                   "curves": [curves[cid] for k, cid in ls if k == "curve" and cid in curves]}
            # [ver, ver, name, opName, [params]] from HistoryVersion ~70 on; one ver field before that
            name, op_name, param_ids = p[-3], p[-2], p[-1]
            params = []
            for pid in param_ids:
                ptyp, pp = nodes.get(pid, (None, None))
                val = decode_param(pp, names, sketch_names) if ptyp == 3 else pp
                if isinstance(val, list) and len(val) == 1 and isinstance(val[0], str) and val[0] in variables:
                    val = [f"{val[0]} = {first(decode_param(variables[val[0]], names, sketch_names))}"]
                params.append({"id": pid, "value": val})
            ops.append({"id": oid, "name": name, "op": op_name, "params": params, "frames": fr.get(oid, []), "refs": resolved})
    return ops, {k: first(decode_param(v, names, sketch_names)) for k, v in variables.items()}

def first(v):
    return v[0] if isinstance(v, list) and v else v

def curve_table(c):
    """global CurveID -> (sketch name, kind, geometry in mm)"""
    out = {}
    for sid, sname in c.execute("select SketchID, Name from SketchControllers"):
        for cid, data in c.execute("select CurveID, Data from SketchCurves where SketchID=?", (sid,)):
            try:
                d = json.loads(data)
            except Exception:
                continue
            g = mm({k: d[k] for k in ("start", "end", "center", "radius") if k in d})
            for pt in ("start", "end", "center"):
                if pt in g: g[pt] = [g[pt].get("x"), g[pt].get("y")]
            out[cid] = (sname, CURVE_TYPES.get(d.get("type"), f"type{d.get('type')}"), g)
    return out

def name_leaves(c):
    """NameID -> what it ultimately refers to: sketch curves, the op that made it, a principal plane."""
    names = {}
    if c.execute("select 1 from sqlite_master where name='HistoryNames'").fetchone():
        for nid, t, d in c.execute("select NameID, Type, Data from HistoryNames"):
            try:
                names[nid] = (t, json.loads(d) if d else {})
            except Exception:
                names[nid] = (t, {})
    def walk(nid, seen):
        if nid in seen or nid not in names: return []
        seen.add(nid); t, d = names[nid]; out = []
        if "curveID" in d: out.append(("curve", d["curveID"]))
        if "callKey" in d: out.append(("op", d["callKey"]["nodeID"]))
        if "callKeyPrefix" in d: out.append(("op", d["callKeyPrefix"]["nodeID"]))
        if t == 16: out.append(("plane", d.get("kind")))
        for k, v in d.items():
            if k == "wrappedName" and isinstance(v, int): out += walk(v, seen)
            if k in ("fins", "fin"):
                for fin in (v if isinstance(v, list) else [v]):
                    for e in fin.get("originalEdgesWithSense", []): out += walk(e["originalEdgeOrCurve"], seen)
            if k in ("originals", "neighborFaceOriginals0", "neighborFaceOriginals1", "sourceTopologyNames") and isinstance(v, list):
                for x in v:
                    if isinstance(x, int): out += walk(x, seen)
        return out
    return lambda nid: walk(nid, set())

def frames(c):
    """op node id -> the frames PersistedCalls stored for it (mm), or a 4x4 matrix."""
    out = {}
    if not c.execute("select 1 from sqlite_master where name='PersistedCalls'").fetchone(): return out
    for k, d in c.execute("select CallKey, CallData from PersistedCalls"):
        try:
            key = msgpack.unpackb(k, raw=False, strict_map_key=False); data = msgpack.unpackb(d, raw=False, strict_map_key=False)
        except Exception:
            continue
        body = data[2] if isinstance(data, list) and len(data) > 2 else None
        if not (isinstance(body, list) and body and body[0] is True and len(body) > 1): continue
        fr = body[1][1] if isinstance(body[1], list) and len(body[1]) > 1 and isinstance(body[1][1], list) else []
        got = []
        for f in fr:
            if not (isinstance(f, list) and len(f) == 2): continue
            if f[0] == 1 and isinstance(f[1], list) and len(f[1]) == 3:
                o, n, u = f[1]
                got.append({"origin": [round(x * MM, 4) for x in o], "normal": [round(x, 4) for x in n], "u": [round(x, 4) for x in u]})
            elif f[0] == 0:
                got.append({"matrix": f[1]})
        if got and isinstance(key, list) and key: out.setdefault(key[0], []).extend(got)
    return out

def refs_in(payload):
    """every (7, nameID) reference inside a param payload"""
    if isinstance(payload, list):
        if len(payload) == 2 and payload[0] == 7 and isinstance(payload[1], int): return [payload[1]]
        return [r for x in payload for r in refs_in(x)]
    return []

def settings(c):
    """Settings is (Key, Value) in older files and (id, Key, Value) in newer ones."""
    rows = [r[-2:] for r in c.execute("select * from Settings")]
    return {k: v for k, v in rows if k in
            ("HistoryVersion", "Create_Date", "Latest_Date", "SchemaVersion", "Persistence_SaveTimestamp")}

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    as_json = "--json" in sys.argv
    if not args:
        print(__doc__); sys.exit(1)
    c, meta = open_workspace(args[0])
    what = args[1] if len(args) > 1 else "all"
    out = {"file": args[0], "metadata": meta, "settings": settings(c)}
    if what in ("sketches", "all"): out["sketches"] = sketches(c)
    if what in ("history", "all"):  out["history"], out["variables"] = history(c)
    if what == "names":             out["names"] = name_table(c)
    if as_json:
        print(json.dumps(out, indent=1, default=str)); return
    print(f"{args[0]}  {out['settings']}")
    if out.get("variables"): print("variables:", out["variables"])
    for s in out.get("sketches", []):
        pl = s["plane"]
        print(f"\n== {s['name']} (id {s['id']}{', hidden' if s['hidden'] else ''})  centre {pl['center']} normal {pl['normal']} u {pl['u']}")
        for cv in s["curves"]:
            d = {k: v for k, v in cv.items() if k not in ("id", "type", "kind")}
            print(f"   {cv['kind']:7s} {json.dumps(d)}")
    resolve = "--resolve" in sys.argv
    for op in out.get("history", []):
        print(f"\n== {op['name']}  [{op['op']}]  node {op['id']}")
        for p in op["params"]:
            if p["value"] not in (None, [], "enum 0", False):
                print(f"   {p['value']}")
        for f in op["frames"]:
            print("   frame " + (f"origin {f['origin']} normal {f['normal']} u {f['u']}" if "origin" in f else f"matrix {f['matrix']}"))
        if resolve:
            for nid, r in op["refs"].items():
                print(f"   name {nid}: from ops {r['ops']}" + (f" planes {r['planes']}" if r["planes"] else ""))
                for sname, kind, g in r["curves"]:
                    print(f"      {sname}: {kind} {json.dumps(g)}")
    if what == "names":
        for k, v in out["names"].items(): print(k, v)

if __name__ == "__main__":
    main()
