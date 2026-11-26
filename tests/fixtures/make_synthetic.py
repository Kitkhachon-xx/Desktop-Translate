"""Generate synthetic game-dialogue and manga OCR fixtures plus truth.json.

Run: uv run --python 3.11 --with pillow python tests/fixtures/make_synthetic.py
"""
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).parent / "synthetic"
SEED = 42

SENTENCES = [
    "Welcome back, traveler.",
    "The gate opens at dawn.",
    "Do you have the key?",
    "I have been waiting for you.",
    "Follow me to the castle.",
    "The king wants to see you.",
    "Be careful in the forest.",
    "We should rest here tonight.",
    "This sword belonged to my father.",
    "Thank you for saving the village.",
    "The bridge is broken.",
    "Can you hear that sound?",
    "Run, they are coming!",
    "I will not give up.",
    "Where did everyone go?",
    "The potion costs fifty gold.",
    "Your quest is not over yet.",
    "Bring me three dragon scales.",
    "The storm is getting worse.",
    "Let us travel together.",
    "Who are you?",
    "I remember this place.",
    "The door is locked.",
    "Press the button to continue.",
    "Save your progress here.",
    "You found a rare item!",
    "Not enough mana.",
    "The shop is closed today.",
    "Meet me at the harbor.",
    "My name is Elena.",
    "Do not trust the merchant.",
    "The map shows a hidden path.",
    "Hurry, the ship is leaving.",
    "I lost my way in the snow.",
    "We need more soldiers.",
    "The tower is too high.",
    "Listen to the old man.",
    "This is your last chance.",
    "The monster is asleep.",
    "Open the chest carefully.",
    "What a beautiful morning!",
    "I am so hungry.",
    "Wait for me!",
    "That is not fair.",
    "Leave me alone.",
    "We did it!",
    "Are you serious?",
    "I knew it.",
    "Look out!",
    "It is too late now.",
    "Please help me.",
    "I will protect you.",
    "Stop right there!",
    "Is this a dream?",
    "Let me think about it.",
    "You are always late.",
    "See you tomorrow.",
    "Nobody believes me.",
    "That was close.",
    "Good luck out there.",
]


def font(size):
    # DejaVuSans.ttf is not reachable on this Pillow install; load_default(size=) returns
    # Pillow's embedded scalable font (Pillow >= 10.1), so output is install-independent.
    return ImageFont.load_default(size=size)


def bbox(draw, xy, text, f):
    left, top, right, bottom = draw.textbbox(xy, text, font=f)
    return {"x": int(left), "y": int(top), "w": int(right - left), "h": int(bottom - top)}


def game(rng):
    w, h = 1280, 720
    top, bottom = [rng.randrange(20, 120) for _ in range(3)], [rng.randrange(60, 200) for _ in range(3)]
    img = Image.new("RGB", (w, h))
    px = ImageDraw.Draw(img)
    for y in range(h):
        t = y / (h - 1)
        px.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    box_top = 500
    ImageDraw.Draw(overlay).rectangle([40, box_top, w - 40, h - 30], fill=(0, 0, 0, 180))
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img)
    f = font(32)
    lines = []
    for i, text in enumerate(rng.sample(SENTENCES, rng.randint(1, 3))):
        xy = (80, box_top + 25 + i * 50)
        draw.text(xy, text, font=f, fill=(255, 255, 255))
        lines.append({"box": bbox(draw, xy, text, f), "text": text})
    return img, lines


def manga(rng):
    w, h = 800, 1200
    img = Image.new("RGB", (w, h), (200, 200, 200))
    draw = ImageDraw.Draw(img)
    for y in range(0, h, 6):  # screentone dots
        for x in range((y // 6) % 2 * 3, w, 6):
            draw.ellipse([x, y, x + 2, y + 2], fill=(150, 150, 150))
    f = font(24)
    lines = []
    for slot in range(rng.randint(1, 2)):  # 1-2 bubbles, stacked so they never overlap
        texts = [s.upper() for s in rng.sample(SENTENCES, rng.randint(1, 4))]
        widths = [draw.textlength(t, font=f) for t in texts]
        bw, bh = int(max(widths)) + 120, len(texts) * 34 + 100
        cx, cy = w // 2 + rng.randint(-60, 60), 300 + slot * 600 + rng.randint(-60, 60)
        draw.ellipse([cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2],
                     fill=(255, 255, 255), outline=(0, 0, 0), width=3)
        y0 = cy - len(texts) * 34 // 2
        for i, (text, tw) in enumerate(zip(texts, widths)):
            xy = (cx - tw / 2, y0 + i * 34)
            draw.text(xy, text, font=f, fill=(0, 0, 0))
            lines.append({"box": bbox(draw, xy, text, f), "text": text})
    return img, lines


def main():
    rng = random.Random(SEED)
    OUT.mkdir(parents=True, exist_ok=True)
    truth = []
    for n in range(30):
        img, lines = (game if n < 15 else manga)(rng)
        name = f"s{n + 1:03d}.png"
        img.save(OUT / name, optimize=True)
        truth.append({"file": name, "lines": lines})
    (OUT / "truth.json").write_text(
        json.dumps(truth, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
