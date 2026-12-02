import html
import json
import logging
import os
from pathlib import Path
import aiohttp
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# إعداد السجلات
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ==========================================
# 1. الإعدادات الأساسية
# ==========================================
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "9039181421"))
SUPPORT_USERNAME = "Flash_Support10"
MIN_DEPOSIT = 0.25
WELCOME_PHOTO_URL = os.getenv(
    "WELCOME_PHOTO_URL",
    "https://via.placeholder.com/800x450.png?text=Flash+Number",
).strip()

SMS_API_URL = os.getenv(
    "SMS_API_URL",
    "https://tg-store-bot-production.up.railway.app/api/v2",
).strip().rstrip("/")

SMS_API_KEY = os.getenv(
    "SMS_API_KEY",
    "sk_5ep0n9avFZbXeoaE4a8bHXcD_rQJSfImEnn06GsIAcw",
).strip()

PRICE_MARKUP = float(os.getenv("PRICE_MARKUP", "0.0"))

REQUIRED_CHANNELS = [
    # "@Flash_number22",
    # "@flash_number223",
    # "@freemoney2223",
]

PAYMENT_METHODS = {
    "FaucetPay": ("FaucetPay", "joahmed09099"),
    "Cwallet": ("Cwallet ID", "166380039"),
    "Bybit": ("Bybit ID", "592281473"),
    "TON": ("TON Address", "UQCBJt8hwmYa6DAr_PR4mpSK-DnDA2i9L86V8rzJ5ZwxFqiI"),
    "USDT_BEP20": ("USDT (BEP20)", "0xF4d0192045C7F7187e65c2EbAe8Bbd541B60Aba6"),
}

# ==========================================
# 2. حفظ الأرصدة والطلبات المعلقة
# ==========================================
BALANCES_FILE = Path(os.getenv("BALANCES_FILE", "balances.json"))
pending_approvals: dict[int, dict] = {}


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
        "Telegram Session - ",
        "Telegram Session – ",
        "Telegram Session",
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
# 4. جلب وشراء (الحسابات / الجلسات) من /api/v2
# ==========================================
def _api_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {SMS_API_KEY}",
        "X-API-Key": SMS_API_KEY,
        "Accept": "application/json",
    }


def _normalize_items(raw_data, category: str) -> list[dict]:
    if isinstance(raw_data, dict):
        for container_key in ["data", "items", "services", "countries", "products", category]:
            if container_key in raw_data and isinstance(raw_data[container_key], (list, dict)):
                raw_data = raw_data[container_key]
                break

    items: list[dict] = []
    if isinstance(raw_data, list):
        for idx, item in enumerate(raw_data):
            if not isinstance(item, dict):
                continue
            item_type = str(item.get("type") or item.get("category") or "").lower()
            if item_type and category == "accounts" and "session" in item_type:
                continue
            if item_type and category == "sessions" and "session" not in item_type:
                continue

            raw_name = str(
                item.get("name")
                or item.get("country_name")
                or item.get("country")
                or item.get("title")
                or f"Country {idx + 1}"
            )
            base_price = float(
                item.get("price")
                or item.get("cost")
                or item.get("amount")
                or 0.0
            )
            items.append({
                "id": str(item.get("id") or item.get("country_id") or item.get("code") or idx),
                "raw_name": raw_name,
                "price": round(base_price + PRICE_MARKUP, 4),
            })
    elif isinstance(raw_data, dict):
        for country_key, details in raw_data.items():
            if isinstance(details, dict):
                raw_name = str(
                    details.get("name")
                    or details.get("country_name")
                    or details.get("country")
                    or country_key
                )
                base_price = float(details.get("price") or details.get("cost") or 0.0)
                item_id = str(details.get("id") or country_key)
            else:
                raw_name = str(country_key)
                base_price = float(details or 0.0)
                item_id = str(country_key)
            items.append({
                "id": item_id,
                "raw_name": raw_name,
                "price": round(base_price + PRICE_MARKUP, 4),
            })
    return items


