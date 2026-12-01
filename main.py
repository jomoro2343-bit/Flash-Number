import html
import json
import logging
import os
from pathlib import Path
import aiohttp
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# إعداد السجلات (Logs) لمتابعة عمل البوت على Railway
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ==========================================
# 1. الإعدادات الرئيسية وبيانات الدفع والدعم
# ==========================================
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "9039181421"))
SUPPORT_USERNAME = "Flash_Support10"
MIN_DEPOSIT = 0.3

# إعدادات مزود الـ SMS API
SMS_API_URL = os.getenv("SMS_API_URL", "https://api.example.com/stubs/handler_api.php").strip()
SMS_API_KEY = os.getenv("SMS_API_KEY", "YOUR_SMS_API_KEY").strip()
PRICE_MARKUP = float(os.getenv("PRICE_MARKUP", "0.0"))

# قنوات الاشتراك الإجباري
REQUIRED_CHANNELS = [
    # "@YourChannel1",
    # "@YourChannel2",
]

PAYMENT_METHODS = {
    "FaucetPay": ("FaucetPay", "joahmed09099"),
    "Cwallet": ("Cwallet ID", "166380039"),
    "Bybit": ("Bybit ID", "592281473"),
    "TON": ("TON Address", "UQCBJt8hwmYa6DAr_PR4mpSK-DnDA2i9L86V8rzJ5ZwxFqiI"),
    "USDT_BEP20": ("USDT (BEP20)", "0xF4d0192045C7F7187e65c2EbAe8Bbd541B60Aba6"),
}

# ==========================================
# 2. حفظ الأرصدة في ملف JSON
# ==========================================
BALANCES_FILE = Path(os.getenv("BALANCES_FILE", "balances.json"))


