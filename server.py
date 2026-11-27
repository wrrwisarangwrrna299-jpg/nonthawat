import base64
import hashlib
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import sys
import time
import traceback
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / ".env"
MAX_BODY_SIZE = 64 * 1024
SESSION_TTL_SECONDS = 8 * 60 * 60
LOGIN_WINDOW_SECONDS = 10 * 60
MAX_LOGIN_ATTEMPTS = 5
CATEGORIES = {"sandwich", "snack", "dessert"}
ORDER_STATUSES = {"pending", "processing", "completed", "cancelled"}
SESSIONS = {}
LOGIN_FAILURES = {}


def load_env_file():
    if not ENV_FILE.exists():
        return
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


load_env_file()
DB_PATH = Path(os.environ.get("DATABASE_PATH", ROOT / "data" / "bluebite.sqlite3"))
if not DB_PATH.is_absolute():
    DB_PATH = ROOT / DB_PATH
ADMIN_PASSWORD_HASH = os.environ.get("ADMIN_PASSWORD_HASH", "")
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "").lower() in {"1", "true", "yes"}
PUBLIC_ORIGIN = os.environ.get("PUBLIC_ORIGIN", "").rstrip("/")

SEED_PRODUCTS = (
    ("แซนด์วิชแฮมชีส", "ขนมปังนุ่ม ๆ พร้อมแฮมและชีสเยิ้ม ๆ", 59, "sandwich", "BEST SELLER", "https://images.unsplash.com/photo-1528735602780-2552fd46c7af?w=700"),
    ("แซนด์วิชทูน่า", "ทูน่าเนื้อแน่น ผสมซอสสูตรพิเศษ", 49, "sandwich", "POPULAR", "/assets/tuna-sandwich.png"),
    ("แซนด์วิชไข่", "ไข่นุ่มละมุน หอมเนยทุกคำ", 45, "sandwich", "FRESH", "https://images.unsplash.com/photo-1525351484163-7529414344d8?w=700"),
    ("ป๊อปคอร์นคาราเมล", "กรอบ หอม หวานกำลังดี", 39, "snack", "SWEET", "https://images.unsplash.com/photo-1578849278619-e73505e9610f?w=700"),
    ("เฟรนช์ฟรายส์", "ทอดร้อน ๆ กรอบนอกนุ่มใน", 45, "snack", "CRISPY", "https://images.unsplash.com/photo-1573080496219-bb080dd4f877?w=700"),
    ("มัฟฟินกล้วยหอม", "เนื้อนุ่ม หอมกล้วย อบสดใหม่", 45, "dessert", "HOMEMADE", "https://images.unsplash.com/photo-1607958996333-41aef7caefaa?w=700"),
)

STATIC_FILES = {
    "/": "index.html",
    "/index.html": "index.html",
    "/admin": "admin.html",
    "/admin/": "admin.html",
    "/admin.html": "admin.html",
    "/style.css": "style.css",
    "/script.js": "script.js",
    "/admin.css": "admin.css",
    "/admin.js": "admin.js",
    "/assets/tuna-sandwich.png": "assets/tuna-sandwich.png",
}


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def connect_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def database():
    connection = connect_db()
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database():
    with database() as db:
        products_table_exists = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'products'"
        ).fetchone() is not None
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                price INTEGER NOT NULL CHECK (price > 0),
                category TEXT NOT NULL,
                label TEXT NOT NULL,
                image TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS orders (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                customer_name TEXT NOT NULL,
                customer_phone TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                total INTEGER NOT NULL CHECK (total >= 0)
            );
            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
                product_id INTEGER NOT NULL,
                product_name TEXT NOT NULL,
                unit_price INTEGER NOT NULL,
                quantity INTEGER NOT NULL CHECK (quantity > 0)
            );
            """
        )
        if not products_table_exists:
            db.executemany(
                """
                INSERT INTO products (name, description, price, category, label, image)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                SEED_PRODUCTS,
            )


