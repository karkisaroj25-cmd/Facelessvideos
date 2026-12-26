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
SECTIONS = [("/politics", 3, None), ("/social", 2, ACCIDENT),   # (page, stories, filter)
            ("/world", 3, None), ("/sport", 2, None)]
COUNT = 10
W, H = 1080, 1350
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


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


# ---------- design (based on your reference, 1080x1350) ----------
FPS, RATE = 25, 44100
TRANS = 1.0                      # slide change time
SPEED = 1.15                     # reading speed


def en_font(size, slant=False):
    name = "BoldOblique" if slant else "Bold"
    for p in (f"/usr/share/fonts/truetype/dejavu/DejaVuSans-{name}.ttf",
              "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return font(size)


def bezier(p0, c, p1, n=60):
    return [tuple((1 - t) ** 2 * p0[k] + 2 * (1 - t) * t * c[k] + t * t * p1[k]
                  for k in range(2)) for t in (i / n for i in range(n + 1))]


@lru_cache(maxsize=None)
def curves():
    """The red, grey and white wave at the bottom (drawn once, smooth edges)."""
    img = Image.new("RGBA", (W * 2, H * 2))
    d = ImageDraw.Draw(img)

    def fill(points, color):
        d.polygon([(x * 2, (y - 400) * 2) for x, y in points], fill=color)

    bottom = [(W, H + 400), (0, H + 400)]
    top = bezier((0, 1312), (430, 1640), (W, 1198))
    fill(top + bottom, "#e4e4e4")
    fill(top + bezier((W, 1262), (470, 1665), (0, 1330)), "#c6c6c6")
    fill(bezier((0, 1312), (170, 1430), (370, 1448)) +
         bezier((370, 1448), (560, 1500), (760, 1500)) +
         bezier((760, 1500), (930, 1470), (W, 1385)) + bottom, "#9c0000")
    fill(bezier((0, 1400), (420, 1610), (W, 1420)) + bottom, "#7a0000")
    for k in range(9):                               # thin contour lines
        y = 1500 + k * 50
        line = (bezier((0, y), (90, y - 110), (170, y + 40)) +
                bezier((170, y + 40), (250, y + 190), (420, y + 260)))
        d.line([(x * 2, (yy - 400) * 2) for x, yy in line], fill="#8c1414", width=3)
    return img.resize((W, H), Image.LANCZOS)


@lru_cache(maxsize=None)
def shade():
    ramp = Image.new("L", (1, H))
    for y in range(H):
        ramp.putpixel((0, y), int(238 * min(max((y - 300) / 540, 0), 1)))
    return ramp.resize((W, H))


def gradient_shape(points, size):
    """Orange-to-pink shape like the reference."""
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).polygon(points, fill=255)
    ramp = Image.linear_gradient("L").rotate(90).resize(size)
    color = Image.composite(Image.new("RGB", size, "#ff0f4f"),
                            Image.new("RGB", size, "#ff5a2a"), ramp)
    out = color.convert("RGBA")
    out.putalpha(mask)
    return out


@lru_cache(maxsize=None)
def kicker():
    img = Image.new("RGBA", (610, 150))
    red = gradient_shape([(15, 24), (185, 24), (222, 72), (185, 121), (0, 121)], (230, 150))
    img.alpha_composite(red, (0, 0))
    d = ImageDraw.Draw(img)
    d.polygon([(195, 24), (392 + 135, 24), (512, 121), (195, 121), (232, 72)], fill="white")
    d.text((100, 72), "THIS", font=en_font(52, True), fill="white", anchor="mm")
    d.text((372, 72), "JUST IN", font=en_font(52, True), fill="#111111", anchor="mm")
    bar = gradient_shape([(16, 0), (45, 0), (29, 98), (0, 98)], (46, 100))
    img.alpha_composite(bar, (535, 0))
    d.polygon([(572, 47), (599, 47), (583, 143), (556, 143)], fill="white")
    return img


def wrap_words(text, f, width, limit):
    lines = [[]]
    for word in text.split():
        if lines[-1] and f.getlength(" ".join(lines[-1] + [word])) > width:
            lines.append([])
        lines[-1].append(word)
    if len(lines) > limit:
        lines = lines[:limit]
        lines[-1][-1] += "…"
    return lines


def word_sprites(lines, f, x, y, step, center=None):
    """Each word as its own small picture, so words can appear one by one."""
    sprites = []
    for n, words in enumerate(lines):
        line = " ".join(words)
        left = x if center is None else center - f.getlength(line) / 2
        for k, word in enumerate(words):
            px = left + f.getlength(" ".join(words[:k]) + (" " if k else ""))
            sprite = Image.new("RGBA", (int(f.getlength(word)) + 20, int(f.size * 1.9)))
            ImageDraw.Draw(sprite).text((10, int(f.size * 1.35)), word, font=f,
                                        fill="white", anchor="ls")
            sprites.append((sprite, int(px) - 10, int(y + n * step - f.size * 1.35)))
    return sprites


