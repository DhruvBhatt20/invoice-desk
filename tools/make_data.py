"""Builds the fictional vendor list, PO register and sample invoices. Run: python tools/make_data.py"""
import io, json, random
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.lib.colors import HexColor
import pypdfium2 as pdfium
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[1] / "app"
W, H = A4
CH = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

def gstin(state, pan):
    s = f"{state}{pan}1Z"
    t = 0
    for i, c in enumerate(s):
        p = CH.index(c) * (2 if i % 2 else 1)
        t += p // 36 + p % 36
    return s + CH[(36 - t % 36) % 36]

BUYER = {"name": "Kestrel Kitchens Pvt Ltd", "address": "14 Foundry Lane, Peenya, Bengaluru 560058", "gstin": gstin("29", "AAACK0001K")}
V = [
 dict(id="V-01", name="Sahyadri Packaging Pvt Ltd", gstin=gstin("29","AAACS0002S"), bank_account="50200011223344", ifsc="DEMO0000101", email="accounts@sahyadri-packaging.example", phone="080 5550 0101", status="approved"),
 dict(id="V-02", name="Nilgiri Cold Chain Logistics", gstin=gstin("33","AAAFN0003N"), bank_account="918020033445566", ifsc="DEMO0000202", email="billing@nilgiri-coldchain.example", phone="0422 555 0102", status="approved"),
 dict(id="V-03", name="Brightline Office Supplies", gstin=gstin("29","AAAFB0004B"), bank_account="37788990011", ifsc="DEMO0000303", email="ar@brightline-office.example", phone="080 5550 0103", status="approved"),
 dict(id="V-04", name="Tungabhadra Fabricators", gstin=gstin("29","AAAFT0005T"), bank_account="64120009988776", ifsc="DEMO0000404", email="office@tungabhadra-fab.example", phone="08394 555 104", status="approved"),
 dict(id="V-05", name="Coral Bay Software LLP", gstin=gstin("27","AAAFC0006C"), bank_account="000405112233", ifsc="DEMO0000505", email="finance@coralbay-software.example", phone="022 5550 0105", status="approved"),
 dict(id="V-06", name="Zenith Trade Links", gstin=gstin("29","AAAFZ0007Z"), bank_account="11223300998", ifsc="DEMO0000606", email="sales@zenith-tradelinks.example", phone="080 5550 0106", status="blocked", note="Blocked in Sept 2026 after failed compliance review"),
]
def po(no, vid, date, lines, status="open"):
    sub = sum(q*r for _,q,r in lines)
    return dict(po_number=no, vendor_id=vid, date=date, status=status, tax_rate=18,
      lines=[dict(description=d, qty=q, rate=r) for d,q,r in lines], subtotal=sub, total=round(sub*1.18,2))
P = [
 po("PO-4098","V-01","2026-10-05",[("Printed cartons 10x8x6 in",3000,18)]),
 po("PO-4101","V-01","2026-11-18",[("Corrugated cartons 12x10x8 in",4000,21.5),("BOPP packing tape 48 mm",300,42)]),
 po("PO-4102","V-02","2026-10-01",[("Refrigerated freight Bengaluru to Chennai",20,18500)]),
 po("PO-4103","V-03","2026-11-10",[("A4 copier paper 75 gsm, box",60,1450),("Toner cartridge TN-2365",12,2150)]),
 po("PO-4104","V-04","2026-11-20",[("SS 304 prep table 6 ft",8,16500),("Wall shelf SS 304 4 ft",16,3200)]),
 po("PO-4105","V-04","2026-11-25",[("Exhaust hood 8 ft with filters",3,42000)]),
 po("PO-4106","V-05","2026-09-15",[("Inventory software annual licence",25,7200)]),
]
VM = {v["id"]: v for v in V}
rs = lambda x: (lambda s: s)(indian(x))
def indian(x):
    a, b = f"{x:.2f}".split("."); 
    if len(a) > 3:
        h, t = a[:-3], a[-3:]; g = []
        while h: g.insert(0, h[-2:]); h = h[:-2]
        a = ",".join(g) + "," + t
    return f"{a}.{b}"

