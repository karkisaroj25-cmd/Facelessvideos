#!/usr/bin/env python3
"""Pachhillo 5 ghantako hot khabar bata news poster banaune."""
from functools import lru_cache
import subprocess
import calendar, io, json, os, re, sys, time
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

import feedparser, requests
from bs4 import BeautifulSoup
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps, features

BRAND = "हाम्रो चितवन"
HOURS = int(os.getenv("HOURS", "5"))
TOP = int(os.getenv("TOP", "5"))
# Arkako photo use garna anumati chahinchha, tesaile default band
S = 2  # HD: 2160x2700
CARTOON = os.getenv("CARTOON", "0") == "1"
CHITWAN = "चितवन भरतपुर रत्ननगर खैरहनी राप्ती कालिका माडी सौराहा नारायणगढ गितानगर Chitwan".split()
CUTOUT = os.getenv("CUTOUT", "0") == "1"  # hatti jasta kura katine bhayekole band
USE_PHOTO = os.getenv("USE_PHOTO", "0") == "1"
NPT = timezone(timedelta(hours=5, minutes=45))
UA = {"User-Agent": "Mozilla/5.0 (NewsPosterBot)"}
SITES = {
    "Onlinekhabar": "https://www.onlinekhabar.com",
    "Setopati": "https://www.setopati.com",
    "Ratopati": "https://www.ratopati.com",
    "Ujyaalo": "https://ujyaaloonline.com",
    "Jana Aastha": "https://www.janaaastha.com",
}

def get(url):
    r = requests.get(url, headers=UA, timeout=20)
    r.raise_for_status()
    return r

def meta(soup, prop):
    tag = soup.find("meta", property=prop)
    return tag.get("content", "").strip() if tag else ""

def from_feed(name, base):
    feed = feedparser.parse(get(base + "/feed").content)
    out = []
    for e in feed.entries:
        t = e.get("published_parsed") or e.get("updated_parsed")
        if t:
            out.append(dict(source=name, title=e.title.strip(), link=e.link,
                time=datetime.fromtimestamp(calendar.timegm(t), timezone.utc)))
    return out

def from_home(name, base):
    """RSS navaye homepage ka article haru kholera herne."""
    soup = BeautifulSoup(get(base).content, "html.parser")
    host = urlparse(base).netloc.replace("www.", "")
    links = []
    for a in soup.find_all("a", href=True):
        u = urljoin(base, a["href"]).split("#")[0]
        if host in urlparse(u).netloc and re.search(r"/\d{4,}", u) and u not in links:
            links.append(u)
    out = []
    for u in links[:25]:
        try:
            s = BeautifulSoup(get(u).content, "html.parser")
            t = datetime.fromisoformat(meta(s, "article:published_time").replace("Z", "+00:00"))
            if not t.tzinfo:
                t = t.replace(tzinfo=NPT)
            title = meta(s, "og:title")
            if title:
                out.append(dict(source=name, title=title, link=u, time=t))
        except (requests.RequestException, ValueError):
            continue
        time.sleep(0.5)
    return out

def collect():
    now = datetime.now(timezone.utc)
    news = []
    for name, base in SITES.items():
        items = []
        for method in (from_feed, from_home):
            try:
                items = method(name, base)
            except Exception as ex:
                print(f"[{name}] {method.__name__}: {ex}", file=sys.stderr)
            if items:
                break
        fresh = [i for i in items if timedelta(0) <= now - i["time"] <= timedelta(hours=HOURS)]
        print(f"{name}: {len(fresh)} taja khabar")
        news += fresh
    return news

def grams(text):
    s = re.sub(r"[\s\W]+", " ", text.lower())
    return {w[:4] for w in s.split() if len(w) > 2}

def load_seen():
    try:
        with open("seen_posters.json", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return []

def cartoon(pic):
    rgb = pic.convert("RGB")
    color = ImageEnhance.Color(ImageOps.posterize(rgb.filter(ImageFilter.MedianFilter(5)), 4)).enhance(1.4)
    edges = rgb.convert("L").filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.FIND_EDGES)
    lines = edges.point(lambda v: 90 if v > 45 else 255).convert("RGB")
    out = ImageChops.multiply(color, lines)
    if pic.mode == "RGBA":
        out.putalpha(pic.getchannel("A"))
    return out

