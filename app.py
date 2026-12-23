import os
import sqlite3
import json
import urllib.request
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, jsonify, session, redirect, url_for, g

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# Vercel serverless fayl tizimi faqat /tmp ga yozishga ruxsat beradi (va u vaqtinchalik).
# Lokal ishlatishda loyiha papkasidagi milliy_food.db ishlatiladi.
_DEFAULT_DB = os.path.join(BASE_DIR, "milliy_food.db")
if os.environ.get("VERCEL"):
    DB_PATH = os.environ.get("DB_PATH", "/tmp/milliy_food.db")
    # Birinchi ishga tushishda demo ma'lumotlar ko'rinsin uchun lokal DB dan nusxa olamiz
    if not os.path.exists(DB_PATH) and os.path.exists(_DEFAULT_DB):
        import shutil
        try:
            shutil.copyfile(_DEFAULT_DB, DB_PATH)
        except Exception:
            pass
else:
    DB_PATH = os.environ.get("DB_PATH", _DEFAULT_DB)
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "milliy2026")

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "milliy-food-secret-change-me")


def get_db():
    if "db" not in g:
        ensure_db()
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True) if os.path.dirname(DB_PATH) else None
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_err):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _ensure_column(db, table, column, col_def):
    cols = [r[1] for r in db.execute(f"PRAGMA table_info({table})").fetchall()]
    if column not in cols:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS menu_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            price INTEGER NOT NULL,
            category TEXT NOT NULL,
            image_url TEXT DEFAULT '',
            available INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            order_type TEXT NOT NULL,
            address TEXT DEFAULT '',
            location_lat REAL,
            location_lng REAL,
            payment_method TEXT NOT NULL,
            payment_status TEXT DEFAULT 'unpaid',
            status TEXT DEFAULT 'new',
            subtotal INTEGER NOT NULL DEFAULT 0,
            delivery_fee INTEGER NOT NULL DEFAULT 0,
            discount INTEGER NOT NULL DEFAULT 0,
            total INTEGER NOT NULL,
            promo_code TEXT DEFAULT '',
            note TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            item_name TEXT NOT NULL,
            price INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            FOREIGN KEY(order_id) REFERENCES orders(id)
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS promo_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE NOT NULL,
            discount_type TEXT NOT NULL, -- percent | fixed
            value INTEGER NOT NULL,
            min_order INTEGER DEFAULT 0,
            active INTEGER DEFAULT 1,
            usage_limit INTEGER DEFAULT 0,
            used_count INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    # lightweight migrations for existing DB
    for col, ddl in [
        ("subtotal", "ALTER TABLE orders ADD COLUMN subtotal INTEGER NOT NULL DEFAULT 0"),
        ("delivery_fee", "ALTER TABLE orders ADD COLUMN delivery_fee INTEGER NOT NULL DEFAULT 0"),
        ("discount", "ALTER TABLE orders ADD COLUMN discount INTEGER NOT NULL DEFAULT 0"),
        ("promo_code", "ALTER TABLE orders ADD COLUMN promo_code TEXT DEFAULT ''"),
    ]:
        try:
            db.execute(f"SELECT {col} FROM orders LIMIT 1")
        except Exception:
            try:
                db.execute(ddl)
            except Exception:
                pass
    _ensure_column(db, "orders", "location_lat", "REAL")
    _ensure_column(db, "orders", "location_lng", "REAL")

    defaults = {
        "restaurant_name": "Milliy Food",
        "restaurant_phone": "+998 90 000 00 00",
        "restaurant_address": "Farg'ona",
        "delivery_fee": "10000",
        "free_delivery_min": "150000",
        "min_order": "30000",
        "open_time": "10:00",
        "close_time": "23:00",
        "telegram_bot_token": "",
        "telegram_chat_id": "",
        "currency": "so'm",
        "hero_title": "Mazali taomlar bir bosishda",
        "hero_subtitle": "Milliy Food — Farg'onadagi sevimli taomlaringiz. Pitsa va boshqa mazali taomlarni onlayn buyurtma qiling, yetkazib beramiz yoki olib ketishingiz mumkin.",
    }
    for k, v in defaults.items():
        db.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))

    count = db.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0]
    if count == 0:
        base = [
            # Pizza (25)
            ("Milliy Pizza", "Maxsus sous, pishloq, mol go'shti, pomidor, bulg'or qalampiri", 55000, "Pizza", "https://images.unsplash.com/photo-1565299624946-b28f40a0ae38?w=800&q=80&auto=format&fit=crop"),
            ("Pepperoni Pizza", "Pepperoni, mozzarella pishloq, tomato sous", 60000, "Pizza", "https://images.unsplash.com/photo-1628840042765-356cda07504e?w=800&q=80&auto=format&fit=crop"),
            ("Tovuq Pizza", "Tovuq filesi, pishloq, qo'ziqorin, sous", 58000, "Pizza", "https://images.unsplash.com/photo-1593560708920-61dd98c46a4e?w=800&q=80&auto=format&fit=crop"),
            ("Aralash Pizza", "Go'sht, kolbasa, pishloq, sabzavotlar, maxsus sous", 65000, "Pizza", "https://images.unsplash.com/photo-1513104890138-7c749659a591?w=800&q=80&auto=format&fit=crop"),
            ("Margarita Pizza", "Klassik pomidor sousi, mozzarella, rayhon", 45000, "Pizza", "https://images.unsplash.com/photo-1574071318508-1cdbab80d002?w=800&q=80&auto=format&fit=crop"),
            ("4 Pishloq Pizza", "Mozzarella, cheddar, parmezan, ko'k pishloq", 68000, "Pizza", "https://images.unsplash.com/photo-1513104890138-7c749659a591?w=800&q=80&auto=format&fit=crop"),
            ("Go'shtli Pizza", "Mol go'shti, piyoz, pishloq, maxsus sous", 70000, "Pizza", "https://images.unsplash.com/photo-1565299624946-b28f40a0ae38?w=800&q=80&auto=format&fit=crop"),
            ("Qo'ziqorinli Pizza", "Qo'ziqorin, pishloq, qaymoqli sous", 56000, "Pizza", "https://images.unsplash.com/photo-1593560708920-61dd98c46a4e?w=800&q=80&auto=format&fit=crop"),
            ("Vegetarian Pizza", "Sabzavotlar, zaytun, pishloq, pomidor", 50000, "Pizza", "https://images.unsplash.com/photo-1574071318508-1cdbab80d002?w=800&q=80&auto=format&fit=crop"),
            ("Qazi Pizza", "Qazi, pishloq, piyoz, maxsus sous", 75000, "Pizza", "https://images.unsplash.com/photo-1565299624946-b28f40a0ae38?w=800&q=80&auto=format&fit=crop"),
            # Burger (25)
            ("Klassik Burger", "Mol go'shti kotleti, pishloq, salat, sous", 35000, "Burger", "https://images.unsplash.com/photo-1568901346375-23c9450c58cd?w=800&q=80&auto=format&fit=crop"),
            ("Chizburger", "Kotlet, ikki qavat pishloq, sous", 38000, "Burger", "https://images.unsplash.com/photo-1550547660-d9450f859349?w=800&q=80&auto=format&fit=crop"),
            ("Double Burger", "Ikki kotlet, pishloq, salat, maxsus sous", 48000, "Burger", "https://images.unsplash.com/photo-1553979459-d2229ba7433b?w=800&q=80&auto=format&fit=crop"),
            ("Tovuq Burger", "Tovuq kotleti, salat, pomidor, sous", 33000, "Burger", "https://images.unsplash.com/photo-1606755962773-d324e0a13086?w=800&q=80&auto=format&fit=crop"),
            ("Spicy Burger", "Achchiq sousli kotlet, pishloq, jalapeno", 39000, "Burger", "https://images.unsplash.com/photo-1568901346375-23c9450c58cd?w=800&q=80&auto=format&fit=crop"),
            ("BBQ Burger", "BBQ sousli kotlet, piyoz, pishloq", 42000, "Burger", "https://images.unsplash.com/photo-1550547660-d9450f859349?w=800&q=80&auto=format&fit=crop"),
            ("Mini Burger", "Kichik kotlet, pishloq, sous", 25000, "Burger", "https://images.unsplash.com/photo-1553979459-d2229ba7433b?w=800&q=80&auto=format&fit=crop"),
            ("Egg Burger", "Kotlet, tuxum, pishloq, salat", 40000, "Burger", "https://images.unsplash.com/photo-1606755962773-d324e0a13086?w=800&q=80&auto=format&fit=crop"),
            ("Cheese Double", "Ikki kotlet, ikki pishloq, sous", 52000, "Burger", "https://images.unsplash.com/photo-1550547660-d9450f859349?w=800&q=80&auto=format&fit=crop"),
            ("Mushroom Burger", "Kotlet, qo'ziqorin, pishloq, sous", 41000, "Burger", "https://images.unsplash.com/photo-1568901346375-23c9450c58cd?w=800&q=80&auto=format&fit=crop"),
            # Lavash / Fast Food (30)
            ("Lavash", "Mol go'shti, sabzavotlar, sous, xamir", 32000, "Fast Food", "https://images.unsplash.com/photo-1529006557810-274b9b2fc783?w=800&q=80&auto=format&fit=crop"),
            ("Lavash Pishloqli", "Mol go'shti, pishloq, sabzavotlar, sous", 36000, "Fast Food", "https://images.unsplash.com/photo-1529006557810-274b9b2fc783?w=800&q=80&auto=format&fit=crop"),
            ("Tovuq Lavash", "Tovuq go'shti, sabzavotlar, sous", 30000, "Fast Food", "https://images.unsplash.com/photo-1529006557810-274b9b2fc783?w=800&q=80&auto=format&fit=crop"),
            ("Donar", "Donar go'shti, salat, sous, non", 30000, "Fast Food", "https://images.unsplash.com/photo-1529006557810-274b9b2fc783?w=800&q=80&auto=format&fit=crop"),
            ("Donar Pishloqli", "Donar, pishloq, sabzavotlar, sous", 34000, "Fast Food", "https://images.unsplash.com/photo-1529006557810-274b9b2fc783?w=800&q=80&auto=format&fit=crop"),
            ("Xaggi", "Go'sht, kartoshka, sous, maxsus non", 38000, "Fast Food", "https://images.unsplash.com/photo-1603360946369-dc9bb6258143?w=800&q=80&auto=format&fit=crop"),
            ("Hot-dog", "Sosiska, sous, xamir, piyoz", 18000, "Fast Food", "https://images.unsplash.com/photo-1612392062631-94dd858cba88?w=800&q=80&auto=format&fit=crop"),
            ("Double Hot-dog", "2 ta sosiska, sous, pishloq", 25000, "Fast Food", "https://images.unsplash.com/photo-1612392062631-94dd858cba88?w=800&q=80&auto=format&fit=crop"),
            ("Shaurma", "Tovuq go'shti, sabzavotlar, sous", 28000, "Fast Food", "https://images.unsplash.com/photo-1529006557810-274b9b2fc783?w=800&q=80&auto=format&fit=crop"),
            ("Kartoshka Fri", "Qarsildoq kartoshka fri, ketchup bilan", 18000, "Fast Food", "https://images.unsplash.com/photo-1573080496219-bb080dd4f877?w=800&q=80&auto=format&fit=crop"),
            ("Naggets", "Tovuq naggets, sous bilan", 22000, "Fast Food", "https://images.unsplash.com/photo-1562967914-608f82629710?w=800&q=80&auto=format&fit=crop"),
            ("Klab Sendvich", "Tovuq, salat, pomidor, sous, non", 32000, "Fast Food", "https://images.unsplash.com/photo-1528735602780-2552fd46c7af?w=800&q=80&auto=format&fit=crop"),
            # Milliy taomlar (25)
            ("Osh (1 porsiya)", "An'anaviy o'zbek palovi, go'sht va sabzi bilan", 35000, "Milliy taomlar", "https://images.unsplash.com/photo-1603133872878-684f208fb84b?w=800&q=80&auto=format&fit=crop"),
            ("Osh (0.7 porsiya)", "Kichik porsiya palov", 28000, "Milliy taomlar", "https://images.unsplash.com/photo-1603133872878-684f208fb84b?w=800&q=80&auto=format&fit=crop"),
            ("Lag'mon", "Qo'l lag'mon, go'sht va sabzavotlar bilan", 32000, "Milliy taomlar", "https://images.unsplash.com/photo-1585032226651-759b368d7246?w=800&q=80&auto=format&fit=crop"),
            ("Manti (5 dona)", "Bug'da pishgan manti, go'shtli", 30000, "Milliy taomlar", "https://images.unsplash.com/photo-1496116218417-1a781b1c416c?w=800&q=80&auto=format&fit=crop"),
            ("Somsa", "Tandir somsa, go'shtli", 10000, "Milliy taomlar", "https://images.unsplash.com/photo-1601050690597-df0568f70950?w=800&q=80&auto=format&fit=crop"),
            ("Shashlik (mol)", "Mol go'shtidan shashlik", 45000, "Milliy taomlar", "https://images.unsplash.com/photo-1555939594-58d7cb561ad1?w=800&q=80&auto=format&fit=crop"),
            ("Shashlik (tovuq)", "Tovuq go'shtidan shashlik", 35000, "Milliy taomlar", "https://images.unsplash.com/photo-1555939594-58d7cb561ad1?w=800&q=80&auto=format&fit=crop"),
            ("Norin", "An'anaviy norin, ot go'shti bilan", 30000, "Milliy taomlar", "https://images.unsplash.com/photo-1512058564366-18510be2db19?w=800&q=80&auto=format&fit=crop"),
            ("Chuchvara", "Go'shtli chuchvara, sho'rva", 28000, "Milliy taomlar", "https://images.unsplash.com/photo-1547592166-23ac45744acd?w=800&q=80&auto=format&fit=crop"),
            ("Mastava", "Guruchli mastava sho'rva", 25000, "Milliy taomlar", "https://images.unsplash.com/photo-1547592166-23ac45744acd?w=800&q=80&auto=format&fit=crop"),
            # Ichimliklar (20)
            ("Coca-Cola 1L", "Sovuq ichimlik", 12000, "Ichimlik", "https://images.unsplash.com/photo-1629203851122-3726ecdf080e?w=800&q=80&auto=format&fit=crop"),
            ("Coca-Cola 0.5L", "Sovuq ichimlik", 8000, "Ichimlik", "https://images.unsplash.com/photo-1629203851122-3726ecdf080e?w=800&q=80&auto=format&fit=crop"),
            ("Fanta 1L", "Sovuq gazli ichimlik", 12000, "Ichimlik", "https://images.unsplash.com/photo-1624517452488-04869289c4ca?w=800&q=80&auto=format&fit=crop"),
            ("Sprite 1L", "Sovuq gazli ichimlik", 12000, "Ichimlik", "https://images.unsplash.com/photo-1625772299848-391b6a87d7b3?w=800&q=80&auto=format&fit=crop"),
            ("Choy (qora)", "Issiq qora choy", 5000, "Ichimlik", "https://images.unsplash.com/photo-1544787219-7f47ccb76574?w=800&q=80&auto=format&fit=crop"),
            ("Choy (ko'k)", "Issiq ko'k choy", 5000, "Ichimlik", "https://images.unsplash.com/photo-1544787219-7f47ccb76574?w=800&q=80&auto=format&fit=crop"),
            ("Limon choy", "Limonli issiq choy", 8000, "Ichimlik", "https://images.unsplash.com/photo-1556679343-c7306c1976bc?w=800&q=80&auto=format&fit=crop"),
            ("Mineral suv", "Gazli/gazsiz suv", 5000, "Ichimlik", "https://images.unsplash.com/photo-1564419320461-6870880221ad?w=800&q=80&auto=format&fit=crop"),
            ("Ayron", "Sovuq ayron", 8000, "Ichimlik", "https://images.unsplash.com/photo-1623065422902-30a2d299bbe4?w=800&q=80&auto=format&fit=crop"),
            ("Fresh apelsin", "Tabiiy apelsin sharbati", 18000, "Ichimlik", "https://images.unsplash.com/photo-1613478223719-2ab802602423?w=800&q=80&auto=format&fit=crop"),
            # Shirinlik (10)
            ("Medovik", "Asalli tort bo'lagi", 22000, "Shirinlik", "https://images.unsplash.com/photo-1565958011703-44f9829ba187?w=800&q=80&auto=format&fit=crop"),
            ("Cheesecake", "Klassik cheesecake", 25000, "Shirinlik", "https://images.unsplash.com/photo-1533134242443-d4fd215305ad?w=800&q=80&auto=format&fit=crop"),
            ("Tiramisu", "Italyan deserti", 28000, "Shirinlik", "https://images.unsplash.com/photo-1571877227200-a0d98ea607e9?w=800&q=80&auto=format&fit=crop"),
            ("Donut", "Shokoladli donut", 12000, "Shirinlik", "https://images.unsplash.com/photo-1551024601-bec78aea704b?w=800&q=80&auto=format&fit=crop"),
            ("Muzqaymoq", "Vanilli muzqaymoq", 15000, "Shirinlik", "https://images.unsplash.com/photo-1497034825429-c343d7c6a68f?w=800&q=80&auto=format&fit=crop"),
        ]
        # Expand to ~200 by adding size/variant options
        items = []
        sizes = [("Mini", -5000), ("Standart", 0), ("Katta", 7000), ("Oilaviy", 15000)]
        for name, desc, price, cat, img in base:
            items.append((name, desc, price, cat, img))
            if cat in ("Pizza", "Burger", "Fast Food", "Milliy taomlar"):
                for sname, delta in sizes:
                    if sname == "Standart":
                        continue
                    new_price = max(8000, price + delta)
                    items.append((f"{name} ({sname})", desc, new_price, cat, img))
            elif cat in ("Ichimlik", "Shirinlik"):
                items.append((f"{name} (katta)", desc, price + 4000, cat, img))
        # Ensure at least 200
        i = 1
        while len(items) < 200:
            n, d, p, c, im = base[i % len(base)]
            items.append((f"{n} #{i}", d, p + (i % 5) * 1000, c, im))
            i += 1
        items = items[:200]
        db.executemany(
            "INSERT INTO menu_items (name, description, price, category, image_url) VALUES (?, ?, ?, ?, ?)",
            items,
        )
    # seed promo
    promo_count = db.execute("SELECT COUNT(*) FROM promo_codes").fetchone()[0]
    if promo_count == 0:
        db.execute("INSERT INTO promo_codes (code, discount_type, value, min_order, active) VALUES ('MILLIY10', 'percent', 10, 50000, 1)")
    db.commit()
    db.close()


