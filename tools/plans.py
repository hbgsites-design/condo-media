"""Floor plans published only as PDFs -> PNG images hosted in the public repo hbgsites-design/condo-media.

    python -m engine.plans jobs  <run dir> <jobs.json>      models whose floor plan is only a PDF (models + review_models)
    python engine/plans.py render <jobs.json> <repo dir>    in condo-media's Actions: download, pick the page, render PNGs;
                                                            writes <repo dir>/done.json {model_id: path} and skipped.json
    python -m engine.plans apply <run dir> <done.json>      put each image first in model_floorplans (the PDF is kept)

The render step runs in condo-media's own workflow (its GITHUB_TOKEN can push there; this repo stays private), so this
file uses only the standard library plus poppler (pdftotext, pdftoppm). A brochure shared by several models gives each
model the page that names it and no other model; with no such page the model is skipped, never guessed.
"""
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

RAW = "https://raw.githubusercontent.com/hbgsites-design/condo-media/main/"
WIDTH = 1600  # px; floor-plan line work stays readable, files stay small


def _split(cell):
    return [u.strip() for u in (cell or "").split(", ") if u.strip()]


def _is_pdf(u):
    return u.lower().split("?")[0].split("#")[0].endswith(".pdf")


def todo(models):
    users = {}
    for x in models:
        for u in _split(x.get("model_floorplans")):
            if _is_pdf(u):
                users.setdefault(u, []).append(x)
    jobs = []
    for x in models:
        urls = _split(x.get("model_floorplans"))
        pdfs = [u for u in urls if _is_pdf(u)]
        if not pdfs or len(pdfs) != len(urls):  # no PDF, or an image is already there
            continue
        pdf = pdfs[0]
        sharers = [y for y in users[pdf] if y["model_id"] != x["model_id"]]
        jobs.append({"model_id": x["model_id"], "building_id": x["building_id"], "model_name": x.get("model_name", ""),
                     "pdf": pdf, "path": f"plans/{x['building_id']}/{x['model_id']}.png", "shared": bool(sharers),
                     "others": [y.get("model_name", "") for y in sharers]})
    return jobs


def _norm(s):
    return " " + re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip() + " "


def _names(name):
    """The model name and, for "Residence A"-style names, the forms brochures use ("Unit A", "Residence A")."""
    n = _norm(name).strip()
    forms = {n}
    m = re.match(r"^(residence|residences|unit|model|plan|type|line|res)\s+(.+)$", n)
    if m:
        forms |= {f"{w} {m.group(2)}" for w in ("residence", "unit", "model", "plan", "type", "line", "res")}
    return [f" {f} " for f in forms if f]


def _has(page, name):
    p = _norm(page)
    return any(f in p for f in _names(name))


def pick_page(pages, name, others, shared):
    hits = [i for i, p in enumerate(pages) if _has(p, name)]
    if not shared:
        return hits[0] if hits else (0 if pages else None)
    alone = [i for i in hits if not any(_has(pages[i], o) for o in others if _norm(o) != _norm(name))]
    return alone[0] if alone else None


def apply(models, done):
    out = []
    for x in models:
        x = dict(x)
        path = done.get(x.get("model_id"))
        if path:
            url = RAW + path
            urls = _split(x.get("model_floorplans"))
            if url not in urls:
                x["model_floorplans"] = ", ".join([url] + urls)
                srcs = _split(x.get("model_floorplans_source"))
                x["model_floorplans_source"] = ", ".join(srcs + ([] if "render" in srcs else ["render"]))
        out.append(x)
    return out


# ---- render (runs in condo-media's Actions) ----

def _fetch(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (condo-media floor-plan renderer)"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as fh:
        fh.write(r.read())


def _pages(pdf):
    txt = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, timeout=120).stdout
    return txt.split("\f")[:-1] or [txt]


def render(jobs, repo):
    repo = Path(repo)
    done_p = repo / "done.json"
    done = json.loads(done_p.read_text()) if done_p.exists() else {}
    skipped, by_pdf = [], {}
    for j in jobs:
        if done.get(j["model_id"]) == j["path"] and (repo / j["path"]).exists():
            continue
        by_pdf.setdefault(j["pdf"], []).append(j)
    with tempfile.TemporaryDirectory() as tmp:
        for n, (url, js) in enumerate(by_pdf.items()):
            pdf = Path(tmp) / f"{n}.pdf"
            try:
                _fetch(url, pdf)
                pages = _pages(pdf)
            except Exception as e:  # noqa: BLE001 - one bad PDF never stops the batch
                skipped += [{"model_id": j["model_id"], "pdf": url, "why": f"download: {e}"[:200]} for j in js]
                continue
            for j in js:
                p = pick_page(pages, j["model_name"], j["others"], j["shared"])
                if p is None:
                    skipped.append({"model_id": j["model_id"], "pdf": url, "why": "no page names this model"})
                    continue
                out = repo / j["path"]
                out.parent.mkdir(parents=True, exist_ok=True)
                r = subprocess.run(["pdftoppm", "-png", "-f", str(p + 1), "-l", str(p + 1), "-scale-to", str(WIDTH),
                                    "-singlefile", str(pdf), str(out.with_suffix(""))], capture_output=True, timeout=180)
                if r.returncode or not out.exists():
                    skipped.append({"model_id": j["model_id"], "pdf": url, "why": "render failed"})
                    continue
                done[j["model_id"]] = j["path"]
            print(f"{n + 1}/{len(by_pdf)}", flush=True)
    done_p.write_text(json.dumps(done, indent=0, sort_keys=True))
    (repo / "skipped.json").write_text(json.dumps(skipped, indent=0))
    print("rendered", len(done), "skipped", len(skipped))


def main(argv):
    cmd, *rest = argv
    if cmd == "render":
        render(json.loads(Path(rest[0]).read_text()), rest[1])
        return
    from .schema import MODEL_COLUMNS
    from .store import load_rows, save_rows
    run = rest[0]
    names = ("models", "review_models")
    if cmd == "jobs":
        jobs = [j for n in names for j in todo(load_rows(run, n))]
        Path(rest[1]).write_text(json.dumps(jobs, indent=0))
        print(len(jobs), "models,", len({j["pdf"] for j in jobs}), "PDFs,", sum(j["shared"] for j in jobs), "on shared brochures")
    elif cmd == "apply":
        done = json.loads(Path(rest[1]).read_text())
        for n in names:
            rows = load_rows(run, n)
            new = apply(rows, done)
            save_rows(run, n, new, MODEL_COLUMNS)
            print(n, sum(a != b for a, b in zip(rows, new)), "models got an image")


if __name__ == "__main__":
    main(sys.argv[1:])