def fade_paste(img, sprite, xy, alpha):
    if alpha <= 0:
        return
    mask = sprite.getchannel("A")
    if alpha < 1:
        mask = mask.point(lambda v: int(v * alpha))
    img.paste(sprite, xy, mask)


def reveal(img, sprites, t, start, span):
    """Words appear from the LAST to the first, like your reference."""
    gap = span / max(len(sprites), 1)
    for k, (sprite, x, y) in enumerate(reversed(sprites)):
        a = ease((t - start - k * gap) / .25)
        fade_paste(img, sprite, (x - int(40 * (1 - a)), y), a)


def prepare(item):
    photo = ImageOps.fit(item["photo"], (W, 1100), Image.LANCZOS)
    for size in (68, 62, 56, 50):
        f = font(size)
        lines = wrap_words(item["title"], f, 860, 99)
        if len(lines) <= 4:
            break
    lines = wrap_words(item["title"], f, 860, 4)
    step = int(f.size * 1.3)
    last = 790                                        # baseline of the last line
    first = last - (len(lines) - 1) * step
    head = word_sprites(lines, f, 50, first, step)
    body_font = font(32)
    body = word_sprites(wrap_words(item["summary"], body_font, 880, 3),
                        body_font, 0, 1160, 46, center=W / 2)
    return photo, head, body, first - f.size - 170


def slide(parts, t, secs):
    photo, head, body, kicker_y = parts
    zoom = 1 + .09 * t / secs                          # slow photo zoom
    w, h = W / zoom, 1100 / zoom
    x, y = (W - w) / 2, (1100 - h) * .4
    img = Image.new("RGB", (W, H), "#7a0000")
    img.paste(photo.resize(photo.size, Image.BICUBIC, box=(x, y, x + w, y + h)), (0, 0))
    img.paste("#050505", (0, 0, W, H), shade())
    img.paste(curves(), (0, 0), curves())
    if t < .35:                                        # fade in from white
        img = Image.blend(Image.new("RGB", (W, H), "white"), img, .1 + .9 * t / .35)
    leaving = 1 - ease((t - (secs - .9)) / .4)         # tags leave at the end

    a = ease((t - .35) / .35)
    fade_paste(img, kicker(), (40 - int(500 * (1 - a)), int(kicker_y)), min(a, leaving))

    reveal(img, head, t, .6, .7)
    d = ImageDraw.Draw(img)
    if t > 1.0:
        d.text((52, 865), f"– {datetime.now(NPT):%d %B, %Y}".upper(),
               font=en_font(32), fill="#eeeeee", anchor="ls")
    reveal(img, body, t, 1.0, 1.1)
    rise = int(110 * (1 - ease((t - .9) / .4)))
    for cx in (451, 510, 569, 628):
        d.ellipse([cx - 14, 1298 + rise, cx + 14, 1326 + rise], outline="white", width=7)
    return img


def change(old, new, p, number):
    """Curved red sheet rises, shows the number, then opens the next slide."""
    p = min(max(p, 0), 1)
    cover = p < .5
    q = p * 2 if cover else (p - .5) * 2
    q = q * q * (3 - 2 * q)
    img = (old if cover else new).copy()
    d = ImageDraw.Draw(img)
    edge = int(1730 - 1930 * q)
    if cover:
        for off, color in ((-90, "#e4e4e4"), (-45, "#c6c6c6"), (0, "#9c0000")):
            d.polygon(bezier((0, edge + off), (540, edge + off + 260),
                             (W, edge + off - 120)) + [(W, H), (0, H)], fill=color)
        middle = max(H // 2, edge + 500)
    else:
        for off, color in ((90, "#e4e4e4"), (45, "#c6c6c6"), (0, "#9c0000")):
            d.polygon([(0, 0), (W, 0)] + bezier((W, edge + off - 120), (540, edge + off + 260),
                                                (0, edge + off)), fill=color)
        middle = min(H // 2, edge - 350)
    d.ellipse([370, middle - 170, 710, middle + 170], outline="white", width=14)
    d.text((540, middle), str(number), font=en_font(170), fill="white", anchor="mm")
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
        secs = 7.0
        if i > 1:
            events.append((TMP / "whoosh.wav", clock, 0.6))
            clock += TRANS
        if not demo:
            mp3 = TMP / f"voice{i}.mp3"
            speak(f'{item["title"].rstrip("।")}। {item["summary"]}', mp3)
            secs = max(duration(mp3) + 1.4, 5.0)
            events.append((mp3, clock + .5, 1.4))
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
    last = None
    for i, item, secs in plan:
        parts = prepare(item)
        if last is not None:
            first = slide(parts, 0, secs)
            for k in range(round(TRANS * FPS)):
                video.stdin.write(change(last, first, k / FPS / TRANS, i).tobytes())
        for k in range(round(secs * FPS)):
            last = slide(parts, k / FPS, secs)
            video.stdin.write(last.tobytes())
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
