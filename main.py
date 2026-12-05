import os
import random
import threading
import time
import uuid
import telebot
from telebot import types
import requests

# ضع التوكن الجديد في Environment Variables باسم BOT_TOKEN
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
API_URL = os.getenv(
    "NUMBERS_API_URL",
    "https://tg-store-bot-production.up.railway.app/api/v2"
).strip()
API_KEY = os.getenv("NUMBERS_API_KEY", "").strip()

ADMIN_ID = 9039181421

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN غير مضبوط في Environment Variables")

if not API_KEY:
    raise RuntimeError("NUMBERS_API_KEY غير مضبوط في Environment Variables")

MAIN_CHANNEL = "@Flash_number22"
ACTIVATIONS_CHANNEL = "@flash_number223"
FREE_MONEY_CHANNEL = "@freemoney2223"

mandatory_channels = [
    MAIN_CHANNEL,
    ACTIVATIONS_CHANNEL,
    FREE_MONEY_CHANNEL,
]

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

# قاعدة البيانات المؤقتة (مفاتيح المستخدمين كلها int)
users_db = {}
deposits = {}
pending_deposits = {}
admin_state = {}
awaiting_input = {}
orders_meta = {}
captcha_challenges = {}

services_cache = {"data": None, "timestamp": 0}
CACHE_TTL = 600
_cache_lock = threading.Lock()

MAX_BUTTONS = 8
ALL_SERVICES_PAGE_SIZE = 15
MIN_DEPOSIT = 0.05

ALL_SERVICES_CAT = "📋 كل الخدمات"

CATEGORIES = [
    "🛒 حسابات تيليجرام جاهزة",
    "🔑 جلسات تيليجرام",
    "💬 شحن تطبيقات الدردشة",
    "⭐ اشتراكات VIP",
    "🌟 نجوم تيليجرام",
    "🚀 خدمات الرشق",
]

CATEGORY_PROFIT = {
    "🛒 حسابات تيليجرام جاهزة": 0.04,
    "🔑 جلسات تيليجرام": 0.05,
    "💬 شحن تطبيقات الدردشة": 0.04,
    "⭐ اشتراكات VIP": 0.15,
    "🌟 نجوم تيليجرام": 0.05,
    "🚀 خدمات الرشق": 0.05,
}

CATEGORY_KEYWORDS = {
    "🛒 حسابات تيليجرام جاهزة": ["account", "ready account", "حساب", "جاهز"],
    "🔑 جلسات تيليجرام": ["session", "tdata", "string session", "جلسة", "جلسات"],
    "💬 شحن تطبيقات الدردشة": [
        "chat apps", "whatsapp", "bigo", "chamet",
        "haki", "hawa", "hiya", "likee", "ahlan",
        "شات", "دردشة"
    ],
    "⭐ اشتراكات VIP": [
        "subscription", "subscriptions", "vip",
        "premium", "اشتراك", "اشتراكات", "بريميوم"
    ],
    "🌟 نجوم تيليجرام": ["telegram stars", "star", "stars", "نجمة", "نجوم"],
    "🚀 خدمات الرشق": [
        "followers", "subscribers", "views", "likes",
        "comments", "reactions", "members", "boost", "رشق"
    ],
}

PAYMENT_METHODS = {
    "bybit": "🟡 Bybit",
    "cwallet": "💳 Cwallet",
    "faucetpay": "💰 FaucetPay",
    "usdt_bep20": "🟢 USDT BEP20",
    "usdt_trc20": "🔴 USDT TRC20",
    "usdt_ton": "💎 USDT TON / GRAM",
    "litecoin": "Ł Litecoin",
}

PAYMENT_DETAILS = {
    "bybit": "Bybit UID: 592281473",
    "cwallet": "Cwallet ID: 166380039",
    "faucetpay": "FaucetPay: joahmed09099",
    "usdt_bep20": "0x9bd845dfc09625baf27b5cec9395d7d5d8c791ab",
    "usdt_trc20": "TNDfJSPdYxAhWLibJm1bkEgDAkozfh5pyG",
    "usdt_ton": "UQAKVU1GidE5-JXoAhovCbVO-Df_7MuobkIFTuxS_hXOibd7",
    "litecoin": "LgAGKf5uDuqhCtqKmEuVSZr2fVMC4TRQsz",
}


# ==============================
# دوال مساعدة
# ==============================

def get_user(user_id: int) -> dict:
    user_id = int(user_id)
    if user_id not in users_db:
        users_db[user_id] = {
            "balance": 0.0,
            "banned": False,
            "subscriptions": [],
            "captcha_verified": False,
        }
    return users_db[user_id]


def is_admin(user_id: int) -> bool:
    return int(user_id) == ADMIN_ID


def is_banned(user_id: int) -> bool:
    return get_user(user_id).get("banned", False)


def parse_price(raw_val) -> float:
    return float(str(raw_val if raw_val is not None else "0").replace("$", "").strip())


def calc_price(base_price: float, category_text: str = "") -> float:
    base = float(base_price)
    profit = CATEGORY_PROFIT.get(category_text, 0.04)
    return round(base + profit, 2)


def matches_category(item: dict, category_text: str) -> bool:
    keywords = CATEGORY_KEYWORDS.get(category_text, [])
    if not keywords:
        return False

    name = str(item.get("name", "")).lower()
    category = str(item.get("category", "")).lower()
    service_type = str(item.get("type", "")).lower()
    haystack = f"{name} {category} {service_type}"

    return any(word.lower() in haystack for word in keywords)


def detect_input_mode(category_text: str, service_name: str):
    low_name = (service_name or "").lower()

    if "النجوم" in category_text or "نجوم" in category_text:
        return "username"
    if "اشتراكات" in category_text:
        return "username"
    if "الرشق" in category_text:
        return "link"
    if "شات" in category_text or "دردشة" in category_text:
        return "player_id"
    if "player id" in low_name or "top-up by id" in low_name:
        return "player_id"

    return None


