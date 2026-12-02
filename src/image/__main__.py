import argparse
import hashlib
import json
import os
import re
import struct
import subprocess
import threading
import zipfile
from pathlib import Path

from src.core import config, llm, proc, runner, validate
from src.core.schema import Content, Item, Locator, Source, Validator

PROMPT = Path(__file__).with_name("prompt.md").read_text(encoding="utf-8")
CONVERT_PS1 = Path(__file__).with_name("convert_doc.ps1")
CONVERT_PPT_PS1 = Path(__file__).with_name("convert_ppt.ps1")
IMG_EXT = {".png", ".jpg", ".jpeg"}


def format_seconds(sec):
    if sec is None:
        return None
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}"


def frame_time(name):
    m = re.match(r"v(\d+)_(\d+)", name)
    if not m:
        return None, None
    prefix = f"v{int(m.group(1)):02d}"
    idx = int(m.group(2))
    return prefix, max(0, (idx - 1) * 5)


def _jpeg_size(data):
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        i += 2
        if marker in (0xD8, 0xD9):
            continue
        if i + 2 > len(data):
            break
        length = struct.unpack(">H", data[i : i + 2])[0]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            if i + 7 <= len(data):
                h, w = struct.unpack(">HH", data[i + 3 : i + 7])
                return w, h
            break
        i += length
    return None


def image_size(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data[:2] == b"\xff\xd8":
        return _jpeg_size(data)
    return None


def load_index(path):
    if not path or not Path(path).exists():
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {d.get("prefix"): d.get("video") for d in data if d.get("prefix")}


def load_frame_index(path):
    """新视频工具写的逐帧索引：frame/video/seconds/time/is_chart。"""
    if not path or not Path(path).exists():
        return None
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list) and data and isinstance(data[0], dict) and "frame" in data[0]:
        return {d["frame"]: d for d in data}
    return None


MSG_NOT_WINDOWS = ('旧管线 src.text / src.image 的 Office 转换依赖 Windows COM；当前平台不是 Windows，请改用 python -m scripts.doc_extract（已跨平台）。')


