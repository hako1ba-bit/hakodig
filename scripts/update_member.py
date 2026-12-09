"""毎回: Game Pass・EA Play・Ubisoft+ の会員向けセール（会員だけに出る価格）を、Xboxアプリと同じ商品データベース（displaycatalog）で調べる。
（2026-12-09〜。毎日使う一覧のAPIには会員価格が入っていない。ストアでサインインした会員にだけ出る価格）

displaycatalog の購入の選択肢（Purchase）のうち、RemediationRequired（会員であることが必要）が付き、
有料で通常の価格より安いものを会員セールとする。0円の選択肢は「サブスクで遊べる」印なのでセールではない。
→ data/member.json {作品ID: [会員価格, 通常価格, 割引率, 終了(日本時間 "YYYY-MM-DD HH:MM"、終了日がなければ ""), 開始(日本時間), 対象プラン]}
開始・終了の判定はページを開いたときの日本時間で行う（src/template.html の memberSale）。"""
import datetime, json, sys
from common import *

DC = "https://displaycatalog.mp.microsoft.com/v7.0/products?bigIds={ids}&market=JP&languages=ja-jp"
# 会員の種類（Remediations の BigId）→ 表示名。ストアのサブスクID（common.py の PASS）と同じ。本体用 Game Pass は一覧の絞り込みにはないが会員価格には出る
PLAN = {"CFQ7TTC0K5DJ": "Essential以上", "CFQ7TTC0P85B": "Premium", "CFQ7TTC0KHS0": "Ultimate", "CFQ7TTC0K6L8": "本体用 Game Pass",
        "CFQ7TTC0KGQ8": "PC Game Pass", "CFQ7TTC0K5DH": "EA Play", "CFQ7TTBZT8K1": "Ubisoft+", "CFQ7TTBZT8LN": "Ubisoft+", "CFQ7TTC0QH5H": "Ubisoft+"}
ORDER_P = ["Essential以上", "Premium", "Ultimate", "本体用 Game Pass", "PC Game Pass", "EA Play", "Ubisoft+", "会員"]


def jst(s):
    """"2026-12-15T09:59:59.0000000Z" → "2026-12-15 18:59"（日本時間）。2098年より先（実質終わりなし）は "" """
    if not s or s[:4] >= "2098":
        return ""
    t = datetime.datetime.fromisoformat(s[:19]) + datetime.timedelta(hours=9)
    return t.strftime("%Y-%m-%d %H:%M")


def member_of(p, now):
    """1作品の会員セール。なければ None"""
    normal, member = [], []
    for a in p.get("DisplaySkuAvailabilities") or []:
        for av in a.get("Availabilities") or []:
            if "Purchase" not in (av.get("Actions") or []):
                continue
            c = av.get("Conditions") or {}
            if (c.get("StartDate") or "")[:19] > now or (c.get("EndDate") or "9999")[:19] < now:
                continue  # 今は有効でない選択肢
            pr = (av.get("OrderManagementData") or {}).get("Price") or {}
            lp = pr.get("ListPrice")
            if lp is None:
                continue
            if av.get("RemediationRequired"):
                plans = {PLAN.get(r.get("BigId"), "会員") for r in av.get("Remediations") or []} or {"会員"}
                member.append((lp, plans, c))
            else:
                normal.append((lp, pr.get("MSRP")))
    if not normal or not member:
        return None
    base = min(x[0] for x in normal)
    paid = [m for m in member if 0 < m[0] < base]
    if not paid:
        return None
    best = min(m[0] for m in paid)
    rows = [m for m in paid if m[0] == best]
    plans = set().union(*(m[1] for m in rows))
    end = max((jst(m[2].get("EndDate")) for m in rows), key=lambda e: e or "9999")
    start = min(jst(m[2].get("StartDate")) or "2000-01-01 00:00" for m in rows)
    return [best, base, round(100 - best * 100 / base), end, start, "・".join(p for p in ORDER_P if p in plans)]


def main():
    cat = load_jsonl("catalog.jsonl")
    old = load_json("member.json", None)
    now = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")
    todo = list(cat)
    out, failed = {}, 0
    for i in range(0, len(todo), 20):
        ids = todo[i:i + 20]
        try:
            j = json.loads(http(DC.format(ids=",".join(ids)), tries=2))
        except Exception:
            failed += 1
            if old:
                out.update({k: old[k] for k in ids if k in old})  # 取れなかった分は前の結果を残す
            continue
        for p in j.get("Products") or []:
            m = member_of(p, now)
            if m:
                out[p["ProductId"]] = m
    # 安全装置：結果がおかしい（全作品の8％を超える、取れなかった回が多い）ときは保存しない
    batches = (len(todo) + 19) // 20
    if len(out) > len(cat) * 0.08 or failed > batches * 0.2:
        print(f"::warning::会員セールが {len(out)} 本（前回 {len(old or {})} 本、取れなかった回 {failed}/{batches}）。おかしいので保存しない")
        save_json("member_check.json", dict(sorted(out.items())))  # 確かめる用（サイトには使わない）
        return
    save_json("member.json", dict(sorted(out.items())))
    print(f"会員セール：{len(out)}本（{len(todo)}本を確認、取れなかった回 {failed}/{batches}）")


if __name__ == "__main__":
    main()
