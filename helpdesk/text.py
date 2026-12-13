"""Tiện ích xử lý chuỗi tiếng Việt."""
import unicodedata


def normalize(text: str) -> str:
    """Chữ thường + bỏ dấu: 'Đơn hàng CÒN không' -> 'don hang con khong'."""
    t = unicodedata.normalize("NFD", (text or "").lower()).replace("đ", "d")
    return "".join(c for c in t if unicodedata.category(c) != "Mn")
