"""文档文字读取器：.docx / .doc / .pdf / .ppt / .pptx。

只读源文件；不读旧 chunks/output。
- .docx：解压 word/document.xml（不用 Word）
- .doc：Word COM 转 .docx（每文件新开 Word）
- .pdf：PyMuPDF 逐页抽文本；空白页记入 coverage
- .ppt/.pptx：PowerPoint COM 导出 slides.txt（每文件新开 PowerPoint）
"""

from __future__ import annotations

import re
import subprocess
import zipfile
import os
from pathlib import Path
import xml.etree.ElementTree as ET

import pymupdf

from src.core import proc
from src.text.__main__ import chunk_text

DOC_EXTS = {".doc", ".docx", ".pdf", ".ppt", ".pptx"}
SCRIPT_DIR = Path(__file__).resolve().parents[1] / "image"
CONVERT_DOC_PS1 = SCRIPT_DIR / "convert_doc.ps1"
CONVERT_PPT_PS1 = SCRIPT_DIR / "convert_ppt.ps1"

MSG_NOT_WINDOWS = ('旧管线 src.text / src.image 的 Office 转换依赖 Windows COM；当前平台不是 Windows，请改用 python -m scripts.doc_extract（已跨平台）。')

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def safe_stem(name: str) -> str:
    s = re.sub(r'[<>:"/\\|?*]+', "_", name).strip().rstrip(".")
    return s or "file"


def _run_ps1(script: Path, args: list[str], timeout: int):
    if os.name != "nt":
        raise RuntimeError(MSG_NOT_WINDOWS)
    r = proc.run_hidden(
        [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(script.resolve()),
            *args,
        ],
        timeout=timeout,
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "Office COM failed")[-1500:])
    return r


def convert_doc(doc_path: Path, prepared: Path) -> Path:
    out = Path(prepared) / "docx" / f"{safe_stem(doc_path.stem)}.docx"
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists() and out.stat().st_size > 0:
        return out
    _run_ps1(
        CONVERT_DOC_PS1,
        ["-In", str(Path(doc_path).resolve()), "-Out", str(out.resolve())],
        300,
    )
    if not out.exists() or out.stat().st_size == 0:
        raise RuntimeError("Word 转换后没有生成有效 docx")
    return out


def export_ppt(ppt_path: Path, prepared: Path) -> Path:
    out_dir = Path(prepared) / "slides" / safe_stem(ppt_path.stem)
    out_dir.mkdir(parents=True, exist_ok=True)
    txt = out_dir / "slides.txt"
    if txt.exists() and txt.stat().st_size > 0:
        return txt
    _run_ps1(
        CONVERT_PPT_PS1,
        ["-In", str(Path(ppt_path).resolve()), "-OutDir", str(out_dir.resolve())],
        600,
    )
    if not txt.exists() or txt.stat().st_size == 0:
        raise RuntimeError("PowerPoint 导出后没有有效 slides.txt")
    return txt


