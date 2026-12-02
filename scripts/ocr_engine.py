# -*- coding: utf-8 -*-
"""OCR 引擎：设备 / 进程 / 线程 / 批次都可调，跨平台。

参数优先级（高 -> 低）：
  CLI 参数 > 环境变量 EXTRACT_OCR_* > out/.cache/ocr_plan.json（自调优结果）> 自动探测

自动探测规则：
  device  auto -> onnxruntime 里有 CUDA 就用 cuda，有 DirectML 就用 dml，否则 cpu
  workers auto -> 核数<=2 时 1；否则 min(4, 核数-1)（留一个核给 ssh/编辑）
  threads auto -> 多进程时固定 1（避免每进程再抢核）；单进程时 = 核数
  dpi     默认 150（扫描件够用；文字特别小再调 200）

性能要点（2026-12-02 实测）：
  - 检测默认 limit_type=min/736 会让竖版页面按全分辨率跑 -> 改 max/960；
  - 扫描件不需要方向分类 -> use_cls=False；
  - rec 批处理 6 -> 16；
  - 渲染完直接传 numpy，不写 PNG 再读回。
"""
import hashlib
import json
import os
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

from src.core.paths import app_root as _app_root  # noqa: E402
HERE = _app_root()
OCR_CACHE = HERE / "out" / ".cache" / "ocr"
PLAN_FILE = HERE / "out" / ".cache" / "ocr_plan.json"

_OCR = None
_ACTIVE = {}


def available_providers():
    try:
        import onnxruntime as ort
        return list(ort.get_available_providers())
    except Exception:
        return []


def detect_device():
    provs = available_providers()
    if "CUDAExecutionProvider" in provs:
        return "cuda"
    if "DmlExecutionProvider" in provs:
        return "dml"
    return "cpu"


def load_plan(path=PLAN_FILE):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _pick(cli, env, plan, key, default):
    if cli not in (None, ""):
        return cli
    v = os.getenv(env)
    if v not in (None, ""):
        return v
    if key in plan:
        return plan[key]
    return default


PRESETS = {
    # book: small dense text, keep detection recall
    'book': {'dpi': 200, 'limit_side_len': 1280, 'use_cls': False, 'batch': 16},
    # lecture: big text, speed first
    'lecture': {'dpi': 150, 'limit_side_len': 960, 'use_cls': False, 'batch': 16},
}


def resolve_opts(device=None, workers=None, threads=None, batch=None, dpi=None, preset=None,
                 adaptive=None,
                 plan_path=PLAN_FILE):
    """把 auto/None 解析成具体数字；preset 提供 book / lecture 两套检测与渲染参数。"""
    plan = load_plan(plan_path)
    ncpu = os.cpu_count() or 4

    device = str(_pick(device, 'EXTRACT_OCR_DEVICE', plan, 'device', 'auto')).lower()
    if device == 'auto':
        device = detect_device()

    preset = preset or os.getenv('EXTRACT_OCR_PRESET') or plan.get('preset') or 'lecture'
    cfg = PRESETS.get(str(preset), PRESETS['lecture'])

    workers = _pick(workers, 'EXTRACT_OCR_WORKERS', plan, 'workers', 'auto')
    if str(workers).lower() == 'auto':
        workers = 1 if ncpu <= 2 else min(4, max(1, ncpu - 1))
    workers = max(1, int(workers))

    threads = _pick(threads, 'EXTRACT_OCR_THREADS', plan, 'threads', 'auto')
    if str(threads).lower() == 'auto':
        threads = 1 if workers > 1 else max(1, ncpu)
    threads = max(1, int(threads))

    batch = int(_pick(batch, 'EXTRACT_OCR_BATCH', plan, 'batch', cfg['batch']))
    dpi = int(_pick(dpi, 'EXTRACT_OCR_DPI', plan, 'dpi', cfg['dpi']))

    opts = dict(use_cls=cfg['use_cls'], limit_type='max', limit_side_len=cfg['limit_side_len'],
                rec_batch_num=batch, intra_op_num_threads=threads)
    if device == 'cuda':
        opts['use_cuda'] = True
    elif device == 'dml':
        opts['use_dml'] = True

    return {'device': device, 'workers': workers, 'threads': threads, 'batch': batch, 'adaptive': adaptive,
            'dpi': dpi, 'preset': str(preset), 'engine': opts}


def _engine(engine_opts):
    global _OCR, _ACTIVE
    if _OCR is None:
        from rapidocr_onnxruntime import RapidOCR
        try:
            _OCR = RapidOCR(**engine_opts)
        except TypeError:
            # 老版本不认某些键：退回到最小可用集合
            basic = {"use_cls": engine_opts.get("use_cls", False)}
            if engine_opts.get("use_cuda"):
                basic["use_cuda"] = True
            if engine_opts.get("use_dml"):
                basic["use_dml"] = True
            _OCR = RapidOCR(**basic)
        _ACTIVE = dict(engine_opts)
    return _OCR


