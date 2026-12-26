"""Make a 10-story Nepali news video from Ujyaalo Online."""
import argparse, array, asyncio, io, json, math, random, re
import subprocess, sys, wave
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
W, H = 1080, 1350
OUT, TMP = Path("output"), Path("tmp")
SEEN = Path("seen.json")
VOICE = "ne-NP-HemkalaNeural"   # clear Nepali (female). Male: ne-NP-SagarNeural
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


FPS, RATE = 25, 44100
NUM_SECS, TRANS = 1.5, 0.7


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


def demo_news():
    return [{"url": f"demo{i}", "title": f"नमुना समाचार {i}: काठमाडौंमा आज महत्त्वपूर्ण बैठक बस्यो",
             "summary": "यो परीक्षणका लागि राखिएको समाचार हो।", "section": "राजनीति",
             "photo": Image.new("RGB", (900, 600), (40, 90, (i * 20) % 256))}
            for i in range(1, COUNT + 1)]


# ---------- drawing helpers ----------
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


def label(d, x, y, size, first_bg, first_fg, second_bg, second_fg):
    """Two-colour 'न्युज अपडेट' name plate."""
    f = font(size)
    a, b = int(f.getlength("न्युज")) + 36, int(f.getlength("अपडेट")) + 36
    h = int(size * 1.7)
    d.rectangle([x, y, x + a, y + h], fill=first_bg)
    d.text((x + a / 2, y + h / 2), "न्युज", font=f, fill=first_fg, anchor="mm")
    d.rectangle([x + a, y + int(h * .12), x + a + b, y + h + int(h * .12)], fill=second_bg)
    d.text((x + a + b / 2, y + h * .62), "अपडेट", font=f, fill=second_fg, anchor="mm")


# ---------- your template video ----------
SW, SH = 1280, 720                 # template size
TEMPLATE = "VID_20261226_121523.mp4"   # your green-screen video
TOP = 300                          # where the template sits in the tall video
MH = round(SH * W / SW)


def template_frames(start, secs):
    if not Path(TEMPLATE).exists():
        sys.exit("Upload your green-screen video: " + TEMPLATE)
    raw = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-ss", str(start), "-t", str(secs), "-i",
         TEMPLATE, "-vf", f"fps={FPS},scale={SW}:{SH}", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-"], check=True, capture_output=True).stdout
    size = SW * SH * 3
    return [Image.frombytes("RGB", (SW, SH), raw[i:i + size])
            for i in range(0, len(raw), size)]


def green_mask(img):
    r, g, b = img.split()
    return ImageChops.subtract(g, ImageChops.lighter(r, b)).point(
        lambda v: 255 if v > 60 else 0)


def plate(d, points, color, text, fg, size):
    d.polygon(points, fill=color)
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    d.text((sum(xs) / 4, sum(ys) / 4), text, font=font(size), fill=fg, anchor="mm")


def pillar(img, t):
    """Nepali scrolling text in place of the English one on the left pillar."""
    side = Image.new("RGB", (484, 78), "#3434e8")
    d = ImageDraw.Draw(side)
    for k in range(3):
        d.text((k * 300 - int(t * 70) % 300, 39), "न्युज अपडेट", font=font(44),
               fill="#ff7088", anchor="lm")
    img.paste(side.rotate(-90, expand=True), (24, 0))


def top_right(d):
    plate(d, [(829, 35), (1052, 35), (1052, 96), (829, 96)], "#6464f0", "न्युज", "white", 38)
    plate(d, [(1051, 39), (1204, 39), (1204, 97), (1051, 97)], "#ff3030", "अपडेट", "white", 34)


def nepali_labels(img):
    """Cover the English labels of the template with Nepali ones."""
    d = ImageDraw.Draw(img)
    plate(d, [(146, 54), (481, 83), (479, 160), (146, 165)], "#ffffff", "न्युज", "#a00008", 66)
    plate(d, [(478, 78), (663, 96), (662, 171), (478, 160)], "#1022c8", "अपडेट", "white", 48)
    top_right(d)
    plate(d, [(116, 581), (260, 581), (256, 634), (112, 634)], "#ffffff", "न्युज", "#c8000f", 32)
    plate(d, [(123, 634), (266, 634), (261, 676), (118, 676)], "#1e8bff", "अपडेट", "white", 28)


@lru_cache(maxsize=None)
def loop_frames():
    frames = template_frames(9.0, 2.4)          # calm part of the template
    out = []
    for img in frames:
        mask = green_mask(img)
        nepali_labels(img)
        out.append((img, mask))
    return out + out[-2:0:-1]                   # forward and back: no jump


