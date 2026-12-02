import base64
import json
import mimetypes
import re
import time
from pathlib import Path

import requests

from . import config


class LLMError(Exception):
    pass


def _headers():
    if not config.API_KEY:
        raise LLMError("DEEPSEEK_API_KEY 未设置（环境变量或 .env）")
    return {
        "Authorization": f"Bearer {config.API_KEY}",
        "Content-Type": "application/json",
    }


def chat(messages, model=None, temperature=0.0, max_tokens=None, timeout=None):
    """调用 DeepSeek chat（OpenAI 兼容）。失败重试一次。"""
    payload = {
        "model": model or config.TEXT_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens or config.MAX_TOKENS,
    }
    last = None
    for attempt in range(2):
        try:
            r = requests.post(
                f"{config.API_BASE}/chat/completions",
                headers=_headers(),
                json=payload,
                timeout=timeout or config.TIMEOUT,
            )
            if r.status_code == 429 or r.status_code >= 500:
                last = f"HTTP {r.status_code}: {r.text[:200]}"
                time.sleep(2 + attempt * 3)
                continue
            r.raise_for_status()
            data = r.json()
            return data["choices"][0]["message"]["content"]
        except requests.RequestException as e:
            last = str(e)
            time.sleep(2 + attempt * 3)
    raise LLMError(last or "unknown LLM error")


def parse_json(text):
    s = (text or "").strip()
    if s.startswith("```"):
        s = s.strip("`")
        if s.lower().startswith("json"):
            s = s[4:]
    i, j = s.find("{"), s.rfind("}")
    if i == -1 or j == -1:
        raise LLMError("模型没返回 JSON: " + (text or "")[:200])
    raw = s[i : j + 1]
    # 1) 严格解析
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    # 2) 宽松解析：处理模型输出的未转义控制字符
    try:
        return json.loads(raw, strict=False)
    except json.JSONDecodeError:
        pass
    # 3) 轻量修复：去掉非法控制字符、尾逗号，再试
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", raw)
    cleaned = re.sub(r",(\s*[}\]])", r"\1", cleaned)
    try:
        return json.loads(cleaned, strict=False)
    except json.JSONDecodeError as e:
        raise LLMError("模型返回的 JSON 无法解析: " + str(e) + " | " + (text or "")[:200]) from e


def chat_json(messages, **kwargs):
    last = None
    for attempt in range(2):
        try:
            return parse_json(chat(messages, **kwargs))
        except LLMError as e:
            last = e
            if attempt == 0:
                time.sleep(1)
                continue
    raise last or LLMError("chat_json failed")


def vision_messages(prompt, image_path, user_text="只输出 JSON。"):
    """OpenAI 兼容的图片消息：data URI + base64。"""
    mime = mimetypes.guess_type(str(image_path))[0] or "image/png"
    b64 = base64.b64encode(Path(image_path).read_bytes()).decode()
    return [
        {"role": "system", "content": prompt},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": user_text},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime};base64,{b64}"},
                },
            ],
        },
    ]
