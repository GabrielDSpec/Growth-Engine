---
name: packsmith
description: Generate a coherent, game-ready 3D asset pack (glTF .glb files) for a theme in a style the user describes or shows in a reference image, from code: tiles, buildings, nature and props that share one palette, one shape language and one scale, and that regenerate in another style by swapping one JSON file. Use when the user asks for game assets, an asset pack, a tileset or environment kit for Godot, Unity, Unreal or three.js.
---

# packsmith

A pack is two files you write, plus tools that render and export them. Run commands from this
skill's folder (the one that contains `scripts/`).

- `themes/<theme>.js`: **what** the assets are. Each asset is a function of the style kit.
- `styles/<style>.json`: **how** they look. Palette, roundness, facets, proportions, jitter.

`themes/village.js` and `styles/meadow.json` are a complete worked example: read them
first, then write your own. Do not copy village assets into a new theme; design for the brief.

## Workflow

Do only the steps the request needs. If it matches more than one row, combine them.

| request | do |
|---|---|
| a new pack | every step |
| a pack from a reference image (a sketch, concept art, a photo, a screenshot) | every step, planned from the image: see From a reference image |
| a new style for an existing theme | read the theme and the style you are starting from. In step 2, keep its `design` key if present and provide a colour for every role that asset catalog uses. Add the style to `themes/index.json`, then run steps 4–6 |
| add or fix an asset in an existing theme | edit the asset and update `layout` if its placement changes. In `themes/index.json`, find the styles that use the changed catalog and run steps 4–6 for each. Add any new palette role to those styles |
| use an exported pack in Godot | nothing to generate: follow `godot/README.md` |

1. **Plan** the detail level (see Triangles: ask the user if they have not said; default
   `standard`), then 14–20 assets that cover the theme: 3–4 ground tiles (the three shore
   tiles of a theme with water, and road bends or crossings, come on top of the 20), 4–6 structures, 3–4 nature pieces, 4–6 props. A pack someone can build a level with, not a gallery of heroes.
2. **Write the style** `styles/<style>.json` (see Style). One style first; add a second
   only after the first works.
3. **Write the theme** `themes/<theme>.js` exporting `ASSETS` and `layout(place)`.
   Add `"<theme>": ["<style>"]` to `themes/index.json`: the studio, the tests and the release
   script list themes and their styles from there.
4. **Check the pack**: `node scripts/check.mjs <style> <theme> [light|standard|rich]`.
   One line per asset: triangles (`OVER` past 1.2 × its budget), `ERROR` with the rule it breaks
   (all of them at once, not just the first), and `!` warnings: parts that float (a surface more than 2 cm from anything that reaches the
   ground; also a piece of one part that came apart, as a `k.fuse` lump or a `k.carve` cut can), parts buried
   where nobody sees them, a part sticking more than 10 cm out of a `collider` you set, 0.15–0.5 m
   up where the player's legs meet it (a leaning trunk, a pine's low boughs), a small part spending
   triangles like a big one (over 100 at more than 3,000 per m² of its surface: a bead, a halter,
   a pebble), placed assets in the showcase `layout` running into each other (a fifth of the
   smaller one inside the other: a tree in a house, a post sunk into a wall; a joint is fine), a footprint far bigger than the asset, two colours in one asset too
   close to tell apart. Then the pack's total and the showcase scene's triangles against the detail
   level's scene budget, and the sheet it
   rendered, `out/<style>-wide-theme-<theme>.png`. A broken asset is
   still drawn, there and in the renders below, marked BROKEN with its error (a red box if its code
   failed), so one error does not hide the rest; `export` refuses it. It exits 1 on any error. Fix errors; fix
   warnings unless you meant them (a buried part is wasted triangles, unless another variant shows it).
   Open the PNG and judge every asset: does each read at a glance, do they look like one artist
   made them?
   Then look at the pieces up close: the sheet shows each one at a sixth of the width, too small
   to judge detail. For every structure and anything the player sees often:
   `node scripts/capture.mjs <style> wide 'theme=<theme>&view=asset&asset=<name>'` (front and back).
   Does it hold up at that size? Plain walls and roofs read as unfinished: set doors and windows
   into the wall (`k.carve`), cover roofs with `k.shingles`, walls with `k.stones`, floors with
   `k.planks`, and give the back something too.
5. **Render the scene**: `node scripts/capture.mjs <style> wide 'theme=<theme>&view=scene'`.
   This is the real test: do the pieces fit together into a believable place?
6. **Export**: `node scripts/export.mjs <style> <theme>` → `out/pack/<theme>-<style>/*.glb`.
   Each file is re-imported and its triangles compared: every line ends in `re-imported: ok`,
   and the export stops on the first file that does not match. `pack.json` lists each asset's
   footprint, base, collider and variants, and the showcase layout; `godot/` checks every file of
   the pack in Godot 4 and rebuilds the scene there. Still parts of one material are joined into
   one mesh (about a third of the draw calls), as are tufts and flames that move alike; `--parts` keeps every part a mesh of its own, named
   after its colour role (`wood`, `wood-2`), for a user who wants to move them one by one.
   To export individual GLBs, repeat `--asset <file-stem>` for each one, for example
   `--asset house-2 --asset barrel`. The selection goes into `out/selection/<theme>-<style>/`
   with `selection.json`. Run the full export to produce a fresh engine-ready pack manifest.
