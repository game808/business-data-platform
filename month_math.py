"""月份运算：多处模块原本各写一份，现统一在此。"""


def month_distance(start: str, end: str) -> int:
    """两个 yyyy-mm 之间相差的月数（end - start）。"""
    start_year, start_month = map(int, start.split("-"))
    end_year, end_month = map(int, end.split("-"))
    return (end_year - start_year) * 12 + end_month - start_month


def shift_month(month: str, offset: int) -> str:
    """把 yyyy-mm 平移 offset 个月。"""
    year, number = map(int, month.split("-"))
    absolute = year * 12 + number - 1 + offset
    return f"{absolute // 12:04d}-{absolute % 12 + 1:02d}"
