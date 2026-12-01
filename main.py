import random
import sqlite3
import requests
import telebot
from telebot import types

# ==========================================
# الإعدادات الأساسية
# ==========================================
BOT_TOKEN = "9293423863:AAEfs3rXMSf-lhhuzHtTFcLSXQvZBVIhUhE"
ADMIN_ID = 9039181421
API_BASE_URL = "https://tg-store-bot-production.up.railway.app/api/v2"
SHARK_API_KEY = "sk_Z8bVDTBhssYwMrTIxUSu2VdmTYVUYkscHHJbLM2ktVA"
PROFIT_MARGIN = 0.05  # هامش ربح 5 سنت

DEFAULT_CHANNELS = [
    {"title": "القناة الأساسية", "url": "https://t.me/Flash_number22"},
    {"title": "قناة التفعيلات", "url": "https://t.me/flash_number223"},
    {"title": "قناة الدفع والربح", "url": "https://t.me/freemoney2223"},
]

DEPOSIT_METHODS = [
    "USDT BEP20",
    "USDT TRC20",
    "Cwallet",
    "Bybit",
]

DB_PATH = "store_bot.db"

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

user_states = {}
cache_data = {}


# ==========================================
# قاعدة البيانات المحلية (SQLite)
# ==========================================
def get_conn():
    return sqlite3.connect(DB_PATH)


def init_db():
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            balance REAL DEFAULT 0.0,
            captcha_solved INTEGER DEFAULT 0
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            service_id TEXT,
            price REAL,
            order_id TEXT,
            phone TEXT,
            code TEXT,
            status TEXT DEFAULT 'pending'
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS channels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            url TEXT UNIQUE
        )
    """)

    for ch in DEFAULT_CHANNELS:
        c.execute(
            "INSERT OR IGNORE INTO channels (title, url) VALUES (?, ?)",
            (ch["title"], ch["url"]),
        )

    conn.commit()
    conn.close()


def get_channels():
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT id, title, url FROM channels ORDER BY id ASC")
    rows = c.fetchall()
    conn.close()
    return [{"id": r[0], "title": r[1], "url": r[2]} for r in rows]


def add_channel_db(title: str, url: str):
    conn = get_conn()
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO channels (title, url) VALUES (?, ?)", (title, url))
    conn.commit()
    conn.close()


def remove_channel_db(channel_id: int):
    conn = get_conn()
    c = conn.cursor()
    c.execute("DELETE FROM channels WHERE id = ?", (channel_id,))
    conn.commit()
    conn.close()


def get_users_count() -> int:
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM users")
    count = c.fetchone()[0]
    conn.close()
    return int(count)


def get_orders_count() -> int:
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM orders")
    count = c.fetchone()[0]
    conn.close()
    return int(count)


def get_all_user_ids():
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT user_id FROM users")
    rows = c.fetchall()
    conn.close()
    return [r[0] for r in rows]


def ensure_user(user_id: int, username: str = ""):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT user_id, captcha_solved FROM users WHERE user_id = ?", (user_id,))
    row = c.fetchone()
    is_new = False
    captcha_solved = 0
    if not row:
        c.execute(
            "INSERT INTO users (user_id, username, balance, captcha_solved) VALUES (?, ?, 0.0, 0)",
            (user_id, username or ""),
        )
        conn.commit()
        is_new = True
    else:
        captcha_solved = row[1]
        if username:
            c.execute("UPDATE users SET username = ? WHERE user_id = ?", (username, user_id))
            conn.commit()
    conn.close()
    return is_new, bool(captcha_solved)


def notify_admin_new_user(user):
    if int(user.id) == ADMIN_ID:
        return
    total_users = get_users_count()
    full_name = f"{user.first_name or ''} {user.last_name or ''}".strip() or "بدون اسم"
    uname_text = f"@{user.username}" if user.username else "لا يوجد"
    msg = (
        "🆕 <b>مستخدم جديد دخل البوت!</b>\n\n"
        f"👤 <b>الاسم:</b> {full_name}\n"
        f"🔗 <b>اليوزر:</b> {uname_text}\n"
        f"🆔 <b>الآيدي:</b> <code>{user.id}</code>\n"
        f"👥 <b>إجمالي المستخدمين:</b> <code>{total_users}</code>"
    )
    try:
        bot.send_message(ADMIN_ID, msg)
    except Exception as e:
        print(f"Admin notify error: {e}")


def get_balance(user_id: int) -> float:
    ensure_user(user_id)
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,))
    row = c.fetchone()
    conn.close()
    return float(row[0]) if row else 0.0


def update_balance(user_id: int, delta: float):
    ensure_user(user_id)
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (delta, user_id))
    conn.commit()
    conn.close()


def save_order(user_id, service_id, price, order_id, phone):
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
        INSERT INTO orders (user_id, service_id, price, order_id, phone, status)
        VALUES (?, ?, ?, ?, ?, 'active')
    """, (user_id, str(service_id), float(price), str(order_id), str(phone)))
    row_id = c.lastrowid
    conn.commit()
    conn.close()
    return row_id


