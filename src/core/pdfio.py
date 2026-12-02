# -*- coding: utf-8 -*-
"""PDF 读取/渲染适配层：默认 pypdfium2（BSD/Apache），不再依赖 AGPL 的 PyMuPDF。

为什么换：
- 许可：PyMuPDF 是 AGPL 或商业授权；pypdfium2 是 Apache/BSD，做可分发程序时省事。
- 速度（实测 5 页文本 / 200dpi 渲染）：pypdfium2 快 4-7 倍。

对外只暴露三件事：页数、取某页文本、渲染某页为 numpy（RGB）。
"""
from pathlib import Path

_BACKEND = None


def backend():
    """返回实际使用的后端名：pdfium / pymupdf。"""
    global _BACKEND
    if _BACKEND:
        return _BACKEND
    try:
        import pypdfium2  # noqa: F401
        _BACKEND = "pdfium"
    except Exception:
        _BACKEND = "pymupdf"
    return _BACKEND


class Pdf:
    """统一的最小 PDF 句柄，支持 with 语句。"""

    def __init__(self, path):
        self.path = str(path)
        self._kind = backend()
        if self._kind == "pdfium":
            import pypdfium2 as pdfium
            self._doc = pdfium.PdfDocument(self.path)
        else:
            import pymupdf
            self._doc = pymupdf.open(self.path)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def __len__(self):
        return len(self._doc)

    def close(self):
        try:
            self._doc.close()
        except Exception:
            pass

    def text(self, index):
        """第 index 页（0 起）的文本；扫描件返回空串。"""
        if self._kind == "pdfium":
            page = self._doc[index]
            try:
                tp = page.get_textpage()
                return (tp.get_text_range() or "").strip()
            finally:
                page.close()
        return self._doc[index].get_text().strip()

    def render(self, index, dpi=150):
        """渲染成 numpy RGB 数组（H, W, 3, uint8）。"""
        import numpy as np
        if self._kind == "pdfium":
            page = self._doc[index]
            try:
                bitmap = page.render(scale=dpi / 72.0)
                try:
                    arr = bitmap.to_numpy()
                finally:
                    bitmap.close()
            finally:
                page.close()
            if arr.ndim == 3 and arr.shape[2] >= 3:
                return np.ascontiguousarray(arr[:, :, :3])
            return np.ascontiguousarray(arr)
        import pymupdf
        pix = self._doc[index].get_pixmap(dpi=dpi)
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        return np.ascontiguousarray(arr[:, :, :3] if pix.n >= 3 else arr)


def open_pdf(path):
    return Pdf(path)
