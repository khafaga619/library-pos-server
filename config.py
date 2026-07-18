# -*- coding: utf-8 -*-
"""
إعدادات وثوابت النظام العامة.
يحتوي هذا الملف على الألوان الافتراضية، الأقسام الافتراضية، ومسارات الملفات.
"""

import os
import sys


def get_app_dir():
    """
    إرجاع مجلد تشغيل البرنامج الفعلي، سواء كان يعمل كسكربت بايثون
    أو كملف تنفيذي مبني عبر PyInstaller (وضع --onedir).
    هذا يضمن أن قاعدة البيانات تُنشأ دائماً بجانب البرنامج أينما تم نقله.
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


APP_DIR = get_app_dir()
DATABASE_PATH = os.path.join(APP_DIR, "database.db")
BACKUP_DIR = os.path.join(APP_DIR, "backups")
MAX_BACKUPS_TO_KEEP = 20
APP_TITLE = "نظام إدارة المكتبة الملكي - Royal Library POS"

# --------------------------------------------------------------------------
# لوحة الألوان الملكية الفاخرة الافتراضية
# --------------------------------------------------------------------------
DEFAULT_COLORS = {
    "background_primary": "#121212",   # خلفية داكنة فاخرة
    "background_secondary": "#1E1E1E", # رمادي فحم ناعم
    "background_card": "#232323",
    "background_hover": "#2A2A2A",
    "text_primary": "#F5F0E6",         # أبيض كريمي
    "text_secondary": "#B8B0A0",
    "accent_gold": "#D4AF37",          # ذهبي ملكي مطفي
    "accent_copper": "#B87333",        # نحاسي فخم
    "border_color": "#3A3A3A",
    "success": "#4CAF50",
    "warning": "#E0A72E",
    "danger": "#C0392B",
    "info": "#5DA9E9",
}

DEFAULT_FONT_FAMILY = "Cairo"
DEFAULT_FONT_SIZE = 11
DEFAULT_FONT_WEIGHT = "Normal"  # Normal / Bold

# --------------------------------------------------------------------------
# الأقسام السبعة الافتراضية للمكتبة (مع لون مميز لكل قسم)
# --------------------------------------------------------------------------
DEFAULT_CATEGORIES = [
    {"name": "كراس",            "color": "#D4AF37"},
    {"name": "أقلام",           "color": "#5DA9E9"},
    {"name": "أدوات هندسية",     "color": "#8E7CC3"},
    {"name": "شنط ومقالم",       "color": "#E07B39"},
    {"name": "ألعاب",           "color": "#4CAF50"},
    {"name": "إكسسوارات",        "color": "#C0392B"},
    {"name": "أدوات منزلية",     "color": "#B87333"},
]

PRODUCT_STATUS = {
    "AVAILABLE": "متوفر",
    "LOW": "منخفض",
    "OUT": "مطلوب شراء",
}

CURRENCY_SYMBOL = "ج.م"

SETTINGS_DEFAULTS = {
    "language": "ar",
    "font_family": DEFAULT_FONT_FAMILY,
    "font_size": str(DEFAULT_FONT_SIZE),
    "font_weight": DEFAULT_FONT_WEIGHT,
    "colors_json": "",  # يُملأ لاحقاً بصيغة JSON إذا تم تخصيصها
    "invoice_footer_text": "مرحباً بكم .. شرفتونا بزيارتكم 🌟",
    "last_printer_name": "",
}
