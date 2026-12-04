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
    "बिल्ली": ("🐱", "cat"),
    "कुत्ता": ("🐶", "dog"),
    "बंदर": ("🐵", "monkey"),
    "गाय": ("🐮", "cow"),
    "तोता": ("🦜", "parrot"),
    "हाथी": ("🐘", "elephant"),
    "बकरी": ("🐐", "goat"),
    "मुर्गा": ("🐔", "rooster"),
    "भालू": ("🐻", "bear"),
    "पांडा": ("🐼", "panda"),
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


PW, PH = 640, 760


def _download(url):
    import io
    r = requests.get(url, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    img = Image.open(io.BytesIO(r.content))
    img.seek(0)
    img = img.convert("RGB")
    if img.width < 200 or img.height < 200:
        raise ValueError("फोटो बहुत छोटी है")
    return img


def video_from_pexels(eng, path="clip.mp4"):
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return None
    r = requests.get(
        "https://api.pexels.com/videos/search",
        params={"query": f"funny {eng}", "orientation": "portrait",
                "size": "medium", "per_page": 40},
        headers={"Authorization": key},
        timeout=30,
    )
    r.raise_for_status()
    vids = [v for v in r.json().get("videos", []) if v.get("duration", 0) >= 3]
    if not vids:
        return None
    pick = random.choice(vids)
    files = [f for f in pick.get("video_files", [])
             if f.get("file_type") == "video/mp4" and f.get("width")]
    if not files:
        return None
    files.sort(key=lambda f: abs(f["width"] - 720))
    print("Pexels वीडियो:", pick.get("user", {}).get("name"), pick.get("url"))
    with requests.get(files[0]["link"], stream=True, timeout=120,
                      headers={"User-Agent": "Mozilla/5.0"}) as resp:
        resp.raise_for_status()
        with open(path, "wb") as f:
            for chunk in resp.iter_content(1 << 20):
                f.write(chunk)
    return path


def open_clip(path, total):
    return subprocess.Popen([
        "ffmpeg", "-v", "error", "-stream_loop", "-1", "-i", path,
        "-t", f"{total:.2f}", "-an",
        "-vf", f"fps={FPS},scale={PW}:{PH}:force_original_aspect_ratio=increase,"
               f"crop={PW}:{PH}",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ], stdout=subprocess.PIPE)


def photo_from_pexels(eng):
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return None
    r = requests.get(
        "https://api.pexels.com/v1/search",
        params={"query": f"funny {eng}", "orientation": "portrait", "per_page": 40},
        headers={"Authorization": key},
        timeout=30,
    )
    r.raise_for_status()
    photos = r.json().get("photos", [])
    if not photos:
        return None
    pick = random.choice(photos)
    print("Pexels फोटो:", pick.get("photographer"), pick.get("url"))
    return _download(pick["src"].get("large2x") or pick["src"]["large"])


def photo_free_backup(animal):
    if animal == "बिल्ली":
        return _download("https://cataas.com/cat")
    if animal == "कुत्ता":
        r = requests.get("https://dog.ceo/api/breeds/image/random", timeout=30)
        r.raise_for_status()
        return _download(r.json()["message"])
    return None


def fetch_photo(animal, eng):
    for name, fn in (("Pexels", lambda: photo_from_pexels(eng)),
                     ("backup", lambda: photo_free_backup(animal))):
        try:
            img = fn()
            if img is not None:
                return img
        except Exception as e:
            print("फोटो नहीं मिली (", name, "):", e)
    return None


def emoji_fallback(ch):
    font = ImageFont.truetype(find_font("NotoColorEmoji.ttf"), 109)
    em = Image.new("RGBA", (136, 128), (0, 0, 0, 0))
    ImageDraw.Draw(em).text((0, 0), ch, font=font, embedded_color=True)
    em = em.resize((476, 448), Image.LANCZOS)
    img = Image.new("RGB", (PW, PH), "#FFE7A0")
    img.paste(em, ((PW - 476) // 2, (PH - 448) // 2), em)
    return img


def prepare_photo(img):
    tw, th = int(PW * 1.3), int(PH * 1.3)
    sc = max(tw / img.width, th / img.height)
    img = img.resize((int(img.width * sc) + 1, int(img.height * sc) + 1), Image.LANCZOS)
    left, top = (img.width - tw) // 2, (img.height - th) // 2
    return img.crop((left, top, left + tw, top + th))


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
    y = 900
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


def render_video(photo_img, line, audio, out, clip_path=None):
    total = audio_duration(audio) + 0.6
    words = line.split()
    times = word_times(words, total - 0.6)
    clip = open_clip(clip_path, total) if clip_path else None
    last_frame = None
    if photo_img is None:
        photo_img = emoji_fallback("🐾")
    photo = prepare_photo(photo_img)
    tw, th = photo.size
    mask = Image.new("L", (PW, PH), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, PW, PH), radius=40, fill=255)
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

        p = None
        if clip:
            data = clip.stdout.read(PW * PH * 3)
            if len(data) == PW * PH * 3:
                last_frame = Image.frombytes("RGB", (PW, PH), data)
            p = last_frame
        if p is None:
            z = 1 + 0.15 * (t / total)
            cw, ch = tw / z, th / z
            x0 = max(0, min(tw - cw, tw / 2 - cw / 2 + math.sin(t * 0.7) * 25))
            y0 = max(0, min(th - ch, th / 2 - ch / 2))
            p = photo.resize((PW, PH), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))
        px, py = (W - PW) // 2, int(90 + math.sin(t * 3) * 8)
        ImageDraw.Draw(img).rounded_rectangle(
            (px - 10, py - 10, px + PW + 10, py + PH + 10), radius=50, fill="white")
        img.paste(p, (px, py), mask)

        current = next((i for i, (a, b) in enumerate(times) if a <= t < b), len(words) - 1)
        start = (current // 4) * 4
        chunk = list(enumerate(words))[start:start + 4]
        draw_caption(img, chunk, current, font)

        ff.stdin.write(img.tobytes())
    ff.stdin.close()
    ff.wait()
    if clip:
        clip.kill()


def main():
    animal, (emoji, eng) = random.choice(list(ANIMALS.items()))
    data = ask_gemini(animal)
    print("डायलॉग:", data["line"])

    asyncio.run(make_audio(data["line"], "voice.mp3"))
    clip = None
    try:
        clip = video_from_pexels(eng)
    except Exception as e:
        print("वीडियो क्लिप नहीं मिली:", e)
    photo = None
    if not clip:
        photo = fetch_photo(animal, eng) or emoji_fallback(emoji)
    render_video(photo, data["line"], "voice.mp3", "reel.mp4", clip_path=clip)

    with open("caption.txt", "w", encoding="utf-8") as f:
        f.write(data["caption"])
    print("वीडियो तैयार: reel.mp4")


if __name__ == "__main__":
    main()
