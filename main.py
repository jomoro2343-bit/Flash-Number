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
BOT_TOKEN = os.getenv("BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
ADMIN_ID = int(os.getenv("ADMIN_ID", "9039181421"))
SUPPORT_USERNAME = "Flash_Support10"
MIN_DEPOSIT = 0.3

# إعدادات مزود الـ SMS API (ضع رابط الـ API ومفتاحك في Variables على Railway)
SMS_API_URL = os.getenv("SMS_API_URL", "https://api.example.com/stubs/handler_api.php")
SMS_API_KEY = os.getenv("SMS_API_KEY", "YOUR_SMS_API_KEY")
PRICE_MARKUP = float(os.getenv("PRICE_MARKUP", "0.0"))  # هامش ربح إضافي بالدولار لو تحب

# قنوات الاشتراك الإجباري (ضع يوزرنيم القنوات بدون @ أو ID القنوات بعد ترقية البوت أدمن)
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
# 2. حفظ الأرصدة في ملف JSON (بدل الذاكرة المؤقتة)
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
    """
    يحذف العبارات الزائدة مثل Telegram Account و Fast code via API
    ويُظهر اسم الدولة والسعر فقط.
    """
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
    """
    تجلب قائمة الدول/الخدمات والأسعار من الـ SMS API.
    إذا لم يتم ضبط مفتاح API حقيقي بعد، تُرجع قائمة افتراضية للتجربة.
    """
    if not SMS_API_KEY or SMS_API_KEY == "YOUR_SMS_API_KEY" or "example.com" in SMS_API_URL:
        return [
            {"id": "us", "raw_name": "Telegram Account - United States (fast code via API)", "price": 0.40},
            {"id": "gb", "raw_name": "Telegram Account - United Kingdom (fast code via API)", "price": 0.45},
            {"id": "ca", "raw_name": "Telegram Account - Canada (fast code via API)", "price": 0.45},
        ]

    params = {
        "api_key": SMS_API_KEY,
        "action": "getPrices",  # عدّل اسم action حسب توثيق مزود الـ API الخاص بك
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
    """
    تطلب شراء رقم من الـ SMS API وتُرجع (نجاح/فشل، الرقم أو رسالة الخطأ).
    """
    if not SMS_API_KEY or SMS_API_KEY == "YOUR_SMS_API_KEY" or "example.com" in SMS_API_URL:
        return True, f"+120255501{str(abs(hash(service_id)))[-2:]}"

    params = {
        "api_key": SMS_API_KEY,
        "action": "getNumber",  # عدّل اسم action حسب توثيق مزود الـ API الخاص بك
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
    if not await check_subscription(user.id, context):
        await update.message.reply_text(
            "⚠️ يجب الاشتراك في القنوات المطلوبة أولاً لاستخدام البوت:",
            reply_markup=build_subscription_keyboard(),
        )
        return

    text = (
        f"أهلاً بك يا {user.first_name} في **Flash Number** ⚡\n\n"
        f"• الحد الأدنى للإيداع: **${MIN_DEPOSIT}**\n"
        f"• الدعم الفني: @{SUPPORT_USERNAME}\n\n"
        "اختر من القائمة بالأسفل للبدء:"
    )
    await update.message.reply_text(
        text=text,
        parse_mode="Markdown",
        reply_markup=build_main_menu(user.id),
    )


# ==========================================
# 7. معالجة الأزرار (Callbacks)
# ==========================================
async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = query.from_user
    data = query.data

    if data == "noop":
        await query.answer()
        return

    if data == "verify_sub":
        if await check_subscription(user.id, context):
            await query.answer("✅ تم التحقق من الاشتراك بنجاح!")
            await query.edit_message_text(
                text=f"أهلاً بك يا {user.first_name} في **Flash Number** ⚡\nاختر من القائمة:",
                parse_mode="Markdown",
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
            f"أهلاً بك يا {user.first_name} في **Flash Number** ⚡\n\n"
            f"• الحد الأدنى للإيداع: **${MIN_DEPOSIT}**\n"
            f"• الدعم الفني: @{SUPPORT_USERNAME}"
        )
        await query.edit_message_text(
            text=text,
            parse_mode="Markdown",
            reply_markup=build_main_menu(user.id),
        )

    elif data == "deposit_menu":
        deposit_text = (
            "💳 **قائمة وسائل الإيداع**\n\n"
            f"• الحد الأدنى للإيداع: **${MIN_DEPOSIT}**\n"
            "• اختر وسيلة الدفع لعرض العنوان أو المعرف الخاص بها، ثم أرسل **صورة إثبات الدفع** هنا في المحادثة."
        )
        await query.edit_message_text(
            text=deposit_text,
            parse_mode="Markdown",
            reply_markup=build_deposit_menu(),
        )

    elif data.startswith("pay_"):
        method_key = data.replace("pay_", "", 1)
        if method_key in PAYMENT_METHODS:
            label, address = PAYMENT_METHODS[method_key]
            context.user_data["selected_payment_method"] = label

            detail_text = (
                f"🧾 **تفاصيل الإيداع عبر {label}**\n\n"
                f"• العنوان / المعرف: `{address}`\n"
                f"• الحد الأدنى للإيداع: **${MIN_DEPOSIT}**\n\n"
                "📸 بعد إتمام التحويل، قم بإرسال **صورة إثبات الدفع (Screenshot)** هنا ليتم مراجعتها وإضافة الرصيد."
            )
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("🛠 الدعم الفني", url=f"https://t.me/{SUPPORT_USERNAME}")],
                [InlineKeyboardButton("🔙 رجوع لوسائل الدفع", callback_data="deposit_menu")],
            ])
            await query.edit_message_text(
                text=detail_text,
                parse_mode="Markdown",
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
            text="🌍 **اختر الدولة والسعر المطلوب:**",
            parse_mode="Markdown",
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
                    f"❌ رصيدك غير كافٍ لشراء هذه الخدمة.\n"
                    f"• سعر الخدمة: **${price}**\n"
                    f"• رصيدك الحالي: **${current_bal}**\n"
                    f"• الحد الأدنى للإيداع: **${MIN_DEPOSIT}**"
                ),
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("💳 شحن الرصيد", callback_data="deposit_menu")],
                    [InlineKeyboardButton("🔙 رجوع", callback_data="buy_number")],
                ]),
            )
            return

        ok, result = await purchase_sms_number(str(srv["id"]))
        if not ok:
            await query.edit_message_text(
                text=f"❌ {result}",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔙 رجوع", callback_data="buy_number")]
                ]),
            )
            return

        deduct_balance(user.id, price)
        new_bal = get_balance(user.id)
        clean_title = format_service_button(srv["raw_name"], price)

        await query.edit_message_text(
            text=(
                f"✅ **تم حجز الرقم بنجاح!**\n\n"
                f"• الخدمة: {clean_title}\n"
                f"• الرقم: `{result}`\n"
                f"• رصيدك المتبقي: **${new_bal}**"
            ),
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="back_main")]
            ]),
        )

    # أزرار الأدمن لتأكيد أو رفض الإيداع من صورة الإثبات
    elif data.startswith("approve_dep_") or data.startswith("reject_dep_"):
        if user.id != ADMIN_ID:
            await query.answer("⛔ هذا الإجراء مخصص للأدمن فقط.", show_alert=True)
            return

        if data.startswith("approve_dep_"):
            target_user_id = int(data.replace("approve_dep_", "", 1))
            amount_to_add = MIN_DEPOSIT
            new_balance = add_balance(target_user_id, amount_to_add)

            await query.edit_message_caption(
                caption=(query.caption or "") + f"\n\n✅ **تمت الموافقة وإضافة ${amount_to_add}** (الرصيد الجديد: ${new_balance})",
                parse_mode="Markdown",
            )
            try:
                await context.bot.send_message(
                    chat_id=target_user_id,
                    text=f"✅ تم تأكيد إيداعك وإضافة **${amount_to_add}** إلى رصيدك!\n💰 رصيدك الحالي: **${new_balance}**",
                    parse_mode="Markdown",
                )
            except Exception as e:
                logger.error(f"تعذر إرسال رسالة التأكيد للمستخدم {target_user_id}: {e}")

        elif data.startswith("reject_dep_"):
            target_user_id = int(data.replace("reject_dep_", "", 1))
            await query.edit_message_caption(
                caption=(query.caption or "") + "\n\n❌ **تم رفض طلب الإيداع**",
                parse_mode="Markdown",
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
    selected_method = context.user_data.get("selected_payment_method", "غير محدد")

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
        "📥 **طلب إيداع جديد (صورة إثبات)**\n"
        f"• الاسم: {user.full_name}\n"
        f"• اليوزرنيم: @{user.username if user.username else 'لا يوجد'}\n"
        f"• ID المستخدم: `{user.id}`\n"
        f"• وسيلة الدفع: {selected_method}\n"
        f"• الحد الأدنى المحدد: ${MIN_DEPOSIT}"
    )

    await context.bot.send_photo(
        chat_id=ADMIN_ID,
        photo=photo.file_id,
        caption=caption,
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


# ==========================================
# 9. تشغيل البوت
# ==========================================
def main():
    if not BOT_TOKEN or BOT_TOKEN == "YOUR_BOT_TOKEN_HERE":
        raise ValueError("يرجى ضبط متغير البيئة BOT_TOKEN قبل تشغيل البوت.")

    application = Application.builder().token(BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CallbackQueryHandler(button_callback))
    application.add_handler(MessageHandler(filters.PHOTO, handle_payment_photo))

    logger.info("تشغيل البوت Flash Number...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
