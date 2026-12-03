"""本編に「無料体験版（トライアル）」が付いている作品を、Xboxアプリと同じ商品データベース（displaycatalog）で調べる。
ウェブストアのページには出ないが、本体・Xboxアプリのストアでは「無料体験版」として遊べる（例：AKIBA LOST）。
結果は data/trials.json {作品ID: 1}（体験できる時間は表示しない）。build.py が体験版タブに入れる（tr）。
毎朝は新しく載った作品だけ、日曜の朝と trials.json がないときは全作品を調べる。"""
import datetime
import json
import os
import sys
from common import http, load_json, save_json, load_jsonl

DC = "https://displaycatalog.mp.microsoft.com/v7.0/products?bigIds={ids}&market=JP&languages=ja-jp"


def main():
    cat = load_jsonl("catalog.jsonl")
    old = load_json("trials.json", None)
    jst = datetime.datetime.utcnow() + datetime.timedelta(hours=9)
    full = old is None or len(old) < 5 or jst.weekday() == 6 or "--full" in sys.argv  # 初回（まだほとんど調べていない）も全作品
    if full:
        todo = list(cat)
    else:
        fs = load_json("first_seen.json", {})
        todo = [i for i in cat if i in fs]
    out = {} if full else dict(old)
    for k in todo:
        out.pop(k, None)
    failed = 0
    for i in range(0, len(todo), 20):
        ids = todo[i:i + 20]
        try:
            j = json.loads(http(DC.format(ids=",".join(ids)), tries=2))
        except Exception as e:
            failed += 1
            if old:
                out.update({k: old[k] for k in ids if k in old})  # 取れなかった分は前の結果を残す
            continue
        for p in j.get("Products") or []:
            for a in p.get("DisplaySkuAvailabilities") or []:
                pr = (a.get("Sku") or {}).get("Properties") or {}
                # 無料体験版の印（IsTrial）は多くの作品に付いているが、ストアで手に入れられる（Purchase できる）ものだけが本当の無料体験版
                buy = [x for x in a.get("Availabilities") or [] if "Purchase" in (x.get("Actions") or [])]
                if pr.get("IsTrial") and buy:
                    # 公開の日時（日本時間）。もともと公開済みなら 1。まだ先なら "YYYY-MM-DD HH:MM"（その時刻を過ぎたら表示）
                    st = min((x.get("Conditions") or {}).get("StartDate") or "" for x in buy)
                    try:
                        t = datetime.datetime.fromisoformat(st[:19]) + datetime.timedelta(hours=9)
                        out[p["ProductId"]] = t.strftime("%Y-%m-%d %H:%M") if t.year > 2000 else 1
                    except ValueError:
                        out[p["ProductId"]] = 1
                    break
    save_json("trials.json", dict(sorted(out.items())))
    print(f"無料体験版：{len(out)}本（{'全作品' if full else '新着'} {len(todo)}本を確認、失敗 {failed} 回）")


if __name__ == "__main__":
    main()