def convert_doc(doc_path, docx_path):
    if os.name != "nt":
        raise RuntimeError(MSG_NOT_WINDOWS)
    docx_path.parent.mkdir(parents=True, exist_ok=True)
    if docx_path.exists() and docx_path.stat().st_size > 0:
        return docx_path
    r = proc.run_hidden(
        [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(CONVERT_PS1.resolve()),
            "-In", str(Path(doc_path).resolve()),
            "-Out", str(Path(docx_path).resolve()),
        ],
        timeout=300,
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(
            "Word 转换失败：\nSTDERR:\n"
            + (r.stderr or "")[-1500:]
            + "\nSTDOUT:\n"
            + (r.stdout or "")[-500:]
        )
    return docx_path


def collect_doc_images(doc_path, prepared_dir, seen_hashes):
    """doc → docx → word/media；按尺寸过滤 + 哈希去重。"""
    stem = doc_path.stem
    docx = convert_doc(doc_path, prepared_dir / "docx" / f"{stem}.docx")
    images_dir = prepared_dir / "images" / stem
    images_dir.mkdir(parents=True, exist_ok=True)

    total = dropped = dup = kept = 0
    inputs = []
    with zipfile.ZipFile(docx) as z:
        media = [n for n in z.namelist() if n.startswith("word/media/") and not n.endswith("/")]
        for n in media:
            total += 1
            data = z.read(n)
            size = image_size(data)
            if size and (size[0] < 100 or size[1] < 100):
                dropped += 1
                continue
            h = hashlib.md5(data).hexdigest()
            if h in seen_hashes:
                dup += 1
                continue
            ext = Path(n).suffix.lower()
            if ext not in IMG_EXT:
                dropped += 1
                continue
            seen_hashes.add(h)
            out = images_dir / Path(n).name
            if not out.exists():
                out.write_bytes(data)
            inputs.append(
                {
                    "path": out,
                    "source_file": doc_path.name,
                    "image_id": f"{stem}/{Path(n).name}",
                    "time": None,
                }
            )
            kept += 1
    stats = {"file": doc_path.name, "total": total, "kept": kept, "dropped": dropped, "duplicate": dup}
    return inputs, stats


def collect_frame_images(frames_dir, index_path, chart_only=True, legacy_index=None):
    per = load_frame_index(index_path)
    legacy_index = legacy_index or {}
    inputs = []
    for p in sorted(frames_dir.iterdir()):
        if not (p.is_file() and p.suffix.lower() in IMG_EXT):
            continue
        if per is not None:
            meta = per.get(p.name)
            if not meta:
                if chart_only:
                    continue
                meta = {}
            if chart_only and not meta.get("is_chart", True):
                continue
            inputs.append(
                {
                    "path": p,
                    "source_file": meta.get("video") or p.name,
                    "image_id": p.name,
                    "time": meta.get("time"),
                    "frame_id": p.name,
                }
            )
            continue
        prefix, seconds = frame_time(p.name)
        inputs.append(
            {
                "path": p,
                "source_file": legacy_index.get(prefix) or p.name,
                "image_id": p.name,
                "time": format_seconds(seconds),
                "frame_id": p.name,
            }
        )
    return inputs


def collect_ppt_images(ppt_path, prepared_dir):
    """ppt/pptx → 每页 PNG + slides.txt（PowerPoint COM）。"""
    stem = re.sub(r'[<>:"/\\|?*]+', '_', ppt_path.stem).strip().rstrip('.')
    out_dir = prepared_dir / "slides" / stem
    out_dir.mkdir(parents=True, exist_ok=True)
    pngs = sorted(out_dir.glob("slide_*.png"))
    if not pngs:
        r = proc.run_hidden(
            [
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(CONVERT_PPT_PS1.resolve()),
                "-In", str(Path(ppt_path).resolve()),
                "-OutDir", str(out_dir.resolve()),
            ],
            timeout=600,
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(
                "PPT 导出失败：\nSTDERR:\n"
                + (r.stderr or "")[-1500:]
                + "\nSTDOUT:\n"
                + (r.stdout or "")[-500:]
            )
        pngs = sorted(out_dir.glob("slide_*.png"))
    inputs = [
        {
            "path": p,
            "source_file": ppt_path.name,
            "image_id": f"{stem}/{p.name}",
            "time": None,
        }
        for p in pngs
    ]
    stats = {"file": ppt_path.name, "total": len(pngs), "kept": len(pngs), "dropped": 0, "duplicate": 0}
    return inputs, stats


def collect_inputs(in_path, prepared_dir, need=None, chart_only=True):
    p = Path(in_path)
    seen_hashes = set()
    inputs = []
    coverage = []

    if p.is_dir():
        docs = sorted(p.glob("*.doc"))
        if docs:
            for doc in docs:
                got, stats = collect_doc_images(doc, prepared_dir, seen_hashes)
                inputs.extend(got)
                coverage.append(stats)
                if need and len(inputs) >= need:
                    return inputs[:need], coverage
            return inputs, coverage
        ppts = sorted(p.glob("*.ppt")) + sorted(p.glob("*.pptx"))
        if ppts:
            for ppt in ppts:
                got, stats = collect_ppt_images(ppt, prepared_dir)
                inputs.extend(got)
                coverage.append(stats)
                if need and len(inputs) >= need:
                    return inputs[:need], coverage
            return inputs, coverage
        # 帧目录：优先读 frames_index.json（含 is_chart）
        idx_path = None
        for cand in (p / "frames_index.json", p.parent / "frames_index.json"):
            if cand.exists():
                idx_path = str(cand)
                break
        return collect_frame_images(
            p, idx_path, chart_only=chart_only, legacy_index=load_index(idx_path)
        ), coverage

    if p.suffix.lower() == ".doc":
        got, stats = collect_doc_images(p, prepared_dir, seen_hashes)
        return got, [stats]
    if p.suffix.lower() == ".docx":
        got, stats = collect_doc_images(p, prepared_dir, seen_hashes)
        return got, [stats]
    if p.suffix.lower() in {".ppt", ".pptx"}:
        got, stats = collect_ppt_images(p, prepared_dir)
        return got, [stats]
    if p.suffix.lower() in IMG_EXT:
        return [{"path": p, "source_file": p.name, "image_id": p.name, "time": None}], coverage
    raise SystemExit(f"不支持的输入：{p}")


def process(item, seen, lock):
    messages = llm.vision_messages(PROMPT, item["path"])
    data = llm.chat_json(messages, model=config.VISION_MODEL)
    note = (data.get("visual_note") or "").strip() or "无有效画面信息"
    dims = [str(x) for x in (data.get("dimensions") or [])]
    item_id = "image_" + item["image_id"].replace("/", "_").replace("\\", "_")
    flags = []
    confidence = "high"
    if note == "无有效画面信息" or "看不清" in note:
        flags.append("unclear_image")
        confidence = "low"
    obj = Item(
        item_id=item_id,
        kind="image",
        source=Source(
            file=item["source_file"],
            locator=Locator(frame_id=item.get("frame_id"), image_id=item["image_id"]),
            time=item.get("time"),
        ),
        content=Content(raw_quote=None, visual_note=note),
        dimensions=dims,
        quantification=None,
        execution=None,
        speaker=None,
        confidence=confidence,
        flags=flags,
        review=bool(flags),
        validator=Validator(
            quote_in_source=None,
            quant_in_source=None,
            exec_in_source=None,
            duplicate=False,
        ),
    )
    validate.mark_duplicate(obj, seen, lock)
    return [obj]


def main():
    ap = argparse.ArgumentParser(description="image: 源图 → 统一 items JSONL")
    ap.add_argument("--in", dest="inp", required=True, help="raw/01_Robin课程/09年/图文doc 目录（.doc）或帧目录")
    ap.add_argument("--prepared", default="out/prepared", help="doc→docx / 图片缓存目录")
    ap.add_argument("--out", required=True, help="输出 items_image.jsonl")
    ap.add_argument("--workers", type=int, default=config.DEFAULT_WORKERS)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--resume", action="store_true", default=True)
    ap.add_argument("--no-resume", dest="resume", action="store_false")
    ap.add_argument("--all-frames", action="store_true", help="连非图表帧也处理（默认只处理 is_chart=true）")
    args = ap.parse_args()

    need = args.limit if args.limit and args.limit > 0 else None
    inputs, coverage = collect_inputs(
        args.inp, Path(args.prepared), need=need, chart_only=not args.all_frames
    )
    print(f"[image] 输入图片: {len(inputs)}", flush=True)
    for c in coverage:
        print(
            f"[image] {c['file']} | 总 {c['total']} | 保留 {c['kept']} | "
            f"丢弃 {c['dropped']} | 重复 {c['duplicate']}",
            flush=True,
        )

    seen = validate.load_seen(args.out)
    lock = threading.Lock()
    stats = runner.run(
        inputs,
        lambda x: x["image_id"],
        lambda x: process(x, seen, lock),
        args.out,
        args.out + ".failures.jsonl",
        workers=args.workers,
        limit=args.limit,
        resume=args.resume,
        label="image",
    )
    stats["coverage"] = coverage
    print(json.dumps(stats, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
