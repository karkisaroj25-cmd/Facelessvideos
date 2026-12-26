"""Make a 10-story Nepali news video from Ujyaalo Online."""
import argparse, array, io, json, math, random, re
import subprocess, sys, time, wave
from functools import lru_cache
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

import requests
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

SITE = "https://www.ujyaaloonline.com"
NPT = timezone(timedelta(hours=5, minutes=45))
HOURS = 2
CHANNEL = "समाचार अपडेट"   # your channel name
NAVY, RED = "#0b1a33", "#c8102e"
ACCIDENT = ["दुर्घटना", "घाइते", "आगलागी", "पहिरो", "बाढी", "ज्यान गयो", "मृत्यु"]
SECTIONS = [("/politics", 6, None), ("/social", 4, ACCIDENT),   # (page, stories, filter)
            ("/world", 6, None), ("/sport", 4, None)]
COUNT = 20
W, H = 1280, 720
OUT, TMP = Path("output"), Path("tmp")
SEEN = Path("seen.json")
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


def full_sentences(text, limit=350):
    text = " ".join(text.split())[:limit]
    end = max(text.rfind("।"), text.rfind("?"), text.rfind("!"))
    return text[:end + 1] if end > 40 else text.rstrip(" .…") + "।"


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
            "summary": full_sentences(meta("og:description")), "photo": photo,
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
        items = [load(u) for u in page_links(path)[:30]]
        items = [i for i in items if i and i not in chosen]
        if words:
            items = [i for i in items
                     if any(w in i["title"] + i["summary"] for w in words)]
        best = sorted(items, key=rank)[:quota]
        for item in best:
            item["section"] = LABELS[path]
        chosen += best

    if len(chosen) < COUNT:        # fill up with other top stories
        extra = [load(u) for u in (page_links("/latest-news") + home)[:60]]
        for i in sorted([x for x in extra if x], key=rank):
            if i not in chosen and len(chosen) < COUNT:
                chosen.append(i)
    if not chosen:
        sys.exit("No stories found. The site may be blocking GitHub.")
    return chosen[:COUNT]




def demo_news():
    return [{"url": f"demo{i}", "title": f"नमुना समाचार {i}: काठमाडौंमा आज महत्त्वपूर्ण बैठक बस्यो",
             "summary": "यो परीक्षणका लागि राखिएको समाचार हो।", "section": "राजनीति",
             "photo": Image.new("RGB", (900, 600), (40, 90, (i * 20) % 256))}
            for i in range(1, COUNT + 1)]


def short_headline(title, limit=40):
    title = " ".join(title.split())
    if len(title) <= limit:
        return title
    out = ""
    for word in title.split():
        if len(out) + len(word) + 1 > limit:
            break
        out = (out + " " + word).strip()
    return out + "…"


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def wrap(text, size, width, lines):
    """Split into lines, shrinking the text until it fits."""
    while True:
        f, out = font(size), [""]
        for word in text.split():
            trial = (out[-1] + " " + word).strip()
            if f.getlength(trial) <= width or not out[-1]:
                out[-1] = trial
            else:
                out.append(word)
        fits = len(out) <= lines and all(f.getlength(x) <= width for x in out)
        if fits or size <= 34:
            if len(out) > lines:
                out = out[:lines]
                out[-1] += "…"
            return out, f
        size -= 3


# ---------- video layout (your template, 1280x720 YouTube landscape) ----------
TEMPLATE = "VID_20261226_121523.mp4"   # your green-screen video
FPS, RATE = 25, 44100
TRANS = 1.2                            # transition with the news number
SPEED = 1.15                           # reading speed of the voice
BOX_W, BOX_H = 390, 236                # headline must stay inside this box


def en_font(size):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return font(size)


def template_frames(start, secs):
    if not Path(TEMPLATE).exists():
        sys.exit("Upload your green-screen video: " + TEMPLATE)
    raw = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-ss", str(start), "-t", str(secs), "-i",
         TEMPLATE, "-vf", f"fps={FPS},scale={W}:{H}", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-"], check=True, capture_output=True).stdout
    size = W * H * 3
    return [Image.frombytes("RGB", (W, H), raw[i:i + size])
            for i in range(0, len(raw), size)]


