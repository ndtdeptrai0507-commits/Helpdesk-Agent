"""Vòng lặp Agent có ngân sách bước + bộ phát hiện lặp (dựa trên s1_03 và s1_04).

Mỗi câu hỏi:
  1. Phân loại ý định ra JSON có schema (tính năng 1, helpdesk/intent.py).
  2. Vòng lặp: model chọn hành động -> harness chạy Tool -> nối observation -> kiểm tra điều kiện dừng.
Điều kiện dừng do HARNESS đếm, không hỏi model "xong chưa":
  - Kiểu 1: model trả lời, không gọi Tool nữa                -> done
  - Kiểu 2: hết ngân sách MAX_STEPS lần gọi model            -> budget_exhausted, chuyển nhân viên
  - Lặp   : cùng (tool, args) hoặc cùng kết quả lặp quá MAX_REPEATS lần -> loop_detected, chuyển nhân viên

Chạy:  python -m helpdesk.agent "Đơn YS1024 của mình giao tới đâu rồi?"
       python -m helpdesk.agent "Đơn YS1031 sao mãi chưa tới?" --no-loop-detector
       python -m helpdesk.agent --real "..."          (model thật, cần .env)
"""
import argparse
import json
import re
from collections import Counter

from helpdesk.intent import classify
from helpdesk.llm import assistant_msg, chat, last_user, mode, tool_msg, tool_results
from helpdesk.text import normalize
from helpdesk.tools import TOOL_SCHEMAS, TOOLS

MAX_STEPS = 6       # ngân sách: tối đa 6 lần gọi model cho 1 câu hỏi
MAX_REPEATS = 2     # bộ phát hiện lặp: một action/observation được xuất hiện tối đa 2 lần

SYSTEM = (
    'Bạn là trợ lý chăm sóc khách hàng của Yên Sneaker (shop giày online hư cấu ở TP.HCM). '
    'Xưng "Yên", gọi khách là "bạn". Quy tắc:\n'
    "- Chỉ lấy dữ kiện về đơn hàng và tồn kho qua Tool; KHÔNG bịa trạng thái đơn, ngày giao, số lượng.\n"
    "- Thiếu mã đơn thì hỏi lại khách, không đoán.\n"
    "- Đổi trả, hoàn tiền, khiếu nại: không tự hứa; nói rõ sẽ chuyển nhân viên duyệt.\n"
    "- Câu hỏi chính sách: chưa có tài liệu, nói sẽ chuyển nhân viên.\n"
    "- Tool trả lỗi thì đọc hint; không gọi lại y hệt nhiều lần.\n"
    "- Trả lời ngắn gọn 1-3 câu bằng tiếng Việt."
)
INTENT_PREFIX = "Kết quả phân loại ý định (JSON): "
HANDOFF = ("Xin lỗi bạn, Yên chưa xử lý được yêu cầu này ngay lúc này. Yên đã chuyển cho nhân viên, "
           "bạn sẽ được liên hệ sớm (8:00-21:00).")
NO_TOOL_REPLY = {   # Buổi 1 chưa có Tool cho các loại này -> chuyển nhân viên
    "policy_question": "Câu hỏi về chính sách Yên sẽ chuyển cho nhân viên trả lời chính xác giúp bạn nhé.",
    "complaint": "Yên rất xin lỗi vì trải nghiệm chưa tốt. Yên đã chuyển ngay cho quản lý, bạn sẽ được liên hệ sớm.",
    "other": "Yên đã ghi nhận câu hỏi và chuyển cho nhân viên hỗ trợ bạn nhé.",
}


