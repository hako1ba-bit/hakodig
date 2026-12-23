"""毎日: ストアの一覧を取り直し、作品の基本情報・価格・サブスク・Play Anywhere を更新する。
週1回: 北米ストアのタイトル（英語名での検索用）も取り直す。"""
import os
import re
from common import *

cat = load_jsonl("catalog.jsonl")
low = load_jsonl("low.jsonl")
meta = load_json("meta.json", {})
T = today()


def compact(p):
    ps = (p.get("specificPrices") or {}).get("purchaseable") or []
    pr = None
    if ps:
        b = min(ps, key=lambda c: c.get("listPrice", 0))
        end = b.get("endDateUtc") or ""
        end = sale_end(end) if b.get("discountPercentage", 0) > 0 else ""  # 日本時間の日付
        pr = [b.get("listPrice"), b.get("msrp"), round(b.get("discountPercentage", 0)), end]
    imgs = p.get("images") or {}
    img = (imgs.get("poster") or imgs.get("boxArt") or {}).get("url") or None
    if img and img.startswith(IMG_PREFIX):
        img = img[len(IMG_PREFIX):]
    # 発売日時は日本時間に直す（例 "2026-11-26T14:00:00Z" → 11/26 23:00）。時刻も持っておき、発売時刻を過ぎるまでは発売中にしない
    d, rt = jst_release(p.get("releaseDate"))
    # passMetadata には過去の参加履歴も残っている。外れた日（exitDateUTC）が過ぎたプランは除き、未来なら終了予定日として残す
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    gt = None
    gp, gx, gn = {PASS[k] for k in p.get("includedWithPassesProductIds") or [] if k in PASS}, {}, {}
    ge = []  # ゲームパスなどに入った日
    jst = lambda x: (datetime.datetime.fromisoformat(x.replace("Z", "+00:00")) + datetime.timedelta(hours=9)).date().isoformat()
    for k, m in (p.get("passMetadataByPassProductId") or {}).items():
        if k not in PASS:
            continue
        en = (m or {}).get("entryDateUTC") or ""
        if en > now:  # これから追加される（近日追加）
            gn[PASS[k]] = jst(en)
            jt = (datetime.datetime.fromisoformat(en.replace("Z", "+00:00")) + datetime.timedelta(hours=9)).strftime("%Y-%m-%d %H:%M")
            gt = min(gt or jt, jt)  # いちばん早い追加日時（日本時間）。ストアに発売日がない作品は、これを発売日として表示する
            gp.discard(PASS[k])
            continue
        ex = (m or {}).get("exitDateUTC") or ""
        if en and (not ex or ex > now) and PASS[k] not in ("EA Play", "Ubisoft+"):
            ge.append(jst(en))  # ゲームパス（EA Play・Ubisoft+ は除く）に入った日
        if not ex:
            gp.add(PASS[k])
        elif ex > now:
            gp.add(PASS[k])
            gx[PASS[k]] = jst(ex)
    return {"id": p["productId"], "t": p.get("title") or "", "pub": (p.get("publisherName") or "").strip(),
            "cat": (p.get("categories") or [""])[0], "d": d, **({"rt": rt} if rt else {}), "pl": p.get("availableOn") or [],
            "gp": sorted(gp, key=ORDER.index), "pr": pr, "img": img, "rc": p.get("ratingCount") or 0, **({"gx": gx} if gx else {}), **({"gn": gn} if gn else {}), **({"gt": gt} if gn and gt else {}),
            **({"ge": min(ge)} if ge else {}),
            **({"big": 1} if (p.get("maxInstallSize") or 0) >= 1_000_000_000 else {})}


# 1. 全作品の一覧（発売日の新しい順）
fresh = {}
# 2026-12-19：ストアの一覧が毎回同じところ（取り始めて約10分、全体の3分の1ほど）で HTTP 500 を返し続け、
# 朝の更新が4回止まった（特定のページが壊れているとみられる）。止まったら、並び順を変えて残りを取る。
# 壊れたページの作品だけ取れないが、取れなかった作品は「一覧から消えた作品」の扱い（下の5。前の情報を残す）になる
total, done = None, False
for k, (sort, tries) in enumerate((("ReleaseDate desc", 6), ("Title Asc", 4), ("Title Desc", 4))):
    before = len(fresh)
    try:
        for n, (ps, ch) in enumerate(browse(sort=sort, tag="hakosearchList" if k == 0 else f"hakosearchList{k}", tries=tries), 1):
            total = ch.get("totalItems") or total
            for p in ps:
                fresh.setdefault(p["productId"], compact(p))
            if n % 50 == 0:
                print(f"  {sort}: {n} pages, {len(fresh)} items", flush=True)
        done = True
    except RuntimeError as e:
        print(f"list stopped ({sort}): {e} -> {len(fresh) - before} items in this pass", flush=True)
    if done or (total and len(fresh) >= 0.995 * total):
        break
