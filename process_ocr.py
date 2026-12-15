import glob, json, os, re, sys
from collections import defaultdict

import csv

PAGE_W = 1527
CONTENT_TOP = 55
CONTENT_BOTTOM = 2285

index = json.load(open("data/index.json"))
known = set(index.keys())
known_sorted = sorted(known, key=lambda s: tuple(map(int, s.split("."))))


def num_key(s):
    return tuple(map(int, s.split(".")))


def load_lines(pdf_page):
    path = f"ocr/tsv/p-{pdf_page:03d}.tsv"
    if not os.path.exists(path):
        return []
    rows = list(csv.DictReader(open(path, encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE))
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
        groups[key].append((x, y, w, h, txt))
    lines = []
    for key, ws in groups.items():
        ws.sort(key=lambda t: t[0])
        x0 = min(w[0] for w in ws)
        y0 = min(w[1] for w in ws)
        x1 = max(w[0] + w[2] for w in ws)
        y1 = max(w[1] + w[3] for w in ws)
        text = " ".join(w[4] for w in ws)
        lines.append({"x0": x0, "y0": y0, "x1": x1, "y1": y1, "text": text})
    lines.sort(key=lambda l: (l["y0"], l["x0"]))
    return lines


def norm_text(s):
    return re.sub(r"\s+", " ", s.replace("ё", "е").replace("Ё", "Е")).strip()


MARK_RE = re.compile(r"^\D{0,3}(\d{1,2})\s*[.,]\s*(\d{1,3})(?!\d)")
ANS_RE = re.compile(r"^(ответ|отвег|огвет|огеет|отеет|ответь|отвeт)\b", re.I)


def is_answer(text):
    t = norm_text(text).lower()
    t = re.sub(r"^[^а-яa-z]+", "", t)
    return bool(ANS_RE.match(t))


def is_heading(text):
    t = norm_text(text)
    if not t:
        return True
    if re.match(r"^(§|Глава\b|ГЛАВА\b|ОТДЕЛ\b|Отдел\b)", t):
        return True
    if re.match(r"^\d{1,2}\s*§", t):
        return True
    if re.fullmatch(r"[IVXLCDM]+", t):
        return True
    return False


def find_markers(lines):
    out = []
    for i, l in enumerate(lines):
        if l["y0"] < CONTENT_TOP or l["y0"] > CONTENT_BOTTOM:
            continue
        t = l["text"].strip()
        m = MARK_RE.match(t)
        if not m:
            continue
        num = f"{int(m.group(1))}.{int(m.group(2))}"
        if num not in known:
            continue
        # task markers are indented from the left, not centered formulas
        if not (70 <= l["x0"] <= 260):
            continue
        rest = t[m.end():].lstrip()
        if rest and rest[0] not in "(.):;,-—– )":
            # allow OCR noise like '(' missed -> if next char is digit? reject formula
            if not re.match(r"^[А-ЯA-Zа-яa-z]", rest):
                continue
        out.append((i, num))
    return out


def page_number(lines, pdf_page):
    cands = []
    for l in lines:
        t = l["text"].strip()
        if re.fullmatch(r"\d{1,3}", t):
            v = int(t)
            if 1 <= v <= 448 and (l["y0"] < 180 or l["y0"] > 2200):
                cands.append(v)
    if len(cands) == 1:
        return cands[0]
    if cands:
        if pdf_page in cands:
            return pdf_page
        return cands[-1]
    return pdf_page


tasks = {}
prev_num = None
pages_meta = {}

for pdf_page in range(1, 449):
    lines = load_lines(pdf_page)
    if not lines:
        print("no lines page", pdf_page)
        continue
    printed = page_number(lines, pdf_page)
    pages_meta[pdf_page] = printed
    content = [l for l in lines if CONTENT_TOP <= l["y0"] <= CONTENT_BOTTOM]
    # page number line at bottom may be within content bounds; drop numeric-only edge lines
    content = [l for l in content if not (re.fullmatch(r"\d{1,3}", l["text"].strip()) and (l["y0"] < 150 or l["y0"] > 2230))]
    content.sort(key=lambda l: (l["y0"], l["x0"]))
    markers = find_markers(content)

    first_marker_idx = markers[0][0] if markers else len(content)

    # continuation of previous task at top of page
    if prev_num and first_marker_idx > 0:
        pre_lines = [l for l in content[:first_marker_idx] if not is_heading(l["text"])]
        # ignore very short stray lines
        if pre_lines:
            prev = tasks[prev_num]
            ans_idx = next((j for j, l in enumerate(pre_lines) if is_answer(l["text"])), None)
            cond_lines = pre_lines[:ans_idx] if ans_idx is not None else pre_lines
            if cond_lines and not prev.get("ended_with_answer"):
                # genuine continuation of condition
                prev["text"] += " " + " ".join(l["text"] for l in cond_lines)
                y0 = max(CONTENT_TOP, min(l["y0"] for l in cond_lines) - 10)
                last = cond_lines[-1]
                y1 = min(CONTENT_BOTTOM, last["y1"] + 10)
                prev["segs"].append({"p": pdf_page, "printed": printed, "y0": y0, "y1": y1})
                if ans_idx is not None:
                    prev["answer"] += " " + " ".join(l["text"] for l in pre_lines[ans_idx:])
                    prev["ended_with_answer"] = True
            elif ans_idx is not None:
                prev["answer"] += " " + " ".join(l["text"] for l in pre_lines[ans_idx:])
                prev["ended_with_answer"] = True

    for mi, (li, num) in enumerate(markers):
        if num in tasks:
            # duplicate marker; skip
            continue
        next_li = markers[mi + 1][0] if mi + 1 < len(markers) else len(content)
        block = content[li:next_li]
        # drop trailing lines from another column? keep simple
        ans_idx = next((j for j, l in enumerate(block) if j > 0 and is_answer(l["text"])), None)
        cond = block[:ans_idx] if ans_idx is not None else block
        ans = block[ans_idx:] if ans_idx is not None else []
        text = " ".join(l["text"] for l in cond)
        answer = " ".join(l["text"] for l in ans)
        y0 = max(CONTENT_TOP, block[0]["y0"] - 10)
        last = cond[-1]
        y1 = min(CONTENT_BOTTOM, last["y1"] + 10)
        tasks[num] = {
            "pdf": pdf_page,
            "printed": printed,
            "segs": [{"p": pdf_page, "printed": printed, "y0": y0, "y1": y1}],
            "text": text,
            "answer": answer,
            "ended_with_answer": ans_idx is not None,
        }
        prev_num = num

os.makedirs("ocr", exist_ok=True)
with open("ocr/tasks_raw.json", "w", encoding="utf-8") as f:
    json.dump({"tasks": tasks, "pages": pages_meta}, f, ensure_ascii=False, indent=1)

found = set(tasks)
missing = [n for n in known_sorted if n not in found]
print("detected tasks:", len(found), "of", len(known))
print("missing:", len(missing), missing[:60])
# report non-monotonic jumps / suspicious assignment
mx = None
bad = []
for n in known_sorted:
    if n in tasks:
        v = tasks[n]["pdf"]
        if mx is not None and v < mx - 1:
            bad.append((n, v, mx))
        mx = max(mx or 0, v)
print("non-monotonic:", bad[:20])
# page printed vs pdf offset stats
diffs = [pages_meta[p] - p for p in pages_meta]
print("printed-pdf diffs:", sorted(set(diffs))[:10], "counts", {d: diffs.count(d) for d in set(diffs)})