async def fetch_api_items(category: str) -> list[dict]:
    """
    category: "accounts" أو "sessions"
    """
    endpoints_to_try = [
        (f"{SMS_API_URL}/{category}", {"api_key": SMS_API_KEY}),
        (f"{SMS_API_URL}/items", {"api_key": SMS_API_KEY, "type": category}),
        (f"{SMS_API_URL}/prices", {"api_key": SMS_API_KEY, "type": category}),
        (SMS_API_URL, {"api_key": SMS_API_KEY, "action": "getPrices", "type": category}),
    ]

    try:
        async with aiohttp.ClientSession(headers=_api_headers()) as session:
            for url, params in endpoints_to_try:
                async with session.get(url, params=params, timeout=15) as resp:
                    if resp.status != 200:
                        continue
                    try:
                        data = await resp.json(content_type=None)
                    except Exception:
                        continue
                    parsed = _normalize_items(data, category)
                    if parsed:
                        return parsed
                    logger.info(f"API response from {url} for {category}: {str(data)[:300]}")
        return []
    except Exception as e:
        logger.error(f"خطأ أثناء جلب {category} من API: {e}")
        return []


async def purchase_api_item(category: str, item_id: str) -> tuple[bool, str]:
    endpoints_to_try = [
        ("POST", f"{SMS_API_URL}/{category}/buy", {"api_key": SMS_API_KEY, "id": item_id, "country": item_id}),
        ("POST", f"{SMS_API_URL}/buy", {"api_key": SMS_API_KEY, "type": category, "id": item_id, "country": item_id}),
        ("GET", f"{SMS_API_URL}/buy", {"api_key": SMS_API_KEY, "type": category, "id": item_id, "country": item_id}),
        ("GET", SMS_API_URL, {"api_key": SMS_API_KEY, "action": "buy", "type": category, "id": item_id, "country": item_id}),
    ]

    try:
        async with aiohttp.ClientSession(headers=_api_headers()) as session:
            for method, url, payload in endpoints_to_try:
                if method == "POST":
                    async with session.post(url, json=payload, timeout=15) as resp:
                        if resp.status not in (200, 201):
                            continue
                        raw_text = (await resp.text()).strip()
                else:
                    async with session.get(url, params=payload, timeout=15) as resp:
                        if resp.status not in (200, 201):
                            continue
                        raw_text = (await resp.text()).strip()

                if not raw_text:
                    continue

                try:
                    parsed = json.loads(raw_text)
                    if isinstance(parsed, dict):
                        if parsed.get("ok") is False or parsed.get("success") is False or parsed.get("error"):
                            return False, str(parsed.get("error") or parsed.get("message") or "فشل الشراء من المزود.")
                        inner = parsed.get("data") if isinstance(parsed.get("data"), dict) else parsed
                        details = (
                            inner.get("phone")
                            or inner.get("number")
                            or inner.get("session")
                            or inner.get("session_string")
                            or inner.get("account")
                            or inner.get("value")
                            or raw_text
                        )
                        return True, str(details)
                except json.JSONDecodeError:
                    return True, raw_text

        return False, "تعذر إتمام عملية الشراء من المزود، راجع سجل البوت للتفاصيل."
    except Exception as e:
        logger.error(f"خطأ أثناء شراء {category}: {e}")
        return False, "حدث خطأ أثناء الاتصال بالمزود."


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
# 6. الواجهة الرئيسية والأزرار الخمسة
# ==========================================
def build_main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📱 شراء حسابات", callback_data="menu_accounts"),
            InlineKeyboardButton("🔐 شراء جلسات", callback_data="menu_sessions"),
        ],
        [
            InlineKeyboardButton("💳 الشحن والرصيد", callback_data="deposit_menu"),
            InlineKeyboardButton("🛠 الدعم", url=f"https://t.me/{SUPPORT_USERNAME}"),
        ],
        [
            InlineKeyboardButton("ℹ️ معلوماتي", callback_data="my_info"),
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
            InlineKeyboardButton("🛠 الدعم", url=f"https://t.me/{SUPPORT_USERNAME}"),
            InlineKeyboardButton("🔙 رجوع", callback_data="back_main"),
        ],
    ])


