import json, os

tm = json.load(open("teormeh.json"))
ex = json.load(open("exir.json"))
index = {}
nums = set(tm) | set(ex)
for n in nums:
    t = tm.get(n)
    e = ex.get(n)
    t_sol = next((u for u in t["solutions"]), None) if t else None
    e_sol = next((u for u in e["solutions"]), None) if e else None
    if not t_sol and not e_sol:
        continue
    index[n] = {
        "t": t_sol,
        "tp": t["page"] if t else None,
        "e": e_sol,
        "ep": e["page"] if e else None,
    }
index = dict(sorted(index.items(), key=lambda kv: tuple(map(int, kv[0].split(".")))))
os.makedirs("data", exist_ok=True)
with open("data/index.json", "w", encoding="utf-8") as f:
    json.dump(index, f, ensure_ascii=False, separators=(",", ":"))
print("numbers:", len(index), "size:", os.path.getsize("data/index.json"))
