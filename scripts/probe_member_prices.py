"""試し（1回だけ。2026-12-09）：Game Pass 会員向けの価格が displaycatalog に入っているかを調べる。
データは保存しない。結果はログと probe_out/ に出し、GitHub Actions の成果物として残す。
対象：Sinking City 2 の3つの版（デラックス版だけ会員35%オフ）＋ゲームパス対象の作品＋ほかの作品から、合わせて約400本。"""
import json, os, random, sys
from common import *

DC = "https://displaycatalog.mp.microsoft.com/v7.0/products?bigIds={ids}&market=JP&languages=ja-jp"
cat = load_jsonl("catalog.jsonl")
random.seed(1209)
must = ["9NR82BK0XP4F", "9NFPC1Z6HSN4", "9NLKS8N2NJC5"]
gp = [i for i, r in cat.items() if r.get("gp") and i not in must]
other = [i for i, r in cat.items() if not r.get("gp") and r.get("pr") and i not in must]
todo = must + random.sample(gp, min(200, len(gp))) + random.sample(other, min(200, len(other)))
os.makedirs("probe_out", exist_ok=True)

found, keys, dump = [], set(), {}
for i in range(0, len(todo), 20):
    ids = todo[i:i + 20]
    j = json.loads(http(DC.format(ids=",".join(ids)), tries=2))
    for p in j.get("Products") or []:
        pid = p["ProductId"]
        title = ((p.get("LocalizedProperties") or [{}])[0]).get("ProductTitle")
        rows = []
        for a in p.get("DisplaySkuAvailabilities") or []:
            for av in a.get("Availabilities") or []:
                if "Purchase" not in (av.get("Actions") or []):
                    continue
                keys.update(av.keys())
                price = ((av.get("OrderManagementData") or {}).get("Price") or {})
                cond = av.get("Conditions") or {}
                rows.append({
                    "sku": (a.get("Sku") or {}).get("SkuId"), "av": av.get("AvailabilityId"),
                    "list": price.get("ListPrice"), "msrp": price.get("MSRP"),
                    "start": cond.get("StartDate"), "end": cond.get("EndDate"),
                    "remediation": av.get("RemediationRequired"), "remediations": av.get("Remediations"),
                    "affirmations": av.get("Affirmations"), "eligibility": (av.get("Properties") or {}).get("EligibilityInfo") or av.get("EligibilityInfo"),
                    "props": av.get("Properties"),
                })
        if pid in must:
            dump[pid] = p
        # 会員向けらしい価格：Remediation が必要、または同じ作品の中でほかより安い購入の選択肢がある
        member = [r for r in rows if r["remediation"] or r["remediations"] or r["affirmations"]]
        if member:
            found.append({"id": pid, "title": title, "rows": rows})
        print(pid, (title or "")[:40], "購入の選択肢", len(rows), "会員向けらしいもの", len(member),
              [(r["list"], r["msrp"], r["end"], bool(r["remediation"])) for r in rows][:4])

json.dump(found, open("probe_out/member_prices.json", "w"), ensure_ascii=False, indent=1)
json.dump(dump, open("probe_out/sinking_city_2_raw.json", "w"), ensure_ascii=False, indent=1)
print("::notice::調べた", len(todo), "本／会員向けらしい価格がある", len(found), "本")
print("availability のキー:", sorted(keys))

# 内訳（成果物を手元に落とせないので、ログに出す）
import collections
print("=== デラックス版の会員向けの選択肢（そのまま）===")
for r in next(x for x in found if x["id"] == "9NR82BK0XP4F")["rows"]:
    if r["remediation"]:
        print(json.dumps({k: r[k] for k in ("list", "msrp", "start", "end", "remediations", "affirmations", "eligibility")}, ensure_ascii=False)[:1200]); break
kind = collections.Counter(); samples = collections.defaultdict(list)
for p in found:
    norm = [r["list"] for r in p["rows"] if not r["remediation"] and r["list"] is not None]
    n = min(norm) if norm else None
    for r in p["rows"]:
        if not r["remediation"]:
            continue
        rem = ",".join(sorted({str(x.get("BigId") or x.get("Id") or x.get("Type") or x) for x in (r["remediations"] or [])}))[:60]
        rel = "安い" if n is not None and r["list"] is not None and r["list"] < n else ("同じ" if n == r["list"] else "通常価格なし" if n is None else "高い")
        kind[(rem, rel)] += 1
        if len(samples[(rem, rel)]) < 3:
            samples[(rem, rel)].append(f'{p["title"][:30]} {r["list"]}/{r["msrp"]} 通常{n} 終了{(r["end"] or "")[:10]}')
for k, v in kind.most_common(20):
    print(v, k, samples[k])
print("会員価格の方が安い作品:", len({p["id"] for p in found if any(r["remediation"] and r["list"] is not None and [x["list"] for x in p["rows"] if not x["remediation"]] and r["list"] < min(x["list"] for x in p["rows"] if not x["remediation"]) for r in p["rows"])}))
