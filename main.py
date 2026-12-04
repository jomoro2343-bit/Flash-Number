import os
import threading
import time
import uuid
import telebot
from telebot import types
import requests

BOT_TOKEN = os.getenv(
    "BOT_TOKEN", "9293423863:AAGkfmurKfw0M-LT-rN4R_qc3j8AAGDrhvQ"
).strip()
API_URL = os.getenv(
    "NUMBERS_API_URL", "https://tg-store-bot-production.up.railway.app/api/v2"
).strip()
API_KEY = os.getenv("NUMBERS_API_KEY", "").strip()

ADMIN_ID = 9039181421

# قنوات الاشتراك الإجباري وقناة الإشعارات / التفعيلات
MAIN_CHANNEL = "@Flash_number22"
ACTIVATIONS_CHANNEL = "@flash_number223"
FREE_MONEY_CHANNEL = "@freemoney2223"

mandatory_channels = [
    MAIN_CHANNEL,
    ACTIVATIONS_CHANNEL,
    FREE_MONEY_CHANNEL,
]

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

users_db = {}                  # {user_id: {"balance": 0.0, "banned": False, "subscriptions": []}}
pending_deposits = {}          # {req_id: {"user_id": int, "method": str, "proof_text": str, "photo_id": str | None, "status": str}}
admin_awaiting_amount = {}     # {admin_id: req_id}
awaiting_input = {}            # {user_id: dict}
orders_meta = {}               # {str(order_id): {"user": types.User, "service_name": str, "price": float}}
notified_completed_orders = set()

# كاش مؤقت للخدمات (600 ثانية = 10 دقائق)
services_cache = {"data": None, "timestamp": 0}
CACHE_TTL = 600
_cache_lock = threading.Lock()
MAX_BUTTONS = 15

MIN_DEPOSIT = 0.05

# لو عايز السعر يظهر كما هو من الـ API بالضبط، خلّي ADD_PROFIT = False
# ولو عايز تضيف هامش ربح فوق السعر الحقيقي، خلّي ADD_PROFIT = True
ADD_PROFIT = False

CATEGORIES = [
    "🛒 حسابات تيليجرام جاهزة",
    "🔑 جلسات تيليجرام",
    "💬 شحن تطبيقات الدردشة",
    "⭐ اشتراكات VIP",
    "🌟 نجوم تيليجرام",
    "🚀 خدمات الرشق",
    "📦 جميع الخدمات",
]

CATEGORY_KEYWORDS = {
    "🛒 حسابات تيليجرام جاهزة": ["account", "ready", "حساب", "جاهز", "number", "رقم", "telegram account"],
    "🔑 جلسات تيليجرام": ["session", "tdata", "string", "جلسة", "جلسات"],
    "💬 شحن تطبيقات الدردشة": ["chat apps", "whatsapp", "bigo", "chamet", "haki", "hawa", "hiya", "likee", "ahlan", "شات", "دردشة", "top-up"],
    "⭐ اشتراكات VIP": ["subscriptions", "vip", "premium", "اشتراك", "اشتراكات", "بريميوم"],
    "🌟 نجوم تيليجرام": ["star", "stars", "نجمة", "نجوم"],
    "🚀 خدمات الرشق": ["followers", "subscribers", "views", "likes", "comments", "reactions", "members", "boost", "رشق"],
    "📦 جميع الخدمات": [],
}

PAYMENT_METHODS = {
    "bybit_uid": {
        "btn": "🟡 Bybit UID",
        "title": "🟡 Bybit UID — تحويل داخلي مجاني",
        "details": (
            "المعرف (UID): <code>592281473</code>\n"
            f"الحد الأدنى للإيداع: <b>{MIN_DEPOSIT:.2f}$</b>"
        ),
    },
    "cwallet": {
        "btn": "💼 Cwallet ID",
        "title": "💼 Cwallet — تحويل داخلي",
        "details": (
            "المعرف (ID): <code>166380039</code>\n"
            f"الحد الأدنى للإيداع: <b>{MIN_DEPOSIT:.2f}$</b>"
        ),
    },
    "faucetpay": {
        "btn": "🚰 FaucetPay",
        "title": "🚰 FaucetPay",
        "details": (
            "اسم المستخدم (Username): <code>joahmed09099</code>\n"
            f"الحد الأدنى للإيداع: <b>{MIN_DEPOSIT:.2f}$</b>"
        ),
    },
    "usdt_bep20": {
        "btn": "💵 USDT (BEP20)",
        "title": "💵 USDT — شبكة BSC (BEP20)",
        "details": (
            "العنوان:\n<code>0x9bd845dfc09625baf27b5cec9395d7d5d8c791ab</code>\n"
            f"الحد الأدنى للإيداع: <b>{MIN_DEPOSIT:.2f} USDT</b>"
        ),
    },
    "usdt_trc20": {
        "btn": "💵 USDT (TRC20)",
        "title": "💵 USDT — شبكة TRON (TRC20)",
        "details": (
            "العنوان:\n<code>TNDfJSPdYxAhWLibJm1bkEgDAkozfh5pyG</code>\n"
            f"الحد الأدنى للإيداع: <b>{MIN_DEPOSIT:.2f} USDT</b>"
        ),
    },
    "usdt_ton": {
        "btn": "💎 USDT (TON)",
        "title": "💎 USDT — شبكة TON",
        "details": (
            "العنوان:\n<code>UQAKVU1GidE5-JXoAhovCbVO-Df_7MuobkIFTuxS_hXOibd7</code>\n"
            f"الحد الأدنى للإيداع: <b>{MIN_DEPOSIT:.2f} USDT</b>"
        ),
    },
    "trx": {
        "btn": "⚡ TRX (TRC20)",
        "title": "⚡ TRX — شبكة TRON (TRC20)",
        "details": (
            "العنوان:\n<code>TNDfJSPdYxAhWLibJm1bkEgDAkozfh5pyG</code>\n"
            f"الحد الأدنى للإيداع: <b>{MIN_DEPOSIT:.2f} TRX</b>"
        ),
    },
    "ltc": {
        "btn": "🪙 Litecoin (LTC)",
        "title": "🪙 Litecoin — شبكة LTC",
        "details": (
            "العنوان:\n<code>LgAGKf5uDuqhCtqKmEuVSZr2fVMC4TRQsz</code>\n"
            f"الحد الأدنى للإيداع: <b>{MIN_DEPOSIT:.2f} LTC</b>"
        ),
    },
    "gram_ton": {
        "btn": "💠 GRAM (TON)",
        "title": "💠 GRAM — شبكة TON",
        "details": (
            "العنوان:\n<code>UQAKVU1GidE5-JXoAhovCbVO-Df_7MuobkIFTuxS_hXOibd7</code>\n"
            f"الحد الأدنى للإيداع: <b>{MIN_DEPOSIT:.2f} GRAM</b>"
        ),
    },
}


