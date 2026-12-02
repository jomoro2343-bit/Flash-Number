import html
import json
import logging
import os
from pathlib import Path
import time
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
# 1. الإعدادات الأساسية والصورة
# ==========================================
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "9039181421"))
SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "Flash_Support10").strip().lstrip("@")
MIN_DEPOSIT = float(os.getenv("MIN_DEPOSIT", "0.25"))

DEFAULT_BANNER_URL = (
    "https://images.unsplash.com/photo-1611162617474-5b21e879e113?auto=format&fit=crop&w=1080&q=80"
)
WELCOME_PHOTO_URL = os.getenv("WELCOME_PHOTO_URL", DEFAULT_BANNER_URL).strip()
LOCAL_BANNER_PHOTO = Path("fire_storm.jpg")

SMS_API_URL = os.getenv(
    "SMS_API_URL",
    "https://tg-store-bot-production.up.railway.app/api/v2",
).strip().rstrip("/")

SMS_API_KEY = os.getenv(
    "SMS_API_KEY",
    "sk_5ep0n9avFZbXeoaE4a8bHXcD_rQJSfImEnn06GsIAcw",
).strip()

PRICE_MARKUP = float(os.getenv("PRICE_MARKUP", "0.0"))

DEFAULT_CHANNELS = [
    "@Flash_number22",
    "@flash_number223",
    "@freemoney2223",
]

PAYMENT_METHODS = {
    "FaucetPay": ("FaucetPay", "joahmed09099"),
    "Cwallet": ("Cwallet ID", "166380039"),
    "Bybit": ("Bybit ID", "592281473"),
    "TON": ("TON Address", "UQCBJt8hwmYa6DAr_PR4mpSK-DnDA2i9L86V8rzJ5ZwxFqiI"),
    "USDT_BEP20": ("USDT (BEP20)", "0xF4d0192045C7F7187e65c2EbAe8Bbd541B60Aba6"),
}

# ==========================================
# 2. حماية البوت ضد الاختراق والسبام
# ==========================================
RATE_LIMIT_WINDOW = 2.0
MAX_REQUESTS_IN_WINDOW = 5
user_request_times: dict[int, list[float]] = {}
MAX_DEPOSIT_AMOUNT = 100000.0
MAX_BROADCAST_LEN = 3500


def is_rate_limited(user_id: int) -> bool:
    if user_id == ADMIN_ID:
        return False
    now = time.monotonic()
    history = user_request_times.get(user_id, [])
    history = [t for t in history if now - t <= RATE_LIMIT_WINDOW]
    if len(history) >= MAX_REQUESTS_IN_WINDOW:
        user_request_times[user_id] = history
        return True
    history.append(now)
    user_request_times[user_id] = history
    return False


def is_valid_telegram_id(val: str) -> bool:
    return val.isdigit() and 1 <= len(val) <= 15 and int(val) > 0


# ==========================================
# 3. حفظ البيانات (الأرصدة، المستخدمون، المحظورون، القنوات)
# ==========================================
DATA_DIR = Path(os.getenv("DATA_DIR", "."))
BALANCES_FILE = Path(os.getenv("BALANCES_FILE", DATA_DIR / "balances.json"))
STATE_FILE = Path(os.getenv("STATE_FILE", DATA_DIR / "bot_state.json"))

pending_approvals: dict[int, dict] = {}
admin_states: dict[int, dict] = {}


def _load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"خطأ أثناء قراءة {path}: {e}")
        return default


