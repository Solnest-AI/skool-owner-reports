"""Monthly reporting. Local file inputs only. Pass the path to a private JSON report."""
import json,sys,re,io
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import os, datetime as _dt
from pypdf import PdfReader,PdfWriter
cfg=Path(sys.argv[1]).resolve()
props=json.loads(cfg.read_text(encoding="utf-8-sig"))
REPORT_MONTH=props['month']
company=props['company']
def local(name):
    file=(cfg.parent/name).resolve()
    if not file.is_relative_to(cfg.parent) or not file.is_file():raise ValueError('File missing or outside report folder')
    return file

_rm = _dt.datetime.strptime(REPORT_MONTH, "%B %Y")
_nm = (_rm.replace(day=28) + _dt.timedelta(days=8)).replace(day=1)
MONTH_WORD   = _rm.strftime("%B")
NEXT_WORD    = _nm.strftime("%B")
NEXT_LABEL   = _nm.strftime("%B %Y").upper()
MONTH_KEY    = _rm.strftime("%B%Y")
MONTH_FOLDER = MONTH_KEY.lower()

PAPER      = (245, 242, 234)
INK        = ( 28,  28,  25)
OLIVE      = (111, 110,  91)
OLIVE_DEEP = ( 62,  62,  51)
MUTED      = (133, 127, 112)
FAINT      = (163, 157, 140)
BRASS      = (169, 129,  75)
BRASS_LT   = (216, 178, 122)
CREAM      = (245, 242, 234)
CREAM_DIM  = (195, 191, 166)
BODY       = ( 70,  66,  58)
RULE       = (218, 214, 203)
RULE_FAINT = (231, 227, 217)
BAR_FAINT  = (213, 210, 200)
FOOT       = (154, 148, 132)
WHITE      = (255, 255, 255)
COVER_INK  = ( 38,  38,  31)
W, H = 1275, 1650
LM   = 88
CW   = W - 2 * LM

HERE       = os.path.dirname(os.path.abspath(__file__))

OUT_BASE=cfg.parent
LOGO_WHITE=LOGO_DARK=None
PHOTO_DIR=OUT_BASE
def _font_path(filename):
    for d in [os.path.join(HERE,"owner-statements","fonts")]:
        p = os.path.join(d, filename)
        if os.path.exists(p):
            return p
    raise FileNotFoundError(f"{filename} not found in any of: {FONT_DIRS}")


P_DISP     = _font_path("CormorantGaramond-Light.ttf")
P_DISP_R   = _font_path("CormorantGaramond-Regular.ttf")
P_DISP_M   = _font_path("CormorantGaramond-Medium.ttf")
P_DISP_I   = _font_path("CormorantGaramond-LightItalic.ttf")
P_SANS     = _font_path("InterTight-Regular.ttf")
P_SANS_M   = _font_path("InterTight-Medium.ttf")
P_SANS_SB  = _font_path("InterTight-SemiBold.ttf")


def f(path, size):
    return ImageFont.truetype(path, size)


F_COVER_NAME = f(P_DISP,   118)
F_TITLE      = f(P_DISP,    66)
F_TITLE_SM   = f(P_DISP,    52)
F_FIG_LG     = f(P_DISP,    50)
F_FIG        = f(P_DISP,    45)
F_FIG_SM     = f(P_DISP,    40)
F_STEP_NO    = f(P_DISP_R,  46)
F_STEP_HEAD  = f(P_DISP,    34)
F_BLOCK_FIG  = f(P_DISP_M,  72)
F_DISP_ITAL  = f(P_DISP_I,  30)
F_ITAL_SM    = f(P_DISP_I,  26)
F_QUOTE      = f(P_DISP_I,  36)
F_PAGEPOS    = f(P_DISP,    17)
F_BODY_LG    = f(P_SANS,    21)
F_BODY       = f(P_SANS,    20)
F_BODY_SM    = f(P_SANS,    17)
F_BODY_M     = f(P_SANS_M,  20)
F_META       = f(P_SANS,    16)
F_FOOTER     = f(P_SANS,    13)
F_EYE        = f(P_SANS_M,  13)
F_EYE_SM     = f(P_SANS_M,  12)
F_EYE_SB     = f(P_SANS_SB, 13)


