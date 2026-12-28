#!/usr/bin/env python3
"""Pachhillo 5 ghantako hot khabar bata news poster banaune."""
import calendar, io, json, os, re, sys, time
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

import feedparser, requests
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont, ImageOps, features

BRAND = os.getenv("BRAND", "Mero News")
HOURS = int(os.getenv("HOURS", "5"))
TOP = int(os.getenv("TOP", "5"))
# Arkako photo use garna anumati chahinchha, tesaile default band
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

def rank(news):
    """Dherai site le lekheko khabar = hot cake."""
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
    groups.sort(key=lambda g: (len({x["source"] for x in g}), g[0]["time"]), reverse=True)
    return groups[:TOP]

def font(size):
    for p in ("fonts/NotoSansDevanagari-Bold.ttf",
              "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    sys.exit("Devanagari font bhetiena: sudo apt install fonts-noto-core")

def wrap(draw, text, f, width):
    lines = [""]
    for w in text.split():
        test = (lines[-1] + " " + w).strip()
        if draw.textlength(test, font=f) <= width or not lines[-1]:
            lines[-1] = test
        else:
            lines.append(w)
    return lines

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

def poster(group, path):
    W, H, NAVY = 1080, 1350, (20, 28, 80)
    item = group[0]
    img = Image.new("RGB", (W, H), NAVY)
    pic = photo(item["link"]) if USE_PHOTO else None
    cut = cutout(pic) if pic else None
    if pic and not cut:
        img.paste(ImageOps.fit(pic, (W, 850)), (0, 0))
    d = ImageDraw.Draw(img)
    if cut or not pic:
        for y in range(850):
            k = y / 850
            d.line([(0, y), (W, y)], fill=(int(170 - 150 * k), int(25 + 3 * k), int(50 + 30 * k)))
        for r in range(180, 381, 65):  # pachhadi ka golo rekha
            d.ellipse((W / 2 - r, 470 - r, W / 2 + r, 470 + r), outline=(210, 90, 120), width=3)
        decorate(img, item["title"])
    if cut:
        k = min(900 / cut.width, 790 / cut.height)
        cut = cut.resize((int(cut.width * k), int(cut.height * k)))
        img.paste(cut, ((W - cut.width) // 2, 850 - cut.height), cut)
    elif not pic:
        d.text((W / 2, 470), "ताजा खबर", font=font(130), fill="white", anchor="mm")
    fade = Image.new("L", (1, 220))
    fade.putdata([int(255 * y / 219) for y in range(220)])
    img.paste(Image.new("RGB", (W, 220), NAVY), (0, 630), fade.resize((W, 220)))
    d.rounded_rectangle((40, 40, 70 + d.textlength(BRAND, font=font(38)), 110), 16, fill="white")
    d.text((55, 75), BRAND, font=font(38), fill=NAVY, anchor="lm")
    size = 76
    while True:
        f = font(size)
        lines = wrap(d, item["title"], f, W - 100)
        if len(lines) * size * 1.45 <= 380 or size <= 36:
            break
        size -= 4
    y = 870
    for i, line in enumerate(lines):
        color = (255, 208, 40) if i < (len(lines) + 1) // 2 else "white"
        d.text((W / 2, y), line, font=f, fill=color, anchor="ma")
        y += size * 1.45
    sources = ", ".join(sorted({x["source"] for x in group}))
    if pic:
        d.text((W - 30, 40), "फोटो: " + item["source"], font=font(28), fill="white",
               anchor="ra", stroke_width=2, stroke_fill="black")
    when = item["time"].astimezone(NPT).strftime("%Y-%m-%d %H:%M")
    d.text((W / 2, 1290), f"स्रोत: {sources}  |  {when}", font=font(30),
           fill=(190, 200, 235), anchor="mm")
    img.save(path)

def main():
    if not features.check("raqm"):
        print("Chetawani: raqm chhaina, Nepali akshar bigrana sakchha", file=sys.stderr)
    groups = rank(collect())
    if not groups:
        sys.exit("Taja khabar bhetiena")
    os.makedirs("output", exist_ok=True)
    report = []
    for i, g in enumerate(groups, 1):
        poster(g, f"output/news_{i}.png")
        report.append(dict(poster=f"news_{i}.png", title=g[0]["title"],
                           links=[x["link"] for x in g]))
    with open("output/news.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(f"{len(groups)} poster output/ ma bane")

if __name__ == "__main__":
    main()
