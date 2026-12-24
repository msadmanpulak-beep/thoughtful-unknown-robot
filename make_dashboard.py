# =====================================================================
#  The Thoughtful Unknown - Channel Dashboard Robot
#  Collects public channel numbers + robot status and builds a web page (site/index.html).
# =====================================================================
import os, sys, json, datetime, re
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
UTC = datetime.timezone.utc
HANDLE = "thethoughtfulunknown"
SNAP = "stats_history.json"


def now():
    return datetime.datetime.now(UTC)


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(s):
    return datetime.datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=UTC)


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def yt(endpoint, **params):
    r = requests.get("https://www.googleapis.com/youtube/v3/" + endpoint, params=params, timeout=40)
    r.raise_for_status()
    return r.json()


def duration_seconds(iso_dur):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso_dur or "")
    if not m:
        return 0
    h, mi, s = [int(x or 0) for x in m.groups()]
    return h * 3600 + mi * 60 + s


def fetch_youtube(key, errors):
    out = {"channel": None, "videos": {}}
    try:
        ch = yt("channels", part="snippet,statistics,contentDetails", forHandle=HANDLE, key=key)["items"][0]
        st = ch.get("statistics", {})
        out["channel"] = {
            "title": ch["snippet"]["title"], "id": ch["id"],
            "subs": int(st.get("subscriberCount", 0)), "views": int(st.get("viewCount", 0)),
            "videos": int(st.get("videoCount", 0)),
        }
        uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
        ids, token = [], None
        for _ in range(4):
            p = yt("playlistItems", part="contentDetails", playlistId=uploads, maxResults=50, pageToken=token, key=key) if token else \
                yt("playlistItems", part="contentDetails", playlistId=uploads, maxResults=50, key=key)
            ids += [i["contentDetails"]["videoId"] for i in p.get("items", [])]
            token = p.get("nextPageToken")
            if not token:
                break
        for i in range(0, len(ids), 50):
            for v in yt("videos", part="snippet,statistics,contentDetails", id=",".join(ids[i:i + 50]), key=key).get("items", []):
                s = v.get("statistics", {})
                out["videos"][v["id"]] = {
                    "id": v["id"], "title": v["snippet"]["title"], "published": v["snippet"]["publishedAt"],
                    "views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                    "comments": int(s.get("commentCount", 0)), "secs": duration_seconds(v["contentDetails"].get("duration")),
                }
    except Exception as e:
        errors.append("YouTube numbers could not be read: %s" % str(e)[:160])
    return out