def get_user(user_id: int) -> dict:
    if user_id not in users_db:
        users_db[user_id] = {
            "balance": 0.0,
            "banned": False,
            "subscriptions": [],
        }
    return users_db[user_id]


def is_admin(user_id: int) -> bool:
    return user_id == ADMIN_ID


def is_banned(user_id: int) -> bool:
    return get_user(user_id).get("banned", False)


def check_mandatory_sub(user_id: int) -> bool:
    for ch in mandatory_channels:
        if not ch:
            continue
        try:
            member = bot.get_chat_member(ch, user_id)
            if member.status in ["left", "kicked"]:
                return False
        except Exception:
            return False
    return True


def format_price(val: float) -> str:
    if val == 0:
        return "$0.00"
    if val < 0.01:
        return f"${val:.4f}".rstrip("0").rstrip(".")
    return f"${val:.2f}"


def calc_price(base_price: float, category_text: str = "") -> float:
    base = float(base_price)
    if not ADD_PROFIT:
        return round(base, 6)
    if "الرشق" in category_text or "رشق" in category_text:
        return round(base + 0.03, 4)
    if "النجوم" in category_text or "نجوم" in category_text:
        return round(base + 0.07, 4)
    if any(word in category_text for word in ["حساب", "جلسة", "شات", "دردشة"]):
        return round(base + 0.05, 4)
    return round(base + 0.10, 4)


def matches_category(item: dict, category_text: str) -> bool:
    if category_text == "📦 جميع الخدمات":
        return True
    keywords = CATEGORY_KEYWORDS.get(category_text, [])
    if not keywords:
        return True
    haystack = f"{item.get('name', '')} {item.get('category', '')} {item.get('type', '')}".lower()
    return any(kw.lower() in haystack for kw in keywords)


def detect_input_mode(category_text: str, service_name: str):
    low_name = (service_name or "").lower()
    if "النجوم" in category_text or "نجوم" in category_text or "star" in low_name or "premium" in low_name or "vip" in category_text.lower():
        return "username"
    if "الرشق" in category_text or "رشق" in category_text:
        return "link"
    if "شات" in category_text or "دردشة" in category_text or "player id" in low_name or "top-up by id" in low_name:
        return "player_id"
    return None


def format_button_label(name: str, price: float, max_len: int = 34) -> str:
    clean = " ".join(str(name or "خدمة").split())
    price_str = format_price(price)
    suffix = f" — {price_str}"
    allowed_name_len = max(8, max_len - len(suffix))
    if len(clean) > allowed_name_len:
        clean = clean[: allowed_name_len - 1].rstrip() + "…"
    return f"{clean}{suffix}"


def _extract_services_list(raw):
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        for key in ("services", "data", "items", "result"):
            if isinstance(raw.get(key), list):
                return raw[key]
    return None


def call_api(action: str, params: dict = None):
    if not API_KEY:
        print("API Warning: NUMBERS_API_KEY is empty!")
        return {"error": "مفتاح API غير مضبوط (NUMBERS_API_KEY)"}

    payload = {"key": API_KEY, "action": action}
    if params:
        payload.update(params)
    try:
        resp = requests.post(API_URL, data=payload, timeout=12)
        resp.raise_for_status()
        return resp.json()
    except requests.Timeout:
        print(f"API Timeout ({action})")
        return {"error": "انتهت مهلة الاتصال بالسيرفر"}
    except Exception as e:
        print(f"API Error ({action}): {e}")
        return {"error": "السيرفر الخارجي بطيء أو تعذر الاتصال به حالياً"}


def get_cached_services(force_refresh: bool = False, allow_live_fetch: bool = True):
    now = time.time()
    with _cache_lock:
        has_cache = services_cache["data"] is not None
        is_fresh = has_cache and (now - services_cache["timestamp"]) < CACHE_TTL
        if not force_refresh and is_fresh:
            return services_cache["data"]

    if not allow_live_fetch:
        with _cache_lock:
            return services_cache["data"]

    raw = call_api("services")
    parsed = _extract_services_list(raw)

    with _cache_lock:
        if isinstance(parsed, list):
            services_cache["data"] = parsed
            services_cache["timestamp"] = now
            return parsed
        if services_cache["data"] is not None:
            return services_cache["data"]
        return raw


def _background_cache_loop():
    while True:
        try:
            get_cached_services(force_refresh=True, allow_live_fetch=True)
        except Exception as e:
            print(f"Background cache error: {e}")
        time.sleep(CACHE_TTL)


def mask_user_id(user_id: int) -> str:
    s = str(user_id)
    if len(s) <= 4:
        return s
    return f"{s[:3]}***{s[-2:]}"


def notify_admin_new_user(user: types.User):
    if not user or user.id == ADMIN_ID:
        return
    first_name = (user.first_name or "مستخدم").replace("<", "").replace(">", "")
    username_str = f"@{user.username}" if user.username else "لا يوجد"
    text = (
        "🆕 <b>مستخدم جديد انضم إلى البوت!</b>\n\n"
        f"👤 الاسم: <b>{first_name}</b>\n"
        f"🔗 اليوزر: {username_str}\n"
        f"🆔 المعرف (ID): <code>{user.id}</code>\n"
        f"👥 إجمالي المستخدمين: <b>{len(users_db)}</b>"
    )
    try:
        bot.send_message(ADMIN_ID, text)
    except Exception as e:
        print(f"Failed to send new user notification: {e}")


