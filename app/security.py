"""Authentication, authorisation, CSRF and HTTP security headers."""
import hmac
import secrets
from functools import wraps

from flask import abort, flash, g, redirect, request, session, url_for

from .db import query_one, query_value
from .permissions import permissions_for
from .settings_store import load_settings

PUBLIC_ENDPOINTS = {"auth.login", "auth.setup", "static", "healthz"}


def csrf_token() -> str:
    token = session.get("_csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf"] = token
    return token


def _check_csrf():
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token", "")
        expected = session.get("_csrf", "")
        if not expected or not sent or not hmac.compare_digest(sent, expected):
            abort(400, description="انتهت صلاحية النموذج أو أنه غير صالح. أعد تحميل الصفحة وحاول مرة أخرى.")


def load_current_user():
    g.user = None
    g.perms = set()
    user_id = session.get("user_id")
    if not user_id:
        return
    user = query_one("SELECT * FROM users WHERE id = ?", (user_id,))
    if (
        user is None
        or not user["is_active"]
        or user["session_version"] != session.get("session_version")
    ):
        session.clear()
        return
    g.user = user
    g.perms = permissions_for(user["role"], load_settings().employee_permissions)


def has_perm(perm: str) -> bool:
    return perm in getattr(g, "perms", set())


def before_request():
    _check_csrf()
    load_current_user()
    endpoint = request.endpoint or ""
    if endpoint in PUBLIC_ENDPOINTS:
        return None
    # First run: force creation of the admin account.
    if query_value("SELECT COUNT(*) FROM users", default=0) == 0:
        return redirect(url_for("auth.setup"))
    if g.user is None:
        if request.method == "GET":
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        abort(401)
    return None


def permission_required(*perms):
    """Require ALL given permissions."""

    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                abort(401)
            missing = [p for p in perms if not has_perm(p)]
            if missing:
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


def set_security_headers(response):
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "font-src 'self' data:; object-src 'none'; base-uri 'self'; form-action 'self'; "
        "frame-ancestors 'none'",
    )
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if g.get("user") is not None:
        # Pages carrying customer data must not be cached by shared caches / back button.
        response.headers["Cache-Control"] = "no-store"
    return response


def safe_next_url(target: str | None) -> str | None:
    """Only allow same-site relative redirects."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return None
    return target


def flash_errors(errors: dict):
    for msg in errors.values():
        flash(msg, "error")
