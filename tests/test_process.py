import io, os, sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from app import pipeline, reader, checks
from app.store import Store
import make_data as md
S = Path(__file__).resolve().parents[1]/"app/samples"

@pytest.fixture(params=["sqlite"] + (["postgres"] if os.getenv("TEST_DATABASE_URL") else []))
def st(tmp_path, request):
    s = Store(tmp_path) if request.param == "sqlite" else Store(url=os.environ["TEST_DATABASE_URL"]); s.clear()
    for f in sorted(S.glob("history_*.pdf")): go(s, f.read_bytes(), f.name)
    return s
def go(s, data, name="x.pdf"):
    r = s.create(name, pipeline.new_stages()); pipeline.execute(r, data, s, use_ai=False); return s.get(r["id"])
def sample(k): return (S/f"{k}.pdf").read_bytes()
def codes(r): return {i["code"] for x in r["stages"] for i in x["items"] if i["result"] in ("flag", "stop")}

def test_history(st): assert [r["status"] for r in reversed(st.all())] == ["approved"]*4 + ["rejected"]
def test_samples(st):
    want = {"1_clean_match": ("approved", set()), "2_split_over_po": ("review", {"over_po"}), "3_resubmitted": ("review", {"near_duplicate"}),
            "4_scan_no_po": ("review", {"po_guess"}), "5_bank_changed": ("review", {"bank"})}
    for k, (status, c) in want.items():
        r = go(st, sample(k)); assert (r["status"], codes(r)) == (status, c), (k, r["decision"])
        if k == "2_split_over_po":
            d = r["decision"]; assert "7 billed, but only 4 left" in d["headline"]
            assert "20 ordered, 8 + 8 = 16 already approved, so 4 left" in d["reasons"][0] and "3 too many" in d["message"]["body"] and "₹65,490" in d["reasons"][0]
        if k == "4_scan_no_po": assert r["po_number"] == "PO-4104" and r["scanned"]
def test_same_file_twice(st):
    go(st, sample("1_clean_match")); r = go(st, sample("1_clean_match")); assert r["status"] == "rejected" and codes(r) >= {"duplicate"}
def test_wrong_rate_and_bad_po(st):
    r = go(st, md.invoice("block","V-01","SPL/9","14 Dec 2026","PO-4101",[("Corrugated cartons 12x10x8 in",1000,25)])); assert codes(r) == {"lines"}
    r = go(st, md.invoice("block","V-01","SPL/10","14 Dec 2026","PO-9999",[("Corrugated cartons 12x10x8 in",1000,21.5)])); assert codes(r) == {"po_missing"}
    r = go(st, md.invoice("block","V-01","SPL/11","14 Dec 2026","PO-4102",[("Corrugated cartons 12x10x8 in",900,21.5)])); assert codes(r) == {"po_vendor"}
def test_not_invoice_and_junk(st):
    from reportlab.pdfgen import canvas
    b = io.BytesIO(); c = canvas.Canvas(b); c.drawString(50,700,"Minutes of the quarterly meeting held at the head office in Bengaluru"); c.save()
    assert go(st, b.getvalue())["status"] == "review"
    r = go(st, b"hello"); assert r["status"] == "failed" and "PDF, PNG or JPG" in r["error"]
    assert go(st, b"%PDF-1.4 broken")["status"] == "failed"
def test_ai_answer_is_checked_against_page(st, monkeypatch):
    """If the AI invents a total, the page evidence check holds the invoice."""
    good = reader.read_with_rules(reader.load(sample("1_clean_match"), "x")[1]); bad = good | dict(total=99999.0)
    monkeypatch.setattr(reader, "read_with_ai", lambda *a: (bad, "fake"))
    r = st.create("x", pipeline.new_stages()); pipeline.execute(r, sample("1_clean_match"), st); assert {"unseen","math"} <= codes(r)
def test_sparse_ai_answer(st, monkeypatch):
    monkeypatch.setattr(reader, "read_with_ai", lambda *a: (reader.tidy({"is_invoice": True}), "fake"))
    r = st.create("x", pipeline.new_stages()); pipeline.execute(r, sample("1_clean_match"), st); assert r["status"] == "review" and "missing" in codes(r)
