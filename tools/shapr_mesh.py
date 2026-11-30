#!/usr/bin/env -S uv run --quiet --script
# /// script
# dependencies = ["numpy"]
# ///
"""Shapr3D's tessellation cache -> STL. One mesh per connected shell (usually one per body).

usage: shapr_mesh.py CACHE.db OUT_PREFIX [--one]

The Mac app caches the display mesh of every project it has opened in
  ~/Library/Containers/com.shapr3d.shapr/Data/Library/Caches/Tessellation/<projectID>.db
Faces(Positions float32 xyz in metres, IndexBuffer uint32 triangles); no body column, so bodies are
recovered by welding shared vertices and splitting into connected components. Writes
OUT_PREFIX_<n>.stl per shell, largest first (`--one` puts everything in OUT_PREFIX.stl), in mm.
A project opened at several zoom levels may hold several TessellationQuality rows per face; the
finest one is used. Archived faces (old revisions) are skipped.
"""
import sqlite3, struct, sys
import numpy as np

def read_faces(path):
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    best = {}
    for h, q, pos, idx in c.execute("select Hash, TessellationQuality, Positions, IndexBuffer from Faces where IsArchived=0"):
        if h in best and best[h][0] >= q: continue
        best[h] = (q, pos, idx)
    tris = []
    for q, pos, idx in best.values():
        v = np.frombuffer(pos, dtype="<f4").reshape(-1, 3).astype(np.float64) * 1000.0
        f = np.frombuffer(idx, dtype="<u4").reshape(-1, 3)
        tris.append(v[f])
    return np.concatenate(tris) if tris else np.zeros((0, 3, 3))

def shells(tris, tol=1e-3):
    """Union-find over triangles sharing a (quantised) vertex."""
    key = np.round(tris.reshape(-1, 3) / tol).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.reshape(-1, 3)
    parent = np.arange(inv.max() + 1)
    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]; a = parent[a]
        return a
    for a, b, c in inv:
        ra, rb, rc = find(a), find(b), find(c)
        parent[rb] = ra; parent[rc] = ra
    root = np.array([find(a) for a in inv[:, 0]])
    groups = {}
    for i, r in enumerate(root): groups.setdefault(r, []).append(i)
    return sorted((tris[np.array(ix)] for ix in groups.values()), key=lambda t: -len(t))

def write_stl(path, tris):
    n = len(tris)
    e1, e2 = tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    nrm = np.cross(e1, e2); ln = np.linalg.norm(nrm, axis=1); nrm = nrm / np.where(ln == 0, 1, ln)[:, None]
    rec = np.zeros(n, dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"], rec["v"] = nrm, tris
    with open(path, "wb") as f:
        f.write(b"shapr_mesh".ljust(80, b"\0")); f.write(struct.pack("<I", n)); f.write(rec.tobytes())

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) < 2: print(__doc__); sys.exit(1)
    tris = read_faces(args[0])
    if len(tris) == 0:
        print(f"{args[0]}: no faces (empty project or nothing tessellated yet)"); return
    if "--one" in sys.argv:
        write_stl(f"{args[1]}.stl", tris); print(f"{args[1]}.stl  {len(tris)} triangles"); return
    for i, sh in enumerate(shells(tris)):
        lo, hi = sh.reshape(-1, 3).min(0), sh.reshape(-1, 3).max(0)
        write_stl(f"{args[1]}_{i}.stl", sh)
        print(f"{args[1]}_{i}.stl  {len(sh):6d} tris  size {np.round(hi - lo, 2).tolist()}")

if __name__ == "__main__":
    main()
