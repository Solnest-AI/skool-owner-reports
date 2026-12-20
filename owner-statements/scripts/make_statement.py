#!/usr/bin/env python3
"""Work out one month's owner statements and render the PDFs.

    <python> scripts/make_statement.py --input <month.json> --dry-run   show every number, write nothing
    <python> scripts/make_statement.py --input <month.json>             build the PDFs
    <python> scripts/make_statement.py --sample                         build the made-up sample property
    <python> scripts/make_statement.py --selftest                       prove the renderer works (temp folder)

The input is one JSON object, or a list of them, one per property for the month.

Short-term rental:
    {"property": "Sample Lakeside Cabin", "month": "2026-03",
     "reservations": [{"dates": "Mar 6 - 8", "nights": 2, "platform": "Airbnb", "code": "ABC123",
                       "gross": 1000.00, "cleaning": 150.00, "guest_tax": 0, "platform_tax": 0}],
     "expenses": [{"description": "Replacement shower curtain", "amount": 24.99}]}

    gross         what the booking paid in total, NOT counting guest taxes
    cleaning      the cleaning fee inside that total (passed through, never commissioned)
    guest_tax     guest tax that landed in the manager's payout (the platform did not remit it)
    platform_tax  guest tax the platform collected and remitted itself (shown in the note only)

Long-term rental (the property's "kind" is "ltr" in owners.json, or in the input):
    {"property": "Sample Garden Suite", "month": "2026-03", "monthly_rent": 1800.00,
     "extras": [{"description": "Internet", "amount": 60.00}]}

The math:
    net commissionable = gross - cleaning
    management fee     = net commissionable x rate            (per property, else the default)
    tax on fees        = (management fee + monthly fee) x fee tax rate
    net revenue        = net commissionable - management fee - monthly fee - tax on fees
    net income         = net revenue - billable expenses
    balance to owner   = net income                           (guest tax withheld)
                       = net income + guest tax               (guest tax paid to the owner)
A month that nets below zero is not billed: the balance shows 0.00, the shortfall is saved in
carryforwards.json and comes off next month's statement.

Invoice numbers come from invoice_counter.json in the member's folder. A (property, month)
that already has a number keeps it, so building a month again never burns a number.

Everything the member owns is read from ~/.solnest/owner-statements/ (see settings.py).
Needs reportlab (the installer puts it in this skill's own .venv).
"""

from __future__ import annotations

import argparse
import calendar
import contextlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import settings as S  # noqa: E402

SAMPLE = HERE.parent / "sample" / "sample-month.json"
SAMPLE_COMPANY = {"name": "Your Company Name", "address": "123 Example Street, Sampletown",
                  "email": "you@example.com", "phone": "555-0100", "website": "",
                  "tax_number_label": "", "tax_number": ""}


class InputError(Exception):
    """The month's input is wrong or incomplete; nothing was written."""


