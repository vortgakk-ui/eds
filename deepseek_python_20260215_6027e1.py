import telebot
import sqlite3
import logging
import time
from datetime import datetime

# Токен бота (предоставлен пользователем)
TOKEN = '8325751915:AAEtBHP1pB0lngmZtVNtrFkXJj01uWcvnjg'

# Имя канала для подписки (без @)
CHANNEL_USERNAME = 'news_mines'

# ID владельца бота (для админских функций)
OWNER_ID = '@kyniks'

# Настройка логирования
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Инициализация бота
bot = telebot.TeleBot(TOKEN)

# Подключение к базе данных SQLite
conn = sqlite3.connect('referral_bot.db', check_same_thread=False)
cursor = conn.cursor()

# Создание таблиц, если их нет
cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        balance INTEGER DEFAULT 0,
        subscribed_bonus INTEGER DEFAULT 0,
        referrer_id INTEGER,
        joined_date DATETIME DEFAULT CURRENT_TIMESTAMP
    )
''')

cursor.execute('''
    CREATE TABLE IF NOT EXISTS referrals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        referrer_id INTEGER,
        referred_id INTEGER,
        bonus INTEGER DEFAULT 3,
        awarded_date DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(referrer_id, referred_id)
    )
''')
conn.commit()

# ----- МИГРАЦИЯ БД: добавляем поля для бонусов, если их нет -----
def upgrade_database():
    # Проверяем, есть ли столбец last_daily_bonus в таблице users
    cursor.execute("PRAGMA table_info(users)")
    columns = [col[1] for col in cursor.fetchall()]
    if 'last_daily_bonus' not in columns:
        cursor.execute("ALTER TABLE users ADD COLUMN last_daily_bonus INTEGER")
        logger.info("Добавлен столбец last_daily_bonus")
    if 'last_3h_bonus' not in columns:
        cursor.execute("ALTER TABLE users ADD COLUMN last_3h_bonus INTEGER")
        logger.info("Добавлен столбец last_3h_bonus")
    conn.commit()

upgrade_database()
# ----------------------------------------------------------------

# Функция для получения username бота (для реферальной ссылки)
def get_bot_username():
    bot_info = bot.get_me()
    return bot_info.username

# Функция для проверки подписки пользователя на канал
def is_subscribed(user_id):
    try:
        member = bot.get_chat_member(f'@{CHANNEL_USERNAME}', user_id)
        return member.status in ['member', 'administrator', 'creator']
    except Exception as e:
        logger.error(f"Ошибка при проверке подписки пользователя {user_id}: {e}")
        return None

# Функция добавления нового пользователя в БД (если не существует)
def add_user_if_not_exists(user_id, username=None, referrer_id=None):
    try:
        cursor.execute('SELECT user_id FROM users WHERE user_id = ?', (user_id,))
        if cursor.fetchone() is None:
            # Новый пользователь
            cursor.execute('''
                INSERT INTO users (user_id, username, referrer_id, last_daily_bonus, last_3h_bonus)
                VALUES (?, ?, ?, NULL, NULL)
            ''', (user_id, username, referrer_id))
            conn.commit()

            # Если есть реферер, добавляем запись в referrals и начисляем бонус
            if referrer_id and referrer_id != user_id:
                cursor.execute('SELECT user_id FROM users WHERE user_id = ?', (referrer_id,))
                if cursor.fetchone():
                    cursor.execute('''
                        INSERT OR IGNORE INTO referrals (referrer_id, referred_id, bonus)
                        VALUES (?, ?, ?)
                    ''', (referrer_id, user_id, 3))
                    if cursor.rowcount > 0:
                        cursor.execute('''
                            UPDATE users SET balance = balance + 3 WHERE user_id = ?
                        ''', (referrer_id,))
                        conn.commit()
                        logger.info(f"Реферер {referrer_id} получил 3 GMP за реферала {user_id}")
        else:
            # Пользователь уже есть, обновляем username (на случай, если он сменил ник)
            cursor.execute('UPDATE users SET username = ? WHERE user_id = ?', (username, user_id))
            conn.commit()
    except sqlite3.Error as e:
        logger.error(f"Ошибка БД в add_user_if_not_exists: {e}")
        conn.rollback()

# Команда /start
@bot.message_handler(commands=['start'])
def start_message(message):
    user_id = message.from_user.id
    username = message.from_user.username
    text = message.text

    # Парсим реферальный параметр, если есть
    referrer_id = None
    if len(text.split()) > 1:
        try:
            referrer_id = int(text.split()[1])
        except ValueError:
            pass

    # Добавляем пользователя в БД (с возможным реферером)
    add_user_if_not_exists(user_id, username, referrer_id)

    # Приветствие и основное меню
    bot_name = get_bot_username()

    welcome_text = (
        f"👋 Привет, {message.from_user.first_name}!\n\n"
        f"💰 Зарабатывай GMP здесь:\n"
        f"• Подпишись на канал @{CHANNEL_USERNAME} – получи 2 GMP\n"
        f"• Приглашай друзей – за каждого друга 3 GMP\n"
        f"• Ежедневный бонус – 3 GMP каждые 24 часа\n"
        f"• Бонус каждые 3 часа – 1 GMP\n\n"
        f"👇 Используй кнопки ниже:"
    )

    # Создаём клавиатуру (5 кнопок, разбиты на ряды)
    markup = telebot.types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    btn1 = telebot.types.KeyboardButton("✅ Проверить подписку")
    btn2 = telebot.types.KeyboardButton("💰 Мой баланс")
    btn3 = telebot.types.KeyboardButton("🔗 Реферальная ссылка")
    btn4 = telebot.types.KeyboardButton("❓ Помощь")
    btn5 = telebot.types.KeyboardButton("🎁 Ежедневный бонус")
    btn6 = telebot.types.KeyboardButton("⏰ Бонус 3ч")
    btn7 = telebot.types.KeyboardButton("💸 Вывод")
    # Первый ряд
    markup.add(btn1, btn2)
    # Второй ряд
    markup.add(btn3, btn4)
    # Третий ряд
    markup.add(btn5, btn6)
    # Четвёртый ряд (одна кнопка по центру)
    markup.add(btn7)

    bot.send_message(message.chat.id, welcome_text, reply_markup=markup)

# Команда /balance (кнопка)
@bot.message_handler(func=lambda message: message.text == "💰 Мой баланс" or message.text == "/balance")
def balance_command(message):
    user_id = message.from_user.id
    try:
        cursor.execute('SELECT balance FROM users WHERE user_id = ?', (user_id,))
        row = cursor.fetchone()
        if row:
            balance = row[0]
            bot.send_message(message.chat.id, f"💳 Ваш баланс: <b>{balance} GMP</b>", parse_mode='HTML')
        else:
            add_user_if_not_exists(user_id, message.from_user.username)
            bot.send_message(message.chat.id, "💳 Ваш баланс: <b>0 GMP</b>", parse_mode='HTML')
    except sqlite3.Error as e:
        logger.error(f"Ошибка БД в balance_command: {e}")
        bot.send_message(message.chat.id, "❌ Произошла ошибка при получении баланса. Попробуйте позже.")

# Реферальная ссылка
@bot.message_handler(func=lambda message: message.text == "🔗 Реферальная ссылка" or message.text == "/referral")
def referral_link(message):
    user_id = message.from_user.id
    bot_name = get_bot_username()
    link = f"https://t.me/{bot_name}?start={user_id}"
    text = (
        f"🔗 Ваша реферальная ссылка:\n<code>{link}</code>\n\n"
        f"📤 Отправьте её друзьям. Когда друг перейдёт и запустит бота, вы получите 3 GMP."
    )
    bot.send_message(message.chat.id, text, parse_mode='HTML')

# Проверка подписки
@bot.message_handler(func=lambda message: message.text == "✅ Проверить подписку" or message.text == "/subscribe")
def check_subscription(message):
    user_id = message.from_user.id
    username = message.from_user.username
    add_user_if_not_exists(user_id, username)

    status = is_subscribed(user_id)

    if status is None:
        bot.send_message(message.chat.id, "❌ Не удалось проверить подписку. Возможно, бот не является администратором канала.")
        return

    if status:
        try:
            cursor.execute('''
                UPDATE users 
                SET balance = balance + 2, subscribed_bonus = 1 
                WHERE user_id = ? AND subscribed_bonus = 0
            ''', (user_id,))
            conn.commit()
            if cursor.rowcount > 0:
                bot.send_message(message.chat.id, "✅ Вы подписаны! Вам начислено <b>2 GMP</b>!", parse_mode='HTML')
            else:
                bot.send_message(message.chat.id, "✅ Вы уже получали бонус за подписку ранее.")
        except sqlite3.Error as e:
            logger.error(f"Ошибка БД при начислении бонуса за подписку: {e}")
            bot.send_message(message.chat.id, "❌ Произошла ошибка. Попробуйте позже.")
    else:
        bot.send_message(message.chat.id, f"❌ Вы не подписаны на канал @{CHANNEL_USERNAME}. Подпишитесь и нажмите снова.")

# ---------- НОВЫЕ ОБРАБОТЧИКИ ----------

# Ежедневный бонус (3 GMP раз в 24 часа)
@bot.message_handler(func=lambda message: message.text == "🎁 Ежедневный бонус" or message.text == "/daily")
def daily_bonus(message):
    user_id = message.from_user.id
    now = int(time.time())
    try:
        cursor.execute('SELECT last_daily_bonus FROM users WHERE user_id = ?', (user_id,))
        row = cursor.fetchone()
        if row is None:
            add_user_if_not_exists(user_id, message.from_user.username)
            last_bonus = None
        else:
            last_bonus = row[0]

        # Проверяем, можно ли получить бонус (прошло 24 часа = 86400 секунд)
        if last_bonus is None or (now - last_bonus) >= 86400:
            cursor.execute('''
                UPDATE users 
                SET balance = balance + 3, last_daily_bonus = ? 
                WHERE user_id = ?
            ''', (now, user_id))
            conn.commit()
            bot.send_message(message.chat.id, "🎉 Вы получили ежедневный бонус <b>3 GMP</b>! Заходите завтра!", parse_mode='HTML')
        else:
            # Сколько осталось до следующего бонуса
            next_time = last_bonus + 86400
            hours_left = (next_time - now) // 3600
            minutes_left = ((next_time - now) % 3600) // 60
            bot.send_message(message.chat.id, f"⏳ Вы уже получали бонус сегодня. Следующий будет через {hours_left} ч {minutes_left} мин.")
    except sqlite3.Error as e:
        logger.error(f"Ошибка БД в daily_bonus: {e}")
        bot.send_message(message.chat.id, "❌ Произошла ошибка. Попробуйте позже.")

# Бонус раз в 3 часа (1 GMP)
@bot.message_handler(func=lambda message: message.text == "⏰ Бонус 3ч" or message.text == "/hourly")
def hourly_bonus(message):
    user_id = message.from_user.id
    now = int(time.time())
    try:
        cursor.execute('SELECT last_3h_bonus FROM users WHERE user_id = ?', (user_id,))
        row = cursor.fetchone()
        if row is None:
            add_user_if_not_exists(user_id, message.from_user.username)
            last_bonus = None
        else:
            last_bonus = row[0]

        if last_bonus is None or (now - last_bonus) >= 10800:  # 3 часа = 10800 сек
            cursor.execute('''
                UPDATE users 
                SET balance = balance + 1, last_3h_bonus = ? 
                WHERE user_id = ?
            ''', (now, user_id))
            conn.commit()
            bot.send_message(message.chat.id, "🎉 Вы получили бонус <b>1 GMP</b>! Следующий через 3 часа.", parse_mode='HTML')
        else:
            next_time = last_bonus + 10800
            hours_left = (next_time - now) // 3600
            minutes_left = ((next_time - now) % 3600) // 60
            bot.send_message(message.chat.id, f"⏳ Бонус можно будет получить через {hours_left} ч {minutes_left} мин.")
    except sqlite3.Error as e:
        logger.error(f"Ошибка БД в hourly_bonus: {e}")
        bot.send_message(message.chat.id, "❌ Произошла ошибка. Попробуйте позже.")

# Вывод средств
@bot.message_handler(func=lambda message: message.text == "💸 Вывод" or message.text == "/withdraw")
def withdraw(message):
    user_id = message.from_user.id
    try:
        cursor.execute('SELECT balance FROM users WHERE user_id = ?', (user_id,))
        row = cursor.fetchone()
        if row is None:
            add_user_if_not_exists(user_id, message.from_user.username)
            balance = 0
        else:
            balance = row[0]

        if balance >= 50:
            bot.send_message(
                message.chat.id,
                f"💸 Для вывода средств (минимум 50 GMP) напишите {OWNER_ID}.\n"
                f"Ваш баланс: {balance} GMP.\n"
                f"Укажите в сообщении сумму и способ получения.",
                parse_mode='HTML'
            )
        else:
            bot.send_message(
                message.chat.id,
                f"❌ Недостаточно средств для вывода. Минимум 50 GMP.\n"
                f"Ваш баланс: {balance} GMP.",
                parse_mode='HTML'
            )
    except sqlite3.Error as e:
        logger.error(f"Ошибка БД в withdraw: {e}")
        bot.send_message(message.chat.id, "❌ Произошла ошибка. Попробуйте позже.")

# Помощь (обновлённая)
@bot.message_handler(func=lambda message: message.text == "❓ Помощь" or message.text == "/help")
def help_command(message):
    help_text = (
        "🤖 <b>Как зарабатывать GMP?</b>\n\n"
        f"1️⃣ Подпишитесь на канал @{CHANNEL_USERNAME} и нажмите «Проверить подписку» — получите 2 GMP.\n"
        "2️⃣ Приглашайте друзей по своей реферальной ссылке. За каждого друга, который запустит бота, вы получите 3 GMP.\n"
        "3️⃣ Ежедневный бонус: нажмите «🎁 Ежедневный бонус» — 3 GMP раз в 24 часа.\n"
        "4️⃣ Бонус каждые 3 часа: нажмите «⏰ Бонус 3ч» — 1 GMP.\n"
        "5️⃣ Вывод средств: минимум 50 GMP. После накопления нажмите «💸 Вывод» и следуйте инструкции.\n\n"
        "По всем вопросам обращайтесь к владельцу: @kyniks"
    )
    bot.send_message(message.chat.id, help_text, parse_mode='HTML')

# Обработка всех остальных сообщений
@bot.message_handler(func=lambda message: True)
def echo_all(message):
    bot.reply_to(message, "Извините, я не понимаю эту команду. Используйте кнопки или /help.")

# Запуск бота
if __name__ == '__main__':
    logger.info("Бот запущен...")
    try:
        bot.get_chat(f'@{CHANNEL_USERNAME}')
        logger.info(f"Бот имеет доступ к каналу @{CHANNEL_USERNAME}")
    except Exception as e:
        logger.warning(f"Бот не имеет доступа к каналу @{CHANNEL_USERNAME}: {e}. Проверка подписки может не работать.")

    while True:
        try:
            bot.infinity_polling(timeout=10, long_polling_timeout=5)
        except Exception as e:
            logger.error(f"Ошибка в polling: {e}")
            time.sleep(5)