def verify_password(password):
    parts = ADMIN_PASSWORD_HASH.split("$")
    if len(parts) != 7 or parts[1] != "scrypt":
        return False
    try:
        n, r, p = (int(parts[index]) for index in (2, 3, 4))
        salt = base64.urlsafe_b64decode(parts[5] + "=" * (-len(parts[5]) % 4))
        expected = base64.urlsafe_b64decode(parts[6] + "=" * (-len(parts[6]) % 4))
    except (ValueError, TypeError):
        return False
    if (n, r, p) != (32768, 8, 1) or len(salt) != 16 or len(expected) != 32:
        return False
    actual = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=len(expected),
        maxmem=128 * 1024 * 1024,
    )
    return secrets.compare_digest(actual, expected)


def validate_product(payload):
    if not isinstance(payload, dict):
        raise ApiError(400, "ข้อมูลสินค้าไม่ถูกต้อง")
    name = payload.get("name")
    description = payload.get("description", "")
    category = payload.get("category")
    label = payload.get("label", "")
    image = payload.get("image")
    price = payload.get("price")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
        raise ApiError(400, "กรุณาระบุชื่อสินค้าไม่เกิน 100 ตัวอักษร")
    if not isinstance(description, str) or len(description.strip()) > 500:
        raise ApiError(400, "รายละเอียดสินค้ายาวเกินกำหนด")
    if isinstance(price, bool) or not isinstance(price, int) or not 1 <= price <= 1000000:
        raise ApiError(400, "ราคาต้องเป็นจำนวนเต็มตั้งแต่ 1 ถึง 1,000,000 บาท")
    if not isinstance(category, str) or category not in CATEGORIES:
        raise ApiError(400, "หมวดหมู่สินค้าไม่ถูกต้อง")
    if not isinstance(label, str) or len(label.strip()) > 30:
        raise ApiError(400, "ป้ายสินค้ายาวเกินกำหนด")
    if not isinstance(image, str) or len(image.strip()) > 2048 or not is_safe_image_url(image.strip()):
        raise ApiError(400, "URL รูปภาพต้องเป็น HTTPS หรือพาธภายในเว็บไซต์")
    return {
        "name": name.strip(),
        "description": description.strip(),
        "price": price,
        "category": category,
        "label": label.strip(),
        "image": image.strip(),
    }


def is_safe_image_url(value):
    if value.startswith("/") and not value.startswith("//"):
        return True
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return parsed.scheme == "https" and bool(parsed.netloc) and not parsed.username and not parsed.password


