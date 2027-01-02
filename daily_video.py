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
VOICE_RATE = "-4%"      # narration speed (Shorts use a slower one)
AI_SEED = None          # same seed for a whole Short keeps characters looking alike
SUB_Y = 580            # vertical centre of the subtitle box
CHUNK_WORDS = 5        # words per subtitle line
ASPECT = "16:9"        # shape of AI pictures
IMG_W, IMG_H = 1600, 900
MAX_SHOT = 5.0   # no picture stays on screen longer than this many seconds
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
    for k in ("GEMINI_API_KEY", "PIXABAY_API_KEY", "PEXELS_API_KEY", "POLLINATIONS_API_KEY", "CF_ACCOUNT_ID", "CF_API_TOKEN", "PUBLISH_AT_UTC", "VOICE", "GEMINI_MODEL"):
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


_gem_bad = {}


def gemini_json(prompt, keys, light=False):
    """light=True is for simple jobs: it tries the small 'lite' models first, to save the big model's free allowance."""
    models = [keys.get("GEMINI_MODEL")] + find_models(keys) + ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-flash-latest", "gemini-flash-lite-latest"]
    if light:
        models = sorted([m for m in models if m], key=lambda m: "lite" not in m)
    models = sorted([m for m in models if m], key=lambda m: _gem_bad.get(m, 0))      # models that failed earlier go last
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
                time.sleep(2)
                r = requests.post(url, params={"key": keys["GEMINI_API_KEY"]}, json=body, timeout=100)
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
        _gem_bad[m] = _gem_bad.get(m, 0) + 1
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
- Only use well-established facts. Never invent statistics, quotes or names. Clearly separate what is
  established scientific evidence ("scientists have measured...") from theories ("one leading theory
  suggests...") and from speculation ("this is still only speculation"). Say which is which in the narration.
- Narration style: calm, clear, professional English documentary storytelling. Natural pacing, simple
  sentences, no exaggerated drama, no hype words, no shouting.
- No politics, no tragedy for shock value, no medical or financial advice, nothing graphic.
- Video length: about 3 minutes of narration = 12 scenes, each scene 2-3 sentences (35-45 words).
- Scene 1 must be a strong hook that makes people curious. Last scene ends with one thoughtful question
  for the viewer and a short line inviting them to subscribe to The Thoughtful Unknown.
- Narration is plain spoken English only: no stage directions, no emojis, no hashtags, no scene numbers.
- Do NOT describe pictures or shots. The visuals (a real video clip for every subtitle line) are chosen later.
- TITLE: very easy words (like a 12-year-old would say), 40-60 characters, makes people curious, puts the
  main topic word near the start, honest (the video must deliver what the title promises). Good patterns:
  "Why ...?", "What Really ...", "The Strange Truth About ...", "How ... Actually Works". No ALL CAPS words,
  no emojis, no hard or rare words, no clickbait lies.
- THUMBNAIL TEXT: 2-4 very short, powerful words that go with the title (example: "WHY WE DREAM").
- SEO: the description's FIRST sentence must contain the main keyword phrase people would search for and
  must hook the viewer (it shows in search results). Then 2-3 short paragraphs saying what the viewer will
  learn, using natural related keywords. About 120-200 words, no keyword stuffing. "tags" must be 12-15 items
  mixing the main keyword, related search phrases, and broad channel topics (all lowercase, no # sign).
  "hashtags" must be exactly 3 (the first is the main topic).

STYLE EXAMPLE (copy the quality, tone and format, NEVER the topic): a good opening scene looks like
  narration: "Think of a simple action, like lifting your hand. You feel completely in control, choosing the exact
  moment to move. But modern neuroscience reveals a startling puzzle: your brain may have already started the
  action before you even felt the urge."
  A good title: "Why Your Brain Makes Decisions Before You Do". Good thumbnail text: "WHO DECIDES?".

Return ONLY JSON in exactly this shape:
{
  "title": "...",
  "thumbnail_text": "...",
  "description": "...",
  "hashtags": ["#...", "#...", "#..."],
  "tags": ["...", "..."],
  "scenes": [ {"narration": "..."} ]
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
    try:
        comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    except TypeError:
        comm = edge_tts.Communicate(text, voice, rate=rate)
    words = []
    with open(path, "wb") as f:
        async for ch in comm.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                words.append((ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7))
    return words


_voice_state = {"edge_dead": False, "piper": None, "used_edge": False, "used_piper": False}
PIPER_URL = "https://github.com/rhasspy/piper/releases/download/v0.0.2/voice-en-us-ryan-high.tar.gz"


def load_piper():
    """Loads the offline backup voice (installs and downloads it the first time it is needed)."""
    if _voice_state["piper"] is not None:
        return _voice_state["piper"]
    import glob, tarfile
    try:
        from piper import PiperVoice
    except ImportError:
        log("Installing the backup voice tool...")
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "piper-tts"], check=True, timeout=600)
        from piper import PiperVoice
    folder = os.path.join(HERE, "piper_voice")
    os.makedirs(folder, exist_ok=True)
    found = glob.glob(os.path.join(folder, "**", "*.onnx"), recursive=True)
    if not found:
        log("Downloading the backup voice...")
        tgz = os.path.join(folder, "voice.tar.gz")
        download(PIPER_URL, tgz)
        with tarfile.open(tgz) as t:
            t.extractall(folder)
        os.remove(tgz)
        found = glob.glob(os.path.join(folder, "**", "*.onnx"), recursive=True)
    _voice_state["piper"] = PiperVoice.load(found[0])
    return _voice_state["piper"]


def piper_speak(text, path):
    """Speaks with the offline backup voice. Returns estimated (start, end) seconds for every word."""
    import wave
    from piper import SynthesisConfig
    voice = load_piper()
    try:
        pct = float(str(VOICE_RATE).replace("%", "").replace("+", ""))
    except Exception:
        pct = -4.0
    cfg = SynthesisConfig(length_scale=1.06 / max(0.5, 1.0 + pct / 100.0), sentence_silence=0.3)
    wav_path = path.rsplit(".", 1)[0] + "_backup.wav"
    with wave.open(wav_path, "wb") as w:
        voice.synthesize_wav(text, w, syn_config=cfg)
    try:
        import imageio_ffmpeg
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", wav_path, "-codec:a", "libmp3lame",
                        "-q:a", "3", path], check=True, timeout=300, stdin=subprocess.DEVNULL)
    except Exception:
        shutil.copy(wav_path, path)
    total = audio_length(path)
    toks = text.split()
    pauses = [0.3 if t.rstrip("\"')").endswith((".", "?", "!")) else 0.12 if t.rstrip("\"')").endswith((",", ";", ":")) else 0.0 for t in toks]
    speech = max(0.5, total - sum(pauses))
    weights = [len(t) + 1 for t in toks]
    tw = float(sum(weights)) or 1.0
    out, t = [], 0.05
    for w_, pz in zip(weights, pauses):
        d = speech * w_ / tw
        out.append((t, t + d))
        t += d + pz
    return out


