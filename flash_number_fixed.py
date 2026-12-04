import os
import time
import uuid
import threading
import logging
import requests
import telebot
from telebot import types

# =========================================================
# إعدادات التشغيل - ضع القيم السرية في Railway Variables
# =========================================================
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
API_URL = os.getenv(
    "NUMBERS_API_URL",
    "https://tg-store-bot-production.up.railway.app/api/v2"
).strip()
API_KEY = os.getenv("NUMBERS_API_KEY", "").strip()

ADMIN_ID = 9039181421

MAIN_CHANNEL = "@Flash_number22"
ACTIVATIONS_CHANNEL = "@flash_number223"
FREE_MONEY_CHANNEL = "@freemoney2223"
mandatory_channels = [MAIN_CHANNEL, ACTIVATIONS_CHANNEL, FREE_MONEY_CHANNEL]

MIN_DEPOSIT = 0.05
CACHE_TTL = 600
SERVICES_PER_PAGE = 8  # عدد قليل لتجنب خطأ reply markup is too long
MAX_SERVICE_NAME = 35

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN غير موجود في Railway Variables")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)
logger = logging.getLogger("flash-number")

# threaded=False يجعل معالجة التحديثات متسلسلة ويسهل تتبع أخطاء Telegram
bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML", threaded=False)

# ملاحظة: هذه البيانات في الذاكرة فقط وستُصفّر عند إعادة تشغيل الخدمة.
users_db = {}
pending_deposits = {}
admin_awaiting_amount = {}
services_cache = {"data": None, "timestamp": 0}
cache_lock = threading.Lock()

# حالة صفحات الخدمات حسب (chat_id, message_id)
service_page_state = {}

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
            "اسم المستخدم: <code>joahmed09099</code>\n"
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


# =========================================================
# أدوات عامة
# =========================================================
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


def calc_price(base_price: float, category_text: str = "", service_name: str = "") -> float:
    combined = f"{category_text} {service_name}"
    base = float(base_price)
    if "الرشق" in combined or "رشق" in combined:
        return round(base + 0.03, 2)
    if any(word in combined for word in ["رقم", "أرقام", "حساب", "حسابات", "جلسة", "جلسات"]):
        return round(base + 0.05, 2)
    return round(base + 0.10, 2)


def call_api(action: str, params: dict = None) -> dict:
    if not API_KEY:
        logger.error("NUMBERS_API_KEY غير مضبوط")
        return {"error": "مفتاح API غير مضبوط (NUMBERS_API_KEY)"}

    payload = {"key": API_KEY, "action": action}
    if params:
        payload.update(params)

    try:
        response = requests.post(API_URL, data=payload, timeout=15)
        response.raise_for_status()
        result = response.json()
        return result if isinstance(result, (dict, list)) else {"error": "استجابة API غير مفهومة"}
    except requests.Timeout:
        logger.exception("API timeout: %s", action)
        return {"error": "انتهت مهلة الاتصال بالسيرفر"}
    except Exception:
        logger.exception("API error: %s", action)
        return {"error": "السيرفر الخارجي بطيء أو تعذر الاتصال به حالياً"}


def get_cached_services(force_refresh=False, allow_live_fetch=True):
    now = time.time()
    with cache_lock:
        has_cache = services_cache["data"] is not None
        fresh = has_cache and (now - services_cache["timestamp"] < CACHE_TTL)
        if not force_refresh and fresh:
            return services_cache["data"]
        if not allow_live_fetch:
            return services_cache["data"]

    data = call_api("services")
    with cache_lock:
        if isinstance(data, list):
            services_cache["data"] = data
            services_cache["timestamp"] = now
            return data
        if services_cache["data"] is not None:
            return services_cache["data"]
    return data


def background_cache_loop():
    while True:
        try:
            get_cached_services(force_refresh=True, allow_live_fetch=True)
        except Exception:
            logger.exception("Background cache error")
        time.sleep(CACHE_TTL)


def check_mandatory_sub(user_id: int) -> bool:
    for channel in mandatory_channels:
        if not channel:
            continue
        try:
            member = bot.get_chat_member(channel, user_id)
            if member.status in ("left", "kicked"):
                return False
        except Exception:
            logger.exception("تعذر التحقق من الاشتراك في %s", channel)
            return False
    return True