print("list:", len(fresh), "/ store says", total, "" if done else "(一部取れず)", flush=True)
if not fresh:
    raise SystemExit("一覧が1本も取れなかった")

# 1b. 体験版（一覧には載らないので、ストア検索で集める）
DEMO = re.compile(r"体験版|デモ版|トライアル版|\bdemo\b|\bfree trial\b", re.I)
nd = 0
for q in ("体験版", "demo", "デモ", "trial"):
    try:
        for ps in search(q, tag="hakodigDemo"):
            for p in ps:
                if DEMO.search(p.get("title") or "") and p["productId"] not in fresh:
                    fresh[p["productId"]] = compact(p); nd += 1
    except Exception as e:
        print("demo search failed:", q, e, flush=True)
print("demos added:", nd, flush=True)

# 2. サブスク（一覧の情報に含まれないものを補う）
for sid, name in PASS.items():
    # 2026-12-19：一覧の壊れたページに当たって止まることがある。止まったらそのプランは前回の印を残す（外れたことにしない）
    try:
        ids = browse_ids({"IncludedInSubscription": {"id": "IncludedInSubscription", "choices": [{"id": sid}]}}, "hakosearchSub")
    except RuntimeError as e:
        ids = {i for i, r in cat.items() if name in (r.get("gp") or [])}
        print(f"sub {name} stopped: {e} -> 前回の {len(ids)} 本を使う", flush=True)
    for i in ids:
        if i in fresh and name not in fresh[i]["gp"]:
            fresh[i]["gp"] = sorted(fresh[i]["gp"] + [name], key=ORDER.index)
    print(f"sub {name}: {len(ids)}", flush=True)

# 2b. ゲームパスの「まもなく終了」（ストアの作品データより先に、ゲームパス専用の一覧に載る。終了日は載っていない）
LEAVING = {"393f05bf-e596-4ef6-9487-6d4fa0eab987": ["Premium", "Ultimate"],  # 本体
           "cc7fc951-d00f-410e-9e02-5e4628e04163": ["PC Game Pass"]}          # PC
for sid, tiers in LEAVING.items():
    try:
        lst = json.loads(http(f"https://catalog.gamepass.com/sigls/v2?id={sid}&language=ja-jp&market=JP"))
        ids = [x["id"] for x in lst if "id" in x]
    except Exception as e:
        print("leaving list failed:", sid, e, flush=True)
        continue
    for i in ids:
        if i in fresh:
            lv = set(fresh[i].get("lv", [])) | {t for t in tiers if t in fresh[i]["gp"]}
            if lv:
                fresh[i]["lv"] = sorted(lv, key=ORDER.index)
    print("leaving soon:", len(ids), flush=True)

# 3. Play Anywhere 対応
try:
    xpa = browse_ids({"PlayWith": {"id": "PlayWith", "choices": [{"id": "XboxPlayAnywhere"}]}}, "hakosearchXPA")
except RuntimeError as e:  # 止まったら前回の対応を残す（2026-12-19）
    xpa = {i for i, r in cat.items() if r.get("xpa")}
    print("play anywhere stopped:", e, "-> 前回の", len(xpa), "本を使う", flush=True)
for i in xpa:
    if i in fresh:
        fresh[i]["xpa"] = 1
print("play anywhere:", len(xpa), flush=True)

# 4. 北米ストアのタイトル（7日に1回）
en_old = {k: v["e"] for k, v in cat.items() if v.get("e")}
if meta.get("en_at", "") <= today(-7):
    en = {}
    try:
        for ps, ch in browse(loc="en-US", tag="hakosearchEn"):
            for p in ps:
                en[p["productId"]] = p.get("title") or ""
        print("en-US titles:", len(en), flush=True)
        en_old = {i: t for i, t in en.items() if t}
        meta["en_at"] = T
    except RuntimeError as e:  # 止まったら前回の英語名のまま、次の回にやり直す（2026-12-19）
        print("en-US stopped:", e, flush=True)
for i, r in fresh.items():
    e = en_old.get(i)
    if e and e.strip().lower() != r["t"].strip().lower():
        r["e"] = e

