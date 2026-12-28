# Invoice Desk

Takes a vendor invoice (PDF or image) and returns a decision with reasons: approved, needs review, or rejected.

## How it works

1. **Open the document.** Uses the PDF's own text, or OCR for scans.
2. **Read the fields.** A fast Gemini model returns structured data. If it's busy, the next model is tried. If none respond, a rules-based reader takes over.
3. **Check it's complete.** Required fields, arithmetic, dates, and whether each key value is really on the page.
4. **Check the vendor.** Tax ID, approval status and bank details against the vendor list.
5. **Look for duplicates.** Exact repeats, and the same bill under a slightly changed number.
6. **Find the purchase order.** By number, or by items, rates and open balance if no number is printed.
7. **Compare with the PO.** Items, rates, and the balance left after earlier invoices.
8. **Decide.** Any failed check rejects or holds the invoice. Only a clean pass is approved.

AI only reads the document. Plain code in `app/checks.py` makes the decision.

### Process map

    Invoice (PDF or image)
      -> can it be opened?            no  -> stop, ask for a new copy
      -> is it an invoice?            no  -> hold
      -> complete and adds up?        no  -> hold
      -> known vendor?                no  -> hold; blocked vendor -> reject
      -> bank details unchanged?      no  -> hold, verify by phone
      -> seen before?                 exact repeat -> reject; near repeat -> hold
      -> PO found?                    guessed or missing -> hold
      -> items, rates, balance agree? no  -> hold
      -> above the approval limit?    yes -> hold
      -> otherwise                        -> approve

Every check runs even after one fails, so the reviewer sees all the problems at once.

## Edge cases

| Sample | What's different | Result |
|---|---|---|
| Split PO goes over | Third invoice on one PO, ₹65,490 more than is left | Held |
| Resubmitted invoice | BL-1043 sent again as BL-1043-R | Held |
| Scan with no PO number | Image only, PO worked out from items and rates | Held, with a suggested PO |
| Changed bank account | Matches the PO, but the bank account is new | Held, verify by phone |

It also handles bundled line items, prices that include tax, small differences within tolerance, and missing numbers, dates or totals. Tests cover each one.

## Run it

Needs Python 3.11+ and Tesseract (`brew install tesseract`).

    pip install -r requirements.txt
    export GEMINI_API_KEY=your-key   # optional
    uvicorn app.main:app

Open http://localhost:8000. Tests: `pip install pytest reportlab && pytest`.

`STAGE_PAUSE` adds a short gap before each stage so people can follow the run (default 0.45 seconds, 0 for none). Displayed timings exclude it.

## Assumptions and limits

- Tolerance is 2% of the PO or ₹2,000, whichever is lower. A customer would set their own.
- Invoices above ₹5,00,000 always need a person.
- Any doubt goes to a person. Wrongly paying costs more than a short review.
- A bundled invoice passes only if it equals the full PO value. Otherwise nobody can tell which items it covers.
- The bank account on file is always used for payment, never the one on the invoice.
- All amounts are in INR and tax is GST at one rate per PO.

- All companies, invoices and POs are fictional. Vendors and POs live in `app/data/reference.json`.
- It compares invoice and PO only. There is no goods receipt check.
- Messages are drafted, not sent. No payment is made.
- Set `DATABASE_URL` to a Postgres connection string to keep run history through restarts. Without it, history goes to a local SQLite file.
- Running a sample again replaces its earlier run, so demos can be repeated. An uploaded repeat is still rejected.
- There is no login, so don't upload real invoices.
