# xammer_site_export

Regenerates the Phase 1 page markup of `xammer_website_core` and the ported
stylesheets of `theme_xammer` from the live React site.

The React app has no server-side rendering and its `node_modules` is not
installable here (npm registry unreachable), so the markup is taken from the
rendered DOM in headless Chrome.

| Step | Command | Output |
|---|---|---|
| 1. Capture | `node capture.mjs` (Node 22+, Google Chrome) | `capture/pages.json`, `capture/extras.json` (git-ignored) |
| 2. Build | `<odoo venv>/bin/python build.py [--react ../../../Xammer.com]` | `xammer_website_core/views/pages/*.xml`, `xammer_website_core/data/pages.json`, `theme_xammer/views/xm_chrome.xml`, `theme_xammer/static/src/css/10_..52_*.css` |
| 3. Upgrade | `odoo-bin -u theme_xammer,xammer_website_core` | |
| 4. Compare (optional) | `node compare.mjs --odoo http://localhost:8070 [--width 390] [--theme light]` | `screens/<width>-<theme>/*.{live,odoo}.png` and page-height diff |

What `build.py` changes in the captured markup:

- Renames classes that clash with Bootstrap/Odoo CSS (`badge`, `btn-primary`,
  `btn-secondary`, `container`, `divider`, `navbar` become `xm-*`), in the markup and the CSS.
- Removes the "visible" state classes (re-added by the theme JS on scroll),
  React-only attributes (`data-discover`) and SVG `xmlns`.
- Adds the collapsed contact FAQ answers (from `ContactPage.jsx`), marks the
  contact and newsletter forms as visual-only, makes the footer year dynamic and
  the active navbar link server-side.

Files `00_fonts.css`, `01_compat.css` and `99_theme.css` are hand-written and kept.
`routes.txt` is the list of the 58 live routes.
