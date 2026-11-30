# Lessons

Things the tools and prints taught us that are not obvious from the code. Dated so you can tell what was checked against which build. Add to this file when a session learns something general; project-specific notes belong in that model's `CLAUDE.md`.

## OpenSCAD

- **Partial-angle `rotate_extrude` renders as one chord** (2026-09, nightly 2026.09.06, Manifold). `rotate_extrude(angle = 6.9, $fn = 720)` produced a single straight segment regardless of `$fn/$fa/$fs` (the inner edge sagged 0.09 mm at r 46). Harmless while buried in a wall; a phantom collision the moment a notch exposed it. Sweep the profile yourself (`arc_sweep()` in `armenscad/shape.scad`: hull of rotated copies) or clip the result to the intended radius. The collision checker found it; keep it in the loop.
- **Touching faces break watertightness.** A union of two solids whose faces merely touch can come out non-watertight from Manifold; sink one 0.1-0.2 mm into the other. Crossed V-grooves of equal depth (a knurl) do the same; cut the second set at 0.8 x depth.
- **`for` inside `intersection()`** unions its iterations into one child; use `intersection_for` to clip by several planes in a loop.
- **Include + override evaluates at the first assignment** (2026-10-26, cardgrid). A game file that does `include <lib.scad>` and then reassigns `layout = style == "a" ? a : b;` gets that expression evaluated where lib.scad first assigned `layout`, before anything the game file defines after the include: every new name reads undef (warnings: "Ignoring unknown variable"). Put data the override reads *above* the include; only the reassignment itself goes below. Plain value overrides (`card_t = 0.30;`) are unaffected.
- **Scenes that `use` several model folders** (2026-11-10, devastator/torso). A `use`d module still sees its own file's top-level variables and `use`s, and an `import()` inside it resolves relative to that file, so a scene can pull parts from sibling folders unchanged. But two used files defining the same module name (`body()`, `top_plate()`) is ambiguous from the caller: give each part a unique alias in its own file and call only those. Add placement helpers ("this part in that stud's frame") to the source files as new modules, and prove nothing moved by hashing each file's STL before and after.
- **Text width without textmetrics:** for Liberation Sans Bold caps, one character advances about 1.1 x `size`. Size every line of a multi-line label from the longest (`min(max, width / (len * 1.1))`) instead of `resize()` per line, which makes lines of one label different heights.
- **Text on a 0.4 nozzle** (2026-10-30, cardgrid, H2C): Liberation Sans Bold below size 3 loses strokes. Opening the outline by a 0.4 line keeps 1 % of the area at size 2 (punctuated caps, S.H.I.E.L.D.), 71 % at 2.5, 97 % at 3, 99 % at 5.5. Printed size 2-3 labels were unreadable, so use 5 or more. `textmetrics()` works on the snapshot without any --enable flag, so measure widths instead of estimating.
- **Huge helper solids** (half-space cubes) blank `-o png` previews: the preview camera is sized from every primitive. Add `--render`.
- **Install (macOS):** the stable `openscad` cask was disabled by Homebrew on 2026-09-01; use `brew install --cask openscad@snapshot`. Binary at `/opt/homebrew/bin/openscad`, app in /Applications. `--backend Manifold`, `--imgsize`, `--viewall`, `--autocenter`, `--camera` all work headless.

## Measuring and comparing meshes

- **`voxcmp.py` gave confident wrong numbers** until 2026-09-26 on meshes with exact integer coordinates: one cumulative winding sum across all columns meant a single missed crossing (a ray exactly on a triangle edge, which integer coordinates make common) poisoned every later column (a port read 687 L against a 430 L reference). Fixed: depth reset per column, grid origin offset by 1.2137 x res, barycentric tolerance -1e-9. `svgpts.py --pts` also dropped real corners next to duplicated SVG vertices (dedupe before the collinear filter). Rule: when a comparison or section reading looks impossible, run the tool on the reference against itself before believing the geometry.
- **STL exports from CAD may be several overlapping shells.** Mesh booleans on such a file lie; split per shell and compare with `voxcmp`, which counts overlaps once. Downloads (3MF kits, Thingiverse) often have open shells or inverted normals, which print as missing features; `stlshells.py` unions the closed shells and reports the open ones.
- **Scans lie about holes.** On a 3D-scanned part every "obvious" hole picked off the silhouette was wrong; shallow holes get capped by the scanner. Use the viewer's note `hits` (world mm under the user's stroke) and fit the axis from the triangle normals around them, or ask for a photo.
- **Listing photos are 30-50 degrees elevated.** Never read one as an orthographic profile. Solve the camera from a known near/far dimension and express lengths in units of something in frame (a rail diameter) until the real part is measured.

