"""用 Google Cloud Text-to-Speech 生成几段日语试听，方便挑声音。

只在手动运行时用。密钥从环境变量 GOOGLE_TTS_API_KEY 读取，放在请求头里，不会打印出来。
"""
import base64
import html
import json
import os
import sys
import urllib.error
import urllib.request

API = "https://texttospeech.googleapis.com/v1"

TEXT = (
    "おはようございます。この番組は、たった一人のリスナーのために作られたラジオです。"
    "今日は、身近なところに隠れている、ちょっと意外な話をお届けします。"
    "どうぞ最後までお付き合いください。"
)

# 想试的声音（不存在的会自动跳过）
WANTED = [
    ("Chirp 3 HD", "ja-JP-Chirp3-HD-Aoede"),
    ("Chirp 3 HD", "ja-JP-Chirp3-HD-Kore"),
    ("Chirp 3 HD", "ja-JP-Chirp3-HD-Leda"),
    ("Chirp 3 HD", "ja-JP-Chirp3-HD-Zephyr"),
    ("Chirp 3 HD", "ja-JP-Chirp3-HD-Gacrux"),
    ("Chirp 3 HD", "ja-JP-Chirp3-HD-Laomedeia"),
    ("Chirp 3 HD", "ja-JP-Chirp3-HD-Sulafat"),
    ("Chirp 3 HD", "ja-JP-Chirp3-HD-Autonoe"),
    ("Chirp 3 HD", "ja-JP-Chirp3-HD-Despina"),
    ("Chirp 3 HD", "ja-JP-Chirp3-HD-Callirrhoe"),
    ("Chirp 3 HD", "ja-JP-Chirp3-HD-Erinome"),
    ("Chirp 3 HD", "ja-JP-Chirp3-HD-Charon"),
    ("Chirp 3 HD", "ja-JP-Chirp3-HD-Fenrir"),
    ("Chirp 3 HD", "ja-JP-Chirp3-HD-Orus"),
    ("Chirp 3 HD", "ja-JP-Chirp3-HD-Puck"),
    ("Neural2", "ja-JP-Neural2-B"),
    ("Neural2", "ja-JP-Neural2-C"),
    ("WaveNet", "ja-JP-Wavenet-A"),
    ("WaveNet", "ja-JP-Wavenet-D"),
]

GENDER = {"FEMALE": "女声", "MALE": "男声"}


def call(path, body=None):
    key = os.environ["GOOGLE_TTS_API_KEY"]
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"{API}/{path}",
        data=data,
        headers={"X-Goog-Api-Key": key, "Content-Type": "application/json"},
        method="POST" if data else "GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        msg = e.read().decode("utf-8", "replace")
        raise RuntimeError(f"HTTP {e.code}: {msg}") from None


def main(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    voices = call("voices?languageCode=ja-JP").get("voices", [])
    info = {v["name"]: v for v in voices}
    chirp_all = sorted(n for n in info if "Chirp3-HD" in n)
    print(f"ja-JP 可用声音 {len(info)} 个，其中 Chirp 3 HD {len(chirp_all)} 个")

    done, failed = [], []
    for tier, name in WANTED:
        if name not in info:
            print(f"跳过（不存在）：{name}")
            continue
        try:
            res = call("text:synthesize", {
                "input": {"text": TEXT},
                "voice": {"languageCode": "ja-JP", "name": name},
                "audioConfig": {"audioEncoding": "MP3"},
            })
        except RuntimeError as e:
            print(f"失败：{name} {e}")
            failed.append((tier, name, str(e)))
            continue
        fn = f"{name}.mp3"
        with open(os.path.join(out_dir, fn), "wb") as f:
            f.write(base64.b64decode(res["audioContent"]))
        g = GENDER.get(info[name].get("ssmlGender", ""), "")
        done.append((tier, name, g, fn))
        print(f"完成：{name}")

    rows = "\n".join(
        f'<div class="v"><b>{html.escape(n.replace("ja-JP-", ""))}</b>'
        f' <span>{html.escape(t)} · {g}</span>'
        f'<audio controls preload="none" src="{html.escape(fn)}"></audio></div>'
        for t, n, g, fn in done
    )
    more = "、".join(n.replace("ja-JP-Chirp3-HD-", "") for n in chirp_all)
    page = f"""<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>日语声音试听</title>
<style>body{{font-family:sans-serif;max-width:640px;margin:2em auto;padding:0 1em;line-height:1.6}}
.v{{margin:1.2em 0}}.v span{{color:#666;font-size:.9em}}audio{{width:100%;margin-top:.3em}}</style>
<h1>日语声音试听</h1>
<p>同一段文字，用不同声音念：</p><blockquote>{html.escape(TEXT)}</blockquote>
{rows}
<p style="color:#666;font-size:.9em">Chirp 3 HD 的日语声音还有：{html.escape(more)}</p>
</html>"""
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    if not done:
        sys.exit("一个声音也没生成成功")


if __name__ == "__main__":
    main(sys.argv[1])
