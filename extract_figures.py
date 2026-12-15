import csv, glob, json, os, re, sys
from collections import defaultdict

import cv2
import numpy as np
from PIL import Image

os.makedirs("ocr/figs", exist_ok=True)
index = json.load(open("data/index.json"))
known = set(index.keys())


def load_words(pdf_page):
    path = f"ocr/tsv/p-{pdf_page:03d}.tsv"
    words = []
    rows = list(csv.DictReader(open(path, encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE))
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
        words.append({"x0": x, "y0": y, "x1": x + w, "y1": y + h, "text": txt})
    return words


def cluster_words_into_segments(words):
    # group words into visual rows by y overlap
    words = sorted(words, key=lambda w: ((w["y0"] + w["y1"]) / 2, w["x0"]))
    rows = []
    for w in words:
        cy = (w["y0"] + w["y1"]) / 2
        placed = False
        for row in rows:
            if abs(row["cy"] - cy) <= 18:
                row["words"].append(w)
                row["cy"] = (row["cy"] * (len(row["words"]) - 1) + cy) / len(row["words"])
                placed = True
                break
        if not placed:
            rows.append({"cy": cy, "words": [w]})
    segments = []
    for row in rows:
        ws = sorted(row["words"], key=lambda w: w["x0"])
        seg = [ws[0]]
        for w in ws[1:]:
            if w["x0"] - seg[-1]["x1"] > 55:
                segments.append(seg)
                seg = [w]
            else:
                seg.append(w)
        segments.append(seg)
    out = []
    for seg in segments:
        text = " ".join(w["text"] for w in seg)
        out.append({
            "text": text,
            "x0": min(w["x0"] for w in seg), "y0": min(w["y0"] for w in seg),
            "x1": max(w["x1"] for w in seg), "y1": max(w["y1"] for w in seg),
        })
    return out


def parse_caption(seg):
    toks = seg["text"].split()
    if len(toks) < 3 or len(toks) > 12:
        return None
    # find "задач*" token (allow OCR mistakes)
    j = None
    for i, t in enumerate(toks[:4]):
        tl = t.lower()
        if len(tl) >= 4 and (tl.startswith("зад") or tl.startswith("зал") or tl.startswith("3ад") or tl.startswith("заа")):
            j = i
            break
    if j is None:
        return None
    if j > 2:
        return None
    rest = " ".join(toks[j + 1:])
    rest = rest.replace("ё", "е")
    nums = []
    for m in re.finditer(r"(\d{1,2})\s*[.,:\-]?\s*(\d{1,3})", rest):
        num = f"{int(m.group(1))}.{int(m.group(2))}"
        if num in known and num not in nums:
            nums.append(num)
    if not nums:
        return None
    return nums


def detect_figures(pdf_page, words):
    img = cv2.imread(f"ocr/pages/p-{pdf_page:03d}.png", cv2.IMREAD_GRAYSCALE)
    if img is None:
        return [], None
    H, W = img.shape
    ink = (img < 170).astype(np.uint8)
    masked = ink.copy()
    for w in words:
        masked[max(0, w["y0"] - 3):min(H, w["y1"] + 3), max(0, w["x0"] - 3):min(W, w["x1"] + 3)] = 0
    # remove page edges noise
    masked[:25, :] = 0
    masked[H - 25:, :] = 0
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (19, 19))
    dil = cv2.dilate(masked * 255, kernel)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(dil)
    cands = []
    for i in range(1, n):
        x, y, w, h, _ = stats[i]
        if w < 55 or h < 45:
            continue
        sub = masked[y:y + h, x:x + w]
        ink_count = int(sub.sum())
        if ink_count < 1200:
            continue
        ys, xs = np.nonzero(sub)
        if len(xs) == 0:
            continue
        bx0 = x + int(xs.min())
        bx1 = x + int(xs.max()) + 1
        by0 = y + int(ys.min())
        by1 = y + int(ys.max()) + 1
        cands.append({"x0": bx0, "y0": by0, "x1": bx1, "y1": by1, "ink": ink_count})
    return cands, img


def main():
    pages = sorted(int(re.search(r"p-(\d+)\.png$", p).group(1)) for p in glob.glob("ocr/pages/p-*.png"))
    fig_tasks = defaultdict(list)
    fig_files = []
    missed_captions = []
    total_figs = 0
    for page in pages:
        if not os.path.exists(f"ocr/tsv/p-{page:03d}.tsv"):
            continue
        words = load_words(page)
        segs = cluster_words_into_segments(words)
        captions = []
        for seg in segs:
            nums = parse_caption(seg)
            if nums:
                captions.append((seg, nums))
        if not captions:
            continue
        cands, img = detect_figures(page, words)
        if not cands:
            for seg, nums in captions:
                missed_captions.append((page, seg["text"], nums))
            continue
        used = set()
        for seg, nums in captions:
            best = None
            best_score = 1e9
            for ci, c in enumerate(cands):
                vgap = seg["y0"] - c["y1"]
                if vgap < -35 or vgap > 230:
                    continue
                # horizontal overlap or center distance
                ox = max(0, min(c["x1"], seg["x1"]) - max(c["x0"], seg["x0"]))
                cw = max(1, c["x1"] - c["x0"])
                if ox <= 0:
                    ccx = (c["x0"] + c["x1"]) / 2
                    scx = (seg["x0"] + seg["x1"]) / 2
                    if abs(ccx - scx) > 160:
                        continue
                score = abs(vgap) + 0.2 * abs((c["x0"] + c["x1"]) / 2 - (seg["x0"] + seg["x1"]) / 2)
                if score < best_score:
                    best_score = score
                    best = ci
            if best is None:
                missed_captions.append((page, seg["text"], nums))
                continue
            c = cands[best]
            pad = 12
            x0 = max(0, c["x0"] - pad)
            y0 = max(0, c["y0"] - pad)
            x1 = min(img.shape[1], c["x1"] + pad)
            y1 = min(img.shape[0], c["y1"] + pad)
            crop = img[y0:y1, x0:x1]
            total_figs += 1
            fname = f"fig-{page}-{best}.webp"
            # if component reused by second caption on same page, same best index -> same filename
            out_path = os.path.join("ocr/figs", fname)
            if not os.path.exists(out_path) or best not in used:
                Image.fromarray(crop).save(out_path, "WEBP", quality=82, method=4)
                fig_files.append({"file": fname, "page": page, "tasks": nums, "box": [int(x0), int(y0), int(x1), int(y1)], "capbox": [int(seg["x0"]), int(seg["y0"]), int(seg["x1"]), int(seg["y1"])]})
                used.add(best)
            for num in nums:
                if fname not in fig_tasks[num]:
                    fig_tasks[num].append(fname)
        sys.stdout.write(f"page {page}: captions {len(captions)}, cands {len(cands)}\n") if page % 25 == 0 else None
    with open("ocr/figures.json", "w", encoding="utf-8") as f:
        json.dump({"tasks": fig_tasks, "files": fig_files, "missed": missed_captions}, f, ensure_ascii=False, indent=1)
    print("figure files:", len(fig_files), "tasks with figs:", len(fig_tasks), "captions total", total_figs)
    print("missed captions:", len(missed_captions), missed_captions[:20])


if __name__ == "__main__":
    main()
