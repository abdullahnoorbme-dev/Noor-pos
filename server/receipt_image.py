"""Draws the thermal receipt as a picture, so logo, table and Urdu print the same everywhere."""
import os
import re
import unicodedata
from PIL import Image, ImageDraw, ImageFont
FILES = {"Arial": ("arial", "arialbd"), "Segoe UI": ("segoeui", "segoeuib"), "Tahoma": ("tahoma", "tahomabd"),
         "Verdana": ("verdana", "verdanab"), "Times New Roman": ("times", "timesbd"), "Courier New": ("cour", "courbd")}

def font(name, size, bold=False):
    for f in (FILES.get(name, FILES["Arial"])[bold], "DejaVuSans-Bold" if bold else "DejaVuSans"):
        try:
            return ImageFont.truetype(f + ".ttf", size, layout_engine=ImageFont.Layout.BASIC)
        except OSError:
            pass
    return ImageFont.load_default(size)

# Joined letter shapes, read from Python's own Unicode tables (no extra packages needed).
FORMS = {}
for _c in list(range(0xFB50, 0xFC00)) + list(range(0xFE70, 0xFEFD)):
    _d = unicodedata.decomposition(chr(_c)).split()
    if _d and _d[0] in ("<isolated>", "<final>", "<initial>", "<medial>"):
        FORMS.setdefault("".join(chr(int(x, 16)) for x in _d[1:]), {})[_d[0][1:-1]] = chr(_c)

def shape(t):
    """Join Urdu/Arabic letters and put them in right-to-left display order."""
    t = str(t)
    if not any("\u0600" <= c <= "\u06ff" for c in t):
        return t
    out, joined, i = [], False, 0
    while i < len(t):
        key, step = t[i], 1
        if t[i:i + 2] in FORMS and t[i] == "\u0644":
            key, step = t[i:i + 2], 2
        f = FORMS.get(key)
        if not f:
            out.append(key)
            joined = False
        else:
            nxt = FORMS.get(t[i + step:i + step + 1], {})
            before = joined and "final" in f
            after = "initial" in f and "final" in nxt
            want = "medial" if before and after else "final" if before else "initial" if after else "isolated"
            out.append(f.get(want, key))
            joined = after
        i += step
    # reverse for display, keeping numbers and English words readable
    return "".join(x if re.match(r"[A-Za-z0-9]", x) else x[::-1]
                   for x in reversed(re.findall(r"[A-Za-z0-9.,:/%+-]*[A-Za-z0-9]|.", "".join(out))))

