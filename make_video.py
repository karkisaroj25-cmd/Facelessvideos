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
CHANNEL = "समाचार अपडेट"   # your channel name
NAVY, RED = "#0b1a33", "#c8102e"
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


LABELS = {"/politics": "राजनीति", "/social": "दुर्घटना",
          "/world": "अन्तर्राष्ट्रिय", "/sport": "खेलकुद"}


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
        best = sorted(items, key=rank)[:quota]
        for item in best:
            item["section"] = LABELS[path]
        chosen += best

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


def ticker_image(news):
    text = "     ◆     ".join(n["title"] for n in news) + "     ◆     "
    f = font(26)
    img = Image.new("RGB", (max(int(f.getlength(text)), 100), 50), "white")
    ImageDraw.Draw(img).text((0, 25), text, font=f, fill="#1533a8", anchor="lm")
    path = TMP / "ticker.png"
    img.save(path)
    return path


# ---------- animation ----------
FPS, RATE = 25, 44100
NUM_SECS, TRANS = 1.5, 0.45


def ease(x):                      # 0..1, fast then slow
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def overshoot(x):                 # "pop" effect
    x = min(max(x, 0.0), 1.0) - 1
    return 1 + 2.7 * x ** 3 + 1.7 * x ** 2


def wrap(text, size, width, lines=2):
    """Split a headline into lines, shrinking the text until it fits."""
    while True:
        f, out = font(size), [""]
        for word in text.split():
            trial = (out[-1] + " " + word).strip()
            if f.getlength(trial) <= width or not out[-1]:
                out[-1] = trial
            else:
                out.append(word)
        if (len(out) <= lines and all(f.getlength(x) <= width for x in out)) or size <= 28:
            if len(out) > lines:
                out = out[:lines]
                out[-1] += "…"
            return out, f
        size -= 2


MAROON, GOLD, BLUE = "#6e0b12", "#d6a12a", "#1533a8"


def vgrad(size, top, bottom):
    ramp = Image.linear_gradient("L").resize(size)
    return Image.composite(Image.new("RGB", size, bottom), Image.new("RGB", size, top), ramp)


def rounded(size, radius):
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius, fill=255)
    return mask


def backdrop(t):
    """Light studio background with a slowly turning globe."""
    img = vgrad((W, H), "#ffffff", "#dfe3ea")
    d = ImageDraw.Draw(img)
    cx, cy, r = 1150, 330, 430
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline="#c3cad6", width=3)
    for k in range(10):                                   # turning meridians
        w = abs(int(r * math.cos(t * .25 + k * math.pi / 10)))
        d.ellipse([cx - w, cy - r, cx + w, cy + r], outline="#ccd2dd", width=2)
    for lat in range(-60, 90, 30):
        y = cy + r * math.sin(math.radians(lat))
        w = r * math.cos(math.radians(lat))
        d.line([cx - w, y, cx + w, y], fill="#ccd2dd", width=2)
    return img


def chevrons(d, x, y, t, size=30):
    for n, color in enumerate(("#e0121c", "#ff8a00", "#ffd21f")):
        lit = int(t * 7) % 3 == n
        px = x + n * int(size * 1.25)
        d.polygon([(px, y - size), (px + size * .7, y - size), (px + size * 1.5, y),
                   (px + size * .7, y + size), (px, y + size), (px + size * .8, y)],
                  fill="#ffffff" if lit else color)


