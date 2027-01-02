# =====================================================================
#  The Thoughtful Unknown - Daily Shorts Robot
#  Makes several vertical story Shorts (about 1 to 1.5 minutes each) and schedules them across the next day.
# =====================================================================
import os, sys, re, json, random, math, datetime, shutil
import daily_video as dv

# vertical video settings (the long-video robot keeps its own settings)
dv.W, dv.H = 720, 1280
dv.SUB_Y = 900
dv.SUB_FONT_SIZE = 40
dv.CHUNK_WORDS = 4
dv.ASPECT = "9:16"
dv.VOICE_RATE = "-12%"      # slower, calmer narration for the stories
dv.IMG_W, dv.IMG_H = 900, 1600

HISTORY = "history_shorts.json"
# Publish times in UTC. Bangladesh time is UTC+6, so these are 10 PM, 2 AM, 6 AM, 10 AM and 2 PM Bangladesh time.
# (2 AM, 6 AM, 10 AM, 2 PM and 10 PM; the long video keeps its own 6 PM time.)
SLOTS = ["16:00", "20:00", "00:00", "04:00", "08:00"]


STYLE_REAL = ", cinematic photorealistic film still, dramatic moody lighting, shallow depth of field, rich detail, no text, no letters, no watermark"
FX_DARK = {"grain": 6, "particles": 35, "pcolor": (255, 240, 220)}
GENRES = {
    "scifi": {
        "name": "sci-fi",
        "brief": "an ORIGINAL sci-fi thriller (space, the future, strange technology, time, AI, first contact) with invented characters",
        "style": STYLE_REAL, "category": "24", "kids": False,
        "fx": {"grain": 5, "particles": 40, "pcolor": (205, 228, 255)},
    },
    "thriller": {
        "name": "thriller",
        "brief": "an ORIGINAL modern thriller: an ordinary person, a strange rule or pattern, rising danger (phones, buildings, "
                 "cities, strangers, sounds, messages). Invented characters",
        "style": STYLE_REAL, "category": "24", "kids": False, "fx": FX_DARK,
    },
    "history": {
        "name": "historical mystery",
        "brief": "an ORIGINAL historical mystery set inside a real event or era, with an INVENTED main character (for example "
                 "a clerk, radio operator, soldier, scribe or sailor). Famous real people may appear only in the background, "
                 "exactly as history records them. NEVER invent quotes, secrets or actions for real people",
        "style": ", cinematic photorealistic period-drama film still, natural candlelight and daylight, rich detail, no text, no letters, no watermark",
        "category": "24", "kids": False, "fx": FX_DARK,
    },
    "suspense": {
        "name": "suspense",
        "brief": "an ORIGINAL suspense story with a slow, creeping dread (an old object, a house, a recording, a place that is "
                 "not what it seems). Invented characters",
        "style": STYLE_REAL, "category": "24", "kids": False, "fx": FX_DARK,
    },
    "psych": {
        "name": "psychological",
        "brief": "an ORIGINAL psychological story about memory, grief, identity or the mind, where what is real stays uncertain. "
                 "Invented characters",
        "style": STYLE_REAL, "category": "24", "kids": False, "fx": FX_DARK,
    },
}
ORDER = ["scifi", "thriller", "history", "suspense", "psych"]
ENDINGS = [
    ("a chilling open MYSTERY or cliffhanger: the viewer is left with an unanswered question", 40),
    ("a TRAGIC ending: something is lost and the cost is clear", 25),
    ("a THRILLING last-second reveal: the danger is right there", 25),
    ("a quietly HAPPY or hopeful ending (rare, still with a small surprise)", 10),
]


