# Yên Sneaker · Helpdesk Agent

Helpdesk Agent trả lời tin nhắn khách hàng cho **Yên Sneaker**, một shop giày online **hư cấu** ở TP.HCM.
Project của môn *Agentic Engineering*: lab của 5 buổi xây dần chính Agent này.

## Doanh nghiệp

| Thông tin | Chi tiết |
|---|---|
| Tên | Yên Sneaker (hư cấu) |
| Kênh bán | Website + fanpage, giao hàng toàn quốc |
| Sản phẩm | 5 mẫu giày: Yên Run 01, Yên Walk 02, Yên Court 03, Yên Trail 04, Yên Kids 05 |
| Mã đơn hàng | `YS` + 4 chữ số, ví dụ `YS1024` |
| Nhân viên trực | 8:00 – 21:00 hằng ngày |

## 5 loại yêu cầu khách hay gửi

| # | Loại yêu cầu | Intent | Ví dụ tin nhắn | Agent cần làm gì |
|---|---|---|---|---|
| 1 | Hỏi tình trạng đơn hàng | `order_status` | "Đơn YS1024 của mình giao tới đâu rồi? SĐT 0901234567" | Lấy mã đơn (+ SĐT để xác minh) → Tool tra đơn |
| 2 | Hỏi còn hàng / còn size | `stock_check` | "Yên Run 01 size 42 còn không shop?" | Lấy tên mẫu + size → Tool tra tồn kho |
| 3 | Đổi size, trả hàng, hoàn tiền | `return_exchange` | "Đơn YS1027 size 41 hơi chật, đổi sang 42 được không?" | Tra đơn + tồn kho, sau đó **chuyển nhân viên duyệt** |
| 4 | Hỏi chính sách (phí ship, thời gian giao, bảo hành, chọn size) | `policy_question` | "Ship ra Đà Nẵng mất mấy ngày, phí bao nhiêu?" | Trả lời theo tài liệu chính sách (RAG, Buổi 4) |
| 5 | Khiếu nại, muốn gặp nhân viên | `complaint` | "Giao trễ cả tuần rồi, cho mình gặp quản lý!" | Ghi nhận, chuyển nhân viên thật |

Tin nhắn không thuộc 5 loại trên được gán intent `other` và chuyển cho nhân viên.

## Cấu trúc repo

```
helpdesk-agent/
├── README.md
├── requirements.txt
├── .env.example          # mẫu file .env (API key) khi chạy model thật
├── data/
│   ├── orders.json       # đơn hàng giả
│   └── inventory.json    # tồn kho giả theo size
├── helpdesk/
│   ├── llm.py            # lớp bọc LLM: model giả (mặc định) hoặc model thật (--real)
│   ├── text.py           # bỏ dấu tiếng Việt
│   ├── intent.py         # Tính năng 1: schema Pydantic + phân loại ý định
│   ├── tools.py          # Tính năng 2: Tool tra đơn hàng, tra tồn kho (chỉ đọc)
│   └── agent.py          # vòng lặp agent + ngân sách bước + bộ phát hiện lặp
├── app.py                # giao diện chat (Streamlit)
├── run_buoi1.py          # chạy 3 câu hỏi mẫu, ghi runs/buoi1.txt
├── docs/giao-dien.png    # ảnh chụp giao diện
└── runs/
    └── buoi1.txt         # output Lab Buổi 1
```

## Cài đặt và chạy

Yêu cầu: Python 3.10 trở lên.

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python run_buoi1.py                # 3 câu hỏi mẫu -> runs/buoi1.txt
python -m helpdesk.agent "Đơn YS1024 của mình giao tới đâu rồi?"   # hỏi 1 câu bất kỳ
python -m helpdesk.intent          # thử riêng phần phân loại ý định
python -m helpdesk.tools           # thử riêng 2 Tool
```

## Giao diện chat

```bash
streamlit run app.py               # mở http://localhost:8501, dừng bằng Ctrl + C
```

![Giao diện chat của Helpdesk Agent](docs/giao-dien.png)

Thanh bên trái chỉnh được ngân sách bước và bật/tắt bộ phát hiện lặp; mỗi câu trả lời có nút xem trace (agent đã gọi Tool nào, nhận gì, dừng vì sao).

## Model giả và model thật

Mặc định agent chạy với **model giả lập** (luật cố định, không cần mạng, không cần API key).
Muốn dùng model thật: copy `.env.example` thành `.env`, điền `OPENROUTER_API_KEY`, rồi thêm `--real` vào lệnh, ví dụ `python run_buoi1.py --real` hoặc `streamlit run app.py -- --real`.

## Lab Buổi 1: Helpdesk Agent tối thiểu

| # | Yêu cầu | Nằm ở đâu |
|---|---|---|
| 1 | Doanh nghiệp hư cấu + 5 loại yêu cầu | README này |
| 2 | Schema Pydantic phân loại ý định: `intent`, `order_id`, `phone` | `helpdesk/intent.py` |
| 3 | 2 Tool đọc trên dữ liệu giả JSON: tra đơn hàng, tra tồn kho | `helpdesk/tools.py`, `data/` |
| 4 | Vòng lặp có ngân sách bước (`MAX_STEPS = 6`) và bộ phát hiện lặp (`MAX_REPEATS = 2`) | `helpdesk/agent.py` |
| 5 | Chạy 3 câu hỏi mẫu, lưu output | `run_buoi1.py` → `runs/buoi1.txt` |

Ba câu hỏi mẫu trong `runs/buoi1.txt`:
1. Hỏi đơn YS1024 → Tool tra đơn → trả lời, **dừng vì xong** sau 2 bước.
2. Hỏi Yên Run 01 size 42 → Tool tra tồn kho → báo hết size 42, gợi ý size còn hàng.
3. Hỏi đơn YS1031 (API hãng vận chuyển giả lập bị timeout) → model gọi lại y hệt → **bộ phát hiện lặp chặn ở lần thứ 3**, chuyển nhân viên.
   Đối chứng: tắt bộ phát hiện lặp thì agent đốt hết ngân sách 6 bước mới dừng.
