import io, os, re, json, time, datetime as dt
from pathlib import Path
import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont, ImageOps

HOME = "https://www.setopati.com/"
PAGE = "ilovechitwan"
MAX_POSTS = 3
DRY_RUN = os.getenv("DRY_RUN", "false") == "true"
STATE = Path("posted.json")
UA = {"User-Agent": "Mozilla/5.0 (ilovechitwan news bot)"}
CHITWAN = ["चितवन", "भरतपुर", "नारायणगढ", "नारायणघाट", "रत्ननगर", "सौराहा", "खैरहनी",
           "कालिका नगरपालिका", "माडी नगरपालिका", "इच्छाकामना", "राप्ती नगरपालिका", "टाँडी"]
W, H = 1080, 1350
NAVY, RED, YELLOW = "#0b2c6b", "#d0111b", "#ffd400"

def get(url):
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    return r

def list_links():
    soup = BeautifulSoup(get(HOME).content, "html.parser")
    found = {}
    for a in soup.find_all("a", href=True):
        m = re.match(r"^https?://(?:www\.)?setopati\.com/[A-Za-z/-]+/(\d{5,})/?$", a["href"])
        if m:
            found[int(m.group(1))] = a["href"]
    if not found:
        raise SystemExit("No news links found: Setopati layout may have changed")
    newest = max(found)
    # skip old stories that are still linked on the home page
    return sorted(((i, u) for i, u in found.items() if i > newest - 150), reverse=True)

def read_article(url):
    soup = BeautifulSoup(get(url).content, "html.parser")
    def og(name):
        tag = soup.find("meta", property=f"og:{name}")
        return (tag.get("content") or "").strip() if tag else ""
    title = og("title").split("::")[0].strip()
    paras = [p.get_text(" ", strip=True) for p in soup.find_all("p")]
    lead = " ".join([p for p in paras if len(p) > 60][:2])
    summary = lead or og("description")
    text = f"{title} {summary} {lead}"
    return {"title": title, "summary": summary, "image": og("image"), "url": url,
            "chitwan": any(k in text for k in CHITWAN)}

def font(size, bold=True):
    name = "Bold" if bold else "Regular"
    path = os.getenv("FONT_DIR", "/usr/share/fonts/truetype/noto") + f"/NotoSansDevanagari-{name}.ttf"
    return ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.RAQM)

def wrap(d, text, f, width):
    lines, cur = [], ""
    for word in text.split():
        test = f"{cur} {word}".strip()
        if d.textlength(test, font=f) <= width or not cur:
            cur = test
        else:
            lines.append(cur); cur = word
    return lines + [cur] if cur else lines

def fit(d, text, size, width, max_lines, bold=True):
    while size > 26 and len(wrap(d, text, font(size, bold), width)) > max_lines:
        size -= 2
    f = font(size, bold)
    lines = wrap(d, text, f, width)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rsplit(" ", 1)[0] + "…"
    return f, lines, int(size * 1.4)

def nepali_date():
    import nepali_datetime
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=45))).date()
    n = nepali_datetime.date.from_datetime_date(today)
    months = "वैशाख जेठ असार साउन भदौ असोज कात्तिक मंसिर पुस माघ फागुन चैत".split()
    days = "सोमबार मंगलबार बुधबार बिहीबार शुक्रबार शनिबार आइतबार".split()
    num = lambda x: str(x).translate(str.maketrans("0123456789", "०१२३४५६७८९"))
    return f"{num(n.year)} {months[n.month-1]} {num(n.day)} गते, {days[today.weekday()]}"

def latin(size):
    path = os.getenv("LATIN_FONT", "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf")
    return ImageFont.truetype(path, size)

def icon(d, xy, code, size, fill, brand=False):
    import fontawesomefree
    name = "fa-brands-400.ttf" if brand else "fa-solid-900.ttf"
    path = Path(fontawesomefree.__file__).parent / "static/fontawesomefree/webfonts" / name
    d.text(xy, chr(code), font=ImageFont.truetype(str(path), size), fill=fill, anchor="mm")

