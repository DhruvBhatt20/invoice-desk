"""Every rule that can approve, hold or reject an invoice. Plain code, no AI, so each result can be explained and repeated.

A check returns {label, result, note, field, code}. result: pass, info, flag (a person must look) or stop (reject).
"""
import re
from datetime import date
from difflib import SequenceMatcher
from .reader import gstin_ok, norm

def inr(x):
    s = f"{abs(x):.2f}"; a, b = s.split(".")
    if len(a) > 3:
        h, t, g = a[:-3], a[-3:], []
        while h: g.insert(0, h[-2:]); h = h[:-2]
        a = ",".join(g) + "," + t
    return ("-" if x < 0 else "") + "₹" + a + ("" if b == "00" else "." + b)

def item(result, label, note, field=None, code=None): return dict(result=result, label=label, note=note, field=field, code=code)
def day(s): d = date.fromisoformat(s); return f"{d.day} {d:%b %Y}"
def tolerance(amount, policy): return min(amount * policy["tolerance_pct"] / 100, policy["tolerance_cap"])

def similar(a, b):
    ta, tb = [set(re.findall(r"[a-z0-9]+", s.lower())) for s in (a, b)]
    if not ta or not tb: return 0
    return max(len(ta & tb) / len(ta | tb), SequenceMatcher(None, a.lower(), b.lower()).ratio())

# 1. Is the invoice complete and consistent?
def validate(f, evidence, policy, today):
    out = []
    names = dict(invoice_number="invoice number", invoice_date="invoice date", total="total")
    missing = [n for k, n in names.items() if f.get(k) is None]
    if missing: out.append(item("flag", "Required details", f"Missing or unreadable: {', '.join(missing)}.", code="missing"))
    else: out.append(item("pass", "Required details", "Invoice number, date and total are all present.", "invoice_number"))
    unseen = [n for k, n in {**names, "bank_account": "bank account"}.items() if f.get(k) is not None and k not in evidence]
    if unseen: out.append(item("flag", "Values found on the page", f"Couldn't find the {', '.join(unseen)} at a specific place on the page. A person should confirm it.", code="unseen"))
    else: out.append(item("pass", "Values found on the page", "Key values were located on the document itself.", "total"))
    li, sub, tax, tot = f["line_items"], f.get("subtotal"), f.get("tax"), f.get("total")
    if tot is not None and tot <= 0: out.append(item("flag", "Amount", "The total is zero or negative. This may be a credit note.", "total", "amount"))
    bad = [l for l in li if None not in (l["qty"], l["rate"], l["amount"]) and abs(l["qty"]*l["rate"] - l["amount"]) > 1]
    sums = [l["amount"] for l in li]
    if bad: out.append(item("flag", "Line arithmetic", f"“{bad[0]['description']}”: {bad[0]['qty']:g} × {inr(bad[0]['rate'])} is not {inr(bad[0]['amount'])}.", code="math"))
    elif li and None not in sums and sub is not None and abs(sum(sums) - sub) > 1:
        out.append(item("flag", "Line arithmetic", f"Lines add up to {inr(sum(sums))}, but the subtotal says {inr(sub)}.", "subtotal", "math"))
    elif li: out.append(item("pass", "Line arithmetic", f"{len(li)} line{'s' if len(li) > 1 else ''} checked.", "subtotal"))
    else: out.append(item("info", "Line arithmetic", "No itemised lines, so only the totals are checked."))
    if None not in (sub, tax, tot):
        ok = abs(sub + tax - tot) <= 1
        out.append(item("pass" if ok else "flag", "Tax and total", f"{inr(sub)} + {inr(tax)} tax " + (f"= {inr(tot)}." if ok else f"is {inr(sub+tax)}, but the invoice asks for {inr(tot)}."), "total", None if ok else "math"))
    elif tot is not None and li and None not in sums and sub is None and tax is None and abs(sum(sums) - tot) > 1:
        out.append(item("flag", "Tax and total", f"Lines add up to {inr(sum(sums))}, but the total says {inr(tot)} and no tax is shown.", "total", "math"))
    elif tot is not None: out.append(item("info", "Tax and total", "Tax isn't shown separately, so the total is compared directly.", "total"))
    if f.get("currency") and f["currency"].upper() not in ("INR", "RS", "RS.", "₹"):
        out.append(item("flag", "Currency", f"Invoice is in {f['currency']}. Purchase orders are in INR.", code="currency"))
    if f.get("invoice_date"):
        age = (today - date.fromisoformat(f["invoice_date"])).days
        if age < -1: out.append(item("flag", "Invoice date", f"{day(f['invoice_date'])} is in the future.", "invoice_date", "date"))
        elif age > policy["max_age_days"]: out.append(item("flag", "Invoice date", f"{age} days old. The limit is {policy['max_age_days']}.", "invoice_date", "date"))
        else: out.append(item("pass", "Invoice date", f"{day(f['invoice_date'])} is within the {policy['max_age_days']}-day limit.", "invoice_date"))
    return out

