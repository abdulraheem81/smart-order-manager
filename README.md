# Smart Order Manager — نظام إدارة طلبات العملاء

[![Tests](../../actions/workflows/tests.yml/badge.svg)](../../actions/workflows/tests.yml)

> **English:** Arabic (RTL) order-management web app for small shops: customers, orders with line items,
> discounts and configurable tax, status tracking with history, dashboard, Excel/print-to-PDF reports,
> admin/employee roles. Flask + SQLite, no front-end build step. Quick start: `pip install -r requirements.txt && python run.py`.

تطبيق ويب عربي (RTL) لإدارة العملاء والطلبات ومراحل تنفيذها للمتاجر والشركات الصغيرة.

## التشغيل السريع

المتطلبات: Python 3.10 أو أحدث.

```bash
cd smart-order-manager
python -m venv .venv
# Windows: .venv\Scripts\activate    |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

افتح http://127.0.0.1:5000. في أول تشغيل تظهر صفحة **الإعداد الأولي** لإنشاء حساب المدير وتحديد اسم المتجر والعملة.
لا توجد أي بيانات تجريبية أو كلمة مرور افتراضية.

## التشغيل في بيئة الإنتاج

```bash
export SOM_SECRET_KEY="$(python -c 'import secrets;print(secrets.token_hex(32))')"
export SOM_SECURE_COOKIES=1          # عند التشغيل خلف HTTPS (مطلوب في الإنتاج)
gunicorn -w 3 -b 0.0.0.0:8000 wsgi:app      # على Windows: waitress-serve --port=8000 wsgi:app
```

أو عبر Docker:

```bash
docker build -t smart-order-manager .
docker run -p 8000:8000 -v som-data:/data -e SOM_SECRET_KEY=... -e SOM_SECURE_COOKIES=1 smart-order-manager
```

ضع التطبيق خلف خادم عكسي (Nginx/Caddy) يوفر HTTPS.

| المتغير | الوصف | الافتراضي |
|---|---|---|
| `SOM_DATABASE` | مسار ملف قاعدة البيانات | `instance/smart_orders.db` |
| `SOM_SECRET_KEY` | مفتاح توقيع الجلسات | يُولَّد ويُحفظ في `instance/secret_key` |
| `SOM_SECURE_COOKIES` | `1` لإرسال الكوكيز عبر HTTPS فقط | `0` |
| `SOM_TRUST_PROXY` | `1` خلف خادم عكسي واحد (Coolify/Nginx) لقراءة IP العميل الحقيقي | `0` (و`1` في Docker) |
| `SOM_HOST` / `SOM_PORT` | عنوان ومنفذ `run.py` | `127.0.0.1` / `5000` |

## النشر على Coolify

1. ارفع المشروع إلى مستودع Git (GitHub/GitLab/Gitea).
2. في Coolify: Project ← Environment ← **+ New** ← اختر المستودع والفرع.
3. Build Pack: **Dockerfile**. المنفذ المكشوف (Ports Exposes): `8000`.
4. Domains: `https://orders.example.com` (يُصدر Coolify شهادة SSL تلقائياً).
5. Environment Variables (Runtime): `SOM_SECRET_KEY` (قيمة عشوائية طويلة، مقفلة) و`SOM_SECURE_COOKIES=1`.
6. Persistent Storage: Volume مُثبَّت على المسار `/data`.
7. Deploy، ثم افتح النطاق لإنشاء حساب المدير.

أدوات الإدارة داخل الحاوية من تبويب Terminal في Coolify:
`python manage.py reset-password admin` و `python manage.py backup /data/backup.db`.

## أدوات الإدارة

```bash
python manage.py reset-password admin      # إعادة تعيين كلمة مرور (مثلاً إذا نسي المدير كلمته)
python manage.py backup backup-2026-12-06.db   # نسخة احتياطية آمنة أثناء التشغيل
```

## الاختبارات

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

## البنية

```
app/
  __init__.py        مصنع التطبيق، الفلاتر، معالجة الأخطاء
  schema.sql         مخطط قاعدة البيانات
  db.py              طبقة الوصول للبيانات (استعلامات مُعلَّمة فقط)
  security.py        المصادقة، الصلاحيات، CSRF، ترويسات الأمان
  permissions.py     الأدوار والصلاحيات
  orders_logic.py    حالات الطلب، الحسابات، الترقيم، البحث
  settings_store.py  الإعدادات (العملة، الضريبة، …)
  utils.py           تحويل الأرقام العربية، المال، التحقق
  views/             auth, dashboard, customers, orders, reports, users, settings
  templates/         واجهات Jinja (RTL)
  static/            CSS و JavaScript (بدون مكتبات خارجية أو CDN)
tests/               32 اختباراً آلياً
```

## قرارات تصميم مهمة

- **المبالغ** تُخزَّن كأعداد صحيحة بأجزاء الألف من وحدة العملة لتجنب أخطاء التقريب، وتدعم عملات بـ 0 إلى 3 منازل عشرية.
- **العملة ونسبة الضريبة** تُحفظان مع كل طلب لحظة إنشائه؛ تعديل الإعدادات لا يغيّر الطلبات السابقة.
- **رقم الطلب** تسلسلي سنوي فريد (`ORD-2026-00001`) يُولَّد داخل معاملة قاعدة البيانات.
- **انتقالات الحالة**: جديد ← تم التأكيد ← قيد التنفيذ ← جاهز للتسليم ← تم التسليم، مع السماح بالرجوع خطوة لتصحيح الأخطاء. «تم التسليم» و«ملغي» نهائيتان، والإلغاء يتطلب سبباً. كل تغيير يُسجَّل بالتاريخ والمستخدم.
- **الطلب المتأخر**: تجاوز تاريخ التسليم ولم يُسلَّم أو يُلغَ.
- **حذف العميل** ممنوع إذا كانت لديه طلبات، حفاظاً على السجل.
- **PDF**: صفحة طباعة مهيأة تُحفظ PDF من المتصفح (لضمان تشكيل الحروف العربية بشكل صحيح). **Excel**: ملف ‎.xlsx حقيقي من الخادم باتجاه RTL، مع حماية من حقن الصيغ.

## الأمان

كلمات مرور مُجزّأة (scrypt)، حماية CSRF لكل النماذج، تحديد محاولات الدخول (5 كل 15 دقيقة)، إبطال جلسات المستخدم عند تغيير كلمة المرور أو الدور أو إيقاف الحساب، سياسة CSP صارمة للسكربتات، ومنع تخزين صفحات بيانات العملاء مؤقتاً.

## التوسع لاحقاً

طبقة البيانات تستخدم SQL قياسياً؛ للانتقال إلى PostgreSQL عند نمو البيانات أو تعدد الفروع يلزم تعديل `db.py` والمخطط فقط.
