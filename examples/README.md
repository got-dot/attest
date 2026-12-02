# examples

A tiny **synthetic** corpus so you can smoke-test the pipeline without any real
course material.

```bash
python -m scripts.doc_extract --in examples/raw --out /tmp/demo_out
python -m scripts.quote_index --build --db /tmp/demo_out/quotes.db
```

The text is invented for testing; it is not copied from any paid course.

示例语料为合成文本，不含任何真实课程内容。
