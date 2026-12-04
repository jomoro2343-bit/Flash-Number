import telebot
from telebot import types
import requests

BOT_TOKEN = "9293423863:AAGo3O8Fta4YFM6UaX_o5g8VEyEEGpADCG0"
ADMIN_IDS = [9039181421]  # حط هنا ID الأدمن بتاعك

NUMSHARK_API_URL = "https://numshark.example.com/api"  # عدّل رابط API حسب @numshark_bot
NUMSHARK_API_KEY = "YOUR_NUMSHARK_API_KEY"  # حط مفتاح API لو مطلوب

bot = telebot.TeleBot(BOT_TOKEN)

# بيانات مؤقتة في الذاكرة (تقدر تربطها بقاعدة بيانات SQLite أو JSON)
users_db = {}          # {user_id: {"balance": 0.0, "orders": []}}
mandatory_channels = []  # ["@channel_username"]

# تسعير الدول (أسعار أساسية افتراضية - تقدر تجيبها أو تعدلها حسب الـ API)
COUNTRIES_PRICES = {
    "مصر 🇪🇬": {"base_price": 1.00, "is_number": True},
    "السودان 🇸🇩": {"base_price": 1.20, "is_number": True},
}


def get_user(user_id):
    if user_id not in users_db:
        users_db[user_id] = {"balance": 0.0, "orders": []}
    return users_db[user_id]


def calc_final_price(base_price: float, is_number: bool = False) -> float:
    extra = 0.05 if is_number else 0.10
    return round(float(base_price) + extra, 2)


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def check_mandatory_sub(user_id: int) -> bool:
    for ch in mandatory_channels:
        try:
            member = bot.get_chat_member(ch, user_id)
            if member.status in ["left", "kicked"]:
                return False
        except Exception:
            return False
    return True


def call_numshark_api(action: str, payload: dict = None):
    data = {"key": NUMSHARK_API_KEY, "action": action}
    if payload:
        data.update(payload)
    try:
        resp = requests.post(NUMSHARK_API_URL, json=data, timeout=20)
        return resp.json()
    except Exception as e:
        return {"ok": False, "error": str(e)}


def main_menu_keyboard(user_id: int):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("📱 شراء رقم / حساب", "💰 رصيدي")
    kb.row("⭐ شحن نجوم تليجرام", "🪙 شحن عبر Bybit")
    kb.row("📲 التواصل واتساب")
    if is_admin(user_id):
        kb.row("🛠 لوحة الأدمن")
    return kb


def admin_menu_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("➕ إضافة رصيد", "➖ خصم رصيد")
    kb.row("📢 قناة اشتراك إجباري", "📣 إذاعة للكل")
    kb.row("🔙 القائمة الرئيسية")
    return kb


@bot.message_handler(commands=["start"])
def handle_start(message):
    user_id = message.from_user.id
    get_user(user_id)

    if not check_mandatory_sub(user_id):
        ch_text = "\n".join(mandatory_channels)
        bot.reply_to(
            message,
            f"⚠️ يجب الاشتراك في القنوات التالية أولاً لاستخدام البوت:\n{ch_text}\n\nبعد الاشتراك أرسل /start",
        )
        return

    bot.send_message(
        message.chat.id,
        "أهلاً بك! اختر من القائمة بالأسفل:",
        reply_markup=main_menu_keyboard(user_id),
    )


@bot.message_handler(func=lambda m: m.text == "💰 رصيدي")
def handle_balance(message):
    user = get_user(message.from_user.id)
    bot.reply_to(message, f"💵 رصيدك الحالي: ${user['balance']:.2f}")