# 2. Do we know this vendor, and are the payment details unchanged?
def vendor(f, vendors):
    g, name = f.get("vendor_gstin"), f.get("vendor_name") or ""
    clean = lambda s: re.sub(r"\b(pvt|private|ltd|limited|llp|inc)\b\.?", "", s.lower()).strip()
    v = next((v for v in vendors if g and v["gstin"] == g), None)
    best = max(vendors, key=lambda x: similar(clean(name), clean(x["name"])))
    score = similar(clean(name), clean(best["name"]))
    out = []
    if v:
        out.append(item("pass", "Vendor", f"Tax ID matches {v['name']}.", "vendor_gstin"))
        if name and similar(clean(name), clean(v["name"])) < .6:
            out.append(item("flag", "Vendor name", f"Tax ID belongs to {v['name']}, but the invoice is from “{name}”.", "vendor_name", "vendor"))
    elif score >= .85:
        v = best
        if g:
            why = "" if gstin_ok(g) else " It also fails the GSTIN checksum."
            out.append(item("flag", "Vendor", f"Name matches {v['name']}, but tax ID {g} is not the one on file.{why}", "vendor_gstin", "vendor"))
        elif norm(f.get("bank_account")) == v["bank_account"]: out.append(item("pass", "Vendor", f"No readable tax ID, but both the name and bank account match {v['name']}.", "vendor_name"))
        else: out.append(item("flag", "Vendor", f"Name matches {v['name']}, but there is no tax ID to confirm it.", "vendor_name", "vendor"))
    else:
        out.append(item("flag", "Vendor", f"“{name or 'Unknown'}” is not in the vendor list. It must be onboarded before it can be paid.", "vendor_name", "unknown_vendor"))
        return None, out
    if v["status"] == "blocked":
        out.append(item("stop", "Vendor status", v.get("note") or "This vendor is blocked.", "vendor_name", "blocked"))
    else: out.append(item("pass", "Vendor status", "Approved vendor."))
    acct, ifsc = norm(f.get("bank_account")), norm(f.get("ifsc"))
    if acct and acct != v["bank_account"] or ifsc and ifsc != v["ifsc"]:
        out.append(item("flag", "Bank details", f"Invoice asks for payment to account ending {acct[-4:] or '?'}. The account on file ends {v['bank_account'][-4:]}. Changed bank details are a common sign of payment fraud.", "bank_account", "bank"))
    elif acct: out.append(item("pass", "Bank details", f"Account ending {acct[-4:]} matches the one on file.", "bank_account"))
    else: out.append(item("info", "Bank details", "None on the invoice. Payment would go to the account on file."))
    return v, out

# 3. Have we seen this invoice before?
def _alike(a, b):
    """Same invoice under a tweaked number: a suffix or prefix added, look-alike characters, or swapped digits."""
    m = str.maketrans("OISB", "0158"); x, y = a.translate(m), b.translate(m)
    short, long_ = sorted((x, y), key=len)
    return x == y or (len(short) >= 4 and len(long_) - len(short) <= 3 and (long_.startswith(short) or long_.endswith(short))) or (len(x) == len(y) and sorted(x) == sorted(y))

