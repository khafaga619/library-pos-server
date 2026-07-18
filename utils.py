# -*- coding: utf-8 -*-
"""
دوال مساعدة عامة، وأهمها دوال التعامل مع القيم المالية باستخدام Decimal
لضمان دقة حسابية متناهية تمنع أخطاء التقريب التجاري (مشكلة الفاصلة العائمة).
"""

from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from config import CURRENCY_SYMBOL

TWO_PLACES = Decimal("0.01")


def to_decimal(value, default="0"):
    """
    تحويل أي قيمة (نص، عدد صحيح، عدد عشري) إلى Decimal بأمان.
    يستخدم في كل نقطة إدخال أو قراءة لقيمة مالية أو رقمية في البرنامج.
    """
    if value is None or value == "":
        value = default
    if isinstance(value, Decimal):
        return value
    try:
        # التحويل عبر str يمنع أخطاء التقريب الناتجة عن float
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal(default)


def quantize_money(value):
    """تقريب القيمة المالية إلى خانتين عشريتين (قروش) بدقة تجارية صحيحة."""
    d = to_decimal(value)
    return d.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def format_currency(value, with_symbol=True):
    """تنسيق القيمة المالية للعرض في الواجهة مع الفاصلة العشرية والرمز."""
    d = quantize_money(value)
    formatted = f"{d:,.2f}"
    if with_symbol:
        return f"{formatted} {CURRENCY_SYMBOL}"
    return formatted


def safe_int(value, default=0):
    """تحويل آمن إلى عدد صحيح (يُستخدم لأعداد القطع والدست)."""
    try:
        if value is None or value == "":
            return default
        return int(Decimal(str(value)))
    except (InvalidOperation, ValueError, TypeError):
        return default


def divide_money(numerator, denominator):
    """قسمة مالية آمنة مع تقريب لخانتين عشريتين، وتمنع القسمة على صفر."""
    num = to_decimal(numerator)
    den = to_decimal(denominator)
    if den == 0:
        return Decimal("0.00")
    return quantize_money(num / den)


def multiply_money(a, b):
    """ضرب مالي آمن مع تقريب لخانتين عشريتين."""
    return quantize_money(to_decimal(a) * to_decimal(b))


def pieces_to_dozens_and_rest(total_pieces, pieces_per_dozen):
    """
    تحويل إجمالي عدد القطع المتوفرة إلى (عدد الدست الكاملة، وباقي القطع المفردة)
    بناءً على عدد القطع داخل الدستة الواحدة لكل منتج.
    """
    total_pieces = safe_int(total_pieces)
    pieces_per_dozen = safe_int(pieces_per_dozen, default=1)
    if pieces_per_dozen <= 0:
        return 0, total_pieces
    dozens = total_pieces // pieces_per_dozen
    rest = total_pieces % pieces_per_dozen
    return dozens, rest


def compute_product_status(stock_pieces, min_threshold, max_threshold=None):
    """
    تحديد حالة المنتج (متوفر / منخفض / مطلوب شراء) بناءً على حد الأمان الأدنى.
    """
    from config import PRODUCT_STATUS
    stock_pieces = safe_int(stock_pieces)
    min_threshold = safe_int(min_threshold)
    if stock_pieces <= 0:
        return PRODUCT_STATUS["OUT"]
    if stock_pieces <= min_threshold:
        return PRODUCT_STATUS["LOW"]
    return PRODUCT_STATUS["AVAILABLE"]
