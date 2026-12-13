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