7. **Prove it is parametric**: write a second, contrasting style and render sheet and scene again
   without touching the theme.

## From a reference image

The image is a brief, not a blueprint: it shows one side of things and no hidden ones, and the kit
builds from primitives. Aim for a pack that belongs in the same world, and say so to the user: not
a 3D copy of the picture.

**Whose image is it?** If you cannot tell from the image and the request, ask.
- The user's own sketch or concept art, or a photo of a real place: take its subjects and
  arrangement too.
- An existing game, film or artist's work that is not the user's: take only general qualities
  (mood, level of detail, camera distance). Design your own subjects, shapes and palette, and no
  characters, logos, signature objects or level layout from it. Tell the user you did.

**Read it before planning**, and write down what you see, in this order:
1. **Subjects**: every distinct kind of thing, and how often it repeats. Frequent small things
   (a fence, a crop, a kind of tree) make the place as much as the hero building does.
2. **Signature shapes**: for the 3–5 most telling subjects, what makes them recognisable as a
   black silhouette (a roof as steep as it is wide, a trunk forked low). Keep those, drop the rest.
3. **Proportions**: against a door (0.6 m here) or a person (0.9 m). Shrink big things to the
   kit's scale but keep their ratios, roof to wall above all.
4. **Ground**: what covers it, where the edges and water run. These are the tiles.
5. **Arrangement**: what is dense, what is empty, what faces what. This is the `layout`.

**Turn it into the two files**
- Palette: the colour of the *material*, not of the pixel. Take it from a lit, unshadowed,
  middle-distance patch: shade is added by the kit, haze greys what is far, and a sunset tints
  everything. If the light is the point of the image, put it in `warmth` and `background`.
  Measure rather than guess if you have a way to read pixels, but a patch's average is only a
  start: photos are far darker and duller than assets should be (weathered thatch `#5b4e43` became
  `#927d67`), and speckled things (blossom, foliage) average to mud, so pick those by eye. The
  render darkens colours again: judge them there. Keep roles that touch apart in lightness.
- Style: soft or crisp edges → `round`; visible planes or smooth → `facets`, `flat`; stocky or
  slender → `chunk`; hand-made or machined → `jitter`; roof angle → `roofPitch`. A photo has no
  style: ask the user for one, or pick what suits the mood and say which.
- Assets: the list from 1, filled up to a usable pack (step 1 of the Workflow) with things that
  belong there but are out of frame. Tell the user which ones you added.
  Leave out the backdrop (mountains, a skyline, the sky): shrunk to the grid it reads as a boulder,
  and a game draws it as a background.

**Compare**: put the rendered scene next to the image. Same place at a glance? Then check, one by
one, the silhouettes from 2, the roof-to-wall ratios, the balance of the three largest colours.
Fix the largest difference first, and stop after two or three rounds of this: the rest is what the
kit does not do (straw, fur, lettering). Tell the user where the pack falls short of the image.

## Rules an engine needs (checked automatically by `src/check.js`)

- Units are metres on a 1 m grid. Origin at the centre of the footprint, base at y = 0.
- **Front is +z**: doors, a ship's bow, a cannon's muzzle, a sign's face. Engines rotate from there.
  The previews look from +x/+z, so at `rotationY` 0 a front faces the viewer, toward the
  bottom-left of the image. In `layout`, `place(name, cell, Math.PI / 2)` turns it to the
  bottom-right, `Math.PI` away (top-right), `-Math.PI / 2` to the top-left. In the scene, +x
  runs toward the bottom-right of the image and +z toward the bottom-left.
- Every asset declares `footprint: [w, d]` in metres. Its real size may exceed it by at most
  0.25 m **in total** on each axis (0.125 m per side): a 1×1 tree may be 1.25 wide, not 1.4.
  Sizes are measured on the actual vertices, so rotated parts are measured as they are.
- Tiles (`kind: 'tile'`) span exactly −0.5..0.5 on x and z, top surface at y = 0, using
  `k.slab(g, role)`. Details stay inside with `k.inside()` so neighbouring tiles meet without seams.
  Details may stand a few centimetres above y = 0 (pebbles, grass, a painted line at +0.02): they
  are only seen, the tile's collider stays at y = 0. Anything taller that should block is an asset.
- Non-tile assets are rested on their base automatically after `build` (their lowest point moved
  to y = 0, or to `base`), because a faceted blob's lowest point changes with the style's facets.
  Still place parts so they touch each other: a gap inside the asset stays a gap.
