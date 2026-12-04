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

# قنوات الاشتراك الإجباري وقناة التفعيلات
MAIN_CHANNEL = "@Flash_number22"
ACTIVATIONS_CHANNEL = "@flash_number223"
FREE_MONEY_CHANNEL = "@freemoney2223"

mandatory_channels = [
    MAIN_CHANNEL,
    ACTIVATIONS_CHANNEL,
    FREE_MONEY_CHANNEL,
]

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

users_db = {}              # {user_id: {"balance": 0.0, "banned": False, "subscriptions": []}}
pending_deposits = {}      # {req_id: {"user_id": int, "method": str, "proof_text": str, "photo_id": str | None, "status": str}}
admin_awaiting_amount = {} # {admin_id: req_id}

# كاش مؤقت للخدمات لتسريع الاستجابة (600 ثانية = 10 دقائق)
services_cache = {"data": None, "timestamp": 0}
CACHE_TTL = 600
_cache_lock = threading.Lock()
MAX_BUTTONS = 8

MIN_DEPOSIT = 0.05

CATEGORIES = [
    "🛒 شراء حساب تيليجرام جاهز",
    "🔑 جلسات تيليجرام",
    "💬 شحن تطبيقات الشات",
    "⭐ اشتراكات VIP",
    "🌟 النجوم",
    "🚀 الرشق",
]

# كلمات مفتاحية مخصصة لكل قسم لتقليل التداخل بين الأقسام
CATEGORY_KEYWORDS = {
    "🛒 شراء حساب تيليجرام جاهز": ["account", "ready", "حساب", "جاهز", "number", "رقم"],
    "🔑 جلسات تيليجرام": ["session", "tdata", "string", "جلسة", "جلسات"],
    "💬 شحن تطبيقات الشات": ["whatsapp", "واتساب", "messenger", "viber", "imo", "line", "chat", "شات"],
    "⭐ اشتراكات VIP": ["vip", "premium", "اشتراك", "اشتراكات", "بريميوم"],
    "🌟 النجوم": ["star", "stars", "نجمة", "نجوم"],
    "🚀 الرشق": ["boost", "member", "members", "view", "views", "reaction", "reactions", "رشق", "اعضاء", "مشاهدات", "tiktok", "instagram", "youtube"],
}