## Reading reference files

- **`.shapr` (Shapr3D)** is a zip with `.metadata` (JSON) and `workspace` (SQLite). Verified on Shapr3D 26.91 (HistoryVersion 87) and back to 2024 files. `SketchControllers` = sketch name + plane (center, normal, U); `SketchCurves.Data` is JSON in metres (type 0 line, 1 arc, 2 circle, 4 spline); `HistoryTreeNodes.Properties` is MessagePack: type 0 root (ordered op ids), type 2 op `[ver, ver, name, opName, [paramNodeIds]]` (one `ver` before ~v70), type 3 param `[[[kind, payload]]]` with kind 12 = measure `[[1,1], metres]` (unit 2 = radians), 9 refs, 7 name ref, 10 sketch ref; type 4 = a named variable `[name, 1, valueNodeId]`. **`PersistedCalls`** stores each op's frames in metres: an extrude lists `[sketch plane, cap, cap]` (two caps either side = the UI's symmetric extrude, so "10 mm" can mean 20 thick), a revolve its axis, a mirror its 4x4. **`HistoryNames`** chains (`wrappedName`, `originals`, `fins` -> `curveID`, `callKey.nodeID`) lead every face/edge an op touches back to the sketch curves and the op that made it, so fillet edges and offset faces are not guesses. `tools/shapr_dump.py ... --resolve` prints all of it in mm. The file beats the owner's memory of the dimensions every time. The B-rep itself (`BodyRevisionPartitions`, `HistoryImportedBodies`) is Parasolid XT: no open reader, so imported STLs are stuck in there.
- **Shapr3D after the subscription lapses (2026-11-06):** the cloud locks all but 2 projects and the free app will not open them, but the Mac app still *downloads* them: each becomes a bare `workspace` SQLite under `~/Library/Containers/com.shapr3d.shapr/Data/Documents/projects/<projectID>/<slotID>/`, indexed by `.../Library/Application Support/com.shapr3d.shapr/storage/projectStorage.db` (title, folder, remoteID). `armenscad shapr_pull` rsyncs that and wraps each as a named .shapr; the app evicts cached projects on its own, so pull right after downloading. Projects the app has *opened* also leave a display mesh in `Library/Caches/Tessellation/<projectID>.db` (float32 xyz metres + uint32 triangles per face; `armenscad shapr_mesh` -> STL per body, matched a Shapr3D STL export to 0.03 % by volume). Locked projects never get one; their 800x600 thumbnails in `storage/resources/` are the only picture.
- **Reading a .shapr extrude (2026-11-06, 19 Devastator ports).** The first PersistedCalls frame is the sketch plane; its normal is the physical direction and |d| the length. shapr_dump prints the cap frame at origin + d·n, which lands on the wrong side when d is negative, so never take direction from the sign. The op's second enum is the mode: 0 new body, 1 join/auto, 3 cut with a target; a "-6.4 mm" cut got ported as an added pad once by reading the sign instead of the mode. The frame origin is the bbox centre of the sketch region used, which tells you which closed region a multi-region sketch fed. Repeated op names ("Sketch 01" twice) mean several sub-histories in one file. "Merged Steps" MaterializeImportedBodies is a flattened Parasolid body: look for its variables (they come along, e.g. `imported1_tolerance`) to identify which project it was and reuse that port. A union of many extrudes that all start on the same plane gave an STL with a degenerate bottom face (open edges in stlinfo); building the same part as a block minus cuts fixed it.
- **STEP**: fillet radii are the minor radius of `TOROIDAL_SURFACE`; face levels are readable too.

## Placing parts without mirroring them

A frame built from "u along this edge, v in, w up" is left-handed half the time. Pick two axes as unit vectors in the case frame and take their cross product for the third; never mirror by hand. Graphics card: with a = bracket to tip and c = PCB to fans, the PCIe fingers edge runs along a x c (seen from the fan side with the ports on the left, the fingers are along the bottom edge). Sanity-check any new orientation against an ordinary ATX tower (fingers toward the board wall, fans down, bracket rear). Getting this wrong cost two sessions on a case layout.

## Print design rules that held