def rank(news):
    """Dherai site le lekheko khabar = hot cake."""
    seen = set(load_seen())
    news = [n for n in news if n["link"] not in seen]
    groups = []
    for n in sorted(news, key=lambda x: x["time"], reverse=True):
        a = grams(n["title"])
        for g in groups:
            b = grams(g[0]["title"])
            if a and b and len(a & b) / min(len(a), len(b)) >= 0.5:
                g.append(n)
                break
        else:
            groups.append([n])
    groups.sort(key=lambda g: (any(w in x["title"] for x in g for w in CHITWAN), len({x["source"] for x in g}), g[0]["time"]), reverse=True)
    return groups[:TOP]

def font(size):
    # Poppins ma Nepali ra English dubai akshar chhan
    path = "fonts/Poppins-Bold.ttf"
    if not os.path.exists(path):  # font chhaina bhane afai download
        os.makedirs("fonts", exist_ok=True)
        data = get("https://raw.githubusercontent.com/google/fonts/main/ofl/poppins/Poppins-Bold.ttf").content
        with open(path, "wb") as fh:
            fh.write(data)
    return ImageFont.truetype(path, size)

def wrap(draw, text, f, width):
    lines = [""]
    for w in text.split():
        test = (lines[-1] + " " + w).strip()
        if draw.textlength(test, font=f) <= width or not lines[-1]:
            lines[-1] = test
        else:
            lines.append(w)
    return lines

@lru_cache(maxsize=32)
def photo(link):
    try:
        url = meta(BeautifulSoup(get(link).content, "html.parser"), "og:image")
        return Image.open(io.BytesIO(get(url).content)).convert("RGB")
    except Exception:
        return None

# Khabar ko shabda anusar pachhadi ka elements
THEMES = [
    ("ह्याक साइबर प्रविधि इन्टरनेट एप", "💻🔒🌐📱"),
    ("क्रिकेट फुटबल खेल खेलाडी", "🏆⚽🏏🥇"),
    ("मौसम वर्षा हिमपात जाडो हुस्सु", "⛅❄🌧🌡"),
    ("बजार सेयर बैंक अर्थ सुन मूल्य", "📈💰🏦🪙"),
    ("संसद सरकार मन्त्री दल निर्वाचन अदालत", "🏛📜🎤🗳"),
    ("शिक्षा विद्यालय विद्यार्थी परीक्षा", "🎓📚✏🏫"),
]
# Yasta khabar ma manche ko pachhadi element rakhiddaina (galat arth lagna sakchha)
SENSITIVE = "मृत्यु निधन हत्या पक्राउ बलात्कार दुर्घटना आत्महत्या अपराध आरोप ठगी भ्रष्टाचार"

def icons(title):
    if any(w in title for w in SENSITIVE.split()):
        return ""
    for words, chars in THEMES:
        if any(w in title for w in words.split()):
            return chars
    return "📰🌐📢✨"

def decorate(img, title):
    path = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
    if not os.path.exists(path):
        return
    emoji = ImageFont.truetype(path, 109)
    spots = [(70, 170, 230, -15), (790, 110, 220, 14), (40, 450, 190, 10), (850, 430, 200, -12)]
    for ch, (x, y, size, angle) in zip(icons(title), spots):
        tile = Image.new("RGBA", (150, 150))
        ImageDraw.Draw(tile).text((75, 75), ch, font=emoji, anchor="mm", embedded_color=True)
        x, y, size = x * S, y * S, size * S
        tile = tile.resize((size, size)).rotate(angle, expand=True)
        img.paste(tile, (x, y), tile)

def cutout(pic):
    """Manche ko photo background bata kaatne. Namile None."""
    try:
        from rembg import new_session, remove
        cut = remove(pic, session=new_session("u2net_human_seg"))
        alpha = cut.getchannel("A").point(lambda a: 255 if a > 128 else 0)
        area = alpha.histogram()[255] / (cut.width * cut.height)
        if 0.12 < area < 0.85:
            return cut.crop(alpha.getbbox())
    except Exception as ex:
        print("cutout:", ex, file=sys.stderr)
    return None

# AI chitra: kalpanik cartoon matra, asli manche wa ghatana hoina
PROMPTS = {
    "💻🔒🌐📱": "laptop, padlock and glowing globe network",
    "🏆⚽🏏🥇": "cricket bat, ball, football and golden trophy",
    "⛅❄🌧🌡": "sky with clouds, sun and mountains",
    "📈💰🏦🪙": "rising chart, coins and a bank building",
    "🎓📚✏🏫": "books, pencils and a graduation cap",
}
_pipe = None