def format_short_name(name: str, max_len: int = 45) -> str:
    clean = " ".join(str(name or "خدمة").split())
    if len(clean) <= max_len:
        return clean
    return clean[:max_len - 1].rstrip() + "…"


def call_api(action: str, params: dict = None):
    payload = {"key": API_KEY, "action": action}
    if params:
        payload.update(params)

    try:
        response = requests.post(API_URL, data=payload, timeout=15)
        response.raise_for_status()
        return response.json()
    except requests.Timeout:
        print(f"API Timeout: {action}", flush=True)
        return {"error": "انتهت مهلة الاتصال بالسيرفر"}
    except Exception as error:
        print(f"API Error ({action}): {error}", flush=True)
        return {"error": "تعذر الاتصال بالمزود"}


def get_cached_services(force_refresh: bool = False, allow_live_fetch: bool = True):
    now = time.time()

    with _cache_lock:
        has_cache = services_cache["data"] is not None
        fresh = has_cache and (now - services_cache["timestamp"] < CACHE_TTL)

        if not force_refresh and fresh:
            return services_cache["data"]

        if not allow_live_fetch:
            return services_cache["data"]

    data = call_api("services")
    print(f"[DEBUG] services type={type(data).__name__}, preview={str(data)[:250]}", flush=True)

    with _cache_lock:
        if isinstance(data, list):
            services_cache["data"] = data
            services_cache["timestamp"] = now
            return data

        if services_cache["data"] is not None:
            return services_cache["data"]

    return data


def _background_cache_loop():
    while True:
        try:
            get_cached_services(force_refresh=True, allow_live_fetch=True)
        except Exception as error:
            print(f"Cache error: {error}", flush=True)
        time.sleep(CACHE_TTL)


def get_all_valid_services(include_free: bool = True):
    data = get_cached_services(allow_live_fetch=False)
    if not isinstance(data, list):
        return []

    unique = {}
    for idx, item in enumerate(data):
        if not isinstance(item, dict):
            continue
        service_id = item.get("service", item.get("id", idx))
        if service_id is None:
            continue
        if not include_free:
            try:
                price = parse_price(item.get("price", 0))
            except (ValueError, TypeError):
                continue
            if price <= 0:
                continue
        unique[str(service_id)] = item

    return list(unique.values())


def check_mandatory_sub(user_id: int) -> bool:
    for channel in mandatory_channels:
        try:
            member = bot.get_chat_member(channel, user_id)
            if member.status in ["left", "kicked"]:
                return False
        except Exception:
            return False
    return True


def send_captcha(chat_id: int, user_id: int):
    a = random.randint(1, 9)
    b = random.randint(1, 9)
    correct = a + b

    options = {correct}
    while len(options) < 3:
        candidate = correct + random.randint(-4, 4)
        if candidate >= 0 and candidate != correct:
            options.add(candidate)

    choices = list(options)
    random.shuffle(choices)
    captcha_challenges[user_id] = correct

    kb = types.InlineKeyboardMarkup(row_width=3)
    kb.add(*[
        types.InlineKeyboardButton(str(val), callback_data=f"cap|{val}")
        for val in choices
    ])

    bot.send_message(
        chat_id,
        "🤖 <b>تحقق الكابتشا</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"ما ناتج: <b>{a} + {b}</b>؟\n"
        "اختر الإجابة الصحيحة للمتابعة:",
        reply_markup=kb
    )


def guard_user(message) -> bool:
    user_id = message.from_user.id
    user = get_user(user_id)

    if user.get("banned"):
        bot.send_message(message.chat.id, "🚫 تم حظر حسابك من استخدام البوت.")
        return False

    if not is_admin(user_id) and not user.get("captcha_verified"):
        send_captcha(message.chat.id, user_id)
        return False

    if not is_admin(user_id) and not check_mandatory_sub(user_id):
        channels = "\n".join(
            f"{i}. {channel}" for i, channel in enumerate(mandatory_channels, 1)
        )
        bot.send_message(
            message.chat.id,
            "🔒 <b>اشترك في القنوات التالية أولاً:</b>\n\n"
            f"{channels}\n\n"
            "بعد الاشتراك أرسل /start"
        )
        return False

    return True


# ==============================
# القوائم
# ==============================

def main_menu(user_id: int):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add("🛒 حسابات تيليجرام جاهزة", "🔑 جلسات تيليجرام")
    kb.add("💬 شحن تطبيقات الدردشة", "⭐ اشتراكات VIP")
    kb.add("🌟 نجوم تيليجرام", "🚀 خدمات الرشق")
    kb.add(ALL_SERVICES_CAT, "💰 شحن الرصيد")
    kb.add("👤 حسابي")

    if is_admin(user_id):
        kb.add("🛠 لوحة الإدارة")

    return kb


def admin_menu():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add("📊 الإحصائيات", "⏳ طلبات الشحن")
    kb.add("💰 رصيد المزود", "🔄 تحديث كاش الخدمات")
    kb.add("➕ إضافة رصيد", "➖ خصم رصيد")
    kb.add("📣 رسالة للمستخدمين", "🔍 بيانات مستخدم")
    kb.add("➕ إضافة قناة إجبارية", "🗑 حذف قناة إجبارية")
    kb.add("🚫 حظر مستخدم", "✅ إلغاء حظر مستخدم")
    kb.add("🔙 القائمة الرئيسية")
    return kb


# ==============================
# البداية والكابتشا وحسابي
# ==============================