def duplicates(f, v, prior, policy):
    """prior: earlier runs from any vendor that were approved or are still waiting for review."""
    if not v: return [item("info", "Duplicate check", "Needs a known vendor, so it was skipped.")]
    no = norm(f.get("invoice_number")); same = [r for r in prior if r["vendor_id"] == v["id"]]
    for r in same:
        if no and norm(r["fields"]["invoice_number"]) == no:
            state = "already approved" if r["status"] == "approved" else "already waiting for review"
            return [item("stop", "Duplicate check", f"Invoice {f['invoice_number']} from {v['name']} is {state}.", "invoice_number", "duplicate") | {"run": r["id"]}]
    for r in same:
        p = r["fields"]
        if None in (f.get("total"), p.get("total")) or abs(f["total"] - p["total"]) > 1: continue
        gap = abs((date.fromisoformat(f["invoice_date"]) - date.fromisoformat(p["invoice_date"])).days) if f.get("invoice_date") and p.get("invoice_date") else None
        if (gap is None or gap <= policy["near_duplicate_days"]) and (not no or not p["invoice_number"] or _alike(no, norm(p["invoice_number"])) or gap == 0):
            return [item("flag", "Duplicate check", f"Looks like {p['invoice_number']} sent again: same vendor, same {inr(f['total'])}, "
                         f"{'similar number' if no else 'no invoice number'}" + (f", {gap} days apart." if gap is not None else "."), "invoice_number", "near_duplicate") | {"run": r["id"], "other": p["invoice_number"]}]
    return [item("pass", "Duplicate check", f"Compared with {len(same)} earlier invoice{'' if len(same) == 1 else 's'} from this vendor.", "invoice_number")]

# 4. Which purchase order does it belong to?
def find_po(f, v, pos, billed):
    ref = norm(f.get("po_number"))
    if ref:
        p = next((p for p in pos if norm(p["po_number"]) == ref), None)
        if not p: return None, [item("flag", "Purchase order", f"{f['po_number']} is not in the PO register.", "po_number", "po_missing")]
        if v and p["vendor_id"] != v["id"]:
            return None, [item("flag", "Purchase order", f"{p['po_number']} was issued to a different vendor.", "po_number", "po_vendor")]
        if p["status"] != "open": return p, [item("flag", "Purchase order", f"{p['po_number']} is closed.", "po_number", "po_closed")]
        return p, [item("pass", "Purchase order", f"{p['po_number']} is printed on the invoice and is open.", "po_number")]
    if not v: return None, [item("flag", "Purchase order", "No PO number, and no known vendor to search by.", code="po_missing")]
    scored = []
    for p in pos:
        if p["vendor_id"] != v["id"] or p["status"] != "open": continue
        left = p["total"] - billed(p["po_number"])
        if left <= 1: continue
        hits = [max(p["lines"], key=lambda q: similar(l["description"], q["description"])) for l in f["line_items"]]
        desc = sum(similar(l["description"], q["description"]) for l, q in zip(f["line_items"], hits)) / len(hits) if hits else 0
        rate = sum(bool(l["rate"]) and abs(l["rate"] - q["rate"]) <= q["rate"]*.02 for l, q in zip(f["line_items"], hits)) / len(hits) if hits else 0
        fit = 1 if f.get("total") and f["total"] <= left * 1.02 else 0
        scored.append((round(.5*desc + .3*rate + .2*fit, 2), p))
    scored.sort(key=lambda s: -s[0])
    if scored and scored[0][0] >= .6 and (len(scored) == 1 or scored[0][0] - scored[1][0] >= .15):
        s, p = scored[0]
        rest = f" Next best: {scored[1][1]['po_number']} at {scored[1][0]:.0%}." if len(scored) > 1 else ""
        return p, [item("flag", "Purchase order", f"No PO number on the invoice. {p['po_number']} is the likely match ({s:.0%}) on items, rates and open balance.{rest} A person should confirm it.", code="po_guess")]
    return None, [item("flag", "Purchase order", "No PO number, and no open PO is a clear match" + (f". Closest: {scored[0][1]['po_number']} at {scored[0][0]:.0%}." if scored else "."), code="po_missing")]

