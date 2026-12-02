import argparse
import json
import re
import threading
from pathlib import Path

from src.core import config, llm, runner, validate
from src.core.schema import Content, Item, Locator, Source, Validator

PROMPT = Path(__file__).with_name("prompt.md").read_text(encoding="utf-8")
CHUNK_SIZE = 2000
OVERLAP = 100
WEEKS = ["第一周", "第二周", "第三周", "第四周", "第五周", "第六周",
         "第七周", "第八周", "第九周", "第十周", "第十一周"]


def _week_key(p):
    for i, w in enumerate(WEEKS):
        if w in p.name:
            return i
    return 99


def _clean_opt(v):
    if v is None:
        return None
    s = str(v).strip()
    if s == "" or s.lower() in {"null", "none", "未提及", "无"}:
        return None
    return s


SPEAKER_RE = re.compile(r"(?:\[[^\]]+\]\s*)?([^\s\[\]:：]{1,30})\s*说[：:]")
CHAT_SPEAKER_RE = re.compile(r"^([^\s：:]{1,40})(?:\([^)]*\)|<[^>]*>)\s+\d{1,2}:\d{2}:\d{2}")
R_SPEAKER_RE = re.compile(r"^\s*(R|Robin|罗宾)\s*[：:]", re.I)


def infer_speaker(text, quote):
    """从 Skype 文字稿的 `[时间] 名字 说:` 里推断说话人。"""
    positions = []
    start = 0
    while True:
        idx = text.find(quote, start)
        if idx < 0:
            break
        positions.append(idx)
        start = idx + max(1, len(quote))
    if not positions:
        return None
    for idx in positions:
        hits = SPEAKER_RE.findall(text[:idx])
        if hits:
            return hits[-1]
    hits = SPEAKER_RE.findall(text[:positions[0]])
    return hits[-1] if hits else None


def _clean_speaker_name(name):
    # 舍得-D-Old(1512759092) -> 舍得；无能-A(414332308) -> 无能
    name = re.split(r"[-（(<]", (name or "").strip(), maxsplit=1)[0].strip()
    if not re.search(r"[A-Za-z\u4e00-\u9fa5]", name):
        return None
    return name or None


def _infer_doc_speaker_up_to(text, idx):
    last = None
    pos = 0
    for line in text.splitlines(keepends=True):
        if pos > idx:
            break
        s = line.strip()
        if R_SPEAKER_RE.match(s):
            last = "Robin"
        else:
            m = CHAT_SPEAKER_RE.match(s)
            if m:
                last = _clean_speaker_name(m.group(1))
        pos += len(line)
    return last


def infer_doc_speaker(text, quote):
    """文档/聊天记录里推断说话人：`R：` → Robin；`名字(QQ) 时间` → 名字。"""
    positions = []
    start = 0
    while True:
        idx = text.find(quote, start)
        if idx < 0:
            break
        positions.append(idx)
        start = idx + max(1, len(quote))
    if not positions:
        return None
    for idx in positions:
        last = _infer_doc_speaker_up_to(text, idx)
        if last:
            return last
    return _infer_doc_speaker_up_to(text, positions[0])


def decode_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gbk", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("gbk", errors="replace")


def chunk_text(text, fname, prefix, size=CHUNK_SIZE, overlap=OVERLAP):
    i = 0
    idx = 0
    while i < len(text):
        end = min(len(text), i + size)
        if end < len(text):
            pos = text.rfind("\n", max(0, end - 200), end)
            if pos > i:
                end = pos + 1
        piece = text[i:end]
        yield {
            "chunk_id": f"{prefix}_{idx:04d}",
            "source_file": fname,
            "char_start": i,
            "char_end": end,
            "text": piece,
        }
        if end >= len(text):
            break
        i = max(i + 1, end - overlap)
        idx += 1


def iter_raw_chunks(raw_dir):
    """只从 raw/*.txt 重新转码 + 切块；不读旧 chunks。"""
    files = sorted(Path(raw_dir).glob("*.txt"), key=_week_key)
    print(f"[text] raw 文件: {len(files)}", flush=True)
    total_chars = 0
    total_chunks = 0
    for fi, p in enumerate(files, 1):
        text = decode_bytes(p.read_bytes()).replace("\r\n", "\n").replace("\r", "\n")
        total_chars += len(text)
        prefix = f"t{fi:02d}"
        n = 0
        for c in chunk_text(text, p.name, prefix):
            n += 1
            yield c
        total_chunks += n
        print(f"[text] {p.name} | {len(text)} 字符 -> {n} 块", flush=True)
    print(f"[text] 合计 {total_chars} 字符 / {total_chunks} 块", flush=True)


