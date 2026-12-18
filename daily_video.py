# =====================================================================
#  The Thoughtful Unknown - Daily Video Robot
#  Makes one video and uploads it to YouTube. You do not need to edit this file.
# =====================================================================
import os, sys, json, random, re, time, datetime, asyncio, wave, shutil, subprocess, math
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

W, H, FPS = 1280, 720, 24
MAX_SHOT = 8.0   # no picture stays on screen longer than this many seconds
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

CHANNEL_INFO = """
Channel name: The Thoughtful Unknown
About: A journey into the questions, ideas and mysteries that make us think. Science, forgotten
chapters of history, human psychology, philosophy, mysteries of the world, space and the universe,
mind and consciousness. AI-assisted cinematic storytelling, captivating visuals and thoughtful narration.
Tagline: Explore the unknown. Some stories explain the world, others change the way we see it.
Style: calm, curious, reflective, cinematic short documentary. Speaks to the viewer like a wise,
friendly storyteller. Not clickbait-shouty. Leaves the viewer with something to think about.
"""

CATEGORIES = [
    "a fascinating science idea explained simply",
    "a forgotten or surprising chapter of history",
    "a human psychology idea or experiment",
    "a deep philosophy question",
    "an unexplained mystery of the world",
    "space and the universe",
    "the mind and consciousness",
]