def guard_user(message: types.Message) -> bool:
    user_id = message.from_user.id
    if is_banned(user_id):
        bot.send_message(message.chat.id, "🚫 تم حظرك من استخدام البوت.")
        return False

    if not is_admin(user_id) and not check_mandatory_sub(user_id):
        lines = []
        for index, channel in enumerate(mandatory_channels, 1):
            lines.append(f"{index}- {channel}")
        channels_text = "\n".join(lines) if lines else "يرجى مراجعة الإدارة"
        bot.send_message(
            message.chat.id,
            "⚠️ <b>يجب الاشتراك في القنوات التالية أولاً:</b>\n\n"
            f"{channels_text}\n\nبعد الاشتراك أرسل /start"
        )
        return False
    return True


def main_menu(user_id: int):
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("🛒 شراء حساب تيليجرام جاهز"),
        types.KeyboardButton("🔑 جلسات تيليجرام"),
    )
    keyboard.add(
        types.KeyboardButton("💬 شحن تطبيقات الشات"),
        types.KeyboardButton("⭐ اشتراكات VIP"),
    )
    keyboard.add(
        types.KeyboardButton("🌟 النجوم"),
        types.KeyboardButton("🚀 الرشق"),
    )
    keyboard.add(
        types.KeyboardButton("💳 شحن الرصيد"),
        types.KeyboardButton("👤 حسابي"),
    )
    if is_admin(user_id):
        keyboard.add(types.KeyboardButton("🛠 لوحة التحكم"))
    return keyboard


def admin_menu():
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(types.KeyboardButton("➕ إضافة رصيد"), types.KeyboardButton("➖ خصم رصيد"))
    keyboard.add(types.KeyboardButton("⭐ إضافة اشتراك"), types.KeyboardButton("📣 رسالة للمستخدمين"))
    keyboard.add(
        types.KeyboardButton("➕ إضافة قناة اشتراك إجباري"),
        types.KeyboardButton("🗑 حذف قناة من الاشتراك الإجباري"),
    )
    keyboard.add(types.KeyboardButton("🚫 حظر مستخدم"), types.KeyboardButton("✅ إلغاء حظر مستخدم"))
    keyboard.add(types.KeyboardButton("🔄 تحديث كاش الخدمات"), types.KeyboardButton("🔙 القائمة الرئيسية"))
    return keyboard


# =========================================================
# الخدمات مع تقسيم الأزرار إلى صفحات
# =========================================================
def valid_services(data):
    result = []
    for item in data:
        if not isinstance(item, dict):
            continue
        try:
            base_price = float(item.get("price", 0))
        except (TypeError, ValueError):
            continue
        service_id = item.get("service", item.get("id"))
        if service_id is None:
            continue
        name = str(item.get("name", "خدمة"))[:MAX_SERVICE_NAME]
        result.append((str(service_id), name, base_price))
    return result