def load_balances() -> dict[str, float]:
    if not BALANCES_FILE.exists():
        return {}
    try:
        with open(BALANCES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return {str(k): float(v) for k, v in data.items()}
    except Exception as e:
        logger.error(f"خطأ أثناء قراءة ملف الأرصدة: {e}")
        return {}


def save_balances(balances: dict[str, float]) -> None:
    try:
        BALANCES_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(BALANCES_FILE, "w", encoding="utf-8") as f:
            json.dump(balances, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"خطأ أثناء حفظ ملف الأرصدة: {e}")


user_balances: dict[str, float] = load_balances()


def get_balance(user_id: int) -> float:
    return round(user_balances.get(str(user_id), 0.0), 4)


def add_balance(user_id: int, amount: float) -> float:
    key = str(user_id)
    new_bal = round(get_balance(user_id) + amount, 4)
    user_balances[key] = new_bal
    save_balances(user_balances)
    return new_bal


def deduct_balance(user_id: int, amount: float) -> bool:
    current = get_balance(user_id)
    if current < amount:
        return False
    user_balances[str(user_id)] = round(current - amount, 4)
    save_balances(user_balances)
    return True


# ==========================================
# 3. تنظيف أسماء الخدمات (الدولة والسعر فقط)
# ==========================================
def format_service_button(raw_name: str, price: float | str) -> str:
    replacements = [
        "Telegram Account - ",
        "Telegram Account – ",
        "Telegram Account",
        "(fast code via API)",
        "(Fast code via API)",
        "fast code via API",
        "via API",
        "-",
        "–",
    ]
    cleaned = raw_name
    for item in replacements:
        cleaned = cleaned.replace(item, "")

    cleaned = " ".join(cleaned.split()).strip()
    return f"{cleaned} - ${price}"


# ==========================================
# 4. ربط مزود الـ SMS API
# ==========================================
async def fetch_sms_services() -> list[dict]:
    if not SMS_API_KEY or SMS_API_KEY == "YOUR_SMS_API_KEY" or "example.com" in SMS_API_URL:
        return [
            {"id": "us", "raw_name": "Telegram Account - United States (fast code via API)", "price": 0.40},
            {"id": "gb", "raw_name": "Telegram Account - United Kingdom (fast code via API)", "price": 0.45},
            {"id": "ca", "raw_name": "Telegram Account - Canada (fast code via API)", "price": 0.45},
        ]

    params = {
        "api_key": SMS_API_KEY,
        "action": "getPrices",
        "service": "tg",
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(SMS_API_URL, params=params, timeout=15) as resp:
                if resp.status != 200:
                    logger.error(f"فشل طلب SMS API بالحالة: {resp.status}")
                    return []
                data = await resp.json(content_type=None)

        services = []
        if isinstance(data, list):
            for idx, item in enumerate(data):
                raw_name = str(item.get("name") or item.get("country") or f"Country {idx + 1}")
                base_price = float(item.get("price") or item.get("cost") or 0.0)
                final_price = round(base_price + PRICE_MARKUP, 4)
                services.append({
                    "id": str(item.get("id") or item.get("country_id") or idx),
                    "raw_name": raw_name,
                    "price": final_price,
                })
        elif isinstance(data, dict):
            for country_key, details in data.items():
                if isinstance(details, dict):
                    raw_name = str(details.get("name") or details.get("country") or country_key)
                    base_price = float(details.get("price") or details.get("cost") or 0.0)
                else:
                    raw_name = str(country_key)
                    base_price = float(details)
                final_price = round(base_price + PRICE_MARKUP, 4)
                services.append({
                    "id": str(country_key),
                    "raw_name": raw_name,
                    "price": final_price,
                })
        return services
    except Exception as e:
        logger.error(f"خطأ أثناء الاتصال بـ SMS API: {e}")
        return []


async def purchase_sms_number(service_id: str) -> tuple[bool, str]:
    if not SMS_API_KEY or SMS_API_KEY == "YOUR_SMS_API_KEY" or "example.com" in SMS_API_URL:
        return True, f"+120255501{str(abs(hash(service_id)))[-2:]}"

    params = {
        "api_key": SMS_API_KEY,
        "action": "getNumber",
        "service": "tg",
        "country": service_id,
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(SMS_API_URL, params=params, timeout=15) as resp:
                text = (await resp.text()).strip()
                if resp.status == 200 and text:
                    return True, text
                return False, f"تعذر الحصول على رقم من المزود ({text or resp.status})."
    except Exception as e:
        logger.error(f"خطأ أثناء شراء الرقم من SMS API: {e}")
        return False, "حدث خطأ أثناء الاتصال بمزود الأرقام."


# ==========================================
# 5. التحقق من الاشتراك الإجباري
# ==========================================
async def check_subscription(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not REQUIRED_CHANNELS:
        return True

    for channel in REQUIRED_CHANNELS:
        try:
            member = await context.bot.get_chat_member(chat_id=channel, user_id=user_id)
            if member.status in ["left", "kicked"]:
                return False
        except Exception as e:
            logger.error(f"خطأ أثناء التحقق من القناة {channel}: {e}")
            return False
    return True


def build_subscription_keyboard() -> InlineKeyboardMarkup:
    rows = []
    for idx, channel in enumerate(REQUIRED_CHANNELS, start=1):
        clean_ch = channel.lstrip("@")
        rows.append([InlineKeyboardButton(f"📢 قناة الاشتراك {idx}", url=f"https://t.me/{clean_ch}")])
    rows.append([InlineKeyboardButton("✅ تحقق من الاشتراك", callback_data="verify_sub")])
    return InlineKeyboardMarkup(rows)


# ==========================================
# 6. القوائم والرسائل الأساسية
# ==========================================
def build_main_menu(user_id: int) -> InlineKeyboardMarkup:
    bal = get_balance(user_id)
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"💰 رصيدك: ${bal}", callback_data="noop")],
        [
            InlineKeyboardButton("📱 شراء رقم / خدمة", callback_data="buy_number"),
            InlineKeyboardButton("💳 شحن الرصيد", callback_data="deposit_menu"),
        ],
        [
            InlineKeyboardButton("🛠 الدعم الفني", url=f"https://t.me/{SUPPORT_USERNAME}"),
        ],
    ])


def build_deposit_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("FaucetPay", callback_data="pay_FaucetPay"),
            InlineKeyboardButton("Cwallet", callback_data="pay_Cwallet"),
        ],
        [
            InlineKeyboardButton("Bybit", callback_data="pay_Bybit"),
            InlineKeyboardButton("TON", callback_data="pay_TON"),
        ],
        [
            InlineKeyboardButton("USDT BEP20", callback_data="pay_USDT_BEP20"),
        ],
        [
            InlineKeyboardButton("🛠 الدعم الفني", url=f"https://t.me/{SUPPORT_USERNAME}"),
            InlineKeyboardButton("🔙 رجوع", callback_data="back_main"),
        ],
    ])


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    safe_name = html.escape(user.first_name or "مستخدم")

    if not await check_subscription(user.id, context):
        await update.message.reply_text(
            "⚠️ يجب الاشتراك في القنوات المطلوبة أولاً لاستخدام البوت:",
            reply_markup=build_subscription_keyboard(),
        )
        return

    text = (
        f"أهلاً بك يا <b>{safe_name}</b> في <b>Flash Number</b> ⚡\n\n"
        f"• الحد الأدنى للإيداع: <b>${MIN_DEPOSIT}</b>\n"
        f"• الدعم الفني: @{SUPPORT_USERNAME}\n\n"
        "اختر من القائمة بالأسفل للبدء:"
    )
    await update.message.reply_text(
        text=text,
        parse_mode="HTML",
        reply_markup=build_main_menu(user.id),
    )