# ---- Model giả: đóng vai LLM bằng luật cố định (chạy offline, không cần API key) ---------------
def fake_model(messages, tools):
    """Cố tình 'cứng đầu' như s1_04: gặp lỗi tạm thời (retryable) là gọi lại y hệt.
    Chỉ harness mới chặn được kiểu lặp này."""
    info = json.loads(messages[1]["content"][len(INTENT_PREFIX):])
    intent, oid, phone = info["intent"], info["order_id"], info["phone"]
    question, results = last_user(messages), tool_results(messages)
    last = results[-1] if results else None

    def call(name, **args):
        args = {k: v for k, v in args.items() if v is not None}
        return {"content": None, "tool_calls": [{"id": f"call_{len(results) + 1}", "name": name, "args": args}]}

    def say(text):
        return {"content": text, "tool_calls": []}

    if last and last.get("retryable"):
        name, args = _last_call(messages)
        return call(name, **args)

    if intent == "order_status":
        if not oid:
            return say("Bạn cho Yên xin mã đơn (dạng YS + 4 số, ví dụ YS1024) để Yên tra giúp nhé.")
        if not results:
            return call("lookup_order", order_id=oid, phone=phone)
        return say(_order_answer(last))

    if intent == "stock_check":
        product, size = _extract_product(question), _extract_size(question)
        if not product:
            return say("Bạn cho Yên xin tên mẫu giày (ví dụ Yên Run 01) để Yên kiểm tra nhé.")
        if not results:
            return call("check_inventory", product=product, size=size)
        return say(_stock_answer(last))

    if intent == "return_exchange":
        if not oid:
            return say("Bạn cho Yên xin mã đơn cần đổi/trả (dạng YS + 4 số) nhé.")
        if not results:
            return call("lookup_order", order_id=oid, phone=phone)
        new_size = _extract_new_size(question)
        if len(results) == 1 and last["ok"] and last["status"] == "da_giao" and new_size:
            return call("check_inventory", product=last["items"][0]["name"], size=new_size)
        return say(_exchange_answer(results, new_size))

    return say(NO_TOOL_REPLY.get(intent, NO_TOOL_REPLY["other"]))


def _last_call(messages):
    m = next(m for m in reversed(messages) if m["role"] == "assistant" and m.get("tool_calls"))
    fn = m["tool_calls"][0]["function"]
    return fn["name"], json.loads(fn["arguments"])


def _extract_product(text):
    t = normalize(text)
    m = re.search(r"\bys-[a-z]+-\d+\b", t) or re.search(r"\byen\s+(?:run|walk|court|trail|kids)\b(?:\s*\d+)?", t)
    return m.group(0) if m else None


def _extract_size(text):
    m = re.search(r"\b(?:size|co|sz)\s*(\d{2})\b", normalize(text))
    return m.group(1) if m else None


def _extract_new_size(text):
    m = re.search(r"\bsang\s*(?:size\s*)?(\d{2})\b", normalize(text))
    return m.group(1) if m else None


def _items(order):
    return ", ".join(f"{i['name']} size {i['size']} x{i['qty']}" for i in order["items"])


def _order_answer(r):
    if not r["ok"]:
        return f"Xin lỗi bạn, Yên chưa tra được đơn ({r['error']}). Bạn kiểm tra lại mã đơn và SĐT đặt hàng giúp Yên nhé."
    head = f"Đơn {r['order_id']} ({_items(r)})"
    return {
        "dang_giao": f"{head} đang được {r['carrier']} giao, dự kiến tới ngày {r['eta']}.",
        "da_giao": f"{head} đã giao thành công ngày {r['delivered_at']}.",
        "cho_xac_nhan": f"{head} đang chờ shop xác nhận, dự kiến giao ngày {r['eta']}.",
        "da_huy": f"{head} đã bị huỷ. Nếu cần hỗ trợ thêm, Yên sẽ chuyển nhân viên giúp bạn.",
    }.get(r["status"], f"{head}: {r['status_text']}.")


def _stock_answer(r):
    if not r["ok"]:
        return f"Xin lỗi bạn, {r['error'][0].lower() + r['error'][1:]}. {r['hint'].split('. ')[0]}."
    sizes = ", ".join(r["available_sizes"]) or "không còn size nào"
    price = f"{r['price_vnd']:,}đ".replace(",", ".")
    if "size" not in r:
        return f"{r['name']} ({price}) hiện còn các size: {sizes}."
    if r["in_stock"] > 0:
        return f"{r['name']} size {r['size']} còn {r['in_stock']} đôi, giá {price}."
    others = f"Các size còn: {sizes}." if r["available_sizes"] else "Mẫu này đang tạm hết mọi size."
    extra = f" Dự kiến có hàng lại ngày {r['restock_date']}." if r.get("restock_date") else ""
    return f"{r['name']} size {r['size']} hiện đã hết hàng. {others}{extra}"


def _exchange_answer(results, new_size):
    order = results[0]
    if not order["ok"]:
        return _order_answer(order)
    if order["status"] != "da_giao":
        return f"Đơn {order['order_id']} đang ở trạng thái '{order['status_text']}', chưa thể đổi/trả. Yên chuyển nhân viên hỗ trợ bạn nhé."
    if len(results) > 1 and results[-1]["ok"]:
        s = results[-1]
        if s["in_stock"] > 0:
            return (f"{s['name']} size {s['size']} vẫn còn hàng. Yêu cầu đổi size cho đơn {order['order_id']} "
                    "cần nhân viên duyệt, Yên đã chuyển yêu cầu và nhân viên sẽ liên hệ bạn sớm.")
        return f"{s['name']} size {s['size']} hiện đã hết. Các size còn: {', '.join(s['available_sizes'])}. Bạn muốn đổi size nào ạ?"
    return f"Yên đã ghi nhận yêu cầu đổi/trả cho đơn {order['order_id']} và chuyển nhân viên duyệt, bạn chờ Yên chút nhé."