# 5. 一覧から消えた作品は、見つからなくなった日（gone）から14日たったら、ストアページを確かめて消す（2026-12-23 直す）。
# それまでは更新の回数（miss）で14回＝1日2回の更新で約7日で消していた。Die in the Dungeon（12/24 23:00 発売）のように
# ストアの一覧に載らない作品もあるので、消す前にページを見て、入手できる作品・これから発売の作品・ページが読めないときは残す
partial = len(fresh) < 0.8 * len(cat)
checked, kept, dropped = 0, [], []
for i, old in cat.items():
    if i in fresh:
        continue
    if partial:
        fresh[i] = old
        continue
    r = dict(old, miss=old.get("miss", 0) + 1)
    r.setdefault("gone", today())
    if r["gone"] > today(-14):
        fresh[i] = r
        continue
    if checked >= 150:  # 1回にページを見に行くのは150本まで（残りは消さずに次の回）
        fresh[i] = r
        continue
    checked += 1
    stt = store_status(i)
    time.sleep(1)
    if stt == "gone":
        dropped.append(r["t"])
    else:
        fresh[i] = r
        kept.append(f"{r['t']}（{stt}）")
if kept or dropped:
    print(f"一覧から消えて14日：残す {len(kept)} 本", "、".join(kept[:10]), f"／消す {len(dropped)} 本", "、".join(dropped[:10]), flush=True)
# 一覧が途中で止まった回は、この回に取れなかった作品を記録する（2026-12-19 ナヴェさんの指示「読み取れないページはスキップしていい、
# スキップしたゲームと記録は残しておいて」）。data/list_skipped.json に最新30回分。取れなかった作品はストアから消えた作品と区別できないので、
# この回で新しく見つからなくなった作品（前回は一覧にあった＝miss が1になった）を記録する
if not done:
    sk = [{"id": i, "t": r["t"]} for i, r in fresh.items() if r.get("miss") == 1]
    log = load_json("list_skipped.json", [])
    log.insert(0, {"at": jst_now().strftime("%Y-%m-%d %H:%M"), "got": len(fresh) - sum(1 for r in fresh.values() if r.get("miss")),
                   "store": total, "skipped": sk})
    save_json("list_skipped.json", log[:30])
    print(f"list skipped: {len(sk)} items ->", ", ".join(x["t"] for x in sk[:30]), flush=True)
for i, r in fresh.items():
    if i not in cat:
        r["new"] = T  # ハコサーチに登録された日
    elif cat[i].get("new"):
        r["new"] = cat[i]["new"]

# 5b. セールの開始日（ストアには載っていないので、ハコディグが初めてセールを見つけた日を data/sale_start.json に記録する）
on_sale = lambda r: bool(r and r.get("pr") and (r["pr"][2] or 0) > 0)
# 同じ日の2回目以降の更新で見つけたものは日付の後ろに b, c, d… を付ける（同じ日の中で、あとから始まったセールを上に並べるため）
ss_old = load_json("sale_start.json", {})
used = sorted(v[10:] for v in ss_old.values() if v[:10] == T)
mark = T if not used else T + (chr(ord(max(used) or "a") + 1))
ss, ss_new = {}, set()
for i, r in fresh.items():
    if not on_sale(r):
        continue
    if i in ss_old:
        ss[i] = ss_old[i]
    elif on_sale(cat.get(i)):
        ss[i] = "0000"  # 前回からセール中で開始日が分からないもの
    else:
        ss[i] = mark; ss_new.add(i)
save_json("sale_start.json", dict(sorted(ss.items())))

GPS = ("Essential", "Premium", "Ultimate", "PC Game Pass")
# 5b1. ゲームパスに入った日は最初の日をキープする（2026-12-04 決定）。ストアは入った日を書き換えることがあり（スカル アンド ボーンズ：11/9→11/20→12/3）、
#      あとから別のプラン（Premium など）に追加されても日付は変えない。ゲームパスから完全に外れたら記録を消し、また入ったらその日を使う
for i, r in fresh.items():
    o = cat.get(i) or {}
    if o.get("ge") and any(x in GPS for x in o.get("gp") or []) and any(x in GPS for x in r.get("gp") or []):
        r["ge"] = min(o["ge"], r["ge"]) if r.get("ge") else o["ge"]

# 5b2. ゲームパスに入った日がストアのデータにない作品（ARC Raiders など）は、ハコディグが初めてゲームパスを見つけた日を使う（data/gp_seen.json）
gs_old = load_json("gp_seen.json", {})
gs = {}
for i, r in fresh.items():
    if r.get("ge") or not any(x in GPS for x in r.get("gp") or []):
        continue
    if i in gs_old:
        gs[i] = gs_old[i]
    elif not any(x in GPS for x in (cat.get(i) or {}).get("gp") or []) and i in cat:
        gs[i] = T  # 前回はゲームパスになかった → 今日入った
    else:
        continue  # 前からゲームパスにあって入った日が分からないものは付けない
    r["ge"] = gs[i]
