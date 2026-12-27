from pathlib import Path
import sys
import cairosvg
from PIL import Image

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "assets" / "noor-unity-logo.svg"
REPO = ROOT.parent

def render(target, size):
    target.parent.mkdir(parents=True, exist_ok=True)
    cairosvg.svg2png(url=str(SOURCE), write_to=str(target), output_width=size, output_height=size)

def main():
    platform = sys.argv[1] if len(sys.argv) > 1 else "all"
    if platform in ("all", "windows"):
        desktop = REPO / "desktop" / "electron" / "assets"
        png = desktop / "icon.png"
        render(png, 512)
        im = Image.open(png).convert("RGBA")
        im.save(desktop / "icon.ico", format="ICO", sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
    if platform in ("all", "android"):
        res = REPO / "android-app" / "app" / "src" / "main" / "res"
        for density, size in (("mdpi",48),("hdpi",72),("xhdpi",96),("xxhdpi",144),("xxxhdpi",192)):
            render(res / f"mipmap-{density}" / "ic_launcher.png", size)
            render(res / f"mipmap-{density}" / "ic_launcher_round.png", size)
        # Android adaptive icon layers are generated from the same vector artwork.
        for density, size in (("mdpi",108),("hdpi",162),("xhdpi",216),("xxhdpi",324),("xxxhdpi",432)):
            render(res / f"mipmap-{density}" / "ic_launcher_foreground.png", size)
    print(f"NOOR POS Islamic unity app icons generated ({platform}).")

if __name__ == "__main__":
    main()