def build_services_keyboard(category_text: str, page: int):
    data = get_cached_services(allow_live_fetch=False)
    if not isinstance(data, list):
        return None, 0

    services = valid_services(data)
    total_pages = max(1, (len(services) + SERVICES_PER_PAGE - 1) // SERVICES_PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    start = page * SERVICES_PER_PAGE
    current = services[start:start + SERVICES_PER_PAGE]

    keyboard = types.InlineKeyboardMarkup(row_width=1)
    for service_id, name, base_price in current:
        price = calc_price(base_price, category_text, name)
        callback_data = f"buy_{service_id}_{price:.2f}"
        if len(callback_data.encode("utf-8")) > 64:
            logger.warning("تخطي خدمة بسبب callback_data طويل: %s", service_id)
            continue
        keyboard.add(
            types.InlineKeyboardButton(f"{name} — ${price:.2f}", callback_data=callback_data)
        )

    nav = []
    if page > 0:
        nav.append(types.InlineKeyboardButton("⬅️ السابق", callback_data=f"services_page_{page-1}"))
    if page < total_pages - 1:
        nav.append(types.InlineKeyboardButton("التالي ➡️", callback_data=f"services_page_{page+1}"))
    if nav:
        keyboard.row(*nav)

    return keyboard, total_pages


@bot.message_handler(commands=["start"])
def start(message):
    if not guard_user(message):
        return
    user = get_user(message.from_user.id)
    bot.send_message(
        message.chat.id,
        "🔥 <b>أهلاً بك في بوت Flash Number</b>\n\n"
        f"🆔 معرفك: <code>{message.from_user.id}</code>\n"
        f"💰 رصيدك الحالي: <b>${user['balance']:.2f}</b>",
        reply_markup=main_menu(message.from_user.id)
    )


CATEGORY_NAMES = [
    "🛒 شراء حساب تيليجرام جاهز",
    "🔑 جلسات تيليجرام",
    "💬 شحن تطبيقات الشات",
    "⭐ اشتراكات VIP",
    "🌟 النجوم",
    "🚀 الرشق",
]


@bot.message_handler(func=lambda m: m.text in CATEGORY_NAMES)
def category_handler(message):
    if not guard_user(message):
        return

    wait = bot.send_message(message.chat.id, "⏳ جاري جلب الخدمات...")
    data = get_cached_services(allow_live_fetch=False)

    if not isinstance(data, list):
        threading.Thread(
            target=lambda: get_cached_services(force_refresh=True, allow_live_fetch=True),
            daemon=True
        ).start()
        bot.edit_message_text(
            "⚠️ الخدمات قيد التحديث الآن. انتظر قليلاً ثم افتح القسم مرة أخرى.",
            message.chat.id,
            wait.message_id
        )
        return

    keyboard, total_pages = build_services_keyboard(message.text, 0)
    if keyboard is None:
        bot.edit_message_text("⚠️ لا توجد خدمات متاحة حالياً.", message.chat.id, wait.message_id)
        return

    service_page_state[(message.chat.id, wait.message_id)] = message.text
    bot.edit_message_text(
        f"🌐 <b>اختر الخدمة المطلوبة من ({message.text}):</b>\n"
        f"<i>صفحة 1 من {total_pages}</i>",
        message.chat.id,
        wait.message_id,
        reply_markup=keyboard
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("services_page_"))
def services_page_handler(call):
    key = (call.message.chat.id, call.message.message_id)
    category_text = service_page_state.get(key)
    if not category_text:
        bot.answer_callback_query(call.id, "انتهت صلاحية هذه الصفحة. افتح القسم مرة أخرى.")
        return

    try:
        page = int(call.data.rsplit("_", 1)[1])
    except ValueError:
        bot.answer_callback_query(call.id, "صفحة غير صحيحة")
        return

    keyboard, total_pages = build_services_keyboard(category_text, page)
    if keyboard is None:
        bot.answer_callback_query(call.id, "الخدمات غير متاحة حالياً")
        return

    bot.edit_message_text(
        f"🌐 <b>اختر الخدمة المطلوبة من ({category_text}):</b>\n"
        f"<i>صفحة {page + 1} من {total_pages}</i>",
        call.message.chat.id,
        call.message.message_id,
        reply_markup=keyboard
    )
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda call: call.data.startswith("buy_"))
def handle_purchase(call):
    user_id = call.from_user.id
    user = get_user(user_id)

    if user.get("banned", False):
        bot.answer_callback_query(call.id, "🚫 حسابك محظور.", show_alert=True)
        return

    try:
        parts = call.data.split("_")
        if len(parts) < 3:
            raise ValueError("callback غير صالح")
        service_id = "_".join(parts[1:-1])
        price = float(parts[-1])
    except Exception:
        bot.answer_callback_query(call.id, "بيانات الطلب غير صالحة", show_alert=True)
        return

    if user["balance"] < price:
        bot.answer_callback_query(call.id, "❌ رصيدك غير كافٍ لإتمام الطلب.", show_alert=True)
        return

    service_name = f"خدمة #{service_id}"
    with cache_lock:
        cached = services_cache.get("data")
    if isinstance(cached, list):
        for item in cached:
            if str(item.get("service", item.get("id"))) == service_id:
                service_name = str(item.get("name", service_name))
                break

    bot.answer_callback_query(call.id, "⏳ جاري تنفيذ الطلب...")
    api_result = call_api(
        "add",
        {
            "service": service_id,
            "link": f"https://t.me/user_{user_id}",
            "quantity": 1,
        }
    )

    if isinstance(api_result, dict) and "order" in api_result:
        user["balance"] = round(user["balance"] - price, 2)
        order_id = api_result["order"]
        try:
            bot.edit_message_text(
                "✅ <b>تم تأكيد طلبك بنجاح!</b>\n"
                f"🛒 الخدمة: <b>{service_name}</b>\n"
                f"🆔 رقم الطلب: <code>{order_id}</code>\n"
                f"💵 المبلغ المخصوم: <b>${price:.2f}</b>\n"
                f"💰 رصيدك المتبقي: <b>${user['balance']:.2f}</b>",
                call.message.chat.id,
                call.message.message_id
            )
        except Exception:
            bot.send_message(
                call.message.chat.id,
                f"✅ تم الطلب. رقم الطلب: {order_id} | الرصيد: ${user['balance']:.2f}"
            )
        notify_activation(call.from_user, service_name, order_id, price)
    else:
        error = api_result.get("error", "تعذر تنفيذ الطلب") if isinstance(api_result, dict) else "تعذر تنفيذ الطلب"
        bot.send_message(call.message.chat.id, f"⚠️ {error}")


