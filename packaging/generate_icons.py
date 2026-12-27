from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
SIZE = 1024
GREEN = (5, 67, 51, 255)
EMERALD = (7, 125, 88, 255)
GOLD = (235, 190, 93, 255)
CREAM = (247, 255, 250, 255)

def make_icon(size):
    # Draw at 1024px and downsample for crisp launcher and desktop icons.
    im = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    # Deep emerald tile with a warm gold outline.
    d.rounded_rectangle((34, 34, 990, 990), radius=235, fill=GREEN, outline=GOLD, width=25)
    d.rounded_rectangle((75, 75, 949, 949), radius=205, fill=EMERALD)
    d.rounded_rectangle((118, 118, 906, 906), radius=175, outline=(255,255,255,35), width=12)
    # Crescent and star.
    d.ellipse((400, 130, 624, 354), fill=GOLD)
    d.ellipse((456, 102, 660, 306), fill=EMERALD)
    d.polygon([(685,145),(704,188),(750,194),(716,225),(724,270),(685,248),(646,270),(654,225),(620,194),(666,188)], fill=CREAM)
    # Unity ring and three stylized people.
    d.ellipse((302, 332, 722, 752), outline=GOLD, width=17)
    d.ellipse((466, 378, 558, 470), fill=CREAM)
    d.rounded_rectangle((414, 470, 610, 570), radius=48, fill=CREAM)
    d.ellipse((326, 498, 408, 580), fill=CREAM)
    d.rounded_rectangle((275, 580, 458, 660), radius=40, fill=CREAM)
    d.ellipse((616, 498, 698, 580), fill=CREAM)
    d.rounded_rectangle((566, 580, 749, 660), radius=40, fill=CREAM)
    # Pharmacy cross at the center.
    d.rounded_rectangle((464, 492, 560, 680), radius=18, fill=GOLD, outline=GREEN, width=10)
    d.rounded_rectangle((418, 538, 606, 634), radius=18, fill=GOLD, outline=GREEN, width=10)
    # A joining ribbon below the circle, symbolizing solidarity.
    d.arc((260, 654, 764, 822), start=195, end=345, fill=GOLD, width=27)
    try:
        font = ImageFont.truetype("arialbd.ttf", 65)
    except OSError:
        try:
            font = ImageFont.truetype("DejaVuSans-Bold.ttf", 65)
        except OSError:
            font = ImageFont.load_default()
    label = "NOOR"
    box = d.textbbox((0,0), label, font=font)
    d.text(((SIZE-(box[2]-box[0]))/2, 800), label, font=font, fill=CREAM, stroke_width=1)
    return im.resize((size, size), Image.Resampling.LANCZOS)

def main():
    platform = "all"
    import sys
    if len(sys.argv) > 1:
        platform = sys.argv[1]
    if platform in ("all", "windows"):
        desktop = REPO / "desktop" / "electron" / "assets"
        desktop.mkdir(parents=True, exist_ok=True)
        icon = make_icon(512)
        icon.save(desktop / "icon.png")
        icon.save(desktop / "icon.ico", format="ICO", sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
    if platform in ("all", "android"):
        res = REPO / "android-app" / "app" / "src" / "main" / "res"
        for density, size in (("mdpi",48),("hdpi",72),("xhdpi",96),("xxhdpi",144),("xxxhdpi",192)):
            folder = res / f"mipmap-{density}"
            folder.mkdir(parents=True, exist_ok=True)
            icon = make_icon(size)
            icon.save(folder / "ic_launcher.png")
            icon.save(folder / "ic_launcher_round.png")
        print("NOOR POS Islamic unity launcher icons generated.")
    print(f"NOOR POS Islamic unity app icons generated ({platform}).")

if __name__ == "__main__":
    main()