@bot.message_handler(commands=["start"])
def start(message):
    user_id = message.from_user.id
    pending_deposits.pop(user_id, None)
    awaiting_input.pop(user_id, None)
    admin_state.pop(user_id, None)

    is_new = user_id not in users_db
    user = get_user(user_id)

    if is_new and not is_admin(user_id):
        try:
            bot.send_message(
                ADMIN_ID,
                f"🆕 مستخدم جديد\n"
                f"الاسم: {message.from_user.first_name}\n"
                f"ID: <code>{user_id}</code>\n"
                f"إجمالي المستخدمين: {len(users_db)}"
            )
        except Exception:
            pass

    if not guard_user(message):
        return

    bot.send_message(
        message.chat.id,
        "✨ <b>أهلاً بك في Flash Number</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🆔 معرفك: <code>{user_id}</code>\n"
        f"💰 رصيدك: <b>${user['balance']:.2f}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "اختر القسم المطلوب:",
        reply_markup=main_menu(user_id)
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("cap|"))
def handle_captcha(call):
    user_id = call.from_user.id
    if is_banned(user_id):
        bot.answer_callback_query(call.id, "حسابك محظور", show_alert=True)
        return

    expected = captcha_challenges.get(user_id)
    if expected is None:
        bot.answer_callback_query(call.id, "انتهت صلاحية الكابتشا، أرسل /start", show_alert=True)
        return

    try:
        chosen = int(call.data.split("|", 1)[1])
    except ValueError:
        bot.answer_callback_query(call.id, "اختيار غير صحيح", show_alert=True)
        return

    if chosen != expected:
        bot.answer_callback_query(call.id, "❌ إجابة خاطئة، حاول مرة أخرى", show_alert=True)
        send_captcha(call.message.chat.id, user_id)
        return

    captcha_challenges.pop(user_id, None)
    get_user(user_id)["captcha_verified"] = True
    bot.answer_callback_query(call.id, "✅ تم التحقق بنجاح")

    try:
        bot.delete_message(call.message.chat.id, call.message.message_id)
    except Exception:
        pass

    if not guard_user(call.message):
        return

    user = get_user(user_id)
    bot.send_message(
        call.message.chat.id,
        "✨ <b>أهلاً بك في Flash Number</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🆔 معرفك: <code>{user_id}</code>\n"
        f"💰 رصيدك: <b>${user['balance']:.2f}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "اختر القسم المطلوب:",
        reply_markup=main_menu(user_id)
    )


@bot.message_handler(func=lambda m: m.text == "👤 حسابي")
def my_account(message):
    if not guard_user(message):
        return

    user_id = message.from_user.id
    user = get_user(user_id)

    bot.send_message(
        message.chat.id,
        "👤 <b>معلومات حسابك</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🆔 الآيدي: <code>{user_id}</code>\n"
        f"💰 الرصيد: <b>${user['balance']:.2f}</b>\n"
        f"⭐ الاشتراكات: {len(user.get('subscriptions', []))}"
    )


# ==============================
# عرض الأقسام وجميع الخدمات
# ==============================

def show_services_page(chat_id, message_id, cat_idx, page=0):
    if not 0 <= cat_idx < len(CATEGORIES):
        return

    category_text = CATEGORIES[cat_idx]
    data = get_cached_services(allow_live_fetch=False)

    if not isinstance(data, list):
        bot.edit_message_text(
            "⏳ جاري تحميل الخدمات، حاول بعد ثوانٍ.",
            chat_id,
            message_id
        )
        return

    filtered = [
        item for item in data
        if isinstance(item, dict) and matches_category(item, category_text)
    ]

    unique = {}
    for item in filtered:
        service_id = item.get("service", item.get("id"))
        if service_id is None:
            continue
        try:
            price = parse_price(item.get("price", 0))
        except (ValueError, TypeError):
            continue
        if price <= 0:
            continue
        unique[str(service_id)] = item

    services = list(unique.values())

    if not services:
        bot.edit_message_text(
            f"📭 لا توجد خدمات في قسم:\n{category_text}",
            chat_id,
            message_id
        )
        return

    total = len(services)
    total_pages = (total + MAX_BUTTONS - 1) // MAX_BUTTONS

    if page < 0 or page >= total_pages:
        return

    start_idx = page * MAX_BUTTONS
    page_services = services[start_idx:start_idx + MAX_BUTTONS]

    kb = types.InlineKeyboardMarkup(row_width=1)

    for item in page_services:
        service_id = str(item.get("service", item.get("id")))
        callback = f"buy|{cat_idx}|{service_id}"
        if len(callback.encode("utf-8")) > 64:
            continue

        base_price = parse_price(item["price"])
        final_price = calc_price(base_price, category_text)
        name = format_short_name(item.get("name", "خدمة"), 40)

        kb.add(
            types.InlineKeyboardButton(
                f"{name} — ${final_price:.2f}",
                callback_data=callback
            )
        )

    navigation = []
    if page > 0:
        navigation.append(
            types.InlineKeyboardButton(
                "⬅️ السابق",
                callback_data=f"svcpg|{cat_idx}|{page - 1}"
            )
        )
    if page + 1 < total_pages:
        navigation.append(
            types.InlineKeyboardButton(
                "التالي ➡️",
                callback_data=f"svcpg|{cat_idx}|{page + 1}"
            )
        )

    if navigation:
        kb.row(*navigation)

    bot.edit_message_text(
        f"📌 <b>{category_text}</b>\n"
        f"🛒 عدد الخدمات: {total}\n"
        f"📄 الصفحة: {page + 1} من {total_pages}\n\n"
        "اختر الخدمة المطلوبة:",
        chat_id,
        message_id,
        reply_markup=kb
    )


def show_all_services_page(chat_id, message_id, page=0):
    services = get_all_valid_services(include_free=True)
    if not services:
        bot.edit_message_text(
            "⏳ لا توجد خدمات في الكاش حاليًا. اضغط على «🔄 تحديث كاش الخدمات» أولاً.",
            chat_id,
            message_id
        )
        return

    total = len(services)
    total_pages = (total + ALL_SERVICES_PAGE_SIZE - 1) // ALL_SERVICES_PAGE_SIZE
    if page < 0 or page >= total_pages:
        return

    start_idx = page * ALL_SERVICES_PAGE_SIZE
    chunk = services[start_idx:start_idx + ALL_SERVICES_PAGE_SIZE]

    lines = [
        f"📋 <b>جميع الخدمات</b> ({total} خدمة)",
        f"📄 الصفحة: <b>{page + 1}</b> من <b>{total_pages}</b>",
        "━━━━━━━━━━━━━━━━━━"
    ]

    for idx, item in enumerate(chunk, start=start_idx + 1):
        sid = item.get("service", item.get("id"))
        name = format_short_name(item.get("name", "خدمة"), 50)
        try:
            base_price = parse_price(item.get("price", 0))
        except (ValueError, TypeError):
            base_price = 0.0
        final_price = calc_price(base_price, "")
        lines.append(f"{idx}. <code>[{sid}]</code> {name} — <b>${final_price:.2f}</b>")

    kb = types.InlineKeyboardMarkup(row_width=2)
    nav = []
    if page > 0:
        nav.append(
            types.InlineKeyboardButton("⬅️ السابق", callback_data=f"allsvc|{page - 1}")
        )
    if page + 1 < total_pages:
        nav.append(
            types.InlineKeyboardButton("التالي ➡️", callback_data=f"allsvc|{page + 1}")
        )
    if nav:
        kb.row(*nav)

    bot.edit_message_text(
        "\n".join(lines),
        chat_id,
        message_id,
        reply_markup=kb
    )


