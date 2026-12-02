import os
import random
import sqlite3
import requests
import telebot
from telebot import types

# إعدادات البوت الأساسية
BOT_TOKEN = os.getenv("BOT_TOKEN", "PUT_YOUR_BOT_TOKEN_HERE")
ADMIN_ID = 9039181421
SUPPORT_USERNAME = "@Flash_Support10"
WELCOME_IMAGE_PATH = "fire_storm.jpg"

# قناة التفعيل التي تصلها إشعارات استلام الأرقام والجلسات
ACTIVATION_CHANNEL = os.getenv("ACTIVATION_CHANNEL", "@PUT_ACTIVATION_CHANNEL_HERE")

# إعدادات الـ API لشراء أرقام التليجرام تلقائياً
API_DEMO_MODE = True
NUMBERS_API_URL = os.getenv("NUMBERS_API_URL", "")
NUMBERS_API_KEY = os.getenv("NUMBERS_API_KEY", "")

DEFAULT_CHANNELS = [
    "@Flash_number22",
    "@flash_number223",
    "@freemoney2223",
]

# أرقام تليجرام فقط (تسليم تلقائي عبر API)
TELEGRAM_COUNTRIES = {
    "US": {"label": "Telegram US - $0.4", "price": 0.40},
    "UK": {"label": "Telegram UK - $0.45", "price": 0.45},
    "CA": {"label": "Telegram Canada - $0.45", "price": 0.45},
}

# أرقام واتساب (رقمان فقط: المستخدم يدفع ويشتري ويستلم + إشعار لقناة التفعيل)
WHATSAPP_NUMBERS = {
    "WA_1": {
        "label": "واتساب رقم #1 - $0.35",
        "number": "+20 100 555 0111",
        "price": 0.35,
        "sold": False,
    },
    "WA_2": {
        "label": "واتساب رقم #2 - $0.35",
        "number": "+20 100 555 0222",
        "price": 0.35,
        "sold": False,
    },
}

# مخزون الجلسات المحلي (سحب بدون API)
SESSION_STOCK = [
    {"id": "SES-101", "title": "جلسة تليجرام جاهزة #1", "data": "SESSION_STRING_SAMPLE_001", "price": 1.00, "sold": False},
    {"id": "SES-102", "title": "جلسة تليجرام جاهزة #2", "data": "SESSION_STRING_SAMPLE_002", "price": 1.00, "sold": False},
    {"id": "SES-103", "title": "جلسة تليجرام جاهزة #3", "data": "SESSION_STRING_SAMPLE_003", "price": 1.20, "sold": False},
]

PAYMENT_DETAILS = {
    "USDT BEP20": {
        "address": "0x9bd845dfc09625baf27b5cec9395d7d5d8c791ab",
        "note": "الحد الأدنى للإيداع: 0.25$ — شبكة BSC (BEP20) فقط.",
    },
    "USDT TRC20": {
        "address": "TNDfJSPdYxAhWLibJm1bkEgDAkozfh5pyG",
        "note": "الحد الأدنى للإيداع: 0.25$ — شبكة TRON (TRC20) فقط.",
    },
    "USDT TON": {
        "address": "UQAKVU1GidE5-JXoAhovCbVO-Df_7MuobkIFTuxS_hXOibd7",
        "note": "الحد الأدنى للإيداع: 0.25$ — شبكة TON فقط.",
    },
    "GRAM TON": {
        "address": "UQAKVU1GidE5-JXoAhovCbVO-Df_7MuobkIFTuxS_hXOibd7",
        "note": "شبكة TON — الحد الأدنى المعروض 0.005 GRAM.",
    },
    "Bybit": {
        "address": "592281473",
        "note": "Bybit UID — أرسل التحويل ثم أرسل صورة الإيصال للمراجعة.",
    },
    "LTC": {
        "address": "LgAGKf5uDuqhCtqKmEuVSZr2fVMC4TRQsz",
        "note": "شبكة LTC الأصلية — الحد الأدنى المعروض 0.00009 LTC.",
    },
    "TRX TRC20": {
        "address": "TNDfJSPdYxAhWLibJm1bkEgDAkozfh5pyG",
        "note": "شبكة TRON (TRC20) — الحد الأدنى المعروض 1 TRX.",
    },
    "FaucetPay": {
        "address": "joahmed09099",
        "note": "الحد الأدنى للإيداع: 0.25$ — بعد إتمام التحويل، قم بإرسال صورة إثبات الدفع هنا.",
    },
}

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