@lru_cache(maxsize=None)
def transition_frames():
    frames = template_frames(3.5, TRANS)        # the template's own arrows
    for k, img in enumerate(frames):
        t = 3.5 + k / FPS
        pillar(img, t)
        d = ImageDraw.Draw(img)
        top_right(d)
        if t < 3.72 or t > 4.12:                # header is still here
            plate(d, [(146, 54), (481, 83), (479, 160), (146, 165)],
                  "#ffffff", "न्युज", "#a00008", 66)
            plate(d, [(478, 78), (663, 96), (662, 171), (478, 160)],
                  "#1022c8", "अपडेट", "white", 48)
        if 3.74 <= t <= 4.02:                   # text on the turning board
            plate(d, [(300, 290), (640, 290), (640, 430), (300, 430)],
                  "#5a5ae0", "न्युज अपडेट", "white", 48)
        plate(d, [(300, 590), (980, 590), (980, 678), (300, 678)],
              "#d90000", "न्युज अपडेट", "white", 52)
    return [(img, green_mask(img)) for img in frames]


@lru_cache(maxsize=None)
def surround():
    """Dark, blurred copy of the studio behind the template."""
    img = ImageOps.fit(loop_frames()[0][0], (W, H)).filter(ImageFilter.GaussianBlur(30))
    img = Image.blend(img, Image.new("RGB", (W, H), "#14040c"), .55)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 70, W, 230], fill="#c8000f")
    d.text((W / 2, 150), "न्युज अपडेट", font=font(100), fill="white", anchor="mm")
    d.rectangle([0, 230, W, 240], fill="#ffe600")
    return img


def studio_frame(t, photo):
    """Template frame with the photo behind the green screen."""
    frames = loop_frames()
    img, mask = frames[int(t * FPS) % len(frames)]
    behind = img.copy()
    behind.paste(photo, (690, 100))
    out = Image.composite(behind, img, mask)
    pillar(out, t)
    return out


def place(screen, caption, t):
    img = surround().copy()
    img.paste(screen.resize((W, MH), Image.BILINEAR), (0, TOP))
    d = ImageDraw.Draw(img)
    lines, f = wrap(caption, 66, 980, 3)
    for n, line in enumerate(lines):
        shown = ease((t - .3 - n * .15) / .45)
        if shown > 0:
            d.text((W / 2, 1060 + n * 84 + int(40 * (1 - shown))), line, font=f,
                   fill="white", anchor="mm", stroke_width=2, stroke_fill="black")
    d.text((W / 2, 1310), CHANNEL, font=font(34), fill="#ffe600", anchor="mm")
    return img