def _save_json(path: Path, data) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(path.suffix + ".tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
    except Exception as e:
        logger.error(f"خطأ أثناء حفظ {path}: {e}")


raw_balances = _load_json(BALANCES_FILE, {})
user_balances: dict[str, float] = {
    str(k): max(0.0, float(v))
    for k, v in raw_balances.items()
    if str(k).isdigit()
}

raw_state = _load_json(STATE_FILE, {})
bot_state = {
    "users": list({str(u) for u in raw_state.get("users", []) if str(u).isdigit()}),
    "banned": list({str(u) for u in raw_state.get("banned", []) if str(u).isdigit()}),
    "channels": list(raw_state.get("channels", DEFAULT_CHANNELS)),
}


def register_user(user_id: int) -> None:
    uid = str(user_id)
    if uid not in bot_state["users"]:
        bot_state["users"].append(uid)
        _save_json(STATE_FILE, bot_state)


def is_banned(user_id: int) -> bool:
    return str(user_id) in bot_state["banned"] and user_id != ADMIN_ID


def ban_user(user_id: int) -> bool:
    uid = str(user_id)
    if uid == str(ADMIN_ID):
        return False
    if uid not in bot_state["banned"]:
        bot_state["banned"].append(uid)
        _save_json(STATE_FILE, bot_state)
    return True


def unban_user(user_id: int) -> bool:
    uid = str(user_id)
    if uid in bot_state["banned"]:
        bot_state["banned"].remove(uid)
        _save_json(STATE_FILE, bot_state)
        return True
    return False


def get_balance(user_id: int) -> float:
    return round(user_balances.get(str(user_id), 0.0), 4)


def set_balance(user_id: int, amount: float) -> float:
    key = str(user_id)
    new_bal = round(max(0.0, min(amount, MAX_DEPOSIT_AMOUNT)), 4)
    user_balances[key] = new_bal
    _save_json(BALANCES_FILE, user_balances)
    return new_bal


def add_balance(user_id: int, amount: float) -> float:
    return set_balance(user_id, get_balance(user_id) + amount)


def deduct_balance(user_id: int, amount: float) -> bool:
    current = get_balance(user_id)
    if current < amount:
        return False
    set_balance(user_id, current - amount)
    return True


# ==========================================
# 4. تنظيف أسماء الخدمات (الدولة والسعر فقط)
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
# 5. جلب وشراء (الحسابات / الجلسات) من /api/v2
# ==========================================
def _api_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {SMS_API_KEY}",
        "X-API-Key": SMS_API_KEY,
        "Accept": "application/json",
    }


def _normalize_items(raw_data, category: str) -> list[dict]:
    if isinstance(raw_data, str):
        logger.warning(f"API returned string for {category}: {raw_data}")
        return []

    if isinstance(raw_data, dict):
        err_val = raw_data.get("error") or raw_data.get("message")
        if isinstance(err_val, str) and "invalid" in err_val.lower():
            logger.warning(f"API auth error for {category}: {err_val}")
            return []

        for container_key in [
            category,
            "sessions",
            "accounts",
            "numbers",
            "data",
            "items",
            "services",
            "countries",
            "products",
        ]:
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

            raw_name = str(
                item.get("name")
                or item.get("country_name")
                or item.get("country")
                or item.get("title")
                or f"Country {idx + 1}"
            )
            raw_price = (
                item.get("price")
                if item.get("price") is not None
                else item.get("cost")
                if item.get("cost") is not None
                else item.get("amount")
                if item.get("amount") is not None
                else 0.0
            )
            try:
                base_price = float(raw_price)
            except (TypeError, ValueError):
                continue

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
                raw_price = (
                    details.get("price")
                    if details.get("price") is not None
                    else details.get("cost")
                    if details.get("cost") is not None
                    else 0.0
                )
                item_id = str(details.get("id") or country_key)
            else:
                raw_name = str(country_key)
                raw_price = details if details is not None else 0.0
                item_id = str(country_key)

            try:
                base_price = float(raw_price)
            except (TypeError, ValueError):
                continue

            items.append({
                "id": item_id,
                "raw_name": raw_name,
                "price": round(base_price + PRICE_MARKUP, 4),
            })
    return items


async def fetch_api_items(category: str) -> list[dict]:
    category_aliases = {
        "accounts": ["accounts", "account", "numbers", "number", "sms"],
        "sessions": ["sessions", "session", "tdata", "string"],
    }
    aliases = category_aliases.get(category, [category])

    endpoints_to_try = [
        (f"{SMS_API_URL}/{category}", {"api_key": SMS_API_KEY}),
        (f"{SMS_API_URL}/items", {"api_key": SMS_API_KEY, "type": category}),
        (f"{SMS_API_URL}/prices", {"api_key": SMS_API_KEY, "type": category}),
        (SMS_API_URL, {"api_key": SMS_API_KEY, "action": "getPrices", "type": category}),
    ]
    for alias in aliases:
        endpoints_to_try.append((f"{SMS_API_URL}/{alias}", {"api_key": SMS_API_KEY}))

    try:
        async with aiohttp.ClientSession(headers=_api_headers()) as session:
            for url, params in endpoints_to_try:
                async with session.get(url, params=params, timeout=15) as resp:
                    if resp.status != 200:
                        logger.warning(f"API status {resp.status} from {url} ({category})")
                        continue
                    try:
                        data = await resp.json(content_type=None)
                    except Exception:
                        continue
                    parsed = _normalize_items(data, category)
                    if parsed:
                        return parsed
                    logger.info(f"Empty parsed for {category} from {url}: {str(data)[:400]}")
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
# 6. التحقق من الاشتراك الإجباري
# ==========================================
def get_required_channels() -> list[str]:
    return [ch.strip() for ch in bot_state.get("channels", []) if ch.strip()]