def make_voice(text, path, keys):
    """Records the narration. Returns a list of (start, end) seconds for each spoken word (may be empty).
    Uses Microsoft's free voice; if it keeps refusing, switches to an offline backup voice."""
    voice = keys.get("VOICE") or "en-US-AndrewNeural"
    err = None
    if not _voice_state["edge_dead"]:
        waits = [8, 25, 60, 0]
        for attempt in range(len(waits)):
            try:
                words = asyncio.run(_tts(text, voice, VOICE_RATE, path))
                if os.path.exists(path) and os.path.getsize(path) > 1000:
                    _voice_state["used_edge"] = True
                    return words
            except Exception as e:
                err = e
                log("Voice service said no (try %d of %d): %s" % (attempt + 1, len(waits), str(e)[:90]))
                if waits[attempt]:
                    time.sleep(waits[attempt])
        _voice_state["edge_dead"] = True
        log("The Microsoft voice keeps refusing. Switching to the backup voice for the rest of this run.")
    try:
        words = piper_speak(text, path)
        _voice_state["used_piper"] = True
        return words
    except Exception as e:
        raise RuntimeError("Voiceover failed with both voices: %s | %s" % (err, e))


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


_clip_dur = {}


def pixabay_clip(query, key, used, dest, alt=None):
    words = query.split()
    extra = ["abstract particles", "cinematic nature", "night sky stars", "clouds timelapse", "city night lights", "ocean waves"]
    random.shuffle(extra)
    queries = [query, alt, " ".join(words[:2]), words[-1] if words else "nature"] + extra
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
                _clip_dur[dest] = v.get("duration", 0)
                return dest
            except Exception:
                continue
    return None


def stock_clip(query, keys, used, dest, alt=None):
    if keys.get("PIXABAY_API_KEY"):
        c = pixabay_clip(query, keys["PIXABAY_API_KEY"], used, dest, alt)
        if c:
            return c
    if keys.get("PEXELS_API_KEY"):
        return pexels_clip(query, keys["PEXELS_API_KEY"], used, dest)
    return None


_last_ai = [0.0]
_gem_img = {"models": None, "dead": False}
AI_STYLE_DEFAULT = (", photorealistic cinematic science documentary still, shot on a 35mm lens, atmospheric volumetric lighting, "
            "ultra detailed, scientifically accurate, realistic textures, no cartoon, no illustration, no text, no letters, no watermark")
AI_STYLE = AI_STYLE_DEFAULT
_ai_state = {"fails": 0, "cf_dead": False, "by": {}}


def finalize_image(path):
    """Crops to 16:9 (never stretches) and saves a clean 1600x900 picture."""
    from PIL import Image
    im = Image.open(path).convert("RGB")
    w, h = im.size
    target = IMG_W / float(IMG_H)
    if w / float(h) > target:
        nw = int(h * target)
        im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    else:
        nh = int(w / target)
        im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
    im = im.resize((IMG_W, IMG_H), Image.LANCZOS)
    im.save(path, "JPEG", quality=92)
    return path