user_states = {}
admin_states = {}


def init_db():
    conn = sqlite3.connect("flash_number.db", check_same_thread=False)
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            full_name TEXT,
            balance REAL DEFAULT 0.0,
            verified INTEGER DEFAULT 0
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS channels (
            channel_username TEXT PRIMARY KEY
        )
        """
    )

    for ch in DEFAULT_CHANNELS:
        cur.execute(
            "INSERT OR IGNORE INTO channels (channel_username) VALUES (?)",
            (ch,),
        )

    conn.commit()
    conn.close()


def get_db_connection():
    return sqlite3.connect("flash_number.db", check_same_thread=False)


def send_activation_notification(text):
    if not ACTIVATION_CHANNEL or ACTIVATION_CHANNEL == "@PUT_ACTIVATION_CHANNEL_HERE":
        return
    try:
        bot.send_message(ACTIVATION_CHANNEL, text)
    except Exception:
        pass


def get_total_users_count():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM users")
    count = cur.fetchone()[0]
    conn.close()
    return count


def notify_admin_new_user(user_obj):
    total_users = get_total_users_count()
    uname = f"@{user_obj.username}" if user_obj.username else "لا يوجد"
    msg = (
        "🆕 <b>مستخدم جديد دخل بوت Flash Number!</b>\n\n"
        f"• الاسم: <b>{user_obj.full_name or 'مستخدم'}</b>\n"
        f"• اليوزر: {uname}\n"
        f"• ID: <code>{user_obj.id}</code>\n"
        f"• إجمالي المستخدمين الآن: <b>{total_users}</b>"
    )
    try:
        bot.send_message(ADMIN_ID, msg)
    except Exception:
        pass


def ensure_user(message):
    user_obj = message.from_user
    user_id = user_obj.id
    username = user_obj.username or ""
    full_name = user_obj.full_name or "مستخدم"

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
    exists = cur.fetchone()
    is_new = exists is None

    if is_new:
        cur.execute(
            """
            INSERT INTO users (user_id, username, full_name, balance, verified)
            VALUES (?, ?, ?, 0.0, 0)
            """,
            (user_id, username, full_name),
        )
    else:
        cur.execute(
            """
            UPDATE users
            SET username = ?, full_name = ?
            WHERE user_id = ?
            """,
            (username, full_name, user_id),
        )

    conn.commit()
    conn.close()

    if is_new and user_id != ADMIN_ID:
        notify_admin_new_user(user_obj)

    return is_new


def get_user(user_id):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT user_id, username, full_name, balance, verified FROM users WHERE user_id = ?",
        (user_id,),
    )
    row = cur.fetchone()
    conn.close()
    return row


def set_verified(user_id, verified=1):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("UPDATE users SET verified = ? WHERE user_id = ?", (verified, user_id))
    conn.commit()
    conn.close()


def update_balance(user_id, delta):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        "UPDATE users SET balance = ROUND(balance + ?, 4) WHERE user_id = ?",
        (delta, user_id),
    )
    affected = cur.rowcount
    conn.commit()
    conn.close()
    return affected > 0


def get_channels():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT channel_username FROM channels")
    rows = [r[0] for r in cur.fetchall()]
    conn.close()
    return rows


def add_channel_to_db(channel_username):
    ch = channel_username.strip()
    if not ch.startswith("@") and not ch.startswith("-100"):
        ch = "@" + ch
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("INSERT OR IGNORE INTO channels (channel_username) VALUES (?)", (ch,))
    conn.commit()
    conn.close()
    return ch


def remove_channel_from_db(channel_username):
    ch = channel_username.strip()
    if not ch.startswith("@") and not ch.startswith("-100"):
        ch = "@" + ch
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM channels WHERE channel_username = ?", (ch,))
    deleted = cur.rowcount
    conn.commit()
    conn.close()
    return ch, deleted > 0


def get_all_user_ids():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM users")
    ids = [r[0] for r in cur.fetchall()]
    conn.close()
    return ids


def check_subscriptions(user_id):
    missing = []
    for ch in get_channels():
        try:
            member = bot.get_chat_member(ch, user_id)
            if member.status in ("left", "kicked"):
                missing.append(ch)
        except Exception:
            missing.append(ch)
    return missing


def send_subscription_prompt(chat_id, missing_channels):
    markup = types.InlineKeyboardMarkup(row_width=1)
    for ch in missing_channels:
        clean_name = ch.lstrip("@")
        url = f"https://t.me/{clean_name}" if ch.startswith("@") else "https://t.me/"
        markup.add(types.InlineKeyboardButton(text=f"📢 الاشتراك في {ch}", url=url))
    markup.add(
        types.InlineKeyboardButton(
            text="✅ تحققت من الاشتراك", callback_data="check_sub"
        )
    )
    text = (
        "<b>⚠️ يجب الاشتراك في القنوات التالية أولاً لاستخدام Flash number:</b>\n\n"
        + "\n".join(f"• {c}" for c in missing_channels)
    )
    bot.send_message(chat_id, text, reply_markup=markup)


def send_captcha(chat_id, user_id):
    a = random.randint(2, 12)
    b = random.randint(2, 12)
    answer = a + b
    user_states[user_id] = {"mode": "captcha", "answer": answer}
    bot.send_message(
        chat_id,
        f"<b>🔐 تحقق الكابتشا</b>\n\nما ناتج: <b>{a} + {b} = ?</b>\nأرسل الرقم الصحيح للمتابعة.",
    )


def main_menu_markup(user_id):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add(
        types.KeyboardButton("📱 أرقام تليجرام"),
        types.KeyboardButton("💬 واتساب"),
    )
    markup.add(
        types.KeyboardButton("🔐 شراء جلسات"),
        types.KeyboardButton("💳 شحن الرصيد"),
    )
    markup.add(
        types.KeyboardButton("💰 رصيدي"),
        types.KeyboardButton("🆘 الدعم الفني"),
    )
    if user_id == ADMIN_ID:
        markup.add(types.KeyboardButton("🛠️ لوحة الأدمن"))
    return markup


def telegram_countries_markup():
    markup = types.InlineKeyboardMarkup(row_width=1)
    for code, info in TELEGRAM_COUNTRIES.items():
        markup.add(
            types.InlineKeyboardButton(
                text=info["label"], callback_data=f"tg_{code}"
            )
        )
    markup.add(types.InlineKeyboardButton(text="🔙 رجوع", callback_data="back_main"))
    return markup


def whatsapp_numbers_markup():
    markup = types.InlineKeyboardMarkup(row_width=1)
    for key, info in WHATSAPP_NUMBERS.items():
        status_txt = " (مباع)" if info.get("sold") else ""
        markup.add(
            types.InlineKeyboardButton(
                text=f"{info['label']}{status_txt}", callback_data=f"wa_{key}"
            )
        )
    markup.add(types.InlineKeyboardButton(text="🔙 رجوع", callback_data="back_main"))
    return markup


def admin_panel_markup():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("➕ إضافة رصيد", callback_data="adm_add_bal"),
        types.InlineKeyboardButton("➖ خصم رصيد", callback_data="adm_sub_bal"),
    )
    markup.add(
        types.InlineKeyboardButton("📢 إضافة اشتراك إجباري", callback_data="adm_add_ch"),
        types.InlineKeyboardButton("📣 إرسال رسالة للمستخدمين", callback_data="adm_broadcast"),
    )
    return markup


def payment_methods_markup():
    markup = types.InlineKeyboardMarkup(row_width=2)
    for method in PAYMENT_DETAILS.keys():
        markup.add(
            types.InlineKeyboardButton(
                text=method, callback_data=f"pay_{method}"
            )
        )
    return markup


def fetch_telegram_number_from_api(country_code):
    """جلب أرقام تليجرام تلقائياً عبر الـ API."""
    if API_DEMO_MODE or not NUMBERS_API_URL:
        samples = {
            "US": "+1 (202) 555-0148",
            "UK": "+44 7700 900412",
            "CA": "+1 (416) 555-0193",
        }
        return {"ok": True, "number": samples.get(country_code, "+1 (202) 555-0100")}

    try:
        resp = requests.get(
            NUMBERS_API_URL,
            params={
                "platform": "telegram",
                "country": country_code,
                "api_key": NUMBERS_API_KEY,
            },
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        number = data.get("number") or data.get("phone")
        if number:
            return {"ok": True, "number": number}
        return {"ok": False, "error": "API returned empty number"}
    except Exception as exc:
        try:
            bot.send_message(
                ADMIN_ID,
                f"⚠️ <b>تنبيه فشل API أرقام التليجرام ({country_code}):</b>\n<code>{exc}</code>",
            )
        except Exception:
            pass
        return {"ok": False, "error": str(exc)}


def send_welcome(chat_id, user_id, full_name):
    user = get_user(user_id)
    balance = user[3] if user else 0.0
    caption = (
        f"🔥 <b>أهلاً بك في Flash number، {full_name}!</b>\n\n"
        f"💰 رصيدك الحالي: <b>{balance:.2f}$</b>\n"
        f"اختر الخدمة المطلوبة من القائمة بالأسفل:"
    )
    if os.path.exists(WELCOME_IMAGE_PATH):
        try:
            with open(WELCOME_IMAGE_PATH, "rb") as photo:
                bot.send_photo(
                    chat_id,
                    photo=photo,
                    caption=caption,
                    reply_markup=main_menu_markup(user_id),
                )
                return
        except Exception:
            pass

    bot.send_message(
        chat_id,
        caption,
        reply_markup=main_menu_markup(user_id),
    )


@bot.message_handler(commands=["start"])
def handle_start(message):
    ensure_user(message)
    user_id = message.from_user.id
    chat_id = message.chat.id

    missing = check_subscriptions(user_id)
    if missing:
        send_subscription_prompt(chat_id, missing)
        return

    user = get_user(user_id)
    is_verified = user[4] if user else 0
    if not is_verified:
        send_captcha(chat_id, user_id)
        return

    send_welcome(chat_id, user_id, message.from_user.full_name or "مستخدم")


@bot.message_handler(commands=["delch"])
def handle_del_channel(message):
    if message.from_user.id != ADMIN_ID:
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2:
        bot.send_message(message.chat.id, "استخدم الأمر هكذا: <code>/delch @channel_username</code>")
        return
    ch, removed = remove_channel_from_db(parts[1])
    if removed:
        bot.send_message(message.chat.id, f"🗑️ تم حذف قناة الاشتراك الإجباري: <b>{ch}</b>")
    else:
        bot.send_message(message.chat.id, f"⚠️ القناة <b>{ch}</b> غير موجودة في قاعدة البيانات.")


@bot.callback_query_handler(func=lambda call: call.data == "check_sub")
def handle_check_sub(call):
    user_id = call.from_user.id
    chat_id = call.message.chat.id
    missing = check_subscriptions(user_id)
    if missing:
        bot.answer_callback_query(call.id, "❌ لم تكمل الاشتراك بعد.", show_alert=True)
        send_subscription_prompt(chat_id, missing)
        return

    bot.answer_callback_query(call.id, "✅ تم التحقق من الاشتراك!")
    user = get_user(user_id)
    if not user or not user[4]:
        send_captcha(chat_id, user_id)
    else:
        send_welcome(chat_id, user_id, call.from_user.full_name or "مستخدم")


@bot.callback_query_handler(func=lambda call: call.data == "back_main")
def handle_back_main(call):
    bot.answer_callback_query(call.id)
    send_welcome(call.message.chat.id, call.from_user.id, call.from_user.full_name or "مستخدم")


@bot.callback_query_handler(func=lambda call: call.data.startswith("tg_"))
def handle_buy_telegram_number(call):
    code = call.data.replace("tg_", "", 1)
    country_info = TELEGRAM_COUNTRIES.get(code)
    if not country_info:
        bot.answer_callback_query(call.id, "دولة غير متاحة.")
        return

    user_id = call.from_user.id
    user = get_user(user_id)
    balance = user[3] if user else 0.0
    price = country_info["price"]

    if balance < price:
        bot.answer_callback_query(
            call.id,
            f"❌ رصيدك غير كافٍ. المطلوب {price:.2f}$ ورصيدك {balance:.2f}$.",
            show_alert=True,
        )
        return

    result = fetch_telegram_number_from_api(code)
    if not result.get("ok"):
        bot.answer_callback_query(call.id)
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton(text="🔙 رجوع", callback_data="back_main"))
        bot.send_message(
            call.message.chat.id,
            "⚠️ لا توجد عناصر متاحة حالياً من الـ API، حاول مرة أخرى لاحقاً.",
            reply_markup=markup,
        )
        return

    update_balance(user_id, -price)
    new_balance = max(0.0, round(balance - price, 4))
    bot.answer_callback_query(call.id, "✅ تم استلام رقم التليجرام تلقائياً!")
    bot.send_message(
        call.message.chat.id,
        f"✅ <b>تم شراء رقم تليجرام بنجاح!</b>\n\n"
        f"• الدولة: <b>{country_info['label']}</b>\n"
        f"• الرقم: <code>{result['number']}</code>\n"
        f"• المبلغ المخصوم: <b>{price:.2f}$</b>\n"
        f"• رصيدك المتبقي: <b>{new_balance:.2f}$</b>",
    )

    uname = f"@{call.from_user.username}" if call.from_user.username else "لا يوجد"
    send_activation_notification(
        f"📲 <b>إشعار تفعيل رقم تليجرام - Flash Number</b>\n\n"
        f"• الرقم: <code>{result['number']}</code>\n"
        f"• الدولة: <b>{country_info['label']}</b>\n"
        f"• المستخدم: {call.from_user.full_name or 'مستخدم'} ({uname}) | ID: <code>{user_id}</code>"
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("wa_"))
def handle_buy_whatsapp_number(call):
    key = call.data.replace("wa_", "", 1)
    wa_item = WHATSAPP_NUMBERS.get(key)
    if not wa_item:
        bot.answer_callback_query(call.id, "رقم واتساب غير متاح.")
        return

    if wa_item.get("sold"):
        bot.answer_callback_query(call.id, "❌ هذا الرقم تم بيعه بالفعل.", show_alert=True)
        return

    user_id = call.from_user.id
    user = get_user(user_id)
    balance = user[3] if user else 0.0
    price = wa_item["price"]

    if balance < price:
        bot.answer_callback_query(
            call.id,
            f"❌ رصيدك غير كافٍ. المطلوب {price:.2f}$ ورصيدك {balance:.2f}$.",
            show_alert=True,
        )
        return

    update_balance(user_id, -price)
    wa_item["sold"] = True
    new_balance = max(0.0, round(balance - price, 4))

    bot.answer_callback_query(call.id, "✅ تم شراء رقم الواتساب واستلامه!")
    bot.send_message(
        call.message.chat.id,
        f"✅ <b>تم شراء رقم الواتساب بنجاح!</b>\n\n"
        f"• الخدمة: <b>{wa_item['label']}</b>\n"
        f"• الرقم: <code>{wa_item['number']}</code>\n"
        f"• المبلغ المخصوم: <b>{price:.2f}$</b>\n"
        f"• رصيدك المتبقي: <b>{new_balance:.2f}$</b>",
    )

    uname = f"@{call.from_user.username}" if call.from_user.username else "لا يوجد"
    send_activation_notification(
        f"💬 <b>إشعار تفعيل رقم واتساب - Flash Number</b>\n\n"
        f"• الرقم: <code>{wa_item['number']}</code>\n"
        f"• البند: <b>{wa_item['label']}</b>\n"
        f"• المستخدم: {call.from_user.full_name or 'مستخدم'} ({uname}) | ID: <code>{user_id}</code>"
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("pay_"))
def handle_payment_method(call):
    method = call.data.replace("pay_", "", 1)
    details = PAYMENT_DETAILS.get(method)
    if not details:
        bot.answer_callback_query(call.id, "طريقة دفع غير متاحة.")
        return

    user_states[call.from_user.id] = {"mode": "awaiting_receipt", "method": method}

    text = (
        f"💳 <b>طريقة الدفع: {method}</b>\n\n"
        f"📥 العنوان / المعرف:\n<code>{details['address']}</code>\n\n"
        f"📌 ملاحظة: {details['note']}\n\n"
        f"بعد إتمام التحويل، أرسل <b>صورة الإيصال أو تفاصيل العملية</b> هنا وسيتم توجيهها إلى {SUPPORT_USERNAME}."
    )
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, text)


@bot.callback_query_handler(func=lambda call: call.data.startswith("adm_"))
def handle_admin_callbacks(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "غير مصرح لك.", show_alert=True)
        return

    action = call.data
    bot.answer_callback_query(call.id)

    if action == "adm_add_bal":
        admin_states[ADMIN_ID] = {"step": "add_bal_user"}
        bot.send_message(call.message.chat.id, "أرسل <b>User ID</b> الخاص بالمستخدم لإضافة رصيد له:")
    elif action == "adm_sub_bal":
        admin_states[ADMIN_ID] = {"step": "sub_bal_user"}
        bot.send_message(call.message.chat.id, "أرسل <b>User ID</b> الخاص بالمستخدم لخصم رصيد منه:")
    elif action == "adm_add_ch":
        admin_states[ADMIN_ID] = {"step": "add_channel"}
        bot.send_message(
            call.message.chat.id,
            "أرسل يوزر القناة الجديدة (مثال: <code>@Flash_number22</code>):",
        )
    elif action == "adm_broadcast":
        admin_states[ADMIN_ID] = {"step": "broadcast_msg"}
        bot.send_message(
            call.message.chat.id,
            "أرسل الرسالة التي تريد إذاعتها لجميع المستخدمين:",
        )


@bot.message_handler(content_types=["photo"])
def handle_photo(message):
    ensure_user(message)
    user_id = message.from_user.id
    state = user_states.get(user_id)

    if state and state.get("mode") == "awaiting_receipt":
        method = state.get("method", "غير محدد")
        caption = (
            f"🧾 <b>إيصال دفع جديد - Flash number</b>\n"
            f"• الطريقة: <b>{method}</b>\n"
            f"• الاسم: {message.from_user.full_name}\n"
            f"• اليوزر: @{message.from_user.username or 'لا يوجد'}\n"
            f"• ID: <code>{user_id}</code>\n"
            f"• التوجيه للدعم: {SUPPORT_USERNAME}"
        )
        if message.caption:
            caption += f"\n• ملاحظة المستخدم: {message.caption}"

        photo_id = message.photo[-1].file_id
        bot.send_photo(ADMIN_ID, photo=photo_id, caption=caption)
        user_states.pop(user_id, None)
        bot.send_message(
            message.chat.id,
            f"✅ تم استلام الإيصال وإرساله للمراجعة عبر {SUPPORT_USERNAME}.",
        )
        return

    if user_id == ADMIN_ID and admin_states.get(ADMIN_ID, {}).get("step") == "broadcast_msg":
        admin_states.pop(ADMIN_ID, None)
        photo_id = message.photo[-1].file_id
        sent, failed = 0, 0
        for uid in get_all_user_ids():
            try:
                bot.send_photo(uid, photo=photo_id, caption=message.caption or "")
                sent += 1
            except Exception:
                failed += 1
        bot.send_message(
            message.chat.id,
            f"📣 اكتملت الإذاعة.\n✅ تم الإرسال: {sent}\n❌ فشل: {failed}",
        )


@bot.message_handler(func=lambda message: True)
def handle_text(message):
    ensure_user(message)
    user_id = message.from_user.id
    chat_id = message.chat.id
    text = (message.text or "").strip()

    if user_id == ADMIN_ID and ADMIN_ID in admin_states:
        st = admin_states[ADMIN_ID]
        step = st.get("step")

        if step in ("add_bal_user", "sub_bal_user"):
            try:
                target_id = int(text)
            except ValueError:
                bot.send_message(chat_id, "❌ أرسل رقم ID صحيح.")
                return

            if not get_user(target_id):
                bot.send_message(chat_id, "❌ هذا المستخدم غير مسجل في قاعدة البيانات.")
                admin_states.pop(ADMIN_ID, None)
                return

            next_step = "add_bal_amount" if step == "add_bal_user" else "sub_bal_amount"
            admin_states[ADMIN_ID] = {"step": next_step, "target_id": target_id}
            bot.send_message(chat_id, "أرسل المبلغ (مثال: <code>5.0</code>):")
            return

        if step in ("add_bal_amount", "sub_bal_amount"):
            try:
                amount = float(text)
                if amount <= 0:
                    raise ValueError()
            except ValueError:
                bot.send_message(chat_id, "❌ أرسل مبلغاً موجباً صحيحاً.")
                return

            target_id = st["target_id"]
            delta = amount if step == "add_bal_amount" else -amount
            update_balance(target_id, delta)
            admin_states.pop(ADMIN_ID, None)

            action_word = "إضافة" if delta > 0 else "خصم"
            bot.send_message(
                chat_id,
                f"✅ تم {action_word} <b>{amount:.2f}$</b> للمستخدم <code>{target_id}</code>.",
            )
            try:
                bot.send_message(
                    target_id,
                    f"🔔 تم {action_word} <b>{amount:.2f}$</b> على رصيدك في Flash number.",
                )
            except Exception:
                pass
            return

        if step == "add_channel":
            added = add_channel_to_db(text)
            admin_states.pop(ADMIN_ID, None)
            bot.send_message(chat_id, f"✅ تمت إضافة قناة الاشتراك الإجباري: <b>{added}</b>")
            return

        if step == "broadcast_msg":
            admin_states.pop(ADMIN_ID, None)
            sent, failed = 0, 0
            for uid in get_all_user_ids():
                try:
                    bot.send_message(uid, text)
                    sent += 1
                except Exception:
                    failed += 1
            bot.send_message(
                chat_id,
                f"📣 اكتملت الإذاعة.\n✅ تم الإرسال: {sent}\n❌ فشل: {failed}",
            )
            return

    missing = check_subscriptions(user_id)
    if missing:
        send_subscription_prompt(chat_id, missing)
        return

    u_state = user_states.get(user_id)
    if u_state and u_state.get("mode") == "captcha":
        if text == str(u_state.get("answer")):
            user_states.pop(user_id, None)
            set_verified(user_id, 1)
            bot.send_message(chat_id, "✅ تم التحقق بنجاح!")
            send_welcome(chat_id, user_id, message.from_user.full_name or "مستخدم")
        else:
            bot.send_message(chat_id, "❌ إجابة خاطئة، حاول مرة أخرى.")
        return

    if u_state and u_state.get("mode") == "awaiting_receipt":
        method = u_state.get("method", "غير محدد")
        report = (
            f"🧾 <b>تفاصيل إيصال دفع - Flash number</b>\n"
            f"• الطريقة: <b>{method}</b>\n"
            f"• الاسم: {message.from_user.full_name}\n"
            f"• اليوزر: @{message.from_user.username or 'لا يوجد'}\n"
            f"• ID: <code>{user_id}</code>\n"
            f"• النص/المرجع: <code>{text}</code>\n"
            f"• التوجيه للدعم: {SUPPORT_USERNAME}"
        )
        bot.send_message(ADMIN_ID, report)
        user_states.pop(user_id, None)
        bot.send_message(
            chat_id,
            f"✅ تم إرسال تفاصيل التحويل إلى الإدارة عبر {SUPPORT_USERNAME}.",
        )
        return

    if text == "📱 أرقام تليجرام":
        bot.send_message(
            chat_id,
            "<b>📱 أرقام تليجرام (تسليم تلقائي عبر API) — اختر الدولة:</b>",
            reply_markup=telegram_countries_markup(),
        )
    elif text == "💬 واتساب":
        bot.send_message(
            chat_id,
            "<b>💬 أرقام واتساب المتاحة — اختر الرقم للشراء:</b>",
            reply_markup=whatsapp_numbers_markup(),
        )
    elif text == "🔐 شراء جلسات":
        available_session = next((s for s in SESSION_STOCK if not s.get("sold")), None)
        if not available_session:
            bot.send_message(chat_id, "⚠️ لا توجد جلسات متاحة حالياً في المخزون.")
            return

        user = get_user(user_id)
        balance = user[3] if user else 0.0
        price = available_session["price"]
        if balance < price:
            bot.send_message(
                chat_id,
                f"❌ رصيدك غير كافٍ لشراء الجلسة. المطلوب: <b>{price:.2f}$</b> — رصيدك: <b>{balance:.2f}$</b>.",
            )
            return

        update_balance(user_id, -price)
        available_session["sold"] = True
        new_balance = max(0.0, round(balance - price, 4))

        bot.send_message(
            chat_id,
            f"✅ <b>تم شراء الجلسة بنجاح!</b>\n\n"
            f"• الجلسة: <b>{available_session['title']}</b> (<code>{available_session['id']}</code>)\n"
            f"• بيانات الجلسة:\n<code>{available_session['data']}</code>\n"
            f"• المبلغ المخصوم: <b>{price:.2f}$</b>\n"
            f"• رصيدك المتبقي: <b>{new_balance:.2f}$</b>",
        )

        uname = f"@{message.from_user.username}" if message.from_user.username else "لا يوجد"
        send_activation_notification(
            f"🔐 <b>إشعار تسليم جلسة - Flash Number</b>\n\n"
            f"• الجلسة: <b>{available_session['title']}</b> (<code>{available_session['id']}</code>)\n"
            f"• المستخدم: {message.from_user.full_name or 'مستخدم'} ({uname}) | ID: <code>{user_id}</code>"
        )
    elif text == "💳 شحن الرصيد":
        bot.send_message(
            chat_id,
            "<b>💳 اختر وسيلة الدفع المناسبة:</b>",
            reply_markup=payment_methods_markup(),
        )
    elif text == "💰 رصيدي":
        user = get_user(user_id)
        balance = user[3] if user else 0.0
        bot.send_message(chat_id, f"💰 رصيدك الحالي: <b>{balance:.2f}$</b>")
    elif text == "🆘 الدعم الفني":
        bot.send_message(
            chat_id,
            f"🆘 للتواصل مع الدعم الفني: {SUPPORT_USERNAME}",
        )
    elif text == "🛠️ لوحة الأدمن" and user_id == ADMIN_ID:
        bot.send_message(
            chat_id,
            "<b>🛠️ لوحة تحكم الأدمن (Flash number)</b>",
            reply_markup=admin_panel_markup(),
        )
    else:
        send_welcome(chat_id, user_id, message.from_user.full_name or "مستخدم")


if __name__ == "__main__":
    init_db()
    print("Flash number bot is running...")
    bot.infinity_polling(skip_pending=True)