def r2(x) -> float:
    return float(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def money(x) -> str:
    return f"-${-x:,.2f}" if x < 0 else f"${x:,.2f}"


def slug(name: str) -> str:
    return "".join(w[:1].upper() + w[1:] for w in re.findall(r"[A-Za-z0-9]+", name)) or "Property"


def pct(rate: float) -> str:
    return f"{rate * 100:g}%"


def month_parts(key: str):
    m = re.fullmatch(r"(\d{4})-(\d{2})", str(key or "").strip())
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise InputError(f'"month" must look like 2026-03, not {key!r}')
    y, mo = int(m.group(1)), int(m.group(2))
    days = calendar.monthrange(y, mo)[1]
    name = calendar.month_name[mo]
    return y, mo, days, f"{name} {y}", f"{name} 1 – {days}, {y}"


def next_month(key: str) -> tuple[str, str]:
    y, mo, *_ = month_parts(key)
    y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
    return f"{y}-{mo:02d}", f"{calendar.month_name[mo]} {y}"


def num(row: dict, key: str, where: str, default=None) -> float:
    v = row.get(key, default)
    if v is None:
        raise InputError(f'{where}: "{key}" is missing')
    try:
        return r2(v)
    except Exception:
        raise InputError(f'{where}: "{key}" must be a number, not {v!r}') from None


# ── Member files ───────────────────────────────────────────────────────
def _load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        raise InputError(f"{path} is damaged ({type(e).__name__}). Fix or move it first; nothing was changed.") from e


def _save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def company_block(settings: dict, sample: bool = False) -> dict:
    co = dict(settings["company"])
    if sample and not co.get("name"):
        co = dict(SAMPLE_COMPANY)
    co.update(currency_prefix=settings["currency_prefix"], fee_tax_name=settings["fee_tax_name"],
              fee_tax_rate=settings["fee_tax_rate"], logo=S.logo(), colors=settings.get("colors") or {})
    return co


def allocate(counter: dict, prop: str, month_label: str, start: int) -> int:
    """The invoice number for this (property, month): the one it already has, else the next."""
    hist = counter.setdefault("history", [])
    for h in hist:
        if h.get("property") == prop and h.get("month") == month_label and not h.get("superseded"):
            return h["invoice_no"]
    used = [h.get("invoice_no", 0) for h in hist if isinstance(h.get("invoice_no"), int)]
    n = max([counter.get("last_invoice", 0), start - 1] + used) + 1
    hist.append({"invoice_no": n, "property": prop, "month": month_label, "issued": date.today().isoformat()})
    counter["last_invoice"] = n
    return n


# ── Short-term rental statement ────────────────────────────────────────
def build_str(item: dict, prop: dict, settings: dict, carry: list, invoice_date: str, sample: bool) -> dict:
    name = prop["name"]
    y, mo, days, month_label, period = month_parts(item.get("month"))
    rate = float(settings["default_mgmt_rate"] if prop.get("mgmt_rate") is None else prop["mgmt_rate"])
    fee = r2(settings["monthly_fee"] if prop.get("monthly_fee") is None else prop["monthly_fee"])
    tax_rate = float(settings["fee_tax_rate"])
    withheld = settings["guest_tax_treatment"] == "withheld"

    rows, gross = [], 0.0
    cleaning = net_comm = comm_total = held = plat = 0.0
    nights = 0
    for i, r in enumerate(item.get("reservations") or [], 1):
        where = f"{name}, reservation {i}"
        if not isinstance(r, dict):
            raise InputError(f"{where}: must be an object")
        g, cl = num(r, "gross", where), num(r, "cleaning", where, 0)
        n = int(num(r, "nights", where))
        nc = r2(g - cl)
        cm = r2(nc * rate)
        rows.append([str(r.get("dates") or ""), n, str(r.get("platform") or ""), str(r.get("code") or ""),
                     g, nc, cm, r2(nc - cm), cl])
        gross, cleaning, net_comm, comm_total = r2(gross + g), r2(cleaning + cl), r2(net_comm + nc), r2(comm_total + cm)
        held, plat = r2(held + num(r, "guest_tax", where, 0)), r2(plat + num(r, "platform_tax", where, 0))
        nights += n
    if nights > days * 3:
        raise InputError(f"{name}: {nights} nights in a {days}-day month. Check the nights.")

    expenses = []
    for i, e in enumerate(item.get("expenses") or [], 1):
        where = f"{name}, expense {i}"
        if not isinstance(e, dict) or not str(e.get("description") or "").strip():
            raise InputError(f'{where}: needs a "description" and an "amount"')
        expenses.append([str(e["description"]).strip(), num(e, "amount", where)])
    total_exp = r2(sum(a for _, a in expenses))

    fee_tax = r2((comm_total + fee) * tax_rate)
    net_rev = r2(net_comm - comm_total - fee - fee_tax)
    net_inc = r2(net_rev - total_exp)
    opening = r2(sum(c["amount"] for c in carry
                     if c.get("property") == name and c.get("to_month") == item["month"]))
    position = r2(net_inc + (0 if withheld else held) + opening)
    summary = {
        "gross_booking_revenue": gross, "cleaning_fees": cleaning, "net_commissionable": net_comm,
        "mgmt_commissions": comm_total, "tech_fee": fee, "gst_on_mgmt": fee_tax, "net_revenue": net_rev,
        "total_expenses": total_exp, "net_income": net_inc, "pass_through_taxes": held,
        "balance_due_to_owner": max(position, 0.0),
    }
    if fee:
        summary["tech_fee_label"] = f'Less: {settings["monthly_fee_label"]}'
    if withheld:
        summary.update(tax_treatment="withheld", guest_taxes_total=r2(held + plat), platform_remitted_taxes=plat)
    if opening:
        froms = sorted({c.get("from_label", "") for c in carry
                        if c.get("property") == name and c.get("to_month") == item["month"]})
        summary.update(opening_carry_forward_amount=opening,
                       opening_carry_forward_label=f"Balance Carried Forward (from {', '.join(froms)})")
    carry_out = None
    if position < 0:
        to_key, to_label = next_month(item["month"])
        summary.update(carry_forward_amount=r2(-position),
                       carry_forward_label=f"Add: Balance Carried Forward to {to_label}")
        carry_out = {"property": name, "from_month": item["month"], "from_label": month_label,
                     "to_month": to_key, "amount": position}

    tax_tag = settings["fee_tax_name"] if tax_rate else "-"
    items = [["1", "Management - Commissions", f"{month_label} commissions for reservations ({pct(rate)})",
              money(comm_total), money(comm_total), tax_tag]]
    for i, (desc, amt) in enumerate(expenses, start=2):
        items.append([str(i), "Billable Expense", desc, money(amt), money(amt), "-"])
    if fee:
        items.append([str(len(expenses) + 2), settings["monthly_fee_label"], f"{month_label}",
                      money(fee), money(fee), tax_tag])
    taxable = r2(comm_total + fee)
    payload = {
        "kind": "str", "property": name, "owner_name": prop.get("owner_name") or "Property Owner",
        "owner_address": prop.get("owner_address") or "", "report_month": month_label, "report_period": period,
        "mgmt_fee_rate": rate, "mgmt_pct": pct(rate), "num_reservations": len(rows), "total_nights": nights,
        "days_in_month": days, "invoice_date": invoice_date, "reservations": rows, "expenses": expenses,
        "summary": summary, "invoice_items": items, "invoice_subtotal": r2(comm_total + total_exp + fee),
        "invoice_gst_taxable": taxable, "invoice_gst": fee_tax,
        "invoice_total_due": r2(comm_total + total_exp + fee + fee_tax),
        "company": company_block(settings, sample),
    }
    if prop.get("location"):
        payload["property_location"] = prop["location"]
    return {"payload": payload, "ledger_name": name, "carry_out": carry_out, "month_label": month_label,
            "file": f"{slug(name)}_{month_label.replace(' ', '')}.pdf", "renderer": "build_statement.py",
            "line": f"{len(rows)} stays, gross {money(gross)}, fee {money(comm_total)}, expenses {money(total_exp)}, "
                    f"guest tax held {money(held)}, balance to owner {money(max(position, 0.0))}"
                    + (f", {money(-position)} carried to next month" if position < 0 else "")}


# ── Long-term rental invoice ───────────────────────────────────────────
def build_ltr(item: dict, prop: dict, settings: dict, invoice_date: str, sample: bool) -> dict:
    name = prop["name"]
    *_, month_label, _period = month_parts(item.get("month"))
    rent = prop.get("monthly_rent")
    if rent is None:
        raise InputError(f'{name}: "monthly_rent" is missing (in the input or on the property)')
    rent = r2(rent)
    rate = float(settings["ltr_mgmt_rate"] if prop.get("mgmt_rate") is None else prop["mgmt_rate"])
    fee = r2(rent * rate)
    tax = r2(fee * float(settings["fee_tax_rate"]))
    payload = {
        "kind": "ltr", "invoice_date": invoice_date, "report_month": month_label,
        "bill_to_name": prop.get("owner_name") or "Property Owner",
        "bill_to_address": prop.get("owner_address") or "",
        "property_address": prop.get("address") or name, "unit_label": name,
        "tenant_name": item.get("tenant_name") or prop.get("tenant_name") or "",
        "monthly_rent": rent, "mgmt_fee_rate": rate, "mgmt_fee": fee, "gst": tax, "total_due": r2(fee + tax),
        "company": company_block(settings, sample),
    }
    extras = item.get("extras") or []
    if extras:
        lines = [{"desc": f"Base Rent, {month_label}", "amount": rent}]
        for i, e in enumerate(extras, 1):
            where = f"{name}, extra {i}"
            if not isinstance(e, dict) or not str(e.get("description") or "").strip():
                raise InputError(f'{where}: needs a "description" and an "amount"')
            lines.append({"desc": str(e["description"]).strip(), "amount": num(e, "amount", where)})
        payload["line_items"] = lines
    return {"payload": payload, "ledger_name": f"{name} (LTR)", "carry_out": None, "month_label": month_label,
            "file": f"{slug(name)}_LTR_{month_label.replace(' ', '')}.pdf", "renderer": "build_ltr_invoice.py",
            "line": f"rent {money(rent)}, fee {money(fee)} ({pct(rate)}), tax {money(tax)}, "
                    f"total due {money(r2(fee + tax))}"}


# ── Run ────────────────────────────────────────────────────────────────
def render(renderer: str, payload_path: Path, pdf: Path, counter_path: Path | None) -> None:
    cmd = [sys.executable, str(HERE / renderer), "--data", str(payload_path), "--output", str(pdf)]
    if counter_path is not None:
        cmd += ["--counter", str(counter_path)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not pdf.is_file():
        raise InputError(f"the PDF for {pdf.name} did not build:\n{(r.stderr or r.stdout).strip()[-800:]}")


def run(items: list, dry: bool, invoice_date: str | None, sample: bool = False, out_root: Path | None = None,
        data_root: Path | None = None) -> list[dict]:
    warn: list[str] = []
    settings = S.load(warn)
    props = S.load_properties(warn)
    for w in warn:
        print(f"[statement] warning: {w}", file=sys.stderr)
    if not sample and not settings["company"]["name"]:
        raise InputError("no company name is saved yet. Run the first-time settings questions first.")
    if not isinstance(items, list) or not items:
        raise InputError("the input must be one statement object or a list of them")
    invoice_date = invoice_date or date.today().strftime("%B %-d, %Y" if os.name != "nt" else "%B %#d, %Y")

    folder = data_root or S.folder()
    counter_path, carry_path = folder / "invoice_counter.json", folder / "carryforwards.json"
    counter = _load_json(counter_path, {"last_invoice": 0, "history": []})
    carry = _load_json(carry_path, [])
    if not isinstance(counter, dict) or not isinstance(carry, list):
        raise InputError("invoice_counter.json or carryforwards.json has the wrong shape; nothing was changed")

    built, seen = [], set()
    for item in items:
        if not isinstance(item, dict) or not str(item.get("property") or "").strip():
            raise InputError('every statement needs a "property"')
        month_parts(item.get("month"))
        prop = S.find_property(props, item["property"])
        if prop is None:
            if not (sample or item.get("owner_name")):
                raise InputError(f'"{item["property"]}" is not in the owner list. Add it first '
                                 f'(settings.py --save-property), then run this again.')
            prop = {"name": item["property"]}
        prop = {**prop, **{k: item[k] for k in S.PROPERTY_KEYS if k in item and k != "name"}}
        if (prop["name"], item["month"]) in seen:
            raise InputError(f'{prop["name"]} appears twice for {item["month"]}')
        seen.add((prop["name"], item["month"]))
        if prop.get("kind", "str") == "ltr":
            built.append(build_ltr(item, prop, settings, invoice_date, sample))
        else:
            built.append(build_str(item, prop, settings, carry, invoice_date, sample))
        built[-1]["month"] = item["month"]

    # Numbers are reserved in input order, and only now that every statement worked out.
    for b in built:
        b["payload"]["invoice_no"] = allocate(counter, b["ledger_name"], b["month_label"],
                                              int(settings["next_invoice_no"]))
    if dry:
        for b in built:
            print(f"[dry run] {b['ledger_name']} {b['month_label']}: invoice {b['payload']['invoice_no']}, {b['line']}")
        print("[dry run] nothing was written. No PDF, no invoice number used.")
        return built

    out_root = out_root or S.output_dir(settings)
    # The long-term invoice renderer checks the number against the ledger, so the ledger for
    # this run is written to a scratch file first; the real one is only saved after every PDF built.
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "invoice_counter.json"
        _save_json(scratch, counter)
        for b in built:
            data_path = folder / "statements" / b["month"] / (Path(b["file"]).stem + ".json")
            staged = Path(tmp) / data_path.name
            _save_json(staged, b["payload"])
            b["pdf"] = out_root / b["month"] / b["file"]
            b["pdf"].parent.mkdir(parents=True, exist_ok=True)
            render(b["renderer"], staged, b["pdf"], scratch if b["renderer"] == "build_ltr_invoice.py" else None)
            b["data"] = data_path
    for b in built:
        _save_json(b["data"], b["payload"])
    _save_json(counter_path, counter)
    months = {(b["ledger_name"], b["month"]) for b in built}
    carry = [c for c in carry if (c.get("property"), c.get("from_month")) not in months]
    carry += [b["carry_out"] for b in built if b["carry_out"]]
    if carry or carry_path.exists():
        _save_json(carry_path, carry)
    for b in built:
        print(f"[statement] {b['ledger_name']} {b['month_label']}: invoice {b['payload']['invoice_no']}, {b['line']}")
        print(f"[statement] saved {b['pdf']}")
    return built


def run_sample(out_root: Path | None, keep: bool) -> int:
    items = json.loads(SAMPLE.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        target = out_root or (Path(tmp) / "out")
        built = run(items, dry=False, invoice_date="April 9, 2026", sample=True, out_root=target,
                    data_root=Path(tmp) / "data")
        ok = all(b["pdf"].is_file() and b["pdf"].stat().st_size > 2000 for b in built)
        if not keep:
            print(f"[ok] renderer  built {len(built)} sample PDF(s) in a temp folder and removed them")
    return 0 if ok else 1


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Work out and render owner statements for one month.")
    ap.add_argument("--input", help="the month's statements (JSON: one object or a list)")
    ap.add_argument("--dry-run", action="store_true", help="show every number, write nothing")
    ap.add_argument("--invoice-date", help='the date printed on the invoice, for example "April 9, 2026"')
    ap.add_argument("--sample", action="store_true", help="build the made-up sample property into the output folder")
    ap.add_argument("--selftest", action="store_true", help="build the sample in a temp folder, then remove it")
    args = ap.parse_args()
    try:
        if args.selftest:
            return run_sample(None, keep=False)
        if args.sample:
            return run_sample(S.output_dir(S.load()) / "Sample", keep=True)
        if not args.input:
            ap.error("give --input <file>, --sample or --selftest")
        data = _load_json(Path(args.input).expanduser(), None)
        if data is None:
            raise InputError(f"{args.input} was not found")
        if isinstance(data, dict):
            data = data.get("statements") if isinstance(data.get("statements"), list) else [data]
        run(data, args.dry_run, args.invoice_date)
    except InputError as e:
        print(f"[statement] STOP: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