def render(d, cfg, logo=None):
    W = int(cfg["printer_dots"])
    px = max(14, int(int(cfg["rc_font_size"]) * 2 * W / 576))
    name, theme = cfg["rc_font"], cfg["rc_theme"]
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    heads = ("Qty", "Rate", "Disc", "Amount")
    sums = [sum(l[1] for l in d["lines"]), None, sum(l[3] for l in d["lines"]), sum(l[4] for l in d["lines"])]
    while True:  # shrink the text until every column fits on this paper
        R, B = font(name, px, theme == "Bold"), font(name, px, True)
        gap = max(8, px // 2)
        widths = []
        for n, head in enumerate(heads):
            cells = [head] + ["%.2f" % l[n + 1] for l in d["lines"]] + (["%.2f" % sums[n]] if sums[n] is not None else [])
            widths.append(int(max(probe.textlength(c, font=B) for c in cells)) + gap)
        desc = W - 8 - sum(widths)
        if desc >= W * .3 or px <= 12:
            break
        px -= 1
    H = font(name, int(px * 1.25), True)
    U = ImageFont.truetype(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "FreeSerifBold.ttf"),
                           int(px * 1.15), layout_engine=ImageFont.Layout.BASIC)
    img = Image.new("L", (W, 6000), 255)
    g = ImageDraw.Draw(img)
    y, line = 4, int(px * 1.4)

    def put(t, x, f=R, anchor="la", fill=0):
        g.text((x, y), shape(t), font=f, fill=fill, anchor=anchor)

    def rule():
        nonlocal y
        if theme != "Minimal":
            g.line((0, y + 3, W, y + 3), fill=0, width=3 if theme == "Bold" else 2)
        y += 10

    def wrap(t, f, width):
        rows, cur = [], ""
        for word in str(t).split():
            trial = (cur + " " + word).strip()
            if cur and g.textlength(shape(trial), font=f) > width:
                rows.append(cur)
                cur = word
            else:
                cur = trial
        return rows + [cur] if cur else rows

    def centre(t, f=R):
        nonlocal y
        for row in wrap(t, f, W - 8):
            put(row, W // 2, f, "ma")
            y += int(f.size * 1.5)

    if logo and os.path.isfile(logo):
        src = Image.open(logo).convert("RGBA")
        flat = Image.new("RGBA", src.size, "white")
        flat.alpha_composite(src)
        w = int(W * int(cfg["rc_logo_size"]) / 100)
        h = round(src.height * w / src.width)
        if h > 320:
            w, h = int(w * 320 / h), 320
        img.paste(flat.convert("L").resize((w, h), Image.LANCZOS), ((W - w) // 2, y))
        y += h + 6
    else:
        centre(d["shop"], H)
    centre(" ".join(x for x in (d["address"], d["phone"]) if x))
    if theme == "Modern":
        g.rectangle((0, y, W, y + line + 8), fill=0)
        y += 6
        put("SALE INVOICE", W // 2, H, "ma", 255)
        y += line + 8
    else:
        centre("SALE INVOICE", H)
    if d.get("status"):
        centre(d["status"], H)
    for left, right in (("Bill No: %s" % d["no"], "Date: %s" % d["date"]),
                        ("Customer: %s" % d["customer"], d["time"]), ("Salesman: %s" % d["user"], "")):
        put(left, 4)
        put(right, W - 4, anchor="ra")
        y += line
    cols = [W - 4 - sum(widths[n + 1:]) for n in range(4)]
    rule()
    put("Description", 4, B)
    for t, x in zip(("Qty", "Rate", "Disc", "Amount"), cols):
        put(t, x, B, "ra")
    y += line
    rule()
    for item, qty, rate, disc, amount in d["lines"]:
        names = wrap(item, R, desc) or [""]
        for t, x in zip(("%.2f" % qty, "%.2f" % rate, "%.2f" % disc if disc else "", "%.2f" % amount), cols):
            put(t, x, anchor="ra")
        for row in names:
            put(row, 4)
            y += line
        rule()
    put("Total (%d)" % len(d["lines"]), 4, B)
    for t, x in ((sum(l[1] for l in d["lines"]), cols[0]), (sum(l[3] for l in d["lines"]), cols[2]),
                 (sum(l[4] for l in d["lines"]), cols[3])):
        put("%.2f" % t, x, B, "ra")
    y += line
    rule()
    edge = W - 8 - int(max(probe.textlength(v, font=H if k == "Net Total" else R) for k, v in d["totals"])) - 16
    for label, value in d["totals"]:
        big = label == "Net Total"
        f = H if big else R
        if big:
            y += 4
            g.rectangle((edge, y - 4, W - 2, y + int(f.size * 1.4)), outline=0, width=2)
        put(label, edge - 10, f, "ra")
        put(value, W - 8, f, "ra")
        y += int(f.size * 1.6) + (4 if big else 0)
    rule()
    for text in (d["policy"], d["footer"]):
        for part in str(text or "").splitlines():
            centre(part, U if any("\u0600" <= c <= "\u06ff" for c in part) else R)
    return img.crop((0, 0, W, min(y + 8, img.height)))

def escpos(img, copies, feed, cut, drawer):
    bits = img.point(lambda p: 255 if p < 160 else 0).convert("1", dither=0)
    w, h = bits.size
    one = bytearray()
    for top in range(0, h, 200):
        band = bits.crop((0, top, w, min(h, top + 200)))
        one += b"\x1dv0\x00" + (w // 8).to_bytes(2, "little") + band.height.to_bytes(2, "little") + band.tobytes()
    one += b"\x1bd" + bytes([feed]) + (b"\x1dV\x42\x00" if cut else b"")
    return b"\x1b@" + (b"\x1bp\x00\x19\xfa" if drawer else b"") + bytes(one) * copies
