"""発売日がWebストアのデータに入っていない「発売予定」の作品だけ、Xboxアプリと同じ商品データベース
（displaycatalog）から発売日を補う。結果は data/release_dates.json {作品ID: "YYYY-MM-DD"（日本時間）}。
build.py は、ストアのデータに発売日がないときだけこれを使う。"""
import datetime
import json
import time
from common import http, load_json, save_json, load_jsonl

DC = "https://displaycatalog.mp.microsoft.com/v7.0/products?bigIds={ids}&market=JP&languages=ja-jp"


def jst_date(s):
    """日本時間の "YYYY-MM-DD HH:MM"（並べ替えでいちばん早い日時を選べる）"""
    try:
        t = datetime.datetime.fromisoformat(s[:19]) + datetime.timedelta(hours=9)
    except ValueError:
        return None
    d = t.strftime("%Y-%m-%d %H:%M")
    return d if "2000" < d < "2100" else None  # 未定のときの仮の日付（2100年など）は使わない


def preorder_open(po, now):
    """予約の発売日時がまだ来ていない（未定の仮の日付 2100年なども含む）"""
    try:
        t = datetime.datetime.fromisoformat(po[:19]) + datetime.timedelta(hours=9)
    except ValueError:
        return True
    return t.strftime("%Y-%m-%d %H:%M") > now


def main():
    cat = list(load_jsonl("catalog.jsonl").values())
    # 発売日がない作品。価格があっても調べる（予約注文が始まると価格が付く。2026-12-17 Into the Dead: Our Darkest Days が
    # 予約開始で価格が付き、価格を「発売済みの目印」にして発売中・お気に入りに「発売されました」と出た）。価格のある分は40本ほど
    todo = [r["id"] for r in cat if not r.get("d")]
    old = load_json("release_dates.json", {})
    out = {}
    pre = set()  # 予約注文中（予約の販売があり、発売日時が先か未定）。build.py で発売予定にする → data/preorder.json
    old_pre = set(load_json("preorder.json", []))
    now = (datetime.datetime.utcnow() + datetime.timedelta(hours=9)).strftime("%Y-%m-%d %H:%M")
    times = load_json("app_times.json", {})  # アプリ側の発売日時（日本時間）。ストアの発売日時と比べるために残しておく
    for i in range(0, len(todo), 20):
        ids = todo[i:i + 20]
        try:
            j = json.loads(http(DC.format(ids=",".join(ids)), tries=2))
        except Exception as e:
            print("取得に失敗", e)
            out.update({k: old[k] for k in ids if k in old})
            pre.update(k for k in ids if k in old_pre)
            continue
        for p in j.get("Products") or []:
            ds = []
            for m in p.get("MarketProperties") or []:
                ds.append(jst_date(m.get("OriginalReleaseDate") or ""))
            for a in p.get("DisplaySkuAvailabilities") or []:
                for av in a.get("Availabilities") or []:
                    po = (av.get("Properties") or {}).get("PreOrderReleaseDate")
                    ds.append(jst_date(po or ""))
                    if po and "Purchase" in (av.get("Actions") or []) and preorder_open(po, now):
                        pre.add(p["ProductId"])
            ds = sorted(x for x in ds if x)
            if ds:
                out[p["ProductId"]] = ds[0][:10]
                times[p["ProductId"]] = ds[0]
        time.sleep(0.5)
    save_json("release_dates.json", dict(sorted(out.items())))
    if len(pre) > max(30, len(old_pre) + 20):  # 安全装置：想定外に多いときは前回のまま（CLAUDE.md「新しい判定を入れるときの確認」）
        print("予約注文中が多すぎるので保存しない", len(pre))
        pre = old_pre
    save_json("preorder.json", sorted(pre))
    print("予約注文中（発売日がない作品のうち）", len(pre), "本")
    # アプリ側の日時と、あとからストアに入った日時を比べて記録する（CLAUDE.md「発売中・発売予定の分け方」）
    det = load_jsonl("details.jsonl")
    cmp = load_json("time_compare.json", {})
    by_id = {r["id"]: r for r in cat}
    for k, app in times.items():
        r, dt = by_id.get(k) or {}, det.get(k) or {}
        sd, srt = (r.get("d"), r.get("rt")) if r.get("d") else (dt.get("d"), dt.get("rt"))
        # 比べるのは、ストアに時刻まで入った新しい作品だけ（古い作品や時刻のない日付は比べても意味がない）
        if sd and srt and app >= "2026-11-27" and k not in cmp:
            store = f"{sd} {srt}"
            cmp[k] = {"t": r.get("t", ""), "app": app, "store": store, "same": app == store}
    save_json("app_times.json", dict(sorted(times.items())))
    save_json("time_compare.json", cmp)
    diff = [v for v in cmp.values() if not v["same"]]
    print("アプリとストアの発売日時の比較", len(cmp), "本、ずれ", len(diff), "本", *[f"{v['t']} アプリ{v['app']} ストア{v['store']}" for v in diff[-5:]], sep="\n  ")
    print("発売日を補った作品", len(out), "/", len(todo))


if __name__ == "__main__":
    main()