PAYMENT_METHODS = {
    "bybit_uid": {
        "btn": "🟡 Bybit UID",
        "title": "🟡 Bybit UID (تحويل داخلي بدون رسوم)",
        "details": (
            "Bybit UID: <code>592281473</code>\n"
            f"الحد الأدنى للإيداع: <b>{MIN_DEPOSIT:.2f}$</b>"
        ),
    },
    "cwallet": {
        "btn": "💼 Cwallet ID",
        "title": "💼 Cwallet (تحويل داخلي)",
        "details": (
            "Cwallet ID: <code>166380039</code>\n"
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


def calc_price(base_price: float, category_text: str = "") -> float:
    base = float(base_price)
    if "الرشق" in category_text or "رشق" in category_text:
        return round(base + 0.03, 2)
    if any(word in category_text for word in ["حساب", "جلسة", "شات"]):
        return round(base + 0.05, 2)
    return round(base + 0.10, 2)


def matches_category(item: dict, category_text: str) -> bool:
    keywords = CATEGORY_KEYWORDS.get(category_text, [])
    if not keywords:
        return True
    haystack = f"{item.get('name', '')} {item.get('category', '')} {item.get('type', '')}".lower()
    return any(kw.lower() in haystack for kw in keywords)


def format_short_name(name: str, max_len: int = 26) -> str:
    clean = " ".join(str(name or "خدمة").split())
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


def call_api(action: str, params: dict = None):
    if not API_KEY:
        print("API Warning: NUMBERS_API_KEY is empty!")
        return {"error": "مفتاح API غير مضبوط (NUMBERS_API_KEY)"}

    payload = {"key": API_KEY, "action": action}
    if params:
        payload.update(params)
    try:
        resp = requests.post(API_URL, data=payload, timeout=8)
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

    data = call_api("services")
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
        except Exception as e:
            print(f"Background cache error: {e}")
        time.sleep(CACHE_TTL)


def mask_user_id(user_id: int) -> str:
    s = str(user_id)
    if len(s) <= 4:
        return s
    return f"{s[:3]}***{s[-2:]}"


def notify_activations_channel(user: types.User, service_name: str, order_id, price: float):
    if not ACTIVATIONS_CHANNEL:
        return
    masked_id = mask_user_id(user.id)
    first_name = (user.first_name or "مستخدم").replace("<", "").replace(">", "")
    msg_text = (
        "✅ <b>تم إتمام عملية شراء جديدة بنجاح!</b>\n\n"
        f"👤 العميل: <b>{first_name}</b> (<code>{masked_id}</code>)\n"
        f"🛒 الخدمة: <b>{service_name}</b>\n"
        f"🆔 رقم الطلب: <code>#{order_id}</code>\n"
        f"💵 السعر: <b>${price:.2f}</b>\n\n"
        f"📢 القناة الأساسية: {MAIN_CHANNEL}"
    )
    try:
        bot.send_message(ACTIVATIONS_CHANNEL, msg_text)
    except Exception as e:
        print(f"Failed to send activation notification: {e}")


def main_menu(user_id: int) -> types.ReplyKeyboardMarkup:
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(
        types.KeyboardButton("🛒 شراء حساب تيليجرام جاهز"),
        types.KeyboardButton("🔑 جلسات تيليجرام"),
    )
    kb.add(
        types.KeyboardButton("💬 شحن تطبيقات الشات"),
        types.KeyboardButton("⭐ اشتراكات VIP"),
    )
    kb.add(
        types.KeyboardButton("🌟 النجوم"),
        types.KeyboardButton("🚀 الرشق"),
    )
    kb.add(
        types.KeyboardButton("💳 شحن الرصيد"),
        types.KeyboardButton("👤 حسابي"),
    )
    if is_admin(user_id):
        kb.add(types.KeyboardButton("🛠 لوحة التحكم"))
    return kb


def admin_menu() -> types.ReplyKeyboardMarkup:
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(
        types.KeyboardButton("➕ إضافة رصيد"),
        types.KeyboardButton("➖ خصم رصيد"),
    )
    kb.add(
        types.KeyboardButton("⭐ إضافة اشتراك"),
        types.KeyboardButton("📣 رسالة للمستخدمين"),
    )
    kb.add(
        types.KeyboardButton("➕ إضافة قناة اشتراك إجباري"),
        types.KeyboardButton("🗑 حذف قناة من الاشتراك الإجباري"),
    )
    kb.add(
        types.KeyboardButton("🚫 حظر مستخدم"),
        types.KeyboardButton("✅ إلغاء حظر مستخدم"),
    )
    kb.add(
        types.KeyboardButton("🔄 تحديث كاش الخدمات"),
        types.KeyboardButton("🔙 القائمة الرئيسية"),
    )
    return kb


def guard_user(message: types.Message) -> bool:
    user_id = message.from_user.id
    user = get_user(user_id)
    if user.get("banned", False):
        bot.send_message(message.chat.id, "🚫 تم حظرك من استخدام البوت.")
        return False
    if not is_admin(user_id) and not check_mandatory_sub(user_id):
        ch_lines = []
        for idx, ch in enumerate(mandatory_channels, start=1):
            label = ""
            if ch == MAIN_CHANNEL:
                label = " (الأساسية)"
            elif ch == ACTIVATIONS_CHANNEL:
                label = " (التفعيلات)"
            elif ch == FREE_MONEY_CHANNEL:
                label = " (ربح مجاني)"
            ch_lines.append(f"{idx}- {ch}{label}")
        ch_text = "\n".join(ch_lines) if ch_lines else "يرجى مراجعة الإدارة"
        bot.send_message(
            message.chat.id,
            f"⚠️ <b>يجب الاشتراك في القنوات التالية أولاً لاستخدام البوت:</b>\n\n{ch_text}\n\nبعد الاشتراك أرسل /start",
        )
        return False
    return True


@bot.message_handler(commands=["start"])
def start(message: types.Message):
    user_id = message.from_user.id
    user = get_user(user_id)
    if not guard_user(message):
        return

    bal = user["balance"]
    text = (
        "🔥 <b>أهلاً بك في بوت Flash Number</b>\n\n"
        f"🆔 معرفك: <code>{user_id}</code>\n"
        f"💰 رصيدك الحالي: <b>${bal:.2f}</b>"
    )
    bot.send_message(message.chat.id, text, reply_markup=main_menu(user_id))


@bot.message_handler(func=lambda m: m.text in CATEGORIES)
def category_handler(message: types.Message):
    if not guard_user(message):
        return

    category_text = message.text or ""
    cat_idx = CATEGORIES.index(category_text)
    wait_msg = bot.send_message(message.chat.id, "⏳ جاري جلب الخدمات...")

    data = get_cached_services(allow_live_fetch=False)
    if not isinstance(data, list):
        threading.Thread(
            target=lambda: get_cached_services(force_refresh=True, allow_live_fetch=True),
            daemon=True,
        ).start()
        bot.edit_message_text(
            "⚠️ الخدمات قيد التحديث في الخلفية الآن، جرّب تضغط على القسم مرة أخرى بعد ثوانٍ أو استخدم «🔄 تحديث كاش الخدمات».",
            message.chat.id,
            wait_msg.message_id,
        )
        return

    filtered = [item for item in data if isinstance(item, dict) and matches_category(item, category_text)]

    kb = types.InlineKeyboardMarkup(row_width=1)
    found = 0

    for item in filtered:
        if found >= MAX_BUTTONS:
            break
        try:
            base_price = float(item.get("price", 0))
        except (ValueError, TypeError):
            continue

        raw_name = str(item.get("name", "خدمة"))
        short_name = format_short_name(raw_name, max_len=26)
        srv_id = item.get("service", item.get("id"))
        if srv_id is None:
            continue

        final_price = calc_price(base_price, category_text=category_text)
        btn_text = f"{short_name} — ${final_price:.2f}"
        cb_data = f"buy|{cat_idx}|{srv_id}"
        if len(cb_data.encode("utf-8")) > 64:
            continue

        kb.add(types.InlineKeyboardButton(btn_text, callback_data=cb_data))
        found += 1

    if found == 0:
        bot.edit_message_text(
            f"⚠️ لا توجد خدمات متاحة حالياً في قسم <b>{category_text}</b>.",
            message.chat.id,
            wait_msg.message_id,
        )
    else:
        bot.edit_message_text(
            f"🌐 <b>اختر الخدمة المطلوبة من ({category_text}):</b>",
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
    service_name = str(target_srv.get("name", f"خدمة #{service_id}"))

    if user["balance"] < price:
        bot.answer_callback_query(
            call.id,
            f"❌ رصيدك غير كافٍ (${user['balance']:.2f} / مطلوب ${price:.2f}).",
            show_alert=True,
        )
        return

    bot.answer_callback_query(call.id, "⏳ جاري تنفيذ الطلب...")
    api_res = call_api("add", {"service": service_id, "quantity": 1})

    if isinstance(api_res, dict) and api_res.get("order") and not api_res.get("error"):
        user["balance"] = round(user["balance"] - price, 2)
        order_id = api_res["order"]
        extra_info = ""
        for k in ("number", "phone", "code", "otp", "account", "session"):
            if api_res.get(k):
                extra_info += f"\n🔑 <b>{k}</b>: <code>{api_res[k]}</code>"

        bot.edit_message_text(
            "✅ <b>تم تأكيد طلبك بنجاح!</b>\n"
            f"🛒 الخدمة: <b>{service_name}</b>\n"
            f"🆔 رقم الطلب: <code>#{order_id}</code>{extra_info}\n"
            f"💵 المبلغ المخصوم: <b>${price:.2f}</b>\n"
            f"💰 رصيدك المتبقي: <b>${user['balance']:.2f}</b>",
            call.message.chat.id,
            call.message.message_id,
        )
        notify_activations_channel(call.from_user, service_name, order_id, price)
    else:
        err_msg = (
            api_res.get("error", "تعذر تنفيذ الطلب من المزود ولم يتم خصم رصيد.")
            if isinstance(api_res, dict)
            else "تعذر تنفيذ الطلب ولم يتم خصم رصيد."
        )
        bot.send_message(
            call.message.chat.id,
            f"⚠️ {err_msg}\n💰 رصيدك لم يتأثر: <b>${user['balance']:.2f}</b>",
        )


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
        "📩 <b>تم إرسال إثبات التحويل إلى الأدمن بنجاح!</b>\n"
        f"🆔 رقم الطلب: <code>{req_id}</code>\n"
        "⏳ سيتم مراجعته وإضافة الرصيد لحسابك فور التأكيد.",
    )

    username_str = f"@{user.username}" if user.username else "لا يوجد"
    first_name = (user.first_name or "مستخدم").replace("<", "").replace(">", "")
    admin_caption = (
        "💳 <b>طلب شحن رصيد جديد!</b>\n\n"
        f"🆔 طلب رقم: <code>{req_id}</code>\n"
        f"👤 المستخدم: <b>{first_name}</b> ({username_str})\n"
        f"🔢 المعرف (ID): <code>{user_id}</code>\n"
        f"💰 الوسيلة: <b>{method_title}</b>\n"
        f"🔗 الهاش / التفاصيل: <code>{proof_text if proof_text else 'مرفق في الصورة'}</code>"
    )

    admin_kb = types.InlineKeyboardMarkup(row_width=2)
    admin_kb.add(
        types.InlineKeyboardButton("✅ تأكيد الشحن", callback_data=f"dep_ok_{req_id}"),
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
        "💳 <b>اختر وسيلة الشحن المناسبة لك:</b>\n"
        f"📉 الحد الأدنى للإيداع: <b>{MIN_DEPOSIT:.2f}</b>\n\n"
        "📌 بعد اختيار الوسيلة وإتمام التحويل، أرسل سكرين التحويل وهاش العملية.",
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
        f"<b>{method['title']}</b>\n\n"
        f"{method['details']}\n\n"
        "📸 <b>الآن أرسل صورة سكرين بالتحويل وهاش/رقم العملية في رسالة واحدة أو متتالية:</b>"
    )
    sent = bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb)
    bot.register_next_step_handler(sent, _handle_deposit_proof, method_key)


@bot.callback_query_handler(func=lambda call: call.data == "back_to_payments")
def back_to_payments(call: types.CallbackQuery):
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    bot.edit_message_text(
        "💳 <b>اختر وسيلة الشحن المناسبة لك:</b>\n"
        f"📉 الحد الأدنى للإيداع: <b>{MIN_DEPOSIT:.2f}</b>\n\n"
        "📌 بعد التحويل، أرسل صورة الإيصال أو هاش العملية لتأكيد وإضافة الرصيد.",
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
    user["balance"] = round(user["balance"] + amount, 2)
    req["status"] = "approved"
    admin_awaiting_amount.pop(admin_id, None)

    bot.reply_to(
        message,
        f"✅ تم تأكيد الشحن وإضافة <b>${amount:.2f}</b> لحساب المستخدم <code>{target_user_id}</code>.",
    )
    try:
        bot.send_message(
            target_user_id,
            "✅ <b>تم تأكيد شحن رصيدك بنجاح!</b>\n"
            f"💵 المبلغ المضاف: <b>${amount:.2f}</b>\n"
            f"💰 رصيدك الحالي: <b>${user['balance']:.2f}</b>",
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
            f"💵 أرسل المبلغ بالدولار المراد إضافته للطلب <code>{req_id}</code> (المستخدم <code>{req['user_id']}</code>):",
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
                "تأكد من صحة السكرين أو هاش العملية وأعد المحاولة أو تواصل مع الإدارة.",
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
        "👤 <b>معلومات حسابك:</b>\n\n"
        f"🆔 المعرف: <code>{user_id}</code>\n"
        f"💰 الرصيد: <b>${user['balance']:.2f}</b>\n"
        f"⭐ الاشتراكات: <b>{subs_text}</b>",
    )


# --- لوحة التحكم ---
@bot.message_handler(func=lambda m: m.text == "🛠 لوحة التحكم" and is_admin(m.from_user.id))
def admin_panel(message: types.Message):
    bot.send_message(message.chat.id, "🛠 <b>مرحباً بك في لوحة التحكم:</b>", reply_markup=admin_menu())


@bot.message_handler(func=lambda m: m.text == "🔙 القائمة الرئيسية")
def back_to_main(message: types.Message):
    if is_banned(message.from_user.id):
        return
    bot.send_message(
        message.chat.id,
        "تم الرجوع للقائمة الرئيسية:",
        reply_markup=main_menu(message.from_user.id),
    )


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
        user["balance"] = round(user["balance"] + amount, 2)
        bot.reply_to(message, f"✅ تم إضافة <b>${amount:.2f}</b> للمستخدم <code>{target_id}</code>.")
        try:
            bot.send_message(target_id, f"💰 تم إضافة <b>${amount:.2f}</b> إلى رصيدك من الإدارة.")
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
        user["balance"] = round(max(0.0, user["balance"] - amount), 2)
        bot.reply_to(message, f"✅ تم خصم <b>${amount:.2f}</b> من المستخدم <code>{target_id}</code>.")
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


@bot.message_handler(func=lambda m: m.text == "➕ إضافة قناة اشتراك إجباري" and is_admin(m.from_user.id))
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


@bot.message_handler(func=lambda m: m.text == "🗑 حذف قناة من الاشتراك الإجباري" and is_admin(m.from_user.id))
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