def cloudflare_image(prompt, dest, keys):
    """Cloudflare Workers AI (FLUX.1 schnell). Free allowance that refills every day."""
    import base64
    acct = (keys.get("CF_ACCOUNT_ID") or "").strip()
    tok = (keys.get("CF_API_TOKEN") or "").strip()
    if not acct or not tok or _ai_state["cf_dead"]:
        return None
    url = "https://api.cloudflare.com/client/v4/accounts/%s/ai/run/@cf/black-forest-labs/flux-1-schnell" % acct
    full = (prompt.strip() + AI_STYLE)[:1900]
    for attempt in range(3):
        try:
            r = requests.post(url, headers={"Authorization": "Bearer " + tok}, json={"prompt": full, "steps": 4}, timeout=120)
        except Exception as e:
            log("Cloudflare picture error (%s)." % str(e)[:80])
            time.sleep(10 * (attempt + 1))
            continue
        if r.status_code == 200:
            data = None
            try:
                if "json" in r.headers.get("content-type", ""):
                    j = r.json()
                    img = (j.get("result") or {}).get("image") or j.get("image")
                    if img:
                        data = base64.b64decode(img)
                elif "image" in r.headers.get("content-type", ""):
                    data = r.content
            except Exception:
                data = None
            if data and len(data) > 5000:
                with open(dest, "wb") as f:
                    f.write(data)
                return finalize_image(dest)
            log("Cloudflare gave an answer without a picture.")
            time.sleep(5)
            continue
        low = r.text.lower()
        snippet = r.text[:160].replace("\n", " ")
        if r.status_code in (401, 403):
            log("Cloudflare did not accept your account ID or token (%s). Skipping Cloudflare. %s" % (r.status_code, snippet))
            _ai_state["cf_dead"] = True
            return None
        if "daily free allocation" in low or "4006" in low or "used up" in low:
            log("Cloudflare's FREE DAILY ALLOWANCE is used up (%s). It refills at midnight UTC. %s" % (r.status_code, snippet))
            _ai_state["cf_dead"] = True
            return None
        # anything else (busy, rate limit, short outage) is treated as temporary: wait and try again
        log("Cloudflare is busy or refused for now (status %s): %s" % (r.status_code, snippet))
        time.sleep(15 * (attempt + 1))
    return None


def pollinations_image(prompt, dest, keys):
    """Backup picture service. Only used with your free key (it runs on a small one-time free balance)."""
    from urllib.parse import quote
    key = (keys.get("POLLINATIONS_API_KEY") or "").strip()
    if not key:
        return None
    full = (prompt.strip() + AI_STYLE)[:700]
    for attempt in range(2):
        wait = 4 - (time.time() - _last_ai[0])
        if wait > 0:
            time.sleep(wait)
        _last_ai[0] = time.time()
        url = "https://gen.pollinations.ai/image/%s?model=flux&width=%d&height=%d&seed=%d&nologo=true" % (
            quote(full), IMG_W, IMG_H, AI_SEED if AI_SEED is not None else random.randint(1, 999999))
        try:
            r = requests.get(url, headers={"Authorization": "Bearer " + key}, timeout=150)
            if r.status_code == 200 and "image" in r.headers.get("content-type", "") and len(r.content) > 20000:
                with open(dest, "wb") as f:
                    f.write(r.content)
                return finalize_image(dest)
            log("Pollinations picture failed (status %s: %s)." % (r.status_code, r.text[:100].replace("\n", " ")))
            if r.status_code in (401, 402, 403):
                return None
        except Exception as e:
            log("Pollinations picture failed (%s)." % str(e)[:100])
        time.sleep(4)
    return None


def gemini_image(prompt, dest, keys):
    """Tries Google's own AI picture model with your Gemini key. Turns itself off if your free plan has no access."""
    import base64
    if _gem_img["dead"]:
        return None
    base = "https://generativelanguage.googleapis.com/v1beta/models"
    if _gem_img["models"] is None:
        names = []
        try:
            r = requests.get(base, params={"key": keys["GEMINI_API_KEY"], "pageSize": 200}, timeout=60)
            if r.status_code == 200:
                for m in r.json().get("models", []):
                    n = m.get("name", "").replace("models/", "")
                    if "image" in n.lower() and "imagen" not in n.lower() and "generateContent" in m.get("supportedGenerationMethods", []):
                        names.append(n)
        except Exception:
            pass
        names.sort(key=lambda n: ("preview" in n or "exp" in n, n))
        _gem_img["models"] = names[:2]
        log("Gemini picture models found: %s" % (", ".join(_gem_img["models"]) or "none"))
    full = "Create an image in %s aspect ratio. " % ASPECT + prompt.strip() + AI_STYLE
    for m in _gem_img["models"]:
        for cfg in ({"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": ASPECT}}, {"responseModalities": ["TEXT", "IMAGE"]}):
            wait = 6 - (time.time() - _last_ai[0])
            if wait > 0:
                time.sleep(wait)
            _last_ai[0] = time.time()
            try:
                r = requests.post("%s/%s:generateContent" % (base, m), params={"key": keys["GEMINI_API_KEY"]},
                                  json={"contents": [{"parts": [{"text": full}]}], "generationConfig": cfg}, timeout=180)
            except Exception as e:
                log("Gemini picture error (%s)." % str(e)[:80])
                continue
            if r.status_code == 200:
                try:
                    for part in r.json()["candidates"][0]["content"]["parts"]:
                        inline = part.get("inlineData") or part.get("inline_data")
                        if inline and inline.get("data"):
                            with open(dest, "wb") as f:
                                f.write(base64.b64decode(inline["data"]))
                            return finalize_image(dest)
                except Exception as e:
                    log("Gemini picture could not be read (%s)." % str(e)[:80])
                continue
            if r.status_code in (403, 429) or "quota" in r.text.lower():
                log("Gemini pictures are not available on your free plan (%s). Turning them off for this run." % r.status_code)
                _gem_img["dead"] = True
                return None
    _gem_img["dead"] = True
    return None


