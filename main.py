import json
import os
import random
import sqlite3
import time
import requests
import telebot
from telebot import types

# ================= الإعدادات ومتغيرات البيئة =================
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
if not BOT_TOKEN:
    raise RuntimeError("يرجى ضبط متغير البيئة BOT_TOKEN في إعدادات Railway أو بيئة التشغيل.")

ADMIN_ID = int(os.getenv("ADMIN_ID", "9039181421"))
SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "@Flash_Support10")
DB_PATH = os.getenv("DB_PATH", "flash_number.db")

# إعدادات API الأرقام الوهمية (@numshark_bot / Stub APIs)
NUMBERS_API_KEY = os.getenv("NUMBERS_API_KEY", "").strip()
NUMBERS_API_URL = os.getenv("NUMBERS_API_URL", "https://api.sms-activate.ae/stubs/handler_api.php").strip()

DEFAULT_FORCE_CHANNELS = [
    "@Flash_number22",
    "@flash_number223",
    "@freemoney2223",
]

# الخدمات والأسعار
SERVICES_CATALOG = {
    "tg": {"name": "تليجرام (Telegram)", "price": 0.72},   # 0.65 + 0.07
    "wa": {"name": "واتساب (WhatsApp)", "price": 0.75},
    "ig": {"name": "إنستجرام (Instagram)", "price": 0.35},
    "fb": {"name": "فيسبوك (Facebook)", "price": 0.35},
}

# زيادة 0.07$ على تليجرام
SERVICE_EXTRA_MARKUP = {
    "tg": 0.07,
}

# أسعار ثابتة محددة لمصر والسودان (بعد إضافة 0.07$)
FIXED_COUNTRY_PRICES = {
    "21": 0.37,   # مصر (Egypt)
    "112": 0.32,  # السودان (Sudan)
}
DEFAULT_MARKUP = float(os.getenv("NUMBERS_MARKUP", "0.15"))

COUNTRY_NAMES_FALLBACK = {
    "21": "🇪🇬 مصر (Egypt)",
    "112": "🇸🇩 السودان (Sudan)",
    "0": "🇷🇺 روسيا (Russia)",
    "6": "🇮🇩 إندونيسيا (Indonesia)",
    "16": "🇬🇧 بريطانيا (UK)",
    "22": "🇮🇳 الهند (India)",
    "187": "🇺🇸 أمريكا (USA)",
}

# بيانات المحافظ المستخرجة من الصور
BYBIT_UID = "592281473"

PAYMENT_DETAILS = {
    "usdt_bep20": {
        "title": "USDT (BEP20 / BSC)",
        "address": "0x9bd845dfc09625baf27b5cec9395d7d5d8c791ab",
        "network": "BSC (BEP20)",
        "min_deposit": "0.005 USDT",
        "note": f"أرسل عبر شبكة BEP20 فقط ثم أرسل إشعار التحويل إلى {SUPPORT_USERNAME}",
    },
    "usdt_trc20": {
        "title": "USDT (TRC20)",
        "address": "TNDfJSPdYxAhWLibJm1bkEgDAkozfh5pyG",
        "network": "TRON (TRC20)",
        "min_deposit": "0.005 USDT",
        "note": f"أرسل عبر شبكة TRC20 فقط ثم أرسل إشعار التحويل إلى {SUPPORT_USERNAME}",
    },
    "trx_trc20": {
        "title": "TRX (TRC20)",
        "address": "TNDfJSPdYxAhWLibJm1bkEgDAkozfh5pyG",
        "network": "TRON (TRC20)",
        "min_deposit": "1 TRX",
        "note": f"أرسل عبر شبكة TRC20 فقط ثم أرسل إشعار التحويل إلى {SUPPORT_USERNAME}",
    },
    "ltc": {
        "title": "Litecoin (LTC)",
        "address": "LgAGKf5uDuqhCtqKmEuVSZr2fVMC4TRQsz",
        "network": "LTC",
        "min_deposit": "0.00009 LTC",
        "note": f"تجنب إيداعات MWEB المجهولة؛ أرسل الإشعار إلى {SUPPORT_USERNAME}",
    },
    "ton_usdt_gram": {
        "title": "USDT / GRAM (TON)",
        "address": "UQAKVU1GidE5-JXoAhovCbVO-Df_7MuobkIFTuxS_hXOibd7",
        "network": "TON",
        "min_deposit": "0.005 USDT / 0.005 GRAM",
        "note": f"تأكد من اختيار شبكة TON فقط ثم أرسل الإشعار إلى {SUPPORT_USERNAME}",
    },
    "bybit_uid": {
        "title": "Bybit UID",
        "address": BYBIT_UID,
        "network": "Bybit Internal / UID",
        "min_deposit": "حسب اتفاق الإدارة",
        "note": f"اكتب ID حسابك في البوت مع التحويل وأرسل الإشعار إلى {SUPPORT_USERNAME}",
    },
}

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

