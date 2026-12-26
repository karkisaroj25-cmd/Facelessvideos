"""Make a 10-story Nepali news video from Ujyaalo Online."""
import argparse, array, asyncio, io, json, math, random, re
import subprocess, sys, wave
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


def ticker_image(news):
    text = "   ◆   ".join(n["title"] for n in news)
    f = font(28)
    width = int(f.getlength(text)) + 40
    img = Image.new("RGB", (width, 55), "white")
    ImageDraw.Draw(img).text((20, 27), text, font=f, fill="#1533a8", anchor="lm")
    path = TMP / "ticker.png"
    img.save(path)
    return path


# ---------- animation ----------
FPS, RATE = 25, 44100
NUM_SECS, TRANS = 1.6, 0.5
PHOTO = (1056, 540)


def ease(x):                      # 0..1, fast then slow
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def overshoot(x):                 # "pop" effect
    x = min(max(x, 0.0), 1.0) - 1
    return 1 + 2.7 * x ** 3 + 1.7 * x ** 2


def prepare(item, title):
    photo = item["photo"]
    back = ImageOps.fit(photo, PHOTO).filter(ImageFilter.GaussianBlur(25))
    front = ImageOps.contain(photo, PHOTO)
    back.paste(front, ((PHOTO[0] - front.width) // 2, (PHOTO[1] - front.height) // 2))
    mask = Image.new("L", PHOTO, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, *PHOTO], 45, fill=255)
    text = Image.new("RGBA", (940, 80))
    d = ImageDraw.Draw(text)
    t, f = fit_text(d, item["title"], 46, 920)
    d.text((470, 40), t, font=f, fill="white", anchor="mm")
    return base(title), back, mask, text


def story_frame(parts, i, t, secs):
    bg, photo, mask, text = parts
    img = bg.copy()
    # photo: zoom in, zoom out, slide left, slide right
    p, mode = t / secs, i % 4
    zoom = [1 + .18 * p, 1.18 - .18 * p, 1.16, 1.16][mode]
    w, h = PHOTO[0] / zoom, PHOTO[1] / zoom
    x = (PHOTO[0] - w) * [.5, .5, p, 1 - p][mode]
    y = (PHOTO[1] - h) * .4
    moved = photo.resize(PHOTO, Image.BILINEAR, box=(x, y, x + w, y + h))
    img.paste(moved, (42, 100), mask)
    d = ImageDraw.Draw(img)
    d.text((1088, 115), "स्रोत: उज्यालो अनलाइन", font=font(24), fill="white",
           anchor="ra", stroke_width=2, stroke_fill="black")
    # headline bar slides in, with moving stripes and chevrons
    dx = int(-1150 * (1 - ease((t - .3) / .6)))
    bar = Image.new("RGB", (1110, 80), "#d9141e")
    b = ImageDraw.Draw(bar)
    off = int(t * 120) % 90
    for sx in range(-180 + off, 1200, 90):
        b.polygon([(sx, 80), (sx + 35, 0), (sx + 65, 0), (sx + 30, 80)], fill="#e8262f")
    shine = int(t * 600) % 1800 - 200
    b.polygon([(shine, 80), (shine + 40, 0), (shine + 60, 0), (shine + 20, 80)], fill="#ff6b6b")
    for n, cx in enumerate((20, 55, 90)):
        color = "#ffffff" if int(t * 6) % 3 == n else "#ffd21f"
        b.polygon([(cx, 17), (cx + 25, 40), (cx, 63), (cx + 14, 63),
                   (cx + 39, 40), (cx + 14, 17)], fill=color)
    shape = Image.new("L", bar.size, 0)
    ImageDraw.Draw(shape).polygon([(0, 0), (1110, 0), (1075, 80), (0, 80)], fill=255)
    img.paste(bar, (30 + dx, 565), shape)
    tx = int(500 * (1 - ease((t - .7) / .5)))
    if t > .7:
        img.paste(text, (160 + tx, 565), text)
    # small number badge
    d.ellipse([60, 120, 140, 200], fill="#d9141e", outline="#ffd21f", width=5)
    d.text((100, 160), digits(i), font=font(44), fill="white", anchor="mm")
    return img


def digits(n):
    s = str(n)
    if NEPALI_DIGITS:
        s = s.translate(str.maketrans("0123456789", "०१२३४५६७८९"))
    return s


def number_frame(n, t):
    img = Image.new("RGB", (W, H), "#6e0b12")
    d = ImageDraw.Draw(img)
    for k in range(5):                       # expanding rings
        r = (t * 260 + k * 160) % 800
        d.ellipse([640 - r, 360 - r, 640 + r, 360 + r], outline="#8f151e", width=14)
    for k in range(8):                       # rotating arcs
        start = t * 140 + k * 45
        d.arc([360, 80, 920, 640], start, start + 25, fill="#ffd21f", width=16)
    r = max(1, int(230 * overshoot(t / .55)))
    d.ellipse([640 - r, 360 - r, 640 + r, 360 + r], fill="#d9141e",
              outline="#ffd21f", width=min(16, r))
    size = max(10, int(250 * overshoot((t - .1) / .55)))
    d.text((640, 360), digits(n), font=font(size), fill="white", anchor="mm")
    return img


def transition(old, new, p, kind):
    p = ease(p)
    x = int(W * p)
    if kind == 0:                            # push left
        out = Image.new("RGB", (W, H))
        out.paste(old, (-x, 0))
        out.paste(new, (W - x, 0))
    elif kind == 1:                          # wipe with gold edge
        out = old.copy()
        out.paste(new.crop((0, 0, x, H)), (0, 0))
        ImageDraw.Draw(out).rectangle([x - 12, 0, x + 12, H], fill="#ffd21f")
    elif kind == 2:                          # circle reveal
        mask = Image.new("L", (W, H), 0)
        r = int(760 * p)
        ImageDraw.Draw(mask).ellipse([640 - r, 360 - r, 640 + r, 360 + r], fill=255)
        out = Image.composite(new, old, mask)
    else:                                    # cross fade
        out = Image.blend(old, new, p)
    return out


# ---------- audio ----------
def run(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *map(str, args)], check=True)


