# -*- coding: utf-8 -*-
"""自调优：拿几页样张试不同 device / workers / dpi 组合，把最快的写进 ocr_plan.json。

之后再跑 doc_extract 不传参，就会自动用这份配置（CLI 仍然可以覆盖）。

用法：
  python -m scripts.selftune --ocr                 # 探测本机最优 OCR 配置
  python -m scripts.selftune --ocr --pdf <某扫描件> --pages 4
  python -m scripts.selftune --show                # 只看当前生效配置
"""
import argparse
import json
import sys
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()


def pick_sample_pdf(explicit=None):
    if explicit:
        return Path(explicit)
    from src.core.paths import raw_root as _raw_root  # noqa: E402
    raw = _raw_root()
    cands = []
    for base in (raw, Path.home() / "raw"):
        if base.exists():
            for p in base.rglob("*.pdf"):
                try:
                    if p.stat().st_size > 5 * 1024 * 1024:  # 大 PDF 更可能是扫描件
                        cands.append(p)
                except OSError:
                    continue
            if cands:
                break
    return sorted(cands)[0] if cands else None


def sample_pages(pdf, n):
    """挑中间几页，避开封面目录。"""
    try:
        from src.core.pdfio import open_pdf
    except ImportError:
        from pdfio import open_pdf
    with open_pdf(str(pdf)) as d:
        total = len(d)
    if total <= n + 6:
        return list(range(1, min(total, n) + 1))
    mid = total // 2
    return list(range(mid, mid + n))


def run_combo(pdf, pages, **kw):
    from scripts import ocr_engine as oe
    for p in pages:
        c = oe._cache_path(pdf, p, kw.get("dpi", 150))
        if c.exists():
            c.unlink()
    t0 = time.time()
    got = oe.ocr_pages(pdf, pages, **kw)
    dt = time.time() - t0
    chars = sum(len(v) for v in got.values())
    return dt, chars


def tune_ocr(pdf_path=None, pages_n=3):
    from scripts import ocr_engine as oe

    pdf = pick_sample_pdf(pdf_path)
    if not pdf or not Path(pdf).exists():
        print("没找到可用的扫描 PDF，用 --pdf 指定一个")
        return None
    pages = sample_pages(pdf, pages_n)
    print("样张：%s 第 %s 页（共试 %d 页）" % (Path(pdf).name, pages, len(pages)))

    devices = ["cpu"]
    if "CUDAExecutionProvider" in oe.available_providers():
        devices.append("cuda")

    results = []
    for dev in devices:
        for workers in (1, 2, 3, 4):
            for dpi in (150,):
                try:
                    dt, chars = run_combo(pdf, pages, dpi=dpi, workers=workers,
                                          engine_opts=oe.resolve_opts(device=dev, workers=workers,
                                                                      threads="auto", dpi=dpi)["engine"])
                except Exception as e:
                    print("  %s/w%d/dpi%d 失败：%s" % (dev, workers, dpi, str(e)[:80]))
                    continue
                per = dt / max(1, len(pages))
                results.append({"device": dev, "workers": workers, "dpi": dpi,
                                "seconds": round(dt, 1), "per_page": round(per, 2), "chars": chars})
                print("  %-5s workers=%d dpi=%d  %.1fs  单页 %.2fs  %d 字" % (dev, workers, dpi, dt, per, chars))

    if not results:
        print("全部组合都失败，保持默认")
        return None
    best = min(results, key=lambda r: r["per_page"])
    plan = {"device": best["device"], "workers": best["workers"], "dpi": best["dpi"],
            "threads": "auto", "batch": 16, "per_page_seconds": best["per_page"],
            "tuned_at": time.strftime("%Y-%m-%d %H:%M:%S"), "sample": str(pdf)}
    oe.PLAN_FILE.parent.mkdir(parents=True, exist_ok=True)
    oe.PLAN_FILE.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print("最优：%s workers=%d dpi=%d（单页 %.2fs）-> %s" % (
        best["device"], best["workers"], best["dpi"], best["per_page"], oe.PLAN_FILE))
    return plan


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ocr", action="store_true", help="探测 OCR 最优配置")
    ap.add_argument("--show", action="store_true", help="打印当前生效配置")
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--pages", type=int, default=3)
    args = ap.parse_args()

    if args.show:
        from scripts import ocr_engine as oe
        o = oe.resolve_opts()
        print(json.dumps({"plan": oe.load_plan(), "effective": o}, ensure_ascii=False, indent=2))
        return
    if args.ocr:
        tune_ocr(args.pdf, args.pages)
        return
    ap.print_help()


if __name__ == "__main__":
    main()