def mask_user_id(user_id):
    value = str(user_id)
    return value if len(value) <= 4 else f"{value[:3]}***{value[-2:]}"


def notify_activation(user, service_name, order_id, price):
    if not ACTIVATIONS_CHANNEL:
        return
    first_name = (user.first_name or "مستخدم").replace("<", "").replace(">", "")
    message_text = (
        "✅ <b>تم إتمام عملية شراء جديدة بنجاح!</b>\n\n"
        f"👤 العميل: <b>{first_name}</b> (<code>{mask_user_id(user.id)}</code>)\n"
        f"🛒 الخدمة: <b>{service_name}</b>\n"
        f"🆔 رقم الطلب: <code>#{order_id}</code>\n"
        f"💵 السعر: <b>${price:.2f}</b>\n\n"
        f"📢 القناة الأساسية: {MAIN_CHANNEL}"
    )
    try:
        bot.send_message(ACTIVATIONS_CHANNEL, message_text)
    except Exception:
        logger.exception("فشل إرسال إشعار التفعيل")


# =========================================================
# شحن الرصيد
# =========================================================
def payments_keyboard():
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    buttons = [
        types.InlineKeyboardButton(info["btn"], callback_data=f"pay_{key}")
        for key, info in PAYMENT_METHODS.items()
    ]
    keyboard.add(*buttons)
    return keyboard


@bot.message_handler(func=lambda m: m.text == "💳 شحن الرصيد")
def deposit(message):
    if not guard_user(message):
        return
    bot.send_message(
        message.chat.id,
        "💳 <b>اختر وسيلة الشحن المناسبة لك:</b>\n"
        f"📉 الحد الأدنى للإيداع: <b>{MIN_DEPOSIT:.2f}</b>\n\n"
        "بعد التحويل أرسل صورة الإيصال أو هاش/رقم العملية.",
        reply_markup=payments_keyboard()
    )