- **Shores**: a theme with water adds `tile-shore`, `tile-shore-outer` and `tile-shore-inner`, each
  one line with `k.shore(g, shape, { land, bed, water })` (see `themes/village.js`). In `layout`,
  `shoreAt(isWater, x, z)` (from `src/kit.js`) picks the tile and its rotation for each water cell,
  so a pond or a coast gets a curved shoreline instead of square edges. The shoreline runs through
  the middle of the border cells, so water looks half a cell smaller than its cells: plan a pond
  of at least 3×3 cells. What it handles: straight edges, convex corners (land on two adjacent
  sides) and concave corners (land on one diagonal only). What falls back to plain, square
  `tile-water`: a water cell with land on two opposite sides or on three sides (a one-cell channel
  or the end of a one-cell inlet), and a water cell touched by land on two diagonals. Keep every arm
  of water at least two cells wide and the shore follows; spits of land may be one cell wide.
  `k.shore` also draws a band of foam along the shoreline (palette role `foam`, optional, white by
  default) and shades the water from the palette's `water` at the shore to a darker, cooler tone
  half a cell out: pick `water` as the shallow colour. Plain `tile-water` gets the deep tone.
  Build `tile-water` (and any tile with open water, like a dock) with `k.shore(g, 'open', { bed,
  water })`: one call, the same surface as the shores, and the same waves (below). Give it
  `variants: 4` and, in `layout`, pick the variant and a quarter turn from the cell (a hash of x
  and z, as `themes/pirates.js` does; not in turn, which lines them up): the waves inside each
  variant differ and run out of step (a band at the edges is the same in all, so they
  meet), and a sea of them stops reading as a grid. Not the turn for a river (`flow`). A river's
  water runs one way instead of rolling in place, in two trains of waves of different speed. Its
  banks are tiles of their own: `k.shore(g, 'edge', { …, flow: 'left' })` and `flow: 'right'`, named
  looking downstream, `tile-river-left` and `tile-river-right` with `variants: 3` in
  `themes/village.js`; turn both with `shoreAt`'s rotation. A bank on each side makes a two-cell
  river. Lay the variants in turn downstream (`place('tile-river-left', …)` does): the pattern is
  three metres long. For a wider one put `tile-water` with `flow: true` between them (it runs along +z, turn it
  with `rot`). Plain `tile-shore` tiles roll like a lake: do not use them along a river. A river is
  straight: corner tiles do not flow.
- **Water**: the surface of `tile-water` is at y = −0.05 (`surface` in `k.shore` moves it; give every
  water tile of a theme the same one), and waves lift and lower it by up to 1.4 cm. Things that float set `base` on the
  asset: their lowest point is moved there and checked. Hulls (boats, buoys, a ship): `base: -0.15`,
  so they sit in the water, an open boat's floor above y = −0.03 or the waves show inside. Flat floaters (lily pads, leaves, a raft): just under the surface, e.g.
  `base: -0.07` for a 2 cm pad. What stands on the bottom (a jetty, a house on piles, a rock in the
  sea) sets `base` too, about `-0.12`, with `bob: false`, or it rocks like a boat: build it up from y = 0
  and it is lowered for you; a `collider` list is not, so count its heights from the ground. Never add hidden parts to reach a lower base: they ship in the file.
