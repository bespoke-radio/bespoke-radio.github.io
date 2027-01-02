"""查 incompetech 网页用什么数据文件列出曲目（只读，打印结果）。"""
import re, urllib.request
UA = {"User-Agent": "radio/1.0"}
def get(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60).read().decode("utf-8", "replace")
base = "https://incompetech.com/music/royalty-free/"
html = get(base + "music.html")
print("TAIL", html[-3000:])
print("LLMS", get("https://incompetech.com/llms.txt")[:4000])
srcs = re.findall(r'src=["\']?([^"\' >]+)', html) + re.findall(r'"([^"]+\.json)"', html)
print("SRCS", srcs)
for s in srcs:
    u = s if s.startswith("http") else urllib.request.urljoin(base, s)
    if not u.startswith("https://incompetech.com/"):
        continue
    try:
        js = get(u)
    except Exception as e:
        print("ERR", u, e); continue
    print("FILE", u, len(js))
    for m in set(re.findall(r'["\'`]([^"\'`]*(?:\.json|mp3[^"\'`]*))["\'`]', js)):
        print("  REF", m[:200])