def is_order_completed(status_val) -> bool:
    if not status_val:
        return False
    s = str(status_val).strip().lower()
    return s in {"completed", "complete", "done", "مكتمل", "اكتمل"}


def notify_completed_order(user: types.User, service_name: str, order_id, price: float, extra_info: str = ""):
    if not ACTIVATIONS_CHANNEL:
        return
    order_key = str(order_id)
    if order_key in notified_completed_orders:
        return

    notified_completed_orders.add(order_key)
    masked_id = mask_user_id(user.id)
    first_name = (user.first_name or "مستخدم").replace("<", "").replace(">", "")
    msg_text = (
        "🎉 <b>إشعار طلب مكتمل (Completed)</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"👤 العميل: <b>{first_name}</b> (<code>{masked_id}</code>)\n"
        f"🛒 الخدمة: <b>{service_name}</b>\n"
        f"🆔 رقم الطلب: <code>#{order_id}</code>\n"
        f"💵 القيمة: <b>{format_price(price)}</b>{extra_info}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📢 {MAIN_CHANNEL}"
    )
    try:
        bot.send_message(ACTIVATIONS_CHANNEL, msg_text)
    except Exception as e:
        print(f"Failed to send completed order notification: {e}")


def main_menu(user_id: int) -> types.ReplyKeyboardMarkup:
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(
        types.KeyboardButton("🛒 حسابات تيليجرام جاهزة"),
        types.KeyboardButton("🔑 جلسات تيليجرام"),
    )
    kb.add(
        types.KeyboardButton("💬 شحن تطبيقات الدردشة"),
        types.KeyboardButton("⭐ اشتراكات VIP"),
    )
    kb.add(
        types.KeyboardButton("🌟 نجوم تيليجرام"),
        types.KeyboardButton("🚀 خدمات الرشق"),
    )
    kb.add(
        types.KeyboardButton("📦 جميع الخدمات"),
        types.KeyboardButton("💳 شحن الرصيد"),
    )
    kb.add(types.KeyboardButton("👤 حسابي"))
    if is_admin(user_id):
        kb.add(types.KeyboardButton("🛠 لوحة الإدارة"))
    return kb


def admin_menu() -> types.ReplyKeyboardMarkup:
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(
        types.KeyboardButton("💰 رصيد المزود"),
        types.KeyboardButton("🔄 تحديث كاش الخدمات"),
    )
    kb.add(
        types.KeyboardButton("➕ إضافة رصيد"),
        types.KeyboardButton("➖ خصم رصيد"),
    )
    kb.add(
        types.KeyboardButton("⭐ إضافة اشتراك"),
        types.KeyboardButton("📣 رسالة للمستخدمين"),
    )
    kb.add(
        types.KeyboardButton("➕ إضافة قناة إجبارية"),
        types.KeyboardButton("🗑 حذف قناة إجبارية"),
    )
    kb.add(
        types.KeyboardButton("🚫 حظر مستخدم"),
        types.KeyboardButton("✅ إلغاء حظر مستخدم"),
    )
    kb.add(types.KeyboardButton("🔙 القائمة الرئيسية"))
    return kb


def guard_user(message: types.Message) -> bool:
    user_id = message.from_user.id
    user = get_user(user_id)
    if user.get("banned", False):
        bot.send_message(message.chat.id, "🚫 <b>تم حظر حسابك من استخدام البوت.</b>")
        return False
    if not is_admin(user_id) and not check_mandatory_sub(user_id):
        ch_lines = []
        for idx, ch in enumerate(mandatory_channels, start=1):
            label = ""
            if ch == MAIN_CHANNEL:
                label = " — القناة الرئيسية"
            elif ch == ACTIVATIONS_CHANNEL:
                label = " — قناة الإشعارات"
            elif ch == FREE_MONEY_CHANNEL:
                label = " — ربح مجاني"
            ch_lines.append(f"<b>{idx}.</b> {ch}{label}")
        ch_text = "\n".join(ch_lines) if ch_lines else "يرجى مراجعة الإدارة"
        bot.send_message(
            message.chat.id,
            "🔒 <b>للمتابعة، يرجى الاشتراك في القنوات التالية أولاً:</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"{ch_text}\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "بعد الاشتراك أرسل /start للمتابعة.",
        )
        return False
    return True


def _order_actions_keyboard(order_id, is_account_like: bool = False) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(types.InlineKeyboardButton("🔄 تحديث الحالة (Status)", callback_data=f"ord_st|{order_id}"))
    if is_account_like:
        kb.add(
            types.InlineKeyboardButton("📩 طلب كود جديد", callback_data=f"ord_cd|{order_id}"),
            types.InlineKeyboardButton("🚪 تسجيل خروج (Logout)", callback_data=f"ord_lo|{order_id}"),
        )
    return kb


