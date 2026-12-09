"""会員向けセールの判定（scripts/update_member.py の member_of）のテスト。実行: python3 tests/member.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from update_member import member_of

def av(price, msrp=None, rem=None, start="2026-12-08T00:00:00.0000000Z", end="2026-12-15T09:59:59.0000000Z", actions=("Details", "Purchase")):
    a = {"Actions": list(actions), "Conditions": {"StartDate": start, "EndDate": end},
         "OrderManagementData": {"Price": {"ListPrice": price, "MSRP": msrp or price}}}
    if rem:
        a["RemediationRequired"] = True
        a["Remediations"] = [{"Type": "Upsell", "BigId": b} for b in rem]
    return a
P = lambda *avs: {"ProductId": "X", "DisplaySkuAvailabilities": [{"Availabilities": list(avs)}]}
NOW = "2026-12-09T07:00:00"
cases = [
    # 12/9 の Sinking City 2 デラックス版の再現
    ("会員だけ35%オフ", P(av(7150, end="2026-12-15T09:59:59.0000000Z"), av(4647, 7150, ["CFQ7TTC0K5DJ"]), av(4647, 7150, ["CFQ7TTC0K5DJ"])),
     [4647, 7150, 35, "2026-12-15 18:59", "2026-12-08 09:00", "Essential以上"]),
    ("0円（サブスクで遊べる印）はセールではない", P(av(2700), av(0, 0, ["CFQ7TTC0K6L8"])), None),
    ("通常より高い会員の選択肢は無視", P(av(4900), av(8820, 9800, ["CFQ7TTC0K5DH"])), None),
    ("会員価格がない", P(av(5000)), None),
    ("期間外の会員価格は無視", P(av(7150), av(4647, 7150, ["CFQ7TTC0K5DJ"], start="2026-12-16T00:00:00Z", end="2026-12-22T09:59:59Z")), None),
    ("複数プランは合わせて表示・終わりなしは空", P(av(5600), av(4480, 5600, ["CFQ7TTC0K6L8"], end="9998-12-30T00:00:00Z"), av(4480, 5600, ["CFQ7TTC0KGQ8"], end="9998-12-30T00:00:00Z")),
     [4480, 5600, 20, "", "2026-12-08 09:00", "本体用 Game Pass・PC Game Pass"]),
    ("Purchase できない選択肢は無視", P(av(7150), av(4647, 7150, ["CFQ7TTC0K5DJ"], actions=("Details",))), None),
    ("知らない会員の種類は「会員」", P(av(1000), av(800, 1000, ["ZZZ"])), [800, 1000, 20, "2026-12-15 18:59", "2026-12-08 09:00", "会員"]),
]
fail = 0
for name, p, want in cases:
    got = member_of(p, NOW)
    ok = got == want
    print("OK  " if ok else "NG  ", name, "" if ok else f"got={got} want={want}")
    fail += not ok
print("すべて OK" if not fail else f"{fail} 件 NG"); sys.exit(1 if fail else 0)