def handle_deposit_proof(message, method_key):
    user = message.from_user
    if is_banned(user.id):
        return

    photo_id = None
    proof_text = ""
    if message.content_type == "photo" and message.photo:
        photo_id = message.photo[-1].file_id
        proof_text = (message.caption or "").strip()
    elif message.content_type == "text":
        proof_text = (message.text or "").strip()
    else:
        prompt = bot.reply_to(
            message,
            "⚠️ أرسل صورة التحويل أو اكتب هاش/رقم العملية (TxID):"
        )
        bot.register_next_step_handler(prompt, handle_deposit_proof, method_key)
        return

    if not photo_id and not proof_text:
        prompt = bot.reply_to(message, "⚠️ أرسل صورة الإيصال أو اكتب هاش العملية.")
        bot.register_next_step_handler(prompt, handle_deposit_proof, method_key)
        return

    request_id = uuid.uuid4().hex[:8]
    method_title = PAYMENT_METHODS[method_key]["title"]
    pending_deposits[request_id] = {
        "user_id": user.id,
        "method": method_title,
        "proof_text": proof_text or "النص غير مرفق",
        "photo_id": photo_id,
        "status": "pending",
    }

    bot.reply_to(
        message,
        "📩 <b>تم إرسال إثبات التحويل إلى الإدارة!</b>\n"
        f"🆔 رقم الطلب: <code>{request_id}</code>\n"
        "⏳ سيتم مراجعته بعد التأكد من التحويل."
    )

    username = f"@{user.username}" if user.username else "لا يوجد"
    first_name = (user.first_name or "مستخدم").replace("<", "").replace(">", "")
    caption = (
        "💳 <b>طلب شحن رصيد جديد!</b>\n\n"
        f"🆔 الطلب: <code>{request_id}</code>\n"
        f"👤 المستخدم: <b>{first_name}</b> ({username})\n"
        f"🔢 المعرف: <code>{user.id}</code>\n"
        f"💰 الوسيلة: <b>{method_title}</b>\n"
        f"🔗 التفاصيل: <code>{proof_text or 'مرفق في الصورة'}</code>"
    )
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    keyboard.add(
        types.InlineKeyboardButton("✅ تأكيد الشحن", callback_data=f"dep_ok_{request_id}"),
        types.InlineKeyboardButton("❌ رفض الشحن", callback_data=f"dep_no_{request_id}")
    )
    try:
        if photo_id:
            bot.send_photo(ADMIN_ID, photo_id, caption=caption, reply_markup=keyboard)
        else:
            bot.send_message(ADMIN_ID, caption, reply_markup=keyboard)
    except Exception:
        logger.exception("فشل إرسال طلب الشحن إلى الأدمن")


@bot.callback_query_handler(func=lambda call: call.data.startswith("pay_"))
def payment_method_handler(call):
    method_key = call.data.replace("pay_", "", 1)
    method = PAYMENT_METHODS.get(method_key)
    if not method:
        bot.answer_callback_query(call.id, "وسيلة غير متاحة", show_alert=True)
        return

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(types.InlineKeyboardButton("🔙 رجوع لوسائل الدفع", callback_data="back_to_payments"))
    sent = bot.edit_message_text(
        f"<b>{method['title']}</b>\n\n{method['details']}\n\n"
        "📸 أرسل صورة التحويل أو هاش/رقم العملية.",
        call.message.chat.id,
        call.message.message_id,
        reply_markup=keyboard
    )
    bot.register_next_step_handler(sent, handle_deposit_proof, method_key)
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda call: call.data == "back_to_payments")
def back_to_payments(call):
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    bot.edit_message_text(
        "💳 <b>اختر وسيلة الشحن المناسبة لك:</b>\n"
        f"📉 الحد الأدنى للإيداع: <b>{MIN_DEPOSIT:.2f}</b>\n\n"
        "بعد التحويل أرسل صورة الإيصال أو هاش العملية.",
        call.message.chat.id,
        call.message.message_id,
        reply_markup=payments_keyboard()
    )
    bot.answer_callback_query(call.id)


def finalize_deposit_amount(message):
    admin_id = message.from_user.id
    if not is_admin(admin_id):
        return

    request_id = admin_awaiting_amount.get(admin_id)
    request = pending_deposits.get(request_id) if request_id else None
    if not request or request.get("status") != "pending":
        admin_awaiting_amount.pop(admin_id, None)
        bot.reply_to(message, "⚠️ لا يوجد طلب شحن قيد التأكيد.")
        return

    try:
        amount = float((message.text or "").strip())
        if amount <= 0:
            raise ValueError()
    except Exception:
        prompt = bot.reply_to(message, "❌ أرسل مبلغاً صحيحاً أكبر من صفر، مثال: 1.50")
        bot.register_next_step_handler(prompt, finalize_deposit_amount)
        return

    target_id = request["user_id"]
    user = get_user(target_id)
    user["balance"] = round(user["balance"] + amount, 2)
    request["status"] = "approved"
    admin_awaiting_amount.pop(admin_id, None)

    bot.reply_to(
        message,
        f"✅ تمت إضافة <b>${amount:.2f}</b> للمستخدم <code>{target_id}</code>."
    )
    try:
        bot.send_message(
            target_id,
            "✅ <b>تم تأكيد شحن رصيدك!</b>\n"
            f"💵 المبلغ المضاف: <b>${amount:.2f}</b>\n"
            f"💰 رصيدك الحالي: <b>${user['balance']:.2f}</b>"
        )
    except Exception:
        logger.exception("تعذر إخطار المستخدم بإضافة الرصيد")


