import os
import telebot
from telebot import types
import requests

BOT_TOKEN = "9293423863:AAGo3O8Fta4YFM6UaX_o5g8VEyEEGpADCG0"
API_URL = "https://tg-store-bot-production.up.railway.app/api/v2"
API_KEY = os.getenv("NUMBERS_API_KEY", "").strip()

ADMIN_ID = 9039181421

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

users_db = {}

PAYMENT_METHODS = {
    "usdt_bep20": {
        "title": "💵 USDT (BEP20)",
        "details": "العنوان: <code>ضع_عنوان_USDT_BEP20_هنا</code>",
    },
    "usdt_trc20": {
        "title": "💵 USDT (TRC20)",
        "details": "العنوان: <code>ضع_عنوان_USDT_TRC20_هنا</code>",
    },
    "trx": {
        "title": "⚡ TRX (TRON)",
        "details": "العنوان: <code>ضع_عنوان_TRX_هنا</code>",
    },
    "ltc": {
        "title": "🪙 Litecoin (LTC)",
        "details": "العنوان: <code>ضع_عنوان_LTC_هنا</code>",
    },
    "ton": {
        "title": "💎 TON",
        "details": "العنوان: <code>ضع_عنوان_TON_هنا</code>\nMemo/Comment (إن وجد): <code>لا_يوجد</code>",
    },
    "bybit_uid": {
        "title": "🟡 Bybit UID",
        "details": "Bybit UID: <code>ضع_Bybit_UID_هنا</code>",
    },
}


def get_user(user_id: int) -> dict:
    if user_id not in users_db:
        users_db[user_id] = {"balance": 0.0}
    return users_db[user_id]


def calc_price(base_price: float, category_text: str = "", service_name: str = "") -> float:
    base = float(base_price)
    combined = f"{category_text} {service_name}"

    if "الرشق" in combined or "رشق" in combined:
        return round(base + 0.03, 2)
    if any(word in combined for word in ["رقم", "أرقام", "حساب", "حسابات", "جلسة", "جلسات"]):
        return round(base + 0.05, 2)
    return round(base + 0.10, 2)


def call_api(action: str, params: dict = None) -> dict:
    payload = {"key": API_KEY, "action": action}
    if params:
        payload.update(params)
    try:
        resp = requests.post(API_URL, data=payload, timeout=20)
        return resp.json()
    except Exception as e:
        print(f"API Error ({action}): {e}")
        return {"error": "Connection error"}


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
    if user_id == ADMIN_ID:
        kb.add(types.KeyboardButton("🛠 لوحة التحكم"))
    return kb


@bot.message_handler(commands=["start"])
def start(message: types.Message):
    user_id = message.from_user.id
    user = get_user(user_id)
    bal = user["balance"]
    text = (
        "🔥 <b>أهلاً بك في المتجر الرسمي</b>\n\n"
        f"🆔 معرفك: <code>{user_id}</code>\n"
        f"💰 رصيدك الحالي: <b>${bal:.2f}</b>"
    )
    bot.send_message(message.chat.id, text, reply_markup=main_menu(user_id))


@bot.message_handler(
    func=lambda m: m.text
    in [
        "🛒 شراء حساب تيليجرام جاهز",
        "🔑 جلسات تيليجرام",
        "💬 شحن تطبيقات الشات",
        "⭐ اشتراكات VIP",
        "🌟 النجوم",
        "🚀 الرشق",
    ]
)
def category_handler(message: types.Message):
    category_text = message.text or ""
    bot.send_message(message.chat.id, "⏳ جاري جلب الخدمات من السيرفر...")
    data = call_api("services")

    if isinstance(data, dict) and "error" in data:
        bot.send_message(message.chat.id, "⚠️ تعذر الاتصال بمزود الخدمة حالياً.")
        return

    if not isinstance(data, list):
        bot.send_message(message.chat.id, "⚠️ لا توجد بيانات خدمات صالحة حالياً.")
        return

    kb = types.InlineKeyboardMarkup(row_width=1)
    found = False

    for item in data:
        try:
            base_price = float(item.get("price", 0))
        except (ValueError, TypeError):
            continue

        name = str(item.get("name", "خدمة"))
        srv_id = item.get("service", item.get("id"))
        if srv_id is None:
            continue

        final_price = calc_price(base_price, category_text=category_text, service_name=name)
        kb.add(
            types.InlineKeyboardButton(
                f"{name} — ${final_price:.2f}",
                callback_data=f"buy_{srv_id}_{final_price:.2f}",
            )
        )
        found = True

    if not found:
        bot.send_message(message.chat.id, "⚠️ لا توجد خدمات متاحة في هذا القسم حالياً.")
    else:
        bot.send_message(
            message.chat.id,
            f"🌐 <b>اختر الخدمة المطلوبة من ({category_text}):</b>",
            reply_markup=kb,
        )


