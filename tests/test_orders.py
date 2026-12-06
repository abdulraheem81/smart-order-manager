from conftest import make_customer, make_order, order_form
from app.orders_logic import compute_totals


def test_compute_totals_exact():
    items = [{"quantity": 2000, "unit_price": 10500}, {"quantity": 500, "unit_price": 3333}]
    _, sub, disc, tax, total = compute_totals(items, "percent", 1000, True, 1500)
    assert sub == 21000 + 1667       # 21.000 + 1.6665 -> 1.667
    assert disc == 2267               # 10% of 22.667
    assert tax == 3060                # 15% of 20.400
    assert total == 20400 + 3060


def test_create_order_with_numbering_and_totals(admin):
    cid = make_customer(admin)
    oid = make_order(admin, cid, items=[("قميص", "2", "50"), ("توصيل", "1", "15.5")],
                     discount_type="amount", discount_value="5.5", tax_enabled="1")
    html = admin.get(f"/orders/{oid}").data.decode()
    assert "ORD-2026-00001" in html
    assert "115.50" in html            # subtotal
    assert "110.00" in html            # total (no tax rate configured => 0)
    oid2 = make_order(admin, cid)
    assert "ORD-2026-00002" in admin.get(f"/orders/{oid2}").data.decode()


def test_tax_from_settings_and_snapshot(admin):
    admin.post("/settings/", {"store_name": "م", "currency_code": "SAR", "currency_symbol": "ر.س",
                              "currency_decimals": "2", "tax_enabled": "1", "tax_rate": "15",
                              "tax_label": "ضريبة القيمة المضافة", "order_prefix": "INV"})
    cid = make_customer(admin)
    oid = make_order(admin, cid, items=[("خدمة", "1", "100")], tax_enabled="1")
    html = admin.get(f"/orders/{oid}").data.decode()
    assert "INV-2026-00001" in html and "115.00" in html
    # Changing the rate later must not alter the existing order.
    admin.post("/settings/", {"store_name": "م", "currency_code": "SAR", "currency_symbol": "ر.س",
                              "currency_decimals": "2", "tax_enabled": "1", "tax_rate": "5",
                              "tax_label": "ض", "order_prefix": "INV"})
    assert "115.00" in admin.get(f"/orders/{oid}").data.decode()
    admin.post(f"/orders/{oid}/edit", order_form(cid, [("خدمة", "1", "200")], tax_enabled="1"))
    assert "230.00" in admin.get(f"/orders/{oid}").data.decode()   # still 15%


def test_order_validation(admin):
    cid = make_customer(admin)
    r = admin.post("/orders/new", order_form(cid, [("", "0", "-5")], delivery_date="2026-11-01"))
    html = r.data.decode()
    assert r.status_code == 200
    assert "الوصف مطلوب" in html and "تاريخ التسليم لا يمكن" in html
    r = admin.post("/orders/new", order_form(999, [("x", "1", "1")]))
    assert "العميل المحدد غير موجود" in r.data.decode()
    r = admin.post("/orders/new", order_form(cid, []))
    assert "أضف بنداً واحداً على الأقل" in r.data.decode()
    r = admin.post("/orders/new", order_form(cid, [("x", "1", "10")], discount_type="amount", discount_value="20"))
    assert "الخصم لا يمكن أن يتجاوز" in r.data.decode()


def test_status_flow_and_history(admin):
    cid = make_customer(admin)
    oid = make_order(admin, cid)
    for st in ("confirmed", "in_progress", "ready", "delivered"):
        assert admin.post(f"/orders/{oid}/status", {"status": st}).status_code == 302
    html = admin.get(f"/orders/{oid}").data.decode()
    assert html.count('class="when"') == 5   # created + 4 changes
    # Delivered is final
    admin.post(f"/orders/{oid}/status", {"status": "cancelled", "note": "x"})
    assert "تم التسليم" in admin.get(f"/orders/{oid}").data.decode()
    assert admin.get(f"/orders/{oid}/edit").status_code == 302


def test_invalid_transition_and_cancel_requires_note(admin):
    cid = make_customer(admin)
    oid = make_order(admin, cid)
    admin.post(f"/orders/{oid}/status", {"status": "delivered"})
    admin.post(f"/orders/{oid}/status", {"status": "cancelled"})
    from app.db import query_value  # noqa
    html = admin.get(f"/orders/{oid}").data.decode()
    assert html.count('class="when"') == 1
    admin.post(f"/orders/{oid}/status", {"status": "cancelled", "note": "طلب العميل"})
    assert "طلب العميل" in admin.get(f"/orders/{oid}").data.decode()


def test_search_and_filters(admin):
    c1 = make_customer(admin, name="محمد", phone="0711111111")
    c2 = make_customer(admin, name="فاطمة", phone="0722222222")
    o1 = make_order(admin, c1, order_date="2026-01-10")
    make_order(admin, c2, order_date="2026-06-10", delivery_date="2026-06-12")
    assert "محمد" in admin.get("/orders/?q=محمد").data.decode()
    assert "فاطمة" not in admin.get("/orders/?q=محمد").data.decode()
    assert "فاطمة" in admin.get("/orders/?q=0722").data.decode()
    assert "ORD-2026-00001" in admin.get("/orders/?q=00001").data.decode()
    assert "محمد" not in admin.get("/orders/?date_from=2026-03-01").data.decode()
    assert "فاطمة" in admin.get("/orders/?late=1").data.decode()          # delivery date in the past
    admin.post(f"/orders/{o1}/status", {"status": "confirmed"})
    html = admin.get("/orders/?status=confirmed").data.decode()
    assert "محمد" in html and "فاطمة" not in html


def test_dashboard_stats(admin):
    cid = make_customer(admin)
    make_order(admin, cid, items=[("a", "1", "100")])
    o2 = make_order(admin, cid, items=[("b", "1", "50")])
    admin.post(f"/orders/{o2}/status", {"status": "cancelled", "note": "x"})
    html = admin.get("/").data.decode()
    assert "100.00" in html        # sales exclude cancelled
    assert admin.get("/?period=today&chart=12m").status_code == 200


def test_print_and_exports(admin):
    cid = make_customer(admin, name="=HYPERLINK(1)")
    oid = make_order(admin, cid)
    assert "تفاصيل طلب" in admin.get(f"/orders/{oid}/print").data.decode()
    r = admin.get("/reports/export.xlsx?status=new")
    assert r.status_code == 200 and r.data[:2] == b"PK"
    import io
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(r.data)).active
    assert ws.sheet_view.rightToLeft
    assert ws["B6"].value == "'=HYPERLINK(1)"       # formula injection neutralised
    assert ws["K6"].value == 20
    assert "تقرير الطلبات" in admin.get("/reports/print").data.decode()


def test_delete_order(admin):
    cid = make_customer(admin)
    oid = make_order(admin, cid)
    assert admin.post(f"/orders/{oid}/delete").status_code == 302
    assert admin.get(f"/orders/{oid}").status_code == 404
