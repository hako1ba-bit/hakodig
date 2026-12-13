"""本編に「無料体験版（トライアル）」が付いている作品を、Xboxアプリと同じ商品データベース（displaycatalog）で調べる。
ウェブストアのページには出ないが、本体・Xboxアプリのストアでは「無料体験版」として遊べる（例：AKIBA LOST）。
結果は data/trials.json {作品ID: 1}（体験できる時間は表示しない）。build.py が体験版タブに入れる（tr）。
毎朝は新しく載った作品だけ、日曜の朝と trials.json がないときは全作品を調べる。"""
import datetime
import json
import os
import sys
from common import http, load_json, save_json, load_jsonl, STORE, preloaded

DC = "https://displaycatalog.mp.microsoft.com/v7.0/products?bigIds={ids}&market=JP&languages=ja-jp"


def on_store(gid, sku):
    """ウェブストアのページと照らし合わせる：そのページの販売情報に、体験版の SKU が「手に入れる（Purchase）」付きで載っているときだけ True。
    データベースの印だけではタグを付けない（2026-12-03 の失敗から）。"""
    try:
        st = preloaded(http(STORE.format(loc="ja-JP", id=gid)).decode("utf-8", "replace")) or {}
    except Exception:
        return False
    av = ((st.get("core2") or {}).get("products") or {}).get("availabilitySummaries") or {}
    for x in ((av.get(gid) or {}).get(sku) or {}).values():
        if "Purchase" in (x.get("actions") or []):
            return True
    return False


def main():
    cat = load_jsonl("catalog.jsonl")
    old = load_json("trials.json", None)
    jst = datetime.datetime.utcnow() + datetime.timedelta(hours=9)
    # 全作品を調べるのは、初回（trials.json がない）・日曜・--full のときだけ。ほかは新着だけ
    # （2026-12-13 まで「5本未満なら初回扱い」で、安全装置で1本のまま止まっているため毎回1万6千本を調べていた。1回14分）
    full = old is None or jst.weekday() == 6 or "--full" in sys.argv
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
                if pr.get("IsTrial") and buy and on_store(p["ProductId"], (a.get("Sku") or {}).get("SkuId")):
                    # 公開の日時（日本時間）。もともと公開済みなら 1。まだ先なら "YYYY-MM-DD HH:MM"（その時刻を過ぎたら表示）
                    st = min((x.get("Conditions") or {}).get("StartDate") or "" for x in buy)
                    try:
                        t = datetime.datetime.fromisoformat(st[:19]) + datetime.timedelta(hours=9)
                        out[p["ProductId"]] = t.strftime("%Y-%m-%d %H:%M") if t.year > 2000 else 1
                    except ValueError:
                        out[p["ProductId"]] = 1
                    break
    # 新しく見つかった作品は自動では載せない（2026-12-14 ナヴェさんの決定）。サインアウトした公式ストアの画面と照らし合わせて、
    # 人が確かめてから trials.json に手で入れる。見つかった分は確かめる用の trials_check.json（サイトには使わない）に書くだけ。
    # （12/13 の修正で平日は新着だけを調べるようになり、安全装置に掛からず Schedule I・No Ghosts に印が自動で付いたため）
    # すでに載っている作品は、この回で無料体験版が見つからなかったら外す（取れなかった回の分は上で前の結果を残している）
    found = dict(out)
    new = {k: v for k, v in found.items() if k not in (old or {})}
    keep = {k: v for k, v in found.items() if k in (old or {})}
    if not full:  # 新着だけ調べた回は、調べていない作品の結果をそのまま残す
        keep.update({k: v for k, v in (old or {}).items() if k not in todo})
    if new:
        chk = load_json("trials_check.json", {})
        chk.update(new)
        save_json("trials_check.json", dict(sorted(chk.items())))
        print(f"::warning::無料体験版の候補が {len(new)} 本見つかった（自動では載せない。trials_check.json に追加）")
    save_json("trials.json", dict(sorted(keep.items())))
    print(f"無料体験版：{len(keep)}本（{'全作品' if full else '新着'} {len(todo)}本を確認、新しい候補 {len(new)} 本、失敗 {failed} 回）")


if __name__ == "__main__":
    main()
