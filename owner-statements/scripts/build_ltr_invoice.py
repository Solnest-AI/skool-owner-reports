"""
Long-term rental management fee invoice (one page, more if the rows need it).

    <python> build_ltr_invoice.py --data <json> --output <pdf> --counter <invoice ledger>

Expected JSON keys:
  invoice_no, invoice_date, bill_to_name, bill_to_address,
  property_address, unit_label, tenant_name, report_month,
  monthly_rent, mgmt_fee_rate, mgmt_fee, gst, total_due

Optional JSON keys:
  company           the issuing company (name, address, tax number, contact, logo, colours)
  line_items        [{desc, amount}, ...] overrides the default one-row layout
  counter_property  ledger property name, if it is not "<unit_label> (LTR)"
  supersedes        {invoice_no, issued} to print a reissue reference line
  header_label      right-side header text (default "LTR Management Fee Invoice")
  note              footer note text (default the management-fee note)
  detail_rows       [[label, value], ...] for the property/tenant box
  reservations      [{dates, nights, channel, revenue, net}, ...] booking detail
  reservations_title

This script REFUSES to render unless invoice_no has already been reserved in the invoice
ledger against this exact (property, month). Reserve first, render second, so one number
can never land on two documents. make_statement.py does the reserving.
"""
import argparse
import json
import os
import re

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pagesizes import letter
from reportlab.lib.colors import HexColor
from reportlab.pdfgen import canvas as CV

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(os.path.dirname(SCRIPT_DIR), "fonts")
DEFAULT_COUNTER = os.path.join(
    os.environ.get("SOLNEST_HOME") or os.path.join(os.path.expanduser("~"), ".solnest"),
    "owner-statements", "invoice_counter.json")

# ── FONTS (same resolution order as build_statement.py) ───────────────────────
FONT_DIRS = [
    FONT_DIR,
    "/usr/share/fonts/truetype/google-fonts/",
    "/usr/share/fonts/truetype/",
    "/Library/Fonts/",
    os.path.expanduser("~/Library/Fonts/"),
    r"C:\Windows\Fonts",
    os.path.expanduser(r"~\AppData\Local\Microsoft\Windows\Fonts"),
]


def _find(*names):
    for d in FONT_DIRS:
        for n in names:
            p = os.path.join(d, n)
            if os.path.isfile(p):
                return p
    return None


def _register(alias, *names):
    p = _find(*names)
    if not p:
        return False
    try:
        pdfmetrics.registerFont(TTFont(alias, p))
        return True
    except Exception:
        return False


# Display serif: Cormorant Garamond. Chrome: Inter Tight. Both ship in ../fonts (SIL Open
# Font License). If a file is missing the built-in PDF fonts are used, so a render never fails.
DISPLAY = "Sol-Display" if _register(
    "Sol-Display", "CormorantGaramond-Light.ttf", "CormorantGaramond-Regular.ttf") else "Times-Roman"
DISPLAY_M = "Sol-DisplayM" if _register(
    "Sol-DisplayM", "CormorantGaramond-Medium.ttf", "CormorantGaramond-Regular.ttf") else DISPLAY
DISPLAY_I = "Sol-DisplayI" if _register(
    "Sol-DisplayI", "CormorantGaramond-LightItalic.ttf", "CormorantGaramond-Italic.ttf") else "Times-Italic"
SANS = "Sol-Sans" if _register("Sol-Sans", "InterTight-Regular.ttf") else "Helvetica"
SANS_M = "Sol-SansM" if _register("Sol-SansM", "InterTight-Medium.ttf", "InterTight-SemiBold.ttf") else SANS

# Reservation codes and invoice numbers use the same sans face.
MONO = SANS

# ── PALETTE ───────────────────────────────────────────────────────────────────
PAPER      = HexColor('#F5F2EA')
INK        = HexColor('#1C1C19')
OLIVE      = HexColor('#6F6E5B')
OLIVE_DEEP = HexColor('#3E3E33')
MUTED      = HexColor('#857F70')
FAINT      = HexColor('#A39D8C')
CREAM      = HexColor('#F5F2EA')
CREAM_DIM  = HexColor('#C3BFA6')
RULE       = HexColor('#DAD6CB')
RULE_FAINT = HexColor('#E7E3D9')
FOOT       = HexColor('#9A9484')

W, H = letter
LM = 42.0
CW = W - 2 * LM
TOP = H - 37.5
BOT = 33.0


