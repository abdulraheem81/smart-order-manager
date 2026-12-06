"""Role & permission model.

Admins always hold every permission. Employee permissions are configurable
by an admin from the settings page (stored in the `settings` table).
"""

PERMISSIONS = {
    "customers.view": "عرض العملاء وبياناتهم",
    "customers.create": "إضافة عملاء",
    "customers.edit": "تعديل بيانات العملاء",
    "customers.delete": "حذف العملاء",
    "orders.view": "عرض الطلبات",
    "orders.create": "إنشاء طلبات",
    "orders.edit": "تعديل الطلبات",
    "orders.status": "تغيير حالة الطلب",
    "orders.delete": "حذف الطلبات",
    "reports.view": "عرض التقارير والبحث المتقدم",
    "reports.export": "تصدير التقارير (Excel / PDF)",
    "dashboard.financials": "عرض الأرقام المالية في لوحة التحكم",
}

# Admin-only, never grantable to employees.
ADMIN_ONLY = {"users.manage", "settings.manage"}

DEFAULT_EMPLOYEE_PERMISSIONS = [
    "customers.view",
    "customers.create",
    "customers.edit",
    "orders.view",
    "orders.create",
    "orders.edit",
    "orders.status",
    "reports.view",
]

ROLES = {"admin": "مدير", "employee": "موظف"}


def permissions_for(role: str, employee_permissions) -> set:
    if role == "admin":
        return set(PERMISSIONS) | ADMIN_ONLY
    if role == "employee":
        return {p for p in employee_permissions if p in PERMISSIONS}
    return set()
