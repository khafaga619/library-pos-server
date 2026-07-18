# -*- coding: utf-8 -*-
"""
طبقة الوصول لقاعدة البيانات (SQLite).
تُنشئ قاعدة البيانات تلقائياً في نفس مجلد البرنامج باسم database.db
وتحتوي على كل الجداول والدوال اللازمة لكل أقسام النظام.
هذه القاعدة محلية بالكامل ومحمولة: نقل مجلد البرنامج بالكامل ينقل معه
كل البيانات والمنتجات والموردين والإعدادات دون أي فقد.
"""

import sqlite3
import json
import datetime
from decimal import Decimal, ROUND_HALF_UP

from config import DATABASE_PATH, DEFAULT_CATEGORIES, SETTINGS_DEFAULTS
from utils import (
    to_decimal, quantize_money, divide_money, multiply_money,
    safe_int, pieces_to_dozens_and_rest, compute_product_status,
)


def now_str():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str():
    return datetime.date.today().strftime("%Y-%m-%d")


class Database:
    """
    كائن واحد يُدار مركزياً في التطبيق للتعامل مع قاعدة البيانات المحلية.
    يستخدم sqlite3 القياسية المدمجة في بايثون، بدون أي اعتمادية خارجية.
    """

    def __init__(self, path=None):
        self.path = path or DATABASE_PATH
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.row_factory = sqlite3.Row
        self._create_schema()
        self._migrate_schema()
        self._seed_defaults()

    # ------------------------------------------------------------------
    # إنشاء الهيكل (Schema)
    # ------------------------------------------------------------------
    def _create_schema(self):
        cur = self.conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS categories (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                name        TEXT NOT NULL UNIQUE,
                color       TEXT NOT NULL DEFAULT '#D4AF37',
                sort_order  INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS suppliers (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                name                TEXT NOT NULL UNIQUE,
                phone               TEXT DEFAULT '',
                notes               TEXT DEFAULT '',
                transaction_count   INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS products (
                id                      INTEGER PRIMARY KEY AUTOINCREMENT,
                code                    TEXT NOT NULL UNIQUE,
                category_id             INTEGER NOT NULL,
                name                    TEXT NOT NULL,
                supplier_id             INTEGER,
                dozen_purchase_price    TEXT NOT NULL DEFAULT '0',
                dozen_shipped_count     REAL NOT NULL DEFAULT 0,
                pieces_per_dozen        INTEGER NOT NULL DEFAULT 1,
                piece_purchase_price    TEXT NOT NULL DEFAULT '0',
                piece_sale_price        TEXT NOT NULL DEFAULT '0',
                dozen_sale_price        TEXT NOT NULL DEFAULT '0',
                min_threshold           INTEGER NOT NULL DEFAULT 0,
                max_threshold           INTEGER NOT NULL DEFAULT 0,
                stock_pieces            INTEGER NOT NULL DEFAULT 0,
                created_at              TEXT NOT NULL,
                updated_at              TEXT NOT NULL,
                FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE RESTRICT,
                FOREIGN KEY (supplier_id) REFERENCES suppliers(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS sales (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                invoice_number  TEXT NOT NULL UNIQUE,
                sale_date       TEXT NOT NULL,
                total           TEXT NOT NULL DEFAULT '0',
                customer_name   TEXT NOT NULL DEFAULT '',
                customer_phone  TEXT NOT NULL DEFAULT '',
                created_at      TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sale_items (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                sale_id             INTEGER NOT NULL,
                product_id          INTEGER,
                product_name        TEXT NOT NULL,
                category_name       TEXT NOT NULL DEFAULT '',
                quantity            INTEGER NOT NULL,
                unit_price          TEXT NOT NULL,
                discount_percent    TEXT NOT NULL DEFAULT '0',
                total               TEXT NOT NULL,
                FOREIGN KEY (sale_id) REFERENCES sales(id) ON DELETE CASCADE,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS settings (
                key     TEXT PRIMARY KEY,
                value   TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS expenses (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                expense_date    TEXT NOT NULL,
                category        TEXT NOT NULL DEFAULT 'إداريات أخرى',
                description     TEXT NOT NULL DEFAULT '',
                amount          TEXT NOT NULL DEFAULT '0',
                created_at      TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_products_category ON products(category_id);
            CREATE INDEX IF NOT EXISTS idx_products_supplier ON products(supplier_id);
            CREATE INDEX IF NOT EXISTS idx_products_name ON products(name);
            CREATE INDEX IF NOT EXISTS idx_sale_items_sale ON sale_items(sale_id);
            CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(expense_date);
            """
        )
        self.conn.commit()

    def _migrate_schema(self):
        """
        ترقية آمنة لقواعد البيانات المُنشأة قبل هذا التحديث: تضيف أعمدة
        بيانات العميل لجدول الفواتير إذا لم تكن موجودة، دون فقد أي بيانات.
        """
        cur = self.conn.execute("PRAGMA table_info(sales)")
        existing_columns = {row["name"] for row in cur.fetchall()}

        if "customer_name" not in existing_columns:
            self.conn.execute("ALTER TABLE sales ADD COLUMN customer_name TEXT NOT NULL DEFAULT ''")
        if "customer_phone" not in existing_columns:
            self.conn.execute("ALTER TABLE sales ADD COLUMN customer_phone TEXT NOT NULL DEFAULT ''")

        cur = self.conn.execute("PRAGMA table_info(sale_items)")
        sale_item_columns = {row["name"] for row in cur.fetchall()}
        if "discount_percent" not in sale_item_columns:
            self.conn.execute(
                "ALTER TABLE sale_items ADD COLUMN discount_percent TEXT NOT NULL DEFAULT '0'"
            )

        self.conn.commit()

    def _seed_defaults(self):
        cur = self.conn.cursor()
        cur.execute("SELECT COUNT(*) AS c FROM categories")
        if cur.fetchone()["c"] == 0:
            for i, cat in enumerate(DEFAULT_CATEGORIES):
                cur.execute(
                    "INSERT INTO categories (name, color, sort_order) VALUES (?, ?, ?)",
                    (cat["name"], cat["color"], i),
                )
        for key, value in SETTINGS_DEFAULTS.items():
            cur.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (key, value),
            )
        self.conn.commit()

    # ------------------------------------------------------------------
    # الأقسام (Categories)
    # ------------------------------------------------------------------
    def get_categories(self):
        cur = self.conn.execute(
            "SELECT * FROM categories ORDER BY sort_order ASC, id ASC"
        )
        return cur.fetchall()

    def add_category(self, name, color):
        cur = self.conn.execute("SELECT COALESCE(MAX(sort_order), -1) + 1 AS n FROM categories")
        next_order = cur.fetchone()["n"]
        self.conn.execute(
            "INSERT INTO categories (name, color, sort_order) VALUES (?, ?, ?)",
            (name.strip(), color, next_order),
        )
        self.conn.commit()

    def update_category(self, category_id, name=None, color=None):
        fields, values = [], []
        if name is not None:
            fields.append("name = ?")
            values.append(name.strip())
        if color is not None:
            fields.append("color = ?")
            values.append(color)
        if not fields:
            return
        values.append(category_id)
        self.conn.execute(f"UPDATE categories SET {', '.join(fields)} WHERE id = ?", values)
        self.conn.commit()

    def delete_category(self, category_id):
        cur = self.conn.execute(
            "SELECT COUNT(*) AS c FROM products WHERE category_id = ?", (category_id,)
        )
        if cur.fetchone()["c"] > 0:
            raise ValueError("لا يمكن حذف قسم يحتوي على منتجات مرتبطة به.")
        self.conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
        self.conn.commit()

    # ------------------------------------------------------------------
    # الموردين (Suppliers)
    # ------------------------------------------------------------------
    def get_suppliers(self):
        cur = self.conn.execute(
            "SELECT * FROM suppliers ORDER BY transaction_count DESC, name ASC"
        )
        return cur.fetchall()

    def add_supplier(self, name, phone="", notes=""):
        self.conn.execute(
            "INSERT INTO suppliers (name, phone, notes, transaction_count) VALUES (?, ?, ?, 0)",
            (name.strip(), phone.strip(), notes.strip()),
        )
        self.conn.commit()

    def update_supplier(self, supplier_id, name=None, phone=None, notes=None):
        fields, values = [], []
        if name is not None:
            fields.append("name = ?")
            values.append(name.strip())
        if phone is not None:
            fields.append("phone = ?")
            values.append(phone.strip())
        if notes is not None:
            fields.append("notes = ?")
            values.append(notes.strip())
        if not fields:
            return
        values.append(supplier_id)
        self.conn.execute(f"UPDATE suppliers SET {', '.join(fields)} WHERE id = ?", values)
        self.conn.commit()

    def delete_supplier(self, supplier_id):
        self.conn.execute(
            "UPDATE products SET supplier_id = NULL WHERE supplier_id = ?", (supplier_id,)
        )
        self.conn.execute("DELETE FROM suppliers WHERE id = ?", (supplier_id,))
        self.conn.commit()

    def _bump_supplier_usage(self, supplier_id):
        if supplier_id is None:
            return
        self.conn.execute(
            "UPDATE suppliers SET transaction_count = transaction_count + 1 WHERE id = ?",
            (supplier_id,),
        )

    # ------------------------------------------------------------------
    # المنتجات (Products)
    # ------------------------------------------------------------------
    def compute_prices(self, dozen_purchase_price, pieces_per_dozen, piece_sale_price):
        """
        حساب سعر شراء القطعة وسعر بيع الدستة تلقائياً بدقة مالية كاملة.
        """
        piece_purchase_price = divide_money(dozen_purchase_price, pieces_per_dozen)
        dozen_sale_price = multiply_money(piece_sale_price, pieces_per_dozen)
        return piece_purchase_price, dozen_sale_price

    def generate_next_code(self):
        """توليد كود تسلسلي تلقائي إذا لم يقم المستخدم بإدخال كود يدوي أو عبر الباركود."""
        cur = self.conn.execute("SELECT COUNT(*) AS c FROM products")
        count = cur.fetchone()["c"]
        return f"P{count + 1:06d}"

    def add_product(self, code, category_id, name, supplier_id,
                     dozen_purchase_price, dozen_shipped_count, pieces_per_dozen,
                     piece_sale_price, min_threshold, max_threshold):
        """
        إضافة منتج جديد، مع الحساب التلقائي لسعر شراء القطعة وسعر بيع الدستة،
        وتحديث رصيد المخزون بعدد القطع المشحونة بالكامل (دست × قطع بالدستة).
        الكمية بالدستة (dozen_shipped_count) تقبل الكسور العشرية (مثال: 2.5 دستة)
        لتغطية حالات الشحنات غير الكاملة، ويُقرَّب إجمالي القطع الناتج لأقرب
        قطعة صحيحة لأن رصيد المخزون بالقطع لا يقبل الكسور.
        """
        dozen_purchase_price = quantize_money(dozen_purchase_price)
        piece_sale_price = quantize_money(piece_sale_price)
        pieces_per_dozen = safe_int(pieces_per_dozen, 1) or 1
        dozen_shipped_count = to_decimal(dozen_shipped_count, "0")
        min_threshold = safe_int(min_threshold, 0)
        max_threshold = safe_int(max_threshold, 0)

        piece_purchase_price, dozen_sale_price = self.compute_prices(
            dozen_purchase_price, pieces_per_dozen, piece_sale_price
        )
        stock_pieces = int(
            (dozen_shipped_count * pieces_per_dozen).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        )

        code = (code or "").strip() or self.generate_next_code()
        ts = now_str()

        self.conn.execute(
            """
            INSERT INTO products (
                code, category_id, name, supplier_id,
                dozen_purchase_price, dozen_shipped_count, pieces_per_dozen,
                piece_purchase_price, piece_sale_price, dozen_sale_price,
                min_threshold, max_threshold, stock_pieces, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                code, category_id, name.strip(), supplier_id,
                str(dozen_purchase_price), float(dozen_shipped_count), pieces_per_dozen,
                str(piece_purchase_price), str(piece_sale_price), str(dozen_sale_price),
                min_threshold, max_threshold, stock_pieces, ts, ts,
            ),
        )
        self._bump_supplier_usage(supplier_id)
        self.conn.commit()
        return code

    def update_product(self, product_id, **fields):
        """
        تعديل بيانات منتج قائم. يعيد حساب الأسعار المشتقة تلقائياً إذا تغيرت
        القيم المدخلة يدوياً (سعر شراء الدستة، عدد القطع بالدستة، سعر بيع القطعة).
        """
        cur = self.conn.execute("SELECT * FROM products WHERE id = ?", (product_id,))
        row = cur.fetchone()
        if row is None:
            raise ValueError("المنتج غير موجود.")

        merged = dict(row)
        merged.update(fields)

        dozen_purchase_price = quantize_money(merged["dozen_purchase_price"])
        pieces_per_dozen = safe_int(merged["pieces_per_dozen"], 1) or 1
        piece_sale_price = quantize_money(merged["piece_sale_price"])
        piece_purchase_price, dozen_sale_price = self.compute_prices(
            dozen_purchase_price, pieces_per_dozen, piece_sale_price
        )

        # إذا تغير عدد القطع بالدستة يعاد حساب رصيد المخزون بالتناسب لمنع فقد الدقة
        old_pieces_per_dozen = safe_int(row["pieces_per_dozen"], 1) or 1
        stock_pieces = safe_int(merged.get("stock_pieces", row["stock_pieces"]))
        if "pieces_per_dozen" in fields and pieces_per_dozen != old_pieces_per_dozen:
            dozens_equiv = Decimal(stock_pieces) / Decimal(old_pieces_per_dozen)
            stock_pieces = int(dozens_equiv * pieces_per_dozen)

        self.conn.execute(
            """
            UPDATE products SET
                code = ?, category_id = ?, name = ?, supplier_id = ?,
                dozen_purchase_price = ?, dozen_shipped_count = ?, pieces_per_dozen = ?,
                piece_purchase_price = ?, piece_sale_price = ?, dozen_sale_price = ?,
                min_threshold = ?, max_threshold = ?, stock_pieces = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                merged["code"], merged["category_id"], merged["name"], merged["supplier_id"],
                str(dozen_purchase_price), float(to_decimal(merged["dozen_shipped_count"], "0")),
                pieces_per_dozen,
                str(piece_purchase_price), str(piece_sale_price), str(dozen_sale_price),
                safe_int(merged["min_threshold"]), safe_int(merged["max_threshold"]),
                stock_pieces, now_str(), product_id,
            ),
        )
        self.conn.commit()

    def delete_product(self, product_id):
        self.conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
        self.conn.commit()

    def get_all_products(self, category_id=None, search_text=None):
        """
        جلب المنتجات مع إمكانية الفلترة حسب القسم و/أو نص بحث حر
        (بالاسم أو الكود أو اسم المورد)، يُستخدم في شاشة أقسام المنتجات.
        """
        base_query = """
            SELECT p.*, c.name AS category_name, c.color AS category_color,
                   s.name AS supplier_name
            FROM products p
            LEFT JOIN categories c ON c.id = p.category_id
            LEFT JOIN suppliers s ON s.id = p.supplier_id
        """
        conditions = []
        params = []

        if category_id:
            conditions.append("p.category_id = ?")
            params.append(category_id)

        search_text = (search_text or "").strip()
        if search_text:
            like = f"%{search_text}%"
            conditions.append("(p.name LIKE ? OR p.code LIKE ? OR s.name LIKE ?)")
            params.extend([like, like, like])

        if conditions:
            base_query += " WHERE " + " AND ".join(conditions)
        base_query += " ORDER BY p.name ASC"

        cur = self.conn.execute(base_query, params)
        return cur.fetchall()

    def search_products(self, query, limit=30):
        """بحث فوري بالاسم أو الكود، يُستخدم في سلة البيع وحقل الإكمال التلقائي."""
        like = f"%{query.strip()}%"
        cur = self.conn.execute(
            """
            SELECT p.*, c.name AS category_name, c.color AS category_color
            FROM products p
            LEFT JOIN categories c ON c.id = p.category_id
            WHERE p.name LIKE ? OR p.code LIKE ?
            ORDER BY p.name ASC
            LIMIT ?
            """,
            (like, like, limit),
        )
        return cur.fetchall()

    def get_product_by_code(self, code):
        cur = self.conn.execute("SELECT * FROM products WHERE code = ?", (code,))
        return cur.fetchone()

    def get_product_by_id(self, product_id):
        cur = self.conn.execute(
            """
            SELECT p.*, c.name AS category_name, c.color AS category_color
            FROM products p
            LEFT JOIN categories c ON c.id = p.category_id
            WHERE p.id = ?
            """,
            (product_id,),
        )
        return cur.fetchone()

    def get_distinct_product_names(self, query=""):
        """قائمة أسماء المنتجات الفريدة، لتغذية خاصية الإكمال التلقائي الذكي."""
        if query:
            cur = self.conn.execute(
                "SELECT DISTINCT name FROM products WHERE name LIKE ? ORDER BY name ASC",
                (f"%{query.strip()}%",),
            )
        else:
            cur = self.conn.execute("SELECT DISTINCT name FROM products ORDER BY name ASC")
        return [r["name"] for r in cur.fetchall()]

    def get_low_stock_products(self):
        cur = self.conn.execute(
            """
            SELECT p.*, c.name AS category_name, s.name AS supplier_name
            FROM products p
            LEFT JOIN categories c ON c.id = p.category_id
            LEFT JOIN suppliers s ON s.id = p.supplier_id
            WHERE p.stock_pieces <= p.min_threshold
            ORDER BY p.stock_pieces ASC
            """
        )
        return cur.fetchall()

    # ------------------------------------------------------------------
    # المبيعات (Sales / POS)
    # ------------------------------------------------------------------
    def generate_invoice_number(self):
        cur = self.conn.execute("SELECT COUNT(*) AS c FROM sales")
        count = cur.fetchone()["c"]
        return f"INV-{datetime.date.today().strftime('%Y%m%d')}-{count + 1:05d}"

    def _line_total_after_discount(self, unit_price, quantity, discount_percent):
        """
        حساب إجمالي بند الفاتورة بعد تطبيق نسبة الخصم (إن وجدت) على سعر القطعة،
        بدقة مالية كاملة باستخدام Decimal.
        """
        gross = multiply_money(unit_price, quantity)
        discount_percent = to_decimal(discount_percent, "0")
        if discount_percent <= 0:
            return gross
        discount_factor = (Decimal("100") - discount_percent) / Decimal("100")
        return quantize_money(gross * discount_factor)

    def confirm_sale(self, cart_items, customer_name="", customer_phone=""):
        """
        تأكيد عملية بيع كاملة: خصم الكميات من المخزون، تسجيل الفاتورة وبنودها
        مع بيانات العميل (اختيارية). تُرجع رقم الفاتورة المُنشأ وإجماليها.
        cart_items: قائمة من dict تحتوي على product_id, quantity, unit_price،
        واختيارياً discount_percent (نسبة خصم العميل على هذا المنتج تحديداً).
        """
        if not cart_items:
            raise ValueError("السلة فارغة، لا يمكن تأكيد عملية بيع بدون منتجات.")

        for item in cart_items:
            cur = self.conn.execute(
                "SELECT stock_pieces, name FROM products WHERE id = ?", (item["product_id"],)
            )
            row = cur.fetchone()
            if row is None:
                raise ValueError("أحد المنتجات في السلة لم يعد موجوداً.")
            if row["stock_pieces"] < item["quantity"]:
                raise ValueError(f"الكمية المتوفرة من '{row['name']}' غير كافية لإتمام البيع.")

        invoice_number = self.generate_invoice_number()
        total = sum(
            (
                self._line_total_after_discount(
                    item["unit_price"], item["quantity"], item.get("discount_percent", 0)
                )
                for item in cart_items
            ),
            Decimal("0.00"),
        )
        ts = now_str()
        cur = self.conn.execute(
            """
            INSERT INTO sales (invoice_number, sale_date, total, customer_name, customer_phone, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                invoice_number, today_str(), str(total),
                (customer_name or "").strip(), (customer_phone or "").strip(), ts,
            ),
        )
        sale_id = cur.lastrowid

        for item in cart_items:
            discount_percent = to_decimal(item.get("discount_percent", 0), "0")
            line_total = self._line_total_after_discount(
                item["unit_price"], item["quantity"], discount_percent
            )
            self.conn.execute(
                """
                INSERT INTO sale_items
                    (sale_id, product_id, product_name, category_name, quantity, unit_price,
                     discount_percent, total)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sale_id, item["product_id"], item.get("product_name", ""),
                    item.get("category_name", ""), item["quantity"],
                    str(quantize_money(item["unit_price"])), str(quantize_money(discount_percent)),
                    str(line_total),
                ),
            )
            self.conn.execute(
                "UPDATE products SET stock_pieces = stock_pieces - ?, updated_at = ? WHERE id = ?",
                (item["quantity"], ts, item["product_id"]),
            )

        self.conn.commit()
        return invoice_number, total

    def get_sale_with_items(self, invoice_number):
        cur = self.conn.execute("SELECT * FROM sales WHERE invoice_number = ?", (invoice_number,))
        sale = cur.fetchone()
        if not sale:
            return None, []
        cur = self.conn.execute("SELECT * FROM sale_items WHERE sale_id = ?", (sale["id"],))
        return sale, cur.fetchall()

    def update_sale(self, invoice_number, customer_name=None, customer_phone=None, sale_date=None):
        """
        تعديل بيانات فاتورة مخزنة (اسم العميل، تليفونه، أو تاريخ البيع) فقط،
        دون المساس ببنود الفاتورة أو أرصدة المخزون المرتبطة بها.
        """
        fields, values = [], []
        if customer_name is not None:
            fields.append("customer_name = ?")
            values.append(customer_name.strip())
        if customer_phone is not None:
            fields.append("customer_phone = ?")
            values.append(customer_phone.strip())
        if sale_date is not None:
            fields.append("sale_date = ?")
            values.append(sale_date.strip())

        if not fields:
            return

        values.append(invoice_number)
        self.conn.execute(
            f"UPDATE sales SET {', '.join(fields)} WHERE invoice_number = ?", values
        )
        self.conn.commit()

    def get_sales_history(self, search_text=None, limit=300):
        """
        قائمة الفواتير السابقة مرتبة من الأحدث للأقدم، مع إمكانية البحث
        برقم الفاتورة أو اسم العميل أو رقم تليفونه. تُستخدم في شاشة سجل الفواتير.
        """
        base_query = "SELECT * FROM sales"
        conditions = []
        params = []

        search_text = (search_text or "").strip()
        if search_text:
            like = f"%{search_text}%"
            conditions.append(
                "(invoice_number LIKE ? OR customer_name LIKE ? OR customer_phone LIKE ?)"
            )
            params.extend([like, like, like])

        if conditions:
            base_query += " WHERE " + " AND ".join(conditions)
        base_query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)

        cur = self.conn.execute(base_query, params)
        return cur.fetchall()

    # ------------------------------------------------------------------
    # لوحة المعلومات (Dashboard Aggregates)
    # ------------------------------------------------------------------
    def get_inventory_value_summary(self):
        """
        إجمالي سعر شراء المخزون الحالي، إجمالي سعر بيعه المتوقع، وصافي الربح المتوقع.
        """
        cur = self.conn.execute(
            "SELECT stock_pieces, piece_purchase_price, piece_sale_price FROM products"
        )
        total_purchase = Decimal("0.00")
        total_sale = Decimal("0.00")
        for row in cur.fetchall():
            stock = safe_int(row["stock_pieces"])
            total_purchase += multiply_money(row["piece_purchase_price"], stock)
            total_sale += multiply_money(row["piece_sale_price"], stock)
        expected_profit = quantize_money(total_sale - total_purchase)
        return {
            "total_purchase_value": quantize_money(total_purchase),
            "total_sale_value": quantize_money(total_sale),
            "expected_profit": expected_profit,
        }

    def _sum_profit_between(self, start_date, end_date):
        """
        حساب الربح الفعلي المحقق من المبيعات بين تاريخين، عبر مقارنة سعر
        البيع الفعلي وقت البيع بسعر الشراء الحالي للقطعة المسجل بالمنتج.
        """
        cur = self.conn.execute(
            """
            SELECT si.product_id, si.quantity, si.unit_price, si.total, s.sale_date
            FROM sale_items si
            JOIN sales s ON s.id = si.sale_id
            WHERE s.sale_date BETWEEN ? AND ?
            """,
            (start_date, end_date),
        )
        profit = Decimal("0.00")
        revenue = Decimal("0.00")
        for row in cur.fetchall():
            # نستخدم إجمالي البند الفعلي المخزّن (يشمل خصم العميل إن وُجد)
            # بدلاً من إعادة حسابه من سعر القطعة الأصلي × الكمية.
            line_revenue = to_decimal(row["total"])
            revenue += line_revenue
            purchase_price = Decimal("0.00")
            if row["product_id"] is not None:
                p = self.conn.execute(
                    "SELECT piece_purchase_price FROM products WHERE id = ?",
                    (row["product_id"],),
                ).fetchone()
                if p:
                    purchase_price = to_decimal(p["piece_purchase_price"])
            cost = multiply_money(purchase_price, row["quantity"])
            profit += (line_revenue - cost)
        return quantize_money(revenue), quantize_money(profit)

    def get_profit_breakdown(self):
        """الأرباح اليومية والأسبوعية والشهرية المستخلصة من المبيعات الفعلية."""
        today = datetime.date.today()
        week_start = today - datetime.timedelta(days=today.weekday())
        month_start = today.replace(day=1)

        _, daily_profit = self._sum_profit_between(today.isoformat(), today.isoformat())
        _, weekly_profit = self._sum_profit_between(week_start.isoformat(), today.isoformat())
        _, monthly_profit = self._sum_profit_between(month_start.isoformat(), today.isoformat())

        return {
            "daily": daily_profit,
            "weekly": weekly_profit,
            "monthly": monthly_profit,
        }

    def get_today_sales_total(self):
        """إجمالي قيمة كل ما تم بيعه فعلياً اليوم (إجمالي الفواتير بعد الخصومات)."""
        cur = self.conn.execute(
            "SELECT total FROM sales WHERE sale_date = ?", (today_str(),)
        )
        total = sum((to_decimal(row["total"]) for row in cur.fetchall()), Decimal("0.00"))
        return quantize_money(total)

    def get_daily_profit_series(self, days=7):
        """سلسلة زمنية بأرباح آخر عدد أيام محدد، لرسم المخطط البياني في اللوحة."""
        today = datetime.date.today()
        series = []
        for i in range(days - 1, -1, -1):
            d = today - datetime.timedelta(days=i)
            _, profit = self._sum_profit_between(d.isoformat(), d.isoformat())
            series.append((d.strftime("%m-%d"), float(profit)))
        return series

    # ------------------------------------------------------------------
    # نواقص المشتريات (Procurement Analytics)
    # ------------------------------------------------------------------
    def get_procurement_needs(self):
        """
        قائمة المنتجات التي بحاجة لإعادة شراء للوصول للحد الأقصى، مع حساب
        الكمية المطلوبة بالدستة والقطع والتكلفة المتوقعة الإجمالية.
        """
        rows = self.get_low_stock_products()
        results = []
        for row in rows:
            needed_pieces = max(safe_int(row["max_threshold"]) - safe_int(row["stock_pieces"]), 0)
            dozens, rest = pieces_to_dozens_and_rest(needed_pieces, row["pieces_per_dozen"])
            expected_cost = multiply_money(row["piece_purchase_price"], needed_pieces)
            results.append({
                "id": row["id"],
                "code": row["code"],
                "category_name": row["category_name"],
                "name": row["name"],
                "supplier_name": row["supplier_name"] or "غير محدد",
                "needed_pieces": needed_pieces,
                "needed_dozens": dozens,
                "needed_rest_pieces": rest,
                "piece_purchase_price": to_decimal(row["piece_purchase_price"]),
                "expected_cost": expected_cost,
            })
        return results

    # ------------------------------------------------------------------
    # المصاريف (Expenses)
    # ------------------------------------------------------------------
    EXPENSE_CATEGORIES = ["كهرباء", "إيجار", "مياه", "صيانة", "رواتب", "إداريات أخرى"]

    def add_expense(self, expense_date, category, description, amount):
        amount = quantize_money(amount)
        self.conn.execute(
            """
            INSERT INTO expenses (expense_date, category, description, amount, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                (expense_date or today_str()).strip(), (category or "إداريات أخرى").strip(),
                (description or "").strip(), str(amount), now_str(),
            ),
        )
        self.conn.commit()

    def update_expense(self, expense_id, expense_date=None, category=None,
                        description=None, amount=None):
        fields, values = [], []
        if expense_date is not None:
            fields.append("expense_date = ?")
            values.append(expense_date.strip())
        if category is not None:
            fields.append("category = ?")
            values.append(category.strip())
        if description is not None:
            fields.append("description = ?")
            values.append(description.strip())
        if amount is not None:
            fields.append("amount = ?")
            values.append(str(quantize_money(amount)))
        if not fields:
            return
        values.append(expense_id)
        self.conn.execute(f"UPDATE expenses SET {', '.join(fields)} WHERE id = ?", values)
        self.conn.commit()

    def delete_expense(self, expense_id):
        self.conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
        self.conn.commit()

    def get_expenses(self, category=None, search_text=None, limit=1000):
        """قائمة المصاريف المسجلة، الأحدث أولاً، مع إمكانية الفلترة حسب الفئة أو نص بحث حر."""
        base_query = "SELECT * FROM expenses"
        conditions = []
        params = []

        if category:
            conditions.append("category = ?")
            params.append(category)

        search_text = (search_text or "").strip()
        if search_text:
            like = f"%{search_text}%"
            conditions.append("(description LIKE ? OR category LIKE ?)")
            params.extend([like, like])

        if conditions:
            base_query += " WHERE " + " AND ".join(conditions)
        base_query += " ORDER BY expense_date DESC, id DESC LIMIT ?"
        params.append(limit)

        cur = self.conn.execute(base_query, params)
        return cur.fetchall()

    def get_total_expenses(self, category=None):
        """إجمالي المصاريف المسجلة (يمكن تحديد فئة واحدة فقط، أو الإجمالي الكلي)."""
        if category:
            cur = self.conn.execute(
                "SELECT amount FROM expenses WHERE category = ?", (category,)
            )
        else:
            cur = self.conn.execute("SELECT amount FROM expenses")
        total = sum((to_decimal(row["amount"]) for row in cur.fetchall()), Decimal("0.00"))
        return quantize_money(total)

    def get_all_time_actual_profit(self):
        """إجمالي الربح الفعلي المحقق من كل عمليات البيع منذ بداية العمل بالبرنامج."""
        _, profit = self._sum_profit_between("0000-01-01", "9999-12-31")
        return profit

    def get_net_profit_summary(self):
        """
        صافي المبلغ المتبقي للمكتبة بعد خصم كل المصاريف (كهرباء، إيجار، إداريات...)
        من إجمالي الأرباح الفعلية المحققة من المبيعات، لحصر العملية الربحية الكاملة.
        """
        total_profit = self.get_all_time_actual_profit()
        total_expenses = self.get_total_expenses()
        net_profit = quantize_money(total_profit - total_expenses)
        return {
            "total_profit": total_profit,
            "total_expenses": total_expenses,
            "net_profit": net_profit,
        }

    # ------------------------------------------------------------------
    # الإعدادات (Settings)
    # ------------------------------------------------------------------
    def get_setting(self, key, default=""):
        cur = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,))
        row = cur.fetchone()
        return row["value"] if row else default

    def set_setting(self, key, value):
        self.conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self.conn.commit()

    def get_all_settings(self):
        cur = self.conn.execute("SELECT key, value FROM settings")
        return {row["key"]: row["value"] for row in cur.fetchall()}

    def get_colors(self):
        raw = self.get_setting("colors_json", "")
        if raw:
            try:
                return json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                pass
        from config import DEFAULT_COLORS
        return dict(DEFAULT_COLORS)

    def save_colors(self, colors_dict):
        self.set_setting("colors_json", json.dumps(colors_dict, ensure_ascii=False))

    def close(self):
        self.conn.close()

    # ----------------------------------------------------------------
    # استيراد لمرة واحدة من قاعدة بيانات قديمة (الحاسوب) إلى الخادم
    # ----------------------------------------------------------------
    IMPORTABLE_TABLES = [
        "categories", "suppliers", "products", "sales", "sale_items", "expenses",
    ]

    def admin_import_dump(self, dump: dict, wipe_existing: bool = True) -> dict:
        """
        يستقبل نسخة من جداول قاعدة بيانات قديمة (dict: table -> list[dict])
        ويحقنها فى قاعدة بيانات الخادم الحالية، مع الحفاظ على نفس الأرقام
        التعريفية (IDs) حتى تبقى الروابط بين الفواتير والمنتجات صحيحة.

        wipe_existing=True: يمسح الجداول المستوردة أولاً (نظافة كاملة) قبل
        إدخال البيانات القديمة، لتفادي أي تعارض مع الأقسام الافتراضية.
        """
        cur = self.conn.cursor()
        cur.execute("PRAGMA foreign_keys = OFF")
        report = {}
        try:
            if wipe_existing:
                for table in reversed(self.IMPORTABLE_TABLES):
                    if table in dump:
                        cur.execute(f"DELETE FROM {table}")
                        cur.execute("DELETE FROM sqlite_sequence WHERE name = ?", (table,))

            for table in self.IMPORTABLE_TABLES:
                rows = dump.get(table)
                if not rows:
                    report[table] = 0
                    continue
                columns = list(rows[0].keys())
                placeholders = ", ".join("?" for _ in columns)
                col_list = ", ".join(columns)
                sql = f"INSERT OR REPLACE INTO {table} ({col_list}) VALUES ({placeholders})"
                cur.executemany(sql, [tuple(r[c] for c in columns) for r in rows])
                report[table] = len(rows)

            self.conn.commit()
        except Exception:
            self.conn.rollback()
            cur.execute("PRAGMA foreign_keys = ON")
            raise
        cur.execute("PRAGMA foreign_keys = ON")
        return report
