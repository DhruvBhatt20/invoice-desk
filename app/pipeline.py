"""Runs one invoice through the stages and saves progress after each, so the screen can follow along."""
import threading, time
from datetime import date
from . import checks, reader

STAGES = [("read", "Open the document"), ("extract", "Read the fields"), ("validate", "Check it's complete"), ("vendor", "Check the vendor"),
          ("duplicate", "Look for duplicates"), ("match", "Find the purchase order"), ("compare", "Compare with the PO"), ("decide", "Decide")]
_decision_lock = threading.Lock()  # one invoice at a time past extraction, so two copies can't both be approved

def new_stages(): return [dict(key=k, name=n, status="waiting", summary="", items=[], ms=None) for k, n in STAGES]

def execute(run, data, store, pause=0.0, use_ai=True):
    ref, policy = store.reference, store.reference["policy"]
    stages = {s["key"]: s for s in run["stages"]}
    class Stage:
        def __init__(s, key): s.s = stages[key]
        def __enter__(s): s.s["status"] = "running"; store.save(run); time.sleep(pause); s.t = time.perf_counter(); return s.s
        def __exit__(s, et, *_):
            s.s["ms"] = round((time.perf_counter() - s.t) * 1000)
            if et: s.s["status"] = "failed"; return
            r = {i["result"] for i in s.s["items"]}
            s.s["status"] = "stop" if "stop" in r else "flag" if "flag" in r else "pass"
            store.save(run)
    try:
        with Stage("read") as s:
            pages, text, scanned = reader.load(data, run["filename"])
            store.save_pages(run["id"], [p["image"] for p in pages])
            run["pages"], run["scanned"] = len(pages), scanned
            s["summary"] = f"{'Scan with no text layer, read with OCR' if scanned else 'Digital document with readable text'}, {len(pages)} page{'s' if len(pages) > 1 else ''}"
        with Stage("extract") as s:
            fields, why = None, None
            if use_ai:
                mime = "application/pdf" if b"%PDF-" in data[:1024] else "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"
                try: fields, run["reader"] = reader.read_with_ai(data, mime)
                except RuntimeError as e: why = str(e)
            if fields is None:
                fields, run["reader"] = reader.read_with_rules(text), "rules"
                if why: s["items"].append(checks.item("info", "Backup reader used", f"Used pattern rules because {why}."))
            run["fields"], run["boxes"] = fields, reader.locate(pages, fields)
            n = sum(fields[k] is not None and fields[k] != [] for k in reader.FIELDS)
            s["summary"] = f"{n} of {len(reader.FIELDS)} fields read by {'pattern rules' if run['reader'] == 'rules' else run['reader']}"
        if not fields["is_invoice"]:
            for k in ("validate", "vendor", "duplicate", "match", "compare"): stages[k]["status"] = "skipped"
            with Stage("decide") as s:
                note = "This doesn't look like an invoice: no invoice number or total was found."
                s["items"] = [checks.item("flag", "Document type", note, code="not_invoice")]; s["summary"] = "Needs a person"
                run["decision"] = dict(outcome="review", headline="Hold: this doesn't look like an invoice", reasons=[note], next_step="Open the document. Reject it if it was sent by mistake.", message=None)
                run["status"] = "review"
            return
        with _decision_lock:
            f, seen = fields, []
            with Stage("validate") as s: s["items"] = checks.validate(f, run["boxes"], policy, date.today()); seen += s["items"]; _sum(s, "Complete, and the numbers add up")
            with Stage("vendor") as s:
                v, s["items"] = checks.vendor(f, ref["vendors"]); seen += s["items"]; run["vendor_id"] = v and v["id"]
                _sum(s, f"{v['name']}, approved" if v else "")
            history = store.all(); old = store.replaced(history)
            # running a sample again replaces its earlier run, so demos can be repeated
            prior = [r for r in history if r["id"] != run["id"] and r["id"] not in old and not (run["sample"] and r.get("sample") == run["sample"]) and r["status"] in ("approved", "review") and r.get("fields")]
            total = lambda st: lambda no: round(sum(r["fields"]["total"] or 0 for r in prior if r["status"] == st and r.get("po_number") == no), 2)
            with Stage("duplicate") as s: s["items"] = checks.duplicates(f, v, prior, policy); seen += s["items"]; _sum(s, "Not seen before")
            with Stage("match") as s:
                p, s["items"] = checks.find_po(f, v, ref["purchase_orders"], total("approved")); seen += s["items"]; run["po_number"] = p and p["po_number"]
                _sum(s, f"Matched to {p['po_number']}" if p else "")
            with Stage("compare") as s:
                s["items"] = checks.against_po(f, p, total("approved"), total("review"), policy); seen += s["items"]; _sum(s, "Items, rates and balance agree" if p else "Skipped")
                if p:
                    run["comparison"] = checks.side_by_side(f, p, [r["fields"] for r in prior if r["status"] == "approved" and r.get("po_number") == p["po_number"]], total("review")(p["po_number"]), s["items"])
                    checks.explain_quantities(s["items"], run["comparison"])
            with Stage("decide") as s:
                before = len(seen); run["decision"] = d = checks.decide(f, v, p, seen, policy); s["items"] = seen[before:]
                s["summary"] = {"approved": "All checks passed", "review": "Needs a person", "rejected": "Rejected"}[d["outcome"]]
                run["status"] = d["outcome"]
            stages["decide"]["status"] = {"approved": "pass", "review": "flag", "rejected": "stop"}[d["outcome"]]
            store.save(run)
    except Exception as e:
        known = isinstance(e, reader.Unreadable)
        if not known: import traceback; traceback.print_exc()
        run["status"] = "failed"; run["error"] = str(e) if known else "Something went wrong while processing this file. Try again, or check the server log."
        for s in run["stages"]:
            if s["status"] == "running": s["status"] = "failed"
            elif s["status"] == "waiting": s["status"] = "skipped"
        store.save(run)

def _sum(s, ok):
    bad = [i for i in s["items"] if i["result"] in ("flag", "stop")]
    s["summary"] = (", ".join(i["label"] for i in bad) + (" needs attention" if len(bad) == 1 else " need attention")) if bad else ok
