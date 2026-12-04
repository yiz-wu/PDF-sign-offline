"""Genera le risorse grafiche incluse nell'exe:
  - icon.ico  (foglio con una firma)
  - pen.cur   (cursore a matita con la punta in alto a sinistra)
"""
import os
import struct

from PIL import Image, ImageDraw

os.chdir(os.path.dirname(os.path.abspath(__file__)))

# --- icona
S = 256
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((40, 16, 216, 240), radius=18, fill="white", outline="#9e9e9e", width=6)
for y in (60, 90, 120):
    d.line((70, y, 186, y), fill="#c8c8c8", width=8)
d.line([(62, 200), (92, 150), (112, 196), (140, 156), (160, 192), (198, 170)],
       fill="#1565c0", width=12, joint="curve")
img.save("icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

# --- cursore: punto attivo (1,1) sulla punta, come le matite standard di Windows
C = 32
cur = Image.new("RGBA", (C, C), (0, 0, 0, 0))
d = ImageDraw.Draw(cur)
d.polygon([(7, 3), (3, 7), (22, 26), (26, 22)], fill="white", outline="black")       # corpo
d.polygon([(1, 1), (8, 3), (3, 8)], fill="black")                                     # punta
d.polygon([(22, 26), (26, 22), (30, 26), (26, 30)], fill=(150, 150, 150, 255), outline="black")
raw = cur.tobytes("raw", "BGRA")
row = C * 4
xor = b"".join(raw[y * row:(y + 1) * row] for y in reversed(range(C)))     # righe dal basso
mask = bytes(C * 4)                                                        # trasparenza dal canale alfa
bmp = struct.pack("<IiiHHIIiiII", 40, C, C * 2, 1, 32, 0, len(xor) + len(mask), 0, 0, 0, 0) + xor + mask
data = struct.pack("<HHH", 0, 2, 1) + struct.pack("<BBBBHHII", C, C, 0, 0, 1, 1, len(bmp), 22) + bmp
with open("pen.cur", "wb") as f:
    f.write(data)
print("icon.ico e pen.cur create")