- **Collision**: every asset is exported with a static collider, a box unless you say otherwise
  (glTF `OMI_physics_body`, imported by Godot 4 as a `StaticBody3D`; other engines ignore it). By default the box is the
  asset's bounds; every tile's tops out at y = 0, so grass and pebbles are not a step and the
  ground is one level plane. Water tiles too: whether water can be walked on is game logic
  (the tile names say which are water), since one box cannot follow a shore. Override it where the bounds would block the player wrongly:
  `collider: [w, h, d]` (a box standing on the base centre), e.g. a tree's trunk
  `[0.3, 1.5, 0.3]` instead of its canopy; `collider: false` for things you walk through or over
  (rugs, lily pads, grass tufts, flowers). Things walked along (bridges, piers, jetties) along z:
  `collider: walkway({ width, length, deck, rails })` (import it from `src/kit.js`): a deck at
  `deck` metres (the planks' top), a ramp at each end, since a game's player cannot climb a
  step of more than ~5 cm, and rails if the sides are closed. `godot/playtest.tscn` walks it end
  to end. A low floor stepped onto from any side (a landing pad, a stage, a dais):
  `collider: platform({ width, depth, deck })`, a deck and a ramp down each of its four edges; the
  playtest walks onto it from the front and from the side. Keep `deck` low (under ~10 cm): the
  corners between ramps are a step. Under the hood `collider` can be any list of boxes
  `[{ size: [w, h, d], at: [x, y, z] (centre), rot: [x, y, z], shape, walk: true for a floor }]`.
  A raised floor (the terrace of a house on piles) is such a list: the body, the floor with `walk`, a
  thin box for every rail you draw. Close every side that has no way off: a side without a rail
  is a fall. The player gets up there by another asset, e.g. steps with one `walk` box sloped at
  35° or less, placed so its top edge meets the floor; the passage must be over 0.4 m wide. The
  playtest tries each asset alone, so it does not climb: say so to the user.
- **Collider shape**: `shape` on the asset turns its one collider (yours or the default bounds)
  into a `'cylinder'`, `'capsule'` (both upright) or `'sphere'` as wide as the wider side, or a
  `'hull'`, the convex hull of all its parts. A player slides round it instead of catching on a
  box's invisible corners: `'cylinder'` for trunks, barrels, wells, round towers, `'hull'` for
  rocks, nothing for square things. Not `'hull'` for a tree or anything hollow or with an
  overhang: it fills the gaps. In a list, give `shape` per entry (`elven-arch` in `themes/fantasy.js`).
- **Things to push**: `dynamic: true` exports a rigid body (Godot: `RigidBody3D`) instead of a
  static one, its mass from the collider's volume at 300 kg/m³, a hollow wooden thing;
  `dynamic: { mass: 80 }` (kg) sets it. Give it a `collider` of your own if something sticks out on one
  side (a tap, a rope): the default box would be off its centre. For crates, barrels, jars: small things that stand alone
  on the ground, no taller than about 1.5 × their width: a taller one tips over at the first push
  instead of sliding, and fails the playtest. Not for what is `sway`ing, floating or fixed to the ground. The engine's player
  must push: `godot/walker.gd` shows how, and the playtest checks that each one gives way.
- **Triangles**: the user picks a detail level; the budgets are for a smooth style, and a
  sharp, low-facet style lands at a fifth of them without changes to the theme.

  | detail | for | tile | prop, nature | building (`structure`) | showcase scene |
  |---|---|---|---|---|---|
  | `light` | mobile, big levels, far camera | ~200 | ~500 | ~1,200 | ~40,000 |
  | `standard` | desktop, isometric camera (default) | ~400 | ~1,000 | ~2,500 | ~80,000 |
  | `rich` | close camera, hero pieces | ~800 | ~2,000 | ~5,000 | ~160,000 |

  Per asset by `kind`, each variant on its own (a shore or water tile from `k.shore` is ~200–430).
  The scene budget is for the 10×10 showcase `layout` as placed, every tile and every piece
  counted each time it is placed: that is what an engine draws, so it is what catches a tree or a
  tile that costs too much for how often it repeats. The pack's own total
  (every file once) has no budget: variants cost memory, not frame time, so do not cut variety
  to save it. Tiles are a third to a half of a scene: a cheap tile buys a richer building.

  Do not guess the count: the sheet prints each asset's triangles and the total, the export
  prints the total last. Render, read the numbers, and spend on what the player sees most
  (buildings, the hero prop), not on what repeats (tiles, rocks, trees). What things cost, smooth style:

  | part | triangles |
  |---|---|
  | rounded `k.box` | ~300 (sharp: 12) |
  | `k.blob` | 180 (`facets` ≥ 10), 80 at 7–9, 20 below; `o.detail: 1` caps it at 80 for small bits a level repeats (pebbles on a tile), `o.detail: 0` at 20 for many of them (the cobbles of a wall) |
  | `k.shingles`, `k.stones`, `k.planks` | 12 a piece: a roof ~200, a wall face ~250 |
  | a window with a frame of 2×2 panes | ~110: ten of them are nearly half a building; plain panes at the back |
  | `k.carve` | ~16 per opening in a flat wall: cheap, use it |
  | `k.fuse` | ~5 × surface area ÷ edge²: a 1 m ball ~1,600 at the default edge, ~3,300 at `edge: 0.07`, ~14,000 at `0.035` |
  | `k.fuse`, `k.deform`, `k.smooth` output | merged where nearly flat (Manifold's simplify, error ≤ a tenth of the edge): already counted above. `o.simplify: 0.01` (metres of allowed error) merges more on hidden or tiny parts; more than ~a third of the edge facets the surface. A sheet thinner than ~2 cm (a palm leaf, a sail) can fall apart at the default: `simplify: 0.004` |
  | `k.deform` | ~2 × surface area ÷ edge²: a 1.4 m trunk ~650, a 1 m roof slab ~3,000 at the default edge (a low-poly style ÷ 5–10) |

  Pass `sharp: true` to every thin part (planks, rails, slats, trims, sails): nobody sees their
  rounding. For small round bits (fruit, knobs, beads) use `k.lathe` or `k.cyl` with
  `o.sides: 6`. Over budget, cut in this order: fuse edge back to the default, rounded boxes to
  sharp where they are thin or hidden, blobs to lathes, then the details on the tiles.

## Motion and light

Exported in the files, and played by the studio's live scene exactly as exported:

- `sway: true` on plants that move in the wind (trees, palms, bushes, reeds, ferns).
- Anything with a `base` below 0 (boats, buoys, lily pads) bobs on the water, unless it stands on the
  bottom and says so with `bob: false` (a jetty, piles, rocks).
- `k.swing(part, angle, axis)` marks a part that swings back and forth: flags, signs, a hanging
  lantern. It turns around the part's own origin, so nest the part (with whatever hangs on it,
  like a skull on a flag) in a group placed at the pivot and swing the group. The axis: `'y'`
  (default) for a flag flapping around its pole; `'x'` or `'z'` for anything hanging (a lantern,
  a sign, a bucket), with the pivot group at the hook.

**Parts a game moves** (a chest's lid, a door, a wheel): `k.part('lid', part)` keeps the part, or a
group, a node of that name in the file while the rest is joined. It turns around its own origin,
so for a door nest it in a group at the hinge and name the group. The `chest` in
`themes/pirates.js` has one. The collider does not follow it. Only for what a game would move: each
one costs a draw call.

`k.joint(name, part, { axis, range, slide })` is a `k.part` that also says how it moves: its own axis
(`'x'`, `'y'`, `'z'`) and its limits, written on the node as `extras.joint` (Godot:
`node.get_meta("extras").joint`). `range: [min, max]` counts from the pose you build it in, in radians, or
metres with `slide: true` (a drawer); leave it out for a part that turns forever (a wheel). Nest joints
and the chain follows: a crane's mast, boom and hook. Prefer it to `k.part` for anything hinged.

An asset that moves gets one animation, `idle-loop`, 4 seconds long, looping (Godot imports it
as `idle`, set to loop). Keep motion subtle: it plays in every copy in a level. Water from
`k.shore` rolls by itself: two morph targets, four for a river (Godot: blend shapes) in that same animation. Start
every tile's animation at time 0 in a level, as the studio and `godot/level.gd` do: then the
waves of neighbouring tiles meet; start everything else at a random time. `k.flame`, `k.smoke` and
`k.tuft` (kit table) move by themselves the same way: a flicker, rising puffs, grass in the wind.

`light: true` on a real light source (a lamp post, a torch, a campfire, a brazier) exports a point
light at the centre of its `glow…` parts, in the first one's colour (`light: { range: 4, intensity: 3 }` to tune it; Godot: an
OmniLight3D). Not on houses for their windows: a light per window floods a level and costs frames.
`wear: true` on an asset of painted wood (a cabin, a shed, a boat) lets its paint peel in the styles
with a `wear` key; the others draw it as before.
`pack.json` lists each asset's `light` and `animation`, and in `still` the variant files that do
not move (a house whose variant has no smoking chimney).

## Variants

Use lowercase letters, digits and dashes for asset names. Keep each name distinct from the
other names and their generated variant names, including the `-1` alias for layout.

`variants: 3` on an asset exports `<name>.glb`, `<name>-2.glb`, `<name>-3.glb` from three seeds,
shows them all in the sheet, and the scene cycles through them. The seed only changes what the
build draws from `k.rand()`/`k.jit()`, so a variant is only worth it when the build makes **shape
decisions** with `k.rand()`: a house's width, height, door position and chimney; a tree's trunk
height and number of canopy blobs; a rock's number of stones. Jitter alone gives near-copies. Use
it for tiles (to break repetition) and for the pieces a level repeats most: trees, rocks, houses.

`k.rand()` can land the same way for two seeds. When variants must differ in form, choose the form
from `k.variant` (0 for `<name>`, 1 for `<name>-2`…): e.g. `const form = ['cone', 'tiered', 'broken'][k.variant % 3]`,
and keep `k.rand()` for sizes and details on top of it.

In `layout`, `place('cabin', …)` takes the asset's next variant in turn (each asset counts its
own), `place('cabin-1', …)` asks for the first and `place('cabin-2', …)` for the second. Name the
variant wherever it matters: a tile with a kerb on one side, a hero in front.