async def send_main_interface(update: Update, context: ContextTypes.DEFAULT_TYPE, edit: bool = False):
    user = update.effective_user
    safe_name = html.escape(user.first_name or "مستخدم")
    bal = get_balance(user.id)

    caption = (
        f"أهلاً بك يا <b>{safe_name}</b> في <b>Flash Number</b> ⚡\n\n"
        f"• رصيدك الحالي: <b>${bal}</b>\n"
        f"• الحد الأدنى للإيداع: <b>${MIN_DEPOSIT}</b>\n"
        f"• الدعم الفني: @{SUPPORT_USERNAME}\n\n"
        "اختر من القائمة بالأسفل:"
    )
    keyboard = build_main_menu()

    if edit and update.callback_query:
        try:
            await update.callback_query.edit_message_media(
                media=InputMediaPhoto(media=WELCOME_PHOTO_URL, caption=caption, parse_mode="HTML"),
                reply_markup=keyboard,
            )
            return
        except Exception:
            try:
                await update.callback_query.edit_message_caption(
                    caption=caption,
                    parse_mode="HTML",
                    reply_markup=keyboard,
                )
                return
            except Exception:
                pass

    await update.effective_chat.send_photo(
        photo=WELCOME_PHOTO_URL,
        caption=caption,
        parse_mode="HTML",
        reply_markup=keyboard,
    )


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not await check_subscription(user.id, context):
        await update.message.reply_text(
            "⚠️ يجب الاشتراك في القنوات المطلوبة أولاً لاستخدام البوت:",
            reply_markup=build_subscription_keyboard(),
        )
        return
    await send_main_interface(update, context, edit=False)


async def reply_or_edit_text(query, text: str, reply_markup: InlineKeyboardMarkup):
    try:
        await query.edit_message_text(text=text, parse_mode="HTML", reply_markup=reply_markup)
    except Exception:
        try:
            await query.edit_message_caption(caption=text, parse_mode="HTML", reply_markup=reply_markup)
        except Exception:
            await query.message.reply_text(text=text, parse_mode="HTML", reply_markup=reply_markup)


# ==========================================
# 7. لوحة الأدمن لتحديد مبلغ الإيداع يدوياً
# ==========================================
async def handle_admin_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user.id != ADMIN_ID or user.id not in pending_approvals:
        return

    text = (update.message.text or "").strip()
    req = pending_approvals[user.id]

    if text in ["إلغاء", "الغاء", "/cancel"]:
        del pending_approvals[user.id]
        await update.message.reply_text("✅ تم إلغاء عملية تحديد مبلغ الإيداع.")
        return

    try:
        amount = float(text.replace(",", "."))
    except ValueError:
        await update.message.reply_text(
            "❌ من فضلك أرسل رقماً صحيحاً فقط (مثال: <code>0.25</code> أو <code>1.5</code>).",
            parse_mode="HTML",
        )
        return

    if amount < MIN_DEPOSIT:
        await update.message.reply_text(
            f"⚠️ المبلغ يجب ألا يقل عن الحد الأدنى للإيداع <b>${MIN_DEPOSIT}</b>.",
            parse_mode="HTML",
        )
        return

    del pending_approvals[user.id]
    target_user_id = req["target_user_id"]
    amount = round(amount, 4)
    new_balance = add_balance(target_user_id, amount)

    try:
        await context.bot.edit_message_caption(
            chat_id=req["chat_id"],
            message_id=req["message_id"],
            caption=req["base_caption"]
            + f"\n\n✅ <b>تمت الموافقة وإضافة ${amount}</b> (الرصيد الجديد: ${new_balance})",
            parse_mode="HTML",
        )
    except Exception as e:
        logger.error(f"تعذر تحديث كابتشن طلب الإيداع: {e}")

    try:
        await context.bot.send_message(
            chat_id=target_user_id,
            text=(
                f"✅ تم تأكيد إيداعك وإضافة <b>${amount}</b> إلى رصيدك!\n"
                f"💰 رصيدك الحالي: <b>${new_balance}</b>"
            ),
            parse_mode="HTML",
        )
    except Exception as e:
        logger.error(f"تعذر إرسال رسالة التأكيد للمستخدم {target_user_id}: {e}")

    await update.message.reply_text(
        f"✅ تمت إضافة <b>${amount}</b> للمستخدم <code>{target_user_id}</code>.\n"
        f"💰 رصيده الجديد: <b>${new_balance}</b>",
        parse_mode="HTML",
    )