@bot.message_handler(commands=["allservices"])
@bot.message_handler(func=lambda m: m.text == ALL_SERVICES_CAT)
def all_services_handler(message):
    if not guard_user(message):
        return

    wait = bot.send_message(message.chat.id, "⏳ جاري تجهيز جميع الخدمات...")
    if not get_all_valid_services(include_free=True):
        threading.Thread(
            target=lambda: get_cached_services(force_refresh=True, allow_live_fetch=True),
            daemon=True
        ).start()
        bot.edit_message_text(
            "🔄 جاري جلب الخدمات من المزود... أعد المحاولة بعد ثوانٍ.",
            message.chat.id,
            wait.message_id
        )
        return

    show_all_services_page(message.chat.id, wait.message_id, 0)


@bot.callback_query_handler(func=lambda call: call.data.startswith("allsvc|"))
def all_services_pagination(call):
    try:
        page = int(call.data.split("|", 1)[1])
    except ValueError:
        bot.answer_callback_query(call.id)
        return

    bot.answer_callback_query(call.id)
    show_all_services_page(call.message.chat.id, call.message.message_id, page)


@bot.message_handler(commands=["raw5"])
def raw_five_services(message):
    if not is_admin(message.from_user.id):
        return

    data = get_cached_services(allow_live_fetch=False)
    if not isinstance(data, list) or not data:
        bot.reply_to(message, "الكاش فارغ أو ليس قائمة.")
        return

    preview = []
    for item in data[:5]:
        preview.append(str(item)[:350])

    bot.send_message(message.chat.id, "\n\n".join(preview))


@bot.message_handler(commands=["dump_services"])
def dump_all_services(message):
    if not is_admin(message.from_user.id):
        return

    services = get_all_valid_services(include_free=True)
    if not services:
        bot.reply_to(message, "لا توجد خدمات في الكاش.")
        return

    batch_size = 25
    for i in range(0, len(services), batch_size):
        batch = services[i:i + batch_size]
        lines = []
        for idx, item in enumerate(batch, start=i + 1):
            sid = item.get("service", item.get("id"))
            name = item.get("name", "")
            cat = item.get("category", "")
            price = item.get("price", "")
            lines.append(f"{idx}. [{sid}] {name} | {cat} | ${price}")
        bot.send_message(message.chat.id, "\n".join(lines))
        time.sleep(0.4)


@bot.message_handler(func=lambda m: m.text in CATEGORIES)
def category_handler(message):
    if not guard_user(message):
        return

    cat_idx = CATEGORIES.index(message.text)
    wait = bot.send_message(message.chat.id, "⏳ جاري تحميل الخدمات...")
    data = get_cached_services(allow_live_fetch=False)

    if not isinstance(data, list):
        threading.Thread(
            target=lambda: get_cached_services(force_refresh=True, allow_live_fetch=True),
            daemon=True
        ).start()

        bot.edit_message_text(
            "🔄 جاري تحديث الخدمات في الخلفية.\nاضغط على القسم مرة أخرى بعد ثوانٍ.",
            message.chat.id,
            wait.message_id
        )
        return

    show_services_page(message.chat.id, wait.message_id, cat_idx, 0)


@bot.callback_query_handler(func=lambda call: call.data.startswith("svcpg|"))
def services_pagination(call):
    parts = call.data.split("|")
    if len(parts) != 3:
        bot.answer_callback_query(call.id)
        return

    try:
        cat_idx = int(parts[1])
        page = int(parts[2])
    except ValueError:
        bot.answer_callback_query(call.id, "بيانات غير صحيحة", show_alert=True)
        return

    bot.answer_callback_query(call.id)
    show_services_page(call.message.chat.id, call.message.message_id, cat_idx, page)


# ==============================
# تنفيذ الطلبات والشراء
# ==============================

def _order_actions_keyboard(order_id):
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        types.InlineKeyboardButton(
            "🔄 تحديث الحالة",
            callback_data=f"ord_st|{order_id}"
        )
    )
    return kb


