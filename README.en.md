# attest

> Turn course material (video, slides, scans, group chats) into a **rule ledger you can cite**:
> every extracted statement carries a quote, a locator (page / timestamp / char span) and a review state.

Chinese documentation: [README.md](./README.md).

## Why it exists

Most "chat with your documents" pipelines produce fluent answers you cannot audit.
attest is built the other way round:

- **Provenance first.** Each item stores its source file, a locator and the verbatim text.
- **Two honest metrics.** `verbatim_rate` (the rule appears word-for-word) and
  `locatable_rate` (verbatim or >= 0.8 trigram coverage in a <= 3-sentence window)
  are reported separately.
- **Review is a first-class stage.** `attest review` walks risky items
  (numeric mismatch, no source, likely paraphrase) and records decisions.
- **Offline by default.** ASR, OCR and search are local; LLM calls are optional.

## Quickstart

```bash
./bootstrap.sh                    # Linux / WSL / macOS  (Windows: bootstrap.ps1)
cp .env.example .env              # only needed for LLM stages
./attest status
./attest doctor
./attest docs --in examples/raw
```

## Commands

`attest status | doctor | docs | asr | evidence | handoff | index | ask | review | test | panel`

## GPU, packaging, configuration

See the Chinese README (same sections); the essentials:

```bash
pip install -r requirements-gpu.txt      # CUDA / DirectML
./attest docs --ocr-device cuda --print-config
./build_binary.sh                        # PyInstaller one-file -> dist/attest
```

## Data

`out/`, `raw/`, `archive/` are git-ignored: no course material ships with this tool.
The handoff layer is JSONL of `Item` records with `source.channel` for bucketing.

## License

MIT.
