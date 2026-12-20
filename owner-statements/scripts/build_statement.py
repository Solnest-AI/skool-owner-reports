"""
Owner Statement renderer (data-driven).
Pages: Summary | Reservation Detail (one or more) | Invoice

    <python> build_statement.py --data <statement.json> --output <out.pdf>

It draws whatever the JSON holds and does no arithmetic of its own. make_statement.py
builds that JSON from the month's bookings and the member's settings. The issuing
company (name, address, tax number, contact line, logo, colours) arrives in the JSON
under "company"; nothing about any company is written in this file.

Fonts: Cormorant Garamond and Inter Tight ship in ../fonts under the SIL Open Font
License. If they are missing, the built-in PDF fonts are used so a render never fails.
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

# ── FONTS ─────────────────────────────────────────────────────────────────────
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
SANS_L = SANS

# Reservation codes and invoice numbers use the same sans face.
MONO = SANS

# ── PALETTE (defaults; a member can override them in settings.json "colors") ──
PAPER       = HexColor('#F5F2EA')
INK         = HexColor('#1C1C19')
OLIVE       = HexColor('#6F6E5B')   # accent: eyebrows, labels
OLIVE_DEEP  = HexColor('#3E3E33')   # the one filled block per page
MUTED       = HexColor('#857F70')
FAINT       = HexColor('#A39D8C')
BRASS       = HexColor('#A9814B')   # single hot figure per page
CREAM       = HexColor('#F5F2EA')
CREAM_DIM   = HexColor('#C3BFA6')
RULE        = HexColor('#DAD6CB')   # ink @ 14%
RULE_FAINT  = HexColor('#E7E3D9')   # ink @ 8%
FOOT        = HexColor('#9A9484')

# ── GEOMETRY (points; the HTML mock is the same page at 96dpi) ────────────────
W, H = letter
LM = 42.0
CW = W - 2 * LM
TOP = H - 37.5
BOT = 33.0
PAGES = 3                                    # set per document in build(); footers read it

D = {}


def ca(n):
    # A negative amount (a refund row, a fully refunded stay) prints as -$41.41, never the
    # "$-41.41" a bare format gives, which reads as a typo.
    return f'-${-n:,.2f}' if n < 0 else f'${n:,.2f}'


def neg(n):
    # A deduction column shows "(x)". A NEGATIVE deduction is an addition, so it is shown as
    # a plain positive amount rather than the nonsense "($-17.00)".
    return f'${-n:,.2f}' if n < 0 else f'(${n:,.2f})'


def count(n, word):
    """'1 reservation' / '8 reservations'. One long booking in a month is common enough
    to be worth getting right on an owner-facing document."""
    return f'{n} {word}' if n == 1 else f'{n} {word}s'


# ── PRIMITIVES ────────────────────────────────────────────────────────────────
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


def header(c, big=False, right_line=None):
    """Cream page, logo, right-hand identification, hairline. Returns cursor y."""
    block(c, 0, 0, W, H, PAPER)
    logo_h = 49.5 if big else 37.5
    top_y = TOP - logo_h
    draw_logo(c, LM, top_y, logo_h)

    eyebrow(c, W - LM, TOP - 8, 'Owner Statement', 'R')
    if right_line:
        text(c, W - LM, TOP - 21, right_line, SANS, 7.5, MUTED, 'R')

    y = top_y - 16.5
    rule(c, LM, y, CW)
    return y


def footer(c, label, note=None):
    y = BOT + 9
    rule(c, LM, y, CW)
    line = ' · '.join(x for x in (co("name"), co("address"), contact_line()) if x) \
        if note is None else note
    text(c, LM, y - 10, line, SANS, 6.4, FOOT)
    text(c, W - LM, y - 11, label, DISPLAY, 8.5, OLIVE, 'R')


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
    global CO, PAPER, INK, OLIVE, OLIVE_DEEP, MUTED, FAINT, BRASS, CREAM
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



# ── PAGE 1 · SUMMARY ──────────────────────────────────────────────────────────
def page1(c):
    s = D["summary"]
    prop = D["property"]
    month = D["report_month"]
    period = D["report_period"]
    mgmt_pct = D.get("mgmt_pct", "20%")
    n_res = D.get("num_reservations", 0)
    nights = D.get("total_nights")

    inv = D.get("invoice_no")
    idate = D.get("invoice_date", "")
    y = header(c, big=True, right_line=f'Issued {idate} · No. {inv}' if inv else idate)

    y -= 42
    text(c, LM, y, prop, DISPLAY, 36, INK)
    text(c, W - LM, y + 2, D.get('property_location', month), DISPLAY_I, 15, OLIVE, 'R')
    y -= 13
    eyebrow(c, LM, y, period, size=7.9)

    # ── parties ───────────────────────────────────────────────────────────────
    y -= 18
    rule(c, LM, y, CW)
    y -= 13
    res_line = count(n_res, 'reservation')
    if nights:
        res_line += f' · {count(nights, "night")}'
    # The manager shown is the company from the member's settings, never a person.
    cols = [
        ('Property Owner', [D.get("owner_name", "Property Owner")],
         (D.get("owner_address") or '').split('\n')),
        ('Managed By', [co("name", "Your Company")], [tax_id_line()]),
        ('Management Rate', [f'{mgmt_pct} of net commissionable'], [res_line]),
    ]
    cw3 = CW / 3
    for i, (lbl, strong, weak) in enumerate(cols):
        cx = LM + i * cw3
        eyebrow(c, cx, y, lbl, size=6.0)
        yy = y - 12
        for t in strong:
            text(c, cx, yy, t, SANS, 9.4, INK)
            yy -= 12
        for t in weak:
            if t:
                text(c, cx, yy, t, SANS, 8.2, MUTED)
                yy -= 10.5
    y -= 58

    # ── the one filled block ──────────────────────────────────────────────────
    BH = 62
    block(c, LM, y - BH, CW, BH, OLIVE_DEEP)
    eyebrow(c, LM + 24, y - 22, 'Balance Due to Owner', color=CREAM_DIM)
    text(c, LM + 24, y - 40, 'Net income for the period, payable on issue',
         DISPLAY_I, 11.5, HexColor('#B8B4A2'))
    text(c, W - LM - 24, y - 44, f'{cur()}{ca(s["balance_due_to_owner"])}', DISPLAY_M, 34, CREAM, 'R')
    y -= BH + 17

    # ── three figures ─────────────────────────────────────────────────────────
    rule(c, LM, y, CW)
    figs = [
        ('Gross Booking Revenue', ca(s["gross_booking_revenue"]), count(n_res, 'reservation')),
        ('Net Revenue', ca(s["net_revenue"]), 'after management & fees'),
        ('Net Income', ca(s["net_income"]), 'after billable expenses'),
    ]
    fh = 54
    for i, (lbl, val, sub) in enumerate(figs):
        cx = LM + i * cw3
        if i:
            c.setStrokeColor(RULE)
            c.setLineWidth(0.6)
            c.line(cx - 9, y - fh, cx - 9, y)
        eyebrow(c, cx, y - 14, lbl, size=6.0)
        text(c, cx, y - 34, val, DISPLAY, 21, INK)
        text(c, cx, y - 47, sub, SANS, 7.6, MUTED)
    y -= fh
    rule(c, LM, y, CW)

    # ── revenue waterfall ─────────────────────────────────────────────────────
    y -= 20
    eyebrow(c, LM, y, 'Revenue Summary')
    eyebrow(c, W - LM, y, f'Amount ({cur()}$)', 'R')
    y -= 7
    rule(c, LM, y, CW, INK, 0.7)

    rows = [
        ('Total Booking Revenue', ca(s["gross_booking_revenue"]), 'total'),
        ('Less: Cleaning Fees (pass-through)', neg(s["cleaning_fees"]), 'sub'),
    ]
    if s.get("waivo_fees"):
        rows.append(('Less: Damage Protection (pass-through)', neg(s["waivo_fees"]), 'sub'))
    # Only properties whose agreement excludes pet fees from the commission base send this
    # key. Where it is absent the pet fee stays inside Net Commissionable
    # and no line is drawn — but wherever it IS deducted the owner must see the deduction,
    # or Total Booking Revenue minus the visible lines will not equal Net Commissionable.
    if s.get("pet_fees"):
        rows.append(('Less: Pet Fees (pass-through)', neg(s["pet_fees"]), 'sub'))
    # Guest add-ons (early check-in, parking and the like) are sold after booking and settle
    # outside the booking platforms. Gross Booking Revenue therefore stays booking-only, and the
    # add-on is shown as a separate ADDITION so the waterfall still resolves to Net
    # Commissionable. Net of card processing.
    if s.get("upsell_revenue"):
        rows.append(('Plus: Guest Add-ons (net of processing)', ca(s["upsell_revenue"]), 'sub'))
    rows.append(('Net Commissionable Revenue', ca(s["net_commissionable"]), 'total'))
    rows.append((f'Less: Management Commissions ({mgmt_pct})', neg(s["mgmt_commissions"]), 'sub'))
    if s.get("tech_fee"):
        rows.append((s.get("tech_fee_label") or 'Less: Technical & Reporting Fee',
                     neg(s["tech_fee"]), 'sub'))
    # Tax on the manager's own fees. A member who charges none (rate 0) gets no row at all.
    if s.get("gst_on_mgmt") or float(co("fee_tax_rate", 0) or 0):
        rows.append((s.get("fee_gst_label") or f'Less: {tax_name()} on Management Fees ({tax_pct()})',
                     neg(s["gst_on_mgmt"]), 'sub'))
    rows.append(('Net Revenue', ca(s["net_revenue"]), 'total'))
    rows.append(('Less: Billable Expenses', neg(s["total_expenses"]), 'sub'))
    if s.get("tax_treatment") != "withheld":
        if s.get("pass_through_taxes"):
            rows.append(('Add: Guest Taxes Passed Through', ca(s["pass_through_taxes"]), 'sub'))
    if s.get("opening_carry_forward_amount"):
        oc = s["opening_carry_forward_amount"]
        rows.append((s.get("opening_carry_forward_label",
                           "Balance Carried Forward (prior month)").strip(),
                     neg(abs(oc)) if oc < 0 else ca(oc), 'sub'))
    if s.get("carry_forward_amount"):
        rows.append((s.get("carry_forward_label", "Add: Balance Carried Forward").strip(),
                     ca(s["carry_forward_amount"]), 'sub'))
    rows.append(('Net Income', ca(s["net_income"]), 'last'))

    # Reserve room for the closing balance line, the optional tax footnote and
    # the footer, then size rows to whatever is left. Never overflows the sheet.
    #
    # The tax note. Three shapes, one sentence each, so an owner (or their accountant) has a
    # monthly record of the guest tax charged on the property's bookings:
    #   - The manager held some of it: total charged, platform-remitted share, manager share.
    #   - The manager held none but the platforms charged tax: total, all platform-remitted.
    #   - Older payloads (no guest_taxes_total): the original withheld-only sentence.
    withheld = s.get("tax_treatment") == "withheld" and s.get("pass_through_taxes")
    gtot = s.get("guest_taxes_total") or 0.0
    held = s.get("pass_through_taxes") or 0.0
    plat = s.get("platform_remitted_taxes") or 0.0
    me = co("name", "your manager")
    if s.get("tax_treatment") == "withheld" and gtot:
        if held:
            note = (f'Guest-stay taxes charged on your bookings this month: '
                    f'{cur()}{ca(gtot)}. {cur()}{ca(plat)} was collected and remitted by the booking '
                    f'platforms; {cur()}{ca(held)} was collected by {me}, withheld from this statement '
                    f'and remitted on your behalf.')
        else:
            note = (f'Guest-stay taxes charged on your bookings this month: '
                    f'{cur()}{ca(gtot)}, all collected and remitted directly by the booking platforms. '
                    f'None was held by {me}.')
    elif withheld:
        note = (f'Guest-stay taxes of {cur()}{ca(held)} collected this month are withheld and '
                f'remitted to the tax authorities by {me} on your behalf.')
    else:
        note = None
    closing_h = 30 + (38 if note else 0)
    avail = y - (BOT + 24) - closing_h
    rh = max(13.0, min(19.0, avail / len(rows)))

    for lbl, val, kind in rows:
        indent = 13 if kind == 'sub' else 0
        fn = SANS_M if kind in ('total', 'last') else SANS
        col_l = MUTED if kind == 'sub' else INK
        text(c, LM + indent, y - rh + 5.5, lbl, fn, 9.2, col_l)
        text(c, W - LM, y - rh + 5.5, val, fn, 9.2, MUTED if kind == 'sub' else INK, 'R')
        y -= rh
        rule(c, LM, y, CW, INK if kind == 'last' else RULE_FAINT, 1.0 if kind == 'last' else 0.5)

    y -= 20
    text(c, LM, y, 'Balance Due to Owner', DISPLAY, 16, INK)
    text(c, W - LM, y, f'{cur()}{ca(s["balance_due_to_owner"])}', DISPLAY_M, 19, BRASS, 'R')

    if note:
        y -= 15
        for ln in wrap(c, note, SANS, 7.4, CW * 0.82):
            text(c, LM, y, ln, SANS, 7.4, MUTED)
            y -= 10

    footer(c, page_label(1, PAGES))


# ── PAGE 2 · RESERVATION DETAIL ───────────────────────────────────────────────
# Reservation rows are 38 to 56pt tall (the date stack on the left is fixed, so a row cannot
# legibly shrink below 38). Under the table sit the totals bar and the performance strip:
# 22 + 26 + 16 + 33 = 97pt from the table's last rule to the strip's sub-label baseline, and
# that baseline needs to clear the footer rule at BOT + 9. Rows beyond what one page
# holds flow onto continuation pages; the totals and the strip pin to the last one.
ROW_MIN, ROW_MAX = 38.0, 56.0
TABLE_TOP = TOP - 54 - 36 - 24 - 7           # header rule, title, column labels, table rule
LAST_RESERVE = BOT + 120                     # totals bar + strip + 14pt above the footer rule
CONT_RESERVE = BOT + 24                      # footer only
CAP_LAST = int((TABLE_TOP - LAST_RESERVE) // ROW_MIN)   # 12 rows on a page that also carries the totals
CAP_CONT = int((TABLE_TOP - CONT_RESERVE) // ROW_MIN)   # 15 rows on a page that continues

WORDS = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten',
         'eleven', 'twelve']


def word(n):
    return WORDS[n] if n < len(WORDS) else str(n)


def page_label(i, n):
    return f'{word(i).capitalize()} of {word(n)}'


def reservation_chunks(R):
    """Split the reservation rows across pages. One page whenever the rows fit above the
    totals block; otherwise the fewest pages that can hold them, filled evenly so no page is
    cramped while another is nearly empty. The last chunk always fits with the totals."""
    n = len(R)
    if n == 0:
        return []
    if n <= CAP_LAST:
        return [R]
    k = 2
    while (k - 1) * CAP_CONT + CAP_LAST < n:
        k += 1
    # Even split when it fits; otherwise the last page takes its cap and the continuation pages
    # share the rest (they can, by the choice of k). An even split alone overloaded the last
    # page at 26, 27, 39, 41... stays and tripped the assert below after the number was reserved.
    def balanced(total, pages):
        base, extra = divmod(total, pages)
        return [base + 1] * extra + [base] * (pages - extra)
    if -(-n // k) > CAP_LAST:                 # an even split would overload the last page
        sizes = balanced(n - CAP_LAST, k - 1) + [CAP_LAST]
    else:
        sizes = balanced(n, k)
    chunks, i = [], 0
    for sz in sizes:
        chunks.append(R[i:i + sz]); i += sz
    assert i == n and all(chunks) and len(chunks[-1]) <= CAP_LAST \
        and all(len(ch) <= CAP_CONT for ch in chunks[:-1])
    return chunks


def page2(c):
    R = D["reservations"]
    if not R:
        return
    month = D["report_month"]
    prop = D["property"]
    nights = sum(r[1] for r in R)
    days = D.get("days_in_month")
    occ = f' · {round(nights / days * 100)}% occupancy' if days else ''
    chunks = reservation_chunks(R)

    # columns: stay | gross | cleaning | net rev | commission | net to owner
    cols = [LM, LM + 132, LM + 202, LM + 273, LM + 349, LM + 428, LM + CW]

    for pi, rows in enumerate(chunks):
        last = pi == len(chunks) - 1
        if pi:
            c.showPage()
        y = header(c, right_line=f'{prop} · {month}')

        y -= 36
        text(c, LM, y, 'Reservation detail', DISPLAY, 30, INK)
        cont = f' · page {pi + 1} of {len(chunks)}' if len(chunks) > 1 else ''
        eyebrow(c, W - LM, y + 4, f'{len(R)} stays · {nights} nights{occ}{cont}', 'R', MUTED, 7.2)

        y -= 24
        eyebrow(c, cols[0], y, 'Stay', size=6.0)
        for i, lbl in enumerate(['Gross', 'Cleaning', 'Net Rev.', 'Commission', 'Net to Owner']):
            eyebrow(c, cols[i + 2], y, lbl, 'R', size=6.0)
        y -= 7
        rule(c, LM, y, CW, INK, 0.7)

        avail = y - (LAST_RESERVE if last else CONT_RESERVE)
        rh = max(ROW_MIN, min(ROW_MAX, avail / len(rows)))

        for r in rows:
            dates, n, platform, code = r[0], r[1], r[2], r[3]
            gross, net_comm, comm, net_owner = r[4], r[5], r[6], r[7]
            cleaning = r[8] if len(r) > 8 else round(gross - net_comm, 2)
            mid = y - rh / 2

            text(c, cols[0], mid + 6, dates, DISPLAY, 17, INK)
            text(c, cols[0], mid - 4, f'{n} night{"s" if n != 1 else ""} · {platform}', SANS, 7.6, MUTED)
            text(c, cols[0], mid - 15, f'{code}', MONO, 6.4, FAINT)

            text(c, cols[2], mid - 3, ca(gross), SANS, 9.2, INK, 'R')
            text(c, cols[3], mid - 3, neg(cleaning), SANS, 9.2, MUTED, 'R')
            text(c, cols[4], mid - 3, ca(net_comm), SANS, 9.2, INK, 'R')
            text(c, cols[5], mid - 3, neg(comm), SANS, 9.2, MUTED, 'R')
            text(c, cols[6], mid - 6, ca(net_owner), DISPLAY, 17, INK, 'R')

            y -= rh
            rule(c, LM, y, CW, RULE_FAINT, 0.5)

        if not last:
            eyebrow(c, W - LM, y - 14, 'continued on the next page', 'R', MUTED, 6.4)
            footer(c, page_label(2 + pi, PAGES))
            continue

        # totals
        t_gross = sum(r[4] for r in R)
        t_clean = sum((r[8] if len(r) > 8 else round(r[4] - r[5], 2)) for r in R)
        t_netc = sum(r[5] for r in R)
        t_comm = sum(r[6] for r in R)
        t_owner = sum(r[7] for r in R)

        rule(c, LM, y, CW, INK, 1.0)
        y -= 22
        eyebrow(c, cols[0], y + 4, f'Total · {len(R)} stays', size=6.4)
        text(c, cols[2], y + 3, ca(t_gross), SANS_M, 9.2, INK, 'R')
        text(c, cols[3], y + 3, neg(t_clean), SANS_M, 9.2, MUTED, 'R')
        text(c, cols[4], y + 3, ca(t_netc), SANS_M, 9.2, INK, 'R')
        text(c, cols[5], y + 3, neg(t_comm), SANS_M, 9.2, MUTED, 'R')
        text(c, cols[6], y, ca(t_owner), DISPLAY_M, 20, BRASS, 'R')

        # performance strip
        y -= 26
        rule(c, LM, y, CW)
        y -= 16
        adr = t_gross / nights if nights else 0
        stats = [('Occupancy', f'{round(nights / days * 100)}%' if days else '—',
                  f'{nights} of {days} nights' if days else f'{nights} nights'),
                 ('Average Daily Rate', f'${adr:,.0f}', 'gross ÷ nights'),
                 ('RevPAR', f'${t_gross / days:,.0f}' if days else '—',
                  f'gross ÷ {days} days' if days else ''),
                 ('Average Stay', f'{nights / len(R):.1f}', 'nights per booking')]
        cw4 = CW / 4
        for i, (lbl, val, sub) in enumerate(stats):
            cx = LM + i * cw4
            eyebrow(c, cx, y, lbl, size=6.0)
            text(c, cx, y - 21, val, DISPLAY, 23, INK)
            text(c, cx, y - 33, sub, SANS, 7.6, MUTED)

        footer(c, page_label(2 + pi, PAGES))


# ── PAGE 3 · INVOICE ──────────────────────────────────────────────────────────
def page3(c):
    prop = D["property"]
    month = D["report_month"]
    items = D.get("invoice_items", [])
    y = header(c, right_line=f'{prop} · {month}')

    y -= 36
    text(c, LM, y, 'Invoice', DISPLAY, 32, INK)
    text(c, LM, y - 14, f'No. {D.get("invoice_no", "")}', MONO, 8.5, MUTED)

    idate = D.get("invoice_date", "")
    meta = [('Issued', idate), ('Due', idate), ('Terms', 'Due on receipt')]
    mx = W - LM
    for lbl, val in reversed(meta):
        wgt = max(c.stringWidth(val, SANS, 9.2), c.stringWidth(lbl.upper(), SANS_M, 6.0) * 1.3)
        eyebrow(c, mx - wgt, y + 2, lbl, size=6.0)
        text(c, mx - wgt, y - 11, val, SANS, 9.2, INK)
        mx -= wgt + 28

    y -= 30
    rule(c, LM, y, CW)
    y -= 13
    eyebrow(c, LM, y, 'From', size=6.0)
    eyebrow(c, LM + CW / 2, y, 'Bill To', size=6.0)
    y -= 12
    frm = [co("name", "Your Company")] + [x for x in (co("address"), tax_id_line(), contact_line()) if x]
    to = [D.get("owner_name", "Property Owner"), prop] + \
         [l for l in (D.get("owner_address") or '').split('\n') if l]
    for i, lines in enumerate((frm, to)):
        cx = LM + i * (CW / 2)
        yy = y
        text(c, cx, yy, lines[0], SANS, 9.4, INK)
        yy -= 12
        for t in lines[1:]:
            text(c, cx, yy, t, SANS, 8.2, MUTED)
            yy -= 10.5
    y -= 66

    # line items
    c_num, c_desc, c_rate, c_amt, c_tax = LM, LM + 20, LM + CW - 190, LM + CW - 108, LM + CW
    eyebrow(c, c_num, y, '#', size=6.0)
    eyebrow(c, c_desc, y, 'Service & Description', size=6.0)
    eyebrow(c, c_rate, y, 'Rate', 'R', size=6.0)
    eyebrow(c, c_amt, y, 'Amount', 'R', size=6.0)
    eyebrow(c, c_tax, y, 'Tax', 'R', size=6.0)
    y -= 7
    rule(c, LM, y, CW, INK, 0.7)

    desc_w = c_rate - c_desc - 26
    for item in items:
        num, svc, desc, rate, amt, tax = item[0], item[1], item[2], item[3], item[4], item[5]
        lines = wrap(c, str(desc), SANS, 8.0, desc_w)
        rh = 22 + (len(lines) - 1) * 9.5
        top = y
        text(c, c_num, top - 12, str(num), SANS, 8.2, FAINT)
        text(c, c_desc, top - 12, str(svc), SANS, 9.2, INK)
        yy = top - 22
        for ln in lines:
            text(c, c_desc, yy, ln, SANS, 8.0, MUTED)
            yy -= 9.5
        text(c, c_rate, top - 12, str(rate), SANS, 8.6, MUTED, 'R')
        text(c, c_amt, top - 12, str(amt), SANS, 9.2, INK, 'R')
        tax_s = str(tax)
        text(c, c_tax, top - 12, tax_s, SANS, 7.4,
             FAINT if tax_s.strip() in ('', '-') else OLIVE, 'R')
        y = top - rh - 8
        rule(c, LM, y, CW, RULE_FAINT, 0.5)

    # totals
    y -= 18
    sub = D.get("invoice_subtotal", 0)
    gst_base = D.get("invoice_gst_taxable", 0)
    gst = D.get("invoice_gst", 0)
    total = D.get("invoice_total_due", 0)
    text(c, W - LM - 96, y, 'Subtotal', SANS, 9.2, MUTED, 'R')
    text(c, W - LM, y, ca(sub), SANS, 9.2, INK, 'R')
    if gst or float(co("fee_tax_rate", 0) or 0):
        y -= 15
        text(c, W - LM - 96, y, f'{tax_name()} @ {tax_pct()} on {ca(gst_base)}', SANS, 9.2, MUTED, 'R')
        text(c, W - LM, y, ca(gst), SANS, 9.2, INK, 'R')
    y -= 8
    rule(c, LM + CW * 0.5, y, CW * 0.5)

    y -= 16
    BH = 46
    block(c, LM, y - BH, CW, BH, OLIVE_DEEP)
    eyebrow(c, LM + 24, y - BH / 2 - 3, 'Total Due', color=CREAM_DIM, size=6.8)
    text(c, W - LM - 24, y - BH / 2 - 9, f'{cur()}{ca(total)}', DISPLAY_M, 26, CREAM, 'R')

    text(c, W / 2, BOT + 34, f'Thank you for trusting {co("name", "us")} to care for {prop}.',
         DISPLAY_I, 12, OLIVE, 'C')
    footer(c, page_label(PAGES, PAGES),
           note=' · '.join(x for x in ('Invoice due on receipt', contact_line() and 'Questions? ' + contact_line()) if x))


# ── ASSEMBLE ──────────────────────────────────────────────────────────────────
def build(output_path):
    global PAGES
    chunks = reservation_chunks(D.get("reservations") or [])
    PAGES = 2 + len(chunks)                  # summary + reservation page(s) + invoice
    c = CV.Canvas(output_path, pagesize=letter)
    page1(c); c.showPage()
    if chunks:
        page2(c); c.showPage()
    page3(c); c.save()
    print(f'PDF saved: {output_path}')


def main():
    parser = argparse.ArgumentParser(description="Build an owner statement PDF")
    parser.add_argument("--data", required=True, help="Path to statement data JSON")
    parser.add_argument("--output", required=True, help="Output PDF path")
    args = parser.parse_args()

    global D
    with open(args.data, "r", encoding="utf-8") as f:
        D = json.load(f)
    apply_company(D)

    os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
    build(args.output)


if __name__ == "__main__":
    main()