def set_captcha_solved(user_id: int):
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET captcha_solved = 1 WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()


def normalize_chat_target(url: str) -> str:
    clean = url.strip().rstrip("/")
    handle = clean.split("/")[-1]
    if handle.startswith("+"):
        return clean
    if not handle.startswith("@"):
        return f"@{handle}"
    return handle


def check_subscription(user_id: int) -> bool:
    channels = get_channels()
    for ch in channels:
        target = normalize_chat_target(ch["url"])
        if target.startswith("http"):
            continue
        try:
            member = bot.get_chat_member(target, user_id)
            if member.status in ["left", "kicked"]:
                return False
        except Exception as e:
            print(f"Subscription check error for {ch['url']}: {e}")
            return False
    return True


# ==========================================
# الاتصال بـ Shark Number API
# ==========================================
def shark_action(action: str, params: dict = None):
    payload = {"key": SHARK_API_KEY, "action": action}
    if params:
        payload.update(params)
    try:
        resp = requests.post(API_BASE_URL, data=payload, timeout=20)
        resp.raise_for_status()
        return {"ok": True, "data": resp.json()}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ==========================================
# القوائم والأزرار
# ==========================================
def main_menu_keyboard(user_id: int) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("🛒 شراء رقم تليجرام", callback_data="menu_services"),
        types.InlineKeyboardButton("💳 شحن الرصيد والإيداع", callback_data="menu_deposit"),
    )
    kb.add(
        types.InlineKeyboardButton("👤 حسابي وطلباتي", callback_data="menu_account"),
        types.InlineKeyboardButton("🎧 الدعم الفني", callback_data="menu_support"),
    )
    if int(user_id) == ADMIN_ID:
        kb.add(types.InlineKeyboardButton("🛠️ لوحة تحكم الأدمن", callback_data="admin_panel"))
    return kb


def subs_keyboard() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=1)
    for ch in get_channels():
        kb.add(types.InlineKeyboardButton(f"📢 {ch['title']}", url=ch["url"]))
    kb.add(types.InlineKeyboardButton("🔄 التحقق من الاشتراك", callback_data="check_subs"))
    return kb


def deposit_keyboard() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    for idx, method in enumerate(DEPOSIT_METHODS):
        kb.add(types.InlineKeyboardButton(f"💰 {method}", callback_data=f"dep_method_{idx}"))
    kb.add(types.InlineKeyboardButton("⬅️ رجوع", callback_data="back_main"))
    return kb


def admin_panel_keyboard() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        types.InlineKeyboardButton("➕ إضافة / تعديل رصيد مستخدم", callback_data="adm_add_bal"),
        types.InlineKeyboardButton("📢 إرسال رسالة جماعية (إذاعة)", callback_data="adm_broadcast"),
        types.InlineKeyboardButton("📺 إدارة قنوات الاشتراك الإجباري", callback_data="adm_channels"),
        types.InlineKeyboardButton("📊 إحصائيات البوت", callback_data="adm_stats"),
        types.InlineKeyboardButton("⬅️ رجوع", callback_data="back_main"),
    )
    return kb


# ==========================================
# الأوامر والرسائل
# ==========================================
@bot.message_handler(commands=["start"])
def cmd_start(message):
    uid = message.from_user.id
    user_states.pop(uid, None)
    is_new, captcha_done = ensure_user(uid, message.from_user.username or "")
    if is_new:
        notify_admin_new_user(message.from_user)

    if not captcha_done:
        num1 = random.randint(10, 99)
        num2 = random.randint(10, 99)
        user_states[uid] = {"step": "await_captcha", "answer": num1 + num2}
        bot.send_message(
            message.chat.id,
            f"🤖 <b>أهلاً بك! الرجاء حل الكابتشا للمتابعة.</b>\n\nكم ناتج جمع: <code>{num1} + {num2}</code> ؟",
        )
        return

    if not check_subscription(uid):
        bot.send_message(
            message.chat.id,
            "⚠️ <b>يجب عليك الاشتراك في القنوات التالية أولاً لاستخدام البوت:</b>",
            reply_markup=subs_keyboard(),
        )
        return

    bal = get_balance(uid)
    text = (
        "🔥 <b>أهلاً بك في المتجر الرسمي للخدمات الرقمية!</b>\n\n"
        f"🆔 <b>الآيدي:</b> <code>{uid}</code>\n"
        f"💰 <b>الرصيد الحالي:</b> <code>${bal:.2f}</code>\n\n"
        "اختر من القائمة أدناه:"
    )
    bot.send_message(message.chat.id, text, reply_markup=main_menu_keyboard(uid))


