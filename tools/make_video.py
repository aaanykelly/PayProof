"""Build the 2-minute demo video: PIL frames + edge-tts narration + ffmpeg assembly."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "docs")
TMP = os.path.join(ROOT, "docs", "_build")
FONT = "/workspace/work/contest/fonts/NotoSansKR-Regular.ttf"
BOLD = "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"
W, H = 1920, 1080

SCENES = [
    {
        "id": "01_title",
        "kind": "title",
        "en": "A payslip arrives as a photo. Nobody tells you whether the numbers are right.",
        "ko": "급여명세서는 사진 한 장으로 옵니다. 숫자가 맞는지 알려 주는 사람은 없습니다.",
        "voice": "In Korea, a part-time worker gets a payslip as a photo. Nobody tells them whether the numbers are right.",
    },
    {
        "id": "02_problem",
        "kind": "problem",
        "en": "Wage calculators assume you already know your hours. The people who cannot read the payslip cannot use them.",
        "ko": "임금 계산기는 근무 시간을 이미 안다고 가정합니다. 명세서를 못 읽는 사람은 계산기를 쓸 수 없습니다.",
        "voice": "Wage calculators assume you already know your hours. But the people who cannot read the payslip are exactly the people who cannot use a calculator.",
    },
    {
        "id": "03_read",
        "kind": "shot",
        "src": "screenshots/02-verify.png",
        "en": "AI reads the document — Gemini, with a fallback. Every value keeps the numbered line it came from.",
        "ko": "AI가 문서를 읽습니다. 모든 값은 근거가 된 줄 번호와 인용문을 함께 가집니다.",
        "voice": "PayProof does both. The AI reads the document, here Gemini with a fallback model. And every value it reads keeps the numbered line it came from.",
    },
    {
        "id": "04_verify",
        "kind": "shot",
        "src": "screenshots/02-verify.png",
        "crop": "right",
        "en": "If the quote is not on that line, or the number is not in the quote, the value is demoted before any calculation.",
        "ko": "인용문이 그 줄에 없거나 숫자가 인용문에 없으면, 계산 전에 값이 제외됩니다.",
        "voice": "If the quote is not on that line, or the number is not in the quote, the value is demoted before any calculation happens.",
    },
    {
        "id": "05_result",
        "kind": "shot",
        "src": "screenshots/03-result.png",
        "en": "Then deterministic code recalculates: 2026 minimum wage, weekly holiday, overtime and night premiums.",
        "ko": "그다음 코드가 다시 계산합니다. 2026년 최저임금, 주휴수당, 연장·야간 가산.",
        "voice": "Then deterministic code recalculates the pay: the 2026 minimum wage, the weekly holiday allowance, overtime and night premiums. Here the shortfall is two hundred sixty-five thousand won, with the line and the clause for every component.",
    },
    {
        "id": "06_redteam",
        "kind": "shot",
        "src": "screenshots/04-redteam.png",
        "en": "Red team: four fabrications added to the model output — a missing line, a fake quote, an invented amount. All four caught.",
        "ko": "레드팀: 없는 줄, 가짜 인용, 지어낸 금액 4건을 주입해도 전부 차단됩니다.",
        "voice": "One button adds four fabrications to the model output: a line that does not exist, a quote that is not there, an invented amount, and a row with no evidence. All four are caught, and the verified table does not move.",
    },
    {
        "id": "07_tests",
        "kind": "shot",
        "src": "screenshots/05-tests.png",
        "en": "44 built-in checks. 53 tests. 12 evaluation documents: 84 of 84 fields read correctly, every quote matched.",
        "ko": "내장 검사 44개, 테스트 53개, 평가 문서 12건에서 84/84 필드 정확.",
        "voice": "It is measured, not claimed. Forty-four built-in checks, fifty-three tests, and an evaluation set of twelve documents where eighty-four of eighty-four fields were read correctly.",
    },
    {
        "id": "08_end",
        "kind": "end",
        "en": "PayProof. It does not trust the model. It checks it.",
        "ko": "PayProof. 모델을 믿지 않고, 검증합니다.",
        "voice": "PayProof. It does not trust the model. It checks it. Live at payproof dash rose dot vercel dot app.",
    },
]


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(BOLD if bold else FONT, size)


def gradient() -> Image.Image:
    img = Image.new("RGB", (W, H), "#070b14")
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(7 + 8 * t), int(11 + 12 * t), int(20 + 22 * t)))
    # soft accent glows
    glow = Image.new("RGB", (W, H), "#000000")
    gd = ImageDraw.Draw(glow)
    gd.ellipse((-300, -500, 900, 500), fill=(12, 60, 45))
    gd.ellipse((1350, -400, 2300, 450), fill=(14, 30, 60))
    from PIL import ImageFilter
    glow = glow.filter(ImageFilter.GaussianBlur(180))
    return Image.blend(img, glow, 0.55)


def wordmark(d: ImageDraw.ImageDraw, x=90, y=56):
    d.rounded_rectangle((x, y, x + 34, y + 34), 9, fill="#34d399")
    d.line((x + 9, y + 18, x + 15, y + 24, x + 26, y + 11), fill="#071018", width=4, joint="curve")
    d.text((x + 48, y + 2), "PayProof", font=font(32, True), fill="#e8eefc")
    d.text((x + 48 + 168, y + 8), "급여명세서 감사관", font=font(22), fill="#93a4c3")


def caption(d, en, ko):
    """Bottom caption band with the narration text."""
    maxw = W - 180
    words, lines, cur = en.split(), [], ""
    for word in words:
        test = (cur + " " + word).strip()
        if d.textlength(test, font=font(34)) > maxw:
            lines.append(cur)
            cur = word
        else:
            cur = test
    lines.append(cur)
    block_h = 60 + len(lines) * 46 + 44
    top = H - block_h - 40
    d.rounded_rectangle((70, top, W - 70, H - 36), 22, fill=(8, 13, 24, 235), outline="#1e2b45")
    yy = top + 30
    for line in lines:
        d.text((110, yy), line, font=font(34), fill="#e8eefc")
        yy += 46
    d.text((110, yy + 2), ko, font=font(25), fill="#93a4c3")


def frame_text(scene) -> Image.Image:
    img = gradient()
    d = ImageDraw.Draw(img)
    wordmark(d)
    kind = scene["kind"]
    if kind == "title":
        d.text((110, 300), "Paste a payslip.", font=font(96, True), fill="#e8eefc")
        d.text((110, 420), "Get the legal shortfall", font=font(96, True), fill="#34d399")
        d.text((110, 540), "you are owed.", font=font(96, True), fill="#34d399")
        d.text((112, 690), "AI reads · code verifies · code calculates", font=font(38), fill="#93a4c3")
    elif kind == "problem":
        d.text((110, 250), "Why a calculator is not enough", font=font(64, True), fill="#e8eefc")
        rows = [
            ("The payslip", "a KakaoTalk photo, no explanation", "#fbbf24"),
            ("The worker", "cannot tell whether the holiday allowance was paid", "#fbbf24"),
            ("The calculator", "needs hours and rates you already know", "#f87171"),
        ]
        y = 400
        for head, sub, colour in rows:
            d.rounded_rectangle((110, y, W - 110, y + 140), 18, fill="#0c1628", outline="#1e2b45")
            d.text((140, y + 30), head, font=font(36, True), fill=colour)
            d.text((440, y + 34), sub, font=font(34), fill="#c8d6ee")
            y += 170
    elif kind == "tests":
        d.text((110, 220), "Measured, not claimed", font=font(64, True), fill="#e8eefc")
        rows = [("84 / 84", "value fields read correctly (12 documents)"),
                ("100%", "quotes matched the line they cite"),
                ("12 / 12", "shortfall verdicts agreed with ground truth"),
                ("44 + 53", "built-in checks + pytest suite"),
                ("4 / 4", "fabrications caught before calculation")]
        y = 340
        for big, label in rows:
            d.text((110, y), big, font=font(46, True), fill="#34d399")
            d.text((420, y + 10), label, font=font(34), fill="#c8d6ee")
            y += 118
    elif kind == "end":
        d.text((110, 330), "PayProof", font=font(110, True), fill="#e8eefc")
        d.text((112, 470), "It does not trust the model. It checks it.", font=font(46), fill="#34d399")
        d.text((112, 590), "payproof-rose.vercel.app", font=font(44, True), fill="#60a5fa")
        d.text((112, 660), "Solo student submission · H1 AI OpenBuild", font=font(30), fill="#93a4c3")
    caption(d, scene["en"], scene["ko"])
    return img


def frame_shot(scene) -> Image.Image:
    img = gradient()
    d = ImageDraw.Draw(img)
    wordmark(d)
    shot = Image.open(os.path.join(ROOT, "docs", scene["src"])).convert("RGB")
    if scene.get("crop") == "right":
        shot = shot.crop((int(shot.width * 0.45), 60, shot.width, shot.height))
    else:
        shot = shot.crop((385, 70, 1505, shot.height))
    max_w, max_h = W - 220, 780
    scale = min(max_w / shot.width, max_h / shot.height)
    shot = shot.resize((int(shot.width * scale), int(shot.height * scale)), Image.LANCZOS)
    x = (W - shot.width) // 2
    y = 130
    d.rounded_rectangle((x - 10, y - 10, x + shot.width + 10, y + shot.height + 10), 16, fill="#0c1628", outline="#2b4166")
    img.paste(shot, (x, y))
    caption(d, scene["en"], scene["ko"])
    return img


async def say(text: str, path: str) -> None:
    import edge_tts
    await edge_tts.Communicate(text, "en-US-AndrewNeural", rate="-4%").save(path)


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, capture_output=True)


def main() -> None:
    os.makedirs(TMP, exist_ok=True)
    os.makedirs(os.path.join(OUT, "screenshots"), exist_ok=True)
    total = 0.0
    parts = []
    for scene in SCENES:
        audio = os.path.join(TMP, scene["id"] + ".mp3")
        asyncio.run(say(scene["voice"], audio))
        dur = float(subprocess.run(["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
                                    "-of", "json", audio], capture_output=True, text=True).stdout
                    and json.loads(subprocess.run(["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
                                                   "-of", "json", audio], capture_output=True, text=True).stdout)["format"]["duration"])
        dur = round(dur + 0.9, 2)
        total += dur
        img = frame_shot(scene) if scene["kind"] == "shot" else frame_text(scene)
        png = os.path.join(TMP, scene["id"] + ".png")
        img.save(png)
        clip = os.path.join(TMP, scene["id"] + ".mp4")
        run(["ffmpeg", "-y", "-loop", "1", "-framerate", "30", "-t", str(dur), "-i", png,
             "-i", audio,
             "-filter_complex",
             f"[0:v]scale=1920:1080,zoompan=z='min(zoom+0.00035,1.05)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={int(dur*30)}:s=1920x1080:fps=30,fade=t=in:st=0:d=0.35,format=yuv420p[v];"
             f"[1:a]adelay=350|350,apad=pad_dur=0.6[a]",
             "-map", "[v]", "-map", "[a]", "-t", str(dur),
             "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2", clip])
        parts.append(clip)
        print(f"{scene['id']:14} {dur:5.2f}s  total {total:6.2f}s")

    listing = os.path.join(TMP, "list.txt")
    with open(listing, "w") as fh:
        for p in parts:
            fh.write(f"file '{p}'\n")
    final = os.path.join(OUT, "payproof-demo.mp4")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", final])
    print("wrote", final, f"{total:.1f}s")


if __name__ == "__main__":
    main()