def _execute_order(
    chat_id,
    message_id,
    from_user,
    service_id,
    service_name,
    category_text,
    price,
    input_value=None,
    input_mode=None,
    quantity=1
):
    user = get_user(from_user.id)

    if is_banned(from_user.id):
        return

    if user["balance"] < price:
        bot.send_message(
            chat_id,
            "❌ <b>رصيدك غير كافٍ</b>\n"
            f"المتاح: ${user['balance']:.2f}\n"
            f"المطلوب: ${price:.2f}"
        )
        return

    params = {
        "service": service_id,
        "quantity": quantity,
        "external_id": uuid.uuid4().hex[:16]
    }

    if input_value and input_mode == "link":
        params["link"] = input_value
    elif input_value and input_mode == "username":
        params["username"] = input_value
    elif input_value and input_mode == "player_id":
        params["player_id"] = input_value

    api_res = call_api("add", params)

    if not isinstance(api_res, dict):
        bot.send_message(chat_id, "⚠️ لم يتم تنفيذ الطلب. لم يتم خصم رصيدك.")
        return

    if api_res.get("error") or not api_res.get("order"):
        error = api_res.get("error", "تعذر تنفيذ الطلب من المزود")
        bot.send_message(chat_id, f"⚠️ {error}\n💰 رصيدك لم يتغير.")
        return

    user["balance"] = round(user["balance"] - price, 2)
    order_id = api_res["order"]

    orders_meta[str(order_id)] = {
        "user_id": from_user.id,
        "service_name": service_name,
        "price": price
    }

    status = api_res.get("status", "قيد المعالجة")
    text = (
        "✅ <b>تم تسجيل طلبك بنجاح</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🛒 الخدمة: <b>{service_name}</b>\n"
        f"🆔 رقم الطلب: <code>#{order_id}</code>\n"
        f"📊 الحالة: <b>{status}</b>\n"
        f"💵 المبلغ: <b>${price:.2f}</b>\n"
        f"💰 الرصيد المتبقي: <b>${user['balance']:.2f}</b>"
    )

    try:
        bot.edit_message_text(
            text,
            chat_id,
            message_id,
            reply_markup=_order_actions_keyboard(order_id)
        )
    except Exception:
        bot.send_message(
            chat_id,
            text,
            reply_markup=_order_actions_keyboard(order_id)
        )


@bot.callback_query_handler(func=lambda call: call.data.startswith("buy|"))
def handle_purchase(call):
    user_id = call.from_user.id
    user = get_user(user_id)

    if user.get("banned"):
        bot.answer_callback_query(call.id, "حسابك محظور", show_alert=True)
        return

    parts = call.data.split("|", 2)
    if len(parts) != 3:
        bot.answer_callback_query(call.id, "بيانات غير صحيحة", show_alert=True)
        return

    try:
        cat_idx = int(parts[1])
        category_text = CATEGORIES[cat_idx]
    except (ValueError, IndexError):
        bot.answer_callback_query(call.id, "القسم غير صحيح", show_alert=True)
        return

    service_id = parts[2]
    cached = get_cached_services(allow_live_fetch=False)

    if not isinstance(cached, list):
        bot.answer_callback_query(call.id, "الخدمات غير متاحة حاليًا", show_alert=True)
        return

    target = next(
        (
            item for item in cached
            if isinstance(item, dict)
            and str(item.get("service", item.get("id"))) == str(service_id)
        ),
        None
    )

    if not target:
        bot.answer_callback_query(call.id, "الخدمة غير موجودة. حدّث القائمة.", show_alert=True)
        return

    if not matches_category(target, category_text):
        bot.answer_callback_query(call.id, "الخدمة لا تتبع هذا القسم", show_alert=True)
        return

    try:
        base_price = parse_price(target.get("price", 0))
    except (ValueError, TypeError):
        bot.answer_callback_query(call.id, "سعر الخدمة غير صالح", show_alert=True)
        return

    if base_price <= 0:
        bot.answer_callback_query(call.id, "سعر الخدمة غير صالح", show_alert=True)
        return

    price = calc_price(base_price, category_text)
    service_name = str(target.get("name", f"خدمة {service_id}"))

    if user["balance"] < price:
        bot.answer_callback_query(
            call.id,
            f"رصيدك غير كافٍ. المطلوب ${price:.2f}",
            show_alert=True
        )
        return

    input_mode = detect_input_mode(category_text, service_name)

    if input_mode:
        prompts = {
            "username": "أرسل يوزر المستلم، مثال: @username",
            "link": "أرسل رابط المنشور أو القناة المطلوب تنفيذ الخدمة عليها",
            "player_id": "أرسل Player ID الخاص بالحساب"
        }

        bot.answer_callback_query(call.id, "أرسل البيانات المطلوبة")
        prompt = bot.edit_message_text(
            f"🛒 <b>{service_name}</b>\n"
            f"💵 السعر: <b>${price:.2f}</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"{prompts[input_mode]}",
            call.message.chat.id,
            call.message.message_id
        )

        pending_deposits.pop(user_id, None)
        awaiting_input[user_id] = {
            "service_id": service_id,
            "service_name": service_name,
            "category_text": category_text,
            "price": price,
            "mode": input_mode,
            "prompt_msg_id": prompt.message_id
        }
        return

    bot.answer_callback_query(call.id, "جاري تنفيذ الطلب...")
    _execute_order(
        chat_id=call.message.chat.id,
        message_id=call.message.message_id,
        from_user=call.from_user,
        service_id=service_id,
        service_name=service_name,
        category_text=category_text,
        price=price,
        quantity=1
    )


@bot.message_handler(func=lambda m: m.from_user.id in awaiting_input)
def handle_custom_order_input(message):
    user_id = message.from_user.id
    ctx = awaiting_input.pop(user_id, None)

    if not ctx or is_banned(user_id):
        return

    value = (message.text or "").strip()
    if not value:
        bot.reply_to(message, "❌ أرسل قيمة صحيحة.")
        return

    if ctx["mode"] == "username":
        value = value.lstrip("@")
        if not value:
            bot.reply_to(message, "❌ اليوزر غير صحيح.")
            return
        value = "@" + value

    _execute_order(
        chat_id=message.chat.id,
        message_id=ctx["prompt_msg_id"],
        from_user=message.from_user,
        service_id=ctx["service_id"],
        service_name=ctx["service_name"],
        category_text=ctx["category_text"],
        price=ctx["price"],
        input_value=value,
        input_mode=ctx["mode"],
        quantity=1
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("ord_st|"))
def handle_order_status(call):
    parts = call.data.split("|", 1)
    if len(parts) != 2:
        bot.answer_callback_query(call.id)
        return

    order_id = parts[1]
    bot.answer_callback_query(call.id, "جاري تحديث الحالة...")
    result = call_api("status", {"order": order_id})

    if isinstance(result, dict):
        status = result.get("status", result)
        bot.send_message(
            call.message.chat.id,
            f"📊 <b>حالة الطلب #{order_id}</b>\n<code>{status}</code>"
        )
    else:
        bot.send_message(call.message.chat.id, "⚠️ تعذر جلب حالة الطلب.")