@bot.message_handler(func=lambda m: m.from_user.id in user_states)
def handle_state_input(message):
    uid = message.from_user.id
    state = user_states.get(uid)
    if not state:
        return

    txt = (message.text or "").strip()

    # التحقق من الكابتشا
    if isinstance(state, dict) and state.get("step") == "await_captcha":
        try:
            ans = int(txt)
            if ans == state["answer"]:
                set_captcha_solved(uid)
                user_states.pop(uid, None)
                if not check_subscription(uid):
                    bot.send_message(
                        message.chat.id,
                        "✅ تم التحقق من الكابتشا!\n\n⚠️ <b>الآن اشترك في القنوات لتفعيل البوت:</b>",
                        reply_markup=subs_keyboard(),
                    )
                else:
                    bal = get_balance(uid)
                    bot.send_message(
                        message.chat.id,
                        f"🎉 <b>تم تفعيل حسابك بنجاح!</b>\n\n💰 <b>رصيدك:</b> <code>${bal:.2f}</code>",
                        reply_markup=main_menu_keyboard(uid),
                    )
            else:
                bot.reply_to(message, "❌ إجابة خاطئة. حاول مجدداً:")
        except ValueError:
            bot.reply_to(message, "⚠️ الرجاء إرسال أرقام فقط.")
        return

    # صلاحيات الأدمن فقط
    if int(uid) != ADMIN_ID:
        user_states.pop(uid, None)
        return

    if state == "adm_add_bal":
        parts = txt.split()
        if len(parts) != 2:
            bot.send_message(
                message.chat.id,
                "⚠️ أرسل الآيدي والمبلغ مفصولين بمسافة (يمكن استخدام سالب للخصم)، مثال:\n<code>123456789 5</code>",
            )
            return
        try:
            target_id = int(parts[0])
            amount = float(parts[1])
        except ValueError:
            bot.send_message(message.chat.id, "⚠️ تأكد من إدخال أرقام صحيحة.")
            return

        update_balance(target_id, amount)
        user_states.pop(uid, None)
        bot.send_message(
            message.chat.id,
            f"✅ تم تحديث رصيد المستخدم <code>{target_id}</code> بمقدار <b>${amount:+.2f}</b>.",
            reply_markup=admin_panel_keyboard(),
        )
        try:
            bot.send_message(target_id, f"💳 تم تحديث رصيدك في البوت بمقدار <b>${amount:+.2f}</b>.")
        except Exception:
            pass
        return

    if state == "adm_broadcast":
        user_states.pop(uid, None)
        users = get_all_user_ids()
        sent = 0
        failed = 0
        status_msg = bot.send_message(message.chat.id, f"⏳ جاري إرسال الرسالة إلى <code>{len(users)}</code> مستخدم...")
        for target_id in users:
            try:
                bot.send_message(target_id, f"📢 <b>رسالة من الإدارة:</b>\n\n{txt}")
                sent += 1
            except Exception:
                failed += 1
        bot.edit_message_text(
            f"✅ اكتملت الإذاعة!\n📤 تم الإرسال: <code>{sent}</code>\n⚠️ فشل الإرسال: <code>{failed}</code>",
            message.chat.id,
            status_msg.message_id,
            reply_markup=admin_panel_keyboard(),
        )
        return

    if state == "adm_add_channel":
        parts = txt.split(maxsplit=1)
        if len(parts) < 2 or not parts[1].startswith("http"):
            bot.send_message(
                message.chat.id,
                "⚠️ أرسل اسم القناة متبوعاً بالرابط، مثال:\n<code>قناة العروض https://t.me/example_channel</code>",
            )
            return
        ch_title = parts[0].strip()
        ch_url = parts[1].strip()
        add_channel_db(ch_title, ch_url)
        user_states.pop(uid, None)
        bot.send_message(
            message.chat.id,
            f"✅ تم إضافة قناة الاشتراك الإجباري: <b>{ch_title}</b>",
            reply_markup=admin_panel_keyboard(),
        )
        return