def ai_art(title):
    global _pipe
    subject = PROMPTS.get(icons(title))
    if not subject or os.getenv("USE_AI", "0") != "1":
        return None
    try:
        from diffusers import AutoPipelineForText2Image
        if _pipe is None:
            _pipe = AutoPipelineForText2Image.from_pretrained("stabilityai/sd-turbo")
        prompt = f"realistic close-up stock photograph of {subject}, natural light, sharp focus, no people, no text"
        return _pipe(prompt, num_inference_steps=2, guidance_scale=0.0).images[0]
    except Exception as ex:
        print("ai:", ex, file=sys.stderr)
        return None

def visual(item, h, bg=None, cut_ok=True):
    """Poster ko chitra wala bhag. (image, label) farkauchha."""
    title, W = item["title"], 1080 * S
    art = ai_art(title)
    if art:
        return ImageOps.fit(art, (W, h), Image.LANCZOS), "AI प्रतीकात्मक चित्र"
    pic = photo(item["link"]) if USE_PHOTO else None
    label = "फोटो: " + item["source"] if pic else ""
    sensitive = any(w in title for w in SENSITIVE.split())
    if pic:  # rang ra dhar matra chamkaune, photo ko kura nafarne
        pic = ImageEnhance.Color(ImageEnhance.Contrast(pic).enhance(1.12)).enhance(1.15)
        pic = pic.filter(ImageFilter.UnsharpMask(radius=3, percent=110))
    cut = cutout(pic) if pic and CUTOUT and cut_ok and not sensitive else None
    if pic and CARTOON and not sensitive:
        cut = cartoon(cut) if cut else None
        pic = cartoon(pic)
        label = "कार्टुन शैली · " + label
    if pic and not cut:
        if sensitive:
            pic = ImageOps.grayscale(pic).convert("RGB")
        if pic.width / pic.height > 1.25 * W / h:  # dherai katine bhaye pura photo
            back = ImageOps.fit(pic, (W, h)).filter(ImageFilter.GaussianBlur(16 * S))
            back = ImageEnhance.Brightness(back).enhance(0.5)
            full = ImageOps.contain(pic, (W, h), Image.LANCZOS)
            back.paste(full, ((W - full.width) // 2, (h - full.height) // 2))
            return back, label
        return ImageOps.fit(pic, (W, h), Image.LANCZOS, centering=(0.5, 0.3)), label
    if cut or not pic:
        if cut and not bg:  # usai photo dhamilo pari background
            img = ImageOps.fit(pic, (W, h)).filter(ImageFilter.GaussianBlur(14 * S))
            img = ImageEnhance.Brightness(img).enhance(0.45)
        else:
            base = bg or (130, 15, 40)
            img = Image.new("RGB", (W, h))
            d = ImageDraw.Draw(img)
            for y in range(h):
                d.line([(0, y), (W, y)], fill=tuple(int(c * (1 - 0.35 * y / h)) for c in base))
    if cut:
        k = min(960 * S / cut.width, (h - 170 * S) / cut.height)
        cut = cut.resize((int(cut.width * k), int(cut.height * k)), Image.LANCZOS)
        pos = ((W - cut.width) // 2, h - cut.height)
        mask = Image.new("L", (W, h))
        mask.paste(cut.getchannel("A"), pos)
        glow = mask.filter(ImageFilter.GaussianBlur(10 * S)).point(lambda v: min(255, v * 3))
        img.paste((255, 255, 255), (0, 0), glow)
        img.paste(cut, pos, cut)
    return img, label

# elements/ folder ma aafnai asli photo rakhne
ELEMENTS = {"💻🔒🌐📱": "tech", "🏆⚽🏏🥇": "sport", "⛅❄🌧🌡": "weather",
            "📈💰🏦🪙": "money", "🏛📜🎤🗳": "politics", "🎓📚✏🏫": "education"}

def inset(img, title, top):
    path = f"elements/{ELEMENTS.get(icons(title))}.jpg"
    if not os.path.exists(path):
        return
    size = 300 * S
    pic = ImageOps.fit(Image.open(path).convert("RGB"), (size, size))
    mask = Image.new("L", (size, size))
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    x, y = img.width - size - 50 * S, top + 130 * S
    d = ImageDraw.Draw(img)
    d.ellipse((x - 9 * S, y - 9 * S, x + size + 9 * S, y + size + 9 * S), fill="white")
    img.paste(pic, (x, y), mask)
    d.text((x + size / 2, y + size + 30 * S), "प्रतीकात्मक", font=font(24 * S),
           fill="white", anchor="mm", stroke_width=2 * S, stroke_fill="black")

W_, H_ = 1080, 1350
RED, YELLOW, INK, WHITE = (210, 20, 35), (255, 190, 30), (20, 20, 28), (255, 255, 255)

def headline(d, title, top, height, color, mode, accent):
    size = 78 * S
    while True:
        f = font(size)
        lines = wrap(d, title, f, (W_ - 130) * S)
        if len(lines) * size * 1.6 <= height * S or size <= 32 * S:
            break
        size -= 4 * S
    y = top * S + max(0, (height * S - len(lines) * size * 1.6) / 2)
    mid, last = W_ * S / 2, len(lines) - 1
    for i, line in enumerate(lines):
        c, box = color, None
        half = d.textlength(line, font=f) / 2 + 18 * S
        if mode == "accent" and i == last:
            c = accent
        elif mode == "first" and i == 0:
            c = accent
        elif mode == "mark" and i in (0, last):
            box, c = accent, INK
        elif mode == "boxes":
            box, c = (RED, WHITE) if i == 1 else (WHITE, INK)
        if box:
            d.rectangle((mid - half, y - 4 * S, mid + half, y + size * 1.45), fill=box)
        d.text((mid, y), line, font=f, fill=c, anchor="ma")
        y += size * 1.6

def chip(d, x, y, text, fill, color, size=32):
    f = font(size * S)
    d.rounded_rectangle((x * S, y * S, x * S + d.textlength(text, font=f) + 36 * S,
                         (y + size * 2) * S), 10 * S, fill=fill)
    d.text((x * S + 18 * S, (y + size) * S), text, font=f, fill=color, anchor="lm")

def paste_fade(img, pic, top, edge):
    """photo ko mathi wa tala ko kinara bistarai milaune."""
    ramp = Image.new("L", (1, pic.height), 255)
    for i in range(160 * S):
        row = i if edge == "top" else pic.height - 1 - i
        ramp.putpixel((0, row), int(255 * i / (160 * S)))
    img.paste(pic, (0, top * S), ramp.resize(pic.size))

STYLES = ["akhabar", "green", "red", "beige", "boxes", "navy"]

BS_MONTHS = "बैशाख जेठ असार साउन भदौ असोज कात्तिक मंसिर पुष माघ फागुन चैत".split()

def bs_date(t):
    """Nepali miti, jastai: १३ पुष २०८३"""
    try:
        import nepali_datetime
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "nepali-datetime"], check=True)
        import nepali_datetime
    d = nepali_datetime.date.from_datetime_date(t.astimezone(NPT).date())
    text = f"{d.day} {BS_MONTHS[d.month - 1]} {d.year}"
    return text.translate(str.maketrans("0123456789", "०१२३४५६७८९"))

def brand(img, x, y):
    """logo.png bhaye logo, natra naam."""
    if not os.path.exists("logo.png"):
        chip(ImageDraw.Draw(img), x, y, BRAND, WHITE, RED, 34)
        return
    logo = Image.open("logo.png").convert("RGBA")
    logo.thumbnail((330 * S, 140 * S), Image.LANCZOS)
    pad = 10 * S
    x, y = x * S, y * S
    ImageDraw.Draw(img).rounded_rectangle(
        (x, y, x + logo.width + 2 * pad, y + logo.height + 2 * pad), 18 * S, fill=WHITE)
    img.paste(logo, (x + pad, y + pad), logo)

def poster(n, group, path):
    item = group[0]
    title = item["title"]
    sensitive = any(w in title for w in SENSITIVE.split())
    style = "akhabar" if sensitive else STYLES[n % len(STYLES)]
    W, H = W_ * S, H_ * S
    bg = {"akhabar": WHITE, "green": WHITE, "red": (150, 8, 18), "beige": (8, 8, 10),
          "boxes": (90, 5, 12), "navy": (12, 20, 50)}[style]
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    badge = bs_date(item["time"])

    if style == "akhabar":
        pic, label = visual(item, 690 * S, cut_ok=False)
        img.paste(pic, (0, 170 * S))
        d.ellipse((-300 * S, 815 * S, 1380 * S, 1100 * S), fill=(20, 110, 190))
        d.ellipse((-300 * S, 830 * S, 1380 * S, 1120 * S), fill=WHITE)
        d.rectangle((0, 960 * S, W, H), fill=WHITE)
        headline(d, title, 880, 360, INK, "plain", INK)
        brand(img, 40, 30)
    elif style == "green":
        green = (20, 130, 80)
        d.rectangle((0, 0, W, 460 * S), fill=green)
        pic, label = visual(item, 820 * S, cut_ok=False)
        pic = pic.resize((W - 60 * S, 820 * S))
        mask = Image.new("L", pic.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, *pic.size), 40 * S, fill=255)
        img.paste(pic, (30 * S, 30 * S), mask)
        headline(d, title, 875, 390, INK, "accent", green)
        brand(img, 55, 650)
    elif style == "red":
        pic, label = visual(item, 750 * S, bg=bg)
        paste_fade(img, pic, 520, "top")
        headline(d, title, 170, 360, WHITE, "accent", YELLOW)
        brand(img, 390, 30)
        real = None if sensitive or not (USE_PHOTO and CUTOUT) else photo(item["link"])
        if real:  # sample jastai sano asli photo
            small = ImageOps.expand(ImageOps.fit(real, (360 * S, 260 * S)), 7 * S, WHITE)
            img.paste(small, (30 * S, 985 * S))
    elif style in ("beige", "boxes"):
        tone = (190, 170, 140) if style == "beige" else (150, 10, 20)
        pic, label = visual(item, 880 * S, bg=tone)
        paste_fade(img, pic, 0, "bottom")
        headline(d, title, 850, 410, WHITE, "mark" if style == "beige" else "boxes", YELLOW)
        brand(img, 40, 30)
    else:
        pic, label = visual(item, 760 * S)
        paste_fade(img, pic, 510, "top")
        headline(d, title, 190, 340, WHITE, "first", YELLOW)
        brand(img, 40, 30)

    if not sensitive:
        inset(img, title, (170 if style in ("akhabar", "beige", "boxes") else 540) * S)
    d = ImageDraw.Draw(img)
    light = style in ("akhabar", "green")
    pos = {"akhabar": (40, 195), "green": (55, 140), "red": (40, 540),
           "beige": (40, 185), "boxes": (40, 185), "navy": (40, 540)}[style]
    chip(d, pos[0], pos[1], badge, RED, WHITE, 28)
    d.text((W / 2, 1300 * S), "पूरा समाचार कमेन्टमा", font=font(36 * S),
           fill=RED if light else YELLOW, anchor="mm")
    if label.startswith("AI"):  # AI photo lai asli nabujhiyos
        ImageDraw.Draw(img).text((W - 45 * S, 1245 * S), label, font=font(24 * S), fill=WHITE,
                                 anchor="rm", stroke_width=2 * S, stroke_fill="black")
    img.save(path)

