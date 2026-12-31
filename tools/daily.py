"""Spark Feed daily update helper. Run it from the root of the spark-feed repo clone.

  python3 tools/daily.py posts NEW_POSTS.json YYYY-MM-DD
      Checks the new posts, drops repeats, writes d/<day>.json and d/<day>.js,
      and keeps d/days.json / d/days.js listing the newest 30 days (older day files are deleted).
  python3 tools/daily.py photos NEW_PHOTOS.json
      Adds photo entries whose p/<id>.jpg is already in place to p/photos.json and p/photos.js.
      Keeps at most 1500 photos (starter photos, "s":1, are never dropped).
  python3 tools/daily.py pixabay KEY YYYY-MM-DD
      For every topic that got no new photo that day, finds one on Pixabay, saves it as p/pb-<id>.jpg
      (900x900) and adds it like the photos command. KEY is the Pixabay API key; it is never written anywhere.
  python3 tools/daily.py manifest
      Rewrites version.json so the Android app downloads the changed files.

Each command prints a JSON summary, with "removed": the files it deleted (remove them from the artifact too).
"""
import hashlib, json, os, re, sys, time

TOPICS = ["parenting", "money", "business", "advising", "workout", "running", "sports", "focus", "discipline",
          "obstacles", "psychology", "social", "trading", "faith", "stoic", "habits", "leadership", "learning",
          "communication", "mindset", "health", "love", "productivity", "nutrition", "sales", "risk", "career",
          "realestate", "history", "gratitude", "world"]
MOTIFS = {"phone", "coffee", "bed", "clock", "hourglass", "timer", "sticky", "book", "brain", "heart", "people", "family",
          "glass", "coin", "piggy", "chartup", "candles", "shield", "target", "mountain", "road", "shoe", "dumbbell", "bolt",
          "plant", "tree", "stairs", "key", "compass", "lighthouse", "bulb", "cross", "candle", "sun", "moon", "wind",
          "calendar", "checklist", "door", "scale", "gift", "chat", "magnifier", "crown", "battery", "anchor", "flame"}