async def check_subscription(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if user_id == ADMIN_ID:
        return True
    channels = get_required_channels()
    if not channels:
        return True
    for channel in channels:
        try:
            chat_ref = int(channel) if channel.lstrip("-").isdigit() else channel
            member = await context.bot.get_chat_member(chat_id=chat_ref, user_id=user_id)
            if member.status in ["left", "kicked"]:
                return False
        except Exception as e:
            logger.error(f"خطأ أثناء التحقق من القناة {channel}: {e}")
            return False
    return True


def build_subscription_keyboard() -> InlineKeyboardMarkup:
    rows = []
    for idx, channel in enumerate(get_required_channels(), start=1):
        clean_ch = channel.lstrip("@")
        if clean_ch.lstrip("-").isdigit():
            rows.append([InlineKeyboardButton(f"📢 قناة الاشتراك {idx}", url=f"https://t.me/{SUPPORT_USERNAME}")])
        else:
            rows.append([InlineKeyboardButton(f"📢 قناة الاشتراك {idx}", url=f"https://t.me/{clean_ch}")])
    rows.append([InlineKeyboardButton("✅ تحقق من الاشتراك", callback_data="verify_sub")])
    return InlineKeyboardMarkup(rows)


# ==========================================
# 7. الواجهات ولوحة الأدمن
# ==========================================
def build_main_menu(user_id: int) -> InlineKeyboardMarkup:
    rows = [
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
    ]
    if user_id == ADMIN_ID:
        rows.append([InlineKeyboardButton("👑 لوحة الأدمن", callback_data="admin_panel")])
    return InlineKeyboardMarkup(rows)


def build_admin_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("➕ إضافة رصيد", callback_data="adm_add_bal"),
            InlineKeyboardButton("🚫 حظر مستخدم", callback_data="adm_ban"),
        ],
        [
            InlineKeyboardButton("✅ فك حظر مستخدم", callback_data="adm_unban"),
            InlineKeyboardButton("📢 قنوات الاشتراك", callback_data="adm_channels"),
        ],
        [
            InlineKeyboardButton("📣 إرسال رسالة للكل", callback_data="adm_broadcast"),
        ],
        [
            InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="back_main"),
        ],
    ])


def build_channels_menu() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton("➕ إضافة قناة اشتراك", callback_data="adm_add_ch")],
    ]
    for idx, ch in enumerate(get_required_channels()):
        rows.append([InlineKeyboardButton(f"🗑 حذف {ch}", callback_data=f"adm_del_ch_{idx}")])
    rows.append([InlineKeyboardButton("🔙 لوحة الأدمن", callback_data="admin_panel")])
    return InlineKeyboardMarkup(rows)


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


def _get_banner_photo_source():
    if LOCAL_BANNER_PHOTO.exists():
        return LOCAL_BANNER_PHOTO.open("rb")
    return WELCOME_PHOTO_URL


async def send_main_interface(update: Update, context: ContextTypes.DEFAULT_TYPE, edit: bool = False):
    user = update.effective_user
    register_user(user.id)
    safe_name = html.escape(user.first_name or "مستخدم")
    bal = get_balance(user.id)

    caption = (
        f"أهلاً بك يا <b>{safe_name}</b> في <b>Flash Number</b> ⚡\n\n"
        f"• رصيدك الحالي: <b>${bal}</b>\n"
        f"• الحد الأدنى للإيداع: <b>${MIN_DEPOSIT}</b>\n"
        f"• الدعم الفني: @{SUPPORT_USERNAME}\n\n"
        "اختر من القائمة بالأسفل:"
    )
    keyboard = build_main_menu(user.id)
    photo_src = _get_banner_photo_source()

    try:
        if edit and update.callback_query:
            try:
                await update.callback_query.edit_message_media(
                    media=InputMediaPhoto(media=photo_src, caption=caption, parse_mode="HTML"),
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
            photo=photo_src,
            caption=caption,
            parse_mode="HTML",
            reply_markup=keyboard,
        )
    finally:
        if hasattr(photo_src, "close"):
            photo_src.close()