def test_number_likeness():
    a = lambda x, y: checks._alike(reader.norm(x), reader.norm(y))
    assert a("BL-1043","BL-1043-R") and a("BL-1O43","BL-1043") and a("BL-1034","BL-1043") and not a("NCC-2210","NCC-2247") and not a("NCC-2247","NCC-2248")
def test_ai_request_retry_and_fallback(st, monkeypatch):
    """Busy model -> retry -> second model answers. All models down -> rules reader finishes the run."""
    import json
    calls = []
    class R:
        def __init__(s, code, body=None): s.status_code, s.b = code, body
        def json(s): return s.b
    ans = reader.read_with_rules(reader.load(sample("1_clean_match"), "x")[1])
    def post(url, headers, json, timeout):
        calls.append(url); assert headers["x-goog-api-key"] == "k" and "k" not in url.split("?")[1:]
        return R(503) if "3.5-flash-lite" in url else R(200, {"candidates": [{"content": {"parts": [{"text": __import__("json").dumps(ans)}]}}]})
    monkeypatch.setenv("GEMINI_API_KEY", "k"); monkeypatch.setattr(reader.httpx, "post", post); monkeypatch.setattr(reader.time, "sleep", lambda s: None)
    r = st.create("x", pipeline.new_stages()); pipeline.execute(r, sample("1_clean_match"), st)
    assert r["status"] == "approved" and r["reader"] == "gemini-3.1-flash-lite" and len(calls) == 3
    monkeypatch.setattr(reader.httpx, "post", lambda *a, **k: R(500))
    r = st.create("x", pipeline.new_stages()); pipeline.execute(r, sample("5_bank_changed"), st)
    assert r["reader"] == "rules" and codes(r) == {"bank"} and "error 500" in r["stages"][1]["items"][0]["note"]
def test_api_guards(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path)); monkeypatch.delenv("DATABASE_URL", raising=False); monkeypatch.setenv("STAGE_PAUSE", "0")
    from fastapi.testclient import TestClient
    import app.main as m, time
    c = TestClient(m.app)
    assert c.post("/api/samples/nope/run").status_code == 404 and c.post("/api/runs", files={"file": ("a.pdf", b"")}).status_code == 400
    id = c.post("/api/samples/5_bank_changed/run").json()["id"]
    for _ in range(100):
        if (r := c.get(f"/api/runs/{id}").json())["status"] != "running": break
        time.sleep(.1)
    assert r["status"] == "review"
    assert c.post(f"/api/runs/{id}/review", json={"action": "approved", "note": " "}).status_code == 400
    assert c.post(f"/api/runs/{id}/review", json={"action": "approved", "note": "called"}).json()["status"] == "approved"
    assert c.post(f"/api/runs/{id}/review", json={"action": "rejected", "note": "x"}).status_code == 409
    assert next(p for p in c.get("/api/records").json()["purchase_orders"] if p["po_number"] == "PO-4106")["approved"] == 212400
def doc(no="SPL/77", date="15 Dec 2026", po="PO-4101", rows=(), foot=()):
    """A plain Sahyadri invoice built line by line, for layouts the sample generator doesn't make."""
    from reportlab.pdfgen import canvas
    v = md.VM["V-01"]; b = io.BytesIO(); c = canvas.Canvas(b); y = 780
    for l in [v["name"], "GSTIN: "+v["gstin"], "TAX INVOICE", no and "Invoice No: "+no, date and "Invoice Date: "+date, po and "PO Number: "+po,
              "Description Qty Rate Amount", *rows, *foot, "Account No: "+v["bank_account"], "IFSC: "+v["ifsc"]]:
        if l: c.drawString(50, y, l); y -= 18
    c.save(); return b.getvalue()
def test_guide_bundled_line(st):
    foot = ("Subtotal 98,600.00", "CGST 9% 8,874.00", "SGST 9% 8,874.00", "Total 1,16,348.00")
    r = go(st, doc(rows=["Packaging supplies as agreed 98,600.00"], foot=foot)); assert (r["status"], codes(r)) == ("approved", set()), r["decision"]
