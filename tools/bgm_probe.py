"""查曲目数据（只读，打印结果）。"""
import json, re, urllib.request
UA = {"User-Agent": "radio/1.0"}
def get(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60).read()
p = json.loads(get("https://incompetech.com/music/royalty-free/pieces.json"))
print("N", len(p), "KEYS", list(p[0].keys()))
print("FIRST", json.dumps(p[0], ensure_ascii=False)[:800])
want = ["Inspired", "Carefree", "Meditation Impromptu 02", "Wallpaper", "Dreamer", "Investigations", "Crypto",
        "Lightless Dawn", "Hidden Agenda", "Wholesome", "Life of Riley", "Dreamy Flashback", "Peaceful Desolation",
        "Thinking Music", "Local Forecast - Elevator", "Bummin' on Tremble", "Almost in F - Tranquillity", "Perspectives", "Backed Vibes Clean"]
for x in p:
    if x.get("title") in want:
        print("HIT", json.dumps({k: x[k] for k in x if k in ("title","filename","feel","genre","length","bpm","description","instruments")}, ensure_ascii=False)[:400])
html = get("https://opengameart.org/content/calm-track").decode("utf-8","replace")
print("OGA", set(re.findall(r'href="(https://opengameart\.org/sites/default/files/[^"]+)"', html)))
html = get("https://opengameart.org/content/yoiyami-core-theme-%E2%80%93-deep-blue-ambient-piano").decode("utf-8","replace")
print("OGA2", set(re.findall(r'href="(https://opengameart\.org/sites/default/files/[^"]+)"', html)))
