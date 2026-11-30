#!/usr/bin/env python3
"""Pull Shapr3D's local project cache off a Mac and wrap each downloaded project as a named .shapr.

usage: shapr_pull.py [HOST] [OUT]      (default: blackstar  ~/Sync/3D/shapr3d-exports)

The Mac app keeps every project it has downloaded (cloud icon / "Download") as a bare SQLite
`workspace` under
  ~/Library/Containers/com.shapr3d.shapr/Data/Documents/projects/<projectID>/<slotID>/workspace
and the index (title, folder, remoteID, revision) in
  ~/Library/Containers/com.shapr3d.shapr/Data/Library/Application Support/com.shapr3d.shapr/storage/projectStorage.db
A .shapr export is just that workspace zipped with a tiny `.metadata` JSON, so this rsyncs both to
OUT/raw/ and writes OUT/local/<Folder>/<Title>.shapr for every workspace present. Re-run while the
app is still downloading; it is idempotent (zips are rewritten only when the workspace changed).
Projects still offloaded (cloud placeholders) are listed at the end so you know what is missing.
The app's tessellation cache (one <projectID>.db per project OPENED in the app, under Library/Caches/
Tessellation) is pulled too, and shapr_mesh.py turns each into OUT/local/<Folder>/<Title>.ref/<n>.stl,
one per body: the reference meshes a port is compared against. Open a project on the Mac to get its cache.
The 800x600 light thumbnail of each project is copied next to its .shapr as <Title>.png.
"""
import json, os, sqlite3, subprocess, sys, zipfile, re

host = sys.argv[1] if len(sys.argv) > 1 else "blackstar"
out = os.path.expanduser(sys.argv[2] if len(sys.argv) > 2 else "~/Sync/3D/shapr3d-exports")
raw, local = os.path.join(out, "raw"), os.path.join(out, "local")
os.makedirs(raw, exist_ok=True); os.makedirs(local, exist_ok=True)
base = "Library/Containers/com.shapr3d.shapr/Data"
subprocess.run(["rsync", "-a", "--delete", f"{host}:{base}/Documents/projects/", f"{raw}/projects/"], check=True)
subprocess.run(["rsync", "-a", f"{host}:{base}/Library/Caches/Tessellation/", f"{raw}/tessellation/"], check=True)
# Some resource files refuse to open over ssh (macOS says "Operation not permitted" even for the owner),
# and rsync/tar give up part-way. Copy what can be read into a plain temp folder on the Mac first.
res = f"{base}/Library/Application Support/com.shapr3d.shapr/storage/resources"
subprocess.run(["ssh", host, f"mkdir -p /tmp/shapr_thumbs && cd '{res}' && for f in *; do [ -e /tmp/shapr_thumbs/$f ] || cat \"$f\" > /tmp/shapr_thumbs/$f 2>/dev/null || rm -f /tmp/shapr_thumbs/$f; done"], check=True)
subprocess.run(["rsync", "-rt", f"{host}:/tmp/shapr_thumbs/", f"{raw}/thumbs/"], check=True)
# ssh+cat, not rsync/scp: macOS openrsync has no -s, sftp-mode scp mangles the quoted space
with open(f"{raw}/projectStorage.db", "wb") as f:
    subprocess.run(["ssh", host, f"cat '{base}/Library/Application Support/com.shapr3d.shapr/storage/projectStorage.db'"], stdout=f, check=True)

db = sqlite3.connect(f"file:{raw}/projectStorage.db?mode=ro", uri=True)
projects = {pid: (folder or "", title or "", remote, rev, off) for pid, folder, title, remote, rev, off in
            db.execute("select projectID, folderPath, title, remoteID, revisionID, isOffloaded from Projects where isDeleted=0")}
thumbs = {pid: t for pid, t in db.execute("select projectID, thumbnailLight from Projects where thumbnailLight is not null")}
slots = {slot: rev for slot, rev in db.execute("select slotID, revisionID from Slots")}

def safe(s): return re.sub(r'[\\/:*?"<>|]+', "-", s).strip() or "untitled"

written, seen, meshed, byid = [], {}, [], {}
for pid in sorted(os.listdir(f"{raw}/projects")):
    for slot in os.listdir(f"{raw}/projects/{pid}"):
        ws = f"{raw}/projects/{pid}/{slot}/workspace"
        if not os.path.isfile(ws) or os.path.getsize(ws) == 0: continue
        folder, title, remote, rev, _ = projects.get(pid, ("", "", None, None, 1))
        rev = slots.get(slot) or rev or 0
        name = f"{safe(folder) if folder else '_'}/{safe(title)}"
        n = seen.get(name, 0); seen[name] = n + 1
        if n: name += f"-{slot[:8]}"
        byid[pid] = name
        dest = f"{local}/{name}.shapr"
        tsrc = f"{raw}/thumbs/{thumbs.get(pid, '')}"
        if thumbs.get(pid) and os.path.isfile(tsrc) and not os.path.exists(f"{local}/{name}.png"):
            import shutil; os.makedirs(os.path.dirname(dest), exist_ok=True); shutil.copy(tsrc, f"{local}/{name}.png")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if os.path.exists(dest) and os.path.getmtime(dest) >= os.path.getmtime(ws): continue
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(ws, "workspace")
            z.writestr(".metadata", json.dumps({"remoteID": remote, "revisionID": rev, "localChangeCount": 0}))
        written.append(dest)

here = os.path.dirname(os.path.abspath(__file__))
for f in sorted(os.listdir(f"{raw}/tessellation")):
    pid = f[:-3]
    if not f.endswith(".db") or pid not in byid: continue
    src, refdir = f"{raw}/tessellation/{f}", f"{local}/{byid[pid]}.ref"
    stamp = f"{refdir}/.from"
    if os.path.exists(stamp) and os.path.getmtime(stamp) >= os.path.getmtime(src): continue
    os.makedirs(refdir, exist_ok=True)
    for old in os.listdir(refdir):
        if old.endswith(".stl"): os.remove(f"{refdir}/{old}")
    subprocess.run([f"{here}/shapr_mesh.py", src, f"{refdir}/body"], check=True, stdout=subprocess.DEVNULL)
    open(stamp, "w").write(f); meshed.append(refdir)

print(f"{len(seen)} projects downloaded, {len(written)} .shapr written/updated under {local}")
for d in written: print("  +", os.path.relpath(d, local))
print(f"{len(meshed)} reference mesh sets written/updated (.ref/ folders)")
for d in meshed: print("  +", os.path.relpath(d, local), "(" + ", ".join(sorted(x for x in os.listdir(d) if x.endswith('.stl'))) + ")")
missing = [(f, t) for pid, (f, t, _, _, off) in projects.items() if off]
print(f"\n{len(missing)} still offloaded on {host} (download them in the app, then re-run):")
for f, t in sorted(missing): print(f"  {f or '_'}/{t or 'untitled'}")
