# attest

> 把课程素材（视频、课件、扫描件、群聊记录）变成**可逐字举证的规则台账**。

每条结论都带三样东西：**原文引文**、**出处**（页码 / 时间戳 / 字符偏移）、**复核状态**。
下游工具（指标、扫描器、回测）可以据此判断"这句话是课里说的，还是模型转述的"。

```
素材 ──► 转写 / 提取 / OCR ──► 分类 ──► 证据层 ──► 交接层
         (ASR、LibreOffice、OCR)   (LLM)     (判同、回填原文)   (Item JSONL)
```

## 它和"和文档对话"有什么不同

- **溯源优先**：每条记录都存来源文件 + 定位信息 + 逐字文本，不存"看起来像引用"的字符串。
- **两个诚实的指标**：`verbatim_rate`（规则逐字出现在原文里的比例）和 `locatable_rate`（逐字或覆盖率 ≥0.8 的比例）分开报，不用一个"准确率"把差距盖住。
- **复核是一等公民**：`attest review` 按风险排队（数字对不上 → 无原文 → 疑似转述），一条条过，决策写台账。
- **默认离线**：ASR、OCR、检索都本地跑；LLM 只用于分类 / 判同 / 对齐，可选。

## 快速开始

```bash
git clone https://github.com/got-dot/attest && cd attest
./bootstrap.sh                    # Linux / WSL / macOS
# powershell -File bootstrap.ps1  # Windows

cp .env.example .env              # 仅 LLM 步骤需要
./attest status                   # 一屏：进度、哪些阶段过期、下一步
./attest doctor                   # 环境自检
./attest docs --in examples/raw   # 用自带的合成样例跑一遍
```

## 命令

`attest status | doctor | docs | asr | evidence | handoff | index | ask | review | test | panel`

- 每个子命令都有默认值，多余参数透传给底层模块；
- `et` 是兼容别名，等价于 `attest`。

常用：

```bash
./attest ask "移动止损在什么情况下做"   # 检索证据，拼成带编号的上下文包裹
./attest ask "银行线" --json            # 给程序用
./attest review                         # 逐条复核（a 通过 / x 不成立 / e 待补 / s 跳过）
./attest review --gold 100              # 把前 100 条决策导出成金标
```

## 配置

| 变量 | 默认 | 用途 |
|---|---|---|
| `EXTRACT_RAW` | `../raw` | 素材根目录 |
| `EXTRACT_SOFFICE` | 自动 | `.doc`/`.ppt` 转换用的 soffice |
| `EXTRACT_SSH_HOST` | 无 | 把 LibreOffice 放到远端跑 |
| `EXTRACT_OCR_PRESET` | `lecture` | `book`（200dpi）或 `lecture`（150dpi） |
| `EXTRACT_OCR_WORKERS` | `auto` | 页面级 OCR 进程数 |
| `EXTRACT_OCR_ADAPTIVE` | `auto` | 按 CPU/内存实时调并发 |
| `DEEPSEEK_API_KEY` | 无 | 仅分类 / 判同 / 对齐需要 |

## 换成你自己的领域

主题列表、术语纠错表、噪音关键词都在 `config/*.json` 里，不在代码里：

```bash
EXTRACT_PROFILE=generic ./attest docs --in raw      # 通用主题（默认）
EXTRACT_PROFILE=trading ./attest docs               # 仓库自带的交易领域示例
EXTRACT_PROFILE=mydomain ./attest docs              # 用 config/mydomain.json
```

最少只写 `topics`，其余字段可省略：

```json
{
  "name": "mydomain",
  "topics": ["概念", "流程", "案例", "其他"],
  "glossary": [["错词", "对词"]],
  "course_keywords": ["关键词"],
  "skip_patterns": ["README"],
  "prompt_role": "课程整理助手",
  "noise_topic": "其他"
}
```

`categories` 换成什么，分类提示词就跟着变；`glossary` 用于转写纠错；`skip_patterns` 控制哪些文件不分类。

## GPU（可选）

默认全 CPU 跑。有显卡时 OCR 会快很多（扫描件里它占总耗时 ~96%）：

```bash
pip install -r requirements-gpu.txt     # CUDA（NVIDIA）或 DirectML（Windows 任意 DX12 显卡）
./attest doctor                          # 看检测到的 provider
./attest docs --ocr-device cuda --print-config
```

`--ocr-device` 支持 `auto | cpu | cuda | dml`；`auto` 选可用的，没卡就回落 CPU。

## 打单文件程序

```bash
./build_binary.sh                     # Linux/macOS -> dist/attest
powershell -File build_binary.ps1     # Windows -> dist/attest.exe
```

模型**不打包**：首次运行下载到 `.cache/models`，所以体积是 150–250MB，而不是把每个模型都塞进去。

## 目录

```
src/core/       Item schema、LLM 客户端、校验、原子写、血缘
src/video/      ASR + 抽帧            src/text/   旧版文字管线
scripts/        各阶段脚本 + attest CLI
tests/          90 项测试（纯函数 + 夹具）
examples/       合成样例语料，可离线冒烟
```

## 数据约定

- 交接层是 JSONL，每行一个 `Item`：`item_id / kind / source{file,locator,channel} / content{raw_quote}`；
- `source.channel` 标明来源通道，如 `video:09`、`doc:05_QQ群corpus`；
- `out/`、`raw/`、`archive/` 一律不入库：本工具不附带任何课程素材。

## 许可

MIT。重活都由宽松许可的原生库完成：PDFium（`pypdfium2`，BSD/Apache）、
ONNX Runtime（MIT）、RapidOCR（Apache-2.0）、sherpa-onnx（Apache-2.0）、faster-whisper（MIT）。

English: see [README.en.md](./README.en.md).
