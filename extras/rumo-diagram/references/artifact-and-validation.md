# Artifact And Validation

Use this reference after model confirmation and after each material fact, view, or wording revision.

## Deliverables

Keep one stable base name:

- `<base>-model.json`: confirmed V2 fact and view source;
- `<base>-generator.mjs`: generic renderer;
- `<base>.md`: unified facts, view mappings, assumptions, and evidence boundary;
- `<base>-preview.html`: tabbed local preview with zoom, pan, Fit, and per-view export;
- `<base>-<view-id>.svg`: editable semantic vector for each view;
- `<base>-<view-id>.png`: fixed-resolution review image for each view.

Do not create a separate rules file, duplicate relationship matrix, legacy model, migration script, or single-view compatibility artifact.

## Validation Order

Run the dependency-free pipeline in this order:

```text
node <skill-dir>/scripts/check-topology-artifacts.mjs --model <model.json> --out-dir <dir> --base <name>
node <skill-dir>/scripts/check-svg-geometry.mjs --model <model.json> --out-dir <dir> --base <name>
node <skill-dir>/scripts/check-topology-readability.mjs --model <model.json> --out-dir <dir> --base <name>
node <skill-dir>/scripts/render-svg-png.mjs --svg <base>-<view-id>.svg --out <base>-<view-id>.png
node <skill-dir>/scripts/check-topology-artifacts.mjs --model <model.json> --out-dir <dir> --base <name> --require-png
```

Use `--view <id>` for a focused recheck, but run all views before delivery.

## Artifact Check

`check-topology-artifacts.mjs` verifies:

- schema 2 only and both confirmation gates;
- a structured confirmed visual blueprint, including first-read structure, complete branches, selector evidence, current/planned resolution, semantic types, wireframe, and view estimates;
- confirmed overview mode, per-view audience level, structured narrative, directional main paths, and structured main-flow mappings;
- model integrity, view limits, main paths, status, and SVG parity;
- a reason for each `contextOnly` exception to the connectivity rule;
- one overview, up to two details, matching SVG dimensions and viewBox, and unique SVG IDs;
- each `mainFlow` ID in its view's SVG, each relationship ID in Markdown, and each view in the preview;
- required and forbidden text;
- pure grayscale or exactly one declared accent;
- no gradient, filter, shadow, glow, or undeclared color syntax;
- per-view PNG signature and dimensions when `--require-png` is used.

## Geometry Check

`check-svg-geometry.mjs` treats these as hard failures in overview and detail views:

- bounds, containment, overlaps, text fit, routes, crossings, and SVG IDs.

Routes must meet placement boundaries, traverse required devices, and avoid short terminal segments, unrelated objects, labels, long border overlaps, and shared tracks.

Straight and orthogonal routes are checked exactly. Cubic Bezier paths are sampled and always produce a visual-review warning near obstacles.

## Readability Check

`check-topology-readability.mjs` prints each view's Fit percentage and effective main/secondary font sizes.

Apply the overview limits in [style-and-layout.md](style-and-layout.md) as hard failures. Reject incomplete or disconnected main paths and missing `mainFlow` mappings.

Detail density and effective-font conditions produce warnings. Bend, detour, boundary-hugging, diagonal-stage, and axis-backtracking conditions fail when they affect a declared main-path connector and warn when they affect only a supporting connector. Undeclared crossings, invalid main paths, and low content utilization always fail.

When a check fails, fix in this order:

1. move secondary facts from the overview into a detail view;
2. aggregate only valid opposite-direction facts for the same endpoints and device path;
3. replace accepted repeated overview members with one semantic group;
4. change stage, lane, or zone placement;
5. reroute locally with fewer bends and shorter paths.

Do not reduce font size, stretch the canvas indefinitely, route along the perimeter, hide facts, or weaken thresholds.

## Regression Suite

Run after changing the model, generator, or any checker:

```text
node <skill-dir>/scripts/test-topology-skill.mjs
```

## Browser Acceptance

Serve the preview on localhost. When Playwright is available, use its dedicated profile and check:

1. every tab loads the expected view;
2. initial Fit status and effective font values are recorded;
3. 25%, 50%, and 100% zoom, pan, and Fit work;
4. per-view SVG and PNG export works and dimensions match the model;
5. text bounds, routes, arrowheads, labels, and required-device traversal are clear;
6. console errors and failed or unexpected requests are absent;
7. exported SVG content matches the generated SVG and the final PNG is visually inspected.
8. a reviewer can identify the system structure and final outcome within five seconds;
9. every main path is traceable without reading the footer;
10. actor, service, medium, storage, external system, and outcome remain distinguishable without subtitles.

Static success does not prove that the diagram communicates the intended story. Browser and PNG review remain required.

## Reporting Boundaries

Report separately:

- positioning, business model, and visual blueprint confirmed by the user;
- facts supported by code or configuration evidence;
- artifacts generated;
- artifact, geometry, and readability checks;
- Fit scale, effective font sizes, browser behavior, and PNG review;
- product integration, deployment, or field behavior not exercised.
