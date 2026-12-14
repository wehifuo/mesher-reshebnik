import json, re, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE = "https://exir.ru/termeh/mesherskij/"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}


def get(url, tries=3):
    for i in range(tries):
        try:
            r = requests.get(url, headers=UA, timeout=25)
            if r.status_code == 200:
                r.encoding = "cp1251"
                return r.text
            if r.status_code == 404:
                return None
        except Exception as e:
            print("retry", url, e, file=sys.stderr)
        time.sleep(1 + i)
    return None


def main():
    idx = get(BASE)
    soup = BeautifulSoup(idx, "html.parser")
    chapters = sorted(set(urljoin(BASE, a["href"]) for a in soup.find_all("a", href=True) if re.fullmatch(r"[a-z_]+\.htm", a["href"])))
    print("chapters:", len(chapters))

    sections = set()
    for ch in chapters:
        html = get(ch)
        if not html:
            continue
        s = BeautifulSoup(html, "html.parser")
        for a in s.find_all("a", href=True):
            if "Условия задач" in (a.get("title") or "") and re.fullmatch(r"[a-z_]+\.htm", a["href"]):
                sections.add(urljoin(ch, a["href"]))
    sections = sorted(sections)
    print("sections:", len(sections))

    tasks = {}
    for sec in sections:
        html = get(sec)
        if not html:
            print("no section", sec)
            continue
        s = BeautifulSoup(html, "html.parser")
        for p in s.find_all("p"):
            b = p.find("b")
            a = p.find("a", href=True)
            if not b or not a:
                continue
            m = re.fullmatch(r"\s*(\d+)\.(\d+)\.?\s*", b.get_text())
            if not m:
                continue
            num = f"{int(m.group(1))}.{int(m.group(2))}"
            tasks[num] = {"page": urljoin(sec, a["href"]), "condition": a.get_text(" ", strip=True)}
    print("tasks on exir:", len(tasks))

    def fetch(item):
        num, info = item
        html = get(info["page"])
        sols = []
        if html:
            s = BeautifulSoup(html, "html.parser")
            for img in s.find_all("img"):
                src = img.get("src") or ""
                if re.search(r"/?\d+_\d+[a-z]?\.(gif|png|jpg|jpeg)$", src, re.I):
                    full = urljoin(info["page"], src)
                    if full not in sols:
                        sols.append(full)
        return num, {"page": info["page"], "solutions": sols, "condition": info["condition"]}

    result = {}
    items = sorted(tasks.items(), key=lambda kv: tuple(map(int, kv[0].split("."))))
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(fetch, it) for it in items]
        for i, f in enumerate(as_completed(futs), 1):
            num, info = f.result()
            result[num] = info
            if i % 200 == 0:
                print("fetched", i, "/", len(items), flush=True)

    result = dict(sorted(result.items(), key=lambda kv: tuple(map(int, kv[0].split(".")))))
    with open("exir.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=0)
    with_sol = sum(1 for v in result.values() if v["solutions"])
    print("saved", len(result), "with solutions:", with_sol)
    print("no solutions sample:", [k for k, v in result.items() if not v["solutions"]][:15])
    print("multi sample:", [(k, v["solutions"]) for k, v in result.items() if len(v["solutions"]) > 1][:5])


if __name__ == "__main__":
    main()
