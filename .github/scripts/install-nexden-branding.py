#!/usr/bin/env python3
"""Install NexDen's N/D monogram consistently on Android and Linux."""
from pathlib import Path
import math
import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw

BG = "#101B2A"
N = "#38E6BB"
D = "#E3F8FF"
SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 100 100">
  <rect x="3" y="3" width="94" height="94" rx="20" fill="#101B2A"/>
  <g fill="none" stroke-width="9" stroke-linecap="round" stroke-linejoin="round">
    <path d="M22 71 V29 L44 71 V29" stroke="#38E6BB"/>
    <path d="M59 71 V29 H62 A21 21 0 0 1 62 71 Z" stroke="#E3F8FF"/>
  </g>
</svg>
"""

def write(path, content):
    path = Path(path)
    if not path.parent.is_dir():
        raise SystemExit(f"Missing resource directory: {path.parent}")
    path.write_text(content, encoding="utf-8")

def render(size, background="rounded", scale=1):
    ss = 4
    image = Image.new("RGBA", (size*ss, size*ss))
    draw = ImageDraw.Draw(image)
    factor = size*ss/100
    def point(x, y):
        return (round((50+(x-50)*scale)*factor), round((50+(y-50)*scale)*factor))
    if background == "rounded":
        draw.rounded_rectangle((round(3*factor), round(3*factor), round(97*factor), round(97*factor)),
                               radius=round(20*factor), fill=BG)
    elif background == "full":
        draw.rectangle((0,0,size*ss,size*ss),fill=BG)
    def stroke(points, color):
        pts = [point(x,y) for x,y in points]
        width = round(9*factor*scale)
        draw.line(pts, fill=color, width=width, joint="curve")
        r = width/2
        for x,y in pts:
            draw.ellipse((round(x-r),round(y-r),round(x+r),round(y+r)),fill=color)
    stroke([(22,71),(22,29),(44,71),(44,29)],N)
    arc = [(62+21*math.cos(-math.pi/2+math.pi*i/64),
            50+21*math.sin(-math.pi/2+math.pi*i/64)) for i in range(65)]
    stroke([(59,71),(59,29)]+arc+[(59,71)],D)
    return image.resize((size,size),Image.Resampling.LANCZOS)

write("dist/dev.eden_emu.eden.svg", SVG)
write("dist/icon_variations/base.svg", SVG)
write("dist/icon_variations/base_bgcolor", BG+"\n")
if Path("dist/eden.icon/Assets").is_dir():
    write("dist/eden.icon/Assets/dev.eden_emu.eden.svg", SVG)
render(256).save("dist/eden.ico", sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
render(256).convert("RGB").save("dist/eden.bmp")
render(256).save("dist/qt_themes/default/icons/256x256/eden.png")
res=Path("src/android/app/src/main/res")
colors=res/"values/colors.xml"
tree=ET.parse(colors)
nodes=[n for n in tree.getroot() if n.tag=="color" and n.get("name")=="ic_launcher_background"]
if len(nodes)!=1:
    raise SystemExit("Adaptive icon background resource changed upstream")
nodes[0].text=BG
tree.write(colors,encoding="utf-8",xml_declaration=True)
render(512,"none",0.61).save(res/"drawable/ic_launcher_foreground.png")
render(512).save(res/"drawable/ic_yuzu.png")
render(512,"none",0.66).save(res/"drawable/ic_yuzu_splash.png")
for density,size in (("mdpi",48),("hdpi",72),("xhdpi",96),("xxhdpi",144),("xxxhdpi",192)):
    render(size,"full",0.85).save(res/f"mipmap-{density}/ic_launcher.png")
    # Legacy round launcher resource; API 26+ keeps its adaptive XML.
    render(size,"rounded",0.85).save(res/f"mipmap-{density}/ic_launcher_round.png")
for path in [Path("dist/eden.ico"),Path("dist/qt_themes/default/icons/256x256/eden.png"),
             res/"drawable/ic_launcher_foreground.png",res/"drawable/ic_yuzu.png"]:
    with Image.open(path) as img:
        img.verify()
print("NexDen ND v1 branding applied")