# Vercel serverless'da import paytida muammo bo'lsa ham, keyinroq qayta urinadi
_db_ready = False
try:
    init_db()
    _db_ready = True
except Exception:
    _db_ready = False


def ensure_db():
    global _db_ready
    if not _db_ready:
        init_db()
        _db_ready = True


def get_settings():
    db = get_db()
    rows = db.execute("SELECT key, value FROM settings").fetchall()
    return {r["key"]: r["value"] for r in rows}


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return jsonify({"error": "Unauthorized"}), 401
        return fn(*args, **kwargs)
    return wrapper


def send_telegram(text):
    s = get_settings()
    token = (s.get("telegram_bot_token") or "").strip()
    chat_id = (s.get("telegram_chat_id") or "").strip()
    if not token or not chat_id:
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            resp.read()
        return True
    except Exception:
        return False


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/about")
def about_page():
    return render_template("about.html")


@app.route("/contact")
def contact_page():
    return render_template("contact.html")


@app.route("/order/<int:order_id>")
def order_page(order_id):
    return render_template("order.html", order_id=order_id)


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    error = None
    if request.method == "POST":
        password = request.form.get("password", "")
        if password == ADMIN_PASSWORD:
            session["admin"] = True
            return redirect(url_for("admin_panel"))
        error = "Parol noto'g'ri"
    return render_template("admin_login.html", error=error)