@bot.callback_query_handler(func=lambda call: call.data.startswith("dep_"))
def deposit_decision(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "غير مصرح لك", show_alert=True)
        return

    if call.data.startswith("dep_ok_"):
        request_id = call.data.replace("dep_ok_", "", 1)
        request = pending_deposits.get(request_id)
        if not request or request.get("status") != "pending":
            bot.answer_callback_query(call.id, "الطلب غير متاح أو تمت معالجته", show_alert=True)
            return

        admin_awaiting_amount[call.from_user.id] = request_id
        prompt = bot.send_message(
            call.message.chat.id,
            f"💵 أرسل المبلغ بالدولار للطلب <code>{request_id}</code> "
            f"للمستخدم <code>{request['user_id']}</code>:"
        )
        bot.register_next_step_handler(prompt, finalize_deposit_amount)
        bot.answer_callback_query(call.id, "أرسل المبلغ الآن")
        return

    if call.data.startswith("dep_no_"):
        request_id = call.data.replace("dep_no_", "", 1)
        request = pending_deposits.get(request_id)
        if not request or request.get("status") != "pending":
            bot.answer_callback_query(call.id, "الطلب غير متاح أو تمت معالجته", show_alert=True)
            return

        request["status"] = "rejected"
        target_id = request["user_id"]
        try:
            if call.message.content_type == "photo":
                bot.edit_message_caption(
                    (call.message.caption or "") + "\n\n❌ <b>تم رفض الطلب</b>",
                    call.message.chat.id,
                    call.message.message_id
                )
            else:
                bot.edit_message_text(
                    (call.message.text or "") + "\n\n❌ <b>تم رفض الطلب</b>",
                    call.message.chat.id,
                    call.message.message_id
                )
        except Exception:
            logger.exception("تعذر تحديث رسالة رفض الإيداع")

        try:
            bot.send_message(
                target_id,
                "❌ <b>تم رفض طلب شحن الرصيد.</b>\n"
                f"🆔 رقم الطلب: <code>{request_id}</code>\n"
                "راجع بيانات التحويل ثم أعد المحاولة."
            )
        except Exception:
            logger.exception("تعذر إخطار المستخدم برفض الإيداع")

        bot.answer_callback_query(call.id, "تم رفض الطلب")


# =========================================================
# الحساب والقائمة الإدارية
# =========================================================
@bot.message_handler(func=lambda m: m.text == "👤 حسابي")
def profile(message):
    if not guard_user(message):
        return
    user_id = message.from_user.id
    user = get_user(user_id)
    subscriptions = "، ".join(user["subscriptions"]) if user["subscriptions"] else "لا يوجد"
    bot.send_message(
        message.chat.id,
        "👤 <b>معلومات حسابك:</b>\n\n"
        f"🆔 المعرف: <code>{user_id}</code>\n"
        f"💰 الرصيد: <b>${user['balance']:.2f}</b>\n"
        f"⭐ الاشتراكات: <b>{subscriptions}</b>"
    )


@bot.message_handler(func=lambda m: m.text == "🛠 لوحة التحكم" and is_admin(m.from_user.id))
def admin_panel(message):
    bot.send_message(
        message.chat.id,
        "🛠 <b>مرحباً بك في لوحة التحكم:</b>",
        reply_markup=admin_menu()
    )