def create_order(payload):
    if not isinstance(payload, dict):
        raise ApiError(400, "ข้อมูลคำสั่งซื้อไม่ถูกต้อง")
    customer_name = payload.get("customerName")
    customer_phone = payload.get("customerPhone")
    note = payload.get("note", "")
    items = payload.get("items")
    if not isinstance(customer_name, str) or not 2 <= len(customer_name.strip()) <= 100:
        raise ApiError(400, "กรุณาระบุชื่อผู้สั่งซื้อ")
    if not isinstance(customer_phone, str) or not re.fullmatch(r"[0-9+()\-\s]{8,20}", customer_phone.strip()):
        raise ApiError(400, "กรุณาระบุเบอร์โทรศัพท์ให้ถูกต้อง")
    if not isinstance(note, str) or len(note.strip()) > 300:
        raise ApiError(400, "หมายเหตุยาวเกินกำหนด")
    if not isinstance(items, list) or not items or len(items) > 50:
        raise ApiError(400, "กรุณาเลือกสินค้าอย่างน้อย 1 รายการ")

    quantities = {}
    for item in items:
        if not isinstance(item, dict):
            raise ApiError(400, "รายการสินค้าไม่ถูกต้อง")
        product_id = item.get("id")
        quantity = item.get("quantity")
        if isinstance(product_id, bool) or not isinstance(product_id, int):
            raise ApiError(400, "รหัสสินค้าไม่ถูกต้อง")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or not 1 <= quantity <= 50:
            raise ApiError(400, "จำนวนสินค้าต้องอยู่ระหว่าง 1 ถึง 50 ชิ้น")
        quantities[product_id] = quantities.get(product_id, 0) + quantity
        if quantities[product_id] > 50:
            raise ApiError(400, "จำนวนสินค้าต่อรายการต้องไม่เกิน 50 ชิ้น")

    order_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with database() as db:
        product_ids = tuple(quantities)
        placeholders = ",".join("?" for _ in product_ids)
        rows = db.execute(
            f"SELECT id, name, price FROM products WHERE id IN ({placeholders})",
            product_ids,
        ).fetchall()
        products = {row["id"]: row for row in rows}
        if len(products) != len(quantities):
            raise ApiError(400, "มีสินค้าบางรายการที่ไม่พร้อมจำหน่ายแล้ว กรุณาตรวจสอบตะกร้า")
        total = sum(products[product_id]["price"] * quantity for product_id, quantity in quantities.items())
        db.execute(
            """
            INSERT INTO orders (id, created_at, customer_name, customer_phone, note, total)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (order_id, created_at, customer_name.strip(), customer_phone.strip(), note.strip(), total),
        )
        db.executemany(
            """
            INSERT INTO order_items (order_id, product_id, product_name, unit_price, quantity)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (order_id, product_id, products[product_id]["name"], products[product_id]["price"], quantity)
                for product_id, quantity in quantities.items()
            ],
        )
    return {"id": order_id, "orderNumber": order_id[:8].upper(), "total": total}


def session_cookie_header(session_id, max_age):
    cookie = f"bb_admin_session={session_id}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}"
    if COOKIE_SECURE:
        cookie += "; Secure"
    return cookie


