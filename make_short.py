# =====================================================================
#  The Thoughtful Unknown - Daily Shorts Robot
#  Makes several vertical story Shorts (about 1 to 1.5 minutes each) and schedules them across the next day.
# =====================================================================
import os, sys, json, random, math, datetime, shutil
import daily_video as dv

# vertical video settings (the long-video robot keeps its own settings)
dv.W, dv.H = 720, 1280
dv.SUB_Y = 900
dv.SUB_FONT_SIZE = 40
dv.CHUNK_WORDS = 4
dv.ASPECT = "9:16"
dv.IMG_W, dv.IMG_H = 900, 1600

HISTORY = "history_shorts.json"
# publish times in UTC (Bangladesh time is UTC+6), spread over the day, avoiding the 6 PM long video
SLOTS = ["02:30", "04:00", "05:30", "07:00", "08:30", "10:00", "11:00", "13:30", "15:00", "16:00"]

GENRES = {
    "scifi": {
        "name": "sci-fi",
        "brief": "an ORIGINAL sci-fi micro-story with a surprising twist ending (space travel, future cities, AI, time, "
                 "strange planets, first contact). Invent new characters and worlds.",
        "style": ", cinematic realistic sci-fi concept art, dramatic lighting, rich detail, no text, no letters, no watermark",
        "category": "24", "ai_share": "0 percent", "kids": False, "stock_only": True,
    },
    "history": {
        "name": "imagined history",
        "brief": "an IMAGINED story about a real historical figure who died more than 100 years ago (a scientist, explorer, "
                 "inventor, philosopher or ruler), told clearly as fiction (for example 'Imagine ...' or 'What if ...'). "
                 "Respectful, never hateful, never claims invented events are real facts.",
        "style": ", painterly historical illustration, warm cinematic lighting, detailed, stylised (not a photograph), no text, no letters, no watermark",
        "category": "24", "ai_share": "100 percent", "kids": False,
        "fx": {"grain": 7, "particles": 50, "pcolor": (255, 236, 200)},
    },
    "cartoon": {
        "name": "cartoon",
        "brief": "an ORIGINAL cartoon-style story with brand-new invented characters (animals, robots, children or "
                 "creatures), a clever idea, humour or heart, and a twist. Family friendly, suitable for everyone. "
                 "NEVER use existing cartoon characters, brands or franchises.",
        "style": ", colourful 2D cartoon illustration, clean outlines, expressive characters, soft shading, no text, no letters, no watermark",
        "category": "1", "ai_share": "100 percent", "kids": False,
        "fx": {"grain": 0, "particles": 32, "pcolor": (255, 255, 255)},
    },
}
ORDER = ["scifi", "history", "cartoon"]