@bot.message_handler(func=lambda m: m.text == "📱 شراء رقم / حساب")
def handle_buy_menu(message):
    kb = types.InlineKeyboardMarkup()
    for country, info in COUNTRIES_PRICES.items():
        final_p = calc_final_price(info["base_price"], is_number=info["is_number"])
        kb.add(
            types.InlineKeyboardButton(
                f"{country} — ${final_p:.2f}",
                callback_data=f"buy_country:{country}",
            )
        )
    # مثال لخدمة عامة غير رقمية (+0.10)
    general_price = calc_final_price(0.50, is_number=False)
    kb.add(
        types.InlineKeyboardButton(
            f"خدمة عامة — ${general_price:.2f}",
            callback_data="buy_general:service",
        )
    )
    bot.send_message(message.chat.id, "اختر الدولة أو الخدمة:", reply_markup=kb)


@bot.callback_query_handler(func=lambda call: call.data.startswith("buy_country:"))
def callback_buy_country(call):
    country = call.data.split(":", 1)[1]
    user_id = call.from_user.id
    user = get_user(user_id)
    info = COUNTRIES_PRICES.get(country)
    if not info:
        bot.answer_callback_query(call.id, "الدولة غير متاحة")
        return

    final_price = calc_final_price(info["base_price"], is_number=info["is_number"])
    if user["balance"] < final_price:
        bot.answer_callback_query(call.id, "رصيدك غير كافٍ", show_alert=True)
        return

    # استدعاء API الخاص بـ numshark لطلب الرقم
    api_res = call_numshark_api("get_number", {"country": country})
    user["balance"] = round(user["balance"] - final_price, 2)

    bot.edit_message_text(
        f"✅ تم تنفيذ الطلب ({country})\n"
        f"💳 السعر المخصوم: ${final_price:.2f}\n"
        f"📡 رد الخدمة: <code>{api_res}</code>",
        call.message.chat.id,
        call.message.message_id,
        parse_mode="HTML",
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("buy_general:"))
def callback_buy_general(call):
    user_id = call.from_user.id
    user = get_user(user_id)
    final_price = calc_final_price(0.50, is_number=False)
    if user["balance"] < final_price:
        bot.answer_callback_query(call.id, "رصيدك غير كافٍ", show_alert=True)
        return

    user["balance"] = round(user["balance"] - final_price, 2)
    bot.edit_message_text(
        f"✅ تم شراء الخدمة العامة بنجاح.\n💳 السعر المخصوم: ${final_price:.2f}",
        call.message.chat.id,
        call.message.message_id,
    )


@bot.message_handler(func=lambda m: m.text == "⭐ شحن نجوم تليجرام")
def handle_stars(message):
    # مثال: 50 نجمة مقابل $1.00 رصيد في البوت
    prices = [types.LabeledPrice(label="شحن رصيد ($1.00)", amount=50)]
    bot.send_invoice(
        message.chat.id,
        title="شحن رصيد البوت بالنجوم",
        description="إضافة $1.00 إلى رصيدك داخل البوت",
        payload="topup_1_usd",
        provider_token="",  # يُترك فارغاً لمدفوعات Telegram Stars
        currency="XTR",
        prices=prices,
    )


@bot.pre_checkout_query_handler(func=lambda query: True)
def handle_pre_checkout(pre_checkout_query):
    bot.answer_pre_checkout_query(pre_checkout_query.id, ok=True)


@bot.message_handler(content_types=["successful_payment"])
def handle_successful_payment(message):
    user = get_user(message.from_user.id)
    user["balance"] = round(user["balance"] + 1.00, 2)
    bot.reply_to(
        message,
        f"🎉 تم شحن النجوم بنجاح! رصيدك الآن: ${user['balance']:.2f}",
    )


@bot.message_handler(func=lambda m: m.text == "🪙 شحن عبر Bybit")
def handle_bybit(message):
    bot.reply_to(
        message,
        "🪙 للشحن عبر Bybit:\n"
        "حوّل المبلغ المطلوب إلى محفظة Bybit الخاصة بالإدارة، ثم أرسل صورة الإيصال أو رقم العملية (TxID) للأدمن لتأكيد الرصيد.",
    )


