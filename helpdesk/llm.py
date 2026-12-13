"""Lớp bọc LLM nhỏ, dựa trên common/llm.py trong demo của môn học.

Mặc định: OFFLINE. Mỗi module truyền vào một hàm `fake` đóng vai model bằng luật cố định,
nên chạy lần nào cũng ra cùng kết quả, không cần API key, không cần mạng.

Model thật (tuỳ chọn): thêm `--real` vào lệnh chạy (hoặc đặt DEMO_REAL=1).
Key đọc từ file .env ở thư mục gốc repo (xem .env.example). Cần `pip install openai`.

Mọi lời gọi trả về cùng một dạng:
    {"content": str | None, "tool_calls": [{"id": str, "name": str, "args": dict}]}
"""
import json
import os
import sys
from pathlib import Path


def _load_env(path=Path(__file__).resolve().parents[1] / ".env"):
    """Đọc .env (KEY=VALUE mỗi dòng) mà không cần cài thêm gói."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


_load_env()
if "--real" in sys.argv:                  # `python xxx.py --real` tương đương DEMO_REAL=1
    sys.argv.remove("--real")
    os.environ["DEMO_REAL"] = "1"
REAL = os.environ.get("DEMO_REAL") == "1"
MODEL = os.environ.get("DEMO_MODEL", "openai/gpt-4o-mini")


def _client():
    from openai import OpenAI
    key = os.environ.get("OPENROUTER_API_KEY")
    if key:
        return OpenAI(api_key=key, base_url=os.environ.get("OPENAI_BASE_URL", "https://openrouter.ai/api/v1"))
    return OpenAI(base_url=os.environ.get("OPENAI_BASE_URL"))        # dùng OPENAI_API_KEY


def mode():
    return f"REAL model: {MODEL}" if REAL else "OFFLINE fake model"


def tool_schema(name, description, properties, required=None):
    """Tạo định nghĩa Tool theo chuẩn OpenAI."""
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties,
                       "required": list(properties) if required is None else required}}}


def chat(messages, tools=None, fake=None, json_schema=None):
    """Gửi messages cho model (mặc định là model giả) và trả về reply đã chuẩn hoá."""
    if not REAL:
        return fake(messages, tools)
    kw = {"model": MODEL, "messages": messages, "temperature": 0}
    if tools:
        kw["tools"] = tools
    if json_schema:
        kw["response_format"] = {"type": "json_schema",
                                 "json_schema": {"name": "out", "schema": json_schema}}
    msg = _client().chat.completions.create(**kw).choices[0].message
    calls = [{"id": c.id, "name": c.function.name, "args": json.loads(c.function.arguments or "{}")}
             for c in (msg.tool_calls or [])]
    return {"content": msg.content, "tool_calls": calls}


def assistant_msg(reply):
    """Chuyển reply thành message để nối vào lịch sử hội thoại."""
    m = {"role": "assistant", "content": reply["content"]}
    if reply["tool_calls"]:
        m["tool_calls"] = [{"id": c["id"], "type": "function",
                            "function": {"name": c["name"], "arguments": json.dumps(c["args"], ensure_ascii=False)}}
                           for c in reply["tool_calls"]]
    return m


def tool_msg(call_id, result):
    return {"role": "tool", "tool_call_id": call_id, "content": json.dumps(result, ensure_ascii=False)}


def last_user(messages):
    return next(m["content"] for m in reversed(messages) if m["role"] == "user")


def tool_results(messages):
    """Tất cả kết quả Tool đã có, dạng JSON đã parse."""
    return [json.loads(m["content"]) for m in messages if m["role"] == "tool"]