@bot.callback_query_handler(func=lambda call: call.data.startswith("buy_"))
def handle_purchase(call: types.CallbackQuery):
    user_id = call.from_user.id
    parts = call.data.split("_")
    if len(parts) < 3:
        bot.answer_callback_query(call.id, "بيانات غير صالحة", show_alert=True)
        return

    service_id = "_".join(parts[1:-1])
    price = float(parts[-1])

    user = get_user(user_id)
    if user["balance"] < price:
        bot.answer_callback_query(call.id, "❌ رصيدك غير كافٍ لإتمام الطلب.", show_alert=True)
        return

    bot.answer_callback_query(call.id, "⏳ جاري تنفيذ الطلب...")
    api_res = call_api(
        "add",
        {
            "service": service_id,
            "link": f"https://t.me/user_{user_id}",
            "quantity": 1,
        },
    )

    if isinstance(api_res, dict) and "order" in api_res:
        user["balance"] = round(user["balance"] - price, 2)
        bot.edit_message_text(
            "✅ <b>تم تأكيد طلبك بنجاح!</b>\n"
            f"🆔 رقم الطلب: <code>{api_res['order']}</code>\n"
            f"💵 المبلغ المخصوم: <b>${price:.2f}</b>\n"
            f"💰 رصيدك المتبقي: <b>${user['balance']:.2f}</b>",
            call.message.chat.id,
            call.message.message_id,
        )
    else:
        err_msg = api_res.get("error", "تعذر تنفيذ الطلب من المزود.") if isinstance(api_res, dict) else "تعذر تنفيذ الطلب."
        bot.send_message(call.message.chat.id, f"⚠️ {err_msg}")


@bot.message_handler(func=lambda m: m.text == "💳 شحن الرصيد")
def deposit(message: types.Message):
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("💵 USDT BEP20", callback_data="pay_usdt_bep20"),
        types.InlineKeyboardButton("💵 USDT TRC20", callback_data="pay_usdt_trc20"),
    )
    kb.add(
        types.InlineKeyboardButton("⚡ TRX", callback_data="pay_trx"),
        types.InlineKeyboardButton("🪙 Litecoin", callback_data="pay_ltc"),
    )
    kb.add(
        types.InlineKeyboardButton("💎 TON", callback_data="pay_ton"),
        types.InlineKeyboardButton("🟡 Bybit UID", callback_data="pay_bybit_uid"),
    )
    bot.send_message(
        message.chat.id,
        "💳 <b>اختر وسيلة الشحن المناسبة لك:</b>\n\nبعد التحويل، أرسل صورة الإيصال أو رقم العملية (TxID) للأدمن لتأكيد الرصيد.",
        reply_markup=kb,
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("pay_"))
def handle_payment_method(call: types.CallbackQuery):
    method_key = call.data.replace("pay_", "", 1)
    method = PAYMENT_METHODS.get(method_key)
    if not method:
        bot.answer_callback_query(call.id, "وسيلة غير متاحة", show_alert=True)
        return

    text = (
        f"<b>{method['title']}</b>\n\n"
        f"{method['details']}\n\n"
        "📌 بعد إتمام التحويل، أرسل إثبات الدفع (صورة أو TxID) ليتم إضافة الرصيد لحسابك."
    )
    bot.edit_message_text(text, call.message.chat.id, call.message.message_id)


@bot.message_handler(func=lambda m: m.text == "👤 حسابي")
def profile(message: types.Message):
    user_id = message.from_user.id
    bal = get_user(user_id)["balance"]
    bot.send_message(
        message.chat.id,
        "👤 <b>معلومات حسابك:</b>\n\n"
        f"🆔 المعرف: <code>{user_id}</code>\n"
        f"💰 الرصيد: <b>${bal:.2f}</b>",
    )


if __name__ == "__main__":
    print("Bot is running...")
    bot.infinity_polling(skip_pending=True)