def _execute_order(
    chat_id: int,
    message_id: int,
    from_user: types.User,
    service_id: str,
    service_name: str,
    category_text: str,
    price: float,
    link_val: str = None,
    quantity: int = 1,
):
    user = get_user(from_user.id)
    if user["balance"] < price:
        bot.send_message(
            chat_id,
            f"❌ <b>رصيدك غير كافٍ</b> (المتوفر: <code>{format_price(user['balance'])}</code> / المطلوب: <code>{format_price(price)}</code>).",
        )
        return

    params = {
        "service": service_id,
        "quantity": quantity,
        "external_id": uuid.uuid4().hex[:16],
    }
    if link_val:
        params["link"] = link_val

    api_res = call_api("add", params)

    if isinstance(api_res, dict) and api_res.get("order") and not api_res.get("error"):
        user["balance"] = round(user["balance"] - price, 4)
        order_id = api_res["order"]

        orders_meta[str(order_id)] = {
            "user": from_user,
            "service_name": service_name,
            "price": price,
        }

        extra_info = ""
        for k in ("status", "phone", "code", "password", "number", "otp", "account", "session", "charge"):
            if api_res.get(k):
                extra_info += f"\n🔑 <b>{k}</b>: <code>{api_res[k]}</code>"

        is_acc = any(w in (category_text + " " + service_name).lower() for w in ["حساب", "جلسة", "account", "session"])
        reply_kb = _order_actions_keyboard(order_id, is_account_like=is_acc)

        msg_body = (
            "✅ <b>تم تسجيل طلبك بنجاح!</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"🛒 الخدمة: <b>{service_name}</b>\n"
            f"🆔 رقم الطلب: <code>#{order_id}</code>{extra_info}\n"
            f"💵 المبلغ المخصوم: <b>{format_price(price)}</b>\n"
            f"💰 رصيدك المتبقي: <b>{format_price(user['balance'])}</b>"
        )
        try:
            bot.edit_message_text(msg_body, chat_id, message_id, reply_markup=reply_kb)
        except Exception:
            bot.send_message(chat_id, msg_body, reply_markup=reply_kb)

        if is_order_completed(api_res.get("status")):
            notify_completed_order(from_user, service_name, order_id, price)
    else:
        err_msg = (
            api_res.get("error", "تعذر تنفيذ الطلب من المزود ولم يتم خصم رصيد.")
            if isinstance(api_res, dict)
            else "تعذر تنفيذ الطلب ولم يتم خصم رصيد."
        )
        bot.send_message(
            chat_id,
            f"⚠️ <b>{err_msg}</b>\n💰 رصيدك لم يتأثر: <b>{format_price(user['balance'])}</b>",
        )


def _handle_custom_order_input(message: types.Message):
    user_id = message.from_user.id
    ctx = awaiting_input.pop(user_id, None)
    if not ctx:
        return
    if is_banned(user_id):
        return

    text_val = (message.text or "").strip()
    if not text_val:
        bot.reply_to(message, "❌ لم يتم استلام قيمة صالحة. أعد المحاولة من القائمة.")
        return

    if ctx["mode"] == "username" and not text_val.startswith("@"):
        text_val = "@" + text_val

    _execute_order(
        chat_id=message.chat.id,
        message_id=ctx["prompt_msg_id"],
        from_user=message.from_user,
        service_id=ctx["service_id"],
        service_name=ctx["service_name"],
        category_text=ctx["category_text"],
        price=ctx["price"],
        link_val=text_val,
        quantity=1,
    )


@bot.message_handler(commands=["start"])
def start(message: types.Message):
    from_user = message.from_user
    user_id = from_user.id
    is_new_user = user_id not in users_db
    user = get_user(user_id)

    if is_new_user:
        notify_admin_new_user(from_user)

    if not guard_user(message):
        return

    bal = user["balance"]
    first_name = (from_user.first_name or "صديقنا").replace("<", "").replace(">", "")
    text = (
        f"✨ <b>أهلاً بك يا {first_name} في Flash Number</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🆔 معرفك: <code>{user_id}</code>\n"
        f"💰 رصيدك الحالي: <b>{format_price(bal)}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "اختر القسم المطلوب من القائمة بالأسفل 👇"
    )
    bot.send_message(message.chat.id, text, reply_markup=main_menu(user_id))


@bot.message_handler(func=lambda m: m.text in CATEGORIES)
def category_handler(message: types.Message):
    if not guard_user(message):
        return

    category_text = message.text or ""
    cat_idx = CATEGORIES.index(category_text)
    wait_msg = bot.send_message(message.chat.id, "⏳ <b>جاري جلب الخدمات الحقيقية من المزود...</b>")

    data = get_cached_services(allow_live_fetch=True)
    if not isinstance(data, list):
        err_detail = data.get("error", "تعذر جلب الخدمات من API") if isinstance(data, dict) else "تعذر جلب الخدمات من API"
        bot.edit_message_text(
            f"⚠️ <b>{err_detail}</b>\nتأكد من ضبط <code>NUMBERS_API_KEY</code> وصحة الاتصال بالسيرفر.",
            message.chat.id,
            wait_msg.message_id,
        )
        return

    filtered = [item for item in data if isinstance(item, dict) and matches_category(item, category_text)]

    kb = types.InlineKeyboardMarkup(row_width=1)
    found = 0
    details_lines = []

    for item in filtered:
        if found >= MAX_BUTTONS:
            break
        try:
            base_price = float(item.get("price", 0))
        except (ValueError, TypeError):
            continue

        raw_name = " ".join(str(item.get("name", "خدمة")).split())
        srv_id = item.get("service", item.get("id"))
        if srv_id is None:
            continue

        final_price = calc_price(base_price, category_text=category_text)
        btn_text = format_button_label(raw_name, final_price, max_len=34)
        cb_data = f"buy|{cat_idx}|{srv_id}"
        if len(cb_data.encode("utf-8")) > 64:
            continue

        kb.add(types.InlineKeyboardButton(btn_text, callback_data=cb_data))
        found += 1

        min_q = item.get("min")
        max_q = item.get("max")
        limits = ""
        if min_q is not None and max_q is not None:
            limits = f" | <code>{min_q}..{max_q}</code>"
        details_lines.append(f"• <b>{raw_name}</b> (#{srv_id}) — <code>{format_price(final_price)}</code>{limits}")

    if found == 0:
        bot.edit_message_text(
            f"📭 <b>لا توجد خدمات متاحة حالياً في قسم {category_text}.</b>",
            message.chat.id,
            wait_msg.message_id,
        )
    else:
        preview_text = "\n".join(details_lines[:6])
        bot.edit_message_text(
            f"📌 <b>الخدمات الحقيقية في ({category_text}):</b>\n"
            f"{preview_text}\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "اختر الخدمة من الأزرار بالأسفل:",
            message.chat.id,
            wait_msg.message_id,
            reply_markup=kb,
        )


