import asyncio
import colorsys
import math
import glob
import json
import os
import random
import subprocess
import time

import edge_tts
import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFont

W, H = 720, 1280
FPS = 24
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


def find_font(name, fallback=None):
    found = glob.glob(f"/usr/share/fonts/**/{name}", recursive=True)
    if found:
        return found[0]
    if fallback:
        return fallback
    raise FileNotFoundError(name)


def load_emoji(ch):
    font = ImageFont.truetype(find_font("NotoColorEmoji.ttf"), 109)
    im = Image.new("RGBA", (136, 128), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((0, 0), ch, font=font, embedded_color=True)
    return im.resize((476, 448), Image.LANCZOS)


def load_text_font(size):
    path = find_font("NotoSansDevanagari-Bold.ttf")
    try:
        return ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.RAQM)
    except Exception:
        return ImageFont.truetype(path, size)


def background(t, hue0):
    h = (hue0 + t * 0.04) % 1.0
    top = np.array(colorsys.hsv_to_rgb(h, 0.55, 1.0)) * 255
    bot = np.array(colorsys.hsv_to_rgb((h + 0.25) % 1.0, 0.75, 0.95)) * 255
    grad = np.linspace(top, bot, H)[:, None, :].repeat(W, axis=1)
    return Image.fromarray(grad.astype("uint8"), "RGB")


def draw_bubbles(img, t, seeds):
    over = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    for sx, sr, sp in seeds:
        r = sr
        x = sx * W + math.sin(t * sp + sx * 10) * 40
        y = H - ((t * 60 * sp + sx * 900) % (H + 2 * r)) + r
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, 60))
    img.paste(over, (0, 0), over)


def word_times(words, total):
    weights = [len(w) + 2 for w in words]
    scale = total / sum(weights)
    times, acc = [], 0.0
    for wt in weights:
        times.append((acc, acc + wt * scale))
        acc += wt * scale
    return times


def draw_caption(img, chunk, current, font):
    draw = ImageDraw.Draw(img)
    space = font.getlength(" ")
    lines, cur, cur_w = [], [], 0
    for idx, word in chunk:
        w = font.getlength(word)
        if cur and cur_w + space + w > W - 100:
            lines.append((cur, cur_w))
            cur, cur_w = [], 0
        cur_w += (space if cur else 0) + w
        cur.append((idx, word, w))
    if cur:
        lines.append((cur, cur_w))
    y = 820
    for items, total_w in lines:
        x = (W - total_w) / 2
        for idx, word, w in items:
            color = "#FFE600" if idx == current else "white"
            draw.text((x, y), word, font=font, fill=color,
                      stroke_width=5, stroke_fill="black")
            x += w + space
        y += 105


def audio_duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", path],
        capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


async def make_audio(text, path):
    await edge_tts.Communicate(text, VOICE).save(path)


def render_video(emoji_ch, line, audio, out):
    total = audio_duration(audio) + 0.6
    words = line.split()
    times = word_times(words, total - 0.6)
    emoji = load_emoji(emoji_ch)
    font = load_text_font(64)
    hue0 = random.random()
    seeds = [(random.random(), random.randint(25, 80), random.uniform(0.6, 1.4))
             for _ in range(9)]

    ff = subprocess.Popen([
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", audio,
        "-af", "apad", "-t", f"{total:.2f}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", out,
    ], stdin=subprocess.PIPE)

    for n in range(int(total * FPS)):
        t = n / FPS
        img = background(t, hue0)
        draw_bubbles(img, t, seeds)

        pulse = 1 + 0.06 * math.sin(t * 6)
        size = (int(emoji.width * pulse), int(emoji.height * pulse))
        e = emoji.resize(size, Image.BICUBIC).rotate(
            math.sin(t * 3) * 9, resample=Image.BICUBIC, expand=True)
        bounce = abs(math.sin(t * 4)) * 90
        img.paste(e, ((W - e.width) // 2, int(300 - bounce - (e.height - 448) / 2)), e)

        current = next((i for i, (a, b) in enumerate(times) if a <= t < b), len(words) - 1)
        start = (current // 4) * 4
        chunk = list(enumerate(words))[start:start + 4]
        draw_caption(img, chunk, current, font)

        ff.stdin.write(img.tobytes())
    ff.stdin.close()
    ff.wait()


def main():
    animal, emoji = random.choice(list(ANIMALS.items()))
    data = ask_gemini(animal)
    print("डायलॉग:", data["line"])

    asyncio.run(make_audio(data["line"], "voice.mp3"))
    render_video(emoji, data["line"], "voice.mp3", "reel.mp4")

    with open("caption.txt", "w", encoding="utf-8") as f:
        f.write(data["caption"])
    print("वीडियो तैयार: reel.mp4")


if __name__ == "__main__":
    main()
