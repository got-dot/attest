# 📜 attest

> 把课程素材（视频、课件、扫描件、群聊记录）变成**可逐字举证的规则台账**。
> 每条结论都带：原文引文 · 出处（页码 / 时间戳 / 块号，纯文本另有字符偏移）· 复核状态。

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![Stars](https://img.shields.io/github/stars/got-dot/attest?style=social)](https://github.com/got-dot/attest/stargazers)
[![Forks](https://img.shields.io/github/forks/got-dot/attest?style=social)](https://github.com/got-dot/attest/network/members)

<p align="center">
  <img src="https://raw.githubusercontent.com/got-dot/attest/main/docs/demo.gif" alt="Attest Demo" width="600">
</p>

---

## 它是什么

大多数"和文档对话"的工具，给你的是**没法核的答案**。attest 反过来做：先把原文变成可检索、可定位、可复核的证据，再让下游（人或程序）去用。

- **🔍 溯源优先** — 每条记录都存「来源文件 + 定位信息 + 逐字文本」，不存"看起来像引用"的字符串。定位按来源而异：PDF 用页码、视频用秒数、文档用块号（纯文本另有字符偏移）。
- **📊 两个诚实的指标** — `verbatim_rate`（逐字命中比例）和 `locatable_rate`（逐字或高覆盖比例）**分开报**，不用一个"准确率"把差距盖住。
- **📝 复核是一等公民** — 按风险排队（数字对不上 → 无原文 → 疑似转述），一条条过，决策写回台账。
- **🤖 默认离线** — ASR、OCR、检索都在本地跑；LLM 只用于分类 / 判同 / 对齐，且可选。

## 数据流

```mermaid
graph LR
    A[素材: 视频/课件/扫描件/群聊] --> B(转写/提取/OCR)
    B --> C{LLM 分类/判同}
    C --> D[证据层: 合并/核对/回填]
    D --> E[交接层: JSONL + _meta.json]
    E --> F[下游: 检索/复核/指标]
    
    style A fill:#e1f5fe,stroke:#01579b
    style B fill:#fff9c4,stroke:#fbc02d
    style D fill:#e8f5e9,stroke:#2e7d32
    style E fill:#f3e5f5,stroke:#7b1fa2
```

## 快速开始

```bash
git clone https://github.com/got-dot/attest.git
cd attest

./bootstrap.sh                       # Linux / WSL / macOS
# powershell -File bootstrap.ps1     # Windows

./attest doctor                      # 环境自检：依赖 / ffmpeg / soffice / 密钥
./attest docs --in examples/raw      # 跑自带的三套合成样例（无需模型）
#   01_demo：纯文本笔记   02_contract：扫描件 PDF（走 OCR）   03_meeting：会议记录
```

### 问一句，拿到带出处的证据

```bash
./attest ask "什么时候该浇水"
```

输出（示例来自仓库自带的合成语料）：

```text
## 问题
什么时候该浇水

## 证据（按相关度）

[1] doc:demo / lesson_01 / c1
    先看土壤干湿，再决定浇不浇，不按固定天数。

[2] doc:demo / lesson_02 / c1
    每次记录至少包含：日期、天气、浇水量、观察到的变化、当时的判断。
```

- 每条证据都带**编号 + 出处**，可以顺着翻回原文；
- 默认**不调模型**，纯检索、免费、可复现；加 `--llm` 才会基于这些证据作答；
- 加 `--json` 给程序用。

## 核心特性

| | 特性 | 说明 |
|---|---|---|
| 🔍 | **溯源优先** | 来源文件、页码 / 时间戳 / 字符偏移、逐字文本，一个不少 |
| 📊 | **诚实指标** | `verbatim_rate` 与 `locatable_rate` 分开报，差距透明 |
| 📝 | **复核优先** | `attest review` 按风险排队逐条过，决策可导出为金标 |
| 🤖 | **离线优先** | OCR / ASR / 检索全本地；只有分类、判同、对齐会用到 LLM |
| 🛠️ | **易于扩展** | 领域主题、术语表、噪音词都在 `config/*.json`，改配置不改代码 |
| 🎬 | **字幕顺手导出** | `attest subtitle` 把转写直接变成 SRT / WebVTT，不用重跑模型 |
| 📦 | **单文件可分发** | `build_binary.sh` / `.ps1` 打成单文件程序，模型不打包 |

## 为什么叫 attest？

attest 是"作证、举证"。这个名字是刻意的：别的工具在**抽取**，attest 在**举证**。

> 传统做法：把文档切块 → 塞进模型 → 得到一个流畅但无法追溯的答案。
>
> attest 的做法：把原文切成**可定位的段** → 产出带出处的规则 → 让人逐条复核 → 只有复核过的才进下游。

具体差异：

- **不存"看起来像引用"的字符串**，而是存真实定位（第 12 页第 3 段 / 00:31–00:36 / 字符 1024–1088）；
- **不用单一准确率**，而是分开报"逐字命中"和"可定位"，让平滑的假象无处藏身；
- **复核不是事后补丁**，而是流水线里的正式一环，有排队、有决策、有金标。

## 配置

| 变量 | 默认值 | 用途 |
|------|--------|------|
| `EXTRACT_RAW` | `../raw` | 素材根目录 |
| `DEEPSEEK_API_KEY` | 无 | 仅分类 / 判同 / 对齐需要 |
| `EXTRACT_PROFILE` | `generic` | 领域主题配置（见下） |
| `EXTRACT_OCR_PRESET` | `lecture` | `book`（200dpi）或 `lecture`（150dpi） |
| `EXTRACT_OCR_WORKERS` | `auto` | 页面级 OCR 进程数 |
| `EXTRACT_OCR_ADAPTIVE` | `auto` | 按 CPU / 内存实时调并发 |
| `EXTRACT_SOFFICE` | 自动 | `.doc` / `.ppt` 转换用的 soffice |
| `EXTRACT_SSH_HOST` | 无 | 把 LibreOffice 放到远端执行 |

> 密钥只从环境变量或 `.env` 读取；`.env` 已在 `.gitignore` 中。

## 换成你自己的领域

主题列表、术语纠错表、噪音关键词都在 `config/*.json`：

```bash
EXTRACT_PROFILE=generic ./attest docs --in raw    # 通用主题（默认）
EXTRACT_PROFILE=mydomain ./attest docs            # 自建配置（./attest init 生成）
```

不想手写 JSON 的话，直接 `./attest init` 交互式生成。最小配置只需要写 `topics`：

```json
{
  "name": "mydomain",
  "topics": ["概念", "流程", "案例", "其他"],
  "glossary": [["错词", "对词"]],
  "course_keywords": ["关键词"],
  "prompt_role": "课程整理助手"
}
```

<details open>
<summary><strong>📋 命令一览</strong></summary>


```bash
./attest status                  # 一屏：进度、哪些阶段过期、下一步
./attest doctor                  # 环境自检
./attest docs                    # 文档提取（默认 raw → out/doc_text）
./attest asr                     # 视频转写
./attest evidence                # 证据层：合并 → 打包 → 核对 → 回填
./attest handoff                 # 导出交接层（带 _meta.json 血缘）
./attest index                   # 重建检索索引（SQLite FTS5）
./attest ask "关键词"             # 检索证据并拼成带编号的包裹
./attest init                    # 交互式生成领域配置（config/<name>.json）
./attest subtitle --in <视频>     # 顺便导出字幕（SRT / VTT），复用已有转写
./attest review                  # 逐条复核（TUI）；A 键跳过同类，显示原文上下文
./attest panel                   # 任务面板（TUI）
./attest test                    # 跑测试
```

所有子命令都有默认值；多写的参数会原样透传给底层模块。

</details>

## 参与贡献

欢迎任何形式的参与：提 issue、补测试、加领域配置、改文档都算。

1. **Fork 本仓库**
2. **创建特性分支**

   ```bash
   git checkout -b feature/AmazingFeature
   ```

3. **提交更改并推送，然后提交 Pull Request**

   ```bash
   ./bootstrap.sh && ./attest test    # 提交前请确保测试通过
   git commit -m "feat: 你的改动"
   git push origin feature/AmazingFeature
   ```

写代码前建议先看 `src/core/schema.py`（数据契约）和 `scripts/cli.py`（命令入口）。数据格式的改动请先开 issue 讨论。

## Roadmap

- [ ] 支持更多 OCR 引擎（PaddleOCR / Tesseract 可选后端）
- [ ] 视频：更多容器格式与说话人分离
- [ ] 复核工作台的批量操作与统计导出
- [ ] 把检索索引做成可替换后端（当前为 SQLite FTS5）
- [ ] 词级时间戳对齐，让视频引文精确到秒内
- [ ] 打包产物上架 Release（Linux / Windows 预编译）

> 注：核心定位是「可举证的 CLI 工具」，Web UI 属于社区可选的独立方向，不作为主干。

## 项目状态

早期可用版本（v0.1）：流水线已跑通、产物可复现，但**数据契约仍可能调整**。
生产使用前请先跑 `./attest doctor` 与 `./attest test`。

## 许可证

[MIT](./LICENSE) —— 可自由使用、修改、分发，保留版权声明即可。

本项目站在这些优秀开源库的肩膀上：

| 依赖 | 许可证 | 用途 |
|---|---|---|
| [PDFium](https://github.com/pypdfium2-team/pypdfium2) (`pypdfium2`) | BSD / Apache-2.0 | PDF 文本与页面渲染 |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | MIT | 推理运行时 |
| [RapidOCR](https://github.com/RapidAI/RapidOCR) | Apache-2.0 | 本地文字识别 |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | Apache-2.0 | SenseVoice 语音转写 |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | MIT | Whisper 回退通道 |

English documentation: [README.en.md](./README.en.md)

<!-- 演示图由脚本渲染（docs/demo.gif）；如需替换为实际录屏，直接覆盖该文件即可。 -->
