"""Make a 10-story Nepali news video from Ujyaalo Online."""
import argparse, asyncio, io, json, re, subprocess, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

SITE = "https://www.ujyaaloonline.com"
NPT = timezone(timedelta(hours=5, minutes=45))
HOURS = 2
ACCIDENT = ["दुर्घटना", "घाइते", "आगलागी", "पहिरो", "बाढी", "ज्यान गयो", "मृत्यु"]
SECTIONS = [("/politics", 3, None), ("/social", 2, ACCIDENT),   # (page, stories, filter)
            ("/world", 3, None), ("/sport", 2, None)]
COUNT = 10
W, H = 1280, 720
OUT, TMP = Path("output"), Path("tmp")
SEEN = Path("seen.json")
VOICE = "ne-NP-HemkalaNeural"   # male: ne-NP-SagarNeural
NEPALI_DIGITS = False           # True shows १ २ ३
TITLES = ["देश दुनियाको खबर", "हामी निरन्तर तपाईंको खबरको साथमा",
          'तपाईंको हातमा "खबर संक्षेप" को साथमा', "निष्पक्ष समाचारको स्वतन्त्र अभ्यास"]
UA = {"User-Agent": "Mozilla/5.0 (news-video-bot)"}


def font(size):
    for p in ("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
              "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    sys.exit("No Devanagari font. Install fonts-noto-core.")


# ---------- news ----------
def get(url):
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    return r


def page_links(path):
    """Article links (/detail/12345) on a page, in page order."""
    from bs4 import BeautifulSoup
    try:
        soup = BeautifulSoup(get(SITE + path).text, "html.parser")
    except requests.RequestException as e:
        print("Failed:", path, e)
        return []
    links = []
    for a in soup.select("a[href]"):
        u = urljoin(SITE + "/", a["href"]).split("#")[0]
        if re.search(r"/detail/\d+/?$", u) and u not in links:
            links.append(u)
    print(path or "/", "->", len(links), "links")
    return links


def published_time(soup, html):
    m = soup.find("meta", property="article:published_time")
    value = m.get("content") if m else None
    if not value:
        found = re.search(r'"datePublished"\s*:\s*"([^"]+)"', html)
        value = found.group(1) if found else None
    if not value:
        return None
    try:
        t = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=NPT)


def read_article(url):
    from bs4 import BeautifulSoup
    html = get(url).text
    soup = BeautifulSoup(html, "html.parser")

    def meta(name):
        m = soup.find("meta", property=name)
        return (m.get("content") or "").strip() if m else ""

    title, image = meta("og:title"), meta("og:image")
    if not title or not image or image.endswith("default.png"):
        return None
    photo = Image.open(io.BytesIO(get(urljoin(url, image)).content)).convert("RGB")
    return {"url": url, "title": title.split(" :: ")[0].split(" | ")[0],
            "summary": meta("og:description")[:300], "photo": photo,
            "time": published_time(soup, html)}


def collect():
    seen = set(json.loads(SEEN.read_text())) if SEEN.exists() else set()
    home = page_links("")          # home page position = how prominent it is
    now = datetime.now(NPT)
    cache, chosen = {}, []

    def load(u):
        if u not in cache:
            try:
                cache[u] = read_article(u)
            except Exception as e:
                print("Skipped", u, e)
                cache[u] = None
        return cache[u]

    def rank(item):
        recent = item["time"] and now - item["time"] <= timedelta(hours=HOURS)
        place = home.index(item["url"]) if item["url"] in home else 999
        number = int(re.search(r"\d+", item["url"].split("/detail/")[1]).group())
        # not used before, then last 2 hours, then home page, then newest
        return (item["url"] in seen, not recent, place, -number)

    for path, quota, words in SECTIONS:
        items = [load(u) for u in page_links(path)[:25]]
        items = [i for i in items if i and i not in chosen]
        if words:
            items = [i for i in items
                     if any(w in i["title"] + i["summary"] for w in words)]
        chosen += sorted(items, key=rank)[:quota]

    if len(chosen) < COUNT:        # fill up with other top stories
        extra = [load(u) for u in (page_links("/latest-news") + home)[:40]]
        for i in sorted([x for x in extra if x], key=rank):
            if i not in chosen and len(chosen) < COUNT:
                chosen.append(i)
    if not chosen:
        sys.exit("No stories found. The site may be blocking GitHub.")
    return chosen[:COUNT]


def demo_news():
    return [{"url": f"demo{i}", "title": f"नमुना समाचार शीर्षक {i}",
             "summary": "यो परीक्षणका लागि राखिएको समाचार हो।",
             "photo": Image.new("RGB", (900, 600), (40, 80 + i * 15, 120))}
            for i in range(1, COUNT + 1)]


# ---------- drawing ----------
def fit_text(d, text, size, width):
    while size > 22 and d.textlength(text, font=font(size)) > width:
        size -= 2
    while d.textlength(text, font=font(size)) > width and len(text) > 5:
        text = text[:-2] + "…"
    return text, font(size)