# 5. Does it agree with that purchase order?
def against_po(f, p, billed, waiting, policy):
    if not p: return [item("info", "PO comparison", "Skipped because there is no matching PO.")]
    out, tol = [], policy["tolerance_pct"]/100
    problems, li, inclusive = [], f["line_items"], False
    on_po = lambda l: max(similar(l["description"], q["description"]) for q in p["lines"]) >= .5
    net = f.get("subtotal") or (f["total"] / (1 + p["tax_rate"]/100) if f.get("total") else None)
    lump = len(li) == 1 and not on_po(li[0]) and net is not None  # one bundled line instead of itemised goods
    if lump and abs(net - p["subtotal"]) <= tolerance(p["subtotal"], policy):
        out.append(item("pass", "Items and rates", f"Billed as one lump sum, “{li[0]['description']}”. It equals the full value of {p['po_number']} before tax, so no split is needed."))
    elif lump:
        out.append(item("flag", "Items and rates", f"“{li[0]['description']}” is one lump sum of {inr(net)} before tax. It doesn't equal the full PO value of {inr(p['subtotal'])}, so it isn't clear which items it covers.", code="lines"))
    for l in [] if lump else li:
        q = max(p["lines"], key=lambda q: similar(l["description"], q["description"]))
        gross = q["rate"] * (1 + p["tax_rate"]/100)
        if f.get("tax") is None and l["rate"] and abs(l["rate"] - gross) <= gross*tol and on_po(l): inclusive = True; continue
        if similar(l["description"], q["description"]) < .5: problems.append(f"“{l['description']}” is not on {p['po_number']}.")
        elif l["rate"] and l["rate"] > q["rate"]*(1+tol): problems.append(f"“{l['description']}” is billed at {inr(l['rate'])}. The PO rate is {inr(q['rate'])}.")
        elif l["qty"] and l["qty"] > q["qty"]: problems.append(f"“{l['description']}”: {l['qty']:g} billed, {q['qty']:g} ordered.")
    if problems: out.append(item("flag", "Items and rates", " ".join(problems), code="lines"))
    elif lump: pass
    elif li: out.append(item("pass", "Items and rates", "Every line is on the PO at the agreed rate." + (f" Rates on this invoice include {p['tax_rate']}% tax." if inclusive else "")))
    else: out.append(item("flag", "Items and rates", "No line items to compare with the PO.", code="lines"))
    if f.get("total") is None: return out
    done, pend = billed(p["po_number"]), waiting(p["po_number"])
    left = round(p["total"] - done, 2); over = round(f["total"] - left, 2); allow = tolerance(p["total"], policy)
    sofar = f"PO is worth {inr(p['total'])}, with {inr(done)} already approved" if done else f"PO is worth {inr(p['total'])}, with nothing billed yet"
    extra = f" Another {inr(pend)} is waiting for review." if pend else ""
    if over > allow: out.append(item("flag", "PO balance", f"{sofar}. This invoice needs {inr(f['total'])} but only {inr(max(left,0))} is left, so it is {inr(over)} over.{extra}", "total", "over_po") | {"over": over})
    elif over > 0: out.append(item("pass", "PO balance", f"{sofar}. {inr(over)} over, within the {inr(allow)} tolerance.{extra}", "total"))
    elif pend and f["total"] + pend > left + allow: out.append(item("flag", "PO balance", f"{sofar}. This fits on its own, but not together with the {inr(pend)} waiting for review.", "total", "over_po") | {"over": round(f['total']+pend-left, 2)})
    else: out.append(item("pass", "PO balance", f"{sofar}. {inr(-over)} will be left after this.{extra}", "total"))
    return out

def side_by_side(f, p, earlier, waiting, items):
    """The invoice next to its PO, for display only. earlier: fields of approved invoices already on this PO."""
    flagged = {i["code"] for i in items if i["result"] == "flag"}
    def pick(l):
        i = max(range(len(p["lines"])), key=lambda i: similar(l["description"], p["lines"][i]["description"]))
        return i if similar(l["description"], p["lines"][i]["description"]) >= .5 else None
    rows = [dict(description=q["description"], ordered=q["qty"], po_rate=q["rate"], before=0, parts=[], now=None, rate=None, bad_qty=False, bad_rate=False) for q in p["lines"]]
    for e in earlier:
        for l in e["line_items"]:
            if (i := pick(l)) is not None and l["qty"]: rows[i]["before"] += l["qty"]; rows[i]["parts"].append(l["qty"])
    extra = []
    for l in f["line_items"]:
        i = pick(l)
        if i is None: extra.append(dict(description=l["description"], ordered=None, po_rate=None, before=None, now=l["qty"], rate=l["rate"], amount=l["amount"], bad_qty=False, bad_rate="lines" in flagged)); continue
        r = rows[i]; r["now"] = (r["now"] or 0) + (l["qty"] or 0); r["rate"] = l["rate"]
        r["bad_qty"] = bool(flagged & {"over_po", "lines"}) and r["before"] + r["now"] > r["ordered"]
        r["bad_rate"] = "lines" in flagged and bool(l["rate"]) and l["rate"] > r["po_rate"] * 1.02
    before = round(sum(e["total"] or 0 for e in earlier), 2)
    return dict(po_number=p["po_number"], rows=rows + extra, total=p["total"], before=before, now=f.get("total"), waiting=waiting,
                left=round(p["total"] - before - (f.get("total") or 0), 2), over="over_po" in flagged, suggested=not f.get("po_number"))