def process(chunk, seen, lock):
    messages = [
        {"role": "system", "content": PROMPT},
        {"role": "user", "content": chunk["text"]},
    ]
    data = llm.chat_json(messages)
    out = []
    for idx, r in enumerate(data.get("items") or [], 1):
        quote = (r.get("raw_quote") or "").strip()
        if not quote:
            continue
        q = _clean_opt(r.get("quantification"))
        e = _clean_opt(r.get("execution"))
        dims = [str(x) for x in (r.get("dimensions") or [])]
        q_ok = validate.quote_in_source(quote, chunk["text"])
        q_src = None if q is None else validate.quote_in_source(q, chunk["text"])
        e_src = None if e is None else validate.quote_in_source(e, chunk["text"])
        is_docs = chunk.get("mode") == "docs"
        speaker = (
            infer_doc_speaker(chunk["text"], quote)
            if is_docs
            else infer_speaker(chunk["text"], quote)
        )
        flags = []
        confidence = "high"
        if not q_ok:
            flags.append("quote_not_found")
            confidence = "low"
        if q_src is False:
            flags.append("quant_not_found")
            q = None  # 不把非原文的量化写进条目
            if confidence == "high":
                confidence = "medium"
        if e_src is False:
            flags.append("exec_not_found")
            e = None
            if confidence == "high":
                confidence = "medium"
        if is_docs:
            if speaker is None:
                flags.append("speaker_unknown")
                if confidence == "high":
                    confidence = "medium"
            elif speaker.lower() != "robin":
                flags.append("student_speaker")
        elif speaker and speaker.lower() != "robin":
            flags.append("student_speaker")
        slide = chunk.get("slide")
        if chunk.get("slide_map"):
            for n, stext in chunk["slide_map"]:
                if validate.quote_in_source(quote, stext):
                    slide = n
                    break
        item = Item(
            item_id=f"text_{chunk['chunk_id']}_{idx:03d}",
            kind="text",
            source=Source(
                file=chunk.get("source_file", ""),
                locator=Locator(
                    chunk_id=chunk.get("chunk_id"),
                    char_start=chunk.get("char_start"),
                    char_end=chunk.get("char_end"),
                    page=chunk.get("page"),
                    slide=slide,
                ),
            ),
            content=Content(raw_quote=quote, visual_note=None),
            dimensions=dims,
            quantification=q,
            execution=e,
            speaker=speaker,
            confidence=confidence,
            flags=flags,
            review=bool(flags),
            validator=Validator(
                quote_in_source=q_ok,
                quant_in_source=q_src,
                exec_in_source=e_src,
                duplicate=False,
            ),
        )
        validate.mark_duplicate(item, seen, lock)
        out.append(item)
    return out


def main():
    ap = argparse.ArgumentParser(description="text: raw 文字稿 / 文档 → 统一 items JSONL")
    ap.add_argument("--in", dest="inp", required=True, help="目录（text）或 文件/目录（docs）")
    ap.add_argument("--out", required=True, help="输出 items_text.jsonl / items_text_docs.jsonl")
    ap.add_argument("--mode", choices=["text", "docs"], default="text", help="text=.txt；docs=.doc/.docx/.pdf/.ppt")
    ap.add_argument("--prepared", default="out/prepared", help="doc→docx / ppt→slides.txt 缓存目录")
    ap.add_argument("--workers", type=int, default=config.DEFAULT_WORKERS)
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 块，0=全量")
    ap.add_argument("--dry-run", action="store_true", help="只统计 files/chunks/chars，不调用 API")
    ap.add_argument("--resume", action="store_true", default=True)
    ap.add_argument("--no-resume", dest="resume", action="store_false")
    args = ap.parse_args()

    p = Path(args.inp)
    if not p.exists():
        raise SystemExit(f"--in 不存在：{p}")

    coverage = []
    if args.mode == "text":
        if not p.is_dir():
            raise SystemExit("--mode text 的 --in 必须是目录")
        units = list(iter_raw_chunks(p))
    else:
        if not (p.is_dir() or p.is_file()):
            raise SystemExit("--mode docs 的 --in 必须是文件或目录")
        from src.text import docs
        units, coverage = docs.build_units(p, Path(args.prepared))

    chars = sum(len(u.get("text") or "") for u in units)
    print(
        f"[text] mode={args.mode} files={len(coverage) or 1} units={len(units)} chars={chars}",
        flush=True,
    )
    for c in coverage:
        if c.get("error"):
            print(f"[text] 文件失败：{c['file']} | {c['error'][:300]}", flush=True)
    if coverage:
        cov_path = Path(args.out + ".coverage.json")
        cov_path.parent.mkdir(parents=True, exist_ok=True)
        with open(cov_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(coverage, ensure_ascii=False, indent=2))

    if args.dry_run:
        est = round(len(units) * 0.0064, 2)  # 参考：¥12 / 1,871 块
        print(
            json.dumps(
                {
                    "units": len(units),
                    "chars": chars,
                    "estimated_cny_rough": est,
                    "coverage": coverage,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        return

    seen = validate.load_seen(args.out)
    lock = threading.Lock()

    stats = runner.run(
        units,
        lambda c: c["chunk_id"],
        lambda c: process(c, seen, lock),
        args.out,
        args.out + ".failures.jsonl",
        workers=args.workers,
        limit=args.limit,
        resume=args.resume,
        label="text-docs" if args.mode == "docs" else "text",
    )
    stats["coverage"] = coverage
    print(json.dumps(stats, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