def ocr_array(arr, engine_opts=None):
    """numpy 数组直接进 OCR，省掉 PNG 编解码。"""
    res, _ = _engine(engine_opts or {}) (arr)
    if not res:
        return ""
    return "".join(x[1] for x in res if x and len(x) > 1 and x[1])


def ocr_png(path, engine_opts=None):
    """兼容旧接口：PNG 文件 -> 文字。"""
    import numpy as np
    from PIL import Image
    arr = np.array(Image.open(str(path)).convert("RGB"))
    return ocr_array(arr, engine_opts)


def _cache_path(pdf, page_no, dpi):
    h = hashlib.sha1(str(pdf).encode("utf-8")).hexdigest()[:12]
    return OCR_CACHE / ("%s_p%04d_%d.txt" % (h, page_no, dpi))


def _render(pdf, page_no, dpi):
    """渲染一页为 numpy RGB；后端由 src.core.pdfio 决定（默认 pypdfium2）。"""
    try:
        from src.core.pdfio import open_pdf
    except ImportError:
        from pdfio import open_pdf
    with open_pdf(pdf) as doc:
        return doc.render(page_no - 1, dpi=dpi)


def _ocr_page(job):
    """渲染一页并 OCR。低质量渲染没读出字时，会自动用 250dpi 重试一次（不静默降质）。"""
    pdf, page_no, dpi, engine_opts, escalate = job
    c = _cache_path(pdf, page_no, dpi)
    if c.exists():
        return c.read_text(encoding="utf-8")
    text = ocr_array(_render(pdf, page_no, dpi), engine_opts)
    if escalate:
        try:
            from scripts.resources import should_escalate
        except ImportError:
            from resources import should_escalate
        if should_escalate(text, dpi):
            hi = ocr_array(_render(pdf, page_no, 250), engine_opts)
            if len(hi.strip()) > len(text.strip()):
                print("  [ocr] p%d %ddpi 没读出内容，改 250dpi 重试：%d 字" % (
                    page_no, dpi, len(hi)), flush=True)
                text = hi
    OCR_CACHE.mkdir(parents=True, exist_ok=True)
    c.write_text(text, encoding="utf-8")
    return text


def _worker(job):
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    pdf, pages, dpi, engine_opts, escalate = job
    out = []
    for n in pages:
        try:
            out.append((n, _ocr_page((pdf, n, dpi, engine_opts, escalate))))
        except Exception as e:
            out.append((n, ""))
            print("  [ocr-fail] p%d %s" % (n, str(e)[:80]), flush=True)
    return out


def _run_wave(pdf, pages, dpi, workers, engine_opts, escalate):
    if workers <= 1 or len(pages) < 2:
        return dict(_worker((pdf, pages, dpi, engine_opts, escalate)))
    chunks = [[] for _ in range(workers)]
    for i, n in enumerate(pages):
        chunks[i % workers].append(n)
    jobs = [(pdf, c, dpi, engine_opts, escalate) for c in chunks if c]
    out = {}
    try:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for part in ex.map(_worker, jobs):
                out.update(dict(part))
        return out
    except (BrokenProcessPool, OSError):
        # 打包成单文件时，子进程环境可能不可用：退回串行，宁可慢也别失败
        if workers <= 1:
            raise
        print("[warn] 多进程不可用，改用串行 OCR（会慢一些）")
        for job in jobs:
            out.update(dict(_worker(job)))
        return out


def ocr_pages(pdf, page_numbers, dpi=150, workers=1, engine_opts=None, adaptive=False,
              escalate=True):
    """并行 OCR 若干页，返回 {页码: 文字}。

    adaptive=True 时按 CPU/内存实时增减并发（AIMD）：一波 3*workers 页，跑完重新采样。
    escalate=True 时，低质量渲染没读出字的页会用 250dpi 重试一次。
    """
    page_numbers = list(page_numbers)
    if not page_numbers:
        return {}
    engine_opts = engine_opts or {}
    workers = max(1, int(workers))

    if not adaptive or workers <= 1:
        return _run_wave(pdf, page_numbers, dpi, workers, engine_opts, escalate)

    try:
        from scripts.resources import Governor
    except ImportError:
        from resources import Governor

    gov = Governor(max_workers=workers)
    pending = list(page_numbers)
    cur = workers
    out = {}
    changes = 0
    while pending:
        wave = pending[: max(1, cur * 3)]
        pending = pending[len(wave):]
        out.update(_run_wave(pdf, wave, dpi, cur, engine_opts, escalate))
        nxt, why = gov.next_workers(cur)
        if why:
            print("  [adaptive] %s" % why, flush=True)
            changes += 1
        cur = nxt
    try:
        from scripts.resources import sample_load
        load, mem = sample_load()
        print("  [adaptive] 结束：并发 %d，cpu %.0f%%，内存 %.0f%%，调整 %d 次" % (
            cur, load * 100, mem * 100, changes), flush=True)
    except Exception:
        pass
    return out