- **Rigid beats springy.** Snap features that flex (PLA, PETG) failed twice; twist locks, keyholes with a detent, captured parts with a pin, and serrated bolted joints held. PLA snaps need under 3 % strain, which thin printed arms do not get.
- **Split the part under iteration.** When one region keeps changing, make it its own print joined by a long sliding dovetail along one axis (rail on the small part, groove open at both ends in the big one). A one-sided dovetail, flat on the bed face and tapered on the other, prints flat with no overhang. Clearance is a coupon parameter (`slide_clr`); a 1.2 mm rail was far too loose at 0.1-0.25 per face, a 2.5 mm rail was tried at -0.1/0/0.1. Brackets that fix to a host get glued in place using the assembled part as the jig.
- **Settled clearances are functions in `armenscad/fit.scad`** (`fit_pin_clr()` 0.3 on the diameter, `fit_hinge_clr()` 0.15 per side, `fit_fil_clr()` 0.15 per side; Bambu H2C, 0.4 nozzle, PLA Matte, 0.2 layers). Every turning fit landed on 0.15 per side. Call the function and cite it; add one when a coupon settles something new. On another printer, re-settle with the coupon first.
- **Fairings must overlap the edge they join at full width.** A cone tapering to a point right at an edge is a failure point; so is a thin plate printed on end (strong holes, fragile plate; 45 degrees was the compromise).
- **Hinge barrels** lift 0.6 mm off the adjacent edge or they fuse; teardrop holes point up in the print pose.
- **Flex parts print with the bend in the bed plane, all of it** (2026-11-12, devastator hinge). A finger on a part printed standing "bent mostly in-layer" except at its root, where the moment is largest: it snapped on the first turn at 2.4 % strain. When the host part cannot print that way, make the spring its own flat part and capture it (pocket + key, covered by the mating part).
- **Pins: two fits, and a way back out** (2026-11-15, devastator ankle, PETG). A draft that used one snug hole size over a pin's whole length, in blind holes, had to be forced together and could not come apart. Use the turning fit (`fit_pin_clr()`) wherever the pin passes or a part turns, a snug fit over 2-3 mm only to hold it, and leave every pin hole open at both ends or give the pin a tab to pull. The settled fits are PLA numbers: a new material gets its own coupon before the parts.

- **A detent's play subtracts from its engagement** (2026-11-11, devastator shoulder hinge). A spring nub on one side of a pin pushes the parts apart until the pin's play is used up, so the play comes straight off how far the nub reaches into its notch. A teardrop hole whose point faces the push adds ~0.2. A nub sized like the hole clearances (0.45 vs ~0.45) held nothing on one print and self-locked on a tighter one (17 deg flanks). Preload the nub past the worst play so it always seats on its flanks (engagement = notch depth), flanks ~40 deg from radial for a click, and check the finger strain for the larger bend.

## Getting multi-filament parts into Bambu Studio (2026-10-31, cardgrid dividers)

- **Two STLs imported together are one object, for good.** A plate of N parts plus their labels can't be taken apart: "to objects" splits the shells but drops every label to the plate. Export per part and build the project with `armenscad parts3mf`: each `--object` stays a separate object, with its STLs as parts in place.
- **Plates are a grid in one coordinate space.** Plate i's origin is 1.2 bed widths per column, -1.2 bed depths per row, `ceil(sqrt(plates))` columns (read off a saved H2C project: 396, -384). Objects go on a plate by position plus a `<model_instance>` in that `<plate>`. `wipe_tower_x` and `wipe_tower_y` are lists, one entry per plate.
- **Check a generated 3mf with the real slicer.** `BambuStudio --debug 1 --slice 0 --outputdir d --export-3mf o.3mf in.3mf` writes `result.json` (`return_code`, `error_string`) and `plate_1.gcode`; `--debug 2` names the clash. Read the filaments and layers out of the g-code (`T4 H-1` is filament 5, `; Z_HEIGHT:` the layer). Sparse beds passed while full ones failed: a saved prime tower spot lands on a part (code -101).
- **The `matrix` in `model_settings.config` is not the geometry.** The component transform in `3dmodel.model` is. On each load and save through the CLI the `matrix` grows by one more offset (1x, 2x, 3x) while the g-code stays put. Seen with the field omitted on first load too. Trust the g-code, and leave `matrix` out of a generated file.

## The viewer (for whoever works on it)