## Theme file

A theme can expose an alternate asset catalog and layout to several styles. For example,
`themes/oasis.js` maps the `market` design to its own module. A style with
`"design": "market"` selects that module, and a style without `design` uses the theme's main
catalog and layout. Keep the design key when making a new palette for the same catalog.

```js
import * as THREE from 'three';
import { platform, shoreAt, walkway } from '../src/kit.js'; // only what the theme uses: water, bridges, pads
export const ASSETS = [
  { name: 'crate', kind: 'prop', footprint: [0.5, 0.5], build(k) {
    const g = new THREE.Group();
    k.box(0.46, 0.46, 0.46, 'wood', { parent: g });
    return g;
  } },
];
/** A 10×10 showcase: place(assetName, [col, row], rotationY, y = 0). [0, 0] is the top corner of
 *  the image; col runs along +x (toward the bottom-right), row along +z (toward the bottom-left).
 *  The cell is the asset's centre: a 2×2 asset goes on a half cell, [1.5, 1.5] covers cells 1–2.
 *  The camera is fixed: about 3 m of height fits in the frame at the far corner, [0, 0], more in front of it.
 *  Seen from the +x +z corner: a tall row hides what is behind it, so put low things in front.
 *  y stands one asset on another: place('shuttle', [1, 1], 0.4, 0.046) on a pad 4.6 cm tall. */
export function layout(place) { /* tiles on every cell first, then the pieces */ }
```

`kind` is one of `tile`, `structure`, `nature`, `prop`; it sets the budget. A vehicle is a `structure`.

## The style kit `k`

Every shape takes a palette **role** (not a colour) and options `{ at: [x,y,z], rot: [x,y,z], scale: [x,y,z], parent }`.
`rot` is in radians, applied in X, then Y, then Z order (three.js default). `parent` is any
`THREE.Group` or mesh, so nest groups to move or rotate several parts together.