# ---- Harness: chạy Tool + vòng lặp + điều kiện dừng ---------------------------------------------
def execute(call):
    """Harness quyết định chạy gì: chỉ Tool có trong danh sách, sai tham số thì trả lỗi có hint."""
    fn = TOOLS.get(call["name"])
    if fn is None:
        return {"ok": False, "error": f"Tool '{call['name']}' không tồn tại", "hint": "Chỉ dùng: " + ", ".join(TOOLS)}
    try:
        return fn(**call["args"])
    except TypeError as e:
        return {"ok": False, "error": f"Sai tham số: {e}", "hint": "Xem lại schema của Tool."}


def run(question, max_steps=MAX_STEPS, max_repeats=MAX_REPEATS, log=print):
    intent = classify(question, log=log)                                   # tính năng 1
    log(f"  intent : {intent.model_dump_json()}")
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "system", "content": INTENT_PREFIX + intent.model_dump_json()},
                {"role": "user", "content": question}]
    seen_actions, seen_obs = Counter(), Counter()

    for step in range(1, max_steps + 1):                                    # ngân sách bước
        reply = chat(messages, TOOL_SCHEMAS, fake=fake_model)              # model chọn hành động
        messages.append(assistant_msg(reply))
        if not reply["tool_calls"]:                                        # dừng kiểu 1: đã trả lời
            log(f"  step {step}: model trả lời (không gọi Tool)")
            return _finish("done", reply["content"], step, intent, log)

        for call in reply["tool_calls"]:
            args = json.dumps(call["args"], ensure_ascii=False, sort_keys=True)
            seen_actions[call["name"] + args] += 1
            if max_repeats and seen_actions[call["name"] + args] > max_repeats:   # tín hiệu lặp 1: trùng action
                log(f"  step {step}: {call['name']}({args}) -> CHẶN, không chạy")
                return _finish("loop_detected", HANDOFF, step, intent, log,
                               reason=f"{call['name']}({args}) bị gọi lần thứ {seen_actions[call['name'] + args]}")
            result = execute(call)                                         # harness chạy Tool
            obs = json.dumps(result, ensure_ascii=False, sort_keys=True)
            log(f"  step {step}: {call['name']}({args}) -> {json.dumps(result, ensure_ascii=False)}")
            messages.append(tool_msg(call["id"], result))
            seen_obs[obs] += 1
            if max_repeats and seen_obs[obs] > max_repeats:                # tín hiệu lặp 2: trùng observation
                return _finish("loop_detected", HANDOFF, step, intent, log,
                               reason=f"cùng một kết quả Tool lặp {seen_obs[obs]} lần")

    return _finish("budget_exhausted", HANDOFF, max_steps, intent, log,    # dừng kiểu 2: hết ngân sách
                   reason=f"dùng hết {max_steps} bước mà chưa có câu trả lời")


def _finish(status, answer, steps, intent, log, reason=None):
    label = {"done": "XONG", "loop_detected": "DỪNG: phát hiện lặp -> chuyển nhân viên",
             "budget_exhausted": "DỪNG: hết ngân sách -> chuyển nhân viên"}[status]
    log(f"  => {label} | {steps} bước" + (f" | lý do: {reason}" if reason else ""))
    log(f"  Trả lời khách: {answer}")
    return {"status": status, "answer": answer, "steps": steps, "intent": intent.model_dump(), "reason": reason}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Helpdesk Agent của Yên Sneaker")
    ap.add_argument("question", nargs="?", default="Đơn YS1024 của mình giao tới đâu rồi? SĐT 0901234567")
    ap.add_argument("--max-steps", type=int, default=MAX_STEPS, help="ngân sách bước")
    ap.add_argument("--no-loop-detector", action="store_true", help="tắt bộ phát hiện lặp để so sánh")
    a = ap.parse_args()
    print("mode:", mode())
    print(f"> {a.question}")
    run(a.question, a.max_steps, None if a.no_loop_detector else MAX_REPEATS)
