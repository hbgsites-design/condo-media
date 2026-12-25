# condo-media

Public images for pre-constructioncondos.com: floor plans that developers publish only as PDFs, rendered to PNG.
Paths: `plans/<building_id>/<model_id>.png` (ids from the sheet "Florida Pre-Construction Condos (Claude)").

Filled by `tools/plans.py` (a copy of `engine/plans.py` from the private scraper repo) and `jobs.json`, which Claude
pushes after a scraper run. The **Render floor plans** workflow runs only when started by hand.
`done.json` maps model ids to their image; `skipped.json` lists models whose page could not be picked or whose PDF failed.
