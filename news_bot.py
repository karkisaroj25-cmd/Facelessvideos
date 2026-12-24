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
    summary = og("description") or lead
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

def make_card(item, photo, date_text, out):
    card = Image.new("RGB", (W, H), "white")
    card.paste(ImageOps.fit(photo.convert("RGB"), (W, 650), centering=(0.5, 0.3)), (0, 0))
    d = ImageDraw.Draw(card)
    # date with calendar icon, top-left
    f = font(32)
    d.rectangle([24, 22, 24 + d.textlength(date_text, font=f) + 100, 90], fill=NAVY)
    d.rounded_rectangle([42, 37, 78, 73], 5, outline="white", width=3)
    d.line([42, 48, 78, 48], fill="white", width=3)
    for x in (50, 60, 70):
        for y in (56, 65):
            d.rectangle([x - 2, y - 2, x + 2, y + 2], fill="white")
    d.text((96, 55), date_text, font=f, fill="white", anchor="lm")
    d.rectangle([0, 650, W, 660], fill=YELLOW)
    # headline
    f, lines, lh = fit(d, item["title"], 70, 980, 3)
    bottom = 690 + lh * len(lines) + 30
    d.rounded_rectangle([25, 685, W - 25, bottom], 24, fill=NAVY)
    for i, line in enumerate(lines):
        d.text((W / 2, 700 + i * lh + lh / 2), line, font=f,
               fill=YELLOW if i == 0 else "white", anchor="mm")
    # summary
    room = 1215 - (bottom + 20)
    f, lines, lh = fit(d, item["summary"], 34, 960, max(2, (room - 30) // 48), bold=False)
    d.rounded_rectangle([25, bottom + 18, W - 25, 1215], 24, outline=NAVY, width=4)
    start = (bottom + 18 + 1215) / 2 - lh * len(lines) / 2
    for i, line in enumerate(lines):
        d.text((W / 2, start + i * lh + lh / 2), line, font=f, fill="#111", anchor="mm")
    d.text((W - 30, 1228), "स्रोत: सेतोपाटी", font=font(22, False), fill="#555", anchor="ra")
    # footer
    d.rectangle([0, 1262, W, H], fill=NAVY)
    d.rectangle([0, 1262, W, 1268], fill=RED)
    if Path("fb.png").exists():  # official Facebook icon, uploaded to the repo
        icon = Image.open("fb.png").convert("RGBA").resize((52, 52))
        card.paste(icon, (30, 1281), icon)
    d.text((96, 1307), PAGE, font=font(36), fill="white", anchor="lm")
    d.rounded_rectangle([600, 1278, 1055, 1337], 29, fill=YELLOW)
    d.rounded_rectangle([622, 1292, 660, 1319], 9, fill=NAVY)
    d.polygon([(630, 1317), (628, 1329), (642, 1318)], fill=NAVY)
    d.text((672, 1307), "पूरा समाचार कमेन्टमा", font=font(31), fill=NAVY, anchor="lm")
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