def explain_quantities(items, comparison):
    """Says an over-the-PO hold in quantities when more was billed than ordered. Wording only: the result is already set."""
    i = next((i for i in items if i["code"] == "over_po"), None)
    rows = [r for r in comparison["rows"] if r["bad_qty"]]
    if not i or not rows or comparison["left"] >= 0: return
    notes = []
    for r in rows:
        left = max(r["ordered"] - r["before"], 0)
        done = " + ".join(f"{q:g}" for q in r["parts"]) + (f" = {r['before']:g}" if len(r["parts"]) > 1 else "") if r["parts"] else "none"
        notes.append(f"“{r['description']}”: {r['ordered']:g} ordered, {done} already approved, so {left:g} left. This invoice bills {r['now']:g}, which is {r['now'] - left:g} too many.")
    i["note"] = " ".join(notes) + f" That takes the PO {inr(i['over'])} over its value." + (f" Another {inr(comparison['waiting'])} is waiting for review." if comparison["waiting"] else "")
    i["quantities"] = " ".join(notes)
    i["head"] = f"Hold: {rows[0]['now']:g} billed, but only {max(rows[0]['ordered'] - rows[0]['before'], 0):g} left on the purchase order" if len(rows) == 1 else f"Hold: {len(rows)} items billed beyond the quantity ordered"

