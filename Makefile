# attest 常用命令（可选糖；Windows 没装 make 就直接敲 python -m ...）
# ./bootstrap.sh 之后用 .venv-linux/bin/python；Windows 用 .venv\Scripts\python.exe
PY ?= .venv-linux/bin/python
RAW ?= ../../raw

.PHONY: plan docs asr evidence handoff test status panel publish demo

plan:
	$(PY) -m scripts.freshness plan

docs:
	$(PY) -m scripts.doc_extract --src $(RAW) --out out/doc_text

asr:
	$(PY) -m scripts.asr_only --in $(RAW) --out out/asr_sv --workers 3

evidence:
	$(PY) -m scripts.merge_all
	$(PY) -m scripts.evidence_pack --in out/_all/all_segments.jsonl
	$(PY) -m scripts.review_check
	$(PY) -m scripts.backfill_quotes --min-score 0.4

handoff:
	$(PY) -m scripts.export_handoff --in out/evidence/rules_aligned.jsonl

test:
	$(PY) -m pytest

status:
	$(PY) -m src.status

panel:
	$(PY) -m scripts.panel

publish:
	bash scripts/publish.sh
	cd ../_publish/attest && git branch -M main && git push origin main

demo:
	./attest docs --in examples/raw
	./attest status