def tracked(draw, xy, text, font, fill, track=3.4, anchor_r=False):
    """PIL has no letter-spacing; draw char by char. Returns total width."""
    text = str(text)
    total = sum(draw.textlength(ch, font=font) + track for ch in text) - track
    x, y = xy
    if anchor_r:
        x -= total
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill)
        x += draw.textlength(ch, font=font) + track
    return total


def eyebrow(draw, x, y, s, fill=OLIVE, font=F_EYE, right=False):
    return tracked(draw, (x, y), str(s).upper(), font, fill,
                   track=font.size * 0.26, anchor_r=right)


def hline(draw, x, y, w, fill=RULE, width=1):
    draw.rectangle([x, y, x + w, y + width - 1], fill=fill)


def page_canvas():
    return Image.new("RGB", (W, H), PAPER)


_SCRATCH = ImageDraw.Draw(Image.new("RGB", (10, 10)))


def wrap_to_width(text, font, max_px, draw=None):
    """Wrap by pixel width - layout rule locked 2026-05-15. Never textwrap.fill."""
    draw = draw or _SCRATCH
    words = str(text).split()
    lines, current = [], []
    for w in words:
        test = " ".join(current + [w])
        if draw.textlength(test, font=font) <= max_px:
            current.append(w)
        else:
            if current:
                lines.append(" ".join(current))
            current = [w]
    if current:
        lines.append(" ".join(current))
    return "\n".join(lines)


def fit_text(text, font_path, max_size, min_size, max_w, draw=None):
    """Largest font at `font_path` that renders `text` within max_w pixels."""
    draw = draw or _SCRATCH
    size = max_size
    while size > min_size:
        ft = ImageFont.truetype(font_path, size)
        if draw.textlength(str(text), font=ft) <= max_w:
            return ft
        size -= 2
    return ImageFont.truetype(font_path, min_size)


def crop_to_portrait(img, tw, th):
    sw, sh = img.size
    tr, sr = tw / th, sw / sh
    if sr > tr:
        nw = int(sh * tr); left = (sw - nw) // 2
        img = img.crop((left, 0, left + nw, sh))
    else:
        nh = int(sw / tr); top = (sh - nh) // 2
        img = img.crop((0, top, sw, top + nh))
    return img.resize((tw, th), Image.LANCZOS)



def paste_logo(img,path,x,y,height):
    draw=ImageDraw.Draw(img)
    draw.text((x,y),company['name'],font=F_STEP_HEAD,fill=WHITE if height>100 else OLIVE)
def interior_header(draw, img, page_label, prop):
    """Cream page, dark logo top-left, right-hand identification, hairline."""
    top, logo_h = 58, 78
    paste_logo(img, LOGO_DARK, LM, top, logo_h)
    eyebrow(draw, W - LM, top + 6, page_label, right=True)
    draw.text((W - LM, top + 34), f"{prop['name']}  ·  {prop['month']}",
              font=F_META, fill=MUTED, anchor="ra")
    y = top + logo_h + 26
    hline(draw, LM, y, CW)
    return y


def footer_line(draw, page_num, note=None, position=None):
    y = H - 76
    hline(draw, LM, y, CW)
    draw.text((LM, y + 16),
              note or company["footer"],
              font=F_FOOTER, fill=FOOT)
    draw.text((W - LM, y + 12), position or f"Page {page_num}",
              font=F_PAGEPOS, fill=OLIVE, anchor="ra")


def page_title(draw, lm, y, title, sub=None):
    draw.text((lm, y), str(title), font=F_TITLE, fill=INK)
    if sub:
        eyebrow(draw, lm, y + 96, sub, fill=MUTED)
    return y + (140 if sub else 108)


