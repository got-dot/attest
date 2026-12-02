# -*- coding: utf-8 -*-
"""文档 → 分段文本（doc/docx/pdf/ppt/pptx/txt/csv/md），供分类使用。

输出：out/doc_text/<source>/<stem>.json
{"file":..., "kind":..., "segments":[{"start":"p1","end":"p1","text":"..."}]}

旧格式（.doc/.ppt）优先用 LibreOffice(soffice) 批量转成 docx/pptx 再解析，其次用 Word/PowerPoint COM。
soffice 可以在本机，也可以在 WSL 里（经 ssh 调用，见 EXTRACT_SOFFICE / EXTRACT_SSH_HOST）。
扫描版 PDF（每页 get_text 为空）与纯图片 doc 自动回退：渲图 → RapidOCR。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
CHUNK = 900
NL = chr(10)
BS = chr(92)


def read_text_file(p):
    for enc in ("utf-8", "utf-8-sig", "gbk", "cp936"):
        try:
            return p.read_text(encoding=enc)
        except Exception:
            continue
    return p.read_text(encoding="utf-8", errors="ignore")


def chunk_text(text, label="c"):
    text = re.sub(r"[ \t]+" + NL, NL, text).strip()
    out = []
    for i in range(0, len(text), CHUNK):
        out.append({"start": "%s%d" % (label, i // CHUNK + 1),
                    "end": "%s%d" % (label, i // CHUNK + 1),
                    "text": text[i:i + CHUNK]})
    return out


def docx_text(p):
    from docx import Document
    d = Document(str(p))
    parts = [x.text for x in d.paragraphs if x.text.strip()]
    for t in d.tables:
        for row in t.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return NL.join(parts)


# ---------- LibreOffice（本机跨平台；远程可选） ----------

_SOFFICE = "unset"
_WIN_SOFFICE = (
    "C:" + BS + "Program Files" + BS + "LibreOffice" + BS + "program" + BS + "soffice.exe",
    "C:" + BS + "Program Files (x86)" + BS + "LibreOffice" + BS + "program" + BS + "soffice.exe",
)


def to_remote_path(p):
    """本地路径 → 远端路径；ssh 到 WSL 时 D:\\x → /mnt/d/x，其余只转分隔符。"""
    raw = str(p)
    if len(raw) > 2 and raw[1] == ":" and raw[0].isalpha():
        return "/mnt/" + raw[0].lower() + raw[2:].replace(BS, "/")
    return str(Path(raw).resolve()).replace(BS, "/")


def win_to_wsl(p):
    """旧名，保留兼容。"""
    return to_remote_path(p)


def _runner():
    """子进程入口：Windows 隐藏控制台，其它平台就是 subprocess.run。"""
    try:
        from src.core.proc import run_hidden
        return run_hidden
    except Exception:
        return subprocess.run


def _ssh_cmd(host):
    return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, "soffice"]


def _ssh_soffice_ok(host):
    """探测远端有没有 soffice（Windows 侧借 WSL 时才用，最多花 5 秒）。"""
    try:
        r = _runner()(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=4", host, "command -v soffice"],
                      capture_output=True, text=True, timeout=8,
                      encoding="utf-8", errors="replace")
        return r.returncode == 0 and "soffice" in (r.stdout or "")
    except Exception:
        return False


def soffice_cmd():
    """调用前缀：EXTRACT_SOFFICE > 本机 soffice > Windows 安装目录 > EXTRACT_SSH_HOST（显式才走远程）。"""
    global _SOFFICE
    if _SOFFICE != "unset":
        return _SOFFICE
    exe = os.getenv("EXTRACT_SOFFICE")
    host = os.getenv("EXTRACT_SSH_HOST")
    found = shutil.which("soffice")
    if exe:
        cmd = [exe]
    elif found:
        cmd = [found]
    elif os.name == "nt" and any(os.path.exists(x) for x in _WIN_SOFFICE):
        cmd = [next(x for x in _WIN_SOFFICE if os.path.exists(x))]
    elif host:
        cmd = _ssh_cmd(host)
    elif os.name == "nt" and shutil.which("ssh") and _ssh_soffice_ok("wsl"):
        # Windows 没装 LibreOffice 时，沿用老路子借 WSL 里的 soffice（只探测一次）
        cmd = _ssh_cmd("wsl")
    else:
        cmd = None
    _SOFFICE = cmd
    return cmd


SOFFICE_HINT = ("没找到 soffice：装 LibreOffice（两个平台都行），"
                "或用 EXTRACT_SOFFICE 指向可执行文件，或设 EXTRACT_SSH_HOST 走远程转换。")


def is_remote(cmd):
    return bool(cmd) and os.path.basename(cmd[0]).lower() in ("ssh", "ssh.exe", "wsl", "wsl.exe")


def q(arg):
    """远程命令里引用单个参数（ssh 会把参数拼成一行交给远端 shell）。"""
    return "'" + str(arg).replace("'", "'" + BS + "''") + "'"


def soffice_run(cmd, timeout=420):
    """跑 soffice；ssh 偶发被重置 → 重试 3 次。"""
    run = _runner()
    last = None
    for _ in range(3):
        last = run(cmd, capture_output=True, text=True, timeout=timeout,
                   encoding="utf-8", errors="replace")
        if last.returncode == 0:
            return last
        time.sleep(2)
    return last


def soffice_args(remote, outdir, srcs, target_ext):
    """拼 --convert-to 那一串；远程时整体作为一个参数传（保留引号）。"""
    head = ["--headless", "--norestore", "--convert-to", target_ext.lstrip(".")]
    if remote:
        return " ".join(q(x) for x in head + ["--outdir", outdir] + list(srcs))
    return head + ["--outdir", outdir] + list(srcs)


def convert_batch(files, tmpdir, target_ext):
    """一次 soffice 调用转多个文件；返回 {原文件: 转换后文件}。"""
    base = soffice_cmd()
    out = {}
    if not base or not files:
        return out
    remote = is_remote(base)
    outdir = to_remote_path(tmpdir) if remote else str(tmpdir)
    srcs = [to_remote_path(p) if remote else str(p) for p in files]
    args = soffice_args(remote, outdir, srcs, target_ext)
    cmd = base + ([args] if remote else args)
    r = soffice_run(cmd)
    for p in files:
        dst = Path(tmpdir) / (p.stem + target_ext)
        if dst.exists():
            out[p] = dst
    if len(out) < len(files):
        err = ((r.stderr or "") + (r.stdout or "")).strip()[:300]
        print("[soffice] %d/%d 转换成功 %s" % (len(out), len(files), err), flush=True)
    return out


def convert_one(p, tmpdir, target_ext):
    base = soffice_cmd()
    if not base:
        raise RuntimeError(SOFFICE_HINT)
    remote = is_remote(base)
    outdir = to_remote_path(tmpdir) if remote else str(tmpdir)
    src = to_remote_path(p) if remote else str(p)
    args = soffice_args(remote, outdir, [src], target_ext)
    cmd = base + ([args] if remote else args)
    r = soffice_run(cmd)
    dst = Path(tmpdir) / (p.stem + target_ext)
    if not dst.exists():
        raise RuntimeError("soffice 转换失败: %s" % (((r.stderr or "") + (r.stdout or "")).strip()[:200]))
    return dst


def convert_doc_com(p, tmpdir):
    """Windows + 已装 Word 的兜底路径（可选，不装 pywin32 也能跑）。"""
    import win32com.client as win32
    word = win32.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        d = word.Documents.Open(str(p), ReadOnly=True, AddToRecentFiles=False)
        dst = Path(tmpdir) / (p.stem + ".docx")
        d.SaveAs2(str(dst), FileFormat=16)
        d.Close(False)
        return dst
    finally:
        try:
            word.Quit()
        except Exception:
            pass


# ---------- OCR ----------

_OCR = None


def ocr_engine():
    from scripts.ocr_engine import ocr_engine as _engine
    return _engine()


def ocr_png(path):
    from scripts.ocr_engine import ocr_png as _png
    return _png(path)


# ---------- PDF ----------

def pdf_pages(p, ocr=True, ocr_max=0, dpi=150, workers=1, engine_opts=None, adaptive=False):
    """按页取文本；没有文本层的页（扫描件）渲图走 OCR。有文本的页不重复 OCR。"""
    try:
        from src.core.pdfio import open_pdf
    except ImportError:
        from pdfio import open_pdf

    texts = {}
    need = []
    with open_pdf(p) as doc:
        total = len(doc)
        for i in range(total):
            t = doc.text(i)
            if t:
                texts[i + 1] = t
            elif ocr and (ocr_max == 0 or len(need) < ocr_max):
                need.append(i + 1)
    if need:
        try:
            from scripts.ocr_engine import ocr_pages
        except ImportError:  # 单文件直接运行
            from ocr_engine import ocr_pages
        print("  [ocr] %d 页待识别（dpi=%d, workers=%d）" % (len(need), dpi, workers), flush=True)
        got = ocr_pages(p, need, dpi=dpi, workers=workers, engine_opts=engine_opts,
                        adaptive=adaptive)
        for k, v in got.items():
            if v:
                texts[k] = v
    return [{"start": "p%d" % i, "end": "p%d" % i, "text": texts[i]} for i in sorted(texts) if texts[i]]


def doc_via_pdf_ocr(p, ocr_max=0, dpi=150, workers=1, engine_opts=None, adaptive=False):
    """纯图片的 doc（如 T教画线.doc）：转 PDF 后逐页 OCR。"""
    tmp = tempfile.mkdtemp(prefix="dococr_")
    try:
        pdf = convert_one(p, tmp, ".pdf")
        return pdf_pages(pdf, ocr=True, ocr_max=ocr_max, dpi=dpi, workers=workers,
                         engine_opts=engine_opts, adaptive=adaptive)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------- PPT ----------

def ppt_slides_com(p):
    import win32com.client as win32
    app = win32.DispatchEx("PowerPoint.Application")
    try:
        pres = app.Presentations.Open(str(p), ReadOnly=True, WithWindow=False)
        out = []
        for i in range(1, pres.Slides.Count + 1):
            s = pres.Slides(i)
            parts = []
            for j in range(1, s.Shapes.Count + 1):
                sh = s.Shapes(j)
                try:
                    if sh.HasTextFrame and sh.TextFrame.HasText:
                        parts.append(sh.TextFrame.TextRange.Text)
                except Exception:
                    pass
            t = NL.join(parts).strip()
            if t:
                out.append({"start": "s%d" % i, "end": "s%d" % i, "text": t})
        pres.Close()
        return out
    finally:
        try:
            app.Quit()
        except Exception:
            pass


def pptx_slides(p):
    from pptx import Presentation
    pres = Presentation(str(p))
    out = []
    for i, slide in enumerate(pres.slides, 1):
        parts = []
        for sh in slide.shapes:
            if sh.has_text_frame and sh.text_frame.text.strip():
                parts.append(sh.text_frame.text)
        t = NL.join(parts).strip()
        if t:
            out.append({"start": "s%d" % i, "end": "s%d" % i, "text": t})
    return out


def source_of(p, bases):
    """推断 out/doc_text/<source>/ 的 source：优先取 raw 下的顶层目录名。"""
    cur = p.parent
    while cur != cur.parent:
        if cur.parent.name.lower() == "raw":
            return cur.name
        cur = cur.parent
    for b in bases:
        try:
            rel = p.relative_to(b)
        except ValueError:
            continue
        if len(rel.parts) > 1:
            return rel.parts[0]
    return "misc"


def preconvert(files, tmpdir):
    """把所有 .doc/.ppt 批量转一份，返回 {原文件: 转换后文件}。"""
    out = {}
    for ext, tgt in ((".doc", ".docx"), (".ppt", ".pptx")):
        batch = [p for p in files if p.suffix.lower() == ext]
        if not batch:
            continue
        stems = {}
        for p in batch:
            stems.setdefault(p.stem.lower(), []).append(p)
        dup = {k for k, v in stems.items() if len(v) > 1}
        for p in batch:
            if p.stem.lower() in dup:
                try:
                    out[p] = convert_one(p, tmpdir, tgt)
                except Exception as e:
                    print("[soffice-miss]", p.name, str(e)[:120], flush=True)
        batch = [p for p in batch if p.stem.lower() not in dup]
        if batch:
            out.update(convert_batch(batch, tmpdir, tgt))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", "--in", dest="src", nargs="+", default=None,
                    help="要处理的目录（默认 raw；--in 是别名）")
    ap.add_argument("--out", default=str(ROOT / "out" / "doc_text"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-pdf-ocr", action="store_true", help="关闭扫描件 OCR 回退")
    ap.add_argument("--pdf-ocr-max", type=int, default=0, help="每份文件最多 OCR 页数（0=不限）")
    ap.add_argument("--ocr-dpi", default=None, help="扫描页渲染 dpi（默认读自调优结果，否则 150）")
    ap.add_argument("--ocr-workers", default=None, help="OCR 并行进程数（auto / 数字）")
    ap.add_argument("--ocr-device", default=None, help="cpu / cuda / dml / auto")
    ap.add_argument("--ocr-threads", default=None, help="每进程 ORT 线程数")
    ap.add_argument("--ocr-batch", default=None, help="识别批大小")
    ap.add_argument("--ocr-preset", default=None, help="book / lecture")
    ap.add_argument("--ocr-adaptive", default=None, help="auto/on/off：按 CPU/内存实时增减并发")
    ap.add_argument("--print-config", action="store_true", help="打印生效的 OCR 配置后退出")
    ap.add_argument("--force", action="store_true", help="已有产物也重跑")
    ap.add_argument("--only-failed", action="store_true", help="只重跑上次失败的文件")
    ap.add_argument("-q", "--quiet", action="store_true", help="不逐文件打印")
    args = ap.parse_args()

    from src.core.fsutil import atomic_write_text, append_jsonl, read_jsonl, stage_lock

    srcs = args.src or [str(Path(os.getenv("EXTRACT_RAW") or (ROOT.parents[1] / "raw")))]
    ocr_opts = None
    if not args.no_pdf_ocr or True:
        try:
            from scripts import ocr_engine
        except ImportError:
            from ocr_engine import ocr_engine
        ocr_opts = ocr_engine.resolve_opts(device=args.ocr_device, workers=args.ocr_workers,
                                           threads=args.ocr_threads, batch=args.ocr_batch,
                                           dpi=args.ocr_dpi, preset=args.ocr_preset, adaptive=args.ocr_adaptive)
        if args.print_config:
            print(json.dumps({"effective": ocr_opts, "plan": ocr_engine.load_plan()},
                             ensure_ascii=False, indent=2))
            return
        if not args.quiet:
            print("[ocr-config] device=%s workers=%d threads=%d dpi=%d batch=%d preset=%s adaptive=%s" % (
                ocr_opts["device"], ocr_opts["workers"], ocr_opts["threads"],
                ocr_opts["dpi"], ocr_opts["batch"], ocr_opts["preset"], ocr_opts["adaptive"]), flush=True)

    outroot = Path(args.out)
    fail_log = ROOT / "out" / "logs" / "failures_docs.jsonl"
    prev_failed = {r.get("path") for r in read_jsonl(fail_log)} if args.only_failed else set()

    files = []
    for base in srcs:
        for r, _d, fs in os.walk(base):
            for f in fs:
                if os.path.splitext(f)[1].lower() in {".doc", ".docx", ".pdf", ".ppt", ".pptx",
                                                      ".txt", ".csv", ".md", ".htm", ".html"}:
                    files.append(Path(r) / f)
    files.sort()
    if prev_failed:
        files = [p for p in files if str(p) in prev_failed]
        if not files:
            print("没有上次失败的文件需要重跑。")
            return
    if args.limit:
        files = files[:args.limit]

    targets = {}
    for p in files:
        targets[p] = outroot / source_of(p, srcs) / (p.stem + ".json")

    stats = {"files": len(files), "ok": 0, "skip": 0, "fail": 0}
    failures = []
    t0 = time.time()

    with stage_lock("docs"):
        atomic_write_text(fail_log, "")
        tmpdir = tempfile.mkdtemp(prefix="doctext_")
        pending = [p for p in files
                   if args.force or not targets[p].exists()
                   or targets[p].stat().st_mtime < p.stat().st_mtime]
        stats["skip"] = len(files) - len(pending)
        if not args.quiet:
            print("[docs] %d 个文件：待处理 %d，跳过（已有且未变） %d" % (
                len(files), len(pending), stats["skip"]), flush=True)

        converted = preconvert(pending, tmpdir)
        ocr_on = not args.no_pdf_ocr
        for p in pending:
            try:
                kind = p.suffix.lower()
                if kind in {".txt", ".csv", ".md", ".htm", ".html"}:
                    segs = chunk_text(read_text_file(p), "c")
                elif kind == ".docx":
                    segs = chunk_text(docx_text(p), "c")
                elif kind == ".doc":
                    if p not in converted:
                        raise RuntimeError("转换失败：" + SOFFICE_HINT)
                    txt = docx_text(converted[p])
                    if txt.strip():
                        segs = chunk_text(txt, "c")
                    elif ocr_on:
                        if not args.quiet:
                            print("  [ocr] %s 无文字层，转 PDF 后 OCR" % p.name, flush=True)
                        segs = doc_via_pdf_ocr(p, args.pdf_ocr_max, ocr_opts["dpi"],
                                               ocr_opts["workers"], ocr_opts["engine"],
                                               ocr_opts["adaptive"])
                    else:
                        segs = []
                elif kind == ".pdf":
                    segs = pdf_pages(p, ocr=ocr_on, ocr_max=args.pdf_ocr_max,
                                     dpi=ocr_opts["dpi"], workers=ocr_opts["workers"],
                                     engine_opts=ocr_opts["engine"])
                elif kind == ".pptx":
                    segs = pptx_slides(p)
                elif kind == ".ppt":
                    if p not in converted:
                        raise RuntimeError("转换失败：" + SOFFICE_HINT)
                    segs = pptx_slides(converted[p])
                else:
                    continue
                if not segs:
                    raise RuntimeError("没有提取到文字")
                target = targets[p]
                atomic_write_text(target, json.dumps({"file": p.stem, "kind": kind,
                                                      "segments": segs}, ensure_ascii=False))
                stats["ok"] += 1
                if not args.quiet:
                    print("[ok] %-50s %3d 段" % (p.name[:50], len(segs)), flush=True)
            except Exception as e:
                stats["fail"] += 1
                failures.append({"path": str(p), "error": str(e)[:200]})
                print("[FAIL]", p.name, str(e)[:160], flush=True)
        if failures:
            append_jsonl(fail_log, failures)
        shutil.rmtree(tmpdir, ignore_errors=True)

    dt = time.time() - t0
    print("")
    print("完成：新增 %d，跳过 %d，失败 %d，用时 %.1fs" % (
        stats["ok"], stats["skip"], stats["fail"], dt))
    if failures:
        print("失败清单：%s（重跑：attest docs --only-failed）" % fail_log)
    print(json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()