def prepare(item):
    photo, size = item["photo"], (590, 420)
    if 1.1 <= photo.width / photo.height <= 1.8:
        frame = ImageOps.fit(photo, size, Image.LANCZOS)
    else:                                       # show the whole photo
        frame = ImageOps.fit(photo, size).filter(ImageFilter.GaussianBlur(20))
        front = ImageOps.contain(photo, size, Image.LANCZOS)
        frame.paste(front, ((size[0] - front.width) // 2, (size[1] - front.height) // 2))
    return frame, item


def story_frame(parts, i, t, secs):
    photo, item = parts
    p = t / secs
    zoom = 1.02 + .12 * (p if i % 2 else 1 - p)
    w, h = photo.width / zoom, photo.height / zoom
    x, y = (photo.width - w) * (.3 + .4 * p), (photo.height - h) * .4
    screen = studio_frame(t, photo.resize(photo.size, Image.BICUBIC, box=(x, y, x + w, y + h)))
    d = ImageDraw.Draw(screen)                  # headline on the red screen
    lines, f = wrap(short_headline(item["title"], 60), 52, 400, 4)
    for n, line in enumerate(lines):
        shown = ease((t - .4 - n * .15) / .4)
        if shown > 0:
            d.text((474, 355 + (n - (len(lines) - 1) / 2) * 64 + int(30 * (1 - shown))),
                   line, font=f, fill="white", anchor="mm")
    tag = f"{digits(i)}  |  {item.get('section', 'समाचार')}"
    d.text((474, 222), tag, font=font(30), fill="#ffe600", anchor="mm")
    return place(screen, item["title"], t)


def big_card(big, small, t):
    card_img = Image.new("RGB", (590, 420), "#101a70")
    d = ImageDraw.Draw(card_img)
    text, f = fit_text(d, small, 60, 500)
    d.text((300, 210), text, font=f, fill="white", anchor="mm")
    screen = studio_frame(t, card_img)
    d = ImageDraw.Draw(screen)
    text, f = fit_text(d, big, 220 if len(big) < 4 else 80, 400)
    d.text((474, 355 + int(60 * (1 - ease(t / .45)))), text, font=f, fill="white", anchor="mm")
    return place(screen, "", t)


def lower_third(img, t, ticker, clock):
    """Scrolling news inside the template's bottom bar."""
    bar = Image.new("RGB", (750, 56), "#8c0007")
    off = int(clock * 140) % ticker.width
    for x in range(-off, bar.width, ticker.width):
        bar.paste(ticker, (x, 0))
    img.paste(bar, (228, TOP + 505))


def transition(old, new, p):
    frames = transition_frames()
    img, mask = frames[min(int(p * len(frames)), len(frames) - 1)]
    behind = new.crop((0, TOP, W, TOP + MH)).resize((SW, SH))
    screen = Image.composite(behind, img, mask)
    out = (old if p < .5 else new).copy()
    out.paste(screen.resize((W, MH), Image.BILINEAR), (0, TOP))
    return out


def ticker_image(news):
    text = "     ◆     ".join(f'{n["title"]}: {n["summary"]}' for n in news) + "     ◆     "
    f = font(34)
    img = Image.new("RGB", (int(f.getlength(text)) + 10, 56), "#8c0007")
    ImageDraw.Draw(img).text((0, 28), text, font=f, fill="white", anchor="lm")
    return img


def digits(n):
    s = str(n)
    if NEPALI_DIGITS:
        s = s.translate(str.maketrans("0123456789", "०१२३४५६७८९"))
    return s


def fit_text(d, text, size, width):
    while size > 22 and d.textlength(text, font=font(size)) > width:
        size -= 2
    while d.textlength(text, font=font(size)) > width and len(text) > 5:
        text = text[:-2] + "…"
    return text, font(size)


# ---------- presenter script ----------
LEAD = {"राजनीति": "राजनीतिक समाचार।", "दुर्घटना": "दुर्घटनासम्बन्धी समाचार।",
        "अन्तर्राष्ट्रिय": "अन्तर्राष्ट्रिय समाचार।", "खेलकुद": "अब खेलकुद समाचार।"}


def script(i, item, total):
    if i == 1:
        lead = "सुरुमा, "
    elif i == total:
        lead = "र अन्त्यमा, "
    else:
        lead = "अर्को, "
    lead += LEAD.get(item.get("section"), "समाचार।")
    return f'{lead} {item["title"].rstrip("।")}। {item["summary"]}'


# ---------- audio ----------
def run(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *map(str, args)], check=True)


async def speak(text, path):
    import edge_tts
    for attempt in range(3):                 # the voice service sometimes fails
        try:
            await edge_tts.Communicate(text, VOICE, rate="-4%").save(str(path))
            return
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(5)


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
    ticker = ticker_image(news)
    events, plan, clock = [], [], 0.0
    hello = f"नमस्कार! {CHANNEL}मा यहाँलाई स्वागत छ। प्रस्तुत छन् अहिलेका प्रमुख समाचार।"
    bye = f"आजका प्रमुख समाचार यति नै। {CHANNEL} हेर्नुभएकोमा धन्यवाद। नमस्कार!"

    def narrate(name, text, start):
        if demo:
            return 3.0
        path = TMP / f"{name}.mp3"
        asyncio.run(speak(text, path))
        events.append((path, start + TRANS, 1.3))
        return duration(path) + 1.0

    events.append((TMP / "whoosh.wav", clock, 0.45))
    intro_secs = narrate("intro", hello, clock)
    clock += intro_secs
    for i, item in enumerate(news, 1):
        events.append((TMP / "whoosh.wav", clock, 0.45))
        clock += NUM_SECS                    # number first
        events.append((TMP / "whoosh.wav", clock, 0.45))
        secs = narrate(f"voice{i}", script(i, item, len(news)), clock)
        clock += secs                        # then the news
        plan.append((i, item, secs))
    events.append((TMP / "whoosh.wav", clock, 0.45))
    outro_secs = narrate("outro", bye, clock)
    clock += outro_secs
    audio = mix_audio(events, music, clock)

    now = datetime.now(NPT)
    final = OUT / f"news-{now:%Y-%m-%d-%H%M}.mp4"
    video = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(audio),
         "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
         "-c:a", "copy", "-shortest", str(final)], stdin=subprocess.PIPE)
    frame_no = 0
    last = Image.new("RGB", (W, H), "black")

    def show(draw, secs, story=False):
        nonlocal frame_no, last
        previous = last
        for k in range(round(secs * FPS)):
            t = k / FPS
            img = draw(t)
            lower_third(img, t, ticker, frame_no / FPS)
            if t < TRANS:
                img = transition(previous, img, t / TRANS)
            last = img
            video.stdin.write(img.tobytes())
            frame_no += 1

    show(lambda t: big_card("न्युज अपडेट", "अहिलेका प्रमुख २० समाचार", t), intro_secs)
    for i, item, secs in plan:
        show(lambda t: big_card(digits(i), "समाचार", t), NUM_SECS)
        parts = prepare(item)
        show(lambda t: story_frame(parts, i, t, secs), secs, story=True)
    show(lambda t: big_card("धन्यवाद", CHANNEL, t), outro_secs)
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