# ==========================================
# 8. معالجة الأزرار (Callbacks)
# ==========================================
async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = query.from_user
    data = query.data
    await query.answer()

    if data == "verify_sub":
        if await check_subscription(user.id, context):
            await send_main_interface(update, context, edit=True)
        else:
            await query.answer("❌ لم تشترك في جميع القنوات بعد!", show_alert=True)
        return

    if not await check_subscription(user.id, context):
        await reply_or_edit_text(
            query,
            "⚠️ يجب الاشتراك في القنوات المطلوبة أولاً:",
            build_subscription_keyboard(),
        )
        return

    if data == "back_main":
        await send_main_interface(update, context, edit=True)

    elif data == "my_info":
        bal = get_balance(user.id)
        safe_name = html.escape(user.first_name or "مستخدم")
        safe_user = f"@{html.escape(user.username)}" if user.username else "لا يوجد"
        info_text = (
            "ℹ️ <b>معلوماتي</b>\n\n"
            f"• الاسم: <b>{safe_name}</b>\n"
            f"• اليوزرنيم: {safe_user}\n"
            f"• الآيدي (ID): <code>{user.id}</code>\n"
            f"• رصيدك الحالي: <b>${bal}</b>\n"
            f"• الحد الأدنى للإيداع: <b>${MIN_DEPOSIT}</b>"
        )
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("💳 الشحن والرصيد", callback_data="deposit_menu")],
            [InlineKeyboardButton("🔙 رجوع", callback_data="back_main")],
        ])
        await reply_or_edit_text(query, info_text, keyboard)

    elif data == "deposit_menu":
        bal = get_balance(user.id)
        deposit_text = (
            "💳 <b>الشحن والرصيد</b>\n\n"
            f"• رصيدك الحالي: <b>${bal}</b>\n"
            f"• الحد الأدنى للإيداع: <b>${MIN_DEPOSIT}</b>\n"
            "• اختر وسيلة الدفع لعرض البيانات ثم أرسل <b>صورة إثبات الدفع</b> هنا."
        )
        await reply_or_edit_text(query, deposit_text, build_deposit_menu())

    elif data.startswith("pay_"):
        method_key = data.replace("pay_", "", 1)
        if method_key in PAYMENT_METHODS:
            label, address = PAYMENT_METHODS[method_key]
            context.user_data["selected_payment_method"] = label
            detail_text = (
                f"🧾 <b>تفاصيل الإيداع عبر {html.escape(label)}</b>\n\n"
                f"• العنوان / المعرف: <code>{html.escape(address)}</code>\n"
                f"• الحد الأدنى للإيداع: <b>${MIN_DEPOSIT}</b>\n\n"
                "📸 بعد إتمام التحويل، قم بإرسال <b>صورة إثبات الدفع</b> هنا."
            )
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("🛠 الدعم", url=f"https://t.me/{SUPPORT_USERNAME}")],
                [InlineKeyboardButton("🔙 رجوع لوسائل الدفع", callback_data="deposit_menu")],
            ])
            await reply_or_edit_text(query, detail_text, keyboard)

    elif data in ["menu_accounts", "menu_sessions"]:
        category = "accounts" if data == "menu_accounts" else "sessions"
        title = (
            "📱 <b>شراء حسابات — اختر الدولة والسعر:</b>"
            if category == "accounts"
            else "🔐 <b>شراء جلسات — اختر الدولة والسعر:</b>"
        )

        items = await fetch_api_items(category)
        if not items:
            await reply_or_edit_text(
                query,
                "⚠️ لا توجد عناصر متاحة حالياً من الـ API، حاول مرة أخرى لاحقاً.",
                InlineKeyboardMarkup([[InlineKeyboardButton("🔙 رجوع", callback_data="back_main")]]),
            )
            return

        context.user_data[f"cached_{category}"] = items
        prefix = "buy_acc_" if category == "accounts" else "buy_ses_"
        buttons = [
            [InlineKeyboardButton(format_service_button(it["raw_name"], it["price"]), callback_data=f"{prefix}{idx}")]
            for idx, it in enumerate(items)
        ]
        buttons.append([InlineKeyboardButton("🔙 رجوع", callback_data="back_main")])
        await reply_or_edit_text(query, title, InlineKeyboardMarkup(buttons))

    elif data.startswith("buy_acc_") or data.startswith("buy_ses_"):
        is_acc = data.startswith("buy_acc_")
        category = "accounts" if is_acc else "sessions"
        prefix = "buy_acc_" if is_acc else "buy_ses_"
        back_cb = "menu_accounts" if is_acc else "menu_sessions"

        idx = int(data.replace(prefix, "", 1))
        items = context.user_data.get(f"cached_{category}") or await fetch_api_items(category)
        if idx < 0 or idx >= len(items):
            await reply_or_edit_text(
                query,
                "⚠️ العنصر غير متاح، يرجى إعادة المحاولة.",
                InlineKeyboardMarkup([[InlineKeyboardButton("🔙 رجوع", callback_data=back_cb)]]),
            )
            return

        item = items[idx]
        price = float(item["price"])
        current_bal = get_balance(user.id)

        if current_bal < price:
            await reply_or_edit_text(
                query,
                (
                    "❌ رصيدك غير كافٍ لإتمام الشراء.\n"
                    f"• السعر المطلوب: <b>${price}</b>\n"
                    f"• رصيدك الحالي: <b>${current_bal}</b>\n"
                    f"• الحد الأدنى للإيداع: <b>${MIN_DEPOSIT}</b>"
                ),
                InlineKeyboardMarkup([
                    [InlineKeyboardButton("💳 الشحن والرصيد", callback_data="deposit_menu")],
                    [InlineKeyboardButton("🔙 رجوع", callback_data=back_cb)],
                ]),
            )
            return

        ok, result = await purchase_api_item(category, str(item["id"]))
        if not ok:
            await reply_or_edit_text(
                query,
                f"❌ {html.escape(result)}",
                InlineKeyboardMarkup([[InlineKeyboardButton("🔙 رجوع", callback_data=back_cb)]]),
            )
            return

        deduct_balance(user.id, price)
        new_bal = get_balance(user.id)
        clean_title = html.escape(format_service_button(item["raw_name"], price))
        kind_label = "الحساب" if is_acc else "الجلسة"

        await reply_or_edit_text(
            query,
            (
                f"✅ <b>تم شراء {kind_label} بنجاح!</b>\n\n"
                f"• التفاصيل: {clean_title}\n"
                f"• البيانات: <code>{html.escape(result)}</code>\n"
                f"• رصيدك المتبقي: <b>${new_bal}</b>"
            ),
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="back_main")]]),
        )

    elif data.startswith("approve_dep_") or data.startswith("reject_dep_"):
        if user.id != ADMIN_ID:
            await query.answer("⛔ هذا الإجراء مخصص للأدمن فقط.", show_alert=True)
            return

        base_caption = html.escape(query.caption or "")

        if data.startswith("approve_dep_"):
            target_user_id = int(data.replace("approve_dep_", "", 1))
            pending_approvals[user.id] = {
                "target_user_id": target_user_id,
                "chat_id": query.message.chat_id,
                "message_id": query.message.message_id,
                "base_caption": base_caption,
            }
            await context.bot.send_message(
                chat_id=user.id,
                text=(
                    f"💵 أرسل الآن مبلغ الإيداع بالدولار لإضافته للمستخدم <code>{target_user_id}</code>\n"
                    f"(الحد الأدنى: <b>${MIN_DEPOSIT}</b>، أو أرسل <code>إلغاء</code>)"
                ),
                parse_mode="HTML",
            )

        elif data.startswith("reject_dep_"):
            target_user_id = int(data.replace("reject_dep_", "", 1))
            await query.edit_message_caption(
                caption=base_caption + "\n\n❌ <b>تم رفض طلب الإيداع</b>",
                parse_mode="HTML",
            )
            try:
                await context.bot.send_message(
                    chat_id=target_user_id,
                    text=f"❌ تم رفض إثبات الدفع. للتواصل مع الدعم: @{SUPPORT_USERNAME}",
                )
            except Exception as e:
                logger.error(f"تعذر إرسال رسالة الرفض للمستخدم {target_user_id}: {e}")