- **Bun drops idle SSE after 10 s** (`Bun.serve` default `idleTimeout`). Behind the Vite proxy the browser side stayed open, so `EventSource` never errored and the page went deaf after the first build. Fix in place: `idleTimeout: 0`, a `ping` every 15 s, a client watchdog that reconnects after 45 s. Test live reload with a build more than 10 s after page load.
- **Section caps** (`viewer/src/section.js`) are stencil-based, hatched per part, red cross-hatch where two parts overlap on the plane. A `Group`'s renderOrder sorts its children as a block before everything else, which silently drew caps before their stencil masks: every stencil/cap mesh sits in the scene directly. State is axis + mm + flip + rot [a,b] + pivot; the gizmo (arrow = slide, two arcs = tilt, centre puck = move the pivot across the plane) came after two direct-manipulation attempts (trackball, hinge swing) that felt wrong: treat it as a transform of the plane with explicit handles, not a camera move. alt = fine steps, ctrl = 15 degrees. Full rings crossing at the pivot read as a tangle; short arcs mirrored each frame to the camera's side of the plane read as handles.
- **Shading** (`viewer/src/shading.js`): key-light PCF shadows with the shadow camera refit to the visible bounds each frame and `clipShadows` so sectioned-away geometry casts nothing; `EdgesGeometry` lines per part sharing its clipping plane; headlight fill aimed at the orbit target; `polygonOffset` on part materials so the lines sit on top.
- **The ground grid is one shader on a plane** (`viewer/src/grid.js`): three 10x line levels picked from the zoom and cross-faded across a decade, axis lines through the origin, halo from `--grid-glow`, fade to the horizon. The plane is a unit quad moved under the camera and scaled to the fade radius each frame; a plane simply made huge has its depth interpolated from vertices far off screen and bleeds through faces. The print bed (`viewer/src/printers.js`, figures from Bambu Studio's machine profiles) draws on the same plane, centred on the origin.
- **A part modelled below Z = 0 sits under the grid**, so the grid's lines draw over its faces (pc_feet hangs from its mount face at Z = 0). That is the plane in front of the part, not a depth bug: an hour went into "fixing" it. Check the part's bounding box first.
- **Section and shading state is in localStorage, shared with the user's tab.** Switch a section back off after testing.
- **Part names in `viewer.json` must not contain spaces** (the STL route 500s).
- **The camera far plane follows orbit distance**, so metre-scale models (a room in inches) show.
- **UI reference is Shapr3D.** Read its help pages before designing an interaction (support.shapr3d.com blocks plain fetches; read it in the browser). Section view there is a toggle that remembers its plane, the plane comes from clicking a plane or face, and flip is a badge on the canvas, not a panel.
- **Anything drawn in WebGL takes its colours from CSS tokens** through `viewer/src/tokens.js` (resolve on a hidden element, read the pixel back, because tokens are `color-mix()` and nested `var()`), re-read on the bus's `skin` event. Never hard-code a hex in the render: the CyberDOS rules (one chrome, one live, one signal) break the moment an RGB axis or a yellow arrow appears.
- **Selection outline is an inverted hull in screen space**: back faces pushed out N px along smoothed normals in the vertex shader (`onBeforeCompile` on a `MeshBasicMaterial`, so clipping still works). The normals must come from welded vertices (`mergeVertices` on position only) or the shell cracks at every crease; that weld takes ~350 ms on a 400k-triangle part, so hulls are built when the page is idle. An emissive tint alone vanishes on parts near the selection colour.
- **Testing in Chrome**: `?skin=` writes the shared skin cookie (put it back). Synthetic `PointerEvent`s break where a handler calls `setPointerCapture`; use a real drag. Editing a module Vite can't hot-swap reloads the page and drops in-page state such as a half-done pick.

## Pegs that fall off a mesh-soup print (2026-10-24, Hero Factory visors)
Two ways a download's peg prints with no bond, both invisible in the slicer preview:
1. The peg is its own closed shell floating 0.02-0.4 mm off the body (stlinfo: shells > 1; the pegfix script
   measures the gap). `armenscad stlpegfix` stretches each such shell 0.8 mm into the body along its axis.
2. The peg sits in a zero-clearance hole in the body: coincident contours, edges shared by 4 faces, winding
   consistent, is_volume False. A layer through it shows the peg as a separate loop inside a round notch, so the
   slicer draws peg and body as separate perimeters. Manifold and Blender's exact boolean both pass the mesh
   through unchanged. `armenscad stlremesh` (Blender voxel remesh, then stlshells --min-vol) fuses it; verify by
   sectioning through the peg (trimesh `section`, plot the loops) and seeing one outline, not a circle in a notch.
- **Part photos (2026-10-26):** BrickLink and Rebrickable serve 200 px part images to curl; BrickOwl's
  `img.brickowl.com/files/image_cache/larger/<slug>.jpg` is 700 px and curl-able (find the slug through the
  part page in a browser tab; the search page blocks curl). Good enough to read holes, plates and fillets.
  LDraw gives the numbers (read the .dat subparts directly, 1 LDU = 0.4 mm) but simplifies shapes.
- **`armenscad check` threshold:** overlaps under ~0.02 mm3 print as clear. A soft stop a few degrees away
  (a rim rising into a plate) will not show; reason about it geometrically.
- **Fillet strips need to overlap the faces they fill.** Quarter-round strips laid exactly on a wall and a
  floor face left 98 open edges in a Manifold union (cardgrid, 2026-10-27). Sink the 2D profile `eps` into both
  faces (`translate([-eps, -eps]) square(r + eps)` minus the circle) and the part comes out watertight.
- **Side-by-side mock-up rows beat abstract options.** For a design fork, put each variant in the same model as
  its own module call in a row beside the assembly (one viewer group), with print poses, so the user can compare
  and print one. Keep the variants as switches afterwards rather than deleting them.

## Shaping a part against a reference mesh (2026-11-26, Smokescreen spoiler fin on the Datsun rear window)

Four rounds to get one small fin right. What went wrong each time, and what fixed it:

1. **Ask what "right" means before measuring: match, sit flush, or cover.** I spent two rounds matching the mesh
   spoiler's top surface to 0.05 mm while the user wanted the new part to *completely cover* the old one. A part
   that replaces a feature on the reference should be an envelope of it (grown by a named margin, `fin_cover`),
   and the test is "does any of the reference show through", not "how close are the surfaces". A part that sits
   beside the reference (the window panes against the pillars) should be flush: fit it. Say which in the notes.
2. **Vertex height maps lie on flat faces.** Binning the mesh's vertices into a grid and taking max z is quick,
   but large flat triangles have no vertices inside them, so cells come back empty or low. It found the spoiler's
   rough extent and nothing better. Ray casts give the surface itself.
3. **Ray-cast sections from three directions, not just from above.** From above I saw the spoiler's top edge at
   x 16.1; rays from the side showed it bulging to 16.93 below that edge, and rays from behind gave the trailing
   edge's thickness (2.1, I had guessed 1.0) and the underside. A feature's silhouette from one direction is not
   its size. Cast along each axis the part is seen from, at a row of heights.
4. **Fit a placement, don't drag it.** The user could not seat the panes with the gizmo. Sampling the crest of
   both rear pillars and least-squares fitting the pane's face to it (one angle, one height, front end held)
   gave 17.75 degrees and 0.57 lower, rms 0.11 mm, left and right agreeing to 0.07. Hold fixed whatever is
   genuinely constrained (here the end that butts the roof) so the fit has few unknowns.
5. **Fix the seat before shaping anything that hangs off it.** The fin was tuned at the old 15-degree seat and had
   to be redone when the panes moved. Geometry transcribed from the reference into a part's own frame is tied to
   that part's placement: write the placement in the comment beside the numbers.
6. **A check that passes may not be looking where the problem is.** My first "0 uncovered" run started its rays
   1 mm behind the foot of the ramp, exactly past the strip that was still showing; the user's eye (and a
   screenshot) caught it. The cause was a flipped normal in the cut-off. After any pass: screenshot, and make the
   check's region include the joins and edges, not just the middle.