# ==========================================
# 7. معالجة الأزرار (Callbacks)
# ==========================================
async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = query.from_user
    data = query.data
    safe_name = html.escape(user.first_name or "مستخدم")

    if data == "noop":
        await query.answer()
        return

    if data == "verify_sub":
        if await check_subscription(user.id, context):
            await query.answer("✅ تم التحقق من الاشتراك بنجاح!")
            await query.edit_message_text(
                text=f"أهلاً بك يا <b>{safe_name}</b> في <b>Flash Number</b> ⚡\nاختر من القائمة:",
                parse_mode="HTML",
                reply_markup=build_main_menu(user.id),
            )
        else:
            await query.answer("❌ لم تشترك في جميع القنوات بعد!", show_alert=True)
        return

    if not await check_subscription(user.id, context):
        await query.answer("⚠️ اشترك في القنوات أولاً.", show_alert=True)
        await query.edit_message_text(
            text="⚠️ يجب الاشتراك في القنوات المطلوبة أولاً:",
            reply_markup=build_subscription_keyboard(),
        )
        return

    await query.answer()

    if data == "back_main":
        text = (
            f"أهلاً بك يا <b>{safe_name}</b> في <b>Flash Number</b> ⚡\n\n"
            f"• الحد الأدنى للإيداع: <b>${MIN_DEPOSIT}</b>\n"
            f"• الدعم الفني: @{SUPPORT_USERNAME}"
        )
        await query.edit_message_text(
            text=text,
            parse_mode="HTML",
            reply_markup=build_main_menu(user.id),
        )

    elif data == "deposit_menu":
        deposit_text = (
            "💳 <b>قائمة وسائل الإيداع</b>\n\n"
            f"• الحد الأدنى للإيداع: <b>${MIN_DEPOSIT}</b>\n"
            "• اختر وسيلة الدفع لعرض العنوان أو المعرف الخاص بها، ثم أرسل <b>صورة إثبات الدفع</b> هنا في المحادثة."
        )
        await query.edit_message_text(
            text=deposit_text,
            parse_mode="HTML",
            reply_markup=build_deposit_menu(),
        )

    elif data.startswith("pay_"):
        method_key = data.replace("pay_", "", 1)
        if method_key in PAYMENT_METHODS:
            label, address = PAYMENT_METHODS[method_key]
            context.user_data["selected_payment_method"] = label

            detail_text = (
                f"🧾 <b>تفاصيل الإيداع عبر {html.escape(label)}</b>\n\n"
                f"• العنوان / المعرف: <code>{html.escape(address)}</code>\n"
                f"• الحد الأدنى للإيداع: <b>${MIN_DEPOSIT}</b>\n\n"
                "📸 بعد إتمام التحويل، قم بإرسال <b>صورة إثبات الدفع (Screenshot)</b> هنا ليتم مراجعتها وإضافة الرصيد."
            )
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("🛠 الدعم الفني", url=f"https://t.me/{SUPPORT_USERNAME}")],
                [InlineKeyboardButton("🔙 رجوع لوسائل الدفع", callback_data="deposit_menu")],
            ])
            await query.edit_message_text(
                text=detail_text,
                parse_mode="HTML",
                reply_markup=keyboard,
            )

    elif data == "buy_number":
        services = await fetch_sms_services()
        if not services:
            await query.edit_message_text(
                text="⚠️ لا توجد خدمات متاحة حالياً من المزود، حاول مرة أخرى لاحقاً.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔙 رجوع", callback_data="back_main")]
                ]),
            )
            return

        context.user_data["cached_services"] = services
        buttons = [
            [InlineKeyboardButton(format_service_button(srv["raw_name"], srv["price"]), callback_data=f"srv_{idx}")]
            for idx, srv in enumerate(services)
        ]
        buttons.append([InlineKeyboardButton("🔙 رجوع", callback_data="back_main")])

        await query.edit_message_text(
            text="🌍 <b>اختر الدولة والسعر المطلوب:</b>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(buttons),
        )

    elif data.startswith("srv_"):
        idx = int(data.replace("srv_", "", 1))
        services = context.user_data.get("cached_services") or await fetch_sms_services()
        if idx < 0 or idx >= len(services):
            await query.edit_message_text(
                text="⚠️ الخدمة غير متاحة، يرجى إعادة المحاولة.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔙 رجوع", callback_data="buy_number")]
                ]),
            )
            return

        srv = services[idx]
        price = float(srv["price"])
        current_bal = get_balance(user.id)

        if current_bal < price:
            await query.edit_message_text(
                text=(
                    "❌ رصيدك غير كافٍ لشراء هذه الخدمة.\n"
                    f"• سعر الخدمة: <b>${price}</b>\n"
                    f"• رصيدك الحالي: <b>${current_bal}</b>\n"
                    f"• الحد الأدنى للإيداع: <b>${MIN_DEPOSIT}</b>"
                ),
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("💳 شحن الرصيد", callback_data="deposit_menu")],
                    [InlineKeyboardButton("🔙 رجوع", callback_data="buy_number")],
                ]),
            )
            return

        ok, result = await purchase_sms_number(str(srv["id"]))
        if not ok:
            await query.edit_message_text(
                text=f"❌ {html.escape(result)}",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔙 رجوع", callback_data="buy_number")]
                ]),
            )
            return

        deduct_balance(user.id, price)
        new_bal = get_balance(user.id)
        clean_title = html.escape(format_service_button(srv["raw_name"], price))

        await query.edit_message_text(
            text=(
                "✅ <b>تم حجز الرقم بنجاح!</b>\n\n"
                f"• الخدمة: {clean_title}\n"
                f"• الرقم: <code>{html.escape(result)}</code>\n"
                f"• رصيدك المتبقي: <b>${new_bal}</b>"
            ),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="back_main")]
            ]),
        )

    elif data.startswith("approve_dep_") or data.startswith("reject_dep_"):
        if user.id != ADMIN_ID:
            await query.answer("⛔ هذا الإجراء مخصص للأدمن فقط.", show_alert=True)
            return

        base_caption = html.escape(query.caption or "")

        if data.startswith("approve_dep_"):
            target_user_id = int(data.replace("approve_dep_", "", 1))
            amount_to_add = MIN_DEPOSIT
            new_balance = add_balance(target_user_id, amount_to_add)

            await query.edit_message_caption(
                caption=base_caption + f"\n\n✅ <b>تمت الموافقة وإضافة ${amount_to_add}</b> (الرصيد الجديد: ${new_balance})",
                parse_mode="HTML",
            )
            try:
                await context.bot.send_message(
                    chat_id=target_user_id,
                    text=f"✅ تم تأكيد إيداعك وإضافة <b>${amount_to_add}</b> إلى رصيدك!\n💰 رصيدك الحالي: <b>${new_balance}</b>",
                    parse_mode="HTML",
                )
            except Exception as e:
                logger.error(f"تعذر إرسال رسالة التأكيد للمستخدم {target_user_id}: {e}")

        elif data.startswith("reject_dep_"):
            target_user_id = int(data.replace("reject_dep_", "", 1))
            await query.edit_message_caption(
                caption=base_caption + "\n\n❌ <b>تم رفض طلب الإيداع</b>",
                parse_mode="HTML",
            )
            try:
                await context.bot.send_message(
                    chat_id=target_user_id,
                    text=f"❌ تم رفض إثبات الدفع. إذا كنت ترى أن هناك خطأ، تواصل مع الدعم الفني: @{SUPPORT_USERNAME}",
                )
            except Exception as e:
                logger.error(f"تعذر إرسال رسالة الرفض للمستخدم {target_user_id}: {e}")