# ==========================================
# 9. استقبال صورة إثبات الدفع
# ==========================================
async def handle_payment_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    photo = update.message.photo[-1]
    selected_method = html.escape(context.user_data.get("selected_payment_method", "غير محدد"))
    safe_full_name = html.escape(user.full_name or "مستخدم")
    safe_username = f"@{html.escape(user.username)}" if user.username else "لا يوجد"

    await update.message.reply_text(
        "✅ تم استلام صورة إثبات الدفع بنجاح! سيتم مراجعتها وإضافة الرصيد لحسابك."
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
        f"• الحد الأدنى المحدد: <b>${MIN_DEPOSIT}</b>"
    )

    await context.bot.send_photo(
        chat_id=ADMIN_ID,
        photo=photo.file_id,
        caption=caption,
        parse_mode="HTML",
        reply_markup=keyboard,
    )


# ==========================================
# 10. تشغيل البوت
# ==========================================
def main():
    if not BOT_TOKEN:
        raise ValueError("يرجى ضبط متغير البيئة BOT_TOKEN قبل تشغيل البوت.")

    application = Application.builder().token(BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND & filters.User(ADMIN_ID), handle_admin_amount)
    )
    application.add_handler(CallbackQueryHandler(button_callback))
    application.add_handler(MessageHandler(filters.PHOTO, handle_payment_photo))

    logger.info("تشغيل البوت Flash Number...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
