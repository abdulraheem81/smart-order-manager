from conftest import ADMIN, Client, make_customer, make_order


def test_employee_default_permissions(admin, employee):
    cid = make_customer(employee)                         # can create
    oid = make_order(employee, cid)
    assert employee.post(f"/orders/{oid}/status", {"status": "confirmed"}).status_code == 302
    assert employee.post(f"/customers/{cid}/delete").status_code == 403
    assert employee.post(f"/orders/{oid}/delete").status_code == 403
    assert employee.get("/users/").status_code == 403
    assert employee.get("/settings/").status_code == 403
    assert employee.get("/reports/export.xlsx").status_code == 403
    assert employee.get("/reports/print").status_code == 403
    html = employee.get("/").data.decode()
    assert "إجمالي قيمة المبيعات" not in html             # financials hidden


def test_admin_can_grant_permissions(admin, employee):
    admin.post("/settings/", [("store_name", "م"), ("currency_code", "SAR"), ("currency_symbol", "ر.س"),
                              ("currency_decimals", "2"), ("tax_rate", "0"), ("tax_label", "ض"),
                              ("order_prefix", "ORD"), ("employee_permissions", "orders.view"),
                              ("employee_permissions", "reports.view"), ("employee_permissions", "reports.export")])
    assert employee.get("/reports/export.xlsx").status_code == 200
    assert employee.get("/customers/").status_code == 403      # revoked immediately
    assert employee.get("/customers/lookup?q=a").status_code == 403


def test_unauthenticated_cannot_read_data(admin, app):
    cid = make_customer(admin)
    anon = Client(app)
    for url in ("/customers/", f"/customers/{cid}", "/customers/lookup?q=a", "/orders/", "/reports/export.xlsx"):
        r = anon.get(url)
        assert r.status_code == 302 and "/login" in r.headers["Location"], url
    assert anon.post("/customers/new", {"name": "x", "phone": "0500000000"}).status_code == 401


def test_deactivated_user_logged_out(admin, employee, app):
    from app.db import query_one  # noqa
    with app.app_context():
        uid = query_one("SELECT id FROM users WHERE username='emp'")["id"]
    admin.post(f"/users/{uid}/edit", {"full_name": "موظف", "role": "employee"})   # is_active unchecked
    assert employee.get("/orders/").status_code == 302
    assert Client(app).login("emp", "Emp123456").status_code == 200


def test_last_admin_protected(admin, app):
    with app.app_context():
        from app.db import query_one
        uid = query_one("SELECT id FROM users WHERE username='admin'")["id"]
    r = admin.post(f"/users/{uid}/edit", {"full_name": "المدير", "role": "employee", "is_active": "1"})
    assert r.status_code == 200 and "لا يمكنك" in r.data.decode()


def test_employee_without_orders_view_redirected(admin, employee):
    admin.post("/settings/", [("store_name", "م"), ("currency_code", "SAR"), ("currency_symbol", "ر.س"),
                              ("currency_decimals", "2"), ("tax_rate", "0"), ("tax_label", "ض"),
                              ("order_prefix", "ORD"), ("employee_permissions", "customers.view")])
    r = employee.get("/")
    assert r.status_code == 302 and "/customers/" in r.headers["Location"]
