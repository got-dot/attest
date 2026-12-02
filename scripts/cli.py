# -*- coding: utf-8 -*-
"""attest —— 证据提取与举证的唯一入口。

attest             # 默认 = status
attest status [--json] # 一屏：进度 + 哪些阶段过期 + 下一步该跑什么
attest doctor          # 环境自检：依赖/外部工具/模型/密钥/磁盘
attest docs            # 文档提取（默认 raw -> out/doc_text，已有产物跳过）
attest asr             # 视频转写（默认 raw -> out/asr_sv）
attest evidence        # 证据层四步：merge -> pack -> review -> backfill
attest handoff         # 导出交接层
attest index           # 重建引文索引（FTS5）
attest ask "关键词" # 检索证据并拼成 LLM 可用的上下文包裹（--llm 才调模型）
attest subtitle --in <视频> # 导出字幕（SRT / VTT），复用已有转写
attest init            # 交互式生成领域配置（config/<name>.json）
attest review          # 逐条复核（TUI）：疑似转述/数字不符
attest panel           # 任务面板（TUI）
attest test            # 跑测试

任何子命令后面多出来的参数，原样透传给底层模块。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
sys.path.insert(0, str(ROOT))

from src.core.paths import raw_root as _raw_root  # noqa: E402
RAW = _raw_root()

OK, BAD, WARN = "✅", "❌", "⚠️ "


def _py():
    return sys.executable


def _run(mod, *args, env_extra=None):
    """跑一个子模块。打包后没有 python 可执行文件，改成同进程调用 main()。"""
    if getattr(sys, "frozen", False):
        import importlib
        old_argv = sys.argv
        sys.argv = [mod] + list(args)
        try:
            m = importlib.import_module(mod)
            rc = m.main() if hasattr(m, "main") else 0
            return int(rc or 0)
        finally:
            sys.argv = old_argv
    env = os.environ.copy()
    env.setdefault("PYTHONIOENCODING", "utf-8")
    if env_extra:
        env.update(env_extra)
    return subprocess.call([_py(), "-m", mod, *args], cwd=str(ROOT), env=env)


# ---------------- status ----------------

def _counts():
    from src import status as st
    data = {"raw": str(RAW), "raw_ok": RAW.is_dir()}
    if data["raw_ok"]:
        media = st.files(RAW, st.MEDIA_EXT)
        docs = st.files(RAW, st.DOC_EXT)
        asr = {p.stem for p in (st.OUT / "asr_sv").rglob("*.jsonl")}
        dt = st.stems(st.OUT / "doc_text")
        data["asr"] = [sum(1 for m in media if m.stem in asr), len(media)]
        data["docs"] = [sum(1 for d in docs if d.stem in dt), len(docs)]
    ev = st.OUT / "evidence"
    ho = st.OUT / "handoff"
    data["evidence"] = {n: st.count_lines(ev / n) for n in
                        ("rules_unreviewed.jsonl", "rules_semantic.jsonl",
                         "rules_final.jsonl", "rules_aligned.jsonl")}
    data["handoff"] = {n: st.count_lines(ho / n) for n in
                       ("items_rules_v1.jsonl", "items_noise.jsonl", "items_image_ocr.jsonl")}
    tight = ev / "quotes_tight.jsonl"
    if tight.exists():
        rows = [json.loads(x) for x in tight.read_text(encoding="utf-8").splitlines() if x.strip()]
        total = max(1, len(rows))
        data["quotes"] = {
            "rows": len(rows),
            "verbatim": round(100 * sum(1 for r in rows if r.get("verbatim")) / total, 1),
            "locatable": round(100 * sum(1 for r in rows if r.get("verbatim") or (r.get("coverage") or 0) >= 0.8) / total, 1),
        }
    return data


def _fresh():
    from scripts import freshness as fr
    return fr.plan()


def _fmt_pair(label, pair, width=12):
    done, total = pair
    pct = (100.0 * done / total) if total else 0.0
    return "%-*s %5d/%-5d %5.1f%%" % (width, label, done, total, pct)


def cmd_status(args):
    data = _counts()
    rows = _fresh()
    if "--json" in args:
        print(json.dumps({"counts": data, "stages": rows}, ensure_ascii=False, indent=2))
        return 0

    print("attest   %s" % time.strftime("%Y-%m-%d %H:%M:%S"))
    if not data.get("raw_ok"):
        print("  %s raw 不可读：%s（设 EXTRACT_RAW）" % (BAD, data.get("raw")))
    else:
        print("  " + _fmt_pair("转写", data.get("asr", (0, 0))) + "    "
              + _fmt_pair("文档", data.get("docs", (0, 0))))
    ev, ho = data.get("evidence", {}), data.get("handoff", {})
    print("  %-12s %s" % ("证据", " / ".join("%s %s" % (n.split("_")[-1].replace(".jsonl", ""), v)
                                            for n, v in ev.items() if v)))
    print("  %-12s %s" % ("交接", " / ".join("%s %s" % (n.replace("items_", "").replace(".jsonl", ""), v)
                                            for n, v in ho.items() if v)))
    try:
        from src.core import lineage
        hm = lineage.load(ROOT / "out" / "handoff")
        if hm:
            print("  %-12s %s  run %s%s" % ("交接血缘", hm.get("generated_at"),
                                            hm.get("run_id"),
                                            "" if not hm.get("git_dirty") else "（工作区有未提交改动）"))
    except Exception:
        pass
    q = data.get("quotes")
    if q:
        print("  %-12s %d 条：逐字 %.1f%%，可定位 %.1f%%" % ("引文", q["rows"], q["verbatim"], q["locatable"]))

    print("")
    icon = {"fresh": OK, "stale": "!", "missing": BAD, "unknown": "?"}
    todo = []
    for r in rows:
        print("  %s %-9s %-8s %s" % (icon.get(r["state"], "?"), r["stage"], r["state"], r["why"]))
        if r["state"] in ("stale", "missing"):
            todo.append(r["stage"])
    print("")
    if todo:
        print("下一步：attest %s" % todo[0] + ("（还有 %d 个阶段）" % (len(todo) - 1) if len(todo) > 1 else ""))
    else:
        print("全部阶段都是最新的。")
    return 0


# ---------------- doctor ----------------

def cmd_doctor(args):
    problems = []

    def ok(msg):
        print("  %s %s" % (OK, msg))

    def bad(msg, fix):
        print("  %s %s" % (BAD, msg))
        print("      -> %s" % fix)
        problems.append(msg)

    def warn(msg):
        print("  %s %s" % (WARN, msg))

    print("attest 环境自检   %s" % time.strftime("%H:%M:%S"))
    ok("python %s" % sys.version.split()[0])
    if sys.prefix != getattr(sys, "base_prefix", sys.prefix):
        ok("虚拟环境 %s" % Path(sys.prefix).name)
    else:
        warn("不在虚拟环境里（建议 ./bootstrap.sh 或 .venv\\Scripts\\python.exe）")

    deps = ["pypdfium2", "docx", "pptx", "rapidocr_onnxruntime", "onnxruntime", "pydantic", "requests"]
    missing = []
    for d in deps:
        try:
            __import__(d)
        except Exception:
            missing.append(d)
    if missing:
        bad("依赖缺 %s" % ", ".join(missing), "pip install -r requirements.txt")
    else:
        ok("依赖 %d/%d" % (len(deps), len(deps)))

    for exe, why in (("ffmpeg", "视频转写需要"), ("ffprobe", "抽帧/时长需要")):
        if shutil.which(exe):
            ok("%s %s" % (exe, why))
        else:
            bad("%s 不在 PATH（%s）" % (exe, why), "装 ffmpeg，或把它的目录加进 PATH")

    try:
        from scripts import doc_extract as de
        cmd = de.soffice_cmd()
    except Exception:
        cmd = None
    if cmd:
        ok("soffice %s（.doc/.ppt 转换）" % (cmd[0] if len(cmd) == 1 else "ssh " + cmd[-2]))
    else:
        warn("没有 soffice：.doc/.ppt 会跳过（装 LibreOffice 或设 EXTRACT_SOFFICE）")

    if RAW.is_dir():
        n = sum(1 for _ in RAW.rglob("*"))
        ok("raw 可读：%s（%d 个条目）" % (RAW, n))
    else:
        bad("raw 不可读：%s" % RAW, "设 EXTRACT_RAW 指向素材根目录")

    models = ROOT / ".cache" / "models"
    if models.is_dir() and any(models.iterdir()):
        ok("ASR 模型缓存就绪")
    else:
        warn("ASR 模型缓存为空（首次转写会自动下载）")

    key = os.getenv("DEEPSEEK_API_KEY")
    if not key:
        env = ROOT / ".env"
        if env.exists() and "DEEPSEEK_API_KEY" in env.read_text(encoding="utf-8", errors="ignore"):
            ok("DEEPSEEK_API_KEY 来自 .env")
        else:
            bad("没有 DEEPSEEK_API_KEY", "写进项目根 .env，或在 Windows 侧设好环境变量（分类/判同/对齐要用）")
    else:
        ok("DEEPSEEK_API_KEY 已设置")

    free = shutil.disk_usage(str(ROOT)).free / (1024 ** 3)
    if free < 5:
        bad("磁盘只剩 %.1fG" % free, "清理 out/ 或 archive/")
    else:
        ok("磁盘剩余 %.1fG" % free)

    try:
        from scripts import quote_index as qi
        if qi.DB.exists():
            age = time.time() - qi.DB.stat().st_mtime
            if age > 86400 * 7:
                warn("引文索引一周没重建（attest index）")
            else:
                ok("引文索引存在")
        else:
            warn("还没有引文索引（attest index）")
    except Exception:
        pass

    print("")
    if problems:
        print("%d 个问题需要处理" % len(problems))
        return 1
    print("环境正常。")
    return 0


# ---------------- 子命令分发 ----------------

def _passthrough(args):
    return [a for a in args if not a.startswith("--et-")]


def cmd_docs(args):
    extra = _passthrough(args)
    if not any(a in ("--in", "--src") for a in extra):
        extra = ["--in", str(RAW)] + extra
    if "--out" not in extra:
        extra += ["--out", str(ROOT / "out" / "doc_text")]
    return _run("scripts.doc_extract", *extra)


def cmd_asr(args):
    extra = _passthrough(args)
    if "--in" not in extra:
        extra = ["--in", str(RAW)] + extra
    if "--out" not in extra:
        extra += ["--out", str(ROOT / "out" / "asr_sv")]
    return _run("scripts.asr_only", *extra)


def _record(stage, folder, model=None):
    try:
        from src.core import lineage
        p = lineage.record(stage, folder, {"model": model} if model else None)
        print("[meta] %s" % p)
    except Exception as e:
        print("[meta] 跳过（%s）" % str(e)[:60])


def cmd_evidence(args):
    steps = [
        ("scripts.merge_all", []),
        ("scripts.evidence_pack", ["--in", str(ROOT / "out" / "_all" / "all_segments.jsonl")]),
        ("scripts.review_check", []),
        ("scripts.backfill_quotes", ["--min-score", "0.4"]),
    ]
    for mod, a in steps:
        print("== %s ==" % mod, flush=True)
        code = _run(mod, *a)
        if code != 0:
            print("!! %s 失败（退出码 %d），已停止" % (mod, code))
            return code
    _record("evidence", ROOT / "out" / "evidence")
    return 0


def cmd_handoff(args):
    extra = _passthrough(args)
    if "--in" not in extra:
        extra = ["--in", str(ROOT / "out" / "evidence" / "rules_aligned.jsonl")] + extra
    code = _run("scripts.export_handoff", *extra)
    if code == 0:
        _record("handoff", ROOT / "out" / "handoff")
    return code


def cmd_index(args):
    return _run("scripts.quote_index", "--build", *_passthrough(args))


def cmd_panel(args):
    return _run("scripts.panel", *_passthrough(args))


def cmd_ask(args):
    return _run("scripts.ask", *_passthrough(args))


def cmd_review(args):
    return _run("scripts.review", *_passthrough(args))


def cmd_init(args):
    return _run("scripts.init_config", *args)


def cmd_subtitle(args):
    return _run("scripts.subtitle", *args)


def cmd_test(args):
    return _run("pytest", *_passthrough(args))


COMMANDS = {
    "status": cmd_status,
    "doctor": cmd_doctor,
    "docs": cmd_docs,
    "asr": cmd_asr,
    "evidence": cmd_evidence,
    "handoff": cmd_handoff,
    "index": cmd_index,
    "panel": cmd_panel,
    "ask": cmd_ask,
    "review": cmd_review,
    "subtitle": cmd_subtitle,
    "init": cmd_init,
    "test": cmd_test,
}

HELP = __doc__


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        return cmd_status([])
    if argv[0] in ("-h", "--help", "help"):
        print(HELP)
        return 0
    if argv[0] in ("-V", "--version", "version"):
        print("attest")
        return 0
    name, rest = argv[0], argv[1:]
    if name not in COMMANDS:
        print("未知子命令：%s\n" % name)
        print(HELP)
        return 2
    return COMMANDS[name](rest)


if __name__ == "__main__":
    if getattr(sys, "frozen", False):
        import multiprocessing
        multiprocessing.freeze_support()   # 单文件版必须：否则子进程会重跑主程序
    sys.exit(main())