def read_docx(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        try:
            xml = z.read("word/document.xml")
        except KeyError as e:
            raise RuntimeError("docx 缺少 word/document.xml") from e
    root = ET.fromstring(xml)
    lines = []
    for p in root.iter(W + "p"):
        buf = []
        for node in p.iter():
            if node.tag == W + "t":
                buf.append(node.text or "")
            elif node.tag == W + "tab":
                buf.append("\t")
            elif node.tag == W + "br":
                buf.append("\n")
        line = "".join(buf).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def read_pdf_pages(path: Path):
    doc = pymupdf.open(str(path))
    pages, empty = [], []
    try:
        for i, page in enumerate(doc, 1):
            text = page.get_text("text").replace("\r\n", "\n").replace("\r", "\n").strip()
            if text:
                pages.append((i, text))
            else:
                empty.append(i)
    finally:
        doc.close()
    return pages, empty


def read_ppt_slides(path: Path, prepared: Path):
    txt = export_ppt(path, prepared)
    raw = txt.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    pages: dict[int, list[str]] = {}
    cur = None
    for line in raw.splitlines():
        m = re.match(r"^##\s*Slide\s+(\d+)\s*$", line.strip(), re.I)
        if m:
            cur = int(m.group(1))
            pages[cur] = []
        elif cur is not None:
            pages[cur].append(line)
    out = []
    for n in sorted(pages):
        text = "\n".join(pages[n]).strip()
        if text:
            out.append((n, text))
    empty = [n for n in sorted(pages) if not "\n".join(pages[n]).strip()]
    return out, empty


def read_one(path: Path, prepared: Path):
    ext = path.suffix.lower()
    if ext == ".pdf":
        return read_pdf_pages(path)
    if ext in {".ppt", ".pptx"}:
        return read_ppt_slides(path, prepared)
    if ext == ".doc":
        return [(None, read_docx(convert_doc(path, prepared)))], []
    if ext == ".docx":
        return [(None, read_docx(path))], []
    raise ValueError(f"不支持的文档类型：{ext}")


def collect_files(inp) -> list[Path]:
    p = Path(inp)
    if p.is_file():
        return [p] if p.suffix.lower() in DOC_EXTS else []
    return sorted(
        x for x in p.iterdir()
        if x.is_file()
        and x.suffix.lower() in DOC_EXTS
        and not x.name.startswith("~$")
    )


def build_units(inp, prepared):
    files = collect_files(inp)
    units, coverage = [], []
    for fi, f in enumerate(files, 1):
        kind = f.suffix.lower()
        try:
            pages, empty = read_one(f, prepared)
        except Exception as e:
            coverage.append(
                {
                    "file": f.name, "kind": kind, "error": str(e)[:500],
                    "pages": 0, "chars": 0, "chunks": 0, "empty_pages": [],
                }
            )
            print(f"[docs] FAIL {f.name}: {str(e)[:300]}", flush=True)
            continue
        file_chars = 0
        file_chunks = 0
        if kind in {".ppt", ".pptx"}:
            # 单页 PPT 太碎，合成一个上下文；slide_map 用于回填每条引用的页码
            merged = "\n".join(f"## Slide {n}\n{text}" for n, text in pages)
            file_chars = len(merged)
            n = 0
            for c in chunk_text(merged, f.name, f"d{fi:02d}_ppt"):
                c["page"] = None
                c["slide"] = pages[0][0] if pages else None
                c["slide_map"] = pages
                c["mode"] = "docs"
                units.append(c)
                n += 1
            file_chunks = n
        else:
            for page, text in pages:
                text = (text or "").strip()
                if not text:
                    continue
                file_chars += len(text)
                if page is None:
                    prefix = f"d{fi:02d}"
                elif kind == ".pdf":
                    prefix = f"d{fi:02d}_p{page:03d}"
                else:
                    prefix = f"d{fi:02d}_s{page:03d}"
                n = 0
                for c in chunk_text(text, f.name, prefix):
                    c["page"] = page if kind == ".pdf" else None
                    c["slide"] = page if kind in {".ppt", ".pptx"} else None
                    c["mode"] = "docs"
                    units.append(c)
                    n += 1
                file_chunks += n
        coverage.append(
            {
                "file": f.name, "kind": kind, "error": None,
                "pages": len(pages), "chars": file_chars,
                "chunks": file_chunks, "empty_pages": empty,
                "empty_text": file_chars == 0,
            }
        )
        print(
            f"[docs] {f.name} | {kind} | pages={len(pages)} empty={len(empty)} "
            f"chars={file_chars} chunks={file_chunks}",
            flush=True,
        )
        if file_chars == 0:
            print(f"[docs] EMPTY {f.name} | 0 字符（可能是图片/扫描，需 OCR/图片工具）", flush=True)
    return units, coverage
