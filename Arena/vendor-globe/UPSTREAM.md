# Physlib Globe renderer

The viewer, geometry, styles, and inspectors in `source/components/roadmap/` and the GitHub profile pill are the Physlib Globe, written by Sabrina Pasterski and based on her PaperView explorer. The same components are also published in the Physlib website repository; this copy matches revision `e3606224e2dc9842bc0a73872079372e9889f2dc` there. The Arena modifies `RoadmapViewer.tsx`, `layout.ts`, and `roadmap-contributors.tsx` to resolve links and load the public Physlib reference map. Frontier Activity uses a separate timeline backed by Arena records. The Arena also adds the mount API and documentation pane. Upstream Globe components · Upstream GitHub profile pill · [Physlib website license](../LICENSE.physlib-website)

The homepage light and dark artwork in `public/roadmap-light.webp` and `public/roadmap-dark.webp` was rendered from this Globe on 1 December 2026 with the Physlib, PhyslibAlpha, and Unformalized layers visible. The graphic links to the interactive Globe on Activity.

The committed JavaScript and CSS bundles let the Arena run without Node.js. The JavaScript bundle includes React and React DOM 19.2.4 and Scheduler 0.27.0 under their MIT licenses. [React](LICENSE.react) · [React DOM](LICENSE.react-dom) · [Scheduler](LICENSE.scheduler)

`mountLiteralGlobe(element, { onSubject, dataUrl, sidebar })` mounts the reference map and returns `unmount()`. The `onSubject` callback reports field selections back to Arena. `sidebar` defaults to `false`, matching the official Globe page. `mountLiteralFilesystem(element)` mounts the generated Lean filesystem independently. It displays the actual navigation markup from `physlib.io/docs/navbar.html` in an isolated pane, uses the official Docs stylesheet, and opens published module pages on `physlib.io`.

From the repository root, rebuild with `node vendor-globe/build.mjs /path/to/physlib-website/web2/node_modules`. This refreshes the published link index and writes `physlib-globe.js` and `physlib-globe.css` to [`public/vendor-globe/`](../public/vendor-globe/). The browser fetches the published declaration tree directly.