# ==============================
# شحن الرصيد
# ==============================

@bot.message_handler(func=lambda message: message.text in ["💰 شحن الرصيد", "💳 شحن الرصيد"])
def deposit_menu(message):
    if not guard_user(message):
        return

    kb = types.InlineKeyboardMarkup(row_width=1)
    for key, name in PAYMENT_METHODS.items():
        kb.add(types.InlineKeyboardButton(name, callback_data=f"deposit_method|{key}"))

    bot.send_message(
        message.chat.id,
        "💰 <b>شحن الرصيد</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "اختر وسيلة الدفع:",
        reply_markup=kb
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("deposit_method|"))
def choose_deposit_method(call):
    method = call.data.split("|", 1)[1]

    if method not in PAYMENT_METHODS:
        bot.answer_callback_query(call.id, "وسيلة دفع غير صحيحة", show_alert=True)
        return

    if is_banned(call.from_user.id):
        bot.answer_callback_query(call.id, "حسابك محظور")
        return

    awaiting_input.pop(call.from_user.id, None)
    pending_deposits[call.from_user.id] = {"method": method, "step": "amount"}

    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        f"💳 الوسيلة: {PAYMENT_METHODS[method]}\n\n"
        f"💵 أرسل مبلغ الشحن بالدولار (الحد الأدنى ${MIN_DEPOSIT:.2f})."
    )


@bot.message_handler(
    func=lambda message: message.from_user.id in pending_deposits
    and pending_deposits[message.from_user.id].get("step") == "amount"
)
def receive_deposit_amount(message):
    if is_banned(message.from_user.id):
        return

    raw_text = (message.text or "").strip()
    try:
        amount = float(raw_text)
    except ValueError:
        bot.reply_to(message, "❌ أرسل مبلغًا رقميًا صحيحًا.")
        return

    if amount < MIN_DEPOSIT or amount > 10000:
        bot.reply_to(message, f"❌ المبلغ يجب أن يكون بين ${MIN_DEPOSIT:.2f} و $10000.")
        return

    deposit = pending_deposits[message.from_user.id]
    deposit["amount"] = round(amount, 2)
    deposit["step"] = "proof"
    method = deposit["method"]

    bot.send_message(
        message.chat.id,
        "💳 <b>بيانات التحويل</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"الطريقة: {PAYMENT_METHODS[method]}\n"
        f"العنوان:\n<code>{PAYMENT_DETAILS[method]}</code>\n\n"
        f"💵 المبلغ المطلوب: <b>${amount:.2f}</b>\n\n"
        "بعد التحويل أرسل صورة إثبات الدفع."
    )


@bot.message_handler(
    content_types=["photo"],
    func=lambda message: message.from_user.id in pending_deposits
    and pending_deposits[message.from_user.id].get("step") == "proof"
)
def receive_deposit_proof(message):
    user_id = message.from_user.id
    if is_banned(user_id):
        return

    deposit = pending_deposits.pop(user_id, None)
    if not deposit:
        return

    deposit_id = uuid.uuid4().hex[:10]
    deposits[deposit_id] = {
        "id": deposit_id,
        "user_id": user_id,
        "amount": deposit["amount"],
        "method": deposit["method"],
        "status": "pending",
        "photo_id": message.photo[-1].file_id
    }

    bot.send_message(
        message.chat.id,
        "✅ تم استلام إثبات الدفع.\n"
        f"🆔 رقم العملية: <code>{deposit_id}</code>\n"
        "⏳ انتظر مراجعة الإدارة."
    )

    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("✅ قبول", callback_data=f"dep_accept|{deposit_id}"),
        types.InlineKeyboardButton("❌ رفض", callback_data=f"dep_reject|{deposit_id}")
    )

    bot.send_photo(
        ADMIN_ID,
        deposits[deposit_id]["photo_id"],
        caption=(
            "💰 <b>طلب شحن جديد</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"🆔 العملية: <code>{deposit_id}</code>\n"
            f"👤 المستخدم: <code>{user_id}</code>\n"
            f"💵 المبلغ: ${deposit['amount']:.2f}\n"
            f"💳 الطريقة: {PAYMENT_METHODS[deposit['method']]}"
        ),
        reply_markup=kb
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("dep_accept|"))
def accept_deposit(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "غير مسموح", show_alert=True)
        return

    deposit_id = call.data.split("|", 1)[1]
    deposit = deposits.get(deposit_id)

    if not deposit or deposit["status"] != "pending":
        bot.answer_callback_query(call.id, "تمت مراجعة الطلب بالفعل", show_alert=True)
        return

    user = get_user(deposit["user_id"])
    user["balance"] = round(user["balance"] + deposit["amount"], 2)
    deposit["status"] = "approved"

    bot.answer_callback_query(call.id, "تم قبول الشحن")
    bot.edit_message_caption(
        "✅ <b>تم قبول طلب الشحن</b>\n"
        f"🆔 العملية: <code>{deposit_id}</code>\n"
        f"👤 المستخدم: <code>{deposit['user_id']}</code>\n"
        f"💵 المبلغ: ${deposit['amount']:.2f}",
        call.message.chat.id,
        call.message.message_id
    )

    try:
        bot.send_message(
            deposit["user_id"],
            "✅ تم إضافة الرصيد إلى حسابك.\n"
            f"💵 المبلغ: ${deposit['amount']:.2f}\n"
            f"💰 رصيدك الحالي: ${user['balance']:.2f}"
        )
    except Exception as e:
        print(f"User notify error: {e}", flush=True)

    try:
        bot.send_message(
            ACTIVATIONS_CHANNEL,
            "✅ <b>تم تأكيد شحن رصيد جديد</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"🆔 العملية: <code>{deposit_id}</code>\n"
            f"👤 المستخدم: <code>{deposit['user_id']}</code>\n"
            f"💵 المبلغ: <b>${deposit['amount']:.2f}</b>\n"
            f"💳 الوسيلة: {PAYMENT_METHODS[deposit['method']]}"
        )
    except Exception as e:
        print(f"Activations channel send error: {e}", flush=True)


