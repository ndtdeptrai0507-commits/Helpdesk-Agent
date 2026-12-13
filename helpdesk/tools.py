"""Tính năng 2 - Hai Tool CHỈ ĐỌC trên dữ liệu giả JSON: tra đơn hàng, tra tồn kho.

Hợp đồng Tool: tên rõ, mô tả nói khi nào dùng, tham số có kiểu, lỗi trả về có `hint`
để model biết phải làm gì tiếp thay vì đoán.

Chạy thử:  python -m helpdesk.tools
"""
import json
import re
from pathlib import Path
from typing import Optional

from helpdesk.llm import tool_schema
from helpdesk.text import normalize

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
ORDERS = json.loads((DATA_DIR / "orders.json").read_text(encoding="utf-8"))
INVENTORY = json.loads((DATA_DIR / "inventory.json").read_text(encoding="utf-8"))

STATUS_TEXT = {"cho_xac_nhan": "Chờ xác nhận", "dang_dong_goi": "Đang đóng gói",
               "dang_giao": "Đang giao", "da_giao": "Đã giao", "da_huy": "Đã huỷ"}

# Giả lập: API của hãng vận chuyển này đang sập, tra đơn đang giao của hãng luôn bị timeout.
# Dùng để thử điều kiện dừng và bộ phát hiện lặp ở Bước 4.
CARRIER_DOWN = {"TốcHành Express"}


def lookup_order(order_id: str, phone: Optional[str] = None) -> dict:
    """Tra 1 đơn hàng theo mã đơn (YS + 4 số). Nếu có phone thì dùng để xác minh chủ đơn."""
    oid = re.sub(r"[\s\-]", "", order_id or "").upper()
    if not re.fullmatch(r"YS\d{4}", oid):
        return {"ok": False, "error": f"Mã đơn '{order_id}' sai định dạng",
                "hint": "Mã đơn có dạng YS + 4 chữ số, ví dụ YS1024. Hỏi lại khách."}
    order = ORDERS.get(oid)
    if order is None:
        return {"ok": False, "error": f"Không tìm thấy đơn {oid}",
                "hint": "Nhờ khách kiểm tra lại mã đơn trong SMS/email xác nhận. Không tự đoán mã khác."}
    if phone and re.sub(r"\D", "", phone) != order["phone"]:
        return {"ok": False, "error": "Số điện thoại không khớp với đơn",
                "hint": "Không tiết lộ thông tin đơn. Nhờ khách dùng SĐT đã đặt hàng."}
    if order["status"] == "dang_giao" and order["carrier"] in CARRIER_DOWN:
        return {"ok": False, "error": f"API hãng vận chuyển {order['carrier']} không phản hồi (timeout)",
                "retryable": True, "hint": "Lỗi tạm thời phía hãng vận chuyển. Nếu vẫn lỗi, báo khách và chuyển nhân viên."}
    return {"ok": True, "order_id": oid,
            "status": order["status"], "status_text": STATUS_TEXT[order["status"]],
            "items": order["items"], "total_vnd": order["total_vnd"], "carrier": order["carrier"],
            "eta": order.get("eta"), "delivered_at": order.get("delivered_at"),
            "phone_masked": order["phone"][:3] + "****" + order["phone"][-3:]}


def _find_product(product: str):
    q = normalize(product).strip()
    if not q:
        return None
    for p in INVENTORY:
        name, sku = normalize(p["name"]), normalize(p["sku"])
        if q == sku or q in name or name in q:
            return p
    return None


def check_inventory(product: str, size: Optional[str] = None) -> dict:
    """Tra tồn kho 1 mẫu giày theo tên/SKU; nếu có size (EU) thì chỉ trả size đó."""
    item = _find_product(product)
    if item is None:
        return {"ok": False, "error": f"Không tìm thấy mẫu '{product}'",
                "hint": "Các mẫu đang bán: " + ", ".join(p["name"] for p in INVENTORY) + ". Hỏi lại khách muốn mẫu nào."}
    stock = item["stock"]
    result = {"ok": True, "sku": item["sku"], "name": item["name"], "price_vnd": item["price_vnd"],
              "available_sizes": [s for s, n in stock.items() if n > 0]}
    if item.get("restock_date"):
        result["restock_date"] = item["restock_date"]
    if size is None or str(size).strip() == "":
        result["stock_by_size"] = stock
        return result
    s = re.sub(r"\D", "", str(size))
    if s not in stock:
        return {"ok": False, "error": f"Mẫu {item['name']} không có size {size}",
                "hint": f"Mẫu này chỉ có các size: {', '.join(stock)}."}
    result.update(size=s, in_stock=stock[s])
    return result


# ---- Phần model nhìn thấy: tên + mô tả + schema tham số -----------------------------------------
TOOLS = {"lookup_order": lookup_order, "check_inventory": check_inventory}

TOOL_SCHEMAS = [
    tool_schema(
        "lookup_order",
        "Tra cứu MỘT đơn hàng đã đặt: trạng thái, sản phẩm, ngày giao dự kiến. Dùng khi khách hỏi về đơn "
        "hoặc muốn đổi/trả. order_id dạng YS + 4 chữ số, ví dụ YS1024. Có SĐT của khách thì truyền vào "
        "phone để xác minh. Chỉ đọc, không thay đổi gì.",
        {"order_id": {"type": "string", "pattern": "^YS[0-9]{4}$"},
         "phone": {"type": "string", "description": "SĐT khách, 10 số bắt đầu bằng 0"}},
        required=["order_id"]),
    tool_schema(
        "check_inventory",
        "Tra tồn kho MỘT mẫu giày theo tên hoặc SKU, có thể lọc theo size EU. Dùng khi khách hỏi còn hàng, "
        "còn size, hoặc muốn đổi sang size khác. Ví dụ product='Yên Run 01', size='42'. Chỉ đọc.",
        {"product": {"type": "string", "description": "Tên mẫu hoặc SKU, vd 'Yên Run 01' / 'YS-RUN-01'"},
         "size": {"type": "string", "description": "Size EU, vd '42'. Bỏ trống để xem mọi size"}},
        required=["product"]),
]


if __name__ == "__main__":
    tests = [
        ("lookup_order", {"order_id": "YS1024", "phone": "0901234567"}),
        ("lookup_order", {"order_id": "1024"}),
        ("lookup_order", {"order_id": "YS9999"}),
        ("lookup_order", {"order_id": "YS1024", "phone": "0900000000"}),
        ("lookup_order", {"order_id": "YS1031"}),
        ("check_inventory", {"product": "Yên Run 01", "size": "42"}),
        ("check_inventory", {"product": "yen walk 02"}),
        ("check_inventory", {"product": "Nike Air"}),
    ]
    for name, args in tests:
        print(f"{name}({args})\n  -> {TOOLS[name](**args)}")
