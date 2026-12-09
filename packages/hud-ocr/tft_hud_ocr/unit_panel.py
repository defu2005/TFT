"""Selected champion title on the right-side Set 19 English HUD."""
from itertools import groupby

from PIL import Image, ImageOps

from .hud_ocr import normalize


def _visible_stars(image, bar_y):
    """Recognize centered bronze singles and silver pairs on the inspected 16:9 layout."""
    w, h = image.size
    scale = h / 1080
    cx = round(w * .9375)
    cy = bar_y - round(182 * scale)
    strip = image.crop((cx-round(28*scale),cy-round(7*scale),
                        cx+round(28*scale),cy+round(7*scale))).convert("RGB")
    if min(strip.size) < 4:
        return None
    strip = strip.resize((56,14),Image.Resampling.BILINEAR)
    for count in (1,2):
        def lit(color):
            r,g,b = color
            return (80<r<210 and r>g*1.25 and g>b*1.25 if count==1
                    else min(color)>125 and max(color)-min(color)<55)
        active = [sum(lit(strip.getpixel((x,y))) for y in range(14)) >= 2 for x in range(56)]
        spans = []
        for bright, group in groupby(range(56),key=active.__getitem__):
            xs = list(group)
            if bright:
                spans.append(xs)
        if (len(spans)==count and all(6<=len(xs)<=14 for xs in spans)
                and abs((spans[0][0]+spans[-1][-1])/2-28)<=3):
            return count
    return None


def read_unit_panel(image, reader):
    width, height = image.size
    top = round(.28*height)
    band = image.crop((round(.89*width),top,round(.99*width),round(.42*height)))
    if min(band.size) < 4:
        return None
    strip = band.convert("RGB").resize((32, band.height), Image.Resampling.NEAREST)
    pixels = strip.load()
    def green_row(y):
        colors = [pixels[x,y] for x in range(32)]
        return sum(g>60 and g>2*r and 2*g>3*b for r,g,b in colors) >= 21
    anchors = []
    for green, group in groupby(range(strip.height), key=green_row):
        ys = list(group)
        if green and .012*height <= len(ys) <= .026*height:
            anchors.append(top+ys[0])
    if len(anchors)!=1:
        return None
    y = anchors[0]
    box = (round(width*.874), y-round(height*.025), round(width*.959), y)
    title = ImageOps.grayscale(image.crop(box))
    # Two renderings must resolve to the same exact roster title.
    reads = []
    for variant in (title, ImageOps.autocontrast(title, cutoff=1)):
        tile = variant.resize((variant.width*3,variant.height*3), Image.Resampling.BICUBIC)
        reads.append(reader.read_line(ImageOps.invert(tile)))
    name = normalize(reads[0][0])
    if (name not in reader.roster or normalize(reads[1][0]) != name or
            min(read[1] for read in reads) < max(80,reader.min_confidence)):
        return None
    return {"id":reader.roster[name]["id"], "titleBox":list(box), "stars":_visible_stars(image,y)}