def ca(n):
    # Credits print as -$595.79, not $-595.79.
    return f'-${abs(n):,.2f}' if n < 0 else f'${n:,.2f}'


def text(c, x, y, s, font, size, color, align='L', space=0.0):
    # Tracking has to be part of the width or right/centre alignment drifts, and
    # setCharSpace must ALWAYS be set — that is what resets Tc for the next run.
    s = str(s)
    w = stringWidth(s, font, size) + (space * (len(s) - 1) if space else 0)
    if align == 'R':
        x -= w
    elif align == 'C':
        x -= w / 2
    t = c.beginText(x, y)
    t.setFont(font, size)
    t.setFillColor(color)
    t.setCharSpace(space)
    t.textOut(s)
    c.drawText(t)


def eyebrow(c, x, y, s, align='L', color=None, size=6.4):
    text(c, x, y, s.upper(), SANS_M, size, color or OLIVE, align, space=size * 0.26)


def rule(c, x, y, w, color=None, thick=0.6):
    c.setStrokeColor(color or RULE)
    c.setLineWidth(thick)
    c.line(x, y, x + w, y)


def block(c, x, y, w, h, color):
    c.setFillColor(color)
    c.rect(x, y, w, h, fill=1, stroke=0)


def wrap(c, s, font, size, width):
    words, line, out = s.split(), '', []
    for wd in words:
        t = (line + ' ' + wd).strip()
        if c.stringWidth(t, font, size) <= width:
            line = t
        else:
            if line:
                out.append(line)
            line = wd
    if line:
        out.append(line)
    return out or ['']


# ── COMPANY (the member's own details, sent in the payload under "company") ───
# Nothing about the issuing company is written in this file. make_statement.py reads the
# member's settings (~/.solnest/owner-statements/settings.json) and puts them in the
# payload; a payload without the block still renders, with plain defaults.
CO = {}


def co(key, default=""):
    v = CO.get(key)
    return default if v in (None, "") else v


def cur():
    """Currency letters printed before the dollar sign: "CA" gives CA$1,234.00."""
    return str(co("currency_prefix", ""))


def tax_name():
    return str(co("fee_tax_name", "Tax"))


def tax_pct():
    r = float(co("fee_tax_rate", 0) or 0) * 100
    return f"{r:g}%"


def tax_id_line():
    n = co("tax_number")
    return f'{co("tax_number_label", tax_name() + " No.")} {n}' if n else ""


def contact_line():
    return " · ".join(x for x in (co("email"), co("phone"), co("website")) if x)


def logo_path():
    p = co("logo")
    return p if p and os.path.isfile(p) else None


def draw_logo(c, x, y, h):
    """The member's logo at height h, or the company name in type. Returns nothing."""
    p = logo_path()
    if p:
        try:
            from reportlab.lib.utils import ImageReader
            iw, ih = ImageReader(p).getSize()
            c.drawImage(p, x, y, width=h * iw / ih, height=h, mask='auto',
                        preserveAspectRatio=True, anchor='sw')
            return
        except Exception:
            pass
    text(c, x, y + h / 2, str(co("name", "Your Company")).upper(), DISPLAY_M, 16, INK)


def apply_company(data):
    """Load the payload's company block and any colour overrides the member set."""
    global CO, PAPER, INK, OLIVE, OLIVE_DEEP, MUTED, FAINT, CREAM
    CO = dict(data.get("company") or {})
    g = globals()
    names = {"paper": ("PAPER", "CREAM"), "ink": ("INK",), "accent": ("OLIVE",),
             "accent_deep": ("OLIVE_DEEP",), "muted": ("MUTED",), "faint": ("FAINT",),
             "highlight": ("BRASS",)}
    for key, value in (CO.get("colors") or {}).items():
        if key in names and re.fullmatch(r"#[0-9A-Fa-f]{6}", str(value or "")):
            for n in names[key]:
                if n in g:
                    g[n] = HexColor(value)



# ── LEDGER GUARD (unchanged behaviour) ────────────────────────────────────────
def counter_property(data: dict) -> str:
    """Ledger name for this unit. LTR history rows read '<unit> (LTR)'."""
    return data.get('counter_property') or f"{data['unit_label']} (LTR)"