user_states = {}
pending_orders = {}
COUNTRIES_CACHE = {}
CACHE_TTL_SECONDS = 3600


# ================= قاعدة البيانات (SQLite) =================
def init_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            balance REAL DEFAULT 0.0,
            verified INTEGER DEFAULT 0,
            created_at INTEGER
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS force_channels (
            channel TEXT PRIMARY KEY
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS active_numbers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            activation_id TEXT,
            phone TEXT,
            service TEXT,
            country TEXT,
            price REAL,
            sms_code TEXT,
            status TEXT DEFAULT 'ACTIVE',
            created_at INTEGER
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS manual_whatsapp_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            country_code TEXT,
            price REAL,
            status TEXT DEFAULT 'PENDING',
            created_at INTEGER
        )
    """)
    for ch in DEFAULT_FORCE_CHANNELS:
        cur.execute("INSERT OR IGNORE INTO force_channels (channel) VALUES (?)", (ch,))
    conn.commit()
    conn.close()


def get_db():
    return sqlite3.connect(DB_PATH, check_same_thread=False)


def ensure_user(user_id: int, username: str = ""):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    if not row:
        cur.execute(
            "INSERT INTO users (user_id, username, balance, verified, created_at) VALUES (?, ?, 0.0, 0, ?)",
            (user_id, username or "", int(time.time())),
        )
        conn.commit()
    elif username:
        cur.execute("UPDATE users SET username = ? WHERE user_id = ?", (username, user_id))
        conn.commit()
    conn.close()


def get_balance(user_id: int) -> float:
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    return float(row[0]) if row else 0.0


def update_balance(user_id: int, delta: float):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE users SET balance = ROUND(balance + ?, 4) WHERE user_id = ?", (delta, user_id))
    conn.commit()
    conn.close()


def set_verified(user_id: int, status: int = 1):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE users SET verified = ? WHERE user_id = ?", (status, user_id))
    conn.commit()
    conn.close()


def is_verified(user_id: int) -> bool:
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT verified FROM users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    return bool(row and row[0] == 1)


def get_all_user_ids():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM users")
    rows = [r[0] for r in cur.fetchall()]
    conn.close()
    return rows


def get_force_channels():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT channel FROM force_channels")
    rows = [r[0] for r in cur.fetchall()]
    conn.close()
    return rows


def add_force_channel(channel: str):
    ch = channel.strip()
    if not ch.startswith("@") and not ch.startswith("-100"):
        ch = "@" + ch.lstrip("@")
    conn = get_db()
    cur = conn.cursor()
    cur.execute("INSERT OR IGNORE INTO force_channels (channel) VALUES (?)", (ch,))
    conn.commit()
    conn.close()
    return ch


def save_active_number(user_id: int, activation_id: str, phone: str, service: str, country: str, price: float):
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO active_numbers (user_id, activation_id, phone, service, country, price, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, 'ACTIVE', ?)
        """,
        (user_id, activation_id, phone, service, country, price, int(time.time())),
    )
    row_id = cur.lastrowid
    conn.commit()
    conn.close()
    return row_id


def get_active_number(row_id: int, user_id: int):
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, user_id, activation_id, phone, service, country, price, sms_code, status FROM active_numbers WHERE id = ? AND user_id = ?",
        (row_id, user_id),
    )
    row = cur.fetchone()
    conn.close()
    return row


def update_number_status(row_id: int, status: str, sms_code: str = None):
    conn = get_db()
    cur = conn.cursor()
    if sms_code is not None:
        cur.execute("UPDATE active_numbers SET status = ?, sms_code = ? WHERE id = ?", (status, sms_code, row_id))
    else:
        cur.execute("UPDATE active_numbers SET status = ? WHERE id = ?", (status, row_id))
    conn.commit()
    conn.close()