KEEP_DAYS, MAX_PHOTOS = 30, 1500
PHRASES = {
    "parenting": ["father and son", "mother and daughter", "family walking", "kids playing outside", "parent reading to child"],
    "money": ["saving money jar", "wallet cash", "piggy bank", "coins on table", "minimalist home"],
    "business": ["startup team", "entrepreneur laptop", "office meeting", "handshake", "small business owner"],
    "advising": ["financial advisor meeting", "couple planning finances", "retirement couple", "calculator paperwork", "consultant client"],
    "workout": ["gym workout", "weightlifting", "push ups", "kettlebell", "crossfit"],
    "running": ["trail running", "marathon runners", "runner sunrise", "track sprint", "running road"],
    "sports": ["basketball game", "soccer match", "football stadium", "baseball player", "tennis player"],
    "focus": ["deep work desk", "chess", "archery target", "concentration", "library study"],
    "discipline": ["early morning training", "boxing training", "martial arts", "rock climber", "rowing"],
    "obstacles": ["mountain climbing", "hiker summit", "lighthouse storm", "climber cliff", "desert hike"],
    "psychology": ["human emotion portrait", "crowd street", "thinking man", "people watching", "silhouette window"],
    "social": ["friends laughing", "group dinner", "coffee conversation", "friends party", "team high five"],
    "trading": ["stock chart", "trading desk", "wall street", "candlestick chart", "financial district"],
    "faith": ["church light", "praying hands", "bible reading", "cross hill", "worship"],
    "stoic": ["marble statue", "calm sea", "ancient ruins", "mountain lake", "man meditating"],
    "habits": ["morning routine", "journal writing", "healthy breakfast", "alarm clock", "planner desk"],
    "leadership": ["team leader", "team captain", "wolf pack", "eagle soaring", "speaker stage"],
    "learning": ["library books", "student studying", "reading book", "notebook writing", "classroom"],
    "communication": ["business conversation", "negotiation table", "public speaking", "two people talking", "podcast microphone"],
    "mindset": ["sunrise mountain top", "athlete determination", "light bulb idea", "open road", "finish line"],
    "health": ["sleeping peacefully", "morning light bedroom", "healthy food", "nature walk", "yoga sunrise"],
    "love": ["couple holding hands", "wedding rings", "couple walking beach", "old couple smiling", "couple cooking together"],
    "productivity": ["clean desk workspace", "hourglass", "calendar planner", "laptop coffee morning", "to do list"],
    "nutrition": ["fresh vegetables", "healthy meal prep", "fruit bowl", "salad bowl", "farmers market"],
    "sales": ["sales meeting", "handshake deal", "shop owner customer", "presentation office", "storefront"],
    "risk": ["dice", "tightrope", "chess move", "crossroads", "stormy sky"],
    "career": ["office professional", "job interview", "climbing stairs", "graduation", "team at work"],
    "realestate": ["house exterior", "apartment building", "for sale sign house", "modern home", "house keys"],
    "history": ["ancient ruins", "old library", "museum statue", "castle", "old map"],
    "gratitude": ["sunrise coffee", "thank you note", "family dinner", "hands holding", "sunlight field"],
    "world": ["city skyline night", "globe", "cargo ship port", "power lines", "busy market"],
}
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def dump(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def norm(t):
    return re.sub(r"[^a-z0-9]+", "", t.lower().replace("’", "'"))[:60]


def builtin_texts():
    s = open("index.html", encoding="utf-8").read()
    out = set()
    for name in ("L", "Q"):
        i = s.index("const " + name + "=[") + len("const " + name + "=")
        for row in json.loads(s[i:s.index("];\n", i) + 1]):
            out.add(norm(row[2] if name == "L" else row[1]))
    return out


def days_list():
    try:
        return [d for d in json.load(open("d/days.json")).get("days", []) if DAY.match(d)]
    except Exception:
        return []


def posts(new_path, day):
    assert DAY.match(day), "day must be YYYY-MM-DD"
    os.makedirs("d", exist_ok=True)
    raw = json.load(open(new_path, encoding="utf-8"))
    raw = raw.get("posts", raw) if isinstance(raw, dict) else raw
    seen = builtin_texts()
    days = [d for d in days_list() if d != day]
    for d in days:
        try:
            for p in json.load(open("d/" + d + ".json", encoding="utf-8"))["posts"]:
                seen.add(norm(p["x"]))
        except Exception:
            pass
    tag = day[2:4] + day[5:7] + day[8:10]
    out, counts, skipped = [], {}, []
    if os.path.exists("d/" + day + ".json"):   # a second run on the same day adds to that day's posts
        for p in json.load(open("d/" + day + ".json", encoding="utf-8"))["posts"]:
            out.append(p); seen.add(norm(p["x"])); counts[p["t"]] = counts.get(p["t"], 0) + 1
    before = len(out)
    for o in raw:
        t = str(o.get("t", "")).strip()
        x = " ".join(str(o.get("x", "")).split())
        src = " ".join(str(o.get("s", "")).split())
        y = " ".join(str(o.get("y", "")).split())[:140]
        k = o.get("k") if o.get("k") in ("q", "l") else "i"
        m = o.get("m") if o.get("m") in MOTIFS else ""
        why = None
        if t not in TOPICS: why = "unknown topic"
        elif not 12 <= len(x) <= 420: why = "text length"
        elif (not src and k != "l") or len(src) > 140: why = "source"
        elif norm(x) in seen: why = "repeat"
        if why:
            skipped.append({"why": why, "x": x[:50]}); continue
        seen.add(norm(x))
        counts[t] = counts.get(t, 0) + 1
        pid = "D" + tag + t + str(counts[t])
        while any(p["id"] == pid for p in out): counts[t] += 1; pid = "D" + tag + t + str(counts[t])
        out.append({"id": pid, "t": t, "k": k, "x": x, "s": src, "y": y, "m": m})
    if len(out) == before:
        print(json.dumps({"added": 0, "skipped": skipped})); return
    dump("d/" + day + ".json", {"day": day, "posts": out})
    with open("d/" + day + ".js", "w", encoding="utf-8") as f:
        f.write("window.sparkDaily&&sparkDaily(" + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ");")
    days = sorted(set(days + [day]), reverse=True)
    keep, drop = days[:KEEP_DAYS], days[KEEP_DAYS:]
    removed = []
    for d in drop:
        for ext in (".json", ".js"):
            if os.path.exists("d/" + d + ext):
                os.remove("d/" + d + ext); removed.append("d/" + d + ext)
    dump("d/days.json", {"days": keep})
    with open("d/days.js", "w") as f:
        f.write("window.SPARK_DAYS=" + json.dumps(keep) + ";")
    missing = [t for t in TOPICS if t not in counts]
    print(json.dumps({"added": len(out) - before, "day_total": len(out), "per_topic": counts, "topics_missing": missing, "skipped": skipped,
                      "files": ["d/" + day + ".json", "d/" + day + ".js", "d/days.json", "d/days.js"], "removed": removed}))


def photos(new_path):
    data = json.load(open("p/photos.json", encoding="utf-8"))
    have = {e["i"] for e in data["photos"]}
    raw = json.load(open(new_path, encoding="utf-8"))
    raw = raw.get("photos", raw) if isinstance(raw, dict) else raw
    added, files, today = [], [], time.strftime("%Y-%m-%d")
    for o in raw:
        i = str(o.get("i", ""))
        f = "p/" + i + ".jpg"
        if not re.match(r"^[A-Za-z0-9_-]{4,40}$", i) or i in have or o.get("t", [None])[0] not in TOPICS: continue
        if not os.path.isfile(f) or os.path.getsize(f) < 10240 or open(f, "rb").read(3) != b"\xff\xd8\xff": continue
        e = {"i": i, "t": [o["t"][0]], "n": str(o.get("n", ""))[:80], "a": o.get("a") or today}
        if o.get("src") == "pexels":
            e["src"] = "pexels"
            if str(o.get("u", "")).startswith("https://www.pexels.com/"): e["u"] = o["u"]
        elif o.get("src") == "pixabay":
            e["src"] = "pixabay"
            if str(o.get("u", "")).startswith("https://pixabay.com/"): e["u"] = o["u"]
        data["photos"].append(e); have.add(i); added.append(i); files.append(f)
    removed = []
    extra = len(data["photos"]) - MAX_PHOTOS
    if extra > 0:
        olds = [e for e in data["photos"] if not e.get("s")][:extra]
        gone = {e["i"] for e in olds}
        data["photos"] = [e for e in data["photos"] if e["i"] not in gone]
        for i in gone:
            if os.path.exists("p/" + i + ".jpg"):
                os.remove("p/" + i + ".jpg"); removed.append("p/" + i + ".jpg")
    data["updated"] = today
    dump("p/photos.json", data)
    with open("p/photos.js", "w", encoding="utf-8") as f:
        f.write("window.SPARK_PHOTOS=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";")
    bad = [e["i"] for e in data["photos"] if not os.path.isfile("p/" + e["i"] + ".jpg")]
    print(json.dumps({"added": len(added), "total": len(data["photos"]), "files": files + ["p/photos.json", "p/photos.js"],
                      "removed": removed, "listed_without_file": bad}))


def curl(url, out=None):
    import subprocess
    cmd = ["curl", "-sS", "--max-time", "40", "-A", "SparkFeed/1.0", "-w", "%{http_code}", "-o", out or "-", url]
    r = subprocess.run(cmd, capture_output=True)
    if out: return int(r.stdout.decode()[-3:] or 0), None
    body, code = r.stdout[:-3], int(r.stdout[-3:] or 0)
    return code, body


def pixabay(key, day):
    import datetime, tempfile, time as _t, urllib.parse
    from PIL import Image
    assert DAY.match(day), "day must be YYYY-MM-DD"
    data = json.load(open("p/photos.json", encoding="utf-8"))
    have = {e["i"] for e in data["photos"]}
    done = {e["t"][0] for e in data["photos"] if e.get("a") == day}
    d = (datetime.date.fromisoformat(day) - datetime.date(2026, 12, 1)).days
    q = d % 5
    new, problems, tmp = [], [], tempfile.mkdtemp()
    for t in TOPICS:
        if t in done: continue
        pick, best = None, (0, None)
        for k in range(3):
            phrase = PHRASES[t][(q + k) % 5]
            words = [w[:5] for w in phrase.lower().split() if w not in ("and", "to", "of", "the", "a", "on", "for")]
            url = "https://pixabay.com/api/?" + urllib.parse.urlencode({"key": key, "q": phrase, "image_type": "photo",
                  "safesearch": "true", "per_page": 50, "min_width": 1000, "min_height": 900})
            code, body = curl(url); _t.sleep(0.8)
            if code == 429: _t.sleep(30); code, body = curl(url)
            if code != 200: problems.append(t + ": search HTTP " + str(code)); continue
            for h in json.loads(body).get("hits", []):
                if "pb-" + str(h["id"]) in have or not str(h.get("largeImageURL", "")).startswith("https://pixabay.com/"): continue
                tags = str(h.get("tags", "")).lower()
                score = sum(1 for w in words if w in tags) / max(1, len(words))   # how well its tags match the phrase
                if score == 1: pick = h; break
                if score > best[0]: best = (score, h)
            if pick: break
        if not pick and best[0] >= 0.5: pick = best[1]
        if not pick:
            problems.append(t + ": nothing new found"); continue
        i, raw = "pb-" + str(pick["id"]), os.path.join(tmp, "raw.jpg")
        code, _ = curl(pick["largeImageURL"], raw)
        try:
            assert code == 200
            im = Image.open(raw).convert("RGB")
            w, h = im.size; s = min(w, h)
            im = im.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s)).resize((900, 900), Image.LANCZOS)
            im.save("p/" + i + ".jpg", "JPEG", quality=78, optimize=True, progressive=True)
        except Exception as ex:
            problems.append(t + ": download failed (" + str(code) + ")"); continue
        have.add(i)
        new.append({"i": i, "t": [t], "n": str(pick.get("user", ""))[:60], "a": day, "src": "pixabay", "u": pick.get("pageURL", "")})
    print(json.dumps({"pixabay_found": len(new), "problems": problems}))
    if new:
        json.dump(new, open(os.path.join(tmp, "new.json"), "w"))
        photos(os.path.join(tmp, "new.json"))


def manifest():
    files = {}
    for root, dirs, names in os.walk("."):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not (root == "." and d == "tools")]
        for n in names:
            p = os.path.relpath(os.path.join(root, n), ".").replace(os.sep, "/")
            if p in ("version.json", "update.json", "README.md") or n.startswith(".") or p.startswith("__"): continue
            files[p] = hashlib.sha256(open(p, "rb").read()).hexdigest()
    old = json.load(open("version.json"))
    v = max(int(time.time()), old.get("v", 0) + 1)
    dump("version.json", {"v": v, "minApk": old.get("minApk", 8), "files": dict(sorted(files.items()))})
    print(json.dumps({"version": v, "files": len(files)}))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "posts": posts(sys.argv[2], sys.argv[3])
    elif cmd == "photos": photos(sys.argv[2])
    elif cmd == "pixabay": pixabay(sys.argv[2], sys.argv[3])
    elif cmd == "manifest": manifest()
    else: print(__doc__)
