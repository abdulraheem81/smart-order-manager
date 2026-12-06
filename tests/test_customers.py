from conftest import make_customer, make_order


def test_customer_crud(admin):
    cid = make_customer(admin, name="سارة", phone="٠٥٠١٢٣٤٥٦٧", email="Sara@Example.com", city="عدن")
    page = admin.get(f"/customers/{cid}").data.decode()
    assert "سارة" in page and "0501234567" in page and "sara@example.com" in page
    r = admin.post(f"/customers/{cid}/edit", {"name": "سارة محمد", "phone": "0501234567", "city": "صنعاء"})
    assert r.status_code == 302
    assert "سارة محمد" in admin.get("/customers/?q=محمد").data.decode()
    assert admin.post(f"/customers/{cid}/delete").status_code == 302
    assert admin.get(f"/customers/{cid}").status_code == 404


def test_customer_validation(admin):
    r = admin.post("/customers/new", {"name": "", "phone": "abc", "email": "bad"})
    html = r.data.decode()
    assert r.status_code == 200
    assert "اسم العميل مطلوب" in html and "رقم الهاتف غير صالح" in html and "البريد الإلكتروني غير صالح" in html


def test_duplicate_phone_rejected(admin):
    make_customer(admin, phone="0509999999")
    r = admin.post("/customers/new", {"name": "آخر", "phone": "050-999-9999"})
    assert "مسجل مسبقاً" in r.data.decode()


def test_cannot_delete_customer_with_orders(admin):
    cid = make_customer(admin)
    make_order(admin, cid)
    admin.post(f"/customers/{cid}/delete")
    assert admin.get(f"/customers/{cid}").status_code == 200


def test_customer_order_history(admin):
    cid = make_customer(admin)
    make_order(admin, cid)
    make_order(admin, cid)
    html = admin.get(f"/customers/{cid}").data.decode()
    assert html.count('class="row-link num"') == 2


def test_lookup_json(admin):
    make_customer(admin, name="خالد", phone="0771234567")
    data = admin.get("/customers/lookup?q=خال").get_json()
    assert data[0]["name"] == "خالد"
    assert admin.get("/customers/lookup?q=077").get_json()[0]["phone"] == "0771234567"


def test_xss_escaped(admin):
    cid = make_customer(admin, name="<script>alert(1)</script>", phone="0500000001")
    html = admin.get(f"/customers/{cid}").data.decode()
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html