async def reply_or_edit_text(query, text: str, reply_markup: InlineKeyboardMarkup):
    try:
        await query.edit_message_text(text=text, parse_mode="HTML", reply_markup=reply_markup)
    except Exception:
        try:
            await query.edit_message_caption(caption=text, parse_mode="HTML", reply_markup=reply_markup)
        except Exception:
            await query.message.reply_text(text=text, parse_mode="HTML", reply_markup=reply_markup)


async def show_admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE, edit: bool = False):
    user = update.effective_user
    if user.id != ADMIN_ID:
        return
    admin_states.pop(user.id, None)
    users_count = len(bot_state["users"])
    banned_count = len(bot_state["banned"])
    channels_count = len(get_required_channels())

    text = (
        "👑 <b>لوحة تحكم الأدمن — Flash Number</b>\n\n"
        f"• عدد المستخدمين: <b>{users_count}</b>\n"
        f"• عدد المحظورين: <b>{banned_count}</b>\n"
        f"• قنوات الاشتراك الإجباري: <b>{channels_count}</b>\n\n"
        "اختر الإجراء المطلوب:"
    )
    markup = build_admin_menu()
    if edit and update.callback_query:
        await reply_or_edit_text(update.callback_query, text, markup)
    else:
        await update.message.reply_text(text, parse_mode="HTML", reply_markup=markup)


# ==========================================
# 8. الأوامر ومعالجة نصوص الأدمن والإيداع
# ==========================================
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if is_banned(user.id):
        await update.message.reply_text("⛔ تم حظرك من استخدام البوت.")
        return
    if is_rate_limited(user.id):
        return
    register_user(user.id)
    if not await check_subscription(user.id, context):
        await update.message.reply_text(
            "⚠️ يجب الاشتراك في القنوات المطلوبة أولاً لاستخدام البوت:",
            reply_markup=build_subscription_keyboard(),
        )
        return
    await send_main_interface(update, context, edit=False)


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user.id != ADMIN_ID:
        await update.message.reply_text("⛔ هذا الأمر مخصص للأدمن فقط.")
        return
    await show_admin_panel(update, context, edit=False)


