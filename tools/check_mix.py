"""发布前的第二道检查（不依赖混音时的检查）：看成品音频本身。

正文部分（片头收尾之后到片尾进来之前，去掉换段）如果没有音乐，人声句子之间的停顿就应该是真正的安静。
拿成品里正文的安静停顿数，和人声原件里同一段的停顿数比，少了很多就说明正文里混进了音乐。
同时看片头、每次换段、片尾这些时间段确实有声音。
用法：python tools/check_mix.py site/episodes.json site/ja/episodes.json
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from radio import music  # noqa: E402

bad = 0
for ej in sys.argv[1:]:
    root = os.path.dirname(ej)
    for e in json.load(open(ej, encoding="utf-8")):
        if not e.get("music"):
            continue
        p = e["music_plan"]
        mp3 = os.path.join(root, e["audio"])
        dur = music.duration(mp3)
        music_w = [(0, p["opening"][1])] + [(b, b + 3.6) for b in p["buttons"]] + [(p["ending"][0], dur)]
        in_music = lambda t: any(a - 0.2 <= t <= b + 0.2 for a, b in music_w)
        gaps = [(a, b) for a, b in music.silences(mp3, db=-60, d=0.2) if not in_music((a + b) / 2)]
        body_len = dur - sum(b - a for a, b in music_w)
        lv = music._levels(mp3, 0.5)
        starved = [name for name, (a, b) in [("片头", (0.5, 3.5))] + [(f"换段{i+1}", (x + 0.9, x + 1.8)) for i, x in enumerate(p["buttons"])]
                   + [("片尾", (p["ending"][1] - 12, p["ending"][1] - 8))] if max(lv[int(a / 0.5):int(b / 0.5) + 1] or [-120]) < -45]
        rate = len(gaps) / max(body_len / 60, 0.1)
        # 同样的标准量人声原件（开场之后、最后 30 秒之前）：成品正文的安静停顿不能比原件少太多
        v = os.path.join(root, e["voice"])
        vd = music.duration(v)
        v_from = p["opening"][1] - 8.0
        vg = [x for x in music.silences(v, db=-60, d=0.2) if v_from < x[0] < vd - 30]
        v_rate = len(vg) / max((vd - 30 - v_from) / 60, 0.1)
        # 片头、第一次换段、片尾各取一小段「只有一种音乐」的地方，成品的响度要和单独那一种音乐一样（差 1.5dB 以内），
        # 多了就是别的音乐叠进来了
        diffs = []
        for name, (a, b, want) in p.get("ref", {}).items():
            got = music.lufs(mp3, a, b - a)
            diffs.append((name, round(got - want, 1)))
        stacked = [f"{n} 差 {d:+}dB" for n, d in diffs if abs(d) > 1.5]
        ok = rate >= 0.85 * v_rate and not starved and not stacked and len(diffs) >= 2
        print("    对照：" + "，".join(f"{n} {d:+}dB" for n, d in diffs))
        bad += not ok
        print(f"{'OK ' if ok else 'NG '} {e['id']}: 正文 {body_len:.0f} 秒里有 {len(gaps)} 处完全安静的停顿（每分钟 {rate:.1f} 处，人声原件 {v_rate:.1f} 处）"
              f"；片头/换段/片尾{'都有声音' if not starved else '没声音：' + '、'.join(starved)}"
              + (f"；叠音：{'、'.join(stacked)}" if stacked else ""))
sys.exit(1 if bad else 0)
