"""Render one synthetic payslip as a photo-like PNG for the multimodal demo."""

from __future__ import annotations

import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "api"))

import fixtures as samples  # noqa: E402

FONT = "/workspace/work/contest/fonts/NotoSansKR-Regular.ttf"
OUT = os.path.join(os.path.dirname(HERE), "public", "samples", "kr_underpaid.png")

W, H = 900, 1320
img = Image.new("RGB", (W, H), "#f4f1ea")
d = ImageDraw.Draw(img)
# paper shadow
d.rounded_rectangle((36, 36, W - 36, H - 36), 18, fill="#ffffff", outline="#d8d2c4", width=2)
d.rectangle((36, 36, W - 36, 150), fill="#123047")
f_title = ImageFont.truetype(FONT, 40)
f_sub = ImageFont.truetype(FONT, 24)
f_body = ImageFont.truetype(FONT, 26)
f_small = ImageFont.truetype(FONT, 20)

d.text((70, 62), "2026년 8월 급여명세서", font=f_title, fill="#ffffff")
d.text((70, 112), "PAYSLIP · 달빛편의점", font=f_small, fill="#bcd3e6")

y = 190
rows = samples.KR_UNDERPAID
section_at = {4: "[근로시간]", 9: "[임금]", 15: "[공제]"}
for i, line in enumerate(rows):
    if i == 0:
        continue
    if i in section_at:
        y += 14
        d.rectangle((70, y, W - 70, y + 44), fill="#eef3f7")
        d.text((82, y + 9), line, font=f_sub, fill="#123047")
        y += 58
        continue
    x = 82
    if ":" in line:
        label, value = line.split(":", 1)
        d.text((x, y), label.strip(), font=f_body, fill="#39485c")
        txt = value.strip()
        wpx = d.textlength(txt, font=f_body)
        d.text((W - 100 - wpx, y), txt, font=f_body, fill="#101c2b")
    else:
        d.text((x, y), line, font=f_body, fill="#39485c")
    d.line((70, y + 40, W - 70, y + 40), fill="#e2e7ec", width=1)
    y += 44

d.text((70, H - 110), "합성 데이터 · SYNTHETIC SAMPLE · PayProof", font=f_small, fill="#8a97a6")
d.text((70, H - 78), "이 문서는 데모용으로 생성되었습니다.", font=f_small, fill="#a5b0bc")

os.makedirs(os.path.dirname(OUT), exist_ok=True)
img.save(OUT, "PNG")
print("wrote", OUT, img.size)