@bot.callback_query_handler(func=lambda call: call.data.startswith("dep_reject|"))
def reject_deposit(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "غير مسموح", show_alert=True)
        return

    deposit_id = call.data.split("|", 1)[1]
    deposit = deposits.get(deposit_id)

    if not deposit or deposit["status"] != "pending":
        bot.answer_callback_query(call.id, "تمت مراجعة الطلب بالفعل", show_alert=True)
        return

    deposit["status"] = "rejected"
    bot.answer_callback_query(call.id, "تم رفض الطلب")
    bot.edit_message_caption(
        "❌ <b>تم رفض طلب الشحن</b>\n"
        f"🆔 العملية: <code>{deposit_id}</code>\n"
        f"👤 المستخدم: <code>{deposit['user_id']}</code>",
        call.message.chat.id,
        call.message.message_id
    )

    try:
        bot.send_message(
            deposit["user_id"],
            "❌ تم رفض طلب الشحن.\nتواصل مع الإدارة للاستفسار."
        )
    except Exception:
        pass


# ==============================
# لوحة الإدارة وأوامرها
# ==============================

@bot.message_handler(func=lambda m: m.text == "🛠 لوحة الإدارة" and is_admin(m.from_user.id))
def open_admin_panel(message):
    admin_state.pop(message.from_user.id, None)
    bot.send_message(
        message.chat.id,
        "🛠 <b>لوحة تحكم الإدارة</b>",
        reply_markup=admin_menu()
    )


@bot.message_handler(func=lambda m: m.text == "🔙 القائمة الرئيسية")
def back_to_main(message):
    admin_state.pop(message.from_user.id, None)
    bot.send_message(
        message.chat.id,
        "🏠 القائمة الرئيسية:",
        reply_markup=main_menu(message.from_user.id)
    )


@bot.message_handler(func=lambda m: m.text == "💰 رصيد المزود" and is_admin(m.from_user.id))
def provider_balance(message):
    res = call_api("balance")
    if isinstance(res, dict) and not res.get("error"):
        bal = res.get("balance", res)
        currency = res.get("currency", "USD")
        bot.send_message(message.chat.id, f"💰 رصيد المزود الحالي: <b>{bal} {currency}</b>")
    else:
        bot.send_message(message.chat.id, f"⚠️ تعذر جلب رصيد المزود: {res.get('error', '')}")


@bot.message_handler(func=lambda m: m.text == "🔄 تحديث كاش الخدمات" and is_admin(m.from_user.id))
def refresh_services_cache(message):
    wait = bot.send_message(message.chat.id, "⏳ جاري تحديث قائمة الخدمات...")
    data = get_cached_services(force_refresh=True, allow_live_fetch=True)
    if isinstance(data, list):
        bot.edit_message_text(
            f"✅ تم تحديث الخدمات بنجاح ({len(data)} خدمة).",
            message.chat.id,
            wait.message_id
        )
    else:
        bot.edit_message_text(
            "⚠️ فشل تحديث الخدمات من المزود.",
            message.chat.id,
            wait.message_id
        )


@bot.message_handler(
    func=lambda m: is_admin(m.from_user.id) and m.text in [
        "➕ إضافة رصيد",
        "➖ خصم رصيد",
        "📣 رسالة للمستخدمين",
        "🔍 بيانات مستخدم",
        "➕ إضافة قناة إجبارية",
        "🗑 حذف قناة إجبارية",
        "🚫 حظر مستخدم",
        "✅ إلغاء حظر مستخدم",
    ]
)
def admin_prompt_action(message):
    prompts = {
        "➕ إضافة رصيد": ("addbalance", "أرسل: <code>USER_ID AMOUNT</code>\nمثال: <code>123456789 5</code>"),
        "➖ خصم رصيد": ("removebalance", "أرسل: <code>USER_ID AMOUNT</code>\nمثال: <code>123456789 2</code>"),
        "📣 رسالة للمستخدمين": ("broadcast", "أرسل نص الرسالة الجماعية:"),
        "🔍 بيانات مستخدم": ("userinfo", "أرسل آيدي المستخدم (USER_ID):"),
        "➕ إضافة قناة إجبارية": ("addchannel", "أرسل معرف القناة، مثال: <code>@channel</code>"),
        "🗑 حذف قناة إجبارية": ("delchannel", "أرسل معرف القناة المراد حذفها:"),
        "🚫 حظر مستخدم": ("ban", "أرسل آيدي المستخدم لحظره:"),
        "✅ إلغاء حظر مستخدم": ("unban", "أرسل آيدي المستخدم لإلغاء الحظر:"),
    }
    action, prompt_text = prompts[message.text]
    admin_state[message.from_user.id] = action
    bot.send_message(message.chat.id, prompt_text)