@bot.callback_query_handler(func=lambda call: call.data.startswith("buy|"))
def handle_purchase(call: types.CallbackQuery):
    user_id = call.from_user.id
    user = get_user(user_id)
    if user.get("banned", False):
        bot.answer_callback_query(call.id, "🚫 حسابك محظور.", show_alert=True)
        return

    parts = call.data.split("|", 2)
    if len(parts) != 3:
        bot.answer_callback_query(call.id, "بيانات غير صالحة", show_alert=True)
        return

    try:
        cat_idx = int(parts[1])
        category_text = CATEGORIES[cat_idx] if 0 <= cat_idx < len(CATEGORIES) else ""
    except ValueError:
        category_text = ""

    service_id = parts[2]

    with _cache_lock:
        cached = services_cache.get("data")

    target_srv = None
    if isinstance(cached, list):
        for srv in cached:
            if isinstance(srv, dict) and str(srv.get("service", srv.get("id"))) == str(service_id):
                target_srv = srv
                break

    if not target_srv:
        bot.answer_callback_query(call.id, "⚠️ الخدمة غير متاحة حالياً، حدّث القائمة.", show_alert=True)
        return

    try:
        base_price = float(target_srv.get("price", 0))
    except (ValueError, TypeError):
        bot.answer_callback_query(call.id, "⚠️ سعر الخدمة غير صالح.", show_alert=True)
        return

    price = calc_price(base_price, category_text=category_text)
    service_name = " ".join(str(target_srv.get("name", f"خدمة #{service_id}")).split())

    if user["balance"] < price:
        bot.answer_callback_query(
            call.id,
            f"❌ رصيدك غير كافٍ ({format_price(user['balance'])} / مطلوب {format_price(price)}).",
            show_alert=True,
        )
        return

    input_mode = detect_input_mode(category_text, service_name)
    if input_mode == "username":
        bot.answer_callback_query(call.id, "أرسل يوزر المستلم")
        prompt = bot.edit_message_text(
            f"🌟 <b>{service_name}</b>\n💵 السعر: <b>{format_price(price)}</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "أرسل <b>يوزر المستلم</b> الآن (مثال: <code>@username</code>):",
            call.message.chat.id,
            call.message.message_id,
        )
        awaiting_input[user_id] = {
            "service_id": service_id,
            "service_name": service_name,
            "category_text": category_text,
            "price": price,
            "mode": "username",
            "prompt_msg_id": prompt.message_id,
        }
        bot.register_next_step_handler(prompt, _handle_custom_order_input)
        return

    if input_mode == "link":
        bot.answer_callback_query(call.id, "أرسل الرابط")
        prompt = bot.edit_message_text(
            f"🚀 <b>{service_name}</b>\n💵 السعر: <b>{format_price(price)}</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "أرسل <b>رابط القناة أو المنشور</b> الآن:",
            call.message.chat.id,
            call.message.message_id,
        )
        awaiting_input[user_id] = {
            "service_id": service_id,
            "service_name": service_name,
            "category_text": category_text,
            "price": price,
            "mode": "link",
            "prompt_msg_id": prompt.message_id,
        }
        bot.register_next_step_handler(prompt, _handle_custom_order_input)
        return

    if input_mode == "player_id":
        bot.answer_callback_query(call.id, "أرسل المعرف")
        prompt = bot.edit_message_text(
            f"💬 <b>{service_name}</b>\n💵 السعر: <b>{format_price(price)}</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "أرسل <b>معرف الحساب / Player ID</b> الآن:",
            call.message.chat.id,
            call.message.message_id,
        )
        awaiting_input[user_id] = {
            "service_id": service_id,
            "service_name": service_name,
            "category_text": category_text,
            "price": price,
            "mode": "player_id",
            "prompt_msg_id": prompt.message_id,
        }
        bot.register_next_step_handler(prompt, _handle_custom_order_input)
        return

    bot.answer_callback_query(call.id, "⏳ جاري تنفيذ الطلب...")
    _execute_order(
        chat_id=call.message.chat.id,
        message_id=call.message.message_id,
        from_user=call.from_user,
        service_id=service_id,
        service_name=service_name,
        category_text=category_text,
        price=price,
        link_val=None,
        quantity=1,
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("ord_"))
def handle_order_actions(call: types.CallbackQuery):
    parts = call.data.split("|", 1)
    if len(parts) != 2:
        return
    cmd, order_id = parts[0], parts[1]

    if cmd == "ord_st":
        res = call_api("status", {"order": order_id})
        bot.answer_callback_query(call.id, "تم تحديث الحالة")
        bot.send_message(call.message.chat.id, f"📊 <b>حالة الطلب</b> <code>#{order_id}</code>:\n<code>{res}</code>")

        if isinstance(res, dict) and is_order_completed(res.get("status")):
            meta = orders_meta.get(str(order_id))
            if meta:
                notify_completed_order(
                    user=meta["user"],
                    service_name=meta["service_name"],
                    order_id=order_id,
                    price=meta["price"],
                )
    elif cmd == "ord_cd":
        res = call_api("code", {"order": order_id})
        bot.answer_callback_query(call.id, "تم طلب الكود")
        bot.send_message(call.message.chat.id, f"📩 <b>كود الطلب</b> <code>#{order_id}</code>:\n<code>{res}</code>")
    elif cmd == "ord_lo":
        res = call_api("logout", {"order": order_id})
        bot.answer_callback_query(call.id, "تم تسجيل الخروج")
        bot.send_message(call.message.chat.id, f"🚪 <b>تسجيل الخروج</b> <code>#{order_id}</code>:\n<code>{res}</code>")


# --- شحن الرصيد وإرسال إثبات التحويل للأدمن ---
def _payments_keyboard() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    buttons = [
        types.InlineKeyboardButton(info["btn"], callback_data=f"pay_{key}")
        for key, info in PAYMENT_METHODS.items()
    ]
    kb.add(*buttons)
    return kb


