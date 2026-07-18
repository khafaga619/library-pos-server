# -*- coding: utf-8 -*-
"""
خادم المزامنة المركزي (Sync Server)
====================================
هذا الخادم هو "العقل المركزي" الذي يخزن قاعدة بيانات المكتبة الحقيقية.
كل من برنامج الحاسوب وتطبيق الهاتف لا يخزنان البيانات محلياً بعد الآن،
بل يرسلان كل طلب (بيع، إضافة منتج، ...) إلى هذا الخادم عبر الإنترنت،
والخادم هو من ينفذ العملية فعلياً على قاعدة البيانات ويرد بالنتيجة.

بهذه الطريقة، أي عملية بيع تتم من الحاسوب أو من الهاتف تُسجَّل فوراً
فى نفس المكان، ويراها الطرفان معاً.

طريقة العمل:
    - يستخدم نفس ملف database.py الأصلي بدون أي تعديل فى منطقه.
    - نقطة وصول واحدة عامة: POST /api/call
      body: {"method": "confirm_sale", "args": [...], "kwargs": {...}}
    - محمي برمز سري (API TOKEN) يجب إرساله فى الترويسة Authorization.
"""

import os
import threading
import datetime
from decimal import Decimal
from functools import wraps

from flask import Flask, request, jsonify

from database import Database

# --------------------------------------------------------------------------
# الإعداد
# --------------------------------------------------------------------------
API_TOKEN = os.environ.get("POS_API_TOKEN", "CHANGE_ME_SECRET_TOKEN")
DB_PATH = os.environ.get("POS_DB_PATH", os.path.join(os.path.dirname(__file__), "database.db"))

app = Flask(__name__)
db = Database(path=DB_PATH)
db_lock = threading.Lock()  # يمنع تنفيذ عمليتين على قاعدة البيانات فى نفس اللحظة


@app.after_request
def add_cors_headers(response):
    # يسمح لتطبيق الهاتف (وأي عميل آخر) بالاتصال بالخادم من أي مكان
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response

# قائمة الدوال المسموح استدعاؤها عن بُعد (كل الدوال العامة فى database.py
# ما عدا الدوال الداخلية التى تبدأ بـ underscore، ودالة close/__init__)
ALLOWED_METHODS = {
    name for name in dir(Database)
    if not name.startswith("_") and callable(getattr(Database, name))
    and name not in ("close",)
}


def require_token(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        auth = request.headers.get("Authorization", "")
        token = auth.replace("Bearer ", "").strip()
        if token != API_TOKEN:
            return jsonify({"ok": False, "error": "رمز الدخول غير صحيح (Unauthorized)"}), 401
        return f(*args, **kwargs)
    return wrapper


# --------------------------------------------------------------------------
# تحويل الأنواع الخاصة (Decimal، sqlite3.Row، date) إلى JSON وبالعكس
# --------------------------------------------------------------------------
def encode_value(value):
    if isinstance(value, Decimal):
        return {"__decimal__": str(value)}
    if isinstance(value, (datetime.date, datetime.datetime)):
        return {"__date__": value.isoformat()}
    if hasattr(value, "keys") and not isinstance(value, dict):
        # sqlite3.Row
        return {k: encode_value(value[k]) for k in value.keys()}
    if isinstance(value, dict):
        return {k: encode_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [encode_value(v) for v in value]
    return value


def decode_value(value):
    if isinstance(value, dict):
        if "__decimal__" in value:
            return Decimal(value["__decimal__"])
        if "__date__" in value:
            return value["__date__"]
        return {k: decode_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [decode_value(v) for v in value]
    return value


# --------------------------------------------------------------------------
# نقطة الوصول العامة
# --------------------------------------------------------------------------
@app.route("/api/ping", methods=["GET"])
def ping():
    return jsonify({"ok": True, "message": "الخادم يعمل بنجاح"})


@app.route("/api/call", methods=["POST"])
@require_token
def call_method():
    payload = request.get_json(force=True, silent=True) or {}
    method_name = payload.get("method")
    args = decode_value(payload.get("args", []))
    kwargs = decode_value(payload.get("kwargs", {}))

    if method_name not in ALLOWED_METHODS:
        return jsonify({"ok": False, "error": f"دالة غير مسموحة: {method_name}"}), 400

    try:
        with db_lock:
            method = getattr(db, method_name)
            result = method(*args, **kwargs)
        return jsonify({"ok": True, "result": encode_value(result)})
    except Exception as exc:  # نرجع رسالة الخطأ بوضوح للعميل بدل ما يفشل بصمت
        return jsonify({"ok": False, "error": str(exc)}), 400


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    app.run(host="0.0.0.0", port=port)