def ai_image(prompt, dest, keys):
    """Makes one AI picture with NO watermark, trying one service after another. Returns the file path or None."""
    if _ai_state["fails"] >= 3:
        return None          # the picture services seem unavailable: stop wasting time this run
    for name, fn in (("Cloudflare", cloudflare_image), ("Pollinations", pollinations_image)):
        try:
            out = fn(prompt, dest, keys)
        except Exception as e:
            log("%s picture helper problem (%s)." % (name, str(e)[:100]))
            out = None
        if out:
            _ai_state["fails"] = 0
            _ai_state["by"][name] = _ai_state["by"].get(name, 0) + 1
            return out
    _ai_state["fails"] += 1
    if _ai_state["fails"] >= 3:
        log("AI pictures are not working right now. No more tries in this run.")
    return None


def normalize_clip(path, start=0.0, length=7.0):
    """Re-saves a stock clip in one clean, standard format, with a gentle shared colour look."""
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        out = path.replace(".mp4", "_clean.mp4")
        cmd = [exe, "-y", "-loglevel", "error"] + (["-ss", "%.2f" % start] if start else []) + ["-i", path,
               "-map", "0:v:0", "-an", "-sn", "-dn", "-t", "%.1f" % length,
               "-vf", "scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,fps=%d,setsar=1,eq=contrast=1.05:saturation=0.92:brightness=-0.02" % (W, H, W, H, FPS),
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", out]
        subprocess.run(cmd, check=True, timeout=300, stdin=subprocess.DEVNULL)
        if os.path.exists(out) and os.path.getsize(out) > 1000:
            try:
                os.remove(path)
            except Exception:
                pass
            return out
    except Exception as e:
        log("Could not clean a footage clip (%s)." % str(e)[:120])
    return None


def plan_visuals(lines, meta, keys):
    """Asks the AI writer for one stock-video search for every subtitle line."""
    numbered = "\n".join("%d. %s" % (i, l["text"]) for i, l in enumerate(lines))
    prompt = """You are choosing real stock video clips for a science documentary titled "%s".
Below are ALL the subtitle lines of the video, numbered in order. For EVERY line give search words for a free
stock-video library so the clip directly shows what is being said at that moment.
Rules:
- "q": 2 or 3 simple, concrete, filmable English words (examples: "neurons firing", "night sky stars",
  "ancient ruins", "hands typing keyboard", "ocean waves", "laboratory microscope"). No names of people or brands,
  no abstract words.
- "alt": a different, simpler 1-2 word backup search for the same idea.
- Use variety: never the same "q" twice in a row, and no "q" more than twice in the whole video.
- Prefer cinematic, realistic, atmospheric footage (space, nature, science, cities, hands, objects, people seen from behind).
Return ONLY JSON: {"shots": [{"id": 0, "q": "...", "alt": "..."}]} with exactly one entry per numbered line.

Lines:
%s
""" % (meta.get("title", ""), numbered)
    out = {}
    try:
        data = gemini_json(prompt, keys, light=True)
        for it in data.get("shots", []):
            out[int(it.get("id"))] = (str(it.get("q") or "").strip(), str(it.get("alt") or "").strip())
    except Exception as e:
        log("Could not get the footage plan from the AI writer (%s). Using simple searches." % str(e)[:100])
    for i, l in enumerate(lines):
        if not out.get(i) or not out[i][0]:
            ws = [re.sub(r"[^A-Za-z]", "", w).lower() for w in l["text"].split()]
            ws = sorted([w for w in ws if len(w) >= 6], key=len, reverse=True)[:2]
            out[i] = (" ".join(ws) or "cinematic nature", "nature")
    return out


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


_sub_font = [None]


def find_sub_font():
    """The reference video uses the Inter font (semi-bold). Finds it, or installs it on the cloud machine."""
    import glob
    if _sub_font[0]:
        return _sub_font[0]
    def search():
        for pat in ("/usr/share/fonts/**/Inter-SemiBold.*", "/usr/share/fonts/**/Inter-Bold.*",
                    "/usr/share/fonts/**/Inter*SemiBold*", "fonts/Inter-SemiBold.*", "fonts/Inter-Bold.*"):
            for f in glob.glob(pat, recursive=True):
                if f.lower().endswith((".otf", ".ttf")):
                    return f
        return None
    f = search()
    if not f and sys.platform.startswith("linux"):
        try:
            subprocess.run(["sudo", "-n", "apt-get", "install", "-y", "fonts-inter"], timeout=180,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            f = search()
        except Exception:
            f = None
    _sub_font[0] = f or find_font()
    log("Subtitle font: %s" % _sub_font[0])
    return _sub_font[0]


SUB_FONT_SIZE = 32          # at 1280x720, same proportion as the reference video
SUB_BOX = (10, 5, 10, 5)    # (not used directly: see sub_image)
SUB_HILITE = (255, 194, 75)
SUB_BG = (9, 13, 19, 232)


def sub_image(words, hi):
    """One subtitle: white text on a dark rounded box, one yellow highlighted word (like the reference video)."""
    from PIL import Image, ImageDraw, ImageFont
    import numpy as np
    S = 2   # draw at double size, then shrink, for smooth edges
    font = ImageFont.truetype(find_sub_font(), SUB_FONT_SIZE * S)
    space = font.getlength(" ")
    widths = [font.getlength(w) for w in words]
    text_w = sum(widths) + space * (len(words) - 1)
    padx, pady = 9 * S, 15 * S
    asc, desc = font.getmetrics()
    box_w, box_h = int(text_w + 2 * padx), int(asc + desc + 2 * pady)
    img = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, box_w - 1, box_h - 1], radius=6 * S, fill=SUB_BG)
    x = padx
    for k, w in enumerate(words):
        d.text((x, pady), w, font=font, fill=SUB_HILITE if k == hi else (255, 255, 255))
        x += widths[k] + space
    img = img.resize((max(1, box_w // S), max(1, box_h // S)), Image.LANCZOS)
    return np.array(img)


def pick_highlight(words):
    best, bl = None, 0
    for k, w in enumerate(words):
        core = re.sub(r"[^A-Za-z0-9]", "", w)
        if len(core) >= 6 and len(core) > bl:
            best, bl = k, len(core)
    return best


def make_chunks(tokens, n=5):
    """Splits words into short subtitle lines (about 5 words, breaking at natural pauses)."""
    chunks, cur = [], []
    for i, w in enumerate(tokens):
        cur.append(i)
        end_sentence = w.rstrip("\"')").endswith((".", "?", "!"))
        end_comma = w.rstrip("\"')").endswith((",", ";", ":"))
        if len(cur) >= n or (end_sentence and len(cur) >= 3) or (end_comma and len(cur) >= 4):
            chunks.append(cur)
            cur = []
    if cur:
        if chunks and len(cur) < 3 and len(chunks[-1]) + len(cur) <= 7:
            chunks[-1] += cur
        else:
            chunks.append(cur)
    return chunks


def token_times(tokens, word_times, total):
    """Start/end second for every word of the narration (real timing from the voice when we have it)."""
    nt = len(tokens)
    if word_times and len(word_times) >= 2:
        nb = len(word_times)
        out = []
        for i in range(nt):
            j = i if nb == nt else int(round(i * (nb - 1) / max(1, nt - 1)))
            out.append(word_times[j])
        return out
    lens = [len(w) + 1 for w in tokens]
    tot = float(sum(lens)) or 1.0
    t, span, out = 0.1, max(0.5, total - 0.1), []
    for l in lens:
        d = span * l / tot
        out.append((t, t + d))
        t += d
    return out


FX = {"grain": 6, "particles": 45, "pcolor": (255, 238, 210)}   # looks for AI pictures: film grain + floating dust/light
_grain_pool = {}


def particle_clip(dur, seed):
    """Soft floating dust / light specks that drift upward, laid over the picture."""
    import numpy as np
    from moviepy import VideoClip, ColorClip
    n = int(FX.get("particles", 0))
    if n <= 0:
        return None
    rng = np.random.RandomState(seed)
    x0, y0 = rng.uniform(0, W, n), rng.uniform(0, H, n)
    vy = rng.uniform(10, 34, n) * (H / 720.0)
    sway, ph, fr = rng.uniform(6, 22, n), rng.uniform(0, 6.28, n), rng.uniform(0.3, 1.1, n)
    rad, base = rng.randint(2, 6, n), rng.uniform(0.25, 0.65, n)
    sprites = {}
    for r in set(rad.tolist()):
        yy, xx = np.mgrid[-r * 2:r * 2 + 1, -r * 2:r * 2 + 1]
        sprites[r] = np.exp(-(xx ** 2 + yy ** 2) / (2.0 * (r * 0.9) ** 2)).astype(np.float32)

    def alpha(t):
        a = np.zeros((H, W), dtype=np.float32)
        for i in range(n):
            x = int((x0[i] + sway[i] * np.sin(fr[i] * t + ph[i])) % W)
            y = int((y0[i] - vy[i] * t) % H)
            sp = sprites[int(rad[i])]
            k = sp.shape[0] // 2
            tw = base[i] * (0.7 + 0.3 * np.sin(2.0 * t + ph[i]))
            y1, y2, x1, x2 = max(0, y - k), min(H, y + k + 1), max(0, x - k), min(W, x + k + 1)
            if y2 <= y1 or x2 <= x1:
                continue
            piece = sp[(y1 - (y - k)):(y2 - (y - k)), (x1 - (x - k)):(x2 - (x - k))] * tw
            a[y1:y2, x1:x2] = np.maximum(a[y1:y2, x1:x2], piece)
        return a

    mask = VideoClip(alpha, is_mask=True, duration=dur)
    return ColorClip((W, H), color=tuple(FX.get("pcolor", (255, 238, 210))), duration=dur).with_mask(mask)


def add_grain(clip):
    """Subtle film grain."""
    import numpy as np
    amp = FX.get("grain", 0)
    if amp <= 0:
        return clip
    key = (W, H, amp)
    if key not in _grain_pool:
        rng = np.random.RandomState(7)
        _grain_pool[key] = [rng.normal(0, amp, (H, W, 1)).astype(np.int16) for _ in range(8)]
    pool = _grain_pool[key]

    def fn(get_frame, t):
        fr = get_frame(t).astype(np.int16)
        return np.clip(fr + pool[int(t * FPS) % len(pool)], 0, 255).astype(np.uint8)

    return clip.transform(fn)


def camera_clip(path, dur, move):
    """Slow camera move over a picture (zoom in/out, pan, diagonal). Every frame is cut straight from the picture,
    so the frame is always completely filled: no black bars are possible."""
    import numpy as np
    from PIL import Image
    from moviepy import VideoClip
    SW, SH = int(W * 1.25), int(H * 1.25)
    src = Image.open(path).convert("RGB").resize((SW, SH), Image.LANCZOS)

    def box(t):
        p = min(max(t / float(dur), 0.0), 1.0)
        p = p * p * (3 - 2 * p)                       # gentle start and stop
        if move in (0, 1, 4, 5):
            zz = 1.0 + 0.20 * p if move in (0, 4) else 1.20 - 0.20 * p
            vw, vh = SW / zz, SH / zz
            drift = 0.0
            if move in (4, 5):
                drift = (p - 0.5) * 0.10 * (1 if move == 4 else -1)
            cx, cy = SW / 2.0 + drift * SW, SH / 2.0 - drift * SH
            x0, y0 = cx - vw / 2.0, cy - vh / 2.0
        else:
            vw, vh = SW / 1.18, SH / 1.18
            q = p if move == 2 else 1.0 - p
            x0 = (SW - vw) * q
            y0 = (SH - vh) * (0.35 + 0.30 * q)
        x0 = min(max(x0, 0.0), SW - vw)
        y0 = min(max(y0, 0.0), SH - vh)
        return (x0, y0, x0 + vw, y0 + vh)

    def frame(t):
        return np.asarray(src.resize((W, H), Image.BICUBIC, box=box(t)))

    return VideoClip(frame, duration=dur)


def make_shot(path, dur, start=0.0, kind="video", idx=0):
    from moviepy import VideoFileClip, ImageClip, CompositeVideoClip, ColorClip, concatenate_videoclips
    if path and kind == "image":
        try:
            layers = [camera_clip(path, dur, idx % 6)]
            pc = particle_clip(dur, idx * 7 + 1)
            if pc is not None:
                layers.append(pc)
            comp = CompositeVideoClip(layers, size=(W, H)).with_duration(dur)
            return add_grain(comp)
        except Exception as e:
            log("An AI picture could not be used (%s). Using a plain background." % str(e)[:100])
    elif path:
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
    from moviepy import (VideoFileClip, AudioFileClip, ImageClip, CompositeVideoClip, ColorClip,
                         concatenate_videoclips, CompositeAudioClip, vfx, afx)
    font = find_font()
    scene_clips = []
    for idx, s in enumerate(scenes):
        narr = AudioFileClip(s["audio"])
        dur = narr.duration + 0.5

        parts = []
        for si, sh in enumerate(s["shots"]):
            parts.append(make_shot(sh.get("path"), max(0.3, sh["t1"] - sh["t0"]), sh.get("start", 0.0), sh.get("kind", "video"), si))
        c = concatenate_videoclips(parts, method="chain") if len(parts) > 1 else parts[0]

        subs = []
        tokens = s["text"].split()
        times = token_times(tokens, s.get("words"), narr.duration)
        chunks = make_chunks(tokens, CHUNK_WORDS)
        for ci, idxs in enumerate(chunks):
            words = [tokens[k] for k in idxs]
            st = times[idxs[0]][0]
            nxt = times[chunks[ci + 1][0]][0] if ci + 1 < len(chunks) else None
            en = times[idxs[-1]][1] + 0.15
            if nxt is not None and nxt - en < 0.5:
                en = nxt
            en = min(en, dur)
            if en - st < 0.25:
                en = st + 0.25
            for wi, k in enumerate(idxs):
                ws = st if wi == 0 else times[k][0]
                we = times[idxs[wi + 1]][0] if wi + 1 < len(idxs) else en
                if we - ws < 0.08:
                    we = ws + 0.08
                arr = sub_image(words, wi)
                ic = ImageClip(arr).with_start(ws).with_duration(we - ws)
                ic = ic.with_position(("center", SUB_Y - arr.shape[0] // 2))
                subs.append(ic)

        comp = CompositeVideoClip([c] + subs, size=(W, H)).with_duration(dur).with_audio(narr)
        scene_clips.append(comp)

    video = concatenate_videoclips(scene_clips, method="chain")
    music = AudioFileClip(music_path)
    if music.duration > video.duration:
        music = music.subclipped(0, video.duration)
    elif music.duration < video.duration:
        music = music.with_effects([afx.AudioLoop(duration=video.duration)])
    music = music.with_volume_scaled(0.12).with_effects([afx.AudioFadeIn(2), afx.AudioFadeOut(3)])
    video = video.with_audio(CompositeAudioClip([video.audio, music]))
    video.write_videofile(out_path, fps=FPS, codec="libx264", audio_codec="aac", preset="veryfast",
                          threads=os.cpu_count() or 2, logger=None,
                          ffmpeg_params=["-pix_fmt", "yuv420p", "-movflags", "+faststart"])
    video.close()


def make_thumbnail(source, kind, text, out_path):
    """Makes a simple 1280x720 thumbnail: a frame from the video, darkened on the left, with big words."""
    import imageio_ffmpeg
    from PIL import Image, ImageDraw, ImageFont
    font_path = find_font()
    if not font_path:
        return None
    frame = out_path.replace(".jpg", "_frame.png")
    if kind == "image":
        frame = source
    else:
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-ss", "1", "-i", source,
                        "-frames:v", "1", frame], check=True, timeout=120, stdin=subprocess.DEVNULL)
    im = Image.open(frame).convert("RGB").resize((W, H))
    overlay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    for x in range(W):
        d.line([(x, 0), (x, H)], fill=(0, 0, 0, int(190 * max(0.0, 1 - x / 950.0))))
    im = Image.alpha_composite(im.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype(font_path, 120)
    lines, cur = [], ""
    for w in str(text).upper().split():
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) > 760 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = t
    if cur:
        lines.append(cur)
    lines = lines[:3]
    y = (H - len(lines) * 135) // 2
    for k, line in enumerate(lines):
        draw.text((70, y), line, font=font, fill=(255, 214, 0) if k == len(lines) - 1 else (255, 255, 255))
        y += 135
    im.save(out_path, "JPEG", quality=90)
    if kind != "image":
        try:
            os.remove(frame)
        except Exception:
            pass
    return out_path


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


def build_body(meta, flags=None, publish_at=None):
    hashtags = [h if h.startswith("#") else "#" + h for h in meta.get("hashtags", [])][:3]
    flags = flags or {}
    credits = []
    if meta.get("fiction"):
        credits.append("This is a work of fiction.")
    if flags.get("stock"):
        credits.append("Footage: Pixabay (pixabay.com)")
    if flags.get("ai"):
        credits.append("Some visuals: AI-generated")
    credits.append("Narration: AI-generated voice")
    desc = "%s\n\nSubscribe to The Thoughtful Unknown for a new video every day.\n\n%s\n\n%s" % (
        meta.get("description", "").strip(), " ".join(hashtags), "\n".join(credits))
    tags, total = [], 0
    for tg in meta.get("tags", []) + [h.lstrip("#") for h in hashtags]:
        tg = str(tg)[:50]
        if total + len(tg) > 450:
            break
        tags.append(tg)
        total += len(tg) + 1
    kids = bool(meta.get("made_for_kids", False))
    status = {"privacyStatus": "public", "selfDeclaredMadeForKids": kids}
    if publish_at is not None:
        status = {"privacyStatus": "private", "publishAt": publish_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                  "selfDeclaredMadeForKids": kids}
    if meta.get("synthetic"):
        status["containsSyntheticMedia"] = True
    return {
        "snippet": {"title": meta["title"][:100], "description": desc[:4900], "tags": tags,
                    "categoryId": str(meta.get("category", "27")), "defaultLanguage": "en", "defaultAudioLanguage": "en"},
        "status": status,
    }


def next_publish_slot(keys):
    """The next daily publish time (default 12:00 UTC = 6:00 PM Bangladesh), at least 20 minutes from now."""
    hh, mm = 12, 0
    try:
        hh, mm = [int(x) for x in (keys.get("PUBLISH_AT_UTC") or "12:00").split(":")]
    except Exception:
        pass
    now = datetime.datetime.now(datetime.timezone.utc)
    slot = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if slot < now + datetime.timedelta(minutes=20):
        slot += datetime.timedelta(days=1)
    return slot


def upload(video_path, meta, flags=None, thumb=None, publish_at=None):
    from googleapiclient.http import MediaFileUpload
    yt = get_youtube()
    body = build_body(meta, flags, publish_at)
    last = None
    for attempt in range(3):
        try:
            media = MediaFileUpload(video_path, chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
            req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
            resp = None
            while resp is None:
                _, resp = req.next_chunk()
            vid = resp["id"]
            if thumb:
                try:
                    yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(thumb, mimetype="image/jpeg")).execute()
                    log("Custom thumbnail added.")
                except Exception as e:
                    log("Thumbnail was not accepted (%s). If needed, verify your channel at youtube.com/verify." % str(e)[:120])
            return vid
        except Exception as e:
            last = e
            if "containsSyntheticMedia" in str(e) and "containsSyntheticMedia" in body["status"]:
                body["status"].pop("containsSyntheticMedia", None)
                log("YouTube did not accept the AI-content label field; retrying without it. Please set it by hand in Studio if needed.")
                continue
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
    slot = None if "--now" in args else next_publish_slot(keys)
    if not no_upload and "--force" not in args:
        if slot is None:
            dup = any(h.get("date") == today and h.get("video_id") for h in history)
        else:
            dup = any(h.get("slot") == slot.strftime("%Y-%m-%dT%H:%M:%SZ") for h in history)
        if dup:
            log("A video is already made for this publish time. Nothing to do.")
            return

    log("=== Starting today's video ===")
    log("Step 1/5: researching topic and writing the script...")
    meta = write_script(keys, history)
    log("Topic chosen: %s" % meta["title"])

    work = os.path.join(HERE, "videos", today)
    os.makedirs(work, exist_ok=True)
    with open(os.path.join(work, "script.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)

    log("Step 2/5: recording the voiceover and planning the cuts...")
    def record_scenes():
        scenes, lines = [], []
        for i, s in enumerate(meta["scenes"]):
            text = " ".join(str(s["narration"]).split())
            audio = os.path.join(work, "voice_%02d.mp3" % i)
            word_times = make_voice(text, audio, keys)
            narr_len = audio_length(audio)
            dur = narr_len + 0.5
            tokens = text.split()
            times = token_times(tokens, word_times, narr_len)
            shots = []
            for ci, c in enumerate(make_chunks(tokens)):
                st = 0.0 if ci == 0 else times[c[0]][0]
                txt = " ".join(tokens[k] for k in c)
                if shots and st - shots[-1]["t0"] < 0.8:
                    shots[-1]["text"] += " " + txt          # keep every cut at least 0.8 seconds
                else:
                    shots.append({"t0": st, "text": txt})
            for k, sh in enumerate(shots):
                sh["t1"] = shots[k + 1]["t0"] if k + 1 < len(shots) else dur
            if len(shots) > 1 and dur - shots[-1]["t0"] < 0.8:
                shots[-2]["text"] += " " + shots[-1]["text"]
                shots.pop()
                shots[-1]["t1"] = dur
            for k, sh in enumerate(shots):
                lines.append({"scene": i, "k": k, "text": sh["text"]})
            scenes.append({"audio": audio, "text": text, "words": word_times, "shots": shots})
        return scenes, lines

    scenes, lines = record_scenes()
    if _voice_state["used_edge"] and _voice_state["used_piper"]:
        log("The voice changed in the middle, so everything is recorded again with one voice.")
        _voice_state["used_edge"] = _voice_state["used_piper"] = False
        scenes, lines = record_scenes()

    log("Step 2/5 (continued): finding a real video clip for each of the %d subtitle changes..." % len(lines))
    plan = plan_visuals(lines, meta, keys)
    used, flags, last_ok = set(), {}, None
    for n, li in enumerate(lines):
        sh = scenes[li["scene"]]["shots"][li["k"]]
        q, alt = plan[n]
        dest = os.path.join(work, "clip_%03d.mp4" % n)
        raw = stock_clip(q, keys, used, dest, alt or None)
        path = None
        if raw:
            d = _clip_dur.get(dest, 0)
            path = normalize_clip(raw, random.uniform(0, d - 8) if d >= 12 else 0.0)
        if path:
            flags["stock"] = True
            last_ok = path
            sh["path"], sh["start"] = path, 0.0
        elif last_ok:
            sh["path"], sh["start"] = last_ok, 3.0      # reuse another part of the last good clip
        else:
            sh["path"], sh["start"] = None, 0.0
        if n % 10 == 0:
            log("Footage %d of %d ready." % (n + 1, len(lines)))

    log("Step 3/5: making background music...")
    music = os.path.join(work, "music.wav")
    import glob
    own_tracks = [f for ext in ("mp3", "wav", "m4a", "ogg") for f in glob.glob(os.path.join(HERE, "music", "*." + ext))]
    if own_tracks:
        music = random.choice(own_tracks)
        log("Using your music file: %s" % os.path.basename(music))
    else:
        make_music(music, 60 * 6)

    log("Step 4/5: editing the final video (this can take 10-30 minutes)...")
    out = os.path.join(work, "final_video.mp4")
    build_video(scenes, music, out)
    log("Video ready: %s" % out)
    thumb = None
    try:
        pool = [sh for sc in scenes for sh in sc["shots"] if sh.get("path")]
        if pool:
            thumb = make_thumbnail(pool[0]["path"], "video", meta.get("thumbnail_text") or meta["title"], os.path.join(work, "thumbnail.jpg"))
    except Exception as e:
        log("Thumbnail could not be made (%s)." % str(e)[:100])

    if no_upload:
        log("Test mode: NOT uploading. Open the video from the 'videos' folder to check it.")
        return

    log("Step 5/5: uploading to YouTube...")
    final_slot = None if "--now" in args else next_publish_slot(keys)
    if final_slot is not None and (final_slot - datetime.datetime.now(datetime.timezone.utc)).total_seconds() > 14 * 3600:
        log("Today's publish time has already passed (the run started late), so this video goes public right away.")
        final_slot = None
    vid = upload(out, meta, flags, thumb, final_slot)
    if final_slot is None:
        log("PUBLISHED: https://www.youtube.com/watch?v=%s" % vid)
    else:
        log("UPLOADED and scheduled to go public at %s UTC: https://www.youtube.com/watch?v=%s" % (final_slot.strftime("%Y-%m-%d %H:%M"), vid))
    history.append({"date": today, "title": meta["title"], "video_id": vid,
                    "slot": final_slot.strftime("%Y-%m-%dT%H:%M:%SZ") if final_slot else ""})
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