def assert_allocated(data: dict, counter_path: str):
    if not os.path.isfile(counter_path):
        raise SystemExit(f'REFUSING: invoice ledger not found at {counter_path}')

    with open(counter_path, encoding='utf-8') as f:
        ctr = json.load(f)

    no = data['invoice_no']
    want_prop, want_month = counter_property(data), data['report_month']
    matches = [h for h in ctr.get('history', []) if h.get('invoice_no') == no]

    if not matches:
        raise SystemExit(
            f'REFUSING: invoice #{no} is not reserved in the ledger.\n'
            f'  Add a history entry for {want_prop!r} / {want_month!r} to\n'
            f'  {counter_path}\n'
            f'  before rendering. Never hardcode an invoice number.')

    for h in matches:
        if h.get('property') == want_prop and h.get('month') == want_month:
            return

    held = '; '.join(f"{h.get('property')!r} / {h.get('month')!r}" for h in matches)
    raise SystemExit(
        f'REFUSING: invoice #{no} is already reserved for {held}, '
        f'not {want_prop!r} / {want_month!r}.\n'
        f'  Rendering would put #{no} on two different documents.')


# ── RENDER ────────────────────────────────────────────────────────────────────
def _default_note():
    return (f'This invoice is the {co("name", "management")} long-term rental management fee for '
            f'the above property. The management fee is calculated on base rent only; any other '
            f'charges collected are passed through to the owner in full. '
            + (tax_id_line() + '. ' if tax_id_line() else '')
            + 'Please remit payment within 30 days.')

_WORDS = ['one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten']


def _pos(n, total):
    """'One of one', 'Two of three' — the spelled-out page position."""
    if n <= len(_WORDS) and total <= len(_WORDS):
        return f'{_WORDS[n - 1].capitalize()} of {_WORDS[total - 1]}'
    return f'Page {n} of {total}'


def _footer(c, page_no, total_pages):
    fy = BOT + 9
    rule(c, LM, fy, CW)
    text(c, LM, fy - 10, ' · '.join(x for x in (co("name"), contact_line()) if x),
         SANS, 6.4, FOOT)
    text(c, W - LM, fy - 11, _pos(page_no, total_pages), DISPLAY, 8.5, OLIVE, 'R')


def _plan_rows(n_rows, y_start, y_cont, floor, row_h, tail_h):
    """Rows per page for the booking detail. The totals row and the note must land on
    the same page as the last row, so if they do not fit they push a further page."""
    pages, y, cur = [], y_start, 0
    for _ in range(n_rows):
        if y - row_h < floor:
            pages.append(cur)
            cur, y = 0, y_cont
        y -= row_h
        cur += 1
    if y - tail_h < floor:
        pages.append(cur)
        cur, y = 0, y_cont
    pages.append(cur)
    return pages


def _cont_page(c, data):
    """Start a continuation page and return the y to resume the table at."""
    c.showPage()
    block(c, 0, 0, W, H, PAPER)
    eyebrow(c, LM, TOP - 8, data.get('header_label', 'LTR Management Fee Invoice'))
    text(c, W - LM, TOP - 8,
         f"Invoice No. {data['invoice_no']} · {data.get('report_month', '')}",
         SANS, 7.5, MUTED, 'R')
    y = TOP - 20
    rule(c, LM, y, CW)
    return y - 28


