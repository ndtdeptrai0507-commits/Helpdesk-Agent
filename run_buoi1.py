"""Bước 5 - Chạy 3 câu hỏi mẫu qua Helpdesk Agent, lưu toàn bộ trace vào runs/buoi1.txt.

Chạy:  python run_buoi1.py            (model giả, offline, không cần API key)
       python run_buoi1.py --real     (model thật, cần file .env)
"""
from datetime import datetime
from pathlib import Path

from helpdesk.agent import MAX_REPEATS, MAX_STEPS, run
from helpdesk.llm import mode

QUESTIONS = [
    "Chào shop, đơn YS1024 của mình giao tới đâu rồi? SĐT mình 0901 234 567",   # Tool tra đơn
    "Giày Yên Run 01 size 42 còn hàng không shop?",                            # Tool tra tồn kho
    "Đơn YS1031 sao mãi chưa tới vậy, kiểm tra giúp mình với",                 # Tool lỗi -> điều kiện dừng
]
OUT = Path(__file__).resolve().parent / "runs" / "buoi1.txt"


def main():
    lines = []

    def log(text=""):
        print(text)
        lines.append(text)

    log("Helpdesk Agent · Yên Sneaker · Lab Buổi 1")
    log(f"mode: {mode()} | ngân sách: {MAX_STEPS} bước | phát hiện lặp: mỗi action tối đa {MAX_REPEATS} lần")
    log(f"chạy lúc: {datetime.now():%Y-%m-%d %H:%M:%S}")

    results = []
    for i, question in enumerate(QUESTIONS, 1):
        log()
        log(f"=== Câu {i}: {question}")
        results.append(run(question, log=log))

    log()
    log("=== Đối chứng: chạy lại câu 3 khi TẮT bộ phát hiện lặp (chỉ còn ngân sách bước)")
    baseline = run(QUESTIONS[2], max_repeats=None, log=log)

    log()
    log("=== Tóm tắt")
    for i, r in enumerate(results, 1):
        log(f"  Câu {i}: {r['status']:<16} {r['steps']} bước  intent={r['intent']['intent']}")
    log(f"  Đối chứng câu 3 (không phát hiện lặp): {baseline['status']}, {baseline['steps']} bước")

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nĐã lưu output vào {OUT.relative_to(Path(__file__).resolve().parent)}")


if __name__ == "__main__":
    main()
