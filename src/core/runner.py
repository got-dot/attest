import json
import time
import traceback
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

from .store import append_done, append_jsonl, load_done_inputs


def run(inputs, input_id_fn, process_fn, out_path, failures_path, workers=16,
        limit=0, resume=True, label=""):
    """并发跑输入单元；每个成功单元立即落盘并写 .done 断点。"""
    done_path = f"{out_path}.done"
    done = load_done_inputs(done_path) if resume else set()
    # 恢复幂等：即使 .done 缺失，输出里已有的 item_id 也不重复写入
    existing_item_ids = set()
    out_p = Path(out_path)
    if out_p.exists():
        for line in out_p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                existing_item_ids.add(json.loads(line).get("item_id"))
            except Exception:
                continue
    todo = [x for x in inputs if input_id_fn(x) not in done]
    if limit and limit > 0:
        todo = todo[:limit]

    stats = {
        "inputs": len(inputs),
        "todo": len(todo),
        "skipped": len(inputs) - len(todo),
        "items": 0,
        "failed": 0,
    }
    t0 = time.time()

    if not todo:
        stats["elapsed"] = 0.0
        print(f"[{label}] nothing to do (all done)", flush=True)
        return stats

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = {ex.submit(process_fn, x): x for x in todo}
        for i, fut in enumerate(as_completed(futs), 1):
            src = futs[fut]
            iid = input_id_fn(src)
            try:
                result = fut.result()
                items = result if isinstance(result, list) else ([result] if result else [])
                for item in items:
                    item_id = getattr(item, "item_id", None)
                    if item_id is None and isinstance(item, dict):
                        item_id = item.get("item_id")
                    if item_id is not None and item_id in existing_item_ids:
                        continue
                    append_jsonl(out_path, item)
                    if item_id is not None:
                        existing_item_ids.add(item_id)
                    stats["items"] += 1
                append_done(done_path, iid)
            except Exception as e:
                append_jsonl(
                    failures_path,
                    {"input": str(iid), "error": str(e), "trace": traceback.format_exc()[-1200:]},
                )
                stats["failed"] += 1
            if i % 10 == 0 or i == len(todo):
                print(
                    f"[{label}] {i}/{len(todo)} items={stats['items']} "
                    f"failed={stats['failed']} {time.time() - t0:.0f}s",
                    flush=True,
                )

    stats["elapsed"] = round(time.time() - t0, 1)
    return stats