async def handle_admin_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user.id != ADMIN_ID:
        return

    text = (update.message.text or "").strip()

    if user.id in pending_approvals:
        req = pending_approvals[user.id]
        if text in ["إلغاء", "الغاء", "/cancel"]:
            del pending_approvals[user.id]
            await update.message.reply_text("✅ تم إلغاء عملية تحديد مبلغ الإيداع.")
            return

        try:
            amount = float(text.replace(",", "."))
        except ValueError:
            await update.message.reply_text(
                "❌ أرسل رقماً صحيحاً فقط (مثال: <code>0.50</code>).",
                parse_mode="HTML",
            )
            return

        if amount <= 0 or amount > MAX_DEPOSIT_AMOUNT:
            await update.message.reply_text("⚠️ المبلغ غير صالح.")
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
            reply_markup=build_admin_menu(),
        )
        return

    state = admin_states.get(user.id)
    if not state:
        return

    if text in ["إلغاء", "الغاء", "/cancel"]:
        admin_states.pop(user.id, None)
        await update.message.reply_text("✅ تم الإلغاء.", reply_markup=build_admin_menu())
        return

    step = state.get("step")

    if step == "add_bal_uid":
        if not is_valid_telegram_id(text):
            await update.message.reply_text("❌ أرسل آيدي المستخدم (أرقام فقط) أو اكتب <code>إلغاء</code>.", parse_mode="HTML")
            return
        state["target_uid"] = int(text)
        state["step"] = "add_bal_amount"
        await update.message.reply_text(
            f"💵 أرسل المبلغ المراد إضافته للمستخدم <code>{text}</code>:",
            parse_mode="HTML",
        )
        return

    if step == "add_bal_amount":
        try:
            amount = float(text.replace(",", "."))
        except ValueError:
            await update.message.reply_text("❌ أرسل رقماً صحيحاً (مثال: <code>1.0</code>).", parse_mode="HTML")
            return
        if amount <= 0 or amount > MAX_DEPOSIT_AMOUNT:
            await update.message.reply_text("⚠️ المبلغ غير صالح.")
            return
        target_uid = state["target_uid"]
        admin_states.pop(user.id, None)
        new_bal = add_balance(target_uid, amount)
        try:
            await context.bot.send_message(
                chat_id=target_uid,
                text=f"🎁 تم إضافة <b>${round(amount, 4)}</b> إلى رصيدك.\n💰 رصيدك الحالي: <b>${new_bal}</b>",
                parse_mode="HTML",
            )
        except Exception:
            pass
        await update.message.reply_text(
            f"✅ تم تحديث رصيد <code>{target_uid}</code> إلى <b>${new_bal}</b>.",
            parse_mode="HTML",
            reply_markup=build_admin_menu(),
        )
        return

    if step == "ban_uid":
        if not is_valid_telegram_id(text):
            await update.message.reply_text("❌ أرسل آيدي المستخدم (أرقام فقط).", parse_mode="HTML")
            return
        target_uid = int(text)
        admin_states.pop(user.id, None)
        if ban_user(target_uid):
            await update.message.reply_text(f"🚫 تم حظر المستخدم <code>{target_uid}</code>.", parse_mode="HTML", reply_markup=build_admin_menu())
        else:
            await update.message.reply_text("⚠️ لا يمكن حظر حساب الأدمن.", reply_markup=build_admin_menu())
        return

    if step == "unban_uid":
        if not is_valid_telegram_id(text):
            await update.message.reply_text("❌ أرسل آيدي المستخدم (أرقام فقط).", parse_mode="HTML")
            return
        target_uid = int(text)
        admin_states.pop(user.id, None)
        if unban_user(target_uid):
            await update.message.reply_text(f"✅ تم فك الحظر عن <code>{target_uid}</code>.", parse_mode="HTML", reply_markup=build_admin_menu())
        else:
            await update.message.reply_text("ℹ️ المستخدم غير محظور.", reply_markup=build_admin_menu())
        return

    if step == "add_channel":
        ch = text.split()[0] if text else ""
        if not ch:
            await update.message.reply_text("❌ أرسل يوزرنيم أو آيدي قناة صحيح.", parse_mode="HTML")
            return
        if not ch.startswith("@") and not ch.lstrip("-").isdigit():
            ch = "@" + ch
        if len(ch) > 64:
            await update.message.reply_text("❌ اسم القناة طويل جداً.", parse_mode="HTML")
            return
        if ch not in bot_state["channels"]:
            bot_state["channels"].append(ch)
            _save_json(STATE_FILE, bot_state)
        admin_states.pop(user.id, None)
        await update.message.reply_text(
            f"✅ تم إضافة القناة <code>{html.escape(ch)}</code> للاشتراك الإجباري.",
            parse_mode="HTML",
            reply_markup=build_channels_menu(),
        )
        return

    if step == "broadcast":
        admin_states.pop(user.id, None)
        safe_broadcast = html.escape(text[:MAX_BROADCAST_LEN])
        sent = 0
        failed = 0
        for uid_str in list(bot_state["users"]):
            try:
                await context.bot.send_message(
                    chat_id=int(uid_str),
                    text=safe_broadcast,
                    parse_mode="HTML",
                )
                sent += 1
            except Exception:
                failed += 1
        await update.message.reply_text(
            f"📣 اكتمل الإرسال الجماعي.\n• تم الإرسال: <b>{sent}</b>\n• فشل الإرسال: <b>{failed}</b>",
            parse_mode="HTML",
            reply_markup=build_admin_menu(),
        )
        return