def fetch_runs(repo, token, errors):
    runs = {}
    if not repo or not token:
        return runs
    for label, wf in (("Daily video", "daily.yml"), ("Daily Shorts", "shorts.yml")):
        try:
            r = requests.get("https://api.github.com/repos/%s/actions/workflows/%s/runs" % (repo, wf), params={"per_page": 5},
                             headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json"}, timeout=30)
            r.raise_for_status()
            runs[label] = [{"status": x["status"], "conclusion": x.get("conclusion"), "started": x.get("run_started_at") or x["created_at"],
                            "updated": x["updated_at"], "event": x["event"], "url": x["html_url"]} for x in r.json().get("workflow_runs", [])]
        except Exception as e:
            errors.append("Robot status (%s) could not be read: %s" % (label, str(e)[:100]))
    return runs


def prune(snaps, t):
    keep, seen_days = [], {}
    for s in sorted(snaps, key=lambda x: x["t"]):
        age_h = (t - parse(s["t"])).total_seconds() / 3600.0
        if age_h <= 72:
            keep.append(s)
        else:
            seen_days[s["t"][:10]] = s          # one per day for older data (the last of that day)
    return sorted(list(seen_days.values()) + keep, key=lambda x: x["t"])[-500:]


def value_at(snaps, target, getter):
    best = None
    for s in snaps:
        if parse(s["t"]) <= target:
            best = s
    if best is None:
        return None
    try:
        return getter(best)
    except Exception:
        return None


def main():
    errors, t = [], now()
    key = os.environ.get("YT_API_KEY", "").strip()
    repo, gh_token = os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("GITHUB_TOKEN", "")
    long_hist, short_hist = load("history.json", []), load("history_shorts.json", [])
    kind_of = {h["video_id"]: ("Long", "") for h in long_hist if h.get("video_id")}
    kind_of.update({h["video_id"]: ("Short", h.get("genre", "")) for h in short_hist if h.get("video_id")})

    yd = fetch_youtube(key, errors) if key else {"channel": None, "videos": {}}
    if not key:
        errors.append("YT_API_KEY is not set, so channel numbers are not shown yet.")
    runs = fetch_runs(repo, gh_token, errors)

    snaps = load(SNAP, [])
    ch = yd["channel"]
    if ch:
        snaps.append({"t": iso(t), "subs": ch["subs"], "views": ch["views"], "videos": ch["videos"],
                      "per": {vid: v["views"] for vid, v in yd["videos"].items()}})
        snaps = prune(snaps, t)
        with open(SNAP, "w", encoding="utf-8") as f:
            json.dump(snaps, f, separators=(",", ":"))

    d1, d7 = t - datetime.timedelta(hours=24), t - datetime.timedelta(days=7)
    videos = []
    for vid, v in yd["videos"].items():
        kind, genre = kind_of.get(vid, ("Other", ""))
        p1 = value_at(snaps[:-1], d1, lambda s: s["per"][vid])
        p7 = value_at(snaps[:-1], d7, lambda s: s["per"][vid])
        videos.append({**v, "kind": kind, "genre": genre, "thumb": "https://i.ytimg.com/vi/%s/mqdefault.jpg" % vid,
                       "d1": None if p1 is None else v["views"] - p1, "d7": None if p7 is None else v["views"] - p7})
    videos.sort(key=lambda x: x["published"], reverse=True)

    totals = {}
    if ch:
        for name, getter in (("subs", lambda s: s["subs"]), ("views", lambda s: s["views"])):
            for lab, tt in (("d1", d1), ("d7", d7)):
                old = value_at(snaps[:-1], tt, getter)
                totals["%s_%s" % (name, lab)] = None if old is None else ch[name] - old
        totals.update({"subs": ch["subs"], "views": ch["views"], "videos": ch["videos"]})

    # what the robot has scheduled but that is not public yet
    public_ids = set(yd["videos"])
    upcoming, alerts = [], []
    for h in long_hist + short_hist:
        slot = h.get("slot")
        if not slot or not h.get("video_id"):
            continue
        st = parse(slot)
        kind = "Long" if h in long_hist else "Short"
        if st > t:
            upcoming.append({"title": h["title"], "slot": slot, "kind": kind})
        elif h["video_id"] not in public_ids and ch and (t - st).total_seconds() > 1200:
            alerts.append('"%s" should have gone public at %s UTC but is not public. Check YouTube Studio.' % (h["title"], slot[:16].replace("T", " ")))
    upcoming.sort(key=lambda x: x["slot"])
    for label, rr in runs.items():
        done = [r for r in rr if r["status"] == "completed" and r["event"] != "workflow_dispatch"] or [r for r in rr if r["status"] == "completed"]
        if done and done[0]["conclusion"] not in ("success", None):
            alerts.append("The last '%s' run ended with: %s. Open GitHub, Actions to see why." % (label, done[0]["conclusion"]))

    # simple insights
    insights = []
    if videos:
        top = max(videos, key=lambda x: x["views"])
        insights.append('Most viewed so far: "%s" with %d views.' % (top["title"], top["views"]))
        for k in ("Long", "Short"):
            vs = [x["views"] for x in videos if x["kind"] == k]
            if vs:
                insights.append("%s: %d videos, average %.1f views each." % ("Long videos" if k == "Long" else "Shorts", len(vs), sum(vs) / float(len(vs))))
    genres = {}
    for x in videos:
        if x["genre"]:
            genres.setdefault(x["genre"], []).append(x["views"])
    genre_avg = sorted([{"genre": g, "videos": len(v), "avg": round(sum(v) / float(len(v)), 1)} for g, v in genres.items()], key=lambda z: -z["avg"])
    if len(genre_avg) >= 2 and sum(g["videos"] for g in genre_avg) >= 10:
        insights.append("Best Short genre so far: %s (average %.1f views)." % (genre_avg[0]["genre"], genre_avg[0]["avg"]))

    data = {"updated": iso(t), "channel": ch, "totals": totals,
            "series": [{"t": s["t"], "subs": s["subs"], "views": s["views"]} for s in snaps],
            "videos": videos, "runs": runs, "upcoming": upcoming[:12], "alerts": alerts, "insights": insights,
            "genre_avg": genre_avg, "errors": errors}
    os.makedirs("site", exist_ok=True)
    with open("dashboard_template.html", encoding="utf-8") as f:
        page = f.read().replace("__DATA__", json.dumps(data).replace("</", "<\\/"))
    with open(os.path.join("site", "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print("Dashboard built: %d videos, %d alerts, %d notes." % (len(videos), len(alerts), len(errors)))
    for e in errors:
        print("NOTE:", e)


if __name__ == "__main__":
    main()
