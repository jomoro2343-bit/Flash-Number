
import json
import os
import sqlite3
import time
import requests
import telebot
from telebot import types
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
if not BOT_TOKEN:
raise RuntimeError("يرجى ضبط متغير البيئة BOT_TOKEN في إعدادات Railway.")
API_KEY = os.getenv("NUMBERS_API_KEY", "").strip()
API_URL = os.getenv("NUMBERS_API_URL", "https://tg-store-bot-production.up.railway.app/api/v2").strip()
DB_PATH = os.getenv("DB_PATH", "shark_bot.db")
ADMIN_ID = int(os.getenv("ADMIN_ID", "9039181421"))
bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
def init_db():
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
cur = conn.cursor()
cur.execute("""
CREATE TABLE IF NOT EXISTS users (
user_id INTEGER PRIMARY KEY,
balance REAL DEFAULT 0.0
)
""")
cur.execute("""
CREATE TABLE IF NOT EXISTS orders (
id INTEGER PRIMARY KEY AUTOINCREMENT,
user_id INTEGER,
order_id INTEGER,
service_name TEXT,
status TEXT,
details TEXT
)
""")
conn.commit()
conn.close()
def get_db():
return sqlite3.connect(DB_PATH, check_same_thread=False)
def ensure_user(user_id: int):
conn = get_db()
cur = conn.cursor()
cur.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
if not cur.fetchone():
cur.execute("INSERT INTO users (user_id, balance) VALUES (?, 0.0)", (user_id,))
conn.commit()
conn.close()
def get_balance(user_id: int) -> float:
conn = get_db()
cur = conn.cursor()
cur.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,))
row = cur.fetchone()
conn.close()
return float(row[0]) if row else 0.0
def update_balance(user_id: int, delta: float):
conn = get_db()
cur = conn.cursor()
cur.execute("UPDATE users SET balance = ROUND(balance + ?, 4) WHERE user_id = ?", (delta, user_id))
conn.commit()
conn.close()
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
def main_menu(user_id: int):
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
@bot.message_handler(commands=['start'])
def start(message: types.Message):
ensure_user(message.from_user.id)
bal = get_balance(message.from_user.id)
text = (f"أهلاً بك في المتجر الرسمي للخدمات!\n\n"
f"معرفك: <code>{message.from_user.id}</code>\n"
f"الرصيد: <b>${bal:.2f}</b>")
bot.send_message(message.chat.id, text, reply_markup=main_menu(message.from_user.id))
@bot.message_handler(func=lambda m: m.text in [
"🛒 شراء حساب تيليجرام جاهز", "🔑 جلسات تيليجرام",
"💬 شحن تطبيقات الشات", "⭐ اشتراكات VIP",
"🌟 النجوم", "🚀 الرشق"
])
def category_handler(message: types.Message):
bot.send_message(message.chat.id, "جارِ جلب الخدمات المتاحة...")
data = call_api("services")
if "error" in data:
bot.send_message(message.chat.id, "خطأ في الاتصال بالسيرفر.")
return
kb = types.InlineKeyboardMarkup(row_width=1)
found = False
for item in data:
kb.add(types.InlineKeyboardButton(f"{item.get('name')} — ${item.get('price')}", callback_data=f"buy_{item.get('id')}"))
found = True
if not found:
bot.send_message(message.chat.id, "لا توجد خدمات متاحة في هذا القسم حالياً.")
else:
bot.send_message(message.chat.id, "اختر الخدمة المطلوبة:", reply_markup=kb)
@bot.message_handler(func=lambda m: m.text == "💳 شحن الرصيد")
def deposit(message: types.Message):
bot.send_message(message.chat.id, "لطرق الشحن، يرجى التواصل مع الدعم الفني.")
@bot.message_handler(func=lambda m: m.text == "👤 حسابي")
def profile(message: types.Message):
bal = get_balance(message.from_user.id)
bot.send_message(message.chat.id, f"معرفك: <code>{message.from_user.id}</code>\nرصيدك الحالي: <b>${bal:.2f}</b>")
if name == "main":
init_db()
bot.infinity_polling()