@bot.message_handler(func=lambda m: is_admin(m.from_user.id) and m.from_user.id in admin_state)
def handle_admin_state_input(message):
    action = admin_state.pop(message.from_user.id, None)
    text = (message.text or "").strip()
    if not action or not text:
        return

    if action == "addbalance":
        parts = text.split()
        if len(parts) != 2:
            bot.reply_to(message, "❌ الصيغة: USER_ID AMOUNT")
            return
        try:
            uid, amt = int(parts[0]), float(parts[1])
            if amt <= 0:
                raise ValueError
        except ValueError:
            bot.reply_to(message, "❌ بيانات غير صحيحة.")
            return
        user = get_user(uid)
        user["balance"] = round(user["balance"] + amt, 2)
        bot.send_message(message.chat.id, f"✅ تمت إضافة ${amt:.2f} إلى <code>{uid}</code>. الرصيد: ${user['balance']:.2f}")
        try:
            bot.send_message(uid, f"🎉 تم إضافة ${amt:.2f} إلى حسابك.\n💰 رصيدك الحالي: ${user['balance']:.2f}")
        except Exception:
            pass

    elif action == "removebalance":
        parts = text.split()
        if len(parts) != 2:
            bot.reply_to(message, "❌ الصيغة: USER_ID AMOUNT")
            return
        try:
            uid, amt = int(parts[0]), float(parts[1])
            if amt <= 0:
                raise ValueError
        except ValueError:
            bot.reply_to(message, "❌ بيانات غير صحيحة.")
            return
        user = get_user(uid)
        if user["balance"] < amt:
            bot.reply_to(message, "❌ رصيد المستخدم أقل من المبلغ.")
            return
        user["balance"] = round(user["balance"] - amt, 2)
        bot.send_message(message.chat.id, f"✅ تم خصم ${amt:.2f} من <code>{uid}</code>. المتبقي: ${user['balance']:.2f}")

    elif action == "broadcast":
        sent, failed = 0, 0
        for uid, u in list(users_db.items()):
            if u.get("banned"):
                continue
            try:
                bot.send_message(int(uid), text)
                sent += 1
            except Exception:
                failed += 1
        bot.send_message(message.chat.id, f"📢 تم الإرسال: {sent} | فشل: {failed}")

    elif action == "userinfo":
        if not text.isdigit():
            bot.reply_to(message, "❌ أرسل آيدي رقمي صحيح.")
            return
        uid = int(text)
        user = get_user(uid)
        status = "🚫 محظور" if user.get("banned") else "🟢 نشط"
        bot.send_message(
            message.chat.id,
            f"👤 <b>بيانات المستخدم</b>\n"
            f"🆔 ID: <code>{uid}</code>\n"
            f"💰 الرصيد: <b>${user['balance']:.2f}</b>\n"
            f"📌 الحالة: {status}"
        )

    elif action == "addchannel":
        ch = text if text.startswith("@") else f"@{text}"
        if ch not in mandatory_channels:
            mandatory_channels.append(ch)
        bot.send_message(message.chat.id, f"✅ تم إضافة القناة: {ch}")

    elif action == "delchannel":
        ch = text if text.startswith("@") else f"@{text}"
        if ch in mandatory_channels:
            mandatory_channels.remove(ch)
            bot.send_message(message.chat.id, f"🗑 تم حذف القناة: {ch}")
        else:
            bot.send_message(message.chat.id, "⚠️ القناة غير موجودة في القائمة.")

    elif action == "ban":
        if not text.isdigit() or int(text) == ADMIN_ID:
            bot.reply_to(message, "❌ آيدي غير صالح.")
            return
        uid = int(text)
        get_user(uid)["banned"] = True
        bot.send_message(message.chat.id, f"🚫 تم حظر <code>{uid}</code>")

    elif action == "unban":
        if not text.isdigit():
            bot.reply_to(message, "❌ آيدي غير صالح.")
            return
        uid = int(text)
        get_user(uid)["banned"] = False
        bot.send_message(message.chat.id, f"✅ تم إلغاء حظر <code>{uid}</code>")


@bot.message_handler(commands=["stats"])
@bot.message_handler(func=lambda m: m.text == "📊 الإحصائيات" and is_admin(m.from_user.id))
def bot_statistics(message):
    if not is_admin(message.from_user.id):
        return

    total_users = len(users_db)
    banned_users = sum(1 for u in users_db.values() if u.get("banned"))
    active_users = total_users - banned_users
    total_balance = sum(float(u.get("balance", 0)) for u in users_db.values())

    pending_count = sum(1 for d in deposits.values() if d.get("status") == "pending")
    approved_count = sum(1 for d in deposits.values() if d.get("status") == "approved")
    rejected_count = sum(1 for d in deposits.values() if d.get("status") == "rejected")
    total_deposits = sum(
        float(d.get("amount", 0)) for d in deposits.values() if d.get("status") == "approved"
    )

    bot.send_message(
        message.chat.id,
        "📊 <b>إحصائيات Flash Number</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"👥 إجمالي المستخدمين: <b>{total_users}</b>\n"
        f"🟢 النشطون: <b>{active_users}</b>\n"
        f"🚫 المحظورون: <b>{banned_users}</b>\n"
        f"💰 أرصدة المستخدمين: <b>${total_balance:.2f}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"⏳ شحن معلق: <b>{pending_count}</b>\n"
        f"✅ شحن مقبول: <b>{approved_count}</b>\n"
        f"❌ شحن مرفوض: <b>{rejected_count}</b>\n"
        f"💵 إجمالي الشحن المقبول: <b>${total_deposits:.2f}</b>"
    )


@bot.message_handler(commands=["pending"])
@bot.message_handler(func=lambda m: m.text == "⏳ طلبات الشحن" and is_admin(m.from_user.id))
def show_pending_deposits(message):
    if not is_admin(message.from_user.id):
        return

    pending = [item for item in deposits.values() if item.get("status") == "pending"]
    if not pending:
        bot.send_message(message.chat.id, "✅ لا توجد طلبات شحن معلقة.")
        return

    for item in pending:
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(
            types.InlineKeyboardButton("✅ قبول", callback_data=f"dep_accept|{item['id']}"),
            types.InlineKeyboardButton("❌ رفض", callback_data=f"dep_reject|{item['id']}")
        )
        bot.send_photo(
            message.chat.id,
            item["photo_id"],
            caption=(
                "💰 <b>طلب شحن معلق</b>\n"
                "━━━━━━━━━━━━━━━━━━\n"
                f"🆔 العملية: <code>{item['id']}</code>\n"
                f"👤 المستخدم: <code>{item['user_id']}</code>\n"
                f"💵 المبلغ: <b>${item['amount']:.2f}</b>\n"
                f"💳 الوسيلة: {PAYMENT_METHODS[item['method']]}"
            ),
            reply_markup=kb
        )


# ==============================
# تشغيل البوت (دائمًا في نهاية الملف)
# ==============================

def start_bot():
    print("Flash Number Bot Started...", flush=True)
    threading.Thread(target=_background_cache_loop, daemon=True).start()

    while True:
        try:
            bot.infinity_polling(
                skip_pending=True,
                timeout=30,
                long_polling_timeout=30
            )
        except Exception as error:
            print("Bot Error:", error, flush=True)
            time.sleep(5)


if __name__ == "__main__":
    start_bot()
