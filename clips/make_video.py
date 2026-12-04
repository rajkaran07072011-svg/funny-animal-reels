import asyncio
import glob
import json
import os
import random
import subprocess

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
    r = requests.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent",
        headers={"x-goog-api-key": key},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json"},
        },
        timeout=60,
    )
    r.raise_for_status()
    text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(text)


def emoji_image(ch):
    path = glob.glob("/usr/share/fonts/**/NotoColorEmoji.ttf", recursive=True)[0]
    font = ImageFont.truetype(path, 109)
    im = Image.new("RGBA", (136, 128), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((0, 0), ch, font=font, embedded_color=True)
    return im.resize((680, 640), Image.LANCZOS)


def wrap(text, font, max_w):
    lines, cur = [], ""