def title_banner(img, i, t):
    """Top banner: the title changes every 4 seconds with a chevron sweep."""
    n, local = int(t // 4), t % 4
    banner = vgrad((968, 80), "#8f1019", "#4c060b")
    d = ImageDraw.Draw(banner)
    if n and local < .5:
        for k in range(12):
            x = int(local * 2 * 1300) - 400 + k * 38
            d.polygon([(x, 8), (x + 16, 8), (x + 46, 40), (x + 16, 72), (x, 72),
                       (x + 30, 40)], fill="#ffd21f")
    else:
        title = TITLES[(i - 1 + n) % len(TITLES)]
        text, f = fit_text(d, title, 48, 910)
        rise = int(70 * (1 - ease((local - (.5 if n else .15)) / .35)))
        d.text((484, 40 + rise), text, font=f, fill="white", anchor="mm")
    y = int(-120 + 150 * ease(t / .4))
    img.paste(banner, (75, y))


def badge(img, t):
    d = ImageDraw.Draw(img)
    if Path("logo.png").exists():
        logo = Image.open("logo.png").convert("RGBA")
        logo.thumbnail((150, 90))
        img.paste(logo, (975, 580), logo)
        return
    words = CHANNEL.split()
    top, bottom = words[0], " ".join(words[1:]) or "NEWS"
    d.rounded_rectangle([985, 588, 1135, 628], 8, fill="#141414", outline=GOLD, width=3)
    d.rounded_rectangle([972, 624, 1122, 668], 8, fill="#f26a0f", outline="white", width=3)
    text, f = fit_text(d, top, 27, 138)
    d.text((1060, 607), text, font=f, fill="white", anchor="mm")
    text, f = fit_text(d, bottom, 28, 138)
    d.text((1047, 646), text, font=f, fill="white", anchor="mm")


def prepare(item, title):
    photo, size = item["photo"], (1066, 506)
    if 1.4 <= photo.width / photo.height <= 2.6:
        frame = ImageOps.fit(photo, size, Image.LANCZOS)
    else:                                  # keep faces in tall photos
        frame = ImageOps.fit(photo, size).filter(ImageFilter.GaussianBlur(25))
        front = ImageOps.contain(photo, size, Image.LANCZOS)
        frame.paste(front, ((size[0] - front.width) // 2, 0))
    gold = vgrad((1104, 540), "#f6d777", "#9a6b0c")
    return frame, gold, item


def story_frame(parts, i, t, secs):
    frame, gold, item = parts
    img = backdrop(t)
    img.paste("#b9bfca", (40, 88), rounded((1104, 540), 70))       # shadow
    img.paste(gold, (30, 76), rounded((1104, 540), 70))
    p, mode = t / secs, i % 3
    zoom = [1.02 + .12 * p, 1.14 - .12 * p, 1.1][mode]
    w, h = frame.width / zoom, frame.height / zoom
    x = (frame.width - w) * (p if mode == 2 else .5)
    y = (frame.height - h) * .35
    moved = frame.resize(frame.size, Image.BICUBIC, box=(x, y, x + w, y + h))
    img.paste(moved, (49, 94), rounded(frame.size, 55))
    title_banner(img, i, t)

    dx = int(-1100 * (1 - ease((t - .25) / .55)))         # headline bar
    bar = vgrad((1002, 76), "#f0222d", "#a80a13")
    d = ImageDraw.Draw(bar)
    shine = int(t * 450) % 2000 - 200
    d.polygon([(shine, 76), (shine + 40, 0), (shine + 62, 0), (shine + 22, 76)], fill="#ff5a62")
    d.rectangle([0, 0, 172, 76], fill="#eef0f3")
    chevrons(d, 28, 38, t, 27)
    lines, f = wrap(item["title"], 46, 750)
    size = 46 if len(lines) == 1 else 30
    if len(lines) > 1:
        lines, f = wrap(item["title"], size, 750)
    rise = int(60 * (1 - ease((t - .7) / .4)))
    for n, line in enumerate(lines):
        d.text((567, 38 + (n - (len(lines) - 1) / 2) * 35 + rise), line,
               font=f, fill="white", anchor="mm")
    img.paste(bar, (28 + dx, 590))
    badge(img, t)
    d = ImageDraw.Draw(img)
    pop = max(1, int(38 * overshoot((t - .4) / .45)))     # animated number
    d.ellipse([100 - pop, 150 - pop, 100 + pop, 150 + pop], fill="#d9141e",
              outline="#ffd21f", width=min(5, pop))
    if pop > 20:
        d.text((100, 150), digits(i), font=font(40), fill="white", anchor="mm")
    d.text((1096, 560), "स्रोत: उज्यालो अनलाइन", font=font(19), fill="white",
           anchor="rs", stroke_width=2, stroke_fill="black")
    return img


def digits(n):
    s = str(n)
    if NEPALI_DIGITS:
        s = s.translate(str.maketrans("0123456789", "०१२३४५६७८९"))
    return s


def number_frame(n, t):
    img = backdrop(t)
    d = ImageDraw.Draw(img)
    r = max(2, int(215 * overshoot(t / .55)))
    for k in range(10):                                   # spinning gold ring
        start = t * 150 + k * 36
        d.arc([640 - r - 48, 345 - r - 48, 640 + r + 48, 345 + r + 48],
              start, start + 20, fill=GOLD, width=18)
    d.ellipse([640 - r, 345 - r, 640 + r, 345 + r], fill="#c60f19",
              outline=GOLD, width=min(16, r))
    size = max(10, int(240 * overshoot((t - .1) / .55)))
    d.text((640, 345), digits(n), font=font(size), fill="white", anchor="mm")
    x = int(-700 + 700 * ease((t - .25) / .45))
    d.polygon([(x, 600), (x + 560, 600), (x + 525, 660), (x, 660)], fill=MAROON)
    d.text((x + 270, 630), "अर्को समाचार" if n > 1 else "पहिलो समाचार",
           font=font(36), fill="white", anchor="mm")
    chevrons(d, x + 590, 630, t, 26)
    return img


def transition(old, new, p, kind):
    p = ease(p)
    if kind % 3 == 0:                      # red and gold stripes sweep across
        out = old.copy()
        x = int(-300 + (W + 600) * p)
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).polygon([(0, 0), (x + 200, 0), (x, H), (0, H)], fill=255)
        out.paste(new, (0, 0), mask)
        d = ImageDraw.Draw(out)
        for off, width, color in ((-40, 50, GOLD), (10, 120, "#c60f19"), (130, 24, "#ffffff")):
            a = x + off
            d.polygon([(a + 200, 0), (a + 200 + width, 0), (a + width, H), (a, H)], fill=color)
    elif kind % 3 == 1:                    # zoom through with a white flash
        z = 1 + .5 * p
        w, h = W / z, H / z
        out = old.resize((W, H), Image.BILINEAR,
                         box=((W - w) / 2, (H - h) / 2, (W + w) / 2, (H + h) / 2))
        out = Image.blend(out, new, p)
        out = Image.blend(out, Image.new("RGB", (W, H), "white"), .6 * math.sin(math.pi * p))
    else:                                  # push upwards
        y = int(H * p)
        out = Image.new("RGB", (W, H))
        out.paste(old, (0, -y))
        out.paste(new, (0, H - y))
        ImageDraw.Draw(out).rectangle([0, H - y - 8, W, H - y + 8], fill=GOLD)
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
    filters = ["[0:a]volume=0.10[a0]"]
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
        events.append((TMP / "whoosh.wav", clock, 0.45))
        clock += NUM_SECS                    # number first
        events.append((TMP / "whoosh.wav", clock, 0.45))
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
            img.paste("white", (0, 674, W, H))
            for x in range(-off, W, ticker.width):
                img.paste(ticker, (x, 674))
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