def log(msg):
    line = "[%s] %s" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    try:
        with open("log.txt", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


# ---------------------------------------------------------------- settings
def load_keys():
    keys = {}
    p = os.path.join(HERE, "keys.txt")
    if os.path.exists(p):
        with open(p, encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                keys[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("GEMINI_API_KEY", "PIXABAY_API_KEY", "PEXELS_API_KEY", "VOICE", "GEMINI_MODEL"):
        if os.environ.get(k):
            keys[k] = os.environ[k].strip()
    if not keys.get("GEMINI_API_KEY") or "PASTE" in keys["GEMINI_API_KEY"]:
        raise SystemExit("Missing GEMINI_API_KEY. Add it in GitHub: Settings > Secrets and variables > Actions.")
    if not (keys.get("PIXABAY_API_KEY") or keys.get("PEXELS_API_KEY")):
        raise SystemExit("Missing PIXABAY_API_KEY. Add it in GitHub: Settings > Secrets and variables > Actions.")
    return keys


def load_history():
    try:
        with open("history.json", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_history(h):
    with open("history.json", "w", encoding="utf-8") as f:
        json.dump(h, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------- step 1+2: topic and script
def wiki_trending():
    """Free list of what people are reading on Wikipedia. Used only as inspiration."""
    try:
        d = datetime.date.today() - datetime.timedelta(days=2)
        url = "https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/all-access/%s" % d.strftime("%Y/%m/%d")
        r = requests.get(url, headers={"User-Agent": "ThoughtfulUnknownBot/1.0 (personal project)"}, timeout=30)
        arts = r.json()["items"][0]["articles"]
        bad = ("Main_Page", "Special:", "Wikipedia:", "Portal:", "Help:", "File:", "Category:", "-")
        return [a["article"].replace("_", " ") for a in arts if not a["article"].startswith(bad)][:30]
    except Exception as e:
        log("Trending list not available today (%s). Continuing without it." % e)
        return []


def parse_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    return json.loads(text)


def find_models(keys):
    """Asks Google which AI models work right now, newest 'flash' models first."""
    found = []
    try:
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models",
                         params={"key": keys["GEMINI_API_KEY"], "pageSize": 200}, timeout=60)
        if r.status_code == 200:
            for m in r.json().get("models", []):
                name = m.get("name", "").replace("models/", "")
                if "generateContent" not in m.get("supportedGenerationMethods", []):
                    continue
                low = name.lower()
                if "flash" not in low or any(x in low for x in ("image", "tts", "live", "audio", "embed", "exp", "robotics", "computer", "thinking")):
                    continue
                ver = re.search(r"gemini-(\d+(?:\.\d+)?)", low)
                v = float(ver.group(1)) if ver else 0.0
                found.append((-v, "lite" in low, "latest" in low, name))
    except Exception as e:
        log("Could not list AI models (%s)." % e)
    found.sort()
    return [x[3] for x in found]


def gemini_json(prompt, keys):
    models = [keys.get("GEMINI_MODEL")] + find_models(keys) + ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-flash-latest", "gemini-flash-lite-latest"]
    tried, last = [], ""
    for m in models:
        if not m or m in tried:
            continue
        if len(tried) >= 6:
            break
        tried.append(m)
        url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % m
        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.9},
        }
        for attempt in range(2):
            try:
                r = requests.post(url, params={"key": keys["GEMINI_API_KEY"]}, json=body, timeout=240)
            except requests.RequestException as e:
                last = str(e)
                break
            if r.status_code == 200:
                try:
                    out = parse_json(r.json()["candidates"][0]["content"]["parts"][0]["text"])
                    log("AI writer used: %s" % m)
                    return out
                except Exception as e:
                    last = "bad answer format: %s" % e
                    break
            last = "%s %s" % (r.status_code, r.text[:200])
            if r.status_code in (429, 500, 503):
                time.sleep(20 * (attempt + 1))
                continue
            break
        log("Model %s did not work (%s). Trying the next one." % (m, str(last)[:150]))
    raise RuntimeError("The AI writer could not answer: %s" % last)


def write_script(keys, history):
    trending = wiki_trending()
    past = [h.get("title", "") for h in history[-60:]]
    category = CATEGORIES[datetime.date.today().toordinal() % len(CATEGORIES)]
    prompt = """You are the head writer of a YouTube channel. Channel details:
%s

TODAY'S TASK: Choose ONE topic and write a complete video script.
- Today's category: %s
- Optional inspiration (what people are reading right now, use only if one fits the category and is
  appropriate; otherwise ignore): %s
- Do NOT repeat or closely copy any of these past videos: %s

Rules:
- Topic must be genuinely interesting, have strong curiosity pull, and be timeless or currently relevant.
- Only use well-established facts. Never invent statistics, quotes or names. If something is a theory
  or uncertain, say so honestly in the narration.
- No politics, no tragedy for shock value, no medical or financial advice, nothing graphic.
- Video length: about 3 minutes of narration = 12 scenes, each scene 2-3 sentences (35-45 words).
- Scene 1 must be a strong hook that makes people curious. Last scene ends with one thoughtful question
  for the viewer and a short line inviting them to subscribe to The Thoughtful Unknown.
- Narration is plain spoken English only: no stage directions, no emojis, no hashtags, no scene numbers.
- For each scene give "visual_queries": a list of 3 different searches, each 2-3 simple English words,
  for a free stock-video site (concrete, filmable things such as "ancient ruins", "night sky stars",
  "brain scan", "foggy forest"). The pictures change every few seconds, so the 3 searches should show
  3 different things that fit what is being said. Avoid names of people and brands.

Return ONLY JSON in exactly this shape:
{
  "title": "catchy but honest title, max 70 characters",
  "description": "2-3 sentence YouTube description",
  "hashtags": ["#ThoughtfulUnknown", "#...", "#...", "#..."],
  "tags": ["keyword one", "keyword two", "..."],
  "scenes": [ {"narration": "...", "visual_queries": ["...", "...", "..."]} ]
}
""" % (CHANNEL_INFO, category, ", ".join(trending) if trending else "(none available)", "; ".join(past) if past else "(none yet)")

    for attempt in range(3):
        data = gemini_json(prompt, keys)
        try:
            scenes = [s for s in data["scenes"] if str(s.get("narration", "")).strip()]
            if len(scenes) >= 6 and data.get("title"):
                data["scenes"] = scenes
                return data
        except Exception:
            pass
        log("Script looked incomplete. Asking again.")
    raise RuntimeError("Could not get a good script.")


# ---------------------------------------------------------------- step 3: voice, footage, music
async def _tts(text, voice, rate, path):
    import edge_tts
    await edge_tts.Communicate(text, voice, rate=rate).save(path)


def make_voice(text, path, keys):
    voice = keys.get("VOICE") or "en-US-AndrewNeural"
    err = None
    for attempt in range(4):
        try:
            asyncio.run(_tts(text, voice, "-4%", path))
            if os.path.exists(path) and os.path.getsize(path) > 1000:
                return
        except Exception as e:
            err = e
            time.sleep(4)
    raise RuntimeError("Voiceover failed: %s" % err)


def download(url, dest):
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(1024 * 256):
                f.write(chunk)


def pexels_clip(query, key, used, dest):
    words = query.split()
    queries = [query, " ".join(words[:2]), words[-1] if words else "nature", "cinematic nature", "night sky"]
    done = set()
    for q in queries:
        if not q or q in done:
            continue
        done.add(q)
        try:
            r = requests.get("https://api.pexels.com/videos/search", headers={"Authorization": key},
                             params={"query": q, "orientation": "landscape", "size": "medium", "per_page": 12}, timeout=60)
            if r.status_code != 200:
                continue
            vids = [v for v in r.json().get("videos", []) if v["id"] not in used and v.get("duration", 0) >= 4]
        except Exception:
            continue
        random.shuffle(vids)
        for v in vids[:3]:
            files = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4" and f.get("width")]
            if not files:
                continue
            good = sorted([f for f in files if 1280 <= f["width"] <= 1920], key=lambda f: f["width"])
            pick = good[0] if good else max(files, key=lambda f: f["width"])
            try:
                download(pick["link"], dest)
                used.add(v["id"])
                return dest
            except Exception:
                continue
    return None


def pixabay_clip(query, key, used, dest):
    words = query.split()
    queries = [query, " ".join(words[:2]), words[-1] if words else "nature", "cinematic nature", "night sky"]
    done = set()
    for q in queries:
        if not q or q in done:
            continue
        done.add(q)
        try:
            r = requests.get("https://pixabay.com/api/videos/",
                             params={"key": key, "q": q[:100], "video_type": "film", "per_page": 20, "safesearch": "true"}, timeout=60)
            if r.status_code != 200:
                continue
            vids = [v for v in r.json().get("hits", []) if ("pb%s" % v["id"]) not in used and v.get("duration", 0) >= 4]
        except Exception:
            continue
        random.shuffle(vids)
        for v in vids[:3]:
            opts = [x for x in (v.get("videos") or {}).values() if x.get("url") and x.get("width")]
            if not opts:
                continue
            good = sorted([x for x in opts if x["width"] >= 1280], key=lambda x: x["width"])
            pick = good[0] if good else max(opts, key=lambda x: x["width"])
            try:
                download(pick["url"], dest)
                used.add("pb%s" % v["id"])
                return dest
            except Exception:
                continue
    return None


def stock_clip(query, keys, used, dest):
    if keys.get("PIXABAY_API_KEY"):
        c = pixabay_clip(query, keys["PIXABAY_API_KEY"], used, dest)
        if c:
            return c
    if keys.get("PEXELS_API_KEY"):
        return pexels_clip(query, keys["PEXELS_API_KEY"], used, dest)
    return None


def normalize_clip(path):
    """Re-saves a stock clip in one clean, standard format (removes odd hidden tracks)."""
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        out = path.replace(".mp4", "_clean.mp4")
        cmd = [exe, "-y", "-loglevel", "error", "-i", path, "-map", "0:v:0", "-an", "-sn", "-dn", "-t", "9",
               "-vf", "scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,fps=%d,setsar=1" % (W, H, W, H, FPS),
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", out]
        subprocess.run(cmd, check=True, timeout=300, stdin=subprocess.DEVNULL)
        if os.path.exists(out) and os.path.getsize(out) > 1000:
            return out
    except Exception as e:
        log("Could not clean a footage clip (%s). Using a plain background for that scene." % str(e)[:120])
    return None


def audio_length(path):
    from moviepy import AudioFileClip
    a = AudioFileClip(path)
    d = a.duration
    a.close()
    return d


def make_music(path, seconds):
    """Creates calm, original ambient background music (no copyright problems)."""
    import numpy as np
    sr = 22050
    n = int(sr * (seconds + 6))
    t = np.arange(n) / sr
    chords = [
        (110.0, 164.8, 220.0, 261.6),
        (87.3, 130.8, 174.6, 220.0),
        (130.8, 196.0, 261.6, 329.6),
        (98.0, 147.0, 196.0, 246.9),
    ]
    seg, ln = 12.0, 18.0
    out = np.zeros(n)
    i = 0
    while i * seg < seconds + 6:
        start = i * seg
        chord = chords[i % len(chords)]
        idx = (t >= start) & (t < start + ln)
        local = t[idx] - start
        env = np.sin(np.pi * local / ln) ** 2
        tone = np.zeros(local.shape)
        for k, f in enumerate(chord):
            tone += np.sin(2 * np.pi * f * local + k) * (1.0 / (k + 1.5))
            tone += 0.3 * np.sin(2 * np.pi * (f * 2.003) * local)
        out[idx] += tone * env
        i += 1
    out *= 1.0 + 0.15 * np.sin(2 * np.pi * 0.1 * t)
    out = out / (np.max(np.abs(out)) + 1e-9) * 0.8
    data = (out * 32767).astype("<i2")
    stereo = np.repeat(data[:, None], 2, axis=1)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(stereo.tobytes())


# ---------------------------------------------------------------- step 4: editing
def find_font():
    for p in ["C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arial.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"]:
        if os.path.exists(p):
            return p
    return None


def chunk_words(text, n=5):
    words = text.split()
    chunks = [" ".join(words[i:i + n]) for i in range(0, len(words), n)]
    if len(chunks) > 1 and len(chunks[-1].split()) < 3:
        chunks[-2] += " " + chunks.pop()
    return chunks


def make_shot(path, dur, start=0.0):
    from moviepy import VideoFileClip, ColorClip, concatenate_videoclips
    if path:
        try:
            c = VideoFileClip(path).without_audio()
            c = c.resized(max(W / c.w, H / c.h))
            c = c.cropped(x_center=c.w / 2, y_center=c.h / 2, width=W, height=H)
            if c.duration < dur:
                c = concatenate_videoclips([c] * (int(dur // c.duration) + 1))
            if start and c.duration >= start + dur:
                return c.subclipped(start, start + dur)
            return c.subclipped(0, dur)
        except Exception as e:
            log("A footage clip could not be read (%s). Using a plain background." % str(e)[:100])
    return ColorClip((W, H), color=(12, 16, 32), duration=dur)


def build_video(scenes, music_path, out_path):
    """scenes = list of dicts: audio (mp3 path), clip (mp4 path or None), text (narration)."""
    from moviepy import (VideoFileClip, AudioFileClip, TextClip, CompositeVideoClip, ColorClip,
                         concatenate_videoclips, CompositeAudioClip, vfx, afx)
    font = find_font()
    scene_clips = []
    for idx, s in enumerate(scenes):
        narr = AudioFileClip(s["audio"])
        dur = narr.duration + 0.5

        n = s.get("shots", 1)
        clips = s.get("clips") or ([s["clip"]] if s.get("clip") else [])
        shot_dur = dur / n
        parts = []
        for j in range(n):
            path = clips[j % len(clips)] if clips else None
            reuse = bool(clips) and j >= len(clips)
            parts.append(make_shot(path, shot_dur, 4.0 if reuse else 0.0))
        c = concatenate_videoclips(parts, method="chain") if len(parts) > 1 else parts[0]

        subs = []
        chunks = chunk_words(s["text"])
        weights = [len(x) for x in chunks]
        total = float(sum(weights)) or 1.0
        t = 0.1
        span = narr.duration - 0.1
        for ch, wgt in zip(chunks, weights):
            d = span * wgt / total
            tc = TextClip(font=font, text=ch, font_size=46, color="white",
                          method="caption", size=(1100, 120), text_align="center")
            tc = tc.with_start(t).with_duration(max(d, 0.3)).with_position(("center", 560))
            subs.append(tc)
            t += d

        comp = CompositeVideoClip([c] + subs, size=(W, H)).with_duration(dur).with_audio(narr)
        comp = comp.with_effects([vfx.FadeIn(0.3), vfx.FadeOut(0.3)])
        scene_clips.append(comp)

    video = concatenate_videoclips(scene_clips, method="chain")
    music = AudioFileClip(music_path)
    if music.duration > video.duration:
        music = music.subclipped(0, video.duration)
    music = music.with_volume_scaled(0.12).with_effects([afx.AudioFadeIn(2), afx.AudioFadeOut(3)])
    video = video.with_audio(CompositeAudioClip([video.audio, music]))
    video.write_videofile(out_path, fps=FPS, codec="libx264", audio_codec="aac", preset="veryfast",
                          threads=os.cpu_count() or 2, logger=None,
                          ffmpeg_params=["-pix_fmt", "yuv420p", "-movflags", "+faststart"])
    video.close()


# ---------------------------------------------------------------- step 5: YouTube
def get_youtube(interactive=False):
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    creds = None
    if os.environ.get("YT_REFRESH_TOKEN"):
        creds = Credentials(token=None, refresh_token=os.environ["YT_REFRESH_TOKEN"].strip(),
                            token_uri="https://oauth2.googleapis.com/token",
                            client_id=os.environ["YT_CLIENT_ID"].strip(),
                            client_secret=os.environ["YT_CLIENT_SECRET"].strip(), scopes=SCOPES)
        creds.refresh(Request())
        return build("youtube", "v3", credentials=creds)
    if os.path.exists("token.json"):
        creds = Credentials.from_authorized_user_file("token.json", SCOPES)
    if creds and not creds.valid and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception as e:
            log("YouTube login could not be renewed: %s" % e)
            creds = None
    if not creds or not creds.valid:
        if not interactive:
            raise RuntimeError("YouTube login expired. Please double-click 2_LOGIN_ONCE.bat again.")
        if not os.path.exists("client_secret.json"):
            raise SystemExit("client_secret.json is missing. Put the file you downloaded from Google in this folder.")
        flow = InstalledAppFlow.from_client_secrets_file("client_secret.json", SCOPES)
        creds = flow.run_local_server(port=0)
    with open("token.json", "w") as f:
        f.write(creds.to_json())
    return build("youtube", "v3", credentials=creds)


def upload(video_path, meta):
    from googleapiclient.http import MediaFileUpload
    yt = get_youtube()
    hashtags = [h if h.startswith("#") else "#" + h for h in meta.get("hashtags", [])][:5]
    desc = "%s\n\n%s\n\nFootage: Pixabay (pixabay.com)\nNarration: AI-generated voice" % (meta.get("description", ""), " ".join(hashtags))
    tags, total = [], 0
    for tg in meta.get("tags", []) + [h.lstrip("#") for h in hashtags]:
        tg = str(tg)[:50]
        if total + len(tg) > 450:
            break
        tags.append(tg)
        total += len(tg) + 1
    body = {
        "snippet": {"title": meta["title"][:100], "description": desc[:4900], "tags": tags,
                    "categoryId": "27", "defaultLanguage": "en", "defaultAudioLanguage": "en"},
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
    }
    last = None
    for attempt in range(3):
        try:
            media = MediaFileUpload(video_path, chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
            req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
            resp = None
            while resp is None:
                _, resp = req.next_chunk()
            return resp["id"]
        except Exception as e:
            last = e
            log("Upload attempt %d failed: %s" % (attempt + 1, e))
            time.sleep(30)
    raise RuntimeError("Upload failed: %s" % last)


# ---------------------------------------------------------------- main
def main():
    args = sys.argv[1:]
    if "--login" in args:
        get_youtube(interactive=True)
        log("YouTube login saved. You can close this window.")
        return

    keys = load_keys()
    no_upload = "--no-upload" in args
    history = load_history()
    today = datetime.date.today().isoformat()
    if not no_upload and "--force" not in args and any(h.get("date") == today and h.get("video_id") for h in history):
        log("A video was already published today. Nothing to do.")
        return

    log("=== Starting today's video ===")
    log("Step 1/5: researching topic and writing the script...")
    meta = write_script(keys, history)
    log("Topic chosen: %s" % meta["title"])

    work = os.path.join(HERE, "videos", today)
    os.makedirs(work, exist_ok=True)
    with open(os.path.join(work, "script.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)

    log("Step 2/5: recording the voiceover and finding footage...")
    used, scenes = set(), []
    for i, s in enumerate(meta["scenes"]):
        text = " ".join(str(s["narration"]).split())
        audio = os.path.join(work, "voice_%02d.mp3" % i)
        make_voice(text, audio, keys)
        dur = audio_length(audio) + 0.5
        n = max(1, int(math.ceil(dur / MAX_SHOT)))
        queries = s.get("visual_queries") or s.get("visual_query") or ["nature"]
        if isinstance(queries, str):
            queries = [queries]
        clips = []
        for j in range(n):
            q = str(queries[j % len(queries)])
            c = stock_clip(q, keys, used, os.path.join(work, "clip_%02d_%d.mp4" % (i, j)))
            if c:
                c = normalize_clip(c)
            if c:
                clips.append(c)
        if not clips:
            log("No usable footage for scene %d, using a plain background." % (i + 1))
        scenes.append({"audio": audio, "clips": clips, "shots": n, "text": text})

    log("Step 3/5: making background music...")
    music = os.path.join(work, "music.wav")
    make_music(music, 60 * 6)

    log("Step 4/5: editing the final video (this can take 10-30 minutes)...")
    out = os.path.join(work, "final_video.mp4")
    build_video(scenes, music, out)
    log("Video ready: %s" % out)

    if no_upload:
        log("Test mode: NOT uploading. Open the video from the 'videos' folder to check it.")
        return

    log("Step 5/5: uploading to YouTube...")
    vid = upload(out, meta)
    log("PUBLISHED: https://www.youtube.com/watch?v=%s" % vid)
    history.append({"date": today, "title": meta["title"], "video_id": vid})
    save_history(history)

    # tidy up: keep only the last 7 days of files
    try:
        vroot = os.path.join(HERE, "videos")
        for d in sorted(os.listdir(vroot))[:-7]:
            shutil.rmtree(os.path.join(vroot, d), ignore_errors=True)
    except Exception:
        pass


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        log("PROBLEM: %s" % e)
        sys.exit(1)