def base(title):
    img = Image.new("RGB", (W, H), "#e9e9ee")
    d = ImageDraw.Draw(img)
    for x in range(10, W, 18):              # dotted backdrop
        for y in range(10, H, 18):
            d.ellipse([x, y, x + 5, y + 5], fill="#d2d2da")
    d.rounded_rectangle([30, 60, 1110, 660], 55, fill="#c8961e")
    d.rectangle([150, 20, 990, 92], fill="#6e0b12")
    t, f = fit_text(d, title, 44, 800)
    d.text((570, 56), t, font=f, fill="white", anchor="mm")
    return img


def story_frame(item, title):
    img = base(title)
    size = (1056, 540)
    back = ImageOps.fit(item["photo"], size).filter(ImageFilter.GaussianBlur(25))
    front = ImageOps.contain(item["photo"], size)
    back.paste(front, ((size[0] - front.width) // 2, (size[1] - front.height) // 2))
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, *size], 45, fill=255)
    img.paste(back, (42, 100), mask)
    d = ImageDraw.Draw(img)
    d.polygon([(30, 565), (1140, 565), (1105, 645), (30, 645)], fill="#d9141e")
    for x in (50, 85, 120):                  # chevrons
        d.polygon([(x, 582), (x + 25, 605), (x, 628), (x + 14, 628),
                   (x + 39, 605), (x + 14, 582)], fill="#ffd21f")
    t, f = fit_text(d, item["title"], 46, 900)
    d.text((630, 604), t, font=f, fill="white", anchor="mm")
    d.text((1088, 115), "स्रोत: उज्यालो अनलाइन", font=font(24), fill="white",
           anchor="ra", stroke_width=2, stroke_fill="black")
    return img


def number_frame(n):
    s = str(n)
    if NEPALI_DIGITS:
        s = s.translate(str.maketrans("0123456789", "०१२३४५६७८९"))
    img = Image.new("RGB", (W, H), "#6e0b12")
    d = ImageDraw.Draw(img)
    d.ellipse([390, 110, 890, 610], fill="#d9141e", outline="#ffd21f", width=18)
    d.text((640, 360), s, font=font(260), fill="white", anchor="mm")
    return img


def ticker_image(news):
    text = "   ◆   ".join(n["title"] for n in news)
    f = font(28)
    width = int(f.getlength(text)) + 40
    img = Image.new("RGB", (width, 55), "white")
    ImageDraw.Draw(img).text((20, 27), text, font=f, fill="#1533a8", anchor="lm")
    path = TMP / "ticker.png"
    img.save(path)
    return path


# ---------- audio and video ----------
def run(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *map(str, args)], check=True)


async def speak(text, path):
    import edge_tts
    await edge_tts.Communicate(text, VOICE, rate="+5%").save(str(path))


def duration(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                   "format=duration", "-of", "csv=p=0", str(path)])
    return float(out)


ENCODE = ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
          "-r", "30", "-c:a", "aac", "-ar", "44100", "-ac", "2"]
SILENCE = ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]


def build(news, demo):
    ticker = ticker_image(news)
    clips, offset = [], 0.0
    for i, item in enumerate(news, 1):
        still = TMP / f"story{i}.png"
        story_frame(item, TITLES[(i - 1) % len(TITLES)]).save(still)
        if demo:
            audio, secs = SILENCE, 3.0
        else:
            mp3 = TMP / f"voice{i}.mp3"
            asyncio.run(speak(f'{item["title"]}। {item["summary"]}', mp3))
            audio, secs = ["-i", mp3], duration(mp3) + 0.6
        clip = TMP / f"clip{i}.mp4"
        run("-loop", 1, "-framerate", 30, "-i", still, *audio,
            "-loop", 1, "-framerate", 30, "-i", ticker,
            "-filter_complex",
            f"[0][2]overlay=x='W-mod((t+{offset})*130,W+w)':y=665[v];[1:a]apad[a]",
            "-map", "[v]", "-map", "[a]", "-t", f"{secs:.2f}", *ENCODE, clip)
        offset += secs

        card = TMP / f"num{i}.png"
        number_frame(i).save(card)
        num = TMP / f"num{i}.mp4"
        run("-loop", 1, "-framerate", 30, "-i", card, *SILENCE,
            "-t", "1.2", *ENCODE, num)
        clips += [clip, num]          # news, then its number

    listing = TMP / "list.txt"
    listing.write_text("".join(f"file '{c.name}'\n" for c in clips))
    now = datetime.now(NPT)
    final = OUT / f"news-{now:%Y-%m-%d-%H%M}.mp4"
    run("-f", "concat", "-safe", 0, "-i", listing, "-c", "copy", final)
    return final


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="fake news, no internet")
    demo = ap.parse_args().demo
    OUT.mkdir(exist_ok=True)
    TMP.mkdir(exist_ok=True)
    news = demo_news() if demo else collect()
    print("Created", build(news, demo))
    if not demo:
        old = json.loads(SEEN.read_text()) if SEEN.exists() else []
        SEEN.write_text(json.dumps((old + [n["url"] for n in news])[-300:]))
