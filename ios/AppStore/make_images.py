"""Builds the seven App Store images (1320 x 2868) from screenshots/raw.
Run: python3 make_images.py"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent / "screenshots"
W, H = 1320, 2868
BLUE, PAPER, INK, WHITE = "#1F3BFF", "#F4F2ED", "#0E0E0E", "#FFFFFF"
FONT = "/System/Library/Fonts/HelveticaNeue.ttc"
TRACK = -5

PAGES = [
    ("01-everything", "feed", BLUE, WHITE, ["Everything on", "in Nice & nearby"], "Gathered every night from venues and organisers."),
    ("02-weekend", "weekend", PAPER, INK, ["Your weekend,", "every Friday"], "What you saved, and a few picks for you."),
    ("03-calendar", "detail", INK, WHITE, ["One tap, and it's", "in your calendar"], "With an alert two hours before."),
    ("04-map", "map", BLUE, WHITE, ["See what's on", "around you"], "Tap a pin, then swipe from one to the next."),
    ("05-widgets", "widgets", PAPER, INK, ["On your Home", "Screen, too"], "Today, what you saved, or just the concerts."),
    ("06-town", "town", INK, WHITE, ["Spin the name.", "Pick your town."], "Nice, Antibes, Cannes, Menton and more."),
    ("07-add", "add", BLUE, WHITE, ["Something", "missing? Add it."], "It goes live once it's reviewed."),
]

def face(size, name):
    for i in range(20):
        f = ImageFont.truetype(FONT, size, index=i)
        if f.getname()[1] == name:
            return f
    raise SystemExit(f"no {name}")

def rounded(size, r):
    big = Image.new("L", (size[0] * 2, size[1] * 2), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, size[0] * 2 - 1, size[1] * 2 - 1), r * 2, fill=255)
    return big.resize(size, Image.LANCZOS)

def headline(d, x, y, text, font, fill):
    for a, b in zip(text, text[1:] + " "):
        d.text((x, y), a, font=font, fill=fill, anchor="ls")
        x += font.getlength(a + b) - font.getlength(b) + TRACK
    return x

bold, regular = face(146, "Bold"), face(52, "Regular")
for name, raw, bg, fg, lines, sub in PAGES:
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    y = 300
    for line in lines:
        end = headline(d, 88, y, line, bold, fg)
        assert end < W - 60, (line, end)
        y += 152
    d.text((94, y - 40), sub, font=regular, fill=fg, anchor="ls")

    shot = Image.open(HERE / "raw" / f"{raw}.png").convert("RGB")
    sw = 1100
    shot = shot.resize((sw, round(shot.height * sw / shot.width)), Image.LANCZOS)
    s = ImageDraw.Draw(shot)   # the camera island, which the simulator leaves out of screenshots
    s.rounded_rectangle((sw / 2 - 118, 34, sw / 2 + 118, 34 + 70), 35, fill="black")
    edge = 22
    body = (sw + edge * 2, shot.height + edge * 2)
    x0, y0 = (W - body[0]) // 2, 700
    rim = 3 if bg == INK else 0
    if rim:
        img.paste(Image.new("RGB", (body[0] + 6, body[1] + 6), "#5F5B53"), (x0 - 3, y0 - 3), rounded((body[0] + 6, body[1] + 6), 153))
    img.paste(Image.new("RGB", body, "black"), (x0, y0), rounded(body, 150))
    img.paste(shot, (x0 + edge, y0 + edge), rounded(shot.size, 130))
    img.save(HERE / f"{name}.png", optimize=True)
    (HERE / "6.3-inch").mkdir(exist_ok=True)   # the size App Store Connect requires
    img.resize((1206, 2622), Image.LANCZOS).save(HERE / "6.3-inch" / f"{name}.png", optimize=True)
