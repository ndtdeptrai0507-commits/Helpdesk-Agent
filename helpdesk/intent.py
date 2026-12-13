"""Tính năng 1 - Phân loại ý định, trích mã đơn và số điện thoại ra JSON có schema.

Schema Pydantic `IntentResult` gồm 3 trường: intent, order_id, phone.
Model trả JSON -> Pydantic kiểm tra -> nếu sai thì gửi lỗi lại cho model sửa (tối đa 2 lần, như s1_01).

Chạy thử:  python -m helpdesk.intent                      (các câu mẫu, model giả)
           python -m helpdesk.intent "tin nhắn của khách"
           python -m helpdesk.intent --real "..."         (model thật, cần .env)
"""
import json
import re
import sys
from typing import Literal, Optional

from pydantic import BaseModel, Field, ValidationError, field_validator

from helpdesk.llm import chat, mode
from helpdesk.text import normalize

Intent = Literal["order_status", "stock_check", "return_exchange", "policy_question", "complaint", "other"]


class IntentResult(BaseModel):
    intent: Intent = Field(description="Loại yêu cầu của khách (xem README)")
    order_id: Optional[str] = Field(default=None, pattern=r"^YS\d{4}$",
                                    description="Mã đơn dạng YS + 4 chữ số, ví dụ YS1024; null nếu khách không nêu")
    phone: Optional[str] = Field(default=None, pattern=r"^0\d{9}$",
                                 description="Số điện thoại 10 số bắt đầu bằng 0; null nếu khách không nêu")

    @field_validator("order_id", mode="before")
    @classmethod
    def _clean_order_id(cls, v):
        """'ys 1024', 'YS-1024' -> 'YS1024'. Không tự đoán tiền tố: '1024' vẫn bị coi là sai."""
        if v is None or str(v).strip() == "":
            return None
        return re.sub(r"[\s\-]", "", str(v)).upper()

    @field_validator("phone", mode="before")
    @classmethod
    def _clean_phone(cls, v):
        """'+84 901 234 567', '0901.234.567' -> '0901234567'."""
        if v is None or str(v).strip() == "":
            return None
        digits = re.sub(r"\D", "", str(v))
        if digits.startswith("84") and len(digits) == 11:
            digits = "0" + digits[2:]
        return digits


SYSTEM = (
    "Bạn phân loại tin nhắn khách hàng của shop giày Yên Sneaker. Chỉ trả về JSON đúng schema.\n"
    "intent: order_status (hỏi đơn hàng) | stock_check (hỏi còn hàng/size) | "
    "return_exchange (đổi size, trả hàng, hoàn tiền) | policy_question (hỏi chính sách) | "
    "complaint (khiếu nại, đòi gặp nhân viên) | other.\n"
    "order_id: mã đơn dạng YS + 4 chữ số (vd YS1024), null nếu không có.\n"
    "phone: số điện thoại 10 số bắt đầu bằng 0, null nếu không có."
)

# Luật của model giả, chạy trên văn bản đã bỏ dấu. Thứ tự trong list = độ ưu tiên.
RULES = [
    ("complaint", r"khieu nai|buc minh|that vong|qua te|te qua|gap (quan ly|nhan vien)"),
    ("return_exchange", r"\bdoi (size|sang|hang|giay|mau)|tra hang|tra lai|hoan tien|doi tra"),
    ("stock_check", r"con hang|het hang|con size|con (khong|ko|hong)\b|ton kho|co size"),
    ("order_status", r"\bdon\b.*(toi dau|den dau|giao chua|bao gio|chua (toi|den|nhan)|o dau|tinh trang)"
                     r"|van chuyen|theo doi don|kiem tra (giup )?don"),
    ("policy_question", r"chinh sach|phi (ship|giao|van chuyen)|bao hanh|bang size|chon size|mien phi"),
]


def fake_classifier(messages, tools=None):
    """Đóng vai model bằng luật cố định. Lần đầu hay 'quên' tiền tố YS; khi bị báo lỗi thì sửa."""
    text = messages[1]["content"]                                 # tin nhắn gốc của khách
    retry = any(m["role"] == "user" and m["content"].startswith("validation error") for m in messages)
    t = normalize(text)
    intent = next((name for name, pattern in RULES if re.search(pattern, t)), None)

    order_id = None
    m = re.search(r"\bys\s*-?\s*(\d{4})\b", t)
    if m:
        order_id = "YS" + m.group(1)
    else:
        m = re.search(r"\bdon(?: hang)?\s*(?:so\s*)?#?\s*(\d{4})\b", t)   # "đơn 1024" (thiếu YS)
        if m:
            order_id = ("YS" if retry else "") + m.group(1)
    if intent is None:
        intent = "order_status" if order_id else "other"

    p = re.search(r"(?:\+84|84|0)(?:[\s.\-]?\d){9}\b", text)
    phone = p.group(0) if p else None
    return {"content": json.dumps({"intent": intent, "order_id": order_id, "phone": phone}, ensure_ascii=False),
            "tool_calls": []}


def check(raw):
    """Trả (IntentResult, None) nếu hợp lệ, ngược lại (None, mô tả lỗi ngắn gọn theo tên field)."""
    try:
        start, end = raw.find("{"), raw.rfind("}")               # bỏ chữ thừa quanh JSON nếu có
        return IntentResult.model_validate(json.loads(raw[start:end + 1])), None
    except ValidationError as e:
        return None, "; ".join(f"{x['loc'][0] if x['loc'] else 'json'}: {x['msg']}" for x in e.errors())
    except ValueError as e:
        return None, f"not JSON: {e}"


def classify(text, max_tries=2, log=None):
    """Phân loại 1 tin nhắn. Sai schema thì gửi lỗi cho model sửa; hết lượt thì trả intent='other'."""
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]
    for attempt in range(1, max_tries + 1):
        raw = chat(messages, fake=fake_classifier, json_schema=IntentResult.model_json_schema())["content"] or ""
        result, error = check(raw)
        if result:
            return result
        if log:
            log(f"  intent lần {attempt} SAI SCHEMA -> {error}")
        messages += [{"role": "assistant", "content": raw},
                     {"role": "user", "content": f"validation error: {error}. Sửa lại, chỉ trả về JSON."}]
    if log:
        log(f"  không phân loại được sau {max_tries} lần -> intent=other (chuyển nhân viên)")
    return IntentResult(intent="other")


SAMPLES = [
    "Đơn YS1024 của mình giao tới đâu rồi? SĐT 0901 234 567",
    "Yên Run 01 size 42 còn không shop?",
    "Đơn hàng 1027 size 41 hơi chật, đổi sang 42 được không? sđt +84 912 345 678",
    "Ship ra Đà Nẵng mất mấy ngày, phí ship bao nhiêu?",
    "Giao trễ cả tuần rồi, cho mình gặp quản lý!",
    "Shop có tuyển cộng tác viên không?",
]

if __name__ == "__main__":
    print("mode:", mode())
    for text in sys.argv[1:] or SAMPLES:
        print(f"\n> {text}")
        print("  ->", classify(text, log=print).model_dump_json())

    print("\nSchema chặn dữ liệu sai (intent lạ + mã đơn thiếu YS):")
    _, err = check('{"intent": "hoi_gia", "order_id": "1024"}')
    print("  ->", err)
