#!/usr/bin/env python3
"""xls：常辉交易记录 .xls → JSON（数据/回测，不抽规则）。

只读源文件；不调 API。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import xlrd

ROOT = Path(__file__).resolve().parents[2]  # attest-dev
DEFAULT_IN = ROOT.parents[1] / "raw" / "02_常辉课程" / "交易记录"
DEFAULT_OUT = ROOT / "out" / "xls"


def cell_value(cell, datemode):
    t = cell.ctype
    if t in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
        return None
    if t == xlrd.XL_CELL_DATE:
        try:
            return xlrd.xldate_as_datetime(cell.value, datemode).isoformat(sep=" ")
        except Exception:
            return cell.value
    if t == xlrd.XL_CELL_BOOLEAN:
        return bool(cell.value)
    if t == xlrd.XL_CELL_ERROR:
        return "#ERROR"
    return cell.value


def main():
    ap = argparse.ArgumentParser(description="xls: .xls → JSON")
    ap.add_argument("--in", dest="inp", default=str(DEFAULT_IN))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args()

    inp = Path(args.inp)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    files = sorted(inp.glob("*.xls"))
    if not files:
        print(f"没有 .xls：{inp}", file=sys.stderr)
        return 1

    report = ["# xls adapter — 常辉交易记录", "", "| 文件 | sheets | 非空 rows | 空 sheets |", "|---|---:|---:|---:|"]
    for p in files:
        wb = xlrd.open_workbook(str(p), on_demand=True)
        sheets = []
        total_rows = 0
        empty_sheets = 0
        for s in wb.sheets():
            rows = []
            for r in range(s.nrows):
                vals = [cell_value(c, wb.datemode) for c in s.row(r)]
                while vals and vals[-1] is None:
                    vals.pop()
                if any(v is not None for v in vals):
                    rows.append(vals)
            if not rows:
                empty_sheets += 1
            total_rows += len(rows)
            sheets.append({"name": s.name, "nrows": s.nrows, "ncols": s.ncols, "rows": rows})
        wb.release_resources()
        obj = {"file": p.name, "sheets": sheets}
        dst = out / (p.stem.strip() + ".json")
        with dst.open("w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")
        report.append(f"| {p.name} | {len(sheets)} | {total_rows} | {empty_sheets} |")
        print(f"[xls] {p.name} sheets={len(sheets)} rows={total_rows} empty={empty_sheets}", flush=True)
    report += ["", "> 数据/回测用；不抽交易规则。", ""]
    (out / "report.md").write_text("\n".join(report), encoding="utf-8", newline="\n")
    print(json.dumps({"files": len(files), "out": str(out)}, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