# ==========================================
# 8. استقبال صورة إثبات الدفع
# ==========================================
async def handle_payment_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    photo = update.message.photo[-1]
    selected_method = html.escape(context.user_data.get("selected_payment_method", "غير محدد"))
    safe_full_name = html.escape(user.full_name or "مستخدم")
    safe_username = f"@{html.escape(user.username)}" if user.username else "لا يوجد"

    await update.message.reply_text(
        "✅ تم استلام صورة إثبات الدفع بنجاح! سيتم مراجعتها وإضافة الرصيد لحسابك في أقرب وقت."
    )

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ تأكيد الإيداع", callback_data=f"approve_dep_{user.id}"),
            InlineKeyboardButton("❌ رفض", callback_data=f"reject_dep_{user.id}"),
        ]
    ])

    caption = (
        "📥 <b>طلب إيداع جديد (صورة إثبات)</b>\n"
        f"• الاسم: {safe_full_name}\n"
        f"• اليوزرنيم: {safe_username}\n"
        f"• ID المستخدم: <code>{user.id}</code>\n"
        f"• وسيلة الدفع: {selected_method}\n"
        f"• الحد الأدنى المحدد: ${MIN_DEPOSIT}"
    )

    await context.bot.send_photo(
        chat_id=ADMIN_ID,
        photo=photo.file_id,
        caption=caption,
        parse_mode="HTML",
        reply_markup=keyboard,
    )


# ==========================================
# 9. تشغيل البوت
# ==========================================
def main():
    if not BOT_TOKEN:
        raise ValueError("يرجى ضبط متغير البيئة BOT_TOKEN قبل تشغيل البوت.")

    application = Application.builder().token(BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CallbackQueryHandler(button_callback))
    application.add_handler(MessageHandler(filters.PHOTO, handle_payment_photo))

    logger.info("تشغيل البوت Flash Number...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
