import glob, os, subprocess, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps, features

W, H, FPS, SR = 1080, 1350, 30, 44100          # Reels ko lagi H = 1920
VOICE = os.getenv("VOICE", "ne-NP-SagarNeural")  # mahila: ne-NP-HemkalaNeural
ACCENT = (200, 16, 46)

fonts = glob.glob("/usr/share/fonts/**/NotoSansDevanagari-Bold.ttf", recursive=True)
fonts += glob.glob("/usr/share/fonts/**/FreeSerifBold.ttf", recursive=True)
assert fonts and features.check("raqm"), "Nepali font / raqm chaina"
FONT = ImageFont.truetype(fonts[0], 52)

lines = [l.strip() for l in open("script.txt", encoding="utf-8") if l.strip()]
lines = [l.split("|")[0].strip() for l in lines]
photos = sorted(p for p in glob.glob("*") if p.lower().endswith((".jpg", ".jpeg", ".png")))
assert lines, "script.txt khali chha"
media = []
for i in range(len(lines)):
    found = glob.glob(f"media/{i}.*")
    if found:
        media.append(found[0])
    elif photos:
        media.append(photos[i % len(photos)])
    else:
        media.append(media[-1] if media else None)
assert any(media), "Photo/video bhetiena: script.txt ko keyword milaunus wa photo upload garnus"
first = next(m for m in media if m)
media = [m or first for m in media]

def run(*cmd):
    subprocess.run(cmd, check=True)

def read_audio(path):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-f", "s16le",
                          "-ac", "1", "-ar", str(SR), "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.int16) / 32768

# 1. Voice: harek line ko lagi
voices = []
for i, line in enumerate(lines):
    out = f"voice{i}.mp3"
    run("edge-tts", "--voice", VOICE, "--text", line, "--write-media", out)
    voices.append(read_audio(out))
frames = [int((len(v) / SR + 0.7) * FPS) for v in voices]
total = sum(frames) / FPS

# 2. Voice + music + whoosh
mix = np.zeros(int(total * SR) + SR)
rng = np.random.default_rng(1)

def add(at, sound):
    a = int(at * SR)
    sound = sound[:len(mix) - a]
    mix[a:a + len(sound)] += sound

for k in range(int(total * 2)):
    t = np.arange(SR // 2) / SR
    note = [110, 87.3, 130.8, 98][(k // 4) % 4]
    add(k / 2, 0.06 * np.sin(2 * np.pi * note * t) * np.exp(-5 * t))
    add(k / 2 + 0.25, 0.025 * np.sin(2 * np.pi * note * 6 * t[:4000]) * np.exp(-25 * t[:4000]))

start = 0
for v, n in zip(voices, frames):
    t = np.linspace(0, 1, SR // 2)
    noise = np.convolve(rng.standard_normal(len(t)), np.ones(12) / 12, "same")
    add(start, 0.25 * noise * np.sin(np.pi * t) ** 3)
    add(start + 0.3, v)
    start += n / FPS

mix = (np.clip(mix[:int(total * SR)], -1, 1) * 32000).astype(np.int16)
with wave.open("audio.wav", "wb") as f:
    f.setnchannels(1)
    f.setsampwidth(2)
    f.setframerate(SR)
    f.writeframes(mix.tobytes())

# 3. Caption
def caption(text):
    layer = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(layer)
    rows = [""]
    for word in text.split():
        trial = (rows[-1] + " " + word).strip()
        if d.textlength(trial, font=FONT) > W - 160 and rows[-1]:
            rows.append(word)
        else:
            rows[-1] = trial
    top = H - 100 - 80 * len(rows)
    d.rounded_rectangle((40, top - 30, W - 40, H - 70), 30, fill=ACCENT + (230,))
    for j, row in enumerate(rows):
        d.text((W / 2, top + 80 * j), row, font=FONT, fill="white", anchor="ma")
    return layer

# 4. Video: camera zoom/pan + fade
video = subprocess.Popen(
    ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
     "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", "audio.wav",
     "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", "video.mp4"],
    stdin=subprocess.PIPE)

def photo_frames(path, n, zoom_in):
    photo = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    size = (int(W * 1.15), int(H * 1.15))
    base = ImageOps.fit(photo, size).filter(ImageFilter.GaussianBlur(40)).point(lambda c: int(c * 0.45))
    front = ImageOps.contain(photo, (W, H), Image.LANCZOS)  # photo nakatine
    base.paste(front, ((size[0] - front.width) // 2, (size[1] - front.height) // 2))
    for f in range(n):
        z = f / n if zoom_in else 1 - f / n
        cw, ch = int(base.width - z * W * 0.12), int(base.height - z * H * 0.12)
        x, y = (base.width - cw) // 2, (base.height - ch) // 2
        yield base.resize((W, H), Image.BILINEAR, box=(x, y, x + cw, y + ch))

def clip_frames(path, n):
    clip = subprocess.Popen(
        ["ffmpeg", "-loglevel", "error", "-stream_loop", "-1", "-i", path, "-vf",
         f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}",
         "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        stdout=subprocess.PIPE)
    for f in range(n):
        yield Image.frombytes("RGB", (W, H), clip.stdout.read(W * H * 3))
    clip.wait()

for i, (line, n) in enumerate(zip(lines, frames)):
    path = media[i]
    source = clip_frames(path, n) if path.endswith(".mp4") else photo_frames(path, n, i % 2 == 0)
    text = caption(line)
    for f, frame in enumerate(source):
        frame.paste(text, (0, 0), text)
        fade = min(1, (f + 1) / 8, (n - f) / 8)
        if fade < 1:
            frame = frame.point(lambda c: int(c * fade))
        video.stdin.write(frame.tobytes())

video.stdin.close()
assert video.wait() == 0
print("Tayar: video.mp4")
