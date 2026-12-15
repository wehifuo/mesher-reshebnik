import glob, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed

os.makedirs("ocr/tsv", exist_ok=True)
pages = sorted(glob.glob("ocr/pages/p-*.png"))
print("pages:", len(pages), flush=True)


def run(p):
    base = os.path.splitext(os.path.basename(p))[0]
    out = os.path.join("ocr/tsv", base)
    if os.path.exists(out + ".tsv") and os.path.getsize(out + ".tsv") > 100:
        return base
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    for attempt in range(2):
        r = subprocess.run(["tesseract", p, out, "-l", "rus", "--psm", "3", "tsv"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if r.returncode == 0 and os.path.exists(out + ".tsv"):
            return base
    return None


t0 = time.time()
ok = 0
with ThreadPoolExecutor(max_workers=10) as ex:
    futs = [ex.submit(run, p) for p in pages]
    for i, f in enumerate(as_completed(futs), 1):
        if f.result():
            ok += 1
        if i % 50 == 0:
            print("ocr", i, "/", len(pages), "ok", ok, "elapsed", round(time.time() - t0), flush=True)
print("done", ok, "/", len(pages), "in", round(time.time() - t0), "s")