| call | makes |
|---|---|
| `k.box(w, h, d, role, o)` | box on its base centre, rounded by the style (`o.sharp` to keep it square); rounding is capped at ~0.1 m, so big bodies keep flat faces |
| `k.cyl(rTop, rBottom, h, role, o)` | cylinder on its base, `style.facets` sides (`o.sides` to override). It grows from `at` along +y; turned, along +x with `rot: [0, 0, -Math.PI / 2]`, −x with `[0, 0, Math.PI / 2]`, +z with `[Math.PI / 2, 0, 0]`, −z with `[-Math.PI / 2, 0, 0]` |
| `k.cone(r, h, role, o)` | cone on its base |
| `k.blob(r, role, o)` | centred icosphere, faceted by the style and lumpy by its jitter (`o.lumpy` 0…0.4: rocks ~0.3, `0` for a smooth ball); never larger than r: rocks, foliage, knobs |
| `k.torus(r, tube, role, o)` | centred ring standing in the xy plane (hole along z); lay it flat with `rot: [Math.PI / 2, 0, 0]` |
| `k.lathe([[r, y], …], role, o)` | profile spun around y, in either order: barrels, bottles, domes; `style.facets` sides (`o.sides` to override: fewer for small parts, or to match a `k.cyl` it meets). `o.turn` (degrees) spins only part of the way, from +x toward −z, into a closed solid with flat ends: half domes, curved walls, mudguards; an arch is a ring profile `[[0.4, -0.1], [0.55, -0.1], [0.55, 0.1], [0.4, 0.1]]` with `turn: 180, rot: [Math.PI / 2, 0, 0]` |
| `k.extrude([[x, y], …], depth, role, o)` | 2D outline in the xy plane pushed along z, centred; points in either winding order; `o.holes` for openings: roofs, hulls, arches, sails. `o.twist` (degrees the far end turns about z) and `o.taper` (the far end's scale, a number or `[x, y]`; 0 a point): twisted columns, screws, horns, tapering chimneys and spires, far cheaper than `k.deform` (slices only along z). Both act about `[0, 0]`: draw the outline around it, then turn the part upright with `rot: [-Math.PI / 2, 0, 0]` (z becomes +y). `o.round` (metres) rounds every corner of the outline, outer and inner: table tops, signs, steps, window frames, smoothed slabs (parts thinner than 2 × round vanish). `o.hull: true` replaces the outline with the convex hull of its points: a flagstone or slab from 5–8 scattered points |
| `k.planks(w, d, role, o)` | boards running along x, laid side by side over d: decks, jetties, bridges, floors (`o.board` width). Returns a group, which `k.carve` cannot cut: for a boarded wall with windows, carve a plain `k.box` wall and lay `k.box` boards or battens on it, stopping at the openings |
| `k.shingles(w, l, role, o)` | rows of shingles over w × l in the xz plane, centred on x, the first row at z = 0 and the next toward +z; nest in a group turned onto each roof slope (`o.tile` splits rows into tiles: more detail, more triangles; every other row stops half a tile short at one side, so put a slab of the same colour under it). They stand about `1.6 * k.chunk(0.025) + 0.06 * row` off that slab: anything lying on the roof (snow, moss, a skylight) starts there, or a chunky style swallows it. For thatch, a dozen uneven courses, not a few even ones, which read as boards |
| `k.stones(w, h, role, o)` | a face of masonry in the xy plane facing +z, standing on its base centre: one on each face of a wall body (`o.alt` a second role for some stones, `o.course` row height) |
| `k.carve(target, ...cutters)` | cuts cutters out of target and removes them. A cutter that misses is an error. Uses: doorways, recessed windows, a cannon's bore. Rounded box cutters cut square. Returns target. Every shape must be a closed solid |
| `k.fuse(shapes, role, o)` | shapes melted into one smooth solid, as if modelled in clay: `['sphere', centre, r]`, `['ellipsoid', centre, [rx, ry, rz]]`, `['capsule', end, end, r]`, `['box', centre, [w, h, d], round]`. `o.blend` how far apart they melt (m, default 0.08): small (0.03–0.05) keeps clumps readable with a crease between them, large melts them into one mass. `o.lumpy` (0.02–0.05 m) dents the surface, for stone and earth. Mesh density follows the style's facets; parts thinner than its edge length (~extent ÷ facets, extent being the widest side of the shapes' bounds, blend included) blur away, so keep thin parts (legs, poles) as plain shapes. `o.edge` overrides the density: triangles grow with 1 ÷ edge² (half the edge, four times the triangles), so write it from the style (`extent / (1.5 * k.style.facets)` costs 2.25× the default; `extent / (0.7 * k.style.facets)` about half, for things that repeat, like rocks), never a fixed number that makes a low-poly style dense. Fused things that sit on the ground come out round underneath: carve them flat (`k.trim(rock, { below: 0 })`, as the `snow-bank` in `themes/lofoten.js`) |
| `k.smooth(part, o)` | rounds every edge and corner of a closed shape by `o.round` m (default a third of its shortest side), like a bevel, without growing it: a pillow, a worn stone, a soft hull. Parts thinner than 2 × round vanish (a cone loses its tip). Cheap: a smoothed box ~200 triangles, less than a rounded `k.box` |
| `k.deform(part, warp, o)` | bends any closed shape, as Blender's deform modifiers: `warp(p)` gets each point `[x, y, z]` (parent's frame) and changes it in place. Bend `p[0] += 0.3 * p[1] ** 2`, twist (rotate x, z by an angle growing with y), taper (scale x, z with y), sag `p[1] -= 0.05 * (1 - (2 * p[0]) ** 2)`, dents with `k.noise`. A billowing sail or a flag is a thin `k.extrude` bent this way. A warp that mirrors (`p[0] *= -1`) turns the faces inside out. It first cuts the shape into triangles of about `o.edge` m (default its widest side ÷ the style's facets: write any override from `k.style.facets` or from the part's own size, never a fixed number). The cuts go every way, so the default doubles a trunk's triangles for a bend that needs only a few: for a bend, lean or sag along one axis give `edge: length / 4` (a trunk leaning: `edge: trunk / 4`). Deformed parts that touch others (logs in a stack) cut into each other: deform things that stand alone (a sail, an awning, a trunk). `o.smooth: true` (with `o.round`) rounds it first, for rocks and organic forms |
| `k.trim(part, { below, above })` | cuts a closed shape flat at those heights (parent's frame): a fused rock or stump sitting flat on the ground, a log sawn level, a dome cut off |
| `k.branch(height, radius, role, o)` | a branching wood grown as one solid, returns `{ part, tips }`; the tips (`{ at, dir, r }`) are where the canopy goes, e.g. `k.fuse(tips.map((t) => ['sphere', t.at, 0.22]), 'foliage', …)`. `o.levels` (2) splits, `o.split` (3) branches each, `o.spread` (0.6 rad), `o.shrink` (0.65), `o.taper` (0.6), `o.lift` (+ up, − droop), `o.wobble` (crooked), `o.lead` (a leader goes on up). Forms: oak `{ spread: 0.7 }` with a clump per tip; acacia `{ split: 2, shrink: 0.6, lift: 0.05 }` with flat clumps; poplar `{ spread: 0.3, lead: true, lift: 0.3 }` with tall clumps; dead tree `{ levels: 3, split: 2, wobble: 0.35 }`. Use it where the wood shows (see `tree-oak` in `themes/village.js`, `acacia` in `themes/oasis.js`, `snag` in `themes/lumbercamp.js`). How far it reaches varies with the seed: check every variant against the footprint, and lower `spread` or `shrink` if one spills. Under a dense round canopy it is hidden triangles. ~300–700 triangles for 2 levels, ~650 for 3 |
| `k.flame(r, h, role, o)` | a fire `r` wide and `h` tall: a tall core in `o.core` ('glow', lit by `light: true`) and `o.tongues` (4) shorter tongues in `role` leaning out round it, flickering in the animation. ~150–250 triangles. On top of the logs of a campfire, brazier or torch (`campfire` in `themes/lumbercamp.js`) |
| `k.smoke(role, o)` | `o.puffs` (4) puffs of `o.r` (0.07 m) that rise `o.rise` (0.6 m) from `o.at`, drifting and swelling, then fade, one after another: chimneys, campfires, forges. Role `smoke` is optional (pale grey by default). Parts of nothing: the checks skip it for floating and hidden. Put it on the top of a chimney or just over a fire, in the asset (the bounds grow by the rise). ~80 triangles a puff |
| `k.tuft(role, o)` | a clump of `o.blades` (5) bent grass blades, `o.h` (0.14 m) tall, swaying in the wind, the sway running across the level so neighbouring tufts sway together. The blades are 4 cm wide at any height. ~30 triangles: 3–5 a grass tile instead of cones (`tile-grass` in `themes/village.js`) |
| `k.hull(items, role, o)` | convex hull, like shrink-wrap, of points `[x, y, z]` and/or kit shapes (they are used up): faceted rocks, crystals, gems, ice from 6–12 scattered points (~20–40 triangles), or one solid over parts (two balls make a capsule, a ball over a cylinder a pestle). Convex only: no dents, so join several for a jagged rock. Points scattered in a box make a wedge; for a rock spread them around a squashed ball, each at a random radius (0.8–1.2) |
| `k.noise(x, y, z)` | smooth noise in −1…1, the same for the same asset and seed; features ~1 m apart, scale the point for finer: `k.noise(x * 4, y * 4, z * 4)` |
| `k.slab(g, role, top)` | the 1×1 ground slab of a tile |
| `k.inside(margin)` | random offset inside a tile |
| `k.rand()`, `k.jit(amount)` | seeded random; jitter scaled by the style |
| `k.chunk(v)` | thickness scaled by the style: posts, beams, trunks |
| `k.style` | the style JSON, e.g. `k.style.roofPitch` |
| `k.variant` | which variant is being built: 0, 1, 2… (see Variants) |

What takes a particular tool:
- **One continuous organic mass** (roots flaring into a stump, a creature's body, a mushroom, a
  snow drift, boulders grown together and sunk into the ground with `k.carve`): `k.fuse`, not
  overlapping blobs. Keep the blend small where the parts should still read as parts. Not for
  what should look loose or two-toned (an airy crown, a striped trunk): fuse makes one smooth
  mass in one colour, and that can read as dough. Judge it in the close-up. Costs ~1,000
  triangles for a 1 m canopy in a smooth style, ~200 in a low-poly one.
- **Holes and hollows** (a cannon's bore, inside a boat or a well): `k.carve` a real opening, or
  for a deep hollow a dark disc set just inside the opening. `k.extrude` with `o.holes` cuts
  openings in flat outlines (arches, windows, doorways).

Build shape from the style, never against it: thickness through `k.chunk`, wobble through `k.jit`,
roof heights through `k.style.roofPitch`. Then a new style changes the whole pack.

## Style

```json
{ "name": "meadow", "description": "one line",
  "palette": { "<role>": "#rrggbb", "background": "#rrggbb" },
  "round": 0.55, "facets": 12, "flat": false, "chunk": 1.35, "jitter": 0.35, "roofPitch": 0.75,
  "ao": 0.5, "gradient": 0.25, "vary": 0.06, "warmth": 0 }
```

- `palette`: every role a theme uses must exist, plus `background` for the sheet. Roles are
  yours to name (`sail`, `gold`, `rope`…). Special: `glow` is emissive (windows, lanterns), and so is
  any role whose name starts with it, in its own colour (`glowNeon`, `glowRed`): a night scene needs two or
  three. They render paler than written: pick them more saturated. Metals, glass, gems and
  `water` are shiny by their name (see `materials`).
- `round` 0 (sharp) … 0.6 (soft); `facets` 5 (low-poly) … 16 (smooth); `flat` faceted shading;
  `chunk` 0.7 (slender) … 1.4 (chunky); `jitter` 0 (machined) … 1 (crooked, hand-made; it moves
  parts outwards too, so a theme that fills its footprint in one style can spill in another);
  `roofPitch` 0.6 … 1.6.
- Baked into the files as vertex colours, so engines show them too: `ao` 0 … 1 (creases, corners
  and the foot of each asset darken; default 0.5); `gradient` 0 … 0.6 (darker toward the base;
  default 0.25); `vary` 0 … 0.2 (each part a slightly different shade of its colour; default 0.06);
  `warmth` −1 … 1 (the hue `ao` and `gradient` lean to: negative cool and blue, for night or snow,
  positive warm and red, for sun or firelight; default 0, neutral).
  Low-poly faces have few vertices, so `ao` reads softer in a sharp, low-facet style.

- `materials` (optional) `{ "<role>": { "roughness": 0.3, "metalness": 0.9, "opacity": 0.6 } }`,
  each 0 … 1 and optional: how rough (matte at 1, glossy toward 0), how metallic and how opaque each
  role is, exported as the glTF material's roughness, metalness and alpha so engines draw it so.
  Unlisted roles take defaults from their name, so name a role for what it is made of (`gold`,
  `goldDark`, …): `gold` `brass` `bronze` `copper` are polished metal (0.35, 0.5), `metal` `iron`
  `steel` worked metal (0.35, 0.4), `glass` `gem` `crystal` `potion` `ice` glossy (0.1, 0),
  `water` 0.35; any other role is matte (0.85, 0). All are opaque. `opacity` below 1 makes the role see-through (alpha blend): for glass,
  water, ice or crystals, on parts thin or open enough to see through; engines sort transparent
  meshes per object, so two see-through parts overlapping can draw in the wrong order. For polished brass,
  wet stone, lacquer or glossy tiles; keep most roles matte, or the pack reads as plastic. A toon
  style ignores it (its materials are unlit).

- `texture` (optional) `true`, or `{ "<role>": "<kind>" | false }` over the defaults: procedural
  textures in the files (small JPEG colour and normal maps, ~2–3× the pack's size). Kinds: `wood`,
  `end` (cut log faces), `shingle`, `stone`, `ground`, `plaster`, `metal`. A role gets one by its
  name (`log`, `plank`, `roof`, `stoneDark`, `grass`, `plaster`, `iron`…); `water` and `glow…`
  never do; name others (`"sail": false`, `"hull": "wood"`). UVs are a box projection in each part's
  own frame: wood grain runs along a part's longest side, shingle rows along a roof board, so build
  a roof from boards that run along the ridge. The map is a grey detail the colour tints, so it
  darkens colours a little: lighten the palette to match. Works with `toon` (colour map only).
- `wear` (optional) `{ "<painted role>": "<role under it>" }`, e.g. `{ "wall": "deck", "trim": "deck" }`:
  paint peeling off wood, on the assets that say `wear: true` and no others (a flag or a car seat may
  share the wall's role). It is thickest at the paint's foot and gone 2 m above it. For old,
  weathered places; leave it out of clean or toy-like styles. Made for painted wood: the bare
  patches have a vertical grain, wrong on plaster. The bare role should differ from the paint in
  lightness and be a wood's colour. Adds about a third to the pack's size, no triangles; on these roles
  it replaces `texture`. Works with `toon` (colour map only). Example:
  `styles/havslitt.json` on `themes/lofoten.js`.
- `toon` (optional) `{ "ink": "#262a36", "line": 0.015, "shadow": 0.6 }`, every field optional: a
  cel-shaded look that ships in the files. Materials become unlit (glTF `KHR_materials_unlit`), each
  face gets one colour, in light or in shadow (`shadow` is how dark, 0 … 1) times three steps of `ao`
  and `gradient`, and every non-tile asset gets an ink outline `line` metres wide (0 … 0.05; 0 for
  none) as geometry, a turned-out copy of each part. A thin part gets a thinner line, at most 0.3 of
  its thinnest side (ropes, shingles, planks), and a flat sheet (a flag) none. The outline roughly doubles each asset's
  triangles, so budgets read over: lower `facets` to pay for it. Morphing parts (water, flames,
  grass) get no outline. Unlit means the engine's lights and day/night no longer shade the pack.
  The studio's Toon switch tries it on any style.

A good style changes several knobs together toward one feeling: soft = round + many facets +
chunky; harsh = sharp + few facets + flat + slender + high jitter.