def _handle_deposit_proof(message: types.Message, method_key: str):
    user = message.from_user
    user_id = user.id
    if is_banned(user_id):
        return

    method_title = PAYMENT_METHODS.get(method_key, {}).get("title", method_key)
    photo_id = None
    proof_text = ""

    if message.content_type == "photo" and message.photo:
        photo_id = message.photo[-1].file_id
        proof_text = (message.caption or "").strip()
    elif message.content_type == "text":
        proof_text = (message.text or "").strip()
    else:
        msg = bot.reply_to(
            message,
            "⚠️ أرسل <b>صورة سكرين</b> للتحويل أو <b>هاش/رقم العملية (TxID)</b> فقط:",
        )
        bot.register_next_step_handler(msg, _handle_deposit_proof, method_key)
        return

    if not photo_id and not proof_text:
        msg = bot.reply_to(message, "⚠️ يرجى إرسال صورة السكرين أو كتابة هاش العملية:")
        bot.register_next_step_handler(msg, _handle_deposit_proof, method_key)
        return

    req_id = uuid.uuid4().hex[:8]
    pending_deposits[req_id] = {
        "user_id": user_id,
        "method": method_title,
        "proof_text": proof_text if proof_text else "غير مرفق نص",
        "photo_id": photo_id,
        "status": "pending",
    }

    bot.reply_to(
        message,
        "📩 <b>تم استلام إثبات الشحن وإرساله للمراجعة!</b>\n"
        f"🆔 رقم الطلب: <code>{req_id}</code>\n"
        "⏳ سيتم إضافة الرصيد لحسابك فور اعتماد الإدارة.",
    )

    username_str = f"@{user.username}" if user.username else "لا يوجد"
    first_name = (user.first_name or "مستخدم").replace("<", "").replace(">", "")
    admin_caption = (
        "💳 <b>طلب شحن رصيد جديد</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🆔 رقم الطلب: <code>{req_id}</code>\n"
        f"👤 المستخدم: <b>{first_name}</b> ({username_str})\n"
        f"🔢 المعرف (ID): <code>{user_id}</code>\n"
        f"💰 الوسيلة: <b>{method_title}</b>\n"
        f"🔗 الهاش / التفاصيل: <code>{proof_text if proof_text else 'مرفق في الصورة'}</code>"
    )

    admin_kb = types.InlineKeyboardMarkup(row_width=2)
    admin_kb.add(
        types.InlineKeyboardButton("✅ قبول الشحن", callback_data=f"dep_ok_{req_id}"),
        types.InlineKeyboardButton("❌ رفض الشحن", callback_data=f"dep_no_{req_id}"),
    )

    try:
        if photo_id:
            bot.send_photo(ADMIN_ID, photo_id, caption=admin_caption, reply_markup=admin_kb)
        else:
            bot.send_message(ADMIN_ID, admin_caption, reply_markup=admin_kb)
    except Exception as e:
        print(f"Failed to send deposit request to admin: {e}")


@bot.message_handler(func=lambda m: m.text == "💳 شحن الرصيد")
def deposit(message: types.Message):
    if not guard_user(message):
        return

    bot.send_message(
        message.chat.id,
        "💳 <b>شحن الرصيد</b>\n"
        f"📉 الحد الأدنى للإيداع: <b>{MIN_DEPOSIT:.2f}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "اختر وسيلة الدفع المناسبة ثم أرسل صورة الإيصال أو هاش العملية:",
        reply_markup=_payments_keyboard(),
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("pay_"))
def handle_payment_method(call: types.CallbackQuery):
    method_key = call.data.replace("pay_", "", 1)
    method = PAYMENT_METHODS.get(method_key)
    if not method:
        bot.answer_callback_query(call.id, "وسيلة غير متاحة", show_alert=True)
        return

    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("🔙 رجوع لوسائل الدفع", callback_data="back_to_payments"))

    text = (
        f"<b>{method['title']}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"{method['details']}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "📸 أرسل الآن <b>صورة سكرين التحويل</b> أو <b>هاش العملية</b>:"
    )
    sent = bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb)
    bot.register_next_step_handler(sent, _handle_deposit_proof, method_key)


@bot.callback_query_handler(func=lambda call: call.data == "back_to_payments")
def back_to_payments(call: types.CallbackQuery):
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    bot.edit_message_text(
        "💳 <b>شحن الرصيد</b>\n"
        f"📉 الحد الأدنى للإيداع: <b>{MIN_DEPOSIT:.2f}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "اختر وسيلة الدفع المناسبة ثم أرسل صورة الإيصال أو هاش العملية:",
        call.message.chat.id,
        call.message.message_id,
        reply_markup=_payments_keyboard(),
    )


def _admin_finalize_deposit_amount(message: types.Message):
    admin_id = message.from_user.id
    if not is_admin(admin_id):
        return

    req_id = admin_awaiting_amount.get(admin_id)
    if not req_id or req_id not in pending_deposits:
        bot.reply_to(message, "⚠️ لا يوجد طلب شحن قيد التأكيد حالياً.")
        return

    req = pending_deposits[req_id]
    if req.get("status") != "pending":
        admin_awaiting_amount.pop(admin_id, None)
        bot.reply_to(message, "⚠️ تم معالجة هذا الطلب مسبقاً.")
        return

    try:
        amount = float(message.text.strip())
        if amount <= 0:
            raise ValueError()
    except Exception:
        msg = bot.reply_to(message, "❌ أرسل مبلغاً صحيحاً أكبر من 0 مثل: <code>1.50</code>")
        bot.register_next_step_handler(msg, _admin_finalize_deposit_amount)
        return

    target_user_id = req["user_id"]
    user = get_user(target_user_id)
    user["balance"] = round(user["balance"] + amount, 4)
    req["status"] = "approved"
    admin_awaiting_amount.pop(admin_id, None)

    bot.reply_to(
        message,
        f"✅ تم اعتماد الشحن وإضافة <b>{format_price(amount)}</b> للمستخدم <code>{target_user_id}</code>.",
    )
    try:
        bot.send_message(
            target_user_id,
            "✅ <b>تم تأكيد شحن رصيدك!</b>\n"
            f"💵 المبلغ المضاف: <b>{format_price(amount)}</b>\n"
            f"💰 رصيدك الحالي: <b>{format_price(user['balance'])}</b>",
        )
    except Exception:
        pass


