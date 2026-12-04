"""Programmsymbol: bikonvexe Linse mit drei Strahlen in einen Brennpunkt."""
import sys
from PIL import Image, ImageDraw
S = 512
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([16, 16, S-16, S-16], radius=96, fill=(0, 84, 159, 255))
# Linse
d.ellipse([196, 70, 316, 442], fill=(170, 215, 245, 255), outline=(255, 255, 255, 255), width=10)
# Strahlen
fx, fy = 440, 256
for y in (150, 256, 362):
    d.line([(60, y), (256, y)], fill=(255, 200, 40, 255), width=14)
    d.line([(256, y), (fx, fy)], fill=(255, 200, 40, 255), width=14)
d.ellipse([fx-16, fy-16, fx+16, fy+16], fill=(255, 255, 255, 255))
img.save(sys.argv[1], sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.resize((128, 128)).save(sys.argv[1].replace(".ico", "_vorschau.png"))
