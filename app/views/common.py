from math import ceil

from flask import request

from ..db import query_all, query_value

PER_PAGE = 20


def get_page() -> int:
    try:
        return max(1, int(request.args.get("page", 1)))
    except ValueError:
        return 1


def paginate(base_sql: str, where_sql: str, params: list, order_by: str, per_page: int = PER_PAGE):
    page = get_page()
    total = query_value(f"SELECT COUNT(*) FROM ({base_sql}{where_sql})", params, default=0)
    pages = max(1, ceil(total / per_page))
    page = min(page, pages)
    rows = query_all(
        f"{base_sql}{where_sql} ORDER BY {order_by} LIMIT ? OFFSET ?",
        [*params, per_page, (page - 1) * per_page],
    )
    return {"rows": rows, "page": page, "pages": pages, "total": total}