def test_guide_bundled_partial_is_held(st):
    r = go(st, doc(rows=["Packaging supplies as agreed 50,000.00"], foot=("Subtotal 50,000.00", "CGST 9% 4,500.00", "SGST 9% 4,500.00", "Total 59,000.00"))); assert codes(r) == {"lines"}
def test_guide_tax_embedded(st):
    r = go(st, doc(rows=["Corrugated cartons 12x10x8 in 4000 25.37 1,01,480.00", "BOPP packing tape 48 mm 300 49.56 14,868.00"], foot=("Total inclusive of GST 1,16,348.00",)))
    assert (r["status"], codes(r)) == ("approved", set()), r["decision"]
def test_guide_close_but_not_exact(st):
    f = lambda t: ("Subtotal "+t[0], "CGST 9% "+t[1], "SGST 9% "+t[1], "Total "+t[2])
    r = go(st, doc(rows=["Corrugated cartons 12x10x8 in 4000 21.75 87,000.00", "BOPP packing tape 48 mm 300 42.00 12,600.00"], foot=f(("99,600.00","8,964.00","1,17,528.00"))))
    assert r["status"] == "approved" and "tolerance" in str(r["stages"])
def test_guide_missing_details(st):
    rows = ["Corrugated cartons 12x10x8 in 1000 21.50 21,500.00"]; foot = ("Subtotal 21,500.00", "CGST 9% 1,935.00", "SGST 9% 1,935.00", "Total 25,370.00")
    for kw in (dict(no=None), dict(date=None)): r = go(st, doc(rows=rows, foot=foot, **kw)); assert codes(r) >= {"missing"} and r["decision"]["message"]
    assert "missing" in codes(go(st, doc(no="SPL/78", rows=rows)))
def test_sample_can_be_repeated_but_upload_cannot(st):
    for _ in range(3):
        for k, want in (("1_clean_match", "approved"), ("2_split_over_po", "review"), ("5_bank_changed", "review")):
            r = st.create(k, pipeline.new_stages(), sample=k); pipeline.execute(r, sample(k), st, use_ai=False); assert r["status"] == want
    assert len(st.replaced(st.all())) == 6
    assert codes(go(st, sample("1_clean_match"))) >= {"duplicate"}
def test_dropped_connection_and_restart(st):
    r = go(st, sample("4_scan_no_po"))
    if not st.url: pytest.skip("Postgres only")
    st.db.close(); assert st.get(r["id"])["status"] == "review"
    import psycopg
    with psycopg.connect(st.url, autocommit=True) as c: c.execute("select pg_terminate_backend(pid) from pg_stat_activity where pid <> pg_backend_pid() and datname = current_database()")
    st.save(r); again = Store(url=st.url); assert again.get(r["id"]) == st.get(r["id"]) and again.page(r["id"], 0)[:2] == b"\xff\xd8"
def test_hanging_ai_gives_up(st, monkeypatch):
    clock = [0.0]; tried = []
    def hang(url, headers, json, timeout): tried.append(url); clock[0] += timeout; raise reader.httpx.ReadTimeout("slow")
    monkeypatch.setenv("GEMINI_API_KEY", "k"); monkeypatch.setattr(reader.httpx, "post", hang); monkeypatch.setattr(reader.time, "monotonic", lambda: clock[0])
    with pytest.raises(RuntimeError): reader.read_with_ai(b"x", "application/pdf")
    assert clock[0] <= 40 and len(tried) == 2
def test_side_by_side(st):
    c = go(st, sample("2_split_over_po"))["comparison"]; r = c["rows"][0]
    assert (r["ordered"], r["before"], r["now"], r["bad_qty"]) == (20, 16, 7, True) and c["left"] == -65490 and c["over"]
    c = go(st, sample("1_clean_match"))["comparison"]; assert c["left"] == 0 or not c["over"]; assert not any(x["bad_qty"] or x["bad_rate"] for x in c["rows"])
    c = go(st, sample("4_scan_no_po"))["comparison"]; assert c["suggested"] and c["po_number"] == "PO-4104"
    c = go(st, doc(no="SPL/90", rows=["Packaging supplies as agreed 50,000.00"], foot=("Subtotal 50,000.00", "CGST 9% 4,500.00", "SGST 9% 4,500.00", "Total 59,000.00")))["comparison"]; assert c["rows"][-1]["ordered"] is None