@bot.callback_query_handler(func=lambda call: call.data.startswith("dep_"))
def handle_admin_deposit_decision(call: types.CallbackQuery):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "غير مصرح لك", show_alert=True)
        return

    data = call.data
    if data.startswith("dep_ok_"):
        req_id = data.replace("dep_ok_", "", 1)
        req = pending_deposits.get(req_id)
        if not req or req.get("status") != "pending":
            bot.answer_callback_query(call.id, "الطلب غير متاح أو تم التعامل معه", show_alert=True)
            return

        admin_awaiting_amount[call.from_user.id] = req_id
        bot.answer_callback_query(call.id, "اكتب المبلغ المراد إضافته")
        msg = bot.send_message(
            call.message.chat.id,
            f"💵 أرسل المبلغ بالدولار لإضافته للطلب <code>{req_id}</code> (المستخدم <code>{req['user_id']}</code>):",
        )
        bot.register_next_step_handler(msg, _admin_finalize_deposit_amount)

    elif data.startswith("dep_no_"):
        req_id = data.replace("dep_no_", "", 1)
        req = pending_deposits.get(req_id)
        if not req or req.get("status") != "pending":
            bot.answer_callback_query(call.id, "الطلب غير متاح أو تم التعامل معه", show_alert=True)
            return

        req["status"] = "rejected"
        target_user_id = req["user_id"]
        bot.answer_callback_query(call.id, "تم رفض طلب الشحن")

        try:
            if call.message.content_type == "photo":
                bot.edit_message_caption(
                    (call.message.caption or "") + "\n\n❌ <b>تم رفض الطلب</b>",
                    call.message.chat.id,
                    call.message.message_id,
                )
            else:
                bot.edit_message_text(
                    (call.message.text or "") + "\n\n❌ <b>تم رفض الطلب</b>",
                    call.message.chat.id,
                    call.message.message_id,
                )
        except Exception:
            pass

        try:
            bot.send_message(
                target_user_id,
                "❌ <b>تم رفض طلب شحن الرصيد.</b>\n"
                f"🆔 رقم الطلب: <code>{req_id}</code>\n"
                "تحقق من صحة السكرين أو الهاش وأعد المحاولة أو تواصل مع الإدارة.",
            )
        except Exception:
            pass


@bot.message_handler(func=lambda m: m.text == "👤 حسابي")
def profile(message: types.Message):
    if not guard_user(message):
        return

    user_id = message.from_user.id
    user = get_user(user_id)
    subs_text = "، ".join(user["subscriptions"]) if user["subscriptions"] else "لا يوجد"
    bot.send_message(
        message.chat.id,
        "👤 <b>الملف الشخصي</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🆔 المعرف: <code>{user_id}</code>\n"
        f"💰 الرصيد المتاح: <b>{format_price(user['balance'])}</b>\n"
        f"⭐ الاشتراكات: <b>{subs_text}</b>",
    )


# --- لوحة الإدارة ---
@bot.message_handler(func=lambda m: m.text == "🛠 لوحة الإدارة" and is_admin(m.from_user.id))
def admin_panel(message: types.Message):
    bot.send_message(
        message.chat.id,
        "🛠 <b>لوحة الإدارة</b>\n"
        f"👥 عدد المستخدمين المسجلين: <b>{len(users_db)}</b>",
        reply_markup=admin_menu(),
    )


@bot.message_handler(func=lambda m: m.text == "🔙 القائمة الرئيسية")
def back_to_main(message: types.Message):
    if is_banned(message.from_user.id):
        return
    bot.send_message(
        message.chat.id,
        "🏠 <b>القائمة الرئيسية:</b>",
        reply_markup=main_menu(message.from_user.id),
    )


@bot.message_handler(func=lambda m: m.text == "💰 رصيد المزود" and is_admin(m.from_user.id))
def provider_balance_handler(message: types.Message):
    res = call_api("balance")
    if isinstance(res, dict) and "balance" in res:
        bot.reply_to(
            message,
            f"💰 رصيدك في المزود: <b>{res.get('balance')} {res.get('currency', 'USD')}</b>",
        )
    else:
        bot.reply_to(message, f"⚠️ تعذر جلب الرصيد:\n<code>{res}</code>")


@bot.message_handler(func=lambda m: m.text == "🔄 تحديث كاش الخدمات" and is_admin(m.from_user.id))
def refresh_cache_handler(message: types.Message):
    data = get_cached_services(force_refresh=True, allow_live_fetch=True)
    if isinstance(data, list):
        bot.reply_to(message, f"✅ تم تحديث كاش الخدمات بنجاح (عدد الخدمات: <b>{len(data)}</b>).")
    else:
        err = data.get("error", "تعذر التحديث") if isinstance(data, dict) else "تعذر التحديث"
        bot.reply_to(message, f"⚠️ {err}")


def _process_add_balance(message: types.Message):
    try:
        uid_str, amt_str = message.text.strip().split()
        target_id = int(uid_str)
        amount = float(amt_str)
        user = get_user(target_id)
        user["balance"] = round(user["balance"] + amount, 4)
        bot.reply_to(message, f"✅ تم إضافة <b>{format_price(amount)}</b> للمستخدم <code>{target_id}</code>.")
        try:
            bot.send_message(target_id, f"💰 تم إضافة <b>{format_price(amount)}</b> إلى رصيدك من الإدارة.")
        except Exception:
            pass
    except Exception:
        bot.reply_to(message, "❌ الصيغة غير صحيحة. اكتب: <code>USER_ID AMOUNT</code>")


@bot.message_handler(func=lambda m: m.text == "➕ إضافة رصيد" and is_admin(m.from_user.id))
def ask_add_balance(message: types.Message):
    msg = bot.reply_to(message, "أرسل المعرف والمبلغ مثل:\n<code>9039181421 5</code>")
    bot.register_next_step_handler(msg, _process_add_balance)


def _process_deduct_balance(message: types.Message):
    try:
        uid_str, amt_str = message.text.strip().split()
        target_id = int(uid_str)
        amount = float(amt_str)
        user = get_user(target_id)
        user["balance"] = round(max(0.0, user["balance"] - amount), 4)
        bot.reply_to(message, f"✅ تم خصم <b>{format_price(amount)}</b> من المستخدم <code>{target_id}</code>.")
    except Exception:
        bot.reply_to(message, "❌ الصيغة غير صحيحة. اكتب: <code>USER_ID AMOUNT</code>")