def green_mask(img):
    r, g, b = img.split()
    return ImageChops.subtract(g, ImageChops.lighter(r, b)).point(
        lambda v: 255 if v > 60 else 0)


def plate(d, points, color, text, fg, size):
    d.polygon(points, fill=color)
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    d.text((sum(xs) / 4, sum(ys) / 4), text, font=en_font(size), fill=fg, anchor="mm")


def header(d):
    plate(d, [(146, 54), (481, 83), (479, 160), (146, 165)], "#ffffff", "NEWS", "#a00008", 62)
    plate(d, [(478, 78), (663, 96), (662, 171), (478, 160)], "#1022c8", "UPDATE", "white", 34)


def top_right(d):
    plate(d, [(829, 35), (1052, 35), (1052, 96), (829, 96)], "#6464f0", "NEWS", "white", 34)
    plate(d, [(1051, 39), (1204, 39), (1204, 97), (1051, 97)], "#ff3030", "UPDATE", "white", 25)


def bottom_label(d):
    plate(d, [(116, 581), (260, 581), (256, 634), (112, 634)], "#ffffff", "NEWS", "#c8000f", 28)
    plate(d, [(123, 634), (266, 634), (261, 676), (118, 676)], "#1e8bff", "UPDATE", "white", 23)


def pillar(img, t):
    side = Image.new("RGB", (484, 78), "#3434e8")
    d = ImageDraw.Draw(side)
    for k in range(3):
        d.text((k * 340 - int(t * 70) % 340, 39), "NEWS UPDATE", font=en_font(34),
               fill="#ff7088", anchor="lm")
    img.paste(side.rotate(-90, expand=True), (24, 0))


@lru_cache(maxsize=None)
def loop_frames():
    out = []
    for img in template_frames(9.0, 2.4):       # calm part of the template
        mask = green_mask(img)
        d = ImageDraw.Draw(img)
        header(d)
        top_right(d)
        bottom_label(d)
        out.append((img, mask))
    return out + out[-2:0:-1]                   # forward and back: no jump


@lru_cache(maxsize=None)
def transition_frames():
    out = []
    for k, img in enumerate(template_frames(3.5, 0.7)):
        t = 3.5 + k / FPS
        pillar(img, t)
        d = ImageDraw.Draw(img)
        top_right(d)
        if t < 3.72 or t > 4.12:
            header(d)
        if 3.74 <= t <= 4.02:                   # text on the turning board
            plate(d, [(320, 295), (620, 295), (620, 425), (320, 425)],
                  "#5a5ae0", "NEWS UPDATE", "white", 36)
        plate(d, [(300, 590), (980, 590), (980, 678), (300, 678)],
              "#d90000", "NEWS UPDATE", "white", 48)
        out.append((img, green_mask(img)))
    return out