def split_headline(title):
    """Return 4 parts: banner, navy line, red box, bottom line."""
    head, sep, rest = title.partition(":")
    if sep and len(head.split()) <= 6:
        banner, words = head.strip() + " :", rest.split()
    else:
        words = title.split()
        n = max(2, len(words) // 4)
        banner, words = " ".join(words[:n]), words[n:]
    parts, left = [banner], 3
    while left:
        n = -(-len(words) // left)
        parts.append(" ".join(words[:n])); words = words[n:]; left -= 1
    return parts

def one_line(d, text, size, width):
    while size > 28 and d.textlength(text, font=font(size)) > width:
        size -= 2
    return font(size)

def red_box_line(d, y, text, f):
    """White text, with amounts highlighted in yellow."""
    space = d.textlength(" ", font=f)
    words = text.split()
    x = (W - sum(d.textlength(w, font=f) for w in words) - space * (len(words) - 1)) / 2
    for w in words:
        amount = re.search(r"[०-९0-9]", w) or w.startswith(("खर्ब", "अर्ब", "करोड", "लाख"))
        d.text((x, y), w, font=f, fill=YELLOW if amount else "white", anchor="lm")
        x += d.textlength(w, font=f) + space

def background():
    bg = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(bg)
    for y in range(600, H):
        t = (y - 600) / (H - 600)
        d.line([(0, y), (W, y)], fill=(int(250 - 90 * t), int(252 - 70 * t), int(255 - 35 * t)))
    for base, color in ((1180, "#9db4d0"), (1250, "#4f6f8f")):
        pts = [(0, H)] + [(x, base - [0, 90, 30, 120, 50, 100, 20, 80, 0, 110][i])
                          for i, x in enumerate(range(0, W + 1, 120))] + [(W, H)]
        d.polygon(pts, fill=color)
    return bg

def make_card(item, photo, date_text, out):
    card = background()
    pic = ImageOps.fit(photo.convert("RGB"), (W, 700), centering=(0.5, 0.2))
    fade = Image.new("L", (W, 700), 255)
    fd = ImageDraw.Draw(fade)
    for i in range(80):
        fd.line([(0, 699 - i), (W, 699 - i)], fill=int(255 * i / 80))
    card.paste(pic, (0, 0), fade)
    d = ImageDraw.Draw(card)

    # date
    f = font(32)
    right = 24 + d.textlength(date_text, font=f) + 108
    d.rounded_rectangle([20, 24, right, 92], 8, fill=NAVY)
    d.rectangle([95, 87, right, 93], fill=RED)
    icon(d, (58, 57), 0xF073, 40, "white")
    d.text((96, 56), date_text, font=f, fill="white", anchor="lm")

    banner, line2, boxed, last = split_headline(item["title"])
    # slanted navy banner with yellow underline
    d.polygon([(120, 632), (1035, 632), (975, 772), (60, 772)], fill=NAVY, outline="white", width=5)
    d.rectangle([140, 773, 940, 781], fill=YELLOW)
    d.text((540, 702), banner, font=one_line(d, banner, 88, 820), fill="white", anchor="mm")
    d.text((540, 835), line2, font=one_line(d, line2, 68, 1020), fill=NAVY, anchor="mm",
           stroke_width=5, stroke_fill="white")
    # red box
    d.rounded_rectangle([25, 888, 1055, 1008], 18, fill=RED, outline="white", width=4)
    red_box_line(d, 947, boxed, one_line(d, boxed, 78, 970))
    # navy strip with side lines
    f = one_line(d, last, 54, 700)
    half = d.textlength(last, font=f) / 2 + 30
    d.rectangle([0, 1015, W, 1088], fill=NAVY)
    d.line([60, 1052, 540 - half, 1052], fill="white", width=4)
    d.line([540 + half, 1052, 1020, 1052], fill="white", width=4)
    d.text((540, 1050), last, font=f, fill="white", anchor="mm")
    # summary
    d.rounded_rectangle([25, 1096, 1055, 1248], 26, fill="white", outline=NAVY, width=4)
    f, lines, _ = fit(d, item["summary"], 28, 970, 4, bold=False)
    for i, line in enumerate(lines):
        d.text((540, 1172 + (i - (len(lines) - 1) / 2) * 33), line, font=f, fill="#111", anchor="mm")

    # footer
    d.ellipse([-300, 1252, 1380, 1520], fill=RED)
    d.ellipse([-300, 1260, 1380, 1528], fill=NAVY)
    icon(d, (80, 1307), 0xF09A, 62, "white", brand=True)
    d.text((125, 1307), PAGE, font=latin(37), fill="white", anchor="lm")
    d.line([512, 1275, 512, 1338], fill="white", width=3)
    icon(d, (600, 1307), 0xF4AD, 56, "white")
    d.rounded_rectangle([665, 1266, 995, 1344], 39, fill=YELLOW)
    d.text((830, 1289), "पूरा समाचार", font=font(29), fill=NAVY, anchor="mm")
    d.text((830, 1323), "कमेन्टमा", font=font(29), fill=NAVY, anchor="mm")
    for a, b in (((1010, 1285), (1038, 1265)), ((1016, 1307), (1050, 1307)), ((1010, 1329), (1038, 1346))):
        d.line([a, b], fill=RED, width=7)
    d.text((1060, 45), "स्रोत: सेतोपाटी", font=font(22), fill="white", anchor="rm",
           stroke_width=3, stroke_fill="black")
    card.save(out, quality=93)

def post(item, path):
    page, token = os.environ["FB_PAGE_ID"], os.environ["FB_PAGE_TOKEN"]
    api = "https://graph.facebook.com/v23.0"
    with open(path, "rb") as fh:
        r = requests.post(f"{api}/{page}/photos", files={"source": fh}, timeout=90,
                          data={"caption": item["title"] + "\n\nस्रोत: सेतोपाटी", "access_token": token})
    if not r.ok:
        raise RuntimeError(f"Facebook post failed: {r.text}")
    pid = r.json().get("post_id") or r.json()["id"]
    c = requests.post(f"{api}/{pid}/comments", timeout=30,
                      data={"message": "पूरा समाचार: " + item["url"], "access_token": token})
    if not c.ok:
        print("Comment failed:", c.text)

def main():
    done = json.loads(STATE.read_text()) if STATE.exists() else []
    items = []
    for news_id, url in list_links():
        if news_id in done:
            continue
        try:
            item = read_article(url)
            if item["title"] and item["image"]:
                items.append({**item, "id": news_id})
        except Exception as e:
            print("Skipped", url, e)
        time.sleep(1)
        if len(items) >= 30:
            break
    items.sort(key=lambda x: (not x["chitwan"], -x["id"]))  # Chitwan first
    os.makedirs("cards", exist_ok=True)
    count = 0
    for item in items:
        if count == MAX_POSTS:
            break
        try:
            photo = Image.open(io.BytesIO(get(item["image"]).content))
            out = f"cards/{item['id']}.jpg"
            make_card(item, photo, nepali_date(), out)
            if not DRY_RUN:
                post(item, out)
                done.append(item["id"])
                STATE.write_text(json.dumps(done[-1000:]))
            count += 1
            print("OK", item["chitwan"], item["title"])
        except Exception as e:
            print("Failed", item["url"], e)
    if items and not count:
        raise SystemExit("Nothing could be posted, check the log above")

if __name__ == "__main__":
    main()