@bot.message_handler(func=lambda m: m.text == "🔙 القائمة الرئيسية")
def back_to_main(message):
    if is_banned(message.from_user.id):
        return
    bot.send_message(
        message.chat.id,
        "تم الرجوع للقائمة الرئيسية:",
        reply_markup=main_menu(message.from_user.id)
    )


@bot.message_handler(func=lambda m: m.text == "🔄 تحديث كاش الخدمات" and is_admin(m.from_user.id))
def refresh_cache(message):
    data = get_cached_services(force_refresh=True, allow_live_fetch=True)
    if isinstance(data, list):
        bot.reply_to(message, f"✅ تم تحديث الخدمات. العدد: <b>{len(data)}</b>")
    else:
        error = data.get("error", "تعذر التحديث") if isinstance(data, dict) else "تعذر التحديث"
        bot.reply_to(message, f"⚠️ {error}")


def process_add_balance(message):
    try:
        user_id_text, amount_text = message.text.strip().split()
        target_id = int(user_id_text)
        amount = float(amount_text)
        if amount <= 0:
            raise ValueError()
        user = get_user(target_id)
        user["balance"] = round(user["balance"] + amount, 2)
        bot.reply_to(message, f"✅ تمت إضافة <b>${amount:.2f}</b> للمستخدم <code>{target_id}</code>.")
        try:
            bot.send_message(target_id, f"💰 أضافت الإدارة <b>${amount:.2f}</b> إلى رصيدك.")
        except Exception:
            pass
    except Exception:
        bot.reply_to(message, "❌ الصيغة: <code>USER_ID AMOUNT</code> مثل <code>123456 5</code>")


@bot.message_handler(func=lambda m: m.text == "➕ إضافة رصيد" and is_admin(m.from_user.id))
def ask_add_balance(message):
    prompt = bot.reply_to(message, "أرسل المعرف والمبلغ مثل:\n<code>123456 5</code>")
    bot.register_next_step_handler(prompt, process_add_balance)


def process_deduct_balance(message):
    try:
        user_id_text, amount_text = message.text.strip().split()
        target_id = int(user_id_text)
        amount = float(amount_text)
        if amount <= 0:
            raise ValueError()
        user = get_user(target_id)
        user["balance"] = round(max(0.0, user["balance"] - amount), 2)
        bot.reply_to(message, f"✅ تم خصم <b>${amount:.2f}</b> من المستخدم <code>{target_id}</code>.")
    except Exception:
        bot.reply_to(message, "❌ الصيغة: <code>USER_ID AMOUNT</code>")


@bot.message_handler(func=lambda m: m.text == "➖ خصم رصيد" and is_admin(m.from_user.id))
def ask_deduct_balance(message):
    prompt = bot.reply_to(message, "أرسل المعرف والمبلغ مثل:\n<code>123456 2</code>")
    bot.register_next_step_handler(prompt, process_deduct_balance)


def process_add_subscription(message):
    try:
        parts = message.text.strip().split(maxsplit=1)
        target_id = int(parts[0])
        sub_name = parts[1].strip() if len(parts) > 1 and parts[1].strip() else "VIP"
        user = get_user(target_id)
        if sub_name not in user["subscriptions"]:
            user["subscriptions"].append(sub_name)
        bot.reply_to(message, f"✅ تمت إضافة اشتراك <b>{sub_name}</b> للمستخدم <code>{target_id}</code>.")
        try:
            bot.send_message(target_id, f"⭐ تم تفعيل اشتراك <b>{sub_name}</b> لحسابك.")
        except Exception:
            pass
    except Exception:
        bot.reply_to(message, "❌ الصيغة: <code>USER_ID نوع_الاشتراك</code>")


@bot.message_handler(func=lambda m: m.text == "⭐ إضافة اشتراك" and is_admin(m.from_user.id))
def ask_add_subscription(message):
    prompt = bot.reply_to(message, "أرسل المعرف ونوع الاشتراك مثل:\n<code>123456 VIP شهر</code>")
    bot.register_next_step_handler(prompt, process_add_subscription)


def normalize_channel(value):
    channel = value.strip()
    if channel.startswith(("https://t.me/", "http://t.me/")):
        channel = "@" + channel.rstrip("/").split("/")[-1]
    elif not channel.startswith("@"):
        channel = "@" + channel
    return channel