@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return redirect(url_for("admin_login"))


@app.route("/admin")
def admin_panel():
    if not session.get("admin"):
        return redirect(url_for("admin_login"))
    return render_template("admin.html")


# --- Public API ---
@app.route("/api/health")
def health():
    try:
        db = get_db()
        db.execute("SELECT 1").fetchone()
        menu_count = db.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0]
        return jsonify({"ok": True, "db": DB_PATH, "menu_count": menu_count})
    except Exception as e:
        import traceback
        return jsonify({"ok": False, "error": str(e), "trace": traceback.format_exc(), "db": DB_PATH}), 500


@app.errorhandler(500)
def on_500(e):
    import traceback
    return jsonify({"error": "internal_error", "detail": str(e), "trace": traceback.format_exc()}), 500


@app.route("/api/settings")
def api_settings():
    s = get_settings()
    public_keys = ["restaurant_name","restaurant_phone","restaurant_address","delivery_fee","free_delivery_min","min_order","open_time","close_time","hero_title","hero_subtitle"]
    return jsonify({k: s.get(k, "") for k in public_keys})


@app.route("/api/menu")
def api_menu():
    db = get_db()
    rows = db.execute(
        "SELECT * FROM menu_items WHERE available = 1 ORDER BY category, id DESC"
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/promo/validate", methods=["POST"])
def validate_promo():
    data = request.get_json(force=True)
    code = (data.get("code") or "").strip().upper()
    subtotal = int(data.get("subtotal") or 0)
    if not code:
        return jsonify({"valid": False, "error": "Kod kiriting"}), 400
    db = get_db()
    p = db.execute("SELECT * FROM promo_codes WHERE upper(code)=? AND active=1", (code,)).fetchone()
    if not p:
        return jsonify({"valid": False, "error": "Promo kod topilmadi"}), 404
    if p["usage_limit"] and p["used_count"] >= p["usage_limit"]:
        return jsonify({"valid": False, "error": "Promo kod limiti tugagan"}), 400
    if subtotal < (p["min_order"] or 0):
        return jsonify({"valid": False, "error": f"Minimal buyurtma: {p['min_order']} so'm"}), 400
    discount = int(subtotal * p["value"] / 100) if p["discount_type"] == "percent" else int(p["value"])
    discount = min(discount, subtotal)
    return jsonify({"valid": True, "code": p["code"], "discount": discount, "discount_type": p["discount_type"], "value": p["value"]})


@app.route("/api/orders", methods=["POST"])
def create_order():
    data = request.get_json(force=True)
    name = (data.get("customer_name") or "").strip()
    phone = (data.get("phone") or "").strip()
    order_type = data.get("order_type")
    address = (data.get("address") or "").strip()
    payment_method = data.get("payment_method")
    note = (data.get("note") or "").strip()
    promo_code = (data.get("promo_code") or "").strip().upper()
    items = data.get("items") or []

    # Geolocation (optional)
    location_lat = data.get("location_lat")
    location_lng = data.get("location_lng")
    try:
        location_lat = float(location_lat) if location_lat not in (None, "", False) else None
        location_lng = float(location_lng) if location_lng not in (None, "", False) else None
    except (TypeError, ValueError):
        location_lat, location_lng = None, None
    if location_lat is not None and not (-90 <= location_lat <= 90):
        location_lat = None
    if location_lng is not None and not (-180 <= location_lng <= 180):
        location_lng = None
    if (location_lat is None) != (location_lng is None):
        location_lat, location_lng = None, None

    if not name or not phone or order_type not in ("delivery", "pickup") or payment_method not in ("cash", "card_online"):
        return jsonify({"error": "Ma'lumotlar to'liq emas"}), 400
    if order_type == "delivery" and not address and location_lat is None:
        return jsonify({"error": "Yetkazib berish uchun manzil yoki lokatsiya kerak"}), 400
    if not items:
        return jsonify({"error": "Savat bo'sh"}), 400

    db = get_db()
    settings = get_settings()
    subtotal = 0
    order_items = []
    for it in items:
        item_id = it.get("id")
        qty = int(it.get("quantity") or 0)
        if qty <= 0:
            continue
        row = db.execute("SELECT name, price, available FROM menu_items WHERE id = ?", (item_id,)).fetchone()
        if not row or not row["available"]:
            return jsonify({"error": "Ba'zi mahsulotlar mavjud emas"}), 400
        subtotal += row["price"] * qty
        order_items.append((row["name"], row["price"], qty))

    if not order_items:
        return jsonify({"error": "Savat bo'sh"}), 400

    min_order = int(settings.get("min_order") or 0)
    if subtotal < min_order:
        return jsonify({"error": f"Minimal buyurtma summasi: {min_order} so'm"}), 400

    delivery_fee = 0
    if order_type == "delivery":
        delivery_fee = int(settings.get("delivery_fee") or 0)
        free_min = int(settings.get("free_delivery_min") or 0)
        if free_min and subtotal >= free_min:
            delivery_fee = 0

    discount = 0
    applied_promo = ""
    if promo_code:
        p = db.execute("SELECT * FROM promo_codes WHERE upper(code)=? AND active=1", (promo_code,)).fetchone()
        if p and (not p["usage_limit"] or p["used_count"] < p["usage_limit"]) and subtotal >= (p["min_order"] or 0):
            discount = int(subtotal * p["value"] / 100) if p["discount_type"] == "percent" else int(p["value"])
            discount = min(discount, subtotal)
            applied_promo = p["code"]
            db.execute("UPDATE promo_codes SET used_count = used_count + 1 WHERE id = ?", (p["id"],))

    total = max(0, subtotal + delivery_fee - discount)
    payment_status = "pending" if payment_method == "card_online" else "unpaid"
    cur = db.execute(
        """INSERT INTO orders (customer_name, phone, order_type, address, location_lat, location_lng, payment_method, payment_status, subtotal, delivery_fee, discount, total, promo_code, note)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (name, phone, order_type, address, location_lat, location_lng, payment_method, payment_status, subtotal, delivery_fee, discount, total, applied_promo, note),
    )
    order_id = cur.lastrowid
    for name_, price, qty in order_items:
        db.execute(
            "INSERT INTO order_items (order_id, item_name, price, quantity) VALUES (?, ?, ?, ?)",
            (order_id, name_, price, qty),
        )
    db.commit()

    maps_link = f"https://www.google.com/maps?q={location_lat},{location_lng}" if location_lat is not None and location_lng is not None else ""
    items_text = "\n".join([f"- {n} x{q} = {p*q} so'm" for n,p,q in order_items])
    msg = (
        f"🆕 Yangi buyurtma #{order_id}\n"
        f"👤 {name}\n📞 {phone}\n"
        f"{'🚚 Yetkazib berish' if order_type=='delivery' else '📦 Olib ketish'}\n"
        f"📍 {address if address else ('Olib ketish' if order_type=='pickup' else 'Lokatsiya yuborilgan')}\n"
        f"{('🗺 ' + maps_link + chr(10)) if maps_link else ''}"
        f"💳 {'Karta (online)' if payment_method=='card_online' else 'Naqd'}\n\n"
        f"{items_text}\n\n"
        f"Subtotal: {subtotal} so'm\n"
        f"Yetkazish: {delivery_fee} so'm\n"
        f"Chegirma: {discount} so'm\n"
        f"Jami: {total} so'm\n"
        f"Izoh: {note or '-'}"
    )
    try:
        send_telegram(msg)
    except Exception:
        pass

    return jsonify({"ok": True, "order_id": order_id, "total": total, "payment_status": payment_status, "subtotal": subtotal, "delivery_fee": delivery_fee, "discount": discount})


@app.route("/api/orders/<int:order_id>")
def get_order(order_id):
    db = get_db()
    order = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if not order:
        return jsonify({"error": "Topilmadi"}), 404
    items = db.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,)).fetchall()
    data = dict(order)
    data["items"] = [dict(i) for i in items]
    return jsonify(data)


@app.route("/api/orders/<int:order_id>/pay-demo", methods=["POST"])
def pay_demo(order_id):
    db = get_db()
    order = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if not order:
        return jsonify({"error": "Topilmadi"}), 404
    db.execute("UPDATE orders SET payment_status = 'paid' WHERE id = ?", (order_id,))
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/orders/history")
def order_history():
    phone = (request.args.get("phone") or "").strip()
    if len(phone) < 7:
        return jsonify([])
    db = get_db()
    rows = db.execute("SELECT id, status, total, created_at, order_type, payment_status FROM orders WHERE phone = ? ORDER BY id DESC LIMIT 10", (phone,)).fetchall()
    return jsonify([dict(r) for r in rows])


# --- Admin API ---
@app.route("/api/admin/stats")
@admin_required
def admin_stats():
    db = get_db()
    total_orders = db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    new_orders = db.execute("SELECT COUNT(*) FROM orders WHERE status='new'").fetchone()[0]
    active = db.execute("SELECT COUNT(*) FROM orders WHERE status IN ('accepted','preparing','on_the_way','ready')").fetchone()[0]
    today = datetime.utcnow().strftime('%Y-%m-%d')
    revenue_today = db.execute("SELECT COALESCE(SUM(total),0) FROM orders WHERE payment_status='paid' AND substr(created_at,1,10)=?", (today,)).fetchone()[0]
    revenue_total = db.execute("SELECT COALESCE(SUM(total),0) FROM orders WHERE payment_status='paid'").fetchone()[0]
    top_items = db.execute("""
        SELECT item_name, SUM(quantity) as qty, SUM(quantity*price) as revenue
        FROM order_items GROUP BY item_name ORDER BY qty DESC LIMIT 5
    """).fetchall()
    return jsonify({
        "total_orders": total_orders,
        "new_orders": new_orders,
        "active_orders": active,
        "revenue_today": revenue_today,
        "revenue_total": revenue_total,
        "top_items": [dict(r) for r in top_items]
    })


@app.route("/api/admin/orders")
@admin_required
def admin_orders():
    db = get_db()
    rows = db.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 200").fetchall()
    result = []
    for r in rows:
        o = dict(r)
        items = db.execute("SELECT * FROM order_items WHERE order_id = ?", (o["id"],)).fetchall()
        o["items"] = [dict(i) for i in items]
        result.append(o)
    return jsonify(result)


@app.route("/api/admin/orders/<int:order_id>/status", methods=["POST"])
@admin_required
def admin_update_status(order_id):
    data = request.get_json(force=True)
    status = data.get("status")
    allowed = {"new", "accepted", "preparing", "on_the_way", "ready", "completed", "cancelled"}
    if status not in allowed:
        return jsonify({"error": "Noto'g'ri status"}), 400
    db = get_db()
    db.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
    if status == "completed":
        db.execute("UPDATE orders SET payment_status = CASE WHEN payment_method='cash' THEN 'paid' ELSE payment_status END WHERE id = ?", (order_id,))
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/admin/menu", methods=["GET", "POST"])
@admin_required
def admin_menu():
    db = get_db()
    if request.method == "POST":
        data = request.get_json(force=True)
        name = (data.get("name") or "").strip()
        price = int(data.get("price") or 0)
        category = (data.get("category") or "Boshqa").strip()
        description = (data.get("description") or "").strip()
        image_url = (data.get("image_url") or "").strip()
        if not name or price <= 0:
            return jsonify({"error": "Nom va narx kerak"}), 400
        db.execute(
            "INSERT INTO menu_items (name, description, price, category, image_url, available) VALUES (?, ?, ?, ?, ?, 1)",
            (name, description, price, category, image_url),
        )
        db.commit()
        return jsonify({"ok": True})
    rows = db.execute("SELECT * FROM menu_items ORDER BY id DESC").fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/admin/menu/<int:item_id>", methods=["PUT", "DELETE"])
@admin_required
def admin_menu_item(item_id):
    db = get_db()
    if request.method == "DELETE":
        db.execute("DELETE FROM menu_items WHERE id = ?", (item_id,))
        db.commit()
        return jsonify({"ok": True})
    data = request.get_json(force=True)
    row = db.execute("SELECT * FROM menu_items WHERE id = ?", (item_id,)).fetchone()
    if not row:
        return jsonify({"error": "Topilmadi"}), 404
    name = (data.get("name") or row["name"]).strip()
    description = (data.get("description") if "description" in data else row["description"])
    price = int(data.get("price") or row["price"])
    category = (data.get("category") or row["category"]).strip()
    image_url = (data.get("image_url") if "image_url" in data else row["image_url"])
    available = int(data.get("available") if "available" in data else row["available"])
    db.execute(
        """UPDATE menu_items SET name=?, description=?, price=?, category=?, image_url=?, available=? WHERE id=?""",
        (name, description, price, category, image_url, available, item_id),
    )
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/admin/settings", methods=["GET", "POST"])
@admin_required
def admin_settings():
    db = get_db()
    if request.method == "POST":
        data = request.get_json(force=True)
        allowed = {"restaurant_name","restaurant_phone","restaurant_address","delivery_fee","free_delivery_min","min_order","open_time","close_time","telegram_bot_token","telegram_chat_id","hero_title","hero_subtitle"}
        for k, v in data.items():
            if k in allowed:
                db.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, str(v)))
        db.commit()
        return jsonify({"ok": True})
    rows = db.execute("SELECT key, value FROM settings").fetchall()
    return jsonify({r["key"]: r["value"] for r in rows})


@app.route("/api/admin/promos", methods=["GET", "POST"])
@admin_required
def admin_promos():
    db = get_db()
    if request.method == "POST":
        data = request.get_json(force=True)
        code = (data.get("code") or "").strip().upper()
        dtype = data.get("discount_type") or "percent"
        value = int(data.get("value") or 0)
        min_order = int(data.get("min_order") or 0)
        if not code or value <= 0 or dtype not in ("percent","fixed"):
            return jsonify({"error":"Noto'g'ri ma'lumot"}), 400
        db.execute("INSERT OR REPLACE INTO promo_codes (code, discount_type, value, min_order, active, used_count) VALUES (?,?,?,?,1,COALESCE((SELECT used_count FROM promo_codes WHERE code=?),0))", (code,dtype,value,min_order,code))
        db.commit()
        return jsonify({"ok": True})
    rows = db.execute("SELECT * FROM promo_codes ORDER BY id DESC").fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/admin/promos/<int:promo_id>/toggle", methods=["POST"])
@admin_required
def toggle_promo(promo_id):
    db = get_db()
    db.execute("UPDATE promo_codes SET active = CASE WHEN active=1 THEN 0 ELSE 1 END WHERE id=?", (promo_id,))
    db.commit()
    return jsonify({"ok": True})


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000, debug=True)