save_json("gp_seen.json", dict(sorted(gs.items())))

# 5c. ハコディグに初めて載った日時（同じ発売日の作品は、あとから載ったものを上に並べるため）。14日たったら消す（最初に読むデータを増やしすぎない）
now_jst = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=9)).strftime("%Y-%m-%d %H:%M")
fs = {i: t for i, t in load_json("first_seen.json", {}).items() if i in fresh and t[:10] >= today(-14)}
for i in fresh:
    if i not in cat and i not in fs:
        fs[i] = now_jst
save_json("first_seen.json", dict(sorted(fs.items())))

# 6. 価格の記録（ハコサーチの記録上の最安値）
for i, r in fresh.items():
    pr = r.get("pr")
    if pr and pr[0] and pr[0] > 0 and (i not in low or pr[0] < low[i]["p"]):
        low[i] = {"id": i, "p": pr[0], "d": T}

save_jsonl("catalog.jsonl", fresh)
save_jsonl("low.jsonl", low)
meta["list_at"] = T
if os.environ.get("SLOT") in ("morning", "evening"):
    meta[os.environ["SLOT"] + "_at"] = T  # その回（朝・夕方）の更新が済んだ印
meta["list_t"] = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=9)).strftime("%H:%M")  # 日本時間
meta["count"] = len(fresh)
# 6c. 大型セールの公式ページ（big_sales.json の channel）に載っている作品。セール期間中だけ取る
bs_ids = {}
for b in load_json("big_sales.json", {}).get("sales", []):
    if b.get("channel") and b.get("last", "9999") >= T:
        try:
            bs_ids[b["channel"]] = sorted(set(channel_ids(b["channel"])))
            print(b["channel"], len(bs_ids[b["channel"]]), "件")
        except Exception as e:
            print("公式ページの取得に失敗", b["channel"], e)
            bs_ids[b["channel"]] = load_json("big_sale_ids.json", {}).get(b["channel"], [])
save_json("big_sale_ids.json", bs_ids)

save_json("meta.json", meta)

# 7. 「最新のアップデート」用の記録（今回の更新で増えたもの）
DEMO_T = re.compile(r"体験版|デモ版|トライアル版|\bdemo\b|\bfree trial\b", re.I)
GPT = {"Essential", "Premium", "Ultimate", "PC Game Pass"}
new_ids = [i for i in fresh if i not in cat]
n_new = sum(1 for i in new_ids if not DEMO_T.search(fresh[i]["t"]))
# 体験版は、その日に配信された（配信日が昨日〜今日の）ものだけタイトル付きで書く（2026-12-15 ナヴェさんの決定）。
# 前から配信されていた体験版が今になって載ったもの・配信日のないもの・配信前のものは書かない（体験版タブには遊べるものだけ出る）
new_demos = [i for i in new_ids if DEMO_T.search(fresh[i]["t"]) and today(-1) <= (fresh[i].get("d") or "")[:10] <= today()]
n_demo = len(new_demos)
n_sale = len(ss_new)
# ゲームパス：初めて入った作品と、前からほかのプランに入っていて対象プランが増えた作品を分けて書く
# （2026-12-09。Ultimate に入っていたユービーアイソフトの作品に PC Game Pass が加わったのを「6本追加」と書き、新しく入ったように読めたため）
n_gp, widened = 0, {}
for i, r in fresh.items():
    if i not in cat:
        continue
    before, after = set(cat[i].get("gp", [])) & GPT, set(r.get("gp", [])) & GPT
    if not after - before:
        continue
    if before:
        k = "・".join(p for p in ["Essential", "Premium", "Ultimate", "PC Game Pass"] if p in after - before)
        widened[k] = widened.get(k, 0) + 1
    else:
        n_gp += 1
parts = [f"新しい作品を{n_new}本追加" if n_new else "", f"体験版 {n_demo}本：" + "、".join(fresh[i]["t"] for i in new_demos[:5]) + (f" ほか{n_demo - 5}本" if n_demo > 5 else "") if n_demo else "",
         f"セール開始 {n_sale}本" if n_sale else "", f"ゲームパスに{n_gp}本追加" if n_gp else ""]
parts += [f"ほかのプランに入っていた{n}本が {k} にも追加" for k, n in widened.items()]
parts = [x for x in parts if x]
if parts:
    log = load_json("changelog.json", [])
    log.insert(0, {"at": f'{T} {meta["list_t"]}', "text": "、".join(parts)})
    save_json("changelog.json", log[:60])
print("changelog:", parts, flush=True)
print("saved catalog:", len(fresh), "partial" if partial else "", flush=True)
