# -*- coding: utf-8 -*-
"""召回对比：关键词（FTS5 trigram） vs 语义（本地 bge-small-zh ONNX）。

方法：
- 取样：从 rules_final.jsonl 取 N 条"引文已对上"的规则（有明确出处）；
- 查询：规则文本本身（就是"想找原文"的那句话）；
- 金标：该规则对应分段的 label；
- 指标：recall@k —— 检索结果前 k 条里有没有金标那一段。

用法：
  python -m scripts.recall_bench --limit 200 --k 5
"""
import argparse
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
DB = ROOT / "out" / "index" / "quotes.db"
MODEL_DIR = ROOT / ".cache" / "embed" / "bge-small-zh"


def load_rows():
    p = ROOT / "out" / "evidence" / "rules_final.jsonl"
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def gold_label(item):
    loc = item.get("locator") or {}
    if loc.get("loc"):
        return str(loc["loc"])
    if loc.get("start") is not None and str(loc.get("source", "")).startswith("video:"):
        return None  # 视频 label 是时间区间，用前缀匹配
    return None


def label_hit(item, label, text):
    """判断检索到的分段是不是金标。"""
    loc = item.get("locator") or {}
    gold = gold_label(item)
    if gold and label == gold:
        return True
    if loc.get("start") is not None and str(loc.get("source", "")).startswith("video:"):
        from scripts.quote_index import hhmmss
        try:
            prefix = hhmmss(float(loc["start"]))
        except Exception:
            return False
        if label.startswith(prefix):
            return True
    return False


def lexical_topk(con, item, k):
    from scripts import ask as askmod
    from scripts import quote_index as qi
    terms = askmod.terms(item.get("rule") or "")
    seen, out = set(), []
    for t in terms[:4]:
        for h in qi.search(t, limit=k, db=DB, con=con):
            key = (h["source"], h["file"], h["label"])
            if key in seen:
                continue
            seen.add(key)
            out.append((h["source"], h["file"], h["label"], h["text"]))
            if len(out) >= k:
                return out
    return out


# ---------------- embedding ----------------

_CACHE = {}


def embedding_engine():
    if "model" in _CACHE:
        return _CACHE["model"], _CACHE["tok"]
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    model_path = MODEL_DIR / "model.onnx"
    tok_path = MODEL_DIR / "tokenizer.json"
    if not model_path.exists() or not tok_path.exists():
        return None, None
    so = ort.SessionOptions()
    so.intra_op_num_threads = 2
    sess = ort.InferenceSession(str(model_path), so, providers=["CPUExecutionProvider"])
    tok = Tokenizer.from_file(str(tok_path))
    tok.enable_truncation(max_length=256)
    tok.enable_padding(length=None)
    _CACHE["model"], _CACHE["tok"] = sess, tok
    return sess, tok


QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："


def embed(texts, query=False):
    import numpy as np
    sess, tok = embedding_engine()
    if sess is None:
        return None
    if query:
        texts = [QUERY_PREFIX + x for x in texts]
    encs = tok.encode_batch(list(texts))
    maxlen = max(len(e.ids) for e in encs)
    ids = np.zeros((len(encs), maxlen), dtype=np.int64)
    mask = np.zeros((len(encs), maxlen), dtype=np.int64)
    for i, e in enumerate(encs):
        ids[i, :len(e.ids)] = e.ids
        mask[i, :len(e.ids)] = 1
    feeds = {"input_ids": ids, "attention_mask": mask}
    names = [i.name for i in sess.get_inputs()]
    if "token_type_ids" in names:
        feeds["token_type_ids"] = np.zeros_like(ids)
    out = sess.run(None, feeds)[0]              # (B, T, H)
    # bge 系列用 CLS token（第 0 位）作为句向量
    vec = out[:, 0, :].astype(np.float32)
    vec /= np.maximum(np.linalg.norm(vec, axis=1, keepdims=True), 1e-6)
    return vec.astype(np.float32)


def build_segment_vectors(con):
    import numpy as np
    cache = ROOT / ".cache" / "embed" / "segvecs.npz"
    rows = con.execute("SELECT source, file, label, text FROM seg").fetchall()
    if cache.exists():
        try:
            data = np.load(cache, allow_pickle=True)
            if data["n"] == len(rows):
                print("  [embed] 用缓存 %d 段" % len(rows), flush=True)
                return rows, data["mat"]
        except Exception:
            pass
    if not rows:
        return None, None
    t0 = time.time()
    vecs = []
    B = 64
    for i in range(0, len(rows), B):
        v = embed([r[3] for r in rows[i:i + B]])
        if v is None:
            return None, None
        vecs.append(v)
    import numpy as np
    mat = np.vstack(vecs)
    print("  [embed] %d 段，用时 %.1fs" % (len(rows), time.time() - t0), flush=True)
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.savez(cache, mat=mat, n=len(rows))
    return rows, mat


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=200)
    ap.add_argument("--k", type=int, default=5)
    args = ap.parse_args()

    if not DB.exists():
        print("没有索引，先跑 ./attest index")
        return 2
    rows = [r for r in load_rows() if r.get("quote_found") and (r.get("score") or 0) >= 0.9]
    step = max(1, len(rows) // args.limit)
    sample = rows[::step][:args.limit]
    print("样本 %d 条（quote_found 且 score>=0.9）" % len(sample))

    con = sqlite3.connect(str(DB))
    con.text_factory = str
    hit_lex = 0
    for it in sample:
        top = lexical_topk(con, it, args.k)
        if any(label_hit(it, l, t) for _s, _f, l, t in top):
            hit_lex += 1
    r_lex = 100.0 * hit_lex / max(1, len(sample))
    print("关键词 FTS5    recall@%d = %d/%d = %.1f%%" % (args.k, hit_lex, len(sample), r_lex))

    if not (MODEL_DIR / "model.onnx").exists():
        print("（没有本地 embedding 模型，跳过语义对比：见 README 的 .cache/embed 说明）")
        con.close()
        return 0

    segs, mat = build_segment_vectors(con)
    con.close()
    if mat is None:
        print("embedding 不可用，跳过语义对比")
        return 0

    import numpy as np
    q = embed([it.get("rule") or "" for it in sample], query=True)
    sims = q @ mat.T
    hit_emb = 0
    for i, it in enumerate(sample):
        idx = np.argsort(-sims[i])[:args.k]
        if any(label_hit(it, segs[j][2], segs[j][3]) for j in idx):
            hit_emb += 1
    r_emb = 100.0 * hit_emb / max(1, len(sample))
    print("本地 embedding recall@%d = %d/%d = %.1f%%" % (args.k, hit_emb, len(sample), r_emb))
    print("差异：%+.1f 个百分点（语义 - 关键词）" % (r_emb - r_lex))
    return 0


if __name__ == "__main__":
    sys.exit(main())