def create_manual_whatsapp_order(user_id: int, username: str, country_code: str, price: float) -> int:
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO manual_whatsapp_orders (user_id, username, country_code, price, status, created_at)
        VALUES (?, ?, ?, ?, 'PENDING', ?)
        """,
        (user_id, username or "", country_code, price, int(time.time())),
    )
    order_id = cur.lastrowid
    conn.commit()
    conn.close()
    return order_id


# ================= دوال الاشتراك الإجباري والكابتشا =================
def check_subscriptions(user_id: int):
    missing = []
    for ch in get_force_channels():
        try:
            chat_ref = int(ch) if ch.startswith("-100") else ch
            member = bot.get_chat_member(chat_ref, user_id)
            if member.status in ("left", "kicked"):
                missing.append(ch)
        except Exception:
            missing.append(ch)
    return missing


def send_subscription_prompt(chat_id: int, missing_channels):
    markup = types.InlineKeyboardMarkup(row_width=1)
    for ch in missing_channels:
        clean = ch.lstrip("@")
        url = f"https://t.me/{clean}" if not ch.startswith("-100") else f"https://t.me/c/{ch[4:]}"
        markup.add(types.InlineKeyboardButton(f"📢 اشترك في {ch}", url=url))
    markup.add(types.InlineKeyboardButton("✅ تحقق من الاشتراك", callback_data="check_sub"))
    bot.send_message(
        chat_id,
        "⚠️ <b>عذراً، يجب الاشتراك في القنوات التالية أولاً لاستخدام البوت:</b>",
        reply_markup=markup,
    )


def send_captcha(chat_id: int, user_id: int):
    a = random.randint(2, 9)
    b = random.randint(1, 9)
    ans = a + b
    options = {ans}
    while len(options) < 4:
        options.add(max(1, ans + random.randint(-3, 4)))
    shuffled = list(options)
    random.shuffle(shuffled)

    user_states[user_id] = {"mode": "captcha", "answer": ans}
    markup = types.InlineKeyboardMarkup(row_width=2)
    buttons = [
        types.InlineKeyboardButton(str(opt), callback_data=f"captcha_{opt}") for opt in shuffled
    ]
    markup.add(*buttons)
    bot.send_message(
        chat_id,
        f"🔐 <b>تأكيد أنك لست روبوت:</b>\nما ناتج: <b>{a} + {b} = ؟</b>",
        reply_markup=markup,
    )


def guard_user(message_or_call) -> bool:
    if isinstance(message_or_call, types.CallbackQuery):
        user_id = message_or_call.from_user.id
        chat_id = message_or_call.message.chat.id
        username = message_or_call.from_user.username or ""
    else:
        user_id = message_or_call.from_user.id
        chat_id = message_or_call.chat.id
        username = message_or_call.from_user.username or ""

    ensure_user(user_id, username)
    if user_id == ADMIN_ID:
        return True

    missing = check_subscriptions(user_id)
    if missing:
        send_subscription_prompt(chat_id, missing)
        return False

    if not is_verified(user_id):
        send_captcha(chat_id, user_id)
        return False

    return True


# ================= دوال API (@numshark_bot) وسحب الدول الحقيقية =================
def _is_auth_or_error_response(text: str) -> bool:
    low = (text or "").strip().lower()
    if not low:
        return True
    return any(
        err in low
        for err in (
            "invalid api key",
            "bad_key",
            "invalid key",
            "unauthorized",
            "error_sql",
            "no_balance",
        )
    )


def _call_numshark_api(extra_params: dict) -> str:
    if not NUMBERS_API_KEY:
        raise RuntimeError("NUMBERS_API_KEY غير مضبوط في متغيرات البيئة.")

    last_text = ""
    for key_param in ("api_key", "key", "token"):
        params = {key_param: NUMBERS_API_KEY, **extra_params}
        resp = requests.get(NUMBERS_API_URL, params=params, timeout=20)
        resp.raise_for_status()
        txt = resp.text.strip()
        last_text = txt
        if not _is_auth_or_error_response(txt):
            return txt
    return last_text


def api_request(params: dict) -> str:
    return _call_numshark_api(params)


def api_get_real_countries(service: str, force_refresh: bool = False) -> dict:
    now = time.time()
    cached = COUNTRIES_CACHE.get(service)
    if cached and not force_refresh and (now - cached["ts"] < CACHE_TTL_SECONDS):
        return cached["data"]

    if not NUMBERS_API_KEY:
        print("❌ NUMBERS_API_KEY is empty!")
        return {}

    countries = {}
    extra_srv = SERVICE_EXTRA_MARKUP.get(service, 0.0)
    official_names = {}

    try:
        c_text = _call_numshark_api({"action": "getCountries"})
        if c_text.startswith("{"):
            c_data = json.loads(c_text)
            if isinstance(c_data, dict):
                for k, v in c_data.items():
                    code_str = str(k).strip()
                    if isinstance(v, dict):
                        name_val = v.get("eng") or v.get("name") or v.get("title") or ""
                        if name_val:
                            official_names[code_str] = str(name_val).strip()
                    elif isinstance(v, str) and v.strip():
                        official_names[code_str] = v.strip()
    except Exception as e:
        print(f"⚠️ getCountries warning: {e}")

    try:
        raw_text = _call_numshark_api({"action": "getPrices", "service": service})
        print(f"📡 @numshark_bot getPrices ({service}): {raw_text[:400]}")

        if _is_auth_or_error_response(raw_text):
            print(f"❌ API rejected request for {service}: {raw_text}")
            return {}

        if raw_text.startswith("{"):
            p_data = json.loads(raw_text)
            map_root = p_data.get(service, p_data) if isinstance(p_data, dict) else {}
            if isinstance(map_root, dict):
                for c_key, c_val in map_root.items():
                    c_code = str(c_key).strip()
                    if not c_code:
                        continue
                    api_cost = None
                    count_avail = None
                    name_from_price = ""
                    if isinstance(c_val, dict):
                        srv_obj = c_val.get(service, c_val)
                        if isinstance(srv_obj, dict):
                            raw_cost = srv_obj.get("cost") if srv_obj.get("cost") is not None else srv_obj.get("price")
                            if raw_cost is not None:
                                api_cost = float(raw_cost)
                            if srv_obj.get("count") is not None:
                                count_avail = int(srv_obj.get("count"))
                        name_from_price = str(c_val.get("name") or c_val.get("eng") or "").strip()

                    if count_avail is not None and count_avail <= 0:
                        continue

                    label = (
                        official_names.get(c_code)
                        or name_from_price
                        or COUNTRY_NAMES_FALLBACK.get(c_code)
                        or f"دولة ({c_code})"
                    )

                    if c_code in FIXED_COUNTRY_PRICES:
                        final_price = round(FIXED_COUNTRY_PRICES[c_code] + extra_srv, 2)
                    elif api_cost is not None and api_cost > 0:
                        final_price = round(api_cost + DEFAULT_MARKUP + extra_srv, 2)
                    else:
                        final_price = round(0.50 + DEFAULT_MARKUP + extra_srv, 2)

                    countries[c_code] = {
                        "name": label,
                        "price": final_price,
                    }
    except Exception as e:
        print(f"❌ Error fetching real countries from @numshark_bot API: {e}")

    if countries:
        COUNTRIES_CACHE[service] = {"ts": now, "data": countries}
    return countries


def api_buy_number(service: str, country: str):
    raw = api_request({"action": "getNumber", "service": service, "country": country})
    parts = raw.split(":")
    if len(parts) >= 3 and parts[0] == "ACCESS_NUMBER":
        return parts[1], parts[2]
    raise RuntimeError(f"فشل طلب الرقم من المزود: {raw}")


def api_check_sms(activation_id: str):
    raw = api_request({"action": "getStatus", "id": activation_id})
    if raw.startswith("STATUS_OK:"):
        return "CODE", raw.split(":", 1)[1].strip()
    if raw == "STATUS_WAIT_CODE":
        return "WAIT", None
    return "OTHER", raw


def api_cancel_number(activation_id: str) -> bool:
    raw = api_request({"action": "setStatus", "status": "8", "id": activation_id})
    return raw.startswith("ACCESS_CANCEL")


# ================= القوائم والأزرار =================
def main_menu_keyboard(user_id: int) -> types.ReplyKeyboardMarkup:
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(
        types.KeyboardButton("📱 شراء رقم (API)"),
        types.KeyboardButton("📲 واتساب (تسليم يدوي)"),
    )
    kb.add(
        types.KeyboardButton("💰 رصيدي"),
        types.KeyboardButton("💳 شحن الرصيد"),
    )
    kb.add(
        types.KeyboardButton("⭐ شراء نجوم"),
        types.KeyboardButton("🆘 الدعم الفني"),
    )
    if user_id == ADMIN_ID:
        kb.add(types.KeyboardButton("🛠 لوحة الأدمن"))
    return kb


def admin_panel_keyboard() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("➕ إضافة رصيد", callback_data="adm_add_bal"),
        types.InlineKeyboardButton("➖ خصم رصيد", callback_data="adm_sub_bal"),
    )
    kb.add(
        types.InlineKeyboardButton("📢 إضافة اشتراك إجباري", callback_data="adm_add_ch"),
        types.InlineKeyboardButton("✉️ إرسال رسالة للمستخدمين", callback_data="adm_broadcast"),
    )
    return kb


def deposit_methods_keyboard() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("💎 USDT (BEP20)", callback_data="dep_usdt_bep20"),
        types.InlineKeyboardButton("🌐 USDT (TRC20)", callback_data="dep_usdt_trc20"),
    )
    kb.add(
        types.InlineKeyboardButton("⚡ TRX (TRC20)", callback_data="dep_trx_trc20"),
        types.InlineKeyboardButton("🪙 Litecoin (LTC)", callback_data="dep_ltc"),
    )
    kb.add(
        types.InlineKeyboardButton("🔷 USDT / GRAM (TON)", callback_data="dep_ton_usdt_gram"),
        types.InlineKeyboardButton("🟡 Bybit UID", callback_data="dep_bybit_uid"),
    )
    return kb


def send_main_menu(chat_id: int, user_id: int, text: str = None):
    bal = get_balance(user_id)
    msg = text or (
        f"🔥 <b>مرحباً بك في بوت Flash number</b>\n\n"
        f"🆔 معرفك: <code>{user_id}</code>\n"
        f"💰 رصيدك الحالي: <b>${bal:.2f}</b>\n\n"
        f"اختر الخدمة المطلوبة من القائمة بالأسفل:"
    )
    bot.send_message(chat_id, msg, reply_markup=main_menu_keyboard(user_id))


# ================= معالجات الأوامر والرسائل =================
@bot.message_handler(commands=["start"])
def cmd_start(message: types.Message):
    user_id = message.from_user.id
    username = message.from_user.username or ""
    ensure_user(user_id, username)
    user_states.pop(user_id, None)

    missing = check_subscriptions(user_id) if user_id != ADMIN_ID else []
    if missing:
        send_subscription_prompt(message.chat.id, missing)
        return

    if user_id != ADMIN_ID and not is_verified(user_id):
        send_captcha(message.chat.id, user_id)
        return

    send_main_menu(message.chat.id, user_id)


@bot.message_handler(func=lambda m: True)
def handle_messages(message: types.Message):
    user_id = message.from_user.id
    text = (message.text or "").strip()
    ensure_user(user_id, message.from_user.username or "")

    state = user_states.get(user_id)
    if user_id == ADMIN_ID and state and state.get("mode", "").startswith("admin_"):
        handle_admin_input(message, state)
        return

    if not guard_user(message):
        return

    if text == "📱 شراء رقم (API)":
        kb = types.InlineKeyboardMarkup(row_width=1)
        for srv_code, srv_info in SERVICES_CATALOG.items():
            kb.add(
                types.InlineKeyboardButton(
                    f"{srv_info['name']} — يبدأ من ${srv_info['price']:.2f}",
                    callback_data=f"srv_{srv_code}",
                )
            )
        bot.send_message(message.chat.id, "📱 <b>اختر الخدمة المطلوبة لتفعيل الرقم:</b>", reply_markup=kb)

    elif text == "📲 واتساب (تسليم يدوي)":
        kb = types.InlineKeyboardMarkup(row_width=2)
        for c_code in ("21", "112"):
            kb.add(
                types.InlineKeyboardButton(
                    f"{COUNTRY_NAMES_FALLBACK[c_code]} — ${FIXED_COUNTRY_PRICES[c_code]:.2f}",
                    callback_data=f"wa_man_{c_code}",
                )
            )
        bot.send_message(
            message.chat.id,
            "📲 <b>واتساب (تسليم يدوي)</b>\nاختر الدولة المطلوبة:",
            reply_markup=kb,
        )

    elif text == "💰 رصيدي":
        bal = get_balance(user_id)
        bot.send_message(
            message.chat.id,
            f"💰 <b>رصيدك الحالي:</b> <code>${bal:.2f}</code>\n"
            f"🆔 <b>معرف حسابك:</b> <code>{user_id}</code>",
        )

    elif text == "💳 شحن الرصيد":
        bot.send_message(
            message.chat.id,
            f"💳 <b>اختر وسيلة الإيداع المناسبة لك:</b>\n\n"
            f"بعد إتمام التحويل، أرسل صورة الإيصال مع معرفك (<code>{user_id}</code>) إلى {SUPPORT_USERNAME}",
            reply_markup=deposit_methods_keyboard(),
        )

    elif text == "⭐ شراء نجوم":
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("💬 التواصل لشراء النجوم", url=f"https://t.me/{SUPPORT_USERNAME.lstrip('@')}"))
        bot.send_message(
            message.chat.id,
            f"⭐ <b>شراء نجوم تليجرام (Telegram Stars)</b>\n\n"
            f"لشراء النجوم أو شحن رصيدك عبر النجوم، تواصل مباشرة مع الدعم الفني:\n"
            f"👉 {SUPPORT_USERNAME}\n"
            f"🆔 اذكر معرفك: <code>{user_id}</code>",
            reply_markup=kb,
        )

    elif text == "🆘 الدعم الفني":
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("📩 مراسلة الدعم", url=f"https://t.me/{SUPPORT_USERNAME.lstrip('@')}"))
        bot.send_message(
            message.chat.id,
            f"🆘 <b>الدعم الفني لبوت Flash number</b>\n"
            f"للاستفسارات أو تأكيد التحويلات تواصل مع: {SUPPORT_USERNAME}",
            reply_markup=kb,
        )

    elif text == "🛠 لوحة الأدمن" and user_id == ADMIN_ID:
        bot.send_message(
            message.chat.id,
            "🛠 <b>لوحة تحكم الأدمن — Flash number</b>\nاختر الإجراء المطلوب:",
            reply_markup=admin_panel_keyboard(),
        )

    else:
        send_main_menu(message.chat.id, user_id)


# ================= معالج أوامر الأدمن =================
def handle_admin_input(message: types.Message, state: dict):
    user_id = message.from_user.id
    mode = state.get("mode")
    text = (message.text or "").strip()

    try:
        if mode == "admin_add_bal_step1":
            target_id = int(text)
            ensure_user(target_id)
            user_states[user_id] = {"mode": "admin_add_bal_step2", "target_id": target_id}
            bot.send_message(message.chat.id, f"أدخل المبلغ المراد <b>إضافته</b> للمستخدم <code>{target_id}</code>:")

        elif mode == "admin_add_bal_step2":
            amount = float(text)
            target_id = state["target_id"]
            update_balance(target_id, amount)
            user_states.pop(user_id, None)
            bot.send_message(
                message.chat.id,
                f"✅ تم إضافة <b>${amount:.2f}</b> للمستخدم <code>{target_id}</code>.\n"
                f"الرصيد الجديد: <b>${get_balance(target_id):.2f}</b>",
            )
            try:
                bot.send_message(target_id, f"✅ تم إضافة <b>${amount:.2f}</b> إلى رصيدك في بوت Flash number.")
            except Exception:
                pass

        elif mode == "admin_sub_bal_step1":
            target_id = int(text)
            ensure_user(target_id)
            user_states[user_id] = {"mode": "admin_sub_bal_step2", "target_id": target_id}
            bot.send_message(message.chat.id, f"أدخل المبلغ المراد <b>خصمه</b> من المستخدم <code>{target_id}</code>:")

        elif mode == "admin_sub_bal_step2":
            amount = abs(float(text))
            target_id = state["target_id"]
            update_balance(target_id, -amount)
            user_states.pop(user_id, None)
            bot.send_message(
                message.chat.id,
                f"✅ تم خصم <b>${amount:.2f}</b> من المستخدم <code>{target_id}</code>.\n"
                f"الرصيد الجديد: <b>${get_balance(target_id):.2f}</b>",
            )

        elif mode == "admin_add_ch":
            saved = add_force_channel(text)
            user_states.pop(user_id, None)
            bot.send_message(message.chat.id, f"✅ تم إضافة قناة الاشتراك الإجباري: <code>{saved}</code>")

        elif mode == "admin_broadcast":
            user_states.pop(user_id, None)
            users = get_all_user_ids()
            sent = 0
            for uid in users:
                try:
                    bot.copy_message(uid, message.chat.id, message.message_id)
                    sent += 1
                    time.sleep(0.05)
                except Exception:
                    pass
            bot.send_message(message.chat.id, f"✉️ تم إرسال الرسالة إلى <b>{sent}</b> من أصل <b>{len(users)}</b> مستخدم.")

    except Exception as e:
        user_states.pop(user_id, None)
        bot.send_message(message.chat.id, f"❌ خطأ في الإدخال: <code>{e}</code>")


# ================= معالج أزرار Inline (CallbackQuery) =================
@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call: types.CallbackQuery):
    user_id = call.from_user.id
    data = call.data
    ensure_user(user_id, call.from_user.username or "")

    if data == "check_sub":
        missing = check_subscriptions(user_id) if user_id != ADMIN_ID else []
        if missing:
            bot.answer_callback_query(call.id, "❌ لم تشترك في جميع القنوات بعد!", show_alert=True)
            send_subscription_prompt(call.message.chat.id, missing)
        else:
            bot.answer_callback_query(call.id, "✅ تم التحقق من الاشتراك!")
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception:
                pass
            if user_id != ADMIN_ID and not is_verified(user_id):
                send_captcha(call.message.chat.id, user_id)
            else:
                send_main_menu(call.message.chat.id, user_id)
        return

    if data.startswith("captcha_"):
        chosen = int(data.split("_", 1)[1])
        st = user_states.get(user_id)
        if st and st.get("mode") == "captcha" and chosen == st.get("answer"):
            set_verified(user_id, 1)
            user_states.pop(user_id, None)
            bot.answer_callback_query(call.id, "✅ تم التحقق بنجاح!")
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception:
                pass
            send_main_menu(call.message.chat.id, user_id)
        else:
            bot.answer_callback_query(call.id, "❌ إجابة خاطئة، حاول مرة أخرى.", show_alert=True)
            send_captcha(call.message.chat.id, user_id)
        return

    if data.startswith("adm_"):
        if user_id != ADMIN_ID:
            bot.answer_callback_query(call.id, "غير مصرح.", show_alert=True)
            return
        bot.answer_callback_query(call.id)
        if data == "adm_add_bal":
            user_states[user_id] = {"mode": "admin_add_bal_step1"}
            bot.send_message(call.message.chat.id, "➕ أرسل <b>ID المستخدم</b> لإضافة رصيد له:")
        elif data == "adm_sub_bal":
            user_states[user_id] = {"mode": "admin_sub_bal_step1"}
            bot.send_message(call.message.chat.id, "➖ أرسل <b>ID المستخدم</b> لخصم رصيد منه:")
        elif data == "adm_add_ch":
            user_states[user_id] = {"mode": "admin_add_ch"}
            bot.send_message(call.message.chat.id, "📢 أرسل يوزر القناة (مثل <code>@ChannelName</code>) أو ID القناة:")
        elif data == "adm_broadcast":
            user_states[user_id] = {"mode": "admin_broadcast"}
            bot.send_message(call.message.chat.id, "✉️ أرسل الآن الرسالة أو المنشور المراد إذاعته لجميع المستخدمين:")
        return

    if not guard_user(call):
        bot.answer_callback_query(call.id)
        return

    if data.startswith("dep_"):
        key = data.split("_", 1)[1]
        info = PAYMENT_DETAILS.get(key)
        bot.answer_callback_query(call.id)
        if info:
            kb = types.InlineKeyboardMarkup()
            kb.add(types.InlineKeyboardButton("📤 إرسال الإيصال للدعم", url=f"https://t.me/{SUPPORT_USERNAME.lstrip('@')}"))
            bot.send_message(
                call.message.chat.id,
                f"💳 <b>{info['title']}</b>\n\n"
                f"🌐 <b>الشبكة:</b> {info['network']}\n"
                f"📥 <b>العنوان / UID:</b>\n<code>{info['address']}</code>\n"
                f"📉 <b>الحد الأدنى للإيداع:</b> {info['min_deposit']}\n\n"
                f"📝 <b>ملاحظة:</b> {info['note']}\n"
                f"🆔 <b>معرفك:</b> <code>{user_id}</code>",
                reply_markup=kb,
            )
        return

    if data.startswith("wa_man_"):
        cnt_code = data.split("_", 2)[2]
        if cnt_code not in FIXED_COUNTRY_PRICES:
            bot.answer_callback_query(call.id, "دولة غير متاحة.", show_alert=True)
            return

        price = float(FIXED_COUNTRY_PRICES[cnt_code])
        cnt_name = COUNTRY_NAMES_FALLBACK.get(cnt_code, f"دولة ({cnt_code})")
        bal = get_balance(user_id)
        if bal < price:
            bot.answer_callback_query(
                call.id,
                f"❌ رصيدك (${bal:.2f}) غير كافٍ. المطلوب: ${price:.2f}",
                show_alert=True,
            )
            return

        update_balance(user_id, -price)
        username = call.from_user.username or ""
        order_id = create_manual_whatsapp_order(user_id, username, cnt_code, price)
        bot.answer_callback_query(call.id, "✅ تم تسجيل الطلب!")

        bot.send_message(
            call.message.chat.id,
            f"✅ <b>تم تسجيل طلب واتساب (تسليم يدوي) بنجاح!</b>\n\n"
            f"🧾 <b>رقم الطلب:</b> <code>#{order_id}</code>\n"
            f"🌍 <b>الدولة:</b> {cnt_name}\n"
            f"💵 <b>المبلغ المخصوم:</b> ${price:.2f}\n"
            f"💰 <b>رصيدك المتبقي:</b> ${get_balance(user_id):.2f}\n\n"
            f"سيقوم الأدمن بتسليمك أو التواصل معك عبر {SUPPORT_USERNAME} في أقرب وقت.",
        )

        user_tag = f"@{username}" if username else "بدون يوزر"
        try:
            bot.send_message(
                ADMIN_ID,
                f"📲 <b>طلب جديد: واتساب (تسليم يدوي)</b>\n\n"
                f"🧾 <b>رقم الطلب:</b> <code>#{order_id}</code>\n"
                f"🌍 <b>الدولة:</b> {cnt_name}\n"
                f"👤 <b>المستخدم:</b> <code>{user_id}</code> ({user_tag})\n"
                f"💵 <b>المبلغ المخصوم:</b> ${price:.2f}",
            )
        except Exception:
            pass
        return

    if data.startswith("srv_"):
        srv_code = data.split("_", 1)[1]
        if srv_code not in SERVICES_CATALOG:
            bot.answer_callback_query(call.id, "خدمة غير متاحة.", show_alert=True)
            return

        bot.answer_callback_query(call.id, "⏳ جاري سحب الدول الحقيقية...")
        countries_map = api_get_real_countries(srv_code)
        if not countries_map:
            bot.send_message(
                call.message.chat.id,
                "❌ تعذر سحب الدول من @numshark_bot حالياً؛ راجع إعدادات <code>NUMBERS_API_KEY</code> و <code>NUMBERS_API_URL</code> أو سجل التشغيل في Railway.",
            )
            return

        pending_orders[user_id] = {
            "service": srv_code,
            "countries": countries_map,
        }

        ordered_codes = [c for c in ("21", "112") if c in countries_map] + [
            c for c in countries_map.keys() if c not in ("21", "112")
        ]

        kb = types.InlineKeyboardMarkup(row_width=2)
        for c_code in ordered_codes[:12]:
            c_info = countries_map[c_code]
            kb.add(
                types.InlineKeyboardButton(
                    f"{c_info['name']} — ${c_info['price']:.2f}",
                    callback_data=f"cnt_{c_code}",
                )
            )

        srv = SERVICES_CATALOG[srv_code]
        bot.send_message(
            call.message.chat.id,
            f"🌍 <b>اختر الدولة لتفعيل {srv['name']}</b> (مسحوبة من @numshark_bot):",
            reply_markup=kb,
        )
        return

    if data.startswith("cnt_"):
        cnt_code = data.split("_", 1)[1]
        order_ctx = pending_orders.get(user_id)
        if not isinstance(order_ctx, dict):
            bot.answer_callback_query(call.id, "انتهت الجلسة، اختر الخدمة مجدداً.", show_alert=True)
            return

        srv_code = order_ctx.get("service")
        countries_map = order_ctx.get("countries", {})
        if srv_code not in SERVICES_CATALOG or cnt_code not in countries_map:
            bot.answer_callback_query(call.id, "الدولة غير متاحة، اختر مجدداً.", show_alert=True)
            return

        srv = SERVICES_CATALOG[srv_code]
        cnt = countries_map[cnt_code]
        price = float(cnt["price"])
        bal = get_balance(user_id)
        if bal < price:
            bot.answer_callback_query(
                call.id,
                f"❌ رصيدك (${bal:.2f}) غير كافٍ. المطلوب: ${price:.2f}",
                show_alert=True,
            )
            return

        bot.answer_callback_query(call.id, "⏳ جاري طلب الرقم من المزود...")
        try:
            activation_id, phone = api_buy_number(srv_code, cnt_code)
            update_balance(user_id, -price)
            row_id = save_active_number(user_id, activation_id, phone, srv_code, cnt_code, price)

            kb = types.InlineKeyboardMarkup(row_width=2)
            kb.add(
                types.InlineKeyboardButton("🔄 فحص كود التفعيل", callback_data=f"sms_chk_{row_id}"),
                types.InlineKeyboardButton("❌ إلغاء واسترجاع الرصيد", callback_data=f"sms_cnl_{row_id}"),
            )
            bot.send_message(
                call.message.chat.id,
                f"✅ <b>تم حجز الرقم بنجاح!</b>\n\n"
                f"📱 <b>الرقم:</b> <code>+{phone}</code>\n"
                f"🛠 <b>الخدمة:</b> {srv['name']}\n"
                f"🌍 <b>الدولة:</b> {cnt['name']}\n"
                f"💵 <b>الخصم:</b> ${price:.2f}\n"
                f"🆔 <b>رقم العملية:</b> <code>{activation_id}</code>\n\n"
                f"أرسل الرقم في التطبيق ثم اضغط <b>فحص كود التفعيل</b>.",
                reply_markup=kb,
            )
        except Exception as e:
            bot.send_message(call.message.chat.id, f"❌ تعذر شراء الرقم حالياً:\n<code>{e}</code>")
        return

    if data.startswith("sms_chk_"):
        row_id = int(data.split("_", 2)[2])
        rec = get_active_number(row_id, user_id)
        if not rec:
            bot.answer_callback_query(call.id, "الطلب غير موجود.", show_alert=True)
            return
        _, _, activation_id, phone, _, _, _, sms_code, status = rec
        if status != "ACTIVE":
            bot.answer_callback_query(call.id, f"حالة الطلب: {status}", show_alert=True)
            return

        try:
            kind, val = api_check_sms(activation_id)
            if kind == "CODE":
                update_number_status(row_id, "RECEIVED", val)
                bot.answer_callback_query(call.id, "✅ وصل كود التفعيل!")
                bot.send_message(
                    call.message.chat.id,
                    f"📩 <b>تم استلام كود التفعيل للرقم:</b> <code>+{phone}</code>\n"
                    f"🔑 <b>الكود:</b> <code>{val}</code>",
                )
            elif kind == "WAIT":
                bot.answer_callback_query(call.id, "⏳ لم يصل الكود بعد، انتظر قليلاً ثم أعد الفحص.", show_alert=True)
            else:
                bot.answer_callback_query(call.id, f"حالة المزود: {val}", show_alert=True)
        except Exception as e:
            bot.answer_callback_query(call.id, f"خطأ: {e}", show_alert=True)
        return

    if data.startswith("sms_cnl_"):
        row_id = int(data.split("_", 2)[2])
        rec = get_active_number(row_id, user_id)
        if not rec:
            bot.answer_callback_query(call.id, "الطلب غير موجود.", show_alert=True)
            return
        _, _, activation_id, phone, _, _, price, _, status = rec
        if status != "ACTIVE":
            bot.answer_callback_query(call.id, "لا يمكن إلغاء هذا الطلب.", show_alert=True)
            return

        try:
            cancelled = api_cancel_number(activation_id)
            if cancelled:
                update_number_status(row_id, "CANCELLED")
                update_balance(user_id, price)
                bot.answer_callback_query(call.id, "✅ تم إلغاء الرقم وإرجاع الرصيد!", show_alert=True)
                bot.send_message(
                    call.message.chat.id,
                    f"♻️ تم إلغاء الرقم <code>+{phone}</code> وإرجاع <b>${price:.2f}</b> إلى رصيدك.",
                )
            else:
                bot.answer_callback_query(call.id, "تعذر الإلغاء من جهة المزود الآن.", show_alert=True)
        except Exception as e:
            bot.answer_callback_query(call.id, f"خطأ: {e}", show_alert=True)


# ================= التشغيل =================
if __name__ == "__main__":
    init_db()
    print("Flash number bot is running...")
    bot.infinity_polling(skip_pending=True, timeout=30, long_polling_timeout=30)