# 6. Decide
def decide(f, v, p, items, policy):
    stops, flags = [i for i in items if i["result"] == "stop"], [i for i in items if i["result"] == "flag"]
    if not stops and not flags and f["total"] > policy["auto_approve_limit"]:
        flags = [item("flag", "Approval limit", f"{inr(f['total'])} is above the {inr(policy['auto_approve_limit'])} automatic approval limit.", "total", "limit")]
        items.append(flags[0])
    why = stops or flags
    outcome = "rejected" if stops else "review" if flags else "approved"
    codes = {i["code"]: i for i in stops + flags}
    who, no = (v["name"] if v else f.get("vendor_name") or "Unknown vendor"), f.get("invoice_number") or "without a number"
    if outcome == "approved":
        return dict(outcome=outcome, headline=f"Pay {inr(f['total'])} to {v['name']}", reasons=[f"Matches {p['po_number']} on vendor, items, rates and balance.", "No earlier invoice looks like this one.", "Bank details are unchanged." if f.get("bank_account") else "Payment goes to the account on file."],
                    next_step=f"Release payment to the account on file, ending {v['bank_account'][-4:]}.", message=None)
    m = lambda to, subject, body: dict(to=to, subject=subject, body=body)
    ven = v["email"] if v else "the vendor"
    hi, bye = f"Hello {who},\n\n", "\n\nRegards,\nAccounts Payable\nKestrel Kitchens Pvt Ltd"
    order = ["blocked", "duplicate", "bank", "near_duplicate", "unknown_vendor", "vendor", "over_po", "lines", "po_guess", "po_vendor", "po_closed", "po_missing", "missing", "math"]
    c = next((c for c in order if c in codes), None); i = codes.get(c)
    if c == "blocked": head, step, msg = "Don't pay: this vendor is blocked", "Pass to procurement. Don't reply to the vendor.", m("procurement@kestrel.example", f"Invoice {no} from blocked vendor {who}", f"Hello,\n\nWe received invoice {no} for {inr(f['total'] or 0)} from {who}, which is blocked. We have rejected it. Please tell us if anyone placed an order with them.{bye}")
    elif c == "duplicate": head, step, msg = "Don't pay: this invoice is already in the system", "Tell the vendor it was already received.", m(ven, f"Invoice {no} was already received", f"{hi}We already have invoice {no}, so we have not processed this second copy. If this is a new charge, please send it with a new invoice number.{bye}")
    elif c == "bank": head, step, msg = "Hold: bank details have changed", f"Call {who} on {v['phone']}, the number on file. Don't use contact details from the invoice.", m("procurement@kestrel.example", f"Please verify new bank details for {who}", f"Hello,\n\nInvoice {no} for {inr(f['total'] or 0)} asks for payment to a new account ending {norm(f.get('bank_account'))[-4:]}. Our records show an account ending {v['bank_account'][-4:]}.\n\nPlease call {who} on {v['phone']} (the number on file) to confirm. The invoice is on hold until then.{bye}")
    elif c == "near_duplicate": head, step, msg = f"Hold: probably {i.get('other') or 'an earlier invoice'} sent again", "Ask the vendor whether this replaces the earlier invoice.", m(ven, f"Is invoice {no} a replacement for {i.get('other')}?", f"{hi}Invoice {no} has the same amount as {i.get('other')}, which we have already received. Please confirm whether it is a replacement or a separate order. If it is separate, please share the delivery details.{bye}")
    elif c == "unknown_vendor": head, step, msg = "Hold: vendor is not on the approved list", "Start vendor onboarding, or reject if nobody ordered this.", m("procurement@kestrel.example", f"Invoice from unknown vendor: {who}", f"Hello,\n\nWe received invoice {no} from {who}, which is not on our vendor list. Did anyone order from them? If so, please start onboarding.{bye}")
    elif c == "vendor": head, step, msg = "Hold: vendor details don't match our records", f"Confirm with {who} using the contact details on file.", None
    elif c == "over_po": head, step, msg = i.get("head") or f"Hold: {inr(i['over'])} over the purchase order", f"Ask procurement to amend {p['po_number']}, or ask the vendor for a corrected invoice.", m("procurement@kestrel.example", f"{p['po_number']} is over by {inr(i['over'])}", f"Hello,\n\nInvoice {no} from {who} for {inr(f['total'])} takes {p['po_number']} over its value by {inr(i['over'])}.{' ' + i['quantities'] if i.get('quantities') else ''}\n\nWas extra work agreed? If so, please amend the PO. If not, we will ask the vendor for a corrected invoice.{bye}")
    elif c == "lines": head, step, msg = "Hold: items or rates don't match the purchase order", "Check the differences with procurement.", m(ven, f"Query on invoice {no}", f"{hi}We can't process invoice {no} yet. {i['note']}\n\nPlease confirm or send a corrected invoice.{bye}")
    elif c == "po_guess": head, step, msg = f"Hold: confirm this belongs to {p['po_number']}", f"Approve if {p['po_number']} is right. If you're not sure, ask the vendor.", m(ven, f"PO number for invoice {no}", f"{hi}Invoice {no} has no purchase order number. We think it belongs to {p['po_number']}. Please confirm, and include the PO number on future invoices.{bye}")
    elif c in ("po_vendor", "po_closed", "po_missing"): head, step, msg = "Hold: no usable purchase order", "Ask the vendor for the correct PO number.", m(ven, f"PO number needed for invoice {no}", f"{hi}We can't match invoice {no} to an open purchase order. Please send us the correct PO number.{bye}")
    elif c == "missing": head, step, msg = "Hold: required details are missing", "Ask the vendor for a complete invoice.", m(ven, "Your invoice is incomplete", f"{hi}We can't process your invoice yet. {i['note']}\n\nPlease send a corrected copy.{bye}")
    elif c == "math": head, step, msg = "Hold: the numbers don't add up", "Ask the vendor for a corrected invoice.", m(ven, f"Please correct invoice {no}", f"{hi}The figures on invoice {no} don't add up. {i['note']}\n\nPlease send a corrected copy.{bye}")
    else: head, step, msg = f"Hold: {why[0]['label'][0].lower() + why[0]['label'][1:]} needs a person", "Check the flagged item, then approve or reject.", None
    return dict(outcome=outcome, headline=head, reasons=[i["note"] for i in why], next_step=step, message=msg)
