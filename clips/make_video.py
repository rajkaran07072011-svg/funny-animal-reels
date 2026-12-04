import asyncio
import glob
import json
import os
import random
import subprocess
import time

import edge_tts
import requests
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
VOICE = "hi-IN-MadhurNeural"

ANIMALS = {
    "बिल्ली": "🐱",
    "कुत्ता": "🐶",
    "बंदर": "🐵",
    "गाय": "🐮",
    "तोता": "🦜",
    "हाथी": "🐘",
    "बकरी": "🐐",
    "मुर्गा": "🐔",
    "भालू": "🐻",
    "पांडा": "🐼",
}

COLORS = ["#FFB703", "#8ECAE6", "#FB8500", "#B7E4C7", "#FFAFCC", "#CDB4DB"]


def ask_gemini(animal):
    key = os.environ["GEMINI_API_KEY"]
    prompt = (
        f"तुम एक फनी हिंदी कॉमेडी राइटर हो। जानवर: {animal}। "
        "इस जानवर की तरफ से 2 छोटी लाइनों का मज़ेदार डायलॉग लिखो "
        "(कुल 20 से 30 शब्द, सरल रोज़मर्रा की हिंदी, कोई गाली या विवादित बात नहीं)। "
        "साथ में Instagram के लिए एक छोटा कैप्शन और 5 हैशटैग दो। "
        'सिर्फ JSON दो: {"line": "...", "caption": "..."}'
    )
    models = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.6-flash",
              "gemini-3.5-flash", "gemini-3.7-flash", "gemini-flash-latest"]
    last_error = None
    for attempt in range(3):
        for model in models:
            try:
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers={"x-goog-api-key": key},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"responseMimeType": "application/json"},
                    },
                    timeout=30,
                )
                r.raise_for_status()
                text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(text)
            except Exception as e:
                last_error = e
                print("Gemini error:", model, e)
        time.sleep(15)
    raise last_error


def emoji_image(ch):
    path = glob.glob("/usr/share/fonts/**/NotoColorEmoji.ttf", recursive=True)[0]
    font = ImageFont.truetype(path, 109)
    im = Image.new("RGBA", (136, 128), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((0, 0), ch, font=font, embedded_color=True)
    return im.resize((680, 640), Image.LANCZOS)


def wrap(text, font, max_w):
    lines, cur = [], ""
    for word in text.split():
        test = (cur + " " + word).strip()
        if font.getlength(test) <= max_w:
            cur = test
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def make_frame(emoji, line, path):
    img = Image.new("RGB", (W, H), random.choice(COLORS))
    img.paste(emoji_image(emoji), ((W - 680) // 2, 260), emoji_image(emoji))

    font_path = glob.glob("/usr/share/fonts/**/NotoSansDevanagari-Bold.ttf", recursive=True)[0]
    try:
        font = ImageFont.truetype(font_path, 78, layout_engine=ImageFont.Layout.RAQM)
    except Exception:
        font = ImageFont.truetype(font_path, 78)

    draw = ImageDraw.Draw(img)
    y = 1000
    for l in wrap(line, font, W - 160):
        draw.text((W // 2, y), l, font=font, fill="white",
                  stroke_width=6, stroke_fill="black", anchor="ma")
        y += 140
    img.save(path)


async def make_audio(text, path):
    await edge_tts.Communicate(text, VOICE).save(path)


def main():
    animal, emoji = random.choice(list(ANIMALS.items()))
    data = ask_gemini(animal)
    print("डायलॉग:", data["line"])

    make_frame(emoji, data["line"], "frame.png")
    asyncio.run(make_audio(data["line"], "voice.mp3"))

    subprocess.run([
        "ffmpeg", "-y", "-loop", "1", "-i", "frame.png", "-i", "voice.mp3",
        "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-r", "30", "-shortest", "reel.mp4",
    ], check=True)

    with open("caption.txt", "w", encoding="utf-8") as f:
        f.write(data["caption"])
    print("वीडियो तैयार: reel.mp4")


if __name__ == "__main__":
    main()