def invoice(style, vid, no, date, pono, lines, bank=None, note=None, tax_label="split"):
    v = VM[vid]; buf = io.BytesIO(); c = canvas.Canvas(buf, pagesize=A4); c.setTitle("Tax invoice")
    acct = bank or v["bank_account"]
    sub = sum(q*r for _,q,r in lines); tax = round(sub*.18,2); total = round(sub+tax,2)
    font, bold, ink, L = {"block":("Helvetica","Helvetica-Bold","#15405E",50),"serif":("Times-Roman","Times-Bold","#222222",60),
      "bar":("Helvetica","Helvetica-Bold","#6B2A5B",45),"typed":("Courier","Courier-Bold","#111111",50),"tech":("Helvetica","Helvetica-Bold","#0B6E69",55)}[style]
    R = W-L; ink = HexColor(ink)
    def t(x,y,s,sz=9.5,b=False,col="#222222",right=False):
        c.setFont(bold if b else font, sz); c.setFillColor(col if not isinstance(col,str) else HexColor(col))
        (c.drawRightString if right else c.drawString)(x,y,s)
    if style=="bar": c.setFillColor(ink); c.rect(0,H-14,W,14,fill=1,stroke=0)
    t(L,H-60,v["name"],18 if style!="typed" else 15,True,ink)
    t(L,H-76,f"GSTIN: {v['gstin']}"); t(L,H-90,f"{v['email']}  {v['phone']}")
    t(L,H-122,{"block":"TAX INVOICE","serif":"Invoice","bar":"TAX INVOICE","typed":"TAX INVOICE","tech":"Invoice"}[style],13,True)
    lab = {"block":("Invoice No:","Invoice Date:","PO Number:"),"serif":("Bill No.","Dated","Your Order Ref:"),"bar":("Invoice #","Date:","P.O. No:"),
           "typed":("Bill No:","Date:",""),"tech":("Invoice number:","Invoice date:","Purchase order:")}[style]
    t(L,H-142,f"{lab[0]} {no}"); t(L,H-157,f"{lab[1]} {date}")
    if pono: t(L,H-172,f"{lab[2]} {pono}")
    y=H-205; t(L,y,"Bill to",b=True); t(L,y-14,BUYER["name"]); t(L,y-27,BUYER["address"]); t(L,y-40,f"Buyer GSTIN {BUYER['gstin']}")
    y-=78; 
    if style in("block","tech","bar"): c.setFillColor(ink); c.rect(L-6,y-6,R-L+12,20,fill=1,stroke=0); hc="#FFFFFF"
    else: c.setStrokeColor(ink); c.line(L,y-6,R,y-6); hc="#222222"
    xs=(R-190,R-95,R)
    t(L,y,"Description",b=True,col=hc)
    for x,s in zip(xs,("Qty","Rate","Amount")): t(x,y,s,b=True,col=hc,right=True)
    for d,q,r in lines:
        y-=22; t(L,y,d); t(xs[0],y,str(q),right=True); t(xs[1],y,indian(r),right=True); t(xs[2],y,indian(q*r),right=True)
    y-=16; c.setStrokeColor(HexColor("#999999")); c.line(L,y,R,y); y-=18
    def row(a,b_,big=False):
        nonlocal y; t(R-110,y,a,11 if big else 9.5,big,right=True); t(R,y,b_,11 if big else 9.5,big,right=True); y-=17
    row("Subtotal",indian(sub))
    if v["gstin"][:2]=="29": row("CGST 9%",indian(tax/2)); row("SGST 9%",indian(tax/2))
    else: row("IGST 18%",indian(tax))
    y-=3; row({"serif":"Amount Due (INR)","typed":"Grand Total Rs."}.get(style,"Total (INR)"),indian(total),True)
    y-=26; t(L,y,"Bank details",b=True); t(L,y-14,f"Account No: {acct}"); t(L,y-27,f"IFSC: {v['ifsc']}")
    if note: t(L,y-52,note)
    t(L,46,"Sample document for a software demo. All companies are fictional.",7.5,col="#777777")
    c.save(); return buf.getvalue()

def scan(pdf):
    """Turn a clean PDF into a photographed-looking, image-only PDF."""
    im = pdfium.PdfDocument(pdf)[0].render(scale=200/72).to_pil().convert("L")
    im = im.rotate(0.7, fillcolor=250, resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(.7))
    rnd = random.Random(4); noise = Image.effect_noise(im.size, 22)
    im = Image.blend(im, noise, .10).point(lambda p: min(255,int(p*1.04)))
    j = io.BytesIO(); im.save(j,"JPEG",quality=72); j.seek(0)
    b = io.BytesIO(); c = canvas.Canvas(b,pagesize=A4); c.drawImage(ImageReader(j),0,0,W,H); c.save(); return b.getvalue()

S = ROOT/"samples"
FREIGHT="Refrigerated freight Bengaluru to Chennai"
files = {
 "history_1_sahyadri": invoice("block","V-01","SPL/26-27/0388","02 Nov 2026","PO-4098",[("Printed cartons 10x8x6 in",3000,18)]),
 "history_2_nilgiri": invoice("serif","V-02","NCC-2210","31 Oct 2026","PO-4102",[(FREIGHT,8,18500)]),
 "history_3_nilgiri": invoice("serif","V-02","NCC-2247","30 Nov 2026","PO-4102",[(FREIGHT,8,18500)]),
 "history_4_brightline": invoice("bar","V-03","BL-1043","03/12/2026","PO-4103",[("A4 copier paper 75 gsm, box",30,1450),("Toner cartridge TN-2365",6,2150)]),
 "history_5_zenith": invoice("block","V-06","ZTL-778","08 Dec 2026",None,[("Assorted kitchen fittings",1,64000)]),
 "1_clean_match": invoice("block","V-01","SPL/26-27/0431","14 Dec 2026","PO-4101",[("Corrugated cartons 12x10x8 in",4000,21.5),("BOPP packing tape 48 mm",300,42)]),
 "2_split_over_po": invoice("serif","V-02","NCC-2291","20 Dec 2026","PO-4102",[(FREIGHT,7,18500)]),
 "3_resubmitted": invoice("bar","V-03","BL-1043-R","17/12/2026","PO-4103",[("A4 copier paper 75 gsm, box",30,1450),("Toner cartridge TN-2365",6,2150)]),
 "4_scan_no_po": scan(invoice("typed","V-04","TF-0912","16/12/2026",None,[("SS 304 prep table 6 ft",8,16500),("Wall shelf SS 304 4 ft",16,3200)])),
 "5_bank_changed": invoice("tech","V-05","CB-2026-118","15 Dec 2026","PO-4106",[("Inventory software annual licence",25,7200)],bank="778899001122",note="Please note our new bank account and use it for all payments from this invoice onwards."),
}
for k,b in files.items(): (S/f"{k}.pdf").write_bytes(b)
json.dump(dict(buyer=BUYER,vendors=V,purchase_orders=P,policy=dict(tolerance_pct=2,tolerance_cap=2000,auto_approve_limit=500000,max_age_days=180,near_duplicate_days=45)),
  open(ROOT/"data/reference.json","w"),indent=1)