class RequestHandler(BaseHTTPRequestHandler):
    server_version = "BlueBite"
    sys_version = ""

    def log_message(self, format_string, *args):
        print("%s - %s" % (self.address_string(), format_string % args))

    def send_json(self, status, payload, headers=None):
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        if headers:
            for name, value in headers:
                self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def handle_api_errors(self, operation):
        try:
            operation()
        except ApiError as error:
            self.send_json(error.status, {"error": error.message})
        except sqlite3.Error:
            traceback.print_exc()
            self.send_json(500, {"error": "เกิดข้อผิดพลาดในการจัดเก็บข้อมูล"})

    def read_json(self):
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise ApiError(415, "ต้องส่งข้อมูลในรูปแบบ JSON")
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ApiError(400, "ขนาดข้อมูลไม่ถูกต้อง") from error
        if size < 1 or size > MAX_BODY_SIZE:
            raise ApiError(413, "ข้อมูลมีขนาดไม่ถูกต้อง")
        try:
            return json.loads(self.rfile.read(size).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ApiError(400, "อ่านข้อมูล JSON ไม่ได้") from error

    def check_origin(self):
        origin = self.headers.get("Origin")
        if not origin:
            return
        if PUBLIC_ORIGIN:
            expected = PUBLIC_ORIGIN
        else:
            host = self.headers.get("Host", "")
            expected = f"http://{host}"
        if origin.rstrip("/") != expected:
            raise ApiError(403, "คำขอมาจากแหล่งที่ไม่อนุญาต")

    def current_session(self):
        try:
            cookies = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        cookie = cookies.get("bb_admin_session")
        if not cookie:
            return None
        session_id = cookie.value
        expiry = SESSIONS.get(session_id)
        if expiry is None:
            return None
        if expiry <= time.time():
            SESSIONS.pop(session_id, None)
            return None
        return session_id

    def require_admin(self):
        session_id = self.current_session()
        if not session_id:
            raise ApiError(401, "กรุณาเข้าสู่ระบบแอดมิน")
        return session_id

    def do_GET(self):
        self.handle_api_errors(self.route_get)

    def route_get(self):
        path = urlsplit(self.path).path
        if path in STATIC_FILES:
            file_path = ROOT / STATIC_FILES[path]
            try:
                body = file_path.read_bytes()
            except FileNotFoundError:
                self.send_error(404)
                return
            content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
            self.send_response(200)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8" if content_type.startswith("text/") or content_type in {"application/javascript", "application/json"} else content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self' https://images.unsplash.com; "
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com; "
                "font-src 'self' https://fonts.gstatic.com https://cdnjs.cloudflare.com; "
                "script-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/products":
            with database() as db:
                rows = db.execute(
                    "SELECT id, name, description, price, category, label, image FROM products ORDER BY id"
                ).fetchall()
            self.send_json(200, [dict(row) for row in rows])
            return
        if path == "/api/admin/session":
            self.send_json(200, {"authenticated": self.current_session() is not None})
            return
        if path.startswith("/api/admin/"):
            self.require_admin()
            result = get_admin_data(path)
            if result is None:
                self.send_json(404, {"error": "ไม่พบข้อมูลที่ร้องขอ"})
            else:
                self.send_json(200, result)
            return
        self.send_json(404, {"error": "ไม่พบข้อมูลที่ร้องขอ"})

    def do_POST(self):
        self.handle_api_errors(self.route_post)

    def route_post(self):
        path = urlsplit(self.path).path
        if path == "/api/admin/login":
            self.check_origin()
            payload = self.read_json()
            password = payload.get("password") if isinstance(payload, dict) else None
            if not isinstance(password, str):
                raise ApiError(400, "กรุณาระบุรหัสผ่าน")
            now = time.time()
            ip = self.client_address[0]
            attempts = [when for when in LOGIN_FAILURES.get(ip, []) if now - when < LOGIN_WINDOW_SECONDS]
            LOGIN_FAILURES[ip] = attempts
            if len(attempts) >= MAX_LOGIN_ATTEMPTS:
                raise ApiError(429, "ลองเข้าสู่ระบบหลายครั้งเกินไป กรุณารอสักครู่")
            if not verify_password(password):
                attempts.append(now)
                LOGIN_FAILURES[ip] = attempts
                raise ApiError(401, "รหัสผ่านไม่ถูกต้อง")
            LOGIN_FAILURES.pop(ip, None)
            session_id = secrets.token_urlsafe(32)
            SESSIONS[session_id] = now + SESSION_TTL_SECONDS
            self.send_json(
                200,
                {"authenticated": True},
                [("Set-Cookie", session_cookie_header(session_id, SESSION_TTL_SECONDS))],
            )
            return
        if path == "/api/admin/logout":
            self.check_origin()
            session_id = self.require_admin()
            SESSIONS.pop(session_id, None)
            self.send_json(
                200,
                {"authenticated": False},
                [("Set-Cookie", session_cookie_header("", 0))],
            )
            return
        if path == "/api/orders":
            self.check_origin()
            order = create_order(self.read_json())
            self.send_json(201, order)
            return
        if path == "/api/admin/products":
            self.check_origin()
            self.require_admin()
            product = validate_product(self.read_json())
            with database() as db:
                cursor = db.execute(
                    """
                    INSERT INTO products (name, description, price, category, label, image)
                    VALUES (:name, :description, :price, :category, :label, :image)
                    """,
                    product,
                )
                product_id = cursor.lastrowid
                row = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
            self.send_json(201, dict(row))
            return
        self.send_json(404, {"error": "ไม่พบข้อมูลที่ร้องขอ"})

    def do_PUT(self):
        self.handle_api_errors(self.route_put)

    def route_put(self):
        self.check_origin()
        self.require_admin()
        match = re.fullmatch(r"/api/admin/products/(\d+)", urlsplit(self.path).path)
        if not match:
            self.send_json(404, {"error": "ไม่พบข้อมูลที่ร้องขอ"})
            return
        product_id = int(match.group(1))
        product = validate_product(self.read_json())
        with database() as db:
            cursor = db.execute(
                """
                UPDATE products SET name = :name, description = :description, price = :price,
                    category = :category, label = :label, image = :image
                WHERE id = :id
                """,
                {**product, "id": product_id},
            )
            if cursor.rowcount == 0:
                raise ApiError(404, "ไม่พบสินค้านี้")
            row = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        self.send_json(200, dict(row))

    def do_PATCH(self):
        self.handle_api_errors(self.route_patch)

    def route_patch(self):
        self.check_origin()
        self.require_admin()
        match = re.fullmatch(r"/api/admin/orders/([0-9a-fA-F-]{36})", urlsplit(self.path).path)
        if not match:
            self.send_json(404, {"error": "ไม่พบข้อมูลที่ร้องขอ"})
            return
        payload = self.read_json()
        status = payload.get("status") if isinstance(payload, dict) else None
        if not isinstance(status, str) or status not in ORDER_STATUSES:
            raise ApiError(400, "สถานะคำสั่งซื้อไม่ถูกต้อง")
        with database() as db:
            cursor = db.execute("UPDATE orders SET status = ? WHERE id = ?", (status, match.group(1)))
            if cursor.rowcount == 0:
                raise ApiError(404, "ไม่พบคำสั่งซื้อนี้")
        self.send_json(200, {"id": match.group(1), "status": status})

    def do_DELETE(self):
        self.handle_api_errors(self.route_delete)

    def route_delete(self):
        self.check_origin()
        self.require_admin()
        match = re.fullmatch(r"/api/admin/products/(\d+)", urlsplit(self.path).path)
        if not match:
            self.send_json(404, {"error": "ไม่พบข้อมูลที่ร้องขอ"})
            return
        with database() as db:
            cursor = db.execute("DELETE FROM products WHERE id = ?", (int(match.group(1)),))
            if cursor.rowcount == 0:
                raise ApiError(404, "ไม่พบสินค้านี้")
        self.send_json(200, {"deleted": True})

    def do_OPTIONS(self):
        self.send_json(405, {"error": "ไม่รองรับคำขอนี้"})

    def do_HEAD(self):
        self.send_json(405, {"error": "ไม่รองรับคำขอนี้"})


def get_admin_data(path):
    if path == "/api/admin/dashboard":
        with database() as db:
            products = db.execute("SELECT COUNT(*) FROM products").fetchone()[0]
            total_orders = db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
            pending_orders = db.execute(
                "SELECT COUNT(*) FROM orders WHERE status = 'pending'"
            ).fetchone()[0]
            revenue = db.execute(
                "SELECT COALESCE(SUM(total), 0) FROM orders WHERE status != 'cancelled'"
            ).fetchone()[0]
            recent = db.execute(
                """
                SELECT id, created_at, customer_name, total, status
                FROM orders ORDER BY created_at DESC LIMIT 5
                """
            ).fetchall()
        return {
            "products": products,
            "totalOrders": total_orders,
            "pendingOrders": pending_orders,
            "revenue": revenue,
            "recentOrders": [dict(row) for row in recent],
        }
    if path == "/api/admin/products":
        with database() as db:
            rows = db.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
        return [dict(row) for row in rows]
    if path == "/api/admin/orders":
        with database() as db:
            orders = db.execute("SELECT * FROM orders ORDER BY created_at DESC").fetchall()
            result = []
            for order in orders:
                items = db.execute(
                    """
                    SELECT product_name AS name, unit_price AS price, quantity
                    FROM order_items WHERE order_id = ? ORDER BY id
                    """,
                    (order["id"],),
                ).fetchall()
                result.append({**dict(order), "items": [dict(item) for item in items]})
        return result
    return None


def run():
    if not ADMIN_PASSWORD_HASH:
        print("Admin password is not configured. Run: py setup_admin.py", file=sys.stderr)
        return 1
    initialize_database()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8001"))
    server = ThreadingHTTPServer((host, port), RequestHandler)
    print(f"BLUE BITE is available at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping BLUE BITE server.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