def screen_photo(item):
    photo, size = item["photo"], (590, 420)
    if 1.1 <= photo.width / photo.height <= 1.8:
        return ImageOps.fit(photo, size, Image.LANCZOS)
    frame = ImageOps.fit(photo, size).filter(ImageFilter.GaussianBlur(20))
    front = ImageOps.contain(photo, size, Image.LANCZOS)
    frame.paste(front, ((size[0] - front.width) // 2, (size[1] - front.height) // 2))
    return frame


def behind_green(img, mask, photo):
    behind = img.copy()
    behind.paste(photo, (690, 100))
    return Image.composite(behind, img, mask)


def boxed_headline(text):
    """Largest size at which the whole headline fits inside the red box."""
    text = short_headline(text, 45)
    for size in range(56, 23, -2):
        lines, f = wrap(text, size, BOX_W, 4)
        step = int(f.size * 1.3)
        if len(lines) * step <= BOX_H:
            break
    return lines, f, step


def story_frame(photo, item, i, t, secs, ticker):
    p = t / secs
    zoom = 1.02 + .12 * (p if i % 2 else 1 - p)
    w, h = photo.width / zoom, photo.height / zoom
    x, y = (photo.width - w) * (.3 + .4 * p), (photo.height - h) * .4
    moved = photo.resize(photo.size, Image.BICUBIC, box=(x, y, x + w, y + h))
    frames = loop_frames()
    img = behind_green(*frames[int(t * FPS) % len(frames)], moved)
    pillar(img, t)
    d = ImageDraw.Draw(img)
    d.text((474, 225), item.get("section", "समाचार"), font=font(30),
           fill="#ffe600", anchor="mm")
    lines, f, step = boxed_headline(item["title"])
    for n, line in enumerate(lines):
        shown = ease((t - .15 - n * .12) / .35)
        if shown > 0:
            d.text((474, 370 + (n - (len(lines) - 1) / 2) * step + int(24 * (1 - shown))),
                   line, font=f, fill="white", anchor="mm")
    bar = Image.new("RGB", (874, 56), "#8c0007")             # scrolling news
    off = int(t * 140) % ticker.width
    for bx in range(-off, bar.width, ticker.width):
        bar.paste(ticker, (bx, 0))
    img.paste(bar, (276, 603))
    return img


def number_transition(photo, i, k, total):
    """The template's arrow transition with the news number on top."""
    frames = transition_frames()
    img = behind_green(*frames[k * len(frames) // total], photo)
    d = ImageDraw.Draw(img)
    pop = ease(k / FPS / .35)
    r = int(180 * pop)
    if r > 20:
        d.ellipse([470 - r, 360 - r, 470 + r, 360 + r], fill="#d90000",
                  outline="#ffe600", width=12)
        d.text((470, 360), str(i), font=en_font(int(190 * pop)), fill="white", anchor="mm")
    return img


def ticker_image(item):
    text = f'{item["title"]}: {item["summary"]}     ◆     '
    f = font(34)
    img = Image.new("RGB", (int(f.getlength(text)) + 10, 56), "#8c0007")
    ImageDraw.Draw(img).text((0, 28), text, font=f, fill="white", anchor="lm")
    return img


# ---------- sound ----------
def run(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *map(str, args)], check=True)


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


# ---------- voice (Google Nepali) ----------
def speak(text, path):
    from gtts import gTTS
    raw = TMP / "raw.mp3"
    for attempt in range(3):
        try:
            gTTS(text, lang="ne").save(str(raw))
            break
        except Exception:
            if attempt == 2:
                raise
            time.sleep(10)
    run("-i", raw, "-af", f"atempo={SPEED}", path)


# ---------- video ----------
def build(news, demo):
    music = make_sounds()
    events, plan, clock = [], [], 0.0
    for i, item in enumerate(news, 1):
        events.append((TMP / "whoosh.wav", clock, 0.45))
        clock += TRANS
        secs = 3.0
        if not demo:
            mp3 = TMP / f"voice{i}.mp3"
            speak(f'{item["title"].rstrip("।")}। {item["summary"]}', mp3)
            secs = duration(mp3) + 0.5
            events.append((mp3, clock + 0.1, 1.4))
        clock += secs
        plan.append((i, item, secs))
    audio = mix_audio(events, music, clock)

    now = datetime.now(NPT)
    final = OUT / f"news-{now:%Y-%m-%d-%H%M}.mp4"
    video = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(audio),
         "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
         "-c:a", "copy", "-shortest", str(final)], stdin=subprocess.PIPE)
    for i, item, secs in plan:
        photo, ticker = screen_photo(item), ticker_image(item)
        total = round(TRANS * FPS)
        for k in range(total):
            video.stdin.write(number_transition(photo, i, k, total).tobytes())
        for k in range(round(secs * FPS)):
            video.stdin.write(story_frame(photo, item, i, k / FPS, secs, ticker).tobytes())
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