PROMPT = """Rewrite this Nepali news headline so it is catchy and makes people want to read.
Rules: Nepali only. Use only facts in the original. No new names, numbers, claims, blame or quotes.
Do not exaggerate. Keep "alleged" or "claimed" wording. At most 12 words. Reply with the headline only.
Headline: """

def numbers(text):
    text = text.translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    return set(re.findall(r"\d+", text))

def viral(title):
    """Gemini le headline lekhchha; shanka bhaye purano nai rakhchha."""
    key = os.getenv("GEMINI_API_KEY")
    if not key or any(w in title for w in SENSITIVE.split()):
        return title
    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"
    try:
        res = requests.post(url, headers={"x-goog-api-key": key}, timeout=30,
                            json={"contents": [{"parts": [{"text": PROMPT + title}]}]})
        res.raise_for_status()
        new = res.json()["candidates"][0]["content"]["parts"][0]["text"].strip().strip('"*')
        if new and "\n" not in new and len(new) <= len(title) * 1.6 and numbers(new) <= numbers(title):
            return new
    except (requests.RequestException, KeyError, IndexError, ValueError) as ex:
        print("headline:", ex, file=sys.stderr)
    return title

def main():
    if not features.check("raqm"):
        print("Chetawani: raqm chhaina, Nepali akshar bigrana sakchha", file=sys.stderr)
    groups = rank(collect())
    if not groups:
        print("Naya khabar chhaina")
        return
    os.makedirs("output", exist_ok=True)
    report = []
    for i, g in enumerate(groups, 1):
        original = g[0]["title"]
        g[0]["title"] = viral(original)
        poster(i - 1 + datetime.now(NPT).hour, g, f"output/news_{i}.png")
        report.append(dict(poster=f"news_{i}.png", title=g[0]["title"], original=original,
                           links=[x["link"] for x in g]))
    used = load_seen() + [x["link"] for g in groups for x in g]
    with open("output/seen_posters.json", "w", encoding="utf-8") as fh:
        json.dump(used[-500:], fh)
    with open("output/news.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(f"{len(groups)} poster output/ ma bane")

if __name__ == "__main__":
    main()
