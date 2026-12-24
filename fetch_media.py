import json, os, re, urllib.parse, urllib.request

UA = {"User-Agent": "FacelessVideos/1.0 (GitHub Actions personal project)"}
os.makedirs("media", exist_ok=True)

def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        return r.read()

def api(base, **params):
    return json.loads(get(base + "?" + urllib.parse.urlencode(params)))

def commons_photo(word):
    data = api("https://commons.wikimedia.org/w/api.php", action="query", format="json",
               generator="search", gsrsearch=f"filetype:bitmap {word}", gsrnamespace=6,
               gsrlimit=15, prop="imageinfo", iiprop="url|extmetadata", iiurlwidth=1600)
    pages = data.get("query", {}).get("pages", {}).values()
    for page in sorted(pages, key=lambda p: p["index"]):
        info = page["imageinfo"][0]
        meta = info.get("extmetadata", {})
        lic = meta.get("LicenseShortName", {}).get("value", "")
        if lic.lower().startswith(("public domain", "cc0", "cc by")):
            author = re.sub("<[^>]+>", "", meta.get("Artist", {}).get("value", "unknown")).strip()
            return info["thumburl"], f"{page['title']} | {author} | {lic} | {info['descriptionurl']}"

def pixabay_video(word):
    key = os.getenv("PIXABAY_KEY")
    if not key:
        print("PIXABAY_KEY secret chaina")
        return None
    hits = api("https://pixabay.com/api/videos/", key=key, q=word, safesearch="true")["hits"]
    if hits:
        hit = hits[0]
        return hit["videos"]["medium"]["url"], f"Pixabay video | {hit['user']} | {hit['pageURL']}"

lines = [l.strip() for l in open("script.txt", encoding="utf-8") if l.strip()]
credits = []
for i, line in enumerate(lines):
    match = re.search(r"\|\s*(photo|video)\s*:\s*(.+)$", line)
    if not match:
        continue
    kind, word = match.group(1), match.group(2).strip()
    try:
        found = commons_photo(word) if kind == "photo" else pixabay_video(word)
        if not found:
            print("Bhetiena:", word)
            continue
        url, credit = found
        ext = "mp4" if kind == "video" else "jpg"
        data = get(url)
        with open(f"media/{i}.{ext}", "wb") as f:
            f.write(data)
        credits.append(f"Scene {i + 1}: {credit}")
    except Exception as error:
        print("Download bhaena:", word, type(error).__name__)

with open("credits.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(credits) + "\n")