def build(data: dict, out_path: str):
    apply_company(data)
    c = CV.Canvas(out_path, pagesize=letter)
    block(c, 0, 0, W, H, PAPER)

    logo_h = 49.5
    top_y = TOP - logo_h
    draw_logo(c, LM, top_y, logo_h)

    eyebrow(c, W - LM, TOP - 8, data.get('header_label', 'LTR Management Fee Invoice'), 'R')
    text(c, W - LM, TOP - 21, f"Issued {data['invoice_date']}", SANS, 7.5, MUTED, 'R')

    y = top_y - 16.5
    rule(c, LM, y, CW)

    y -= 40
    text(c, LM, y, data.get('unit_label', 'Long-Term Rental'), DISPLAY, 34, INK)
    text(c, W - LM, y + 2, f"Invoice No. {data['invoice_no']}", MONO, 9.5, MUTED, 'R')
    y -= 13
    eyebrow(c, LM, y, data['report_month'], size=7.9)

    # ── from / bill to ────────────────────────────────────────────────────────
    y -= 18
    rule(c, LM, y, CW)
    y -= 13
    eyebrow(c, LM, y, 'From', size=6.0)
    eyebrow(c, LM + CW / 2, y, 'Bill To', size=6.0)
    y -= 12
    frm = [co("name", "Your Company")] + [x for x in (tax_id_line(), contact_line()) if x]
    to = [data['bill_to_name']] + [l for l in data['bill_to_address'].split('\n') if l]
    for i, lines in enumerate((frm, to)):
        cx = LM + i * (CW / 2)
        yy = y
        text(c, cx, yy, lines[0], SANS, 9.4, INK)
        yy -= 12
        for t in lines[1:]:
            text(c, cx, yy, t, SANS, 8.2, MUTED)
            yy -= 10.5
    y -= 52

    # ── property / tenant detail ──────────────────────────────────────────────
    details = data.get('detail_rows') or [
        ('Property', data['property_address']),
        ('Unit', data['unit_label']),
        ('Tenants', data['tenant_name']),
    ]
    rule(c, LM, y, CW)
    y -= 15
    for lbl, val in details:
        eyebrow(c, LM, y, str(lbl), size=6.0)
        text(c, LM + 96, y, str(val), SANS, 9.0, INK)
        y -= 15
    y -= 3
    rule(c, LM, y, CW)

    # ── line items ────────────────────────────────────────────────────────────
    y -= 26
    eyebrow(c, LM, y, 'Description', size=6.0)
    eyebrow(c, W - LM, y, 'Amount', 'R', size=6.0)
    y -= 7
    rule(c, LM, y, CW, INK, 0.7)

    if data.get('line_items'):
        rows = [(li['desc'], ca(li['amount'])) for li in data['line_items']]
        total_row = None
        # "Total Monthly Payment Collected" describes rent collected from a tenant.
        # Pass line_items_total_label to relabel it, or None to suppress it entirely
        # (line items that are charges billed and already sum to TOTAL DUE).
        label = data.get('line_items_total_label', 'Total Monthly Payment Collected') \
            if 'line_items_total_label' in data else 'Total Monthly Payment Collected'
        if label and len(rows) > 1:
            total_row = (label, ca(sum(li['amount'] for li in data['line_items'])))
    else:
        rows = [(f"Monthly Rent Collected — {data['report_month']}", ca(data['monthly_rent']))]
        total_row = None

    # Line items paginate the same way the booking detail does. The tail that must stay
    # with the last row is the total row, the fee build-up, the TOTAL DUE block and the
    # closing note. Invoices whose rows fit on page one render as one plan entry.
    ITEM_H = 20
    note_txt = data.get('note') or _default_note()
    tail_h = ((ITEM_H if total_row else 0)
              + (47 if data.get('mgmt_fee_rate') is not None else 0)
              + 16 + 46 + 26
              + 10 * len(wrap(c, note_txt, SANS, 7.4, CW * 0.86)) + 8)
    plan = _plan_rows(len(rows), y, TOP - 48 - 22, BOT + 16, ITEM_H, tail_h)
    page_no, total_pages, on_page = 1, len(plan), 0
    for desc, amt in rows:
        if on_page >= plan[page_no - 1]:
            _footer(c, page_no, total_pages)
            y = _cont_page(c, data)
            page_no += 1
            on_page = 0
            eyebrow(c, LM, y, 'Description (continued)', size=6.0)
            eyebrow(c, W - LM, y, 'Amount', 'R', size=6.0)
            y -= 7
            rule(c, LM, y, CW, INK, 0.7)
        on_page += 1
        y -= ITEM_H
        text(c, LM, y + 5, desc, SANS, 9.2, INK)
        text(c, W - LM, y + 5, amt, SANS, 9.2, INK, 'R')
        rule(c, LM, y, CW, RULE_FAINT, 0.5)
    if page_no < total_pages:   # the tail did not fit under the last row: the plan allowed a page
        _footer(c, page_no, total_pages)
        y = _cont_page(c, data)
        page_no += 1

    if total_row:
        y -= 20
        text(c, LM, y + 5, total_row[0], SANS_M, 9.2, INK)
        text(c, W - LM, y + 5, total_row[1], SANS_M, 9.2, INK, 'R')
        rule(c, LM, y, CW, INK, 1.0)

    # ── fee build-up ──────────────────────────────────────────────────────────
    # Only the rent-based shape has a rate and tax build-up. An invoice that carries its
    # payable lines in `line_items` and has no mgmt_fee_rate skips it.
    if data.get('mgmt_fee_rate') is not None:
        y -= 24
        pct = int(round(data['mgmt_fee_rate'] * 100))
        text(c, W - LM - 96, y, f'LTR Management Fee ({pct}% of base rent)', SANS, 9.2, MUTED, 'R')
        text(c, W - LM, y, ca(data['mgmt_fee']), SANS, 9.2, INK, 'R')
        if data.get('gst') or float(co("fee_tax_rate", 0) or 0):
            y -= 15
            text(c, W - LM - 96, y, f'{tax_name()} @ {tax_pct()}', SANS, 9.2, MUTED, 'R')
            text(c, W - LM, y, ca(data.get('gst', 0)), SANS, 9.2, INK, 'R')
        y -= 8
        rule(c, LM + CW * 0.5, y, CW * 0.5)

    y -= 16
    BH = 46
    block(c, LM, y - BH, CW, BH, OLIVE_DEEP)
    eyebrow(c, LM + 24, y - BH / 2 - 3, 'Total Due', color=CREAM_DIM, size=6.8)
    # Currency prefix is data-driven: the payload's own "currency" wins, else the
    # member's setting.
    cur_ = data.get('currency', cur())
    text(c, W - LM - 24, y - BH / 2 - 9, f'{cur_}{ca(data["total_due"])}', DISPLAY_M, 26, CREAM, 'R')
    y -= BH + 26

    # ── optional booking detail ───────────────────────────────────────────────
    # page_no / total_pages carry over from the line items (1 / 1 unless they paginated).
    resv = data.get('reservations')
    if resv:
        eyebrow(c, LM, y, data.get('reservations_title') or 'Booking Detail', size=6.4)
        y -= 7
        rule(c, LM, y, CW, INK, 0.7)

        # Laid out like the statement's Reservation detail: the stay
        # reads as a display-face date with a nights · channel sub-line and a faint
        # confirmation code, then the gross-to-net columns. Deductions print in
        # parentheses and muted so the arithmetic to Net Booking Revenue is legible.
        # The deduction columns only appear when the payload carries them.
        detailed = any(('cleaning' in r or 'tax' in r or 'fees' in r) for r in resv)
        right = LM + CW
        if detailed:
            colsR = [right - 300, right - 200, right - 100, right]   # gross, cleaning, tax+fees, net
            heads = [('Gross', colsR[0]), ('Cleaning', colsR[1]),
                     ('Taxes & Fees', colsR[2]), ('Net Booking Rev.', colsR[3])]
        else:
            colsR = [right - 120, right]
            heads = [('Booking Revenue', colsR[0]), ('Net Booking Revenue', colsR[1])]

        def ded(v):
            """Deductions render as ($x.xx); a zero prints as a dash, not $0.00."""
            return f'({ca(v)})' if v else '—'

        def col_heads(yy):
            """Column eyebrows — repeated at the top of each continuation page."""
            eyebrow(c, LM, yy, 'Stay', size=5.6)
            for lbl, cx in heads:
                eyebrow(c, cx, yy, lbl, 'R', size=5.6)

        # Pagination: a busy month flows onto continuation pages instead of running
        # off the bottom of the sheet.
        ROW_H = 31
        # Tail = totals row (18) + its rule and gap (24) + the wrapped note. The note
        # is measured, not guessed.
        NOTE_H = 18 + 24 + 10 * len(wrap(c, data.get('note') or '', SANS, 7.4, CW * 0.86))
        FLOOR = BOT + 16          # footer rule sits at BOT + 9; this clears it
        Y_CONT = TOP - 48 - 22    # first row position on a continuation page

        y -= 14
        col_heads(y)
        y -= 8

        plan = _plan_rows(len(resv), y, Y_CONT, FLOOR, ROW_H, NOTE_H)
        base = page_no                      # the page the booking detail starts on
        total_pages = base - 1 + len(plan)
        on_page = 0

        for r in resv:
            if on_page >= plan[page_no - base]:
                _footer(c, page_no, total_pages)
                y = _cont_page(c, data)
                page_no += 1
                on_page = 0
                eyebrow(c, LM, y, f"{data.get('reservations_title') or 'Booking Detail'} "
                                  f"(continued)", size=6.4)
                y -= 7
                rule(c, LM, y, CW, INK, 0.7)
                y -= 14
                col_heads(y)
                y -= 8
            on_page += 1
            y -= ROW_H
            text(c, LM, y + 13, str(r.get('dates', '')), DISPLAY, 12.5, INK)
            sub = f"{r.get('nights', 0)} {'night' if r.get('nights') == 1 else 'nights'}"
            if r.get('channel'):
                sub += f" · {r['channel']}"
            text(c, LM, y + 3, sub, SANS, 6.8, MUTED)
            if r.get('code'):
                text(c, LM + 132, y + 3, str(r['code']), SANS, 6.2, FAINT)
            if detailed:
                text(c, colsR[0], y + 8, ca(r.get('revenue', 0)), SANS, 8.4, INK, 'R')
                text(c, colsR[1], y + 8, ded(r.get('cleaning', 0)), SANS, 8.4, MUTED, 'R')
                text(c, colsR[2], y + 8, ded((r.get('tax', 0) or 0) + (r.get('fees', 0) or 0)),
                     SANS, 8.4, MUTED, 'R')
                text(c, colsR[3], y + 8, ca(r.get('net', 0)), SANS, 8.4, INK, 'R')
            else:
                text(c, colsR[0], y + 8, ca(r.get('revenue', 0)), SANS, 8.4, INK, 'R')
                text(c, colsR[1], y + 8, ca(r.get('net', 0)), SANS, 8.4, INK, 'R')
            rule(c, LM, y, CW, RULE_FAINT, 0.5)

        # The totals row and closing note travel together on the last page. If they
        # did not fit under the final row, the plan already allowed for one more page.
        if page_no < total_pages:
            _footer(c, page_no, total_pages)
            y = _cont_page(c, data)
            page_no += 1
            eyebrow(c, LM, y, f"{data.get('reservations_title') or 'Booking Detail'} "
                              f"(continued)", size=6.4)
            y -= 7
            rule(c, LM, y, CW, INK, 0.7)
            y -= 14
            col_heads(y)
            y -= 8

        y -= 18
        n_nights = sum(int(r.get('nights', 0) or 0) for r in resv)
        text(c, LM, y + 4, f"Total · {len(resv)} {'stay' if len(resv) == 1 else 'stays'} · "
                           f"{n_nights} {'night' if n_nights == 1 else 'nights'}",
             SANS_M, 8.4, INK)
        if detailed:
            text(c, colsR[0], y + 4, ca(sum(r.get('revenue', 0) for r in resv)), SANS_M, 8.4, INK, 'R')
            text(c, colsR[1], y + 4, ded(sum(r.get('cleaning', 0) or 0 for r in resv)), SANS_M, 8.4, MUTED, 'R')
            text(c, colsR[2], y + 4, ded(sum((r.get('tax', 0) or 0) + (r.get('fees', 0) or 0) for r in resv)),
                 SANS_M, 8.4, MUTED, 'R')
            text(c, colsR[3], y + 4, ca(sum(r.get('net', 0) for r in resv)), SANS_M, 8.4, INK, 'R')
        else:
            text(c, colsR[0], y + 4, ca(sum(r.get('revenue', 0) for r in resv)), SANS_M, 8.4, INK, 'R')
            text(c, colsR[1], y + 4, ca(sum(r.get('net', 0) for r in resv)), SANS_M, 8.4, INK, 'R')
        rule(c, LM, y, CW, INK, 1.0)
        y -= 24

    # ── note ──────────────────────────────────────────────────────────────────
    note = data.get('note') or _default_note()
    for ln in wrap(c, note, SANS, 7.4, CW * 0.86):
        text(c, LM, y, ln, SANS, 7.4, MUTED)
        y -= 10

    sup = data.get('supersedes')
    if sup:
        y -= 8
        for ln in wrap(c, f"Reissue — supersedes Invoice #{sup['invoice_no']} "
                          f"(issued {sup['issued']}), which was numbered in error. "
                          f"No amounts have changed.", SANS, 7.4, CW * 0.86):
            text(c, LM, y, ln, SANS, 7.4, FAINT)
            y -= 10

    # ── footer ────────────────────────────────────────────────────────────────
    _footer(c, page_no, total_pages)

    c.save()
    print(f'PDF OK: {out_path}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--counter', default=DEFAULT_COUNTER,
                        help='invoice ledger to validate against (testing only)')
    args = parser.parse_args()
    with open(args.data, encoding='utf-8') as f:
        data = json.load(f)
    assert_allocated(data, args.counter)
    os.makedirs(os.path.dirname(args.output) or '.', exist_ok=True)
    build(data, args.output)