# ==========================================
# معالجة الكولباك والأزرار التفاعلية
# ==========================================
@bot.callback_query_handler(func=lambda call: True)
def handle_callback(call):
    uid = call.from_user.id
    chat_id = call.message.chat.id
    data = call.data

    is_new, captcha_done = ensure_user(uid, call.from_user.username or "")
    if is_new:
        notify_admin_new_user(call.from_user)

    try:
        bot.answer_callback_query(call.id)
    except Exception:
        pass

    if data == "check_subs":
        if not check_subscription(uid):
            bot.answer_callback_query(call.id, "⚠️ لم تشترك في جميع القنوات بعد!", show_alert=True)
        else:
            bal = get_balance(uid)
            bot.edit_message_text(
                f"🎉 <b>تم التحقق من اشتراكك بنجاح!</b>\n\n💰 <b>رصيدك:</b> <code>${bal:.2f}</code>",
                chat_id,
                call.message.message_id,
                reply_markup=main_menu_keyboard(uid),
            )
        return

    if not captcha_done or not check_subscription(uid):
        bot.send_message(chat_id, "⚠️ يرجى إكمال الكابتشا والاشتراك في القنوات أولاً عبر /start")
        return

    if data == "back_main":
        user_states.pop(uid, None)
        bal = get_balance(uid)
        bot.edit_message_text(
            f"🔥 <b>القائمة الرئيسية</b>\n\n🆔 <b>الآيدي:</b> <code>{uid}</code>\n💰 <b>الرصيد:</b> <code>${bal:.2f}</code>",
            chat_id,
            call.message.message_id,
            reply_markup=main_menu_keyboard(uid),
        )
        return

    if data == "menu_services":
        bot.edit_message_text("⏳ جاري جلب الخدمات المتاحة...", chat_id, call.message.message_id)
        res = shark_action("services")
        if not res["ok"]:
            bot.edit_message_text("⚠️ تعذر جلب الخدمات من المزود حالياً.", chat_id, call.message.message_id)
            return

        raw_data = res["data"]
        services = raw_data if isinstance(raw_data, list) else (raw_data.get("services") or raw_data.get("data") or [])
        cache_data[f"srv_{uid}"] = services

        kb = types.InlineKeyboardMarkup(row_width=1)
        for idx, s in enumerate(services[:20]):
            if isinstance(s, dict):
                s_name = s.get("name") or s.get("title") or f"خدمة {idx + 1}"
                s_price = s.get("price") or s.get("rate") or 1.0
                try:
                    final_price = float(s_price) + PROFIT_MARGIN
                except Exception:
                    final_price = 1.0 + PROFIT_MARGIN
                kb.add(types.InlineKeyboardButton(f"{s_name} - ${final_price:.2f}", callback_data=f"buy_{uid}_{idx}"))
        kb.add(types.InlineKeyboardButton("⬅️ رجوع", callback_data="back_main"))
        bot.edit_message_text("⚡ <b>اختر الخدمة المطلوبة:</b>", chat_id, call.message.message_id, reply_markup=kb)
        return

    if data.startswith("buy_"):
        parts = data.split("_")
        target_uid = int(parts[1])
        idx = int(parts[2])
        services = cache_data.get(f"srv_{target_uid}", [])
        if idx >= len(services):
            bot.send_message(chat_id, "⚠️ انتهت الجلسة، أعد فتح قائمة الخدمات.")
            return

        s_obj = services[idx]
        s_id = s_obj.get("service") or s_obj.get("id")
        s_name = s_obj.get("name") or str(s_id)
        base_price = float(s_obj.get("price") or s_obj.get("rate") or 1.0)
        final_price = base_price + PROFIT_MARGIN

        bal = get_balance(uid)
        if bal < final_price:
            bot.answer_callback_query(
                call.id,
                f"⚠️ رصيدك غير كافٍ! المطلوب ${final_price:.2f} ورصيدك ${bal:.2f}",
                show_alert=True,
            )
            return

        bot.edit_message_text("⏳ جاري حجز الرقم...", chat_id, call.message.message_id)
        order_res = shark_action("add", {"service": s_id})
        if not order_res["ok"] or not isinstance(order_res["data"], dict) or "order" not in order_res["data"]:
            bot.edit_message_text("⚠️ تعذر حجز الرقم من المزود حالياً.", chat_id, call.message.message_id)
            return

        api_order_id = order_res["data"]["order"]
        update_balance(uid, -final_price)
        local_order_id = save_order(uid, s_name, final_price, api_order_id, "جاري الاستلام...")

        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("📩 التحقق من الكود", callback_data=f"check_{local_order_id}"))
        bot.edit_message_text(
            f"✅ تم حجز الطلب!\n📦 <b>الخدمة:</b> {s_name}\n💵 <b>المخصوم:</b> <code>${final_price:.2f}</code>\n🆔 <b>رقم الطلب:</b> <code>{api_order_id}</code>",
            chat_id,
            call.message.message_id,
            reply_markup=kb,
        )
        return

    if data.startswith("check_"):
        local_id = int(data.split("_")[1])
        conn = get_conn()
        c = conn.cursor()
        c.execute("SELECT order_id, phone, code, status FROM orders WHERE id = ?", (local_id,))
        row = c.fetchone()
        conn.close()

        if not row:
            bot.answer_callback_query(call.id, "⚠️ الطلب غير موجود.", show_alert=True)
            return

        api_oid, saved_phone, saved_code, status = row
        if status == "completed":
            bot.send_message(
                chat_id,
                f"ℹ️ الطلب مكتمل مسبقاً.\n📱 <b>الرقم:</b> +{saved_phone}\n🔑 <b>الكود:</b> <code>{saved_code}</code>",
            )
            return

        status_res = shark_action("status", {"order": api_oid})
        if not status_res["ok"]:
            bot.answer_callback_query(call.id, "⚠️ تعذر الاتصال بالمزود حالياً.", show_alert=True)
            return

        d = status_res["data"] if isinstance(status_res["data"], dict) else {}
        st = d.get("status")
        if st == "Completed":
            phone = d.get("phone")
            code = d.get("code")

            conn = get_conn()
            c = conn.cursor()
            c.execute("UPDATE orders SET phone = ?, code = ?, status = 'completed' WHERE id = ?", (phone, code, local_id))
            conn.commit()
            conn.close()

            bot.edit_message_text(
                f"🎉 <b>تم استلام الكود بنجاح!</b>\n\n📱 <b>الرقم:</b> +{phone}\n🔑 <b>الكود:</b> <code>{code}</code>",
                chat_id,
                call.message.message_id,
            )
        else:
            bot.answer_callback_query(call.id, f"⏳ الحالة الحالية: {st}. حاول بعد قليل.", show_alert=True)
        return

    if data == "menu_deposit":
        bot.edit_message_text(
            "💳 <b>طرق الإيداع وشحن الرصيد</b>\n\nاختر وسيلة الإيداع المناسبة لعرض التفاصيل:\n"
            f"🆔 الآيدي الخاص بك: <code>{uid}</code>",
            chat_id,
            call.message.message_id,
            reply_markup=deposit_keyboard(),
        )
        return

    if data.startswith("dep_method_"):
        idx = int(data.split("_")[-1])
        method = DEPOSIT_METHODS[idx] if idx < len(DEPOSIT_METHODS) else "طريقة إيداع"
        bot.edit_message_text(
            f"💰 <b>إيداع عبر {method}</b>\n\n"
            "لإتمام الشحن، أرسل المبلغ المطلوب وتواصل مع الإدارة مع إرفاق إثبات العملية والآيدي الخاص بك:\n"
            f"🆔 <b>الآيدي:</b> <code>{uid}</code>",
            chat_id,
            call.message.message_id,
            reply_markup=types.InlineKeyboardMarkup().add(
                types.InlineKeyboardButton("⬅️ رجوع للطرق", callback_data="menu_deposit")
            ),
        )
        return

    if data == "menu_account":
        bal = get_balance(uid)
        conn = get_conn()
        c = conn.cursor()
        c.execute("SELECT service_id, price, status FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT 5", (uid,))
        recent = c.fetchall()
        conn.close()

        orders_txt = "\n".join([f"• {r[0]} — ${r[1]:.2f} ({r[2]})" for r in recent]) or "لا توجد طلبات بعد."
        bot.edit_message_text(
            f"👤 <b>حسابي وطلباتي</b>\n\n🆔 <b>الآيدي:</b> <code>{uid}</code>\n💰 <b>الرصيد:</b> <code>${bal:.2f}</code>\n\n"
            f"<b>آخر الطلبات:</b>\n{orders_txt}",
            chat_id,
            call.message.message_id,
            reply_markup=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("⬅️ رجوع", callback_data="back_main")),
        )
        return

    if data == "menu_support":
        bot.edit_message_text(
            "🎧 <b>الدعم الفني</b>\n\nلأي استفسار أو مشكلة في الشحن أو التفعيل تواصل مع الإدارة واذكر الآيدي الخاص بك:\n"
            f"🆔 <code>{uid}</code>",
            chat_id,
            call.message.message_id,
            reply_markup=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("⬅️ رجوع", callback_data="back_main")),
        )
        return

    # ==========================================
    # لوحة تحكم الأدمن
    # ==========================================
    if int(uid) != ADMIN_ID:
        return

    if data == "admin_panel":
        user_states.pop(uid, None)
        bot.edit_message_text(
            "🛠️ <b>لوحة تحكم الأدمن</b>\n\nاختر الإجراء المطلوب:",
            chat_id,
            call.message.message_id,
            reply_markup=admin_panel_keyboard(),
        )
        return

    if data == "adm_add_bal":
        user_states[uid] = "adm_add_bal"
        bot.send_message(
            chat_id,
            "💳 أرسل الآيدي والمبلغ مفصولين بمسافة (موجب للإضافة أو سالب للخصم)، مثال:\n<code>123456789 10</code>",
        )
        return

    if data == "adm_broadcast":
        user_states[uid] = "adm_broadcast"
        bot.send_message(chat_id, "📢 أرسل نص الرسالة الجماعية التي تريد إرسالها لكل المستخدمين:")
        return

    if data == "adm_stats":
        users_cnt = get_users_count()
        orders_cnt = get_orders_count()
        bot.edit_message_text(
            f"📊 <b>إحصائيات البوت</b>\n\n👥 <b>إجمالي المستخدمين:</b> <code>{users_cnt}</code>\n"
            f"📦 <b>إجمالي الطلبات:</b> <code>{orders_cnt}</code>",
            chat_id,
            call.message.message_id,
            reply_markup=admin_panel_keyboard(),
        )
        return

    if data == "adm_channels":
        channels = get_channels()
        kb = types.InlineKeyboardMarkup(row_width=1)
        for ch in channels:
            kb.add(types.InlineKeyboardButton(f"❌ حذف: {ch['title']}", callback_data=f"adm_del_ch_{ch['id']}"))
        kb.add(types.InlineKeyboardButton("➕ إضافة قناة اشتراك إجباري", callback_data="adm_add_ch"))
        kb.add(types.InlineKeyboardButton("⬅️ رجوع للوحة الأدمن", callback_data="admin_panel"))

        list_txt = "\n".join([f"• <b>{ch['title']}</b>: {ch['url']}" for ch in channels]) or "لا توجد قنوات."
        bot.edit_message_text(
            f"📺 <b>قنوات الاشتراك الإجباري الحالية:</b>\n\n{list_txt}",
            chat_id,
            call.message.message_id,
            reply_markup=kb,
        )
        return

    if data == "adm_add_ch":
        user_states[uid] = "adm_add_channel"
        bot.send_message(
            chat_id,
            "➕ أرسل اسم القناة ثم الرابط مفصولين بمسافة، مثال:\n<code>قناة_جديدة https://t.me/my_channel</code>",
        )
        return

    if data.startswith("adm_del_ch_"):
        ch_id = int(data.split("_")[-1])
        remove_channel_db(ch_id)
        bot.answer_callback_query(call.id, "✅ تم حذف القناة.")
        channels = get_channels()
        kb = types.InlineKeyboardMarkup(row_width=1)
        for ch in channels:
            kb.add(types.InlineKeyboardButton(f"❌ حذف: {ch['title']}", callback_data=f"adm_del_ch_{ch['id']}"))
        kb.add(types.InlineKeyboardButton("➕ إضافة قناة اشتراك إجباري", callback_data="adm_add_ch"))
        kb.add(types.InlineKeyboardButton("⬅️ رجوع للوحة الأدمن", callback_data="admin_panel"))
        list_txt = "\n".join([f"• <b>{ch['title']}</b>: {ch['url']}" for ch in channels]) or "لا توجد قنوات."
        bot.edit_message_text(
            f"📺 <b>قنوات الاشتراك الإجباري الحالية:</b>\n\n{list_txt}",
            chat_id,
            call.message.message_id,
            reply_markup=kb,
        )
        return


if __name__ == "__main__":
    init_db()
    print("Bot started successfully...")
    bot.infinity_polling(skip_pending=True)
