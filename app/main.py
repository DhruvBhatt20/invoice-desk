import os, threading, time
from pathlib import Path
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from . import pipeline
from .store import Store

HERE = Path(__file__).parent
MAX_BYTES = 10 * 1024 * 1024
PAUSE = float(os.getenv("STAGE_PAUSE", "0.45"))  # short gap before each stage so people can follow it; 0 for full speed
SAMPLES = [
    ("1_clean_match", "Clean match", "Everything agrees with the PO"),
    ("5_bank_changed", "Changed bank account", "Matches the PO, but asks to be paid elsewhere"),
    ("3_resubmitted", "Resubmitted invoice", "Same bill, slightly different number"),
    ("2_split_over_po", "Split PO goes over", "Third invoice on one PO, and the balance runs out"),
    ("4_scan_no_po", "Scan with no PO number", "Image only, so the PO has to be worked out"),
]
store, slots, seeding = Store(), threading.BoundedSemaphore(4), threading.Lock()
app = FastAPI(title="Invoice Desk", docs_url=None, redoc_url=None)

def seed():
    """History the edge cases depend on. Each one goes through the real pipeline, using the rules reader."""
    with seeding:
        for f in sorted((HERE / "samples").glob("history_*.pdf")):
            pipeline.execute(store.create(f.name.split("_", 2)[2], pipeline.new_stages(), True), f.read_bytes(), store, use_ai=False)
if not store.all(): threading.Thread(target=seed, daemon=True).start()

def start(name, data, sample=None):
    if not slots.acquire(blocking=False): raise HTTPException(429, "Four invoices are already running. Try again in a few seconds.")
    run = store.create(name, pipeline.new_stages(), sample=sample)
    def work():
        try:
            with seeding: pass  # wait for history if the server has only just started
            pipeline.execute(run, data, store, PAUSE)
        finally: slots.release()
    threading.Thread(target=work, daemon=True).start()
    return {"id": run["id"]}

def need(id):
    r = store.get(id)
    if not r: raise HTTPException(404, "This run doesn't exist. The demo may have been reset.")
    return r

@app.post("/api/runs")
def upload(file: UploadFile = File(...)):
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES: raise HTTPException(413, "This file is over 10 MB. Upload a smaller copy.")
    if not data: raise HTTPException(400, "This file is empty.")
    return start(Path(file.filename or "invoice").name, data)

@app.get("/api/samples")
def samples(): return [dict(key=k, name=n, about=a) for k, n, a in SAMPLES]
def sample_path(key):
    if key not in {k for k, _, _ in SAMPLES}: raise HTTPException(404, "No such sample.")
    return HERE / "samples" / f"{key}.pdf"
@app.post("/api/samples/{key}/run")
def run_sample(key: str): return start(f"{key[2:]}.pdf", sample_path(key).read_bytes(), key)
@app.get("/api/samples/{key}.pdf")
def sample_file(key: str): return FileResponse(sample_path(key), media_type="application/pdf")

@app.get("/api/runs")
def runs():
    names = {v["id"]: v["name"] for v in store.reference["vendors"]}
    out, rows = [], store.all(); old = store.replaced(rows)
    for r in rows:
        f = r["fields"] or {}
        out.append(dict(id=r["id"], created=r["created"], filename=r["filename"], seeded=r["seeded"], replaced=r["id"] in old, status=r["status"], human=r["human"], po_number=r["po_number"],
            vendor=names.get(r["vendor_id"]) or f.get("vendor_name"), invoice_number=f.get("invoice_number"), total=f.get("total"),
            headline=(r["decision"] or {}).get("headline") or r["error"], ms=sum(s["ms"] or 0 for s in r["stages"])))
    return out
@app.get("/api/runs/{id}")
def run(id: str): return need(id)
@app.get("/api/runs/{id}/page/{n}.jpg")
def page(id: str, n: int):
    p = store.page(id, n)
    if not p: raise HTTPException(404)
    return Response(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})

class Review(BaseModel): action: str; note: str = ""
@app.post("/api/runs/{id}/review")
def review(id: str, body: Review):
    if body.action not in ("approved", "rejected"): raise HTTPException(400, "Choose approve or reject.")
    if not body.note.strip(): raise HTTPException(400, "Add a short reason. It becomes part of the record.")
    with pipeline._decision_lock:
        r = need(id)
        if r["status"] != "review": raise HTTPException(409, "This invoice is not waiting for review.")
        if body.action == "approved" and not (r["vendor_id"] and r["fields"] and r["fields"]["total"]): raise HTTPException(409, "This can't be approved without a known vendor and a total. Reject it and ask for a new copy.")
        r["status"], r["human"] = body.action, dict(action=body.action, note=body.note.strip()[:500], at=time.time())
        store.save(r)
    return r

@app.get("/api/records")
def records():
    ref, rs = store.reference, store.all(); old = store.replaced(rs); rs = [r for r in rs if r["id"] not in old]
    used = lambda no, st: round(sum(r["fields"]["total"] or 0 for r in rs if r["fields"] and r["status"] == st and r["po_number"] == no), 2)
    return dict(buyer=ref["buyer"], policy=ref["policy"], vendors=ref["vendors"], ai=bool(os.getenv("GEMINI_API_KEY", "").strip()),
                purchase_orders=[p | dict(approved=used(p["po_number"], "approved"), waiting=used(p["po_number"], "review")) for p in ref["purchase_orders"]])
@app.post("/api/reset")
def reset():
    if any(r["status"] == "running" for r in store.all()): raise HTTPException(409, "An invoice is still running. Reset when it finishes.")
    store.clear(); seed(); return {"ok": True}
@app.api_route("/healthz", methods=["GET", "HEAD"])  # uptime monitors often send HEAD; this never touches the database
def health(): return {"ok": True}
app.mount("/", StaticFiles(directory=HERE / "static", html=True))