7. **Where the reference is fused or hollow, it has no answer.** The AI mesh fuses the spoiler into the pillar
   and has no rear glass at all. Under the wing I had to assume the pillar carries on the pane's face; that is a
   guess and is marked as one. Don't read a seat or a clearance off a region the mesh invented.
8. **The user's annotations gave the outline, their words gave the goal.** Pen strokes along an edge come back as
   world points on the mesh (`hits`) and are a better plan outline than anything inferred; but "we're not as
   thick" and "completely cover" were in the chat, not the notes. Read both before changing the model.

How the probing was done (no tool for it yet, it was pasted into the viewer tab through the Chrome tools):
`window.viewer.scene.scene` is the THREE scene and `window.viewer.three` is THREE. Find the reference mesh by
traversing for the big mesh of its colour, then `new THREE.Raycaster()`, `set(origin, dir)`,
`intersectObject(mesh)`: about 50 ms a ray on a 900k-triangle mesh with no BVH, so a few hundred rays per call.
The same ray against the design's meshes gives the cover check (our first hit must be outside the reference's).
Everything is already in world coordinates with scene placements applied, which a script on the STL would have
to redo. Meshes carry no names; tell them apart by material colour and vertex count.
Worth building: `window.viewer.probe({part, from, dir, grid})` and an `armenscad probe` / `armenscad cover A B`
on top of it, so this stops being pasted JavaScript.
Viewer caution: tool, selection and hidden-part state looked shared with the user's own tab (I saw their pen
tool and hidden part in mine). Raycasts are harmless; don't change tools or visibility, and avoid moving the
camera while they are annotating.
`armenscad scene <m> move` is a delta; `set <id> at=... rot=...` is absolute. I doubled a placement finding out.