def load_hist():
    try:
        with open(HISTORY, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_hist(h):
    with open(HISTORY, "w", encoding="utf-8") as f:
        json.dump(h, f, indent=2, ensure_ascii=False)


def pick_slot(used_keys, now=None):
    """The earliest publish time (from SLOTS) that is at least 20 minutes away and not already taken."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    cands = []
    for hhmm in SLOTS:
        hh, mm = [int(x) for x in hhmm.split(":")]
        for d in range(0, 4):
            s = now.replace(hour=hh, minute=mm, second=0, microsecond=0) + datetime.timedelta(days=d)
            if s >= now + datetime.timedelta(minutes=20):
                cands.append(s)
    for s in sorted(cands):
        if s.strftime("%Y-%m-%dT%H:%M:%SZ") not in used_keys:
            return s
    return None


REFERENCE_STORIES = """STORY A
Every night at 2:14 AM, Leo's phone receives a text message from his own number.
At first, he thought it was a glitch. The messages were always short, just simple warnings. "Don't take the subway today." "Skip the coffee on Fifth." Every time he ignored them, something bad happened. A train derailment. A sudden, violent mugging.
So, Leo started listening. The messages saved his life a dozen times, turning him into a ghost who always stayed one step ahead of disaster. He believed he had a guardian angel watching over him from the future.
Until tonight.
At 2:13 AM, Leo sat alone in his locked apartment, staring at his phone, waiting for the daily warning. The clock hit 2:14. The screen lit up.
His blood ran cold as he read the text: "Do not open the bedroom door. They found out how I'm sending these."
Leo looked up slowly. From the dark hallway outside his bedroom, he heard the unmistakable sound of his own voice whispering, "Leo, let me in... I'm right behind you."

STORY B
Maya works as an audio technician, restoring damaged, century-old cassette tapes for a private archive.
One night, she finds an unlabeled tape buried at the bottom of a rusted box. When she hits play, there is only static, until a faint, distorted voice cuts through the noise.
It's a woman, breathing heavily, whispering coordinates and the exact date: tonight.
Curious, Maya runs the audio through a vocal isolation filter to clear the static. As the hiss fades away, her heart stops. The terrified voice on the hundred-year-old tape is hers.
She leans closer to the speakers, cranking the volume to hear the rest of the recording. Between frantic gasps, her recorded self whispers, "If you're listening to this, don't turn around. It tracks the sound of its own frequency."
Suddenly, the magnetic tape in the deck snaps. The room goes dead silent, except for a low, rhythmic static humming directly behind Maya's chair.

STORY C (the favourite)
Every evening at exactly 7:15 PM, Professor Jack, a retired psychology teacher living alone in a quiet house, sets two cups of tea on his desk.
His neighbors think he has lost his mind since his wife passed away five years ago. They watch through his study window as he pours the tea, adjusts his glasses, and speaks softly to the empty chair across from him.
One rainy Tuesday, a young student named Sam visits Jack to study his old case files on unexplained mysteries of the mind. As 7:15 approaches, Jack calmly prepares the second cup of tea.
Sam tries to be polite, gently saying, "Professor, there is nobody sitting there."
Jack doesn't look up from his notebook. He simply smiles, takes a sip of his tea, and replies, "I know she isn't here, Sam. For five years, I've been trying to prove to myself that my grief is simply making me imagine her."
Sam relaxes, relieved that the old man is completely rational. Then, Jack slowly points his pen toward the empty chair.
"The mystery isn't that I speak to her," Jack whispers, his voice dropping. "The mystery is that every night, when I turn my back... the second cup is completely empty."
Sam looks down at the desk. While they were talking, the steaming cup across from him had drained to the last drop, and a faint, wet fingerprint was slowly fading on the rim."""


OPENINGS = [
    "Start in the MIDDLE OF ACTION: the character is already doing something urgent. No clock time in the first sentence.",
    "Start with a line of SPOKEN DIALOGUE in quotation marks.",
    "Start with a SURPRISING FACT or a date that sounds impossible but is the key to the story.",
    "Start with a QUESTION the viewer cannot ignore.",
    "Start with an UNUSUAL OBJECT and the one thing it does that it should not.",
    "Start with a SOUND or a SENSORY DETAIL (a hum, a smell, a cold draft, a taste).",
    "Start with a RULE someone was given, then one short line about what happens if it is broken.",
    "Start with a short, ominous STATEMENT about how the story ends, then go back to the beginning.",
    "Start with a NAME and a JOB, then one strange thing about that job.",
    "Start with a PLACE that should be empty, but is not.",
]
OVERUSED_NAMES = "Leo, Maya, Jack, Sam, Elias, Elara, Vance, Thorne, Aris, Kael, Lena, Marcus, Julian, Silas"


def bad_opening(narration):
    first = str(narration).strip().split(".")[0].lower()
    if re.match(r"^(every|each)\s+(single\s+)?(night|morning|evening|day|afternoon|sunday|monday|tuesday|wednesday|thursday|friday|saturday)", first):
        return True
    return bool(re.match(r"^(at|every night at|each night at)\s+\d", first))


def pick_ending():
    r = random.uniform(0, sum(w for _, w in ENDINGS))
    for text, w in ENDINGS:
        r -= w
        if r <= 0:
            return text
    return ENDINGS[0][0]


def write_story(keys, genre, history):
    g = GENRES[genre]
    past_titles = [h.get("title", "") for h in history]
    past_openings = [h.get("opening", "") for h in history if h.get("opening")][-30:]
    recent = {h.get("opening_style") for h in history[-3:]}
    choices = [i for i in range(len(OPENINGS)) if i not in recent] or list(range(len(OPENINGS)))
    style = random.choice(choices)
    ending = pick_ending()
    prompt = """You write gripping YouTube Shorts stories for the channel "The Thoughtful Unknown".
Write %s.
THE ENDING must be: %s.

Here are three stories the channel owner loves. Study HOW they work, then write something completely NEW.
Never copy their plots, names, objects or lines.
%s

What makes them work:
- A first sentence with real, specific detail that makes the viewer need to know more.
- Real names, concrete details (a time on the clock, a street, a drink, a sound), short sharp sentences.
- A pattern or rule is set up, it works for a while, then it BREAKS ("Until tonight.").
- The last 3 or 4 sentences deliver the turn: something chilling, tragic or surprising, with a final image or line
  that stays in the mind. Do not explain the mystery. Leave a shiver.

HOW THIS STORY MUST OPEN: %s
- The three examples all begin with "Every night/evening at (a time)". That is only their pattern. YOUR story must NOT
  begin that way, must not begin with "Every" or "Each", and must not begin with a clock time.
- Past stories began like this, so do NOT start anything like them: %s
- Do not use these overused names: %s. Invent fresh, less common names that fit the setting.

Rules:
- Narration is ONE story of 170 to 230 words, plain spoken English, no stage directions, no emojis, no hashtags.
- Fully original. No existing characters, brands, songs or franchises. Never invent quotes or secrets for real people.
- No graphic violence or gore, nothing sexual, no hate, no politics. Fear comes from atmosphere and ideas.
- Do not repeat or closely copy these past stories: %s
- "art_style": a short phrase for the look of the pictures. "character_look": one detailed sentence describing the main
  character(s) so every picture looks the same (age, face, clothes, colours). "setting_look": one sentence describing the
  main place, colours and lighting. "twist": one sentence naming the turn of the story.
- Title: easy words, 30-55 characters, makes people need to know more, honest, no emojis, no ALL CAPS words.
- Description: the first sentence hooks and contains the main keyword; 2 short paragraphs; say clearly that it is fiction.
- "tags": 10-12 lowercase search phrases. "hashtags": exactly 3, the first must be #Shorts.
Return ONLY JSON in exactly this shape:
{"title": "...", "description": "...", "hashtags": ["#Shorts", "#...", "#..."], "tags": ["..."],
 "narration": "...", "art_style": "...", "character_look": "...", "setting_look": "...", "twist": "..."}
""" % (g["brief"], ending, REFERENCE_STORIES, OPENINGS[style], " | ".join(past_openings) or "(none yet)",
       OVERUSED_NAMES, "; ".join(past_titles[-40:]) or "(none yet)")
    last = None
    for attempt in range(5):
        data = dv.gemini_json(prompt, keys)
        words = len(str(data.get("narration", "")).split())
        if not (data.get("title") and 140 <= words <= 270):
            dv.log("Story looked the wrong length (%d words). Asking again." % words)
            continue
        last = data
        if bad_opening(data["narration"]) and attempt < 4:
            dv.log("The story opened with the old 'Every night at...' habit. Asking again.")
            continue
        data["ending"] = ending
        data["opening_style"] = style
        data["opening"] = " ".join(str(data["narration"]).split()[:14])
        return data
    if last:
        last["ending"], last["opening_style"] = ending, style
        last["opening"] = " ".join(str(last["narration"]).split()[:14])
        return last
    raise RuntimeError("Could not get a good story.")


def plan_story_visuals(shots, story, genre, keys):
    """One AI picture prompt for every story beat, describing exactly what the narrator says at that moment."""
    numbered = "\n".join("%d. %s" % (i, sh["text"]) for i, sh in enumerate(shots))
    prompt = """You are the director of a vertical (9:16) animated-picture story Short titled "%s".
Full story: %s
Art style: %s.
Main character look (repeat it in every prompt where the character appears): %s.
Main setting look (keep it consistent): %s.
Below are the numbered story lines in order. For EVERY line write one AI picture prompt that shows EXACTLY what is
happening in that line, literally and clearly (who is there, what they do, where, what they see), so a viewer
who watches without sound still understands the story. One detailed sentence per prompt: subject and action,
setting, camera angle, lighting and mood. Put the main subject in the CENTRE of the picture (it is cropped to a tall
centre strip). No text or letters in the picture.
Return ONLY JSON: {"shots": [{"id": 0, "prompt": "..."}, ...]} with exactly one entry per numbered line.

Lines:
%s
""" % (story.get("title", ""), story.get("narration", ""), story.get("art_style", ""),
       story.get("character_look", ""), story.get("setting_look", ""), numbered)
    out = {}
    try:
        for it in dv.gemini_json(prompt, keys, light=True).get("shots", []):
            if it.get("prompt"):
                out[int(it.get("id"))] = {"kind": "ai", "prompt": str(it["prompt"])}
    except Exception as e:
        dv.log("Could not get the picture plan (%s). Using the story lines directly." % str(e)[:100])
    for i, sh in enumerate(shots):
        if i not in out:
            out[i] = {"kind": "ai", "prompt": "%s. %s. %s" % (story.get("character_look", ""), sh["text"], story.get("setting_look", ""))}
    return out


ABBREV = {"Mr.", "Mrs.", "Ms.", "Dr.", "St.", "vs.", "No.", "Jr.", "Sr."}
SPLIT_WORDS = {"and", "but", "as", "while", "until", "when", "because", "then", "before", "after", "though", "so"}


def split_beats(tokens, times, total):
    """One picture per sentence. Long sentences get two pictures, very long ones three or more,
    split at natural pauses. Returns [{"t0","t1","text"}]."""
    sents, cur = [], []
    for i, w in enumerate(tokens):
        cur.append(i)
        if re.search(r"[.!?][\"')\u201d\u2019]*$", w) and w not in ABBREV:
            sents.append(cur)
            cur = []
    if cur:
        sents.append(cur)
    beats = []
    for si, idxs in enumerate(sents):
        d = times[idxs[-1]][1] - times[idxs[0]][0]
        n = max(1, int(math.ceil(d / 5.6)))          # about one picture for every 5 seconds of a long sentence
        n = min(n, max(1, len(idxs) // 6))
        cuts, last = [], 0
        for j in range(1, n):
            ideal = int(round(len(idxs) * j / float(n)))
            best, best_score = None, -999
            for k in range(max(last + 6, ideal - 8), min(len(idxs) - 5, ideal + 9)):
                tok = tokens[idxs[k - 1]]
                nxt = tokens[idxs[k]].lower().strip(",;:\"'")
                score = -abs(k - ideal) + (8 if tok.endswith((",", ";", ":", "\u2014", "-")) else 0) + (3 if nxt in SPLIT_WORDS else 0)
                if score > best_score:
                    best, best_score = k, score
            if best is not None:
                cuts.append(best)
                last = best
        edges = [0] + cuts + [len(idxs)]
        for a, b in zip(edges[:-1], edges[1:]):
            part = idxs[a:b]
            beats.append({"first": part[0], "sent": si, "text": " ".join(tokens[x] for x in part)})
    for k, bt in enumerate(beats):
        bt["t0"] = 0.0 if k == 0 else times[bt["first"]][0]
    for k, bt in enumerate(beats):
        bt["t1"] = beats[k + 1]["t0"] if k + 1 < len(beats) else total
    # a picture must stay at least 1.4 seconds: join very short ones to their neighbour
    k = 0
    while k < len(beats):
        if beats[k]["t1"] - beats[k]["t0"] < 1.4 and len(beats) > 1:
            if k + 1 < len(beats):
                beats[k + 1]["text"] = beats[k]["text"] + " " + beats[k + 1]["text"]
                beats[k + 1]["t0"] = beats[k]["t0"]
                beats.pop(k)
                continue
            beats[k - 1]["text"] += " " + beats[k]["text"]
            beats[k - 1]["t1"] = beats[k]["t1"]
            beats.pop(k)
            break
        k += 1
    return [{"t0": b["t0"], "t1": b["t1"], "text": b["text"], "sent": b["sent"]} for b in beats]


def group_shots(shots, min_seconds=3.4):
    """Cuts can be frequent, but AI pictures are limited. Shots of one sentence share ONE picture (with a different
    camera move for each cut), and very short sentences share a picture with the next one."""
    groups, cur, dur = [], [], 0.0
    for i, sh in enumerate(shots):
        cur.append(i)
        dur += sh["t1"] - sh["t0"]
        end_of_sentence = i + 1 >= len(shots) or shots[i + 1]["sent"] != sh["sent"]
        if end_of_sentence and dur >= min_seconds:
            groups.append(cur)
            cur, dur = [], 0.0
    if cur:
        if groups and dur < 2.0:
            groups[-1] += cur
        else:
            groups.append(cur)
    return groups


def make_one(keys, genre, k, history, args, root):
    g = GENRES[genre]
    today = datetime.date.today().isoformat()
    used = {h.get("slot") for h in history}
    if "--no-upload" not in args and "--now" not in args and pick_slot(used) is None:
        dv.log("Short %d: no free publish time. Skipping." % (k + 1))
        return None

    dv.log("=== Short %d: %s ===" % (k + 1, g["name"]))
    dv.AI_STYLE = g["style"]
    dv.AI_SEED = random.randint(1, 900000)
    dv.FX = g.get("fx", {"grain": 0, "particles": 0, "pcolor": (255, 255, 255)})
    story = write_story(keys, genre, history)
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

    # one picture for each sentence; long sentences get two or more
    shots = split_beats(tokens, times, dur)
    groups = group_shots(shots)
    units = [{"text": " ".join(shots[i]["text"] for i in grp)} for grp in groups]
    dv.log("Choosing %d pictures for %d cuts..." % (len(groups), len(shots)))
    plan = plan_story_visuals(units, story, genre, keys)
    flags, last_img, made = {}, None, 0
    for gi, grp in enumerate(groups):
        path, kind = None, "video"
        img = dv.ai_image(str(plan[gi]["prompt"]), os.path.join(work, "ai_%02d.jpg" % gi), keys)
        if img:
            path, kind = img, "image"
            flags["ai"] = True
            last_img = img
            made += 1
        elif last_img:
            path, kind = last_img, "image"        # same character and place, different camera move
            dv.log("Picture %d could not be made; reusing the previous one." % (gi + 1))
        for i in grp:
            shots[i]["path"], shots[i]["kind"], shots[i]["start"] = path, kind, 0.0
        if gi % 4 == 0:
            dv.log("Pictures %d of %d done (%d new AI pictures so far)." % (gi + 1, len(groups), made))
    dv.log("AI pictures made: %d of %d. By service: %s" % (made, len(groups), dv._ai_state.get("by") or "none"))
    if made < 0.7 * len(groups):
        msg = "Only %d of %d AI pictures could be made, so this Short would not match its story." % (made, len(groups))
        if "--no-upload" in args:
            dv.log("WARNING: " + msg + " (test mode, so it is built anyway)")
        else:
            raise RuntimeError(msg + " Not publishing it.")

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
    final_slot = None if "--now" in args else pick_slot({h.get("slot") for h in history})
    vid = dv.upload(out, meta, flags, None, final_slot)
    dv.log("UPLOADED Short %d%s: https://www.youtube.com/watch?v=%s" % (
        k + 1, (", goes public at %s UTC" % final_slot.strftime("%Y-%m-%d %H:%M")) if final_slot else "", vid))
    return {"date": today, "title": story["title"], "video_id": vid, "genre": genre,
            "opening": story.get("opening", ""), "opening_style": story.get("opening_style"),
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
            import traceback
            dv.log("Short %d failed: %s" % (k + 1, str(e)[:300]))
            dv.log("Details: " + " | ".join(traceback.format_exc().strip().splitlines()[-6:])[:900])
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