# ==========================================
# 9. معالجة الأزرار (Callbacks)
# ==========================================
async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = query.from_user
    data = query.data

    if is_banned(user.id):
        await query.answer("⛔ تم حظرك من استخدام البوت.", show_alert=True)
        return

    if is_rate_limited(user.id):
        await query.answer("⏳ تمهل قليلاً، أعد المحاولة بعد ثوانٍ.", show_alert=False)
        return

    register_user(user.id)
    await query.answer()

    if data.startswith("approve_dep_") or data.startswith("reject_dep_"):
        if user.id != ADMIN_ID:
            await query.answer("⛔ هذا الإجراء مخصص للأدمن فقط.", show_alert=True)
            return

        raw_cap = query.message.caption if query.message and query.message.caption else (query.caption or "")
        base_caption = html.escape(raw_cap)

        if data.startswith("approve_dep_"):
            raw_uid = data.replace("approve_dep_", "", 1)
            if not is_valid_telegram_id(raw_uid):
                return
            target_user_id = int(raw_uid)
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
            raw_uid = data.replace("reject_dep_", "", 1)
            if not is_valid_telegram_id(raw_uid):
                return
            target_user_id = int(raw_uid)
            try:
                await query.edit_message_caption(
                    caption=base_caption + "\n\n❌ <b>تم رفض طلب الإيداع</b>",
                    parse_mode="HTML",
                )
            except Exception:
                pass
            try:
                await context.bot.send_message(
                    chat_id=target_user_id,
                    text=f"❌ تم رفض إثبات الدفع. للتواصل مع الدعم: @{SUPPORT_USERNAME}",
                )
            except Exception as e:
                logger.error(f"تعذر إرسال رسالة الرفض للمستخدم {target_user_id}: {e}")
        return

    if data.startswith("admin_panel") or data.startswith("adm_"):
        if user.id != ADMIN_ID:
            return

    if data == "admin_panel":
        await show_admin_panel(update, context, edit=True)
        return

    if data == "adm_add_bal":
        admin_states[user.id] = {"step": "add_bal_uid"}
        await reply_or_edit_text(
            query,
            "➕ <b>إضافة رصيد لمستخدم</b>\n\nأرسل آيدي المستخدم (ID) الآن، أو اكتب <code>إلغاء</code>:",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 لوحة الأدمن", callback_data="admin_panel")]]),
        )
        return

    if data == "adm_ban":
        admin_states[user.id] = {"step": "ban_uid"}
        await reply_or_edit_text(
            query,
            "🚫 <b>حظر مستخدم</b>\n\nأرسل آيدي المستخدم (ID) لحظره، أو اكتب <code>إلغاء</code>:",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 لوحة الأدمن", callback_data="admin_panel")]]),
        )
        return

    if data == "adm_unban":
        admin_states[user.id] = {"step": "unban_uid"}
        await reply_or_edit_text(
            query,
            "✅ <b>فك حظر مستخدم</b>\n\nأرسل آيدي المستخدم (ID) لفك الحظر، أو اكتب <code>إلغاء</code>:",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 لوحة الأدمن", callback_data="admin_panel")]]),
        )
        return

    if data == "adm_channels":
        admin_states.pop(user.id, None)
        ch_list = "\n".join(f"• <code>{html.escape(c)}</code>" for c in get_required_channels()) or "لا توجد قنوات حالياً."
        await reply_or_edit_text(
            query,
            f"📢 <b>إدارة قنوات الاشتراك الإجباري</b>\n\n{ch_list}",
            build_channels_menu(),
        )
        return

    if data == "adm_add_ch":
        admin_states[user.id] = {"step": "add_channel"}
        await reply_or_edit_text(
            query,
            "➕ أرسل يوزرنيم القناة (مثال: <code>@MyChannel</code>) أو آيدي القناة، أو اكتب <code>إلغاء</code>:",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 قنوات الاشتراك", callback_data="adm_channels")]]),
        )
        return

    if data.startswith("adm_del_ch_"):
        try:
            idx = int(data.replace("adm_del_ch_", "", 1))
            channels = get_required_channels()
            if 0 <= idx < len(channels):
                channels.pop(idx)
                bot_state["channels"] = channels
                _save_json(STATE_FILE, bot_state)
        except Exception:
            pass
        ch_list = "\n".join(f"• <code>{html.escape(c)}</code>" for c in get_required_channels()) or "لا توجد قنوات حالياً."
        await reply_or_edit_text(
            query,
            f"📢 <b>إدارة قنوات الاشتراك الإجباري</b>\n\n{ch_list}",
            build_channels_menu(),
        )
        return

    if data == "adm_broadcast":
        admin_states[user.id] = {"step": "broadcast"}
        await reply_or_edit_text(
            query,
            "📣 <b>إرسال رسالة جماعية للمشتركين</b>\n\nأرسل نص الرسالة الآن، أو اكتب <code>إلغاء</code>:",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 لوحة الأدمن", callback_data="admin_panel")]]),
        )
        return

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

        raw_idx = data.replace(prefix, "", 1)
        if not raw_idx.isdigit():
            return
        idx = int(raw_idx)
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


# ==========================================
# 10. استقبال صورة إثبات الدفع
# ==========================================
async def handle_payment_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if is_banned(user.id):
        return
    if is_rate_limited(user.id):
        return
    register_user(user.id)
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
# 11. تشغيل البوت
# ==========================================
def main():
    if not BOT_TOKEN:
        raise ValueError("يرجى ضبط متغير البيئة BOT_TOKEN قبل تشغيل البوت.")

    application = Application.builder().token(BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("admin", admin_command))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND & filters.User(ADMIN_ID), handle_admin_text)
    )
    application.add_handler(CallbackQueryHandler(button_callback))
    application.add_handler(MessageHandler(filters.PHOTO, handle_payment_photo))

    logger.info("تشغيل البوت Flash Number...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
