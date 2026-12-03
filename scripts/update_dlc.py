"""DLC（アドオン）の一覧を取る。
対象: 全作品（体験版・サウンドトラック等は除く）。
朝の回: 格闘ゲームと data/dlc_targets.json の作品は毎回。ほかの作品は、まだ見ていない作品（新着）→確認が古い順に、
決めた時間（--minutes）まで巡回する（data/dlc_checked.json に確認した日を残す）。
夕方の回（--evening）はDLCがあると分かっている作品だけ、確認が古い順に時間まで取り直す（セール価格の反映用）。
ストアの「この作品のアドオン」の一覧を1秒間隔で順番に取り、data/dlc.json に保存する。"""
import argparse, json, re, time
from common import *

ap = argparse.ArgumentParser()
ap.add_argument("--evening", action="store_true")
ap.add_argument("--minutes", type=float, default=45, help="巡回に使う時間（分）")
args = ap.parse_args()

cat = load_jsonl("catalog.jsonl")
old = load_json("dlc.json", {})
DEMO = re.compile(r"体験版|デモ版|トライアル版|\bdemo\b|\bfree trial\b", re.I)
SKIP = re.compile(r"サウンドトラック|soundtrack|\bOST\b|アートブック|artbook", re.I)
checked = load_json("dlc_checked.json", {})
always = [i for i, r in cat.items() if "格闘" in (r.get("cat") or "") and not DEMO.search(r["t"])]
always += [i for i in load_json("dlc_targets.json", []) if i in cat and i not in always]
if args.evening:
    targets = sorted((i for i in old if i in cat), key=lambda i: old[i].get("at", ""))
else:
    aw = set(always)
    rest = [i for i, r in cat.items() if i not in aw and not DEMO.search(r["t"]) and not SKIP.search(r["t"])]
    rest.sort(key=lambda i: (i in checked, checked.get(i, "")))  # 未確認（新着）→確認が古い順
    targets = always + rest
DEADLINE = time.time() + args.minutes * 60

NAME_IN = re.compile(r"[「\"“]([^」\"”]{1,30})[」\"”]")
def contents(desc):
    """シーズンパスなどの説明文の「・〜」の行から、含まれるキャラ等の名前を拾う"""
    names = []
    for line in (desc or "").splitlines():
        if line.strip().startswith(("・", "-", "•")):
            names += [n for n in NAME_IN.findall(line) if n not in ("追加ステージ", "ゲーム本編")]
    return names

def addons(gid, sub):
    ct, n, items = "", 0, []
    while n < 80:  # 1ページ25件。DOAシリーズのようにコスチュームが千件を超える作品もある
        n += 1
        body = json.dumps({"Filters": "", "ReturnFilters": False, "ChannelKeyToBeUsedInResponse": "A",
                           "EncodedCT": ct, "ChannelId": "PRODUCTADDONS_" + gid}).encode()
        j = json.loads(http(BROWSE.format(loc="ja-JP"), body,
                            {"content-type": "application/json", "x-ms-api-version": "1.1", "ms-cv": f"hakodigDlc.{n}"}))
        ps = j.get("productSummaries") or []
        for p in ps:
            pr = ((p.get("specificPrices") or {}).get("purchaseable") or [{}])[0]
            off = round(pr.get("discountPercentage") or 0)
            end = sale_end(pr.get("endDateUtc") or "") if off else ""  # 日本時間の日付
            items.append([p["productId"], p.get("title") or "", pr.get("listPrice"), pr.get("msrp"), off, end])
            c = contents(p.get("description"))
            if c:
                sub[p["productId"]] = c  # このDLC（シーズンパス等）に含まれるもの
        ch = list((j.get("channels") or {"x": {}}).values())[0]
        ct = ch.get("encodedCT")
        time.sleep(1)
        more = False
        if ct and ps:
            try:
                more = json.loads(base64.b64decode(ct)).get("HasMore", False)
            except Exception:
                more = True
        if not more:
            return items
    return items

def bundled(gid):
    """このエディションに同梱されているもの（本編・シーズンパスなど）のID"""
    body = json.dumps({"Filters": "", "ReturnFilters": False, "ChannelKeyToBeUsedInResponse": "B",
                       "EncodedCT": "", "ChannelId": "INTHISBUNDLE_" + gid}).encode()
    j = json.loads(http(BROWSE.format(loc="ja-JP"), body,
                        {"content-type": "application/json", "x-ms-api-version": "1.1", "ms-cv": "hakodigBundle.1"}))
    time.sleep(1)
    return [p["productId"] for p in j.get("productSummaries") or []]

BUNDLE_CACHE = {}
def bundled_all(gid):
    """同梱されているものに加えて、同梱のシーズンパスなどに含まれる中身（キャラ等）も返す"""
    inc = bundled(gid)
    out = list(inc)
    for i in inc:
        if i == gid:
            continue
        if i not in BUNDLE_CACHE:
            try:
                BUNDLE_CACHE[i] = bundled(i)
            except Exception:
                BUNDLE_CACHE[i] = []
        out += [x for x in BUNDLE_CACHE[i] if x not in out]
    return out

T = today()
out = dict(old)
ok = 0
for n, gid in enumerate(targets):
    if time.time() > DEADLINE and (args.evening or n >= len(always)):
        break
    try:
        sub = {}
        items = addons(gid, sub)
    except Exception as e:
        print("dlc failed:", gid, e, flush=True)
        continue
    ok += 1
    checked[gid] = T
    if items:
        try:
            inc = bundled_all(gid)
        except Exception:
            inc = (old.get(gid) or {}).get("inc", [])
        out[gid] = {"at": T, "items": items, "inc": inc, "sub": sub}
    else:
        out.pop(gid, None)
# ストアから消えた作品は消す
out = {k: v for k, v in out.items() if k in cat}
save_json("dlc.json", dict(sorted(out.items())))
save_json("dlc_checked.json", dict(sorted((k, v) for k, v in checked.items() if k in cat)))
print(f"dlc: all titles checked at least once {sum(1 for i in cat if i in checked)}/{len(cat)}", flush=True)
print(f"dlc: checked {ok}/{len(targets)}, games with DLC {len(out)}, items {sum(len(v['items']) for v in out.values())}", flush=True)
