import csv, glob, json, os, re, shutil
from collections import defaultdict

import cv2
import numpy as np
from PIL import Image

index = json.load(open("data/index.json"))
known = sorted(index.keys(), key=lambda s: tuple(map(int, s.split("."))))
align = json.load(open("/tmp/opencode/align13.json"))
matches = align["matches"]
figdata = json.load(open("ocr/figures.json"))
tm = json.load(open("teormeh.json"))

os.makedirs("data/cond", exist_ok=True)
os.makedirs("data/fig", exist_ok=True)

CAP_RE = re.compile(r"^(зада|зала|затл|зад|злд|заде|задз|задл|заа|зда|зза|зэд|зеб|звд)", re.I)
ANSWER_RE = re.compile(r"^(ответ|отвег|огвет|огеет|отеет|ответь|отвeт)\b", re.I)
HEAD_RE = re.compile(r"^(§|Глава\b|ГЛАВА\b|ОТДЕЛ\b|Отдел\b)", re.I)


def load_lines(p):
    rows = list(csv.DictReader(open(f"ocr/tsv/p-{p:03d}.tsv", encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE))
    groups = defaultdict(list)
    for r in rows:
        if r.get("level") != "5":
            continue
        txt = (r.get("text") or "").strip()
        if not txt:
            continue
        try:
            x, y, w, h = int(r["left"]), int(r["top"]), int(r["width"]), int(r["height"])
        except ValueError:
            continue
        key = (int(r["block_num"]), int(r["par_num"]), int(r["line_num"]))
        groups[key].append({"x": x, "y": y, "w": w, "h": h, "t": txt})
    out = []
    for key, ws in groups.items():
        ws.sort(key=lambda w: w["x"])
        out.append({"key": key, "words": ws, "y": min(w["y"] for w in ws), "x": min(w["x"] for w in ws),
                    "y1": max(w["y"] + w["h"] for w in ws), "x1": max(w["x"] + w["w"] for w in ws)})
    out.sort(key=lambda l: (l["y"], l["x"]))
    return out


def split_line_words(line, min_x=None):
    ws = line["words"]
    if min_x is not None:
        ws = [w for w in ws if w["x"] >= min_x - 2]
    return " ".join(w["t"] for w in ws)


def _lev_small(a, b):
    if abs(len(a) - len(b)) > 2:
        return 9
    dp = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        nd = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            nd[j] = min(dp[j] + 1, nd[j - 1] + 1, dp[j - 1] + (ca != cb))
        dp = nd
    return dp[-1]


def is_answer(text):
    tl = text.lower()
    words = re.findall(r"[а-яa-z]+", tl)[:3]
    for w in words:
        if _lev_small(w, "ответ") <= 2:
            return True
    return False


def is_heading(text):
    t = text.strip()
    if HEAD_RE.match(t):
        return True
    if re.fullmatch(r"\d{1,3}", t):
        return True
    return False


def is_caption(text):
    t = text.strip()
    if len(t) > 55:
        return False
    words = t.split()
    if not words:
        return True
    first = re.sub(r"[^а-яa-z]", "", words[0].lower())
    if first == "к" and len(words) <= 6:
        return True
    for w in words[:4]:
        wl = re.sub(r"[^а-яa-z]", "", w.lower())
        if len(wl) >= 3 and CAP_RE.match(wl):
            return True
    return False


page_lines_cache = {}


def page_lines(p):
    if p not in page_lines_cache:
        page_lines_cache[p] = load_lines(p)
    return page_lines_cache[p]


pages = sorted(int(re.search(r"p-(\d+)\.png$", f).group(1)) for f in glob.glob("ocr/pages/p-*.png"))
all_pages = sorted(set(pages) | set(range(9, 449)))

task_page = {n: matches[n]["p"] for n in known}
# filter caption->task associations by page proximity
for f in figdata["files"]:
    f["tasks"] = [t for t in f["tasks"] if t in task_page and -1 <= f["page"] - task_page[t] <= 2]
by_task_figs = defaultdict(list)
for f in figdata["files"]:
    for t in f["tasks"]:
        by_task_figs[t].append(f)
kept_figs = defaultdict(list)  # task -> list of figure dicts
for t, fs in by_task_figs.items():
    dmin = min(abs(f["page"] - task_page[t]) for f in fs)
    kept_figs[t] = [f for f in fs if abs(f["page"] - task_page[t]) == dmin]
file_kept = {}
for t, fs in kept_figs.items():
    for f in fs:
        file_kept.setdefault(f["file"], set()).add(t)
# map page -> figures boxes (all detected, with kept task associations)
figs_by_page = defaultdict(list)
for f in figdata["files"]:
    f["kept"] = file_kept.get(f["file"], set())
    figs_by_page[f["page"]].append(f)

tasks_meta = {}
total_bytes = 0

for i, num in enumerate(known):
    m = matches[num]
    p1 = m["p"]
    y1 = m["y"]
    x1 = m["x"]
    key1 = tuple(m["key"])
    nxt = matches[known[i + 1]] if i + 1 < len(known) else None
    p2 = nxt["p"] if nxt else 449
    y2 = nxt["y"] if nxt else 99999
    key2 = tuple(nxt["key"]) if nxt else None

    # gather condition portions per page
    portions = []  # list of dict(page, lines, answer_y, start_line_key, min_x)
    ended_with_answer = False
    for p in range(p1, min(p2, 448) + 1):
        lines = page_lines(p)
        # content lines excluding page number/header
        content = []
        for l in lines:
            t = l["t"].strip() if "t" in l else " ".join(w["t"] for w in l["words"]).strip()
            if l["y"] < 40 or l["y"] > 2295:
                continue
            if re.fullmatch(r"\d{1,3}", t) and (l["y"] > 2230 or l["y"] < 100):
                continue
            content.append(l)
        content.sort(key=lambda l: (l["y"], l["x"]))
        if p == p1:
            # start at marker line
            start_idx = None
            for j, l in enumerate(content):
                if l["key"] == key1:
                    start_idx = j
                    break
            if start_idx is None:
                # fallback find by y
                for j, l in enumerate(content):
                    if abs(l["y"] - y1) <= 12 and l["x"] <= x1 + 5:
                        start_idx = j
                        break
            if start_idx is None:
                continue
            block = content[start_idx:]
            min_x = x1
        else:
            if p == p2 and key2 is not None:
                end_idx = next((j for j, l in enumerate(content) if l["key"] == key2), len(content))
                block = content[:end_idx]
            else:
                block = content
            min_x = None
            if not block:
                continue
        # trim block to before next marker/answer
        cond_lines = []
        ans_y = None
        for l in block:
            txt = split_line_words(l, min_x if (p == p1 and l["key"] == key1) else None)
            if is_heading(txt) or is_caption(txt):
                if l is block[0]:
                    continue
                # headings/captions inside block: skip text but keep crop span? stop if heading at continuation top
                if p != p1 and not cond_lines:
                    continue
                continue
            if is_answer(txt) and (cond_lines or p != p1):
                ans_y = l["y"]
                ended_with_answer = True
                break
            if is_answer(txt) and not cond_lines and p == p1:
                # task with no condition recognized
                ans_y = l["y"]
                ended_with_answer = True
                break
            cond_lines.append((l, txt))
        if not cond_lines and ans_y is None:
            continue
        # Determine crop y range from first/last condition line
        if cond_lines:
            ys = min(l["y"] for l, _ in cond_lines)
            ye = max(l["y1"] for l, _ in cond_lines)
        else:
            ys = y1
            ye = y1 + 30
        if ans_y is not None:
            ye = min(ye + 10, ans_y - 4)
        else:
            ye = ye + 12
        ys = max(30, ys - 10)
        ye = min(2320, ye)
        text_parts = [txt for _, txt in cond_lines]
        portions.append({"p": p, "y0": ys, "y1": ye, "text": " ".join(text_parts), "min_x": min_x if p == p1 else None, "key": key1 if p == p1 else None})
        if ended_with_answer:
            break
        if p == p2 and key2 is not None:
            break

    # build crops and text
    cond_files = []
    texts = []
    seg_pages = []
    for si, port in enumerate(portions):
        p = port["p"]
        img = cv2.imread(f"ocr/pages/p-{p:03d}.png", cv2.IMREAD_GRAYSCALE)
        if img is None:
            continue
        work = img.copy()
        # whiten figure regions (they are shown separately in the figure block)
        for f in figs_by_page.get(p, []):
            if not f.get("kept"):
                continue
            for box in (f["box"], f["capbox"]):
                bx0, by0, bx1, by1 = box
                bx0 = max(0, bx0 - 8); by0 = max(0, by0 - 8); bx1 = min(work.shape[1], bx1 + 8); by1 = min(work.shape[0], by1 + 8)
                work[by0:by1, bx0:bx1] = 255
        y0 = max(0, int(port["y0"]))
        y1c = min(work.shape[0], int(port["y1"]))
        # crop full width, then trim blank margins
        band = work[y0:y1c, :]
        ink = band < 200
        if not ink.any():
            continue
        rows_ink = np.where(ink.any(axis=1))[0]
        cols_ink = np.where(ink.any(axis=0))[0]
        ty0 = max(0, int(rows_ink[0]) - 12)
        ty1 = min(band.shape[0], int(rows_ink[-1]) + 13)
        tx0 = max(0, int(cols_ink[0]) - 12)
        tx1 = min(band.shape[1], int(cols_ink[-1]) + 13)
        crop = band[ty0:ty1, tx0:tx1]
        pil = Image.fromarray(crop)
        if pil.width > 1100:
            nh = int(round(pil.height * 1100 / pil.width))
            pil = pil.resize((1100, nh), Image.LANCZOS)
        fname = f"{num.replace('.', '_')}_{si}.webp"
        out = os.path.join("data/cond", fname)
        pil.save(out, "WEBP", quality=76, method=4)
        total_bytes += os.path.getsize(out)
        if fname not in cond_files:
            cond_files.append(fname)
        if p not in seg_pages:
            seg_pages.append(p)
        texts.append(port["text"])

    if not texts:
        continue
    page_label = str(seg_pages[0]) if len(seg_pages) == 1 else f"{seg_pages[0]}–{seg_pages[-1]}"
    text = re.sub(r"\s+", " ", " ".join(texts)).strip()
    meta = {"p": page_label, "c": [f"data/cond/{f}" for f in cond_files], "x": text}
    # local textbook figures (filtered by page proximity)
    lf = []
    for ff in kept_figs.get(num, []):
        fname = ff["file"]
        src = os.path.join("ocr/figs", fname)
        dst = os.path.join("data/fig", fname)
        if os.path.exists(src):
            if not os.path.exists(dst):
                shutil.copyfile(src, dst)
            if f"data/fig/{fname}" not in lf:
                lf.append(f"data/fig/{fname}")
    if lf:
        meta["f"] = lf
    else:
        # fallback to theor-meh figure image
        t = tm.get(num)
        if t and t.get("figure"):
            meta["fr"] = t["figure"]
    tasks_meta[num] = meta

with open("data/tasks.json", "w", encoding="utf-8") as f:
    json.dump(tasks_meta, f, ensure_ascii=False, separators=(",", ":"))

has_cond = sum(1 for v in tasks_meta.values() if v["c"])
has_text = sum(1 for v in tasks_meta.values() if v["x"])
has_fig = sum(1 for v in tasks_meta.values() if v.get("f") or v.get("fr"))
local_fig = sum(1 for v in tasks_meta.values() if v.get("f"))
print("tasks meta:", len(tasks_meta), "with cond img:", has_cond, "with text:", has_text)
print("figures: local", local_fig, "total incl fallback", has_fig)
print("cond files:", len(glob.glob("data/cond/*.webp")), "total bytes:", total_bytes, "tasks.json:", os.path.getsize("data/tasks.json"))
missing = [n for n in known if n not in tasks_meta]
print("missing meta:", len(missing), missing[:20])