def figure_row(draw, y, items, big_index=None, pad=38):
    """Hairline-divided figure columns: [(label, value, sub), ...]."""
    n = len(items)
    col = CW // n
    hline(draw, LM, y, CW)
    for i, (lbl, val, sub) in enumerate(items):
        x = LM + i * col
        if i:
            draw.rectangle([x - 16, y, x - 15, y + 2 * pad + 76], fill=RULE)
        eyebrow(draw, x, y + pad, lbl, font=F_EYE_SM)
        draw.text((x, y + pad + 24), str(val),
                  font=F_FIG_LG if i == big_index else F_FIG,
                  fill=BRASS if i == big_index else INK)
        if sub:
            draw.text((x, y + pad + 90), str(sub), font=F_BODY_SM, fill=MUTED)
    y += 2 * pad + 76
    hline(draw, LM, y, CW)
    return y


def olive_block(draw, y, height, label, value, note=None):
    """The single filled block per page."""
    draw.rectangle([LM, y, LM + CW, y + height], fill=OLIVE_DEEP)
    eyebrow(draw, LM + 38, y + 34, label, fill=CREAM_DIM)
    if note:
        draw.text((LM + 38, y + 64), note, font=F_DISP_ITAL, fill=(184, 180, 162))
    draw.text((W - LM - 38, y + height // 2), str(value), font=F_BLOCK_FIG,
              fill=CREAM, anchor="rm")
    return y + height


def text_block(draw, x, y, width, label, body, font=F_BODY, line_h=36, heavy=False):
    """Eyebrow + hairline + pixel-wrapped body. Replaces v8's filled cards."""
    eyebrow(draw, x, y, label)
    hline(draw, x, y + 26, width, INK if heavy else RULE_FAINT)
    wrapped = wrap_to_width(body, font, width)
    draw.multiline_text((x, y + 48), wrapped, font=font, fill=BODY, spacing=13)
    return y + 48 + len(wrapped.split("\n")) * line_h


def bullets(draw, x, y, width, items, font=F_BODY, line_h=35, gap=22, dot=OLIVE):
    for it in items:
        wrapped = wrap_to_width(it, font, width - 26)
        draw.ellipse([x, y + 12, x + 8, y + 20], fill=dot)
        draw.multiline_text((x + 26, y), wrapped, font=font, fill=BODY, spacing=12)
        y += len(wrapped.split("\n")) * line_h + gap
    return y


def protection_gradient(img):
    """Vertical scrim (dark top, dark bottom) so type stays legible on photo."""
    grad = Image.new("L", (1, H))
    px = grad.load()
    for yy in range(H):
        t = yy / H
        if t < 0.38:
            a = 190 - int(150 * (t / 0.38))
        elif t < 0.55:
            a = 40
        else:
            a = 40 + int(200 * ((t - 0.55) / 0.45))
        px[0, yy] = min(a, 240)
    img.paste(Image.new("RGB", (W, H), COVER_INK), (0, 0), grad.resize((W, H)))


def build_cover(prop):
    raw = Image.open(local(prop["photo"])).convert("RGB") if prop.get("photo") else Image.new("RGB",(W,H),OLIVE_DEEP)
    bg = crop_to_portrait(raw, W, H)
    protection_gradient(bg)
    draw = ImageDraw.Draw(bg)

    paste_logo(bg, LOGO_WHITE, LM, 78, 122)
    eyebrow(draw, W - LM, 96, "Monthly Owner Report", fill=(226, 222, 208), right=True)

    fig_y = H - 208
    hline(draw, LM, fig_y - 34, CW, (150, 146, 132))
    figs = [("Occupancy", f"{prop['occupancy']}%", WHITE),
            ("Gross Revenue", f"${prop['revenue']:,.2f}", WHITE)]
    if prop["owner_payout"] is not None:
        figs.append(("Your Payout", f"${prop['owner_payout']:,.2f}", BRASS_LT))
    fx = LM
    for lbl, val, fill in figs:
        eyebrow(draw, fx, fig_y, lbl, fill=(206, 202, 188), font=F_EYE_SM)
        draw.text((fx, fig_y + 26), val, font=F_FIG, fill=fill)
        fx += max(280, int(draw.textlength(val, font=F_FIG)) + 130)

    meta_y = fig_y - 100
    draw.text((LM, meta_y), f"Prepared for {prop['owners']}",
              font=F_DISP_ITAL, fill=(226, 222, 208))
    eye_y = meta_y - 48
    eyebrow(draw, LM, eye_y, prop["month"], fill=(226, 222, 208))

    name_font = fit_text(prop["name"], P_DISP, 118, 74, CW, draw)
    draw.text((LM, eye_y - 40), prop["name"], font=name_font, fill=WHITE, anchor="ls")
    hline(draw, LM, eye_y - 40 - name_font.size - 42, 92, BRASS, 2)
    return bg


def build_metrics(prop, page_num, position=None):
    img = page_canvas(); draw = ImageDraw.Draw(img)
    y = interior_header(draw, img, "Performance Metrics", prop)

    y = page_title(draw, LM, y + 46, f"{MONTH_WORD} performance",
                   f"{prop['month']} · {prop['days_available']} days available")

    y = olive_block(draw, y + 6, 136, "Gross Booking Revenue", f"${prop['revenue']:,.0f}",
                    f"{prop['reservations']} reservations · {prop['nights']} nights booked")

    y = figure_row(draw, y + 40, [
        ("Occupancy", f"{prop['occupancy']}%",
         f"{prop['nights']} of {prop['days_available']} nights"),
        ("Average Daily Rate", f"${prop['adr']}", "gross ÷ booked nights"),
        ("RevPAR", f"${prop['revpar']}", "gross ÷ available days"),
        ("Average Stay", f"{prop['avg_los']:.1f}", "nights per booking"),
    ])

    col_gap = 60
    col_w = (CW - col_gap) // 2
    y += 56
    y1 = text_block(draw, LM, y, col_w, "The Headline", prop["perf_narrative"])
    y2 = text_block(draw, LM + col_w + col_gap, y, col_w, "A Note From Your Manager",
                    prop["snapshot_note"])
    y = max(y1, y2) + 62

    eyebrow(draw, LM, y, "Channel Mix")
    hline(draw, LM, y + 26, CW, INK)
    y += 46
    total = sum(c[1] for c in prop["channels"]) or 1
    for name, count in prop["channels"]:
        share = count / total
        draw.text((LM, y), str(name), font=F_BODY, fill=INK)
        bar_x, bar_w = LM + 300, CW - 540
        draw.rectangle([bar_x, y + 10, bar_x + bar_w, y + 18], fill=(224, 220, 210))
        draw.rectangle([bar_x, y + 10, bar_x + int(bar_w * share), y + 18], fill=OLIVE_DEEP)
        draw.text((W - LM, y), f"{count} · {round(share * 100)}%", font=F_BODY,
                  fill=MUTED, anchor="ra")
        y += 42
        hline(draw, LM, y - 8, CW, RULE_FAINT)

    footer_line(draw, page_num, position=position)
    return img


def build_market(prop, page_num, position=None):
    img = page_canvas(); draw = ImageDraw.Draw(img)
    y = interior_header(draw, img, "Market Comparison", prop)

    y = page_title(draw, LM, y + 46, "Performance against the market",
                   prop["market_subtitle"])

    wrapped = wrap_to_width(prop["market_narrative"], F_BODY_LG, int(CW * 0.88))
    draw.multiline_text((LM, y), wrapped, font=F_BODY_LG, fill=BODY, spacing=14)
    y += len(wrapped.split("\n")) * 36 + 54

    eyebrow(draw, LM, y, "Measure", font=F_EYE_SM)
    eyebrow(draw, W - LM - 165, y, "Your Property", font=F_EYE_SM, right=True)
    eyebrow(draw, W - LM, y, "Market", font=F_EYE_SM, right=True)
    hline(draw, LM, y + 26, CW, INK)
    y += 44

    bar_x  = LM + 260
    bar_max = CW - 260 - 360
    for lbl, val, mkt, pre, suf in [
        ("Occupancy", prop['occupancy'], prop['occupancy_mkt'], "", "%"),
        ("Average Daily Rate", prop['adr'], prop['adr_mkt'], "$", ""),
        ("RevPAR", prop['revpar'], prop['revpar_mkt'], "$", ""),
        ("Revenue", prop['revenue'], prop['revenue_mkt'], "$", ""),
    ]:
        denom = max(val, mkt) or 1
        draw.text((LM, y + 20), lbl, font=F_BODY, fill=INK)
        draw.rectangle([bar_x, y + 16, bar_x + int(bar_max * val / denom), y + 25],
                       fill=OLIVE_DEEP)
        draw.rectangle([bar_x, y + 36, bar_x + int(bar_max * mkt / denom), y + 45],
                       fill=BAR_FAINT)
        draw.text((W - LM - 165, y + 6), f"{pre}{val:,.0f}{suf}", font=F_FIG_SM,
                  fill=INK, anchor="ra")
        draw.text((W - LM, y + 6), f"{pre}{mkt:,.0f}{suf}", font=F_FIG_SM,
                  fill=MUTED, anchor="ra")
        y += 74
        hline(draw, LM, y - 10, CW, RULE_FAINT)

    y += 16
    draw.rectangle([LM, y + 6, LM + 28, y + 14], fill=OLIVE_DEEP)
    draw.text((LM + 40, y - 4), prop["name"], font=F_BODY_SM, fill=MUTED)
    lx = LM + 40 + int(draw.textlength(prop["name"], font=F_BODY_SM)) + 46
    draw.rectangle([lx, y + 6, lx + 28, y + 14], fill=BAR_FAINT)
    draw.text((lx + 40, y - 4), prop["market_legend"], font=F_BODY_SM, fill=MUTED)
    y += 40
    draw.text((LM, y), "ADR = gross revenue ÷ booked nights   ·   "
                       "RevPAR = gross revenue ÷ available days",
              font=F_BODY_SM, fill=FAINT)
    y += 62

    text_block(draw, LM, y, CW, "What This Means For You", prop["market_perf"],
               font=F_BODY, heavy=True)

    footer_line(draw, page_num, position=position)
    return img


def build_outlook(prop, page_num, position=None):
    img = page_canvas(); draw = ImageDraw.Draw(img)
    y = interior_header(draw, img, "Outlook", prop)

    y = page_title(draw, LM, y + 46, "Booking insights",
                   f"Where {MONTH_WORD} landed, and what {NEXT_WORD} looks like")

    y = figure_row(draw, y + 6, [
        ("Reservations", str(prop['reservations']), f"in {MONTH_WORD}"),
        ("Nights Booked", str(prop['nights']), f"of {prop['days_available']} available"),
        ("Average Stay", f"{prop['avg_los']:.1f}", "nights per booking"),
    ], pad=44)

    y += 64
    eyebrow(draw, LM, y, f"Looking ahead · {NEXT_LABEL}")
    hline(draw, LM, y + 26, CW, INK)
    y += 52
    col = CW // 3
    for i, (val, lbl, sub) in enumerate([
        (f"{prop['next30_occ']}%", "Projected Occupancy",
         f"market pace {prop['next30_mkt']}%"),
        (f"${prop['rec_base']}", "Recommended Base Rate", "PriceLabs, 30-day window"),
        (f"${prop['top_night']}", f"Top Confirmed {NEXT_WORD} Night", ""),
    ]):
        x = LM + i * col
        if i:
            draw.rectangle([x - 16, y, x - 15, y + 120], fill=RULE)
        eyebrow(draw, x, y, lbl, font=F_EYE_SM)
        draw.text((x, y + 26), val, font=F_FIG, fill=BRASS if i == 0 else INK)
        if sub:
            draw.text((x, y + 98), sub, font=F_BODY_SM, fill=MUTED)
    y += 140
    hline(draw, LM, y, CW)

    y += 64
    text_block(draw, LM, y, int(CW * 0.94), "Pricing Strategy", prop["outlook_note"],
               font=F_BODY, heavy=True)

    footer_line(draw, page_num, position=position)
    return img


def build_closing(prop, page_num, position=None):
    img = page_canvas(); draw = ImageDraw.Draw(img)
    y = interior_header(draw, img, "Questions", prop)

    y += 96
    draw.text((LM, y), "Questions, anytime", font=F_TITLE, fill=INK)
    draw.text((LM, y + 104), "We can walk through any line with you.",
              font=F_DISP_ITAL, fill=OLIVE)
    y += 180

    eyebrow(draw, LM, y, "Reach Out Anytime")
    hline(draw, LM, y + 26, CW, INK)
    y += 58
    draw.text((LM, y), company["contact"], font=F_TITLE_SM, fill=INK)
    y += 78
    draw.text((LM, y), company["name"], font=F_BODY, fill=MUTED)
    y += 58
    for lbl, val in [("Phone", company["phone"]), ("Email", company["email"])]:
        eyebrow(draw, LM, y + 6, lbl, font=F_EYE_SM, fill=MUTED)
        draw.text((LM + 170, y - 2), val, font=F_BODY_M, fill=INK)
        y += 46
        hline(draw, LM, y - 10, CW, RULE_FAINT)

    ty = H - 480
    thank = f"Thank you for trusting {company['name']} with {prop['name']} this month."
    tf = fit_text(thank, P_DISP, 44, 26, CW, draw)
    draw.text((W // 2, ty), thank, font=tf, fill=INK, anchor="mm")
    draw.text((W // 2, ty + 84), "Thoughtfully designed.  Soulfully lived.",
              font=F_QUOTE, fill=OLIVE, anchor="mm")

    band_top, band_h = H - 250, 130
    draw.rectangle([0, band_top, W, band_top + band_h], fill=OLIVE_DEEP)

    draw.text((W//2,band_top+band_h//2),company["name"],font=F_STEP_HEAD,fill=WHITE,anchor="mm")
    footer_line(draw,page_num,position=position)
    return img
_WORDS = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
          "ten", "eleven", "twelve"]


def position_label(n, total):
    """'Two of eleven' - spelled-out page position, per the design system."""
    if n <= len(_WORDS) and total <= len(_WORDS):
        return f"{_WORDS[n - 1].capitalize()} of {_WORDS[total - 1]}"
    return f"Page {n}"

def build(prop):
    sm=local(prop['book_pdf'])
    if sm.suffix.lower()!='.pdf':raise ValueError('Expected a statement PDF')
    pages=PdfReader(sm).pages
    if not len(pages):raise ValueError('Empty statement')
    total=len(pages)+5
    if not 0<=prop["nights"]<=prop["days_available"]<=31 or prop["days_available"]<1:raise ValueError('Check booked and available nights.')
    if len(prop["channels"])>4 or sum(c[1] for c in prop["channels"])!=prop["reservations"]:raise ValueError('Use up to four channel rows that reconcile to total bookings.')
    for key in ['next30_occ','next30_mkt','occupancy_mkt']:
        if not 0<=prop[key]<=100:raise ValueError(key)
    prop["occupancy"]=round(100*prop["nights"]/prop["days_available"],1)
    prop["adr"]=round(prop["revenue"]/prop["nights"],2) if prop["nights"] else "N/A"
    prop["revpar"]=round(prop["revenue"]/prop["days_available"],2)
    prop["avg_los"]=prop["nights"]/prop["reservations"] if prop["reservations"] else 0
    if not prop["nights"] or not prop["reservations"]:raise ValueError('No stays. Use the statement on its own.')
    path=cfg.with_name(cfg.stem+'-'+MONTH_KEY+'-OwnerPackage.pdf')
    if path.exists():raise FileExistsError('Use a new version of your report JSON to keep the existing package.')
    doc=PdfWriter()
    def add(image):
        buf=io.BytesIO()
        image.convert('RGB').save(buf,format="PDF",resolution=150,quality=95)
        buf.seek(0)
        doc.add_page(PdfReader(buf).pages[0])
    add(build_cover(prop))
    for n,fn in enumerate([build_metrics,build_market,build_outlook],2):
        add(fn(prop,n,position_label(n,total)))
    for page in pages:doc.add_page(page)
    add(build_closing(prop,total,position_label(total,total)))
    tmp=io.BytesIO()
    doc.write(tmp)
    tmp.seek(0)
    if len(PdfReader(tmp).pages)!=total:raise ValueError("Page count mismatch")
    with path.open('xb') as f:f.write(tmp.getvalue())
    print(path,total,'pages')
build(props)