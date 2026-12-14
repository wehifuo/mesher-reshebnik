import json, re, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE = "https://teor-meh.ru"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}


def get(url, tries=3):
    for i in range(tries):
        try:
            r = requests.get(url, headers=UA, timeout=25)
            if r.status_code == 200:
                return r.text
            if r.status_code == 404:
                return None
        except Exception as e:
            print("retry", url, e, file=sys.stderr)
        time.sleep(1 + i)
    return None


def main():
    catalog = get(BASE + "/catalog/zadachi_iz_mesherskogo.html")
    soup = BeautifulSoup(catalog, "html.parser")
    paragraphs = sorted(set(int(m.group(1)) for a in soup.select('a[href*="/catalog/paragraf_"]') if (m := re.search(r"paragraf_(\d+)\.html", a["href"]))))
    print("paragraphs:", paragraphs)

    tasks = {}
    for p in paragraphs:
        html = get(f"{BASE}/catalog/paragraf_{p}.html")
        if not html:
            print("no paragraph page", p)
            continue
        ps = BeautifulSoup(html, "html.parser")
        for a in ps.select('a[href*="/catalog/paragraf_"]'):
            m = re.search(r"Задача\s+(\d+)\.(\d+)", a.get_text(" ", strip=True))
            if not m:
                continue
            num = f"{int(m.group(1))}.{int(m.group(2))}"
            tasks[num] = urljoin(BASE, a["href"])
    print("tasks in catalog:", len(tasks))

    def fetch(num_url):
        num, url = num_url
        html = get(url)
        if not html:
            return num, {"page": url, "solutions": [], "figure": None}
        s = BeautifulSoup(html, "html.parser")
        sols = []
        for img in s.select("img.freeSolution"):
            src = img.get("src")
            if src:
                sols.append(urljoin(BASE, src))
        for img in s.select("img"):
            src = img.get("src") or ""
            if "freeSolution" not in (img.get("class") or []) and "/upload/iblock/" in src and "Рисунок" in (img.get("title") or ""):
                pass
        figure = None
        for img in s.select("img"):
            title = img.get("title") or ""
            if "Рисунок" in title and "/upload/" in (img.get("src") or ""):
                figure = urljoin(BASE, img["src"])
                break
        # some pages may have solution images without class
        if not sols:
            for img in s.select("img"):
                src = img.get("src") or ""
                if "/upload/iblock/" in src and img is not None and (img.get("width") or "") in ("691", "692", "690") and "Рисунок" not in (img.get("title") or ""):
                    sols.append(urljoin(BASE, src))
        return num, {"page": url, "solutions": sols, "figure": figure}

    result = {}
    items = sorted(tasks.items(), key=lambda kv: tuple(map(int, kv[0].split("."))))
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(fetch, it) for it in items]
        for i, f in enumerate(as_completed(futs), 1):
            num, info = f.result()
            result[num] = info
            if i % 100 == 0:
                print("fetched", i, "/", len(items), flush=True)

    result = dict(sorted(result.items(), key=lambda kv: tuple(map(int, kv[0].split(".")))))
    with open("teormeh.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=0)
    with_sol = sum(1 for v in result.values() if v["solutions"])
    print("saved", len(result), "with solutions:", with_sol)
    missing = [k for k, v in result.items() if not v["solutions"]]
    print("missing example:", missing[:20])


if __name__ == "__main__":
    main()
