"""Giao diện chat cho Helpdesk Agent của Yên Sneaker (Streamlit).

Chạy:  streamlit run app.py               (model giả, offline)
       streamlit run app.py -- --real     (model thật, cần file .env)
Mở trình duyệt tại http://localhost:8501, dừng bằng Ctrl + C trong Terminal.
"""
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))      # để import được package helpdesk/
from helpdesk.agent import MAX_REPEATS, MAX_STEPS, run  # noqa: E402
from helpdesk.llm import mode  # noqa: E402

STATUS = {
    "done": ("✅", "Xong"),
    "loop_detected": ("🔁", "Dừng: phát hiện lặp → chuyển nhân viên"),
    "budget_exhausted": ("⏳", "Dừng: hết ngân sách → chuyển nhân viên"),
}
SAMPLES = [
    "Đơn YS1024 của mình giao tới đâu rồi? SĐT 0901234567",
    "Yên Run 01 size 42 còn hàng không shop?",
    "Đơn hàng 1027 size 41 hơi chật, đổi sang 42 được không?",
    "Đơn YS1031 sao mãi chưa tới vậy?",
    "Ship ra Đà Nẵng phí ship bao nhiêu?",
    "Giao trễ quá, cho mình gặp quản lý!",
]

st.set_page_config(page_title="Yên Sneaker · Helpdesk Agent", page_icon="👟")
st.title("👟 Yên Sneaker · Helpdesk Agent")
st.caption(f"{mode()} · Mỗi tin nhắn được xử lý độc lập (trí nhớ hội thoại sẽ thêm ở Buổi 2).")

if "chat" not in st.session_state:
    st.session_state.chat = []


def ask(question):
    """Nút câu hỏi mẫu: gửi câu hỏi như khi khách gõ vào ô chat."""
    st.session_state.pending = question


with st.sidebar:
    st.header("⚙️ Harness")
    max_steps = st.slider("Ngân sách bước (MAX_STEPS)", 1, 10, MAX_STEPS)
    loop_on = st.toggle("Bộ phát hiện lặp", value=True)
    show_trace = st.toggle("Mở sẵn trace", value=False)
    st.header("💬 Câu hỏi mẫu")
    for q in SAMPLES:
        st.button(q, on_click=ask, args=(q,))
    st.divider()
    st.button("🗑️ Xoá hội thoại", on_click=st.session_state.chat.clear)


def render(msg):
    with st.chat_message(msg["role"], avatar="🧑" if msg["role"] == "user" else "👟"):
        st.markdown(msg["content"])
        if msg["role"] == "assistant":
            icon, label = STATUS[msg["status"]]
            st.caption(f"{icon} {label} · {msg['steps']} bước · intent: `{msg['intent']}`")
            with st.expander("Agent đã làm gì (trace)", expanded=show_trace):
                st.code("\n".join(line.strip() for line in msg["trace"]), language="text", wrap_lines=True)


for msg in st.session_state.chat:
    render(msg)

question = st.chat_input("Nhập tin nhắn của khách, ví dụ: Đơn YS1024 tới đâu rồi?")
if st.session_state.get("pending"):
    question = st.session_state.pop("pending")

if question:
    user_msg = {"role": "user", "content": question}
    st.session_state.chat.append(user_msg)
    render(user_msg)

    trace = []
    with st.spinner("Agent đang xử lý..."):
        try:
            result = run(question, max_steps=max_steps,
                         max_repeats=MAX_REPEATS if loop_on else None, log=trace.append)
        except Exception as e:                      # ví dụ: chạy --real mà thiếu API key
            st.error(f"Lỗi khi chạy agent: {e}")
            st.stop()

    bot_msg = {"role": "assistant", "content": result["answer"], "status": result["status"],
               "steps": result["steps"], "intent": result["intent"]["intent"], "trace": trace}
    st.session_state.chat.append(bot_msg)
    render(bot_msg)