def process_add_channel(message):
    channel = normalize_channel(message.text)
    if channel not in mandatory_channels:
        mandatory_channels.append(channel)
    bot.reply_to(message, f"✅ تمت إضافة القناة: <code>{channel}</code>")


@bot.message_handler(func=lambda m: m.text == "➕ إضافة قناة اشتراك إجباري" and is_admin(m.from_user.id))
def ask_add_channel(message):
    prompt = bot.reply_to(message, "أرسل يوزر القناة مثل <code>@channel_name</code>:")
    bot.register_next_step_handler(prompt, process_add_channel)


def process_remove_channel(message):
    channel = normalize_channel(message.text)
    if channel in mandatory_channels:
        mandatory_channels.remove(channel)
        bot.reply_to(message, f"🗑 تم حذف القناة: <code>{channel}</code>")
    else:
        bot.reply_to(message, f"⚠️ القناة <code>{channel}</code> غير موجودة.")


@bot.message_handler(func=lambda m: m.text == "🗑 حذف قناة من الاشتراك الإجباري" and is_admin(m.from_user.id))
def ask_remove_channel(message):
    current = "\n".join(mandatory_channels) if mandatory_channels else "لا توجد قنوات"
    prompt = bot.reply_to(message, f"القنوات الحالية:\n{current}\n\nأرسل القناة المراد حذفها:")
    bot.register_next_step_handler(prompt, process_remove_channel)


def process_ban_user(message):
    try:
        target_id = int(message.text.strip())
        get_user(target_id)["banned"] = True
        bot.reply_to(message, f"🚫 تم حظر المستخدم <code>{target_id}</code>.")
    except Exception:
        bot.reply_to(message, "❌ أرسل USER_ID صحيحاً.")


@bot.message_handler(func=lambda m: m.text == "🚫 حظر مستخدم" and is_admin(m.from_user.id))
def ask_ban_user(message):
    prompt = bot.reply_to(message, "أرسل معرف المستخدم:")
    bot.register_next_step_handler(prompt, process_ban_user)


def process_unban_user(message):
    try:
        target_id = int(message.text.strip())
        get_user(target_id)["banned"] = False
        bot.reply_to(message, f"✅ تم إلغاء حظر المستخدم <code>{target_id}</code>.")
    except Exception:
        bot.reply_to(message, "❌ أرسل USER_ID صحيحاً.")


@bot.message_handler(func=lambda m: m.text == "✅ إلغاء حظر مستخدم" and is_admin(m.from_user.id))
def ask_unban_user(message):
    prompt = bot.reply_to(message, "أرسل معرف المستخدم:")
    bot.register_next_step_handler(prompt, process_unban_user)


def process_broadcast(message):
    sent = 0
    for user_id, user_data in list(users_db.items()):
        if user_data.get("banned", False):
            continue
        try:
            bot.send_message(user_id, message.text)
            sent += 1
        except Exception:
            pass
    bot.reply_to(message, f"📣 تم إرسال الرسالة إلى <b>{sent}</b> مستخدم.")


@bot.message_handler(func=lambda m: m.text == "📣 رسالة للمستخدمين" and is_admin(m.from_user.id))
def ask_broadcast(message):
    prompt = bot.reply_to(message, "أرسل نص الرسالة التي تريد إرسالها:")
    bot.register_next_step_handler(prompt, process_broadcast)


# =========================================================
# التشغيل
# =========================================================
if __name__ == "__main__":
    logger.info("Flash Number bot is starting...")

    # يجب تشغيل نسخة واحدة فقط من هذا البوت بنفس BOT_TOKEN.
    try:
        bot.remove_webhook()
    except Exception:
        logger.exception("تعذر حذف webhook")

    threading.Thread(target=background_cache_loop, daemon=True).start()

    # لا تشغّل نسخة ثانية من البوت بنفس التوكن على Railway أو أي استضافة أخرى.
    bot.infinity_polling(
        skip_pending=True,
        timeout=30,
        long_polling_timeout=20,
        logger_level=logging.INFO
    )
