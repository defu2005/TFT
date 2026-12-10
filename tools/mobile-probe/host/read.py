import json
import re
import runpy
import sys
from PIL import Image, ImageOps

filename, profile = sys.argv[1:3]
sys.path.insert(0, "scripts")
api = runpy.run_path("scripts/hud-reader.py")
reader = api["build_reader"](profile, "eng", "tesseract", use_roi_cache=False)
from tft_hud_ocr.hud_ocr import text_row
with Image.open(filename) as image:
    hud = reader.read(image)
    for key, box in {
        "xpText": (165, 831, 227, 873),
        "levelText": (266, 1000, 295, 1036),
        "stageText": (785, 0, 853, 38),
    }.items():
        tile = text_row(ImageOps.grayscale(image.crop(box)), threshold=154)
        text, confidence = reader.read_line(tile)
        hud[key] = [text.strip(), confidence]
print(json.dumps(hud))
