#!/usr/bin/env -S uv run --quiet --script
# /// script
# dependencies = ["numpy", "trimesh", "scipy", "networkx", "rtree"]
# ///
"""stldev PORT.stl REF.stl [n] : surface deviation, for checking a port against a reference mesh.
Samples each surface and measures the distance from each REF vertex to the PORT surface and back.
Prints percentiles and the worst spots (clustered to a 2 mm grid)."""
import sys, numpy as np, trimesh
def load(p):
    m = trimesh.load(p, process=True); m.merge_vertices(); return m
def samples(m, n=20000):
    pts, _ = trimesh.sample.sample_surface(m, n, seed=1); return pts
def report(tag, src, dst):
    P = samples(src)
    _, d, _ = trimesh.proximity.closest_point(dst, P)
    q = np.percentile(d, [50, 90, 99, 100])
    print(f"{tag}: median {q[0]:.3f}  p90 {q[1]:.3f}  p99 {q[2]:.3f}  max {q[3]:.3f}")
    cells = {}
    for p, e in zip(P, d):
        if e > 0.08: 
            k = tuple(np.round(p / 2).astype(int)); c = cells.setdefault(k, [0, 0, p]); c[0] += 1
            if e > c[1]: c[1] = e; c[2] = p
    for k, (n, e, p) in sorted(cells.items(), key=lambda kv: -kv[1][1])[:int(sys.argv[3]) if len(sys.argv) > 3 else 12]:
        print(f"    {e:.3f} at {np.round(p, 2).tolist()}  ({n} samples)")
port, ref = load(sys.argv[1]), load(sys.argv[2])
print(f"port vol {port.volume:.2f}  ref vol {ref.volume:.2f}")
report("ref -> port", ref, port)
report("port -> ref", port, ref)