def load_hist():
    try:
        with open(HISTORY, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_hist(h):
    with open(HISTORY, "w", encoding="utf-8") as f:
        json.dump(h, f, indent=2, ensure_ascii=False)


def slot_for(hhmm):
    """Next time this UTC clock time comes around, at least 20 minutes from now."""
    hh, mm = [int(x) for x in hhmm.split(":")]
    now = datetime.datetime.now(datetime.timezone.utc)
    slot = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if slot < now + datetime.timedelta(minutes=20):
        slot += datetime.timedelta(days=1)
    return slot


def write_story(keys, genre, past_titles):
    g = GENRES[genre]
    prompt = """You write viral-quality YouTube Shorts stories for the channel "The Thoughtful Unknown" (calm, curious, reflective).
Write %s.
Rules:
- Narration is ONE spoken story of 170 to 210 words (about 75 to 90 seconds), plain English, simple sentences.
- First sentence is a strong hook. Build a little tension. End with a twist or a thought that makes people want to rewatch.
- Fully original. No existing characters, brands, songs or franchises. No politics, no hate, no graphic violence, nothing sexual.
- No stage directions, no emojis, no hashtags, no scene numbers inside the narration.
- Do not repeat or closely copy these past stories: %s
- "art_style": one short phrase for the picture style. "character_look": one detailed sentence describing the main
  character(s) so every picture looks the same (age, clothes, colours, shapes).
- Title: simple easy words, 35-55 characters, makes people curious, honest. No emojis, no ALL CAPS words.
- Description: first sentence hooks and contains the main keyword; 2 short paragraphs; says it is fiction.
- "tags": 10-12 lowercase search phrases. "hashtags": exactly 3, the first must be #Shorts.
Return ONLY JSON in exactly this shape:
{"title": "...", "description": "...", "hashtags": ["#Shorts", "#...", "#..."], "tags": ["..."],
 "narration": "...", "art_style": "...", "character_look": "..."}
""" % (g["brief"], "; ".join(past_titles[-40:]) or "(none yet)")
    for attempt in range(3):
        data = dv.gemini_json(prompt, keys)
        words = len(str(data.get("narration", "")).split())
        if data.get("title") and 110 <= words <= 280:
            return data
        dv.log("Story looked the wrong length (%d words). Asking again." % words)
    raise RuntimeError("Could not get a good story.")


def plan_story_visuals(shots, story, genre, keys):
    g = GENRES[genre]
    numbered = "\n".join("%d. %s" % (i, sh["text"]) for i, sh in enumerate(shots))
    prompt = """You are the director of a vertical (9:16) story Short titled "%s".
Art style: %s. Main character look: %s.
Below are the numbered story lines in order. For EVERY line choose the picture that shows what is happening.
Each shot is either
  {"id": N, "kind": "ai", "prompt": "..."}  an AI-made picture: one detailed sentence describing the subject, setting,
      camera angle, lighting and mood. If a character appears, repeat the main character look in the prompt. Vertical composition.
  {"id": N, "kind": "stock", "q": "2-3 simple words", "alt": "1-2 words"}  a real stock video for atmosphere only
      (space, stars, ocean, city night, forest, clouds, rain, desert).
Use "ai" for %s of the shots and "stock" for the rest. Never use the same picture idea twice in a row.%s
Return ONLY JSON: {"shots": [ ... one entry per numbered line ... ]}

Lines:
%s
""" % (story.get("title", ""), story.get("art_style", ""), story.get("character_look", ""), g["ai_share"],
       "\nIMPORTANT: for this story EVERY shot must be kind stock, using real filmable footage such as space, stars, nebula, planets, "
       "futuristic city night, neon lights, circuits, machines, deserts, clouds, ocean. Never use kind ai." if g.get("stock_only") else "",
       numbered)
    out = {}
    try:
        for it in dv.gemini_json(prompt, keys).get("shots", []):
            out[int(it.get("id"))] = it
    except Exception as e:
        dv.log("Could not get the picture plan (%s). Using simple searches." % str(e)[:100])
    for i, sh in enumerate(shots):
        it = out.get(i) or {}
        if it.get("kind") == "ai" and it.get("prompt"):
            continue
        if it.get("kind") == "stock" and it.get("q"):
            continue
        ws = sorted([w.strip(".,;:!?\"'").lower() for w in sh["text"].split() if len(w) >= 6], key=len, reverse=True)[:2]
        out[i] = {"kind": "stock", "q": " ".join(ws) or "night sky stars", "alt": "night sky"}
    return out


def make_one(keys, genre, k, history, args, root):
    g = GENRES[genre]
    today = datetime.date.today().isoformat()
    slot = None if "--now" in args else slot_for(SLOTS[k % len(SLOTS)])
    slot_key = slot.strftime("%Y-%m-%dT%H:%M:%SZ") if slot else ""
    if "--no-upload" not in args and "--force" not in args and slot and any(h.get("slot") == slot_key for h in history):
        dv.log("Short %d: this publish time is already used. Skipping." % (k + 1))
        return None

    dv.log("=== Short %d: %s ===" % (k + 1, g["name"]))
    dv.AI_STYLE = g["style"]
    dv.FX = g.get("fx", {"grain": 0, "particles": 0, "pcolor": (255, 255, 255)})
    story = write_story(keys, genre, [h.get("title", "") for h in history])
    dv.log("Story: %s" % story["title"])
    work = os.path.join(root, today, "short_%d" % (k + 1))
    os.makedirs(work, exist_ok=True)
    with open(os.path.join(work, "story.json"), "w", encoding="utf-8") as f:
        json.dump(story, f, indent=2, ensure_ascii=False)

    text = " ".join(str(story["narration"]).split())
    audio = os.path.join(work, "voice.mp3")
    word_times = dv.make_voice(text, audio, keys)
    narr_len = dv.audio_length(audio)
    dur = narr_len + 0.6
    tokens = text.split()
    times = dv.token_times(tokens, word_times, narr_len)

    # a new picture every two subtitle lines (about 3 to 4 seconds)
    chunks = dv.make_chunks(tokens, dv.CHUNK_WORDS)
    shots = []
    for ci in range(0, len(chunks), 2):
        grp = chunks[ci:ci + 2]
        t0 = 0.0 if ci == 0 else times[grp[0][0]][0]
        shots.append({"t0": t0, "text": " ".join(tokens[x] for c in grp for x in c)})
    for i, sh in enumerate(shots):
        sh["t1"] = shots[i + 1]["t0"] if i + 1 < len(shots) else dur
    if len(shots) > 1 and shots[-1]["t1"] - shots[-1]["t0"] < 1.0:
        shots[-2]["text"] += " " + shots[-1]["text"]
        shots.pop()
        shots[-1]["t1"] = dur

    dv.log("Choosing %d pictures..." % len(shots))
    plan = plan_story_visuals(shots, story, genre, keys)
    used, flags, last_ok = set(), {}, None
    for i, sh in enumerate(shots):
        it = plan[i]
        path, kind = None, "video"
        if it.get("kind") == "ai" and not g.get("stock_only"):
            prompt = str(it["prompt"])
            img = dv.ai_image(prompt, os.path.join(work, "ai_%02d.jpg" % i), keys)
            if img:
                path, kind = img, "image"
                flags["ai"] = True
            else:
                it = {"kind": "stock", "q": " ".join(prompt.split()[:3]), "alt": "night sky"}
        if path is None:
            dest = os.path.join(work, "clip_%02d.mp4" % i)
            raw = dv.stock_clip(str(it.get("q") or "night sky"), keys, used, dest, it.get("alt") or None)
            if raw:
                d = dv._clip_dur.get(dest, 0)
                path = dv.normalize_clip(raw, random.uniform(0, d - 8) if d >= 12 else 0.0)
                if path:
                    flags["stock"] = True
        if path:
            last_ok = (path, kind)
            sh["path"], sh["kind"], sh["start"] = path, kind, 0.0
        elif last_ok:
            sh["path"], sh["kind"], sh["start"] = last_ok[0], last_ok[1], 3.0
        else:
            sh["path"], sh["kind"], sh["start"] = None, "video", 0.0
        if i % 6 == 0:
            dv.log("Pictures %d of %d ready." % (i + 1, len(shots)))

    music = os.path.join(work, "music.wav")
    import glob
    own = [f for ext in ("mp3", "wav", "m4a", "ogg") for f in glob.glob(os.path.join(dv.HERE, "music", "*." + ext))]
    if own:
        music = random.choice(own)
    else:
        dv.make_music(music, 150)

    dv.log("Editing the Short...")
    out = os.path.join(work, "short.mp4")
    dv.build_video([{"audio": audio, "text": text, "words": word_times, "shots": shots}], music, out)
    dv.log("Short ready: %s (%.0f seconds)" % (out, narr_len))

    if "--no-upload" in args:
        return {"title": story["title"], "video_id": "", "slot": ""}

    meta = {
        "title": story["title"][:95], "description": story.get("description", ""),
        "hashtags": (story.get("hashtags") or ["#Shorts"])[:3], "tags": story.get("tags", []) + ["shorts"],
        "category": g["category"], "fiction": True, "synthetic": True, "made_for_kids": g["kids"],
    }
    if not any(h.lower() == "#shorts" for h in meta["hashtags"]):
        meta["hashtags"][0] = "#Shorts"
    final_slot = None if "--now" in args else slot_for(SLOTS[k % len(SLOTS)])
    vid = dv.upload(out, meta, flags, None, final_slot)
    dv.log("UPLOADED Short %d%s: https://www.youtube.com/watch?v=%s" % (
        k + 1, (", goes public at %s UTC" % final_slot.strftime("%Y-%m-%d %H:%M")) if final_slot else "", vid))
    return {"date": today, "title": story["title"], "video_id": vid, "genre": genre,
            "slot": final_slot.strftime("%Y-%m-%dT%H:%M:%SZ") if final_slot else ""}


def main():
    args = sys.argv[1:]
    keys = dv.load_keys()
    count = 5
    for a in args:
        if a.startswith("--count="):
            count = int(a.split("=", 1)[1])
    count = max(1, min(10, count))
    history = load_hist()
    root = os.path.join(dv.HERE, "videos_shorts")
    start = datetime.date.today().toordinal() % len(ORDER)
    done = 0
    for k in range(count):
        genre = ORDER[(start + k) % len(ORDER)]
        try:
            rec = make_one(keys, genre, k, history, args, root)
        except SystemExit:
            raise
        except Exception as e:
            dv.log("Short %d failed: %s" % (k + 1, str(e)[:300]))
            continue
        if rec and rec.get("video_id"):
            history.append(rec)
            save_hist(history)
            done += 1
        dv._ai_state["fails"] = 0
    dv.log("Finished: %d of %d Shorts uploaded." % (done, count))
    try:
        for d in sorted(os.listdir(root))[:-2]:
            shutil.rmtree(os.path.join(root, d), ignore_errors=True)
    except Exception:
        pass
    if not any(a == "--no-upload" for a in args) and done == 0:
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        dv.log("PROBLEM: %s" % e)
        sys.exit(1)