@bot.message_handler(func=lambda m: m.text == "📲 التواصل واتساب")
def handle_whatsapp(message):
    bot.reply_to(
        message,
        "📲 للتسليم أو المتابعة اليدوية عبر واتساب، تواصل مع الدعم هنا:\n"
        "https://wa.me/201000000000",  # بدّل الرقم برقم الواتساب الخاص بك
    )


# --- لوحة الأدمن ---
@bot.message_handler(func=lambda m: m.text == "🛠 لوحة الأدمن" and is_admin(m.from_user.id))
def handle_admin_panel(message):
    bot.send_message(
        message.chat.id,
        "🛠 أهلاً بك في لوحة الأدمن:",
        reply_markup=admin_menu_keyboard(),
    )


@bot.message_handler(func=lambda m: m.text == "🔙 القائمة الرئيسية")
def handle_back_main(message):
    bot.send_message(
        message.chat.id,
        "تم الرجوع للقائمة الرئيسية:",
        reply_markup=main_menu_keyboard(message.from_user.id),
    )


def process_add_balance(message):
    try:
        parts = message.text.strip().split()
        target_id = int(parts[0])
        amount = float(parts[1])
        user = get_user(target_id)
        user["balance"] = round(user["balance"] + amount, 2)
        bot.reply_to(message, f"✅ تم إضافة ${amount:.2f} للمستخدم {target_id}.")
    except Exception:
        bot.reply_to(message, "❌ الصيغة غلط. اكتب: `USER_ID AMOUNT` مثل: `123456789 5`", parse_mode="Markdown")


@bot.message_handler(func=lambda m: m.text == "➕ إضافة رصيد" and is_admin(m.from_user.id))
def ask_add_balance(message):
    msg = bot.reply_to(message, "أرسل: `USER_ID AMOUNT`", parse_mode="Markdown")
    bot.register_next_step_handler(msg, process_add_balance)


def process_deduct_balance(message):
    try:
        parts = message.text.strip().split()
        target_id = int(parts[0])
        amount = float(parts[1])
        user = get_user(target_id)
        user["balance"] = round(max(0.0, user["balance"] - amount), 2)
        bot.reply_to(message, f"✅ تم خصم ${amount:.2f} من المستخدم {target_id}.")
    except Exception:
        bot.reply_to(message, "❌ الصيغة غلط. اكتب: `USER_ID AMOUNT`", parse_mode="Markdown")


@bot.message_handler(func=lambda m: m.text == "➖ خصم رصيد" and is_admin(m.from_user.id))
def ask_deduct_balance(message):
    msg = bot.reply_to(message, "أرسل: `USER_ID AMOUNT`", parse_mode="Markdown")
    bot.register_next_step_handler(msg, process_deduct_balance)


def process_add_channel(message):
    ch = message.text.strip()
    if not ch.startswith("@"):
        ch = "@" + ch
    if ch not in mandatory_channels:
        mandatory_channels.append(ch)
    bot.reply_to(message, f"✅ تم إضافة القناة للاشتراك الإجباري: {ch}")


@bot.message_handler(func=lambda m: m.text == "📢 قناة اشتراك إجباري" and is_admin(m.from_user.id))
def ask_add_channel(message):
    msg = bot.reply_to(message, "أرسل يوزر القناة مثل: `@channel_name` (تأكد أن البوت أدمن فيها)")
    bot.register_next_step_handler(msg, process_add_channel)


def process_broadcast(message):
    text = message.text
    sent = 0
    for uid in list(users_db.keys()):
        try:
            bot.send_message(uid, text)
            sent += 1
        except Exception:
            pass
    bot.reply_to(message, f"📣 تم إرسال الإذاعة إلى {sent} مستخدم.")


@bot.message_handler(func=lambda m: m.text == "📣 إذاعة للكل" and is_admin(m.from_user.id))
def ask_broadcast(message):
    msg = bot.reply_to(message, "أرسل الرسالة التي تريد إذاعتها لجميع المستخدمين:")
    bot.register_next_step_handler(msg, process_broadcast)


if __name__ == "__main__":
    print("Bot is running...")
    bot.infinity_polling(skip_pending=True)