async def speak(text, path):
    import edge_tts
    await edge_tts.Communicate(text, VOICE, rate="+5%").save(str(path))


def duration(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                   "format=duration", "-of", "csv=p=0", str(path)])
    return float(out)


def write_wav(path, samples):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(array.array("h", (int(v * 32767) for v in samples)).tobytes())


def make_sounds():
    """Own whoosh and music, so there is no copyright problem."""
    rnd, low, whoosh = random.Random(1), 0.0, []
    n = int(RATE * .6)
    for i in range(n):
        p = i / n
        low += (.02 + .3 * math.sin(math.pi * p)) * (rnd.uniform(-1, 1) - low)
        whoosh.append(.8 * low * math.sin(math.pi * p) ** 2)
    write_wav(TMP / "whoosh.wav", whoosh)
    if Path("music.mp3").exists():           # your own music, if you add it
        return Path("music.mp3")
    chords = [(220, 261.6, 329.6), (174.6, 220, 261.6),
              (196, 246.9, 293.7), (164.8, 207.7, 246.9)]
    music, beat = [], int(RATE * .5)
    for chord in chords:
        for b in range(8):
            for i in range(beat):
                t, u = i / RATE, (b * beat + i) / (8 * beat)
                pad = sum(math.sin(2 * math.pi * f * t) for f in chord) / 3
                pluck = math.sin(2 * math.pi * chord[b % 3] * 2 * t) * math.exp(-7 * t)
                kick = math.sin(2 * math.pi * 55 * t) * math.exp(-18 * t)
                edge = min(1, t * 100, (.5 - t) * 100)
                music.append(edge * (.25 * pad * math.sin(math.pi * u) ** .3
                                     + .25 * pluck + .35 * kick))
    write_wav(TMP / "music.wav", music)
    return TMP / "music.wav"


def mix_audio(events, music, total):
    args = ["-stream_loop", -1, "-i", music]
    filters = ["[0:a]volume=0.15[a0]"]
    for k, (path, start, volume) in enumerate(events, 1):
        args += ["-i", path]
        ms = int(start * 1000)
        filters.append(f"[{k}:a]aresample={RATE},adelay={ms}:all=1,volume={volume}[a{k}]")
    labels = "".join(f"[a{k}]" for k in range(len(events) + 1))
    filters.append(f"{labels}amix=inputs={len(events) + 1}:duration=longest:"
                   "normalize=0,alimiter=limit=0.95[out]")
    out = TMP / "audio.m4a"
    run(*args, "-filter_complex", ";".join(filters), "-map", "[out]",
        "-t", f"{total:.2f}", "-c:a", "aac", "-ar", RATE, "-ac", 2, out)
    return out


# ---------- video ----------
def build(news, demo):
    music = make_sounds()
    ticker = Image.open(ticker_image(news)).convert("RGB")
    events, plan, clock = [], [], 0.0
    for i, item in enumerate(news, 1):
        secs = 3.0
        if not demo:
            mp3 = TMP / f"voice{i}.mp3"
            asyncio.run(speak(f'{item["title"]}। {item["summary"]}', mp3))
            secs = duration(mp3) + 1.0
        events.append((TMP / "whoosh.wav", clock, 0.8))
        clock += NUM_SECS                    # number first
        events.append((TMP / "whoosh.wav", clock, 0.8))
        if not demo:
            events.append((mp3, clock + TRANS, 1.3))
        clock += secs                        # then the news
        plan.append((i, item, secs))
    audio = mix_audio(events, music, clock)

    now = datetime.now(NPT)
    final = OUT / f"news-{now:%Y-%m-%d-%H%M}.mp4"
    video = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(audio),
         "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
         "-c:a", "copy", "-shortest", str(final)], stdin=subprocess.PIPE)
    frame_no, segment = 0, 0
    last = Image.new("RGB", (W, H), "black")

    def show(draw, secs):
        nonlocal frame_no, segment, last
        previous = last
        for k in range(round(secs * FPS)):
            t = k / FPS
            img = draw(t)
            if t < TRANS:
                img = transition(previous, img, t / TRANS, segment % 4)
            last = img.copy()
            off = int(frame_no / FPS * 130) % ticker.width
            img.paste("white", (0, 665, W, H))
            for x in range(-off, W, ticker.width):
                img.paste(ticker, (x, 665))
            video.stdin.write(img.tobytes())
            frame_no += 1
        segment += 1

    for i, item, secs in plan:
        show(lambda t: number_frame(i, t), NUM_SECS)
        parts = prepare(item, TITLES[(i - 1) % len(TITLES)])
        show(lambda t: story_frame(parts, i, t, secs), secs)
    video.stdin.close()
    if video.wait():
        sys.exit("ffmpeg failed")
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