@bot.message_handler(func=lambda m: m.text == "➖ خصم رصيد" and is_admin(m.from_user.id))
def ask_deduct_balance(message: types.Message):
    msg = bot.reply_to(message, "أرسل المعرف والمبلغ مثل:\n<code>9039181421 2</code>")
    bot.register_next_step_handler(msg, _process_deduct_balance)


def _process_add_subscription(message: types.Message):
    try:
        parts = message.text.strip().split(maxsplit=1)
        target_id = int(parts[0])
        sub_name = parts[1].strip() if len(parts) > 1 and parts[1].strip() else "VIP"
        user = get_user(target_id)
        if sub_name not in user["subscriptions"]:
            user["subscriptions"].append(sub_name)
        bot.reply_to(message, f"✅ تم إضافة اشتراك <b>{sub_name}</b> للمستخدم <code>{target_id}</code>.")
        try:
            bot.send_message(target_id, f"⭐ تم تفعيل اشتراك <b>{sub_name}</b> لحسابك.")
        except Exception:
            pass
    except Exception:
        bot.reply_to(message, "❌ الصيغة غير صحيحة. اكتب: <code>USER_ID نوع_الاشتراك</code>")


@bot.message_handler(func=lambda m: m.text == "⭐ إضافة اشتراك" and is_admin(m.from_user.id))
def ask_add_subscription(message: types.Message):
    msg = bot.reply_to(message, "أرسل المعرف ونوع الاشتراك مثل:\n<code>9039181421 VIP شهر</code>")
    bot.register_next_step_handler(msg, _process_add_subscription)


def _process_add_channel(message: types.Message):
    ch = message.text.strip()
    if ch.startswith("https://t.me/") or ch.startswith("http://t.me/"):
        ch = "@" + ch.rstrip("/").split("/")[-1]
    elif not ch.startswith("@"):
        ch = "@" + ch

    if ch not in mandatory_channels:
        mandatory_channels.append(ch)
    bot.reply_to(message, f"✅ تم إضافة قناة الاشتراك الإجباري: <code>{ch}</code>")


@bot.message_handler(func=lambda m: m.text == "➕ إضافة قناة إجبارية" and is_admin(m.from_user.id))
def ask_add_channel(message: types.Message):
    msg = bot.reply_to(message, "أرسل يوزر القناة مثل <code>@channel_name</code> (تأكد أن البوت أدمن فيها):")
    bot.register_next_step_handler(msg, _process_add_channel)


def _process_remove_channel(message: types.Message):
    ch = message.text.strip()
    if ch.startswith("https://t.me/") or ch.startswith("http://t.me/"):
        ch = "@" + ch.rstrip("/").split("/")[-1]
    elif not ch.startswith("@"):
        ch = "@" + ch

    if ch in mandatory_channels:
        mandatory_channels.remove(ch)
        bot.reply_to(message, f"🗑 تم حذف القناة من الاشتراك الإجباري: <code>{ch}</code>")
    else:
        bot.reply_to(message, f"⚠️ القناة <code>{ch}</code> غير موجودة في القائمة.")


@bot.message_handler(func=lambda m: m.text == "🗑 حذف قناة إجبارية" and is_admin(m.from_user.id))
def ask_remove_channel(message: types.Message):
    current = "\n".join(mandatory_channels) if mandatory_channels else "لا توجد قنوات حالياً"
    msg = bot.reply_to(message, f"القنوات الحالية:\n{current}\n\nأرسل يوزر القناة لحذفها:")
    bot.register_next_step_handler(msg, _process_remove_channel)


def _process_ban_user(message: types.Message):
    try:
        target_id = int(message.text.strip())
        user = get_user(target_id)
        user["banned"] = True
        bot.reply_to(message, f"🚫 تم حظر المستخدم <code>{target_id}</code>.")
    except Exception:
        bot.reply_to(message, "❌ أرسل معرف المستخدم (رقم صحيح) بشكل صحيح.")


@bot.message_handler(func=lambda m: m.text == "🚫 حظر مستخدم" and is_admin(m.from_user.id))
def ask_ban_user(message: types.Message):
    msg = bot.reply_to(message, "أرسل معرف المستخدم (USER_ID) لحذره/حظره:")
    bot.register_next_step_handler(msg, _process_ban_user)


def _process_unban_user(message: types.Message):
    try:
        target_id = int(message.text.strip())
        user = get_user(target_id)
        user["banned"] = False
        bot.reply_to(message, f"✅ تم إلغاء حظر المستخدم <code>{target_id}</code>.")
    except Exception:
        bot.reply_to(message, "❌ أرسل معرف المستخدم (رقم صحيح) بشكل صحيح.")


@bot.message_handler(func=lambda m: m.text == "✅ إلغاء حظر مستخدم" and is_admin(m.from_user.id))
def ask_unban_user(message: types.Message):
    msg = bot.reply_to(message, "أرسل معرف المستخدم (USER_ID) لإلغاء حظره:")
    bot.register_next_step_handler(msg, _process_unban_user)


def _process_broadcast(message: types.Message):
    sent = 0
    for uid, udata in list(users_db.items()):
        if udata.get("banned", False):
            continue
        try:
            bot.send_message(uid, message.text)
            sent += 1
        except Exception:
            pass
    bot.reply_to(message, f"📣 تم إرسال الرسالة إلى <b>{sent}</b> مستخدم.")


@bot.message_handler(func=lambda m: m.text == "📣 رسالة للمستخدمين" and is_admin(m.from_user.id))
def ask_broadcast(message: types.Message):
    msg = bot.reply_to(message, "أرسل نص الرسالة التي تريد إرسالها للمستخدمين:")
    bot.register_next_step_handler(msg, _process_broadcast)


if __name__ == "__main__":
    print("Bot is running...")
    try:
        bot.remove_webhook()
    except Exception as e:
        print(f"Webhook remove warning: {e}")
    threading.Thread(target=_background_cache_loop, daemon=True).start()
    bot.infinity_polling(skip_pending=True, timeout=10, long_polling_timeout=20)
