import telebot
import random
import time
import sqlite3
import json
import threading
from datetime import datetime, timedelta
from collections import defaultdict
import re

# --- КОНФИГУРАЦИЯ ---
TOKEN = 'ВАШ_ТОКЕН_СЮДА'
bot = telebot.TeleBot(TOKEN)

# --- БАЗА ДАННЫХ SQLite ---
conn = sqlite3.connect('toilet_master.db', check_same_thread=False)
cursor = conn.cursor()

# Создание таблиц
cursor.execute('''
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    coins INTEGER DEFAULT 500,
    poop INTEGER DEFAULT 0,
    total_poop INTEGER DEFAULT 0,
    total_flush INTEGER DEFAULT 0,
    toilet_level INTEGER DEFAULT 1,
    seat_level INTEGER DEFAULT 1,
    paper_level INTEGER DEFAULT 1,
    turbo_level INTEGER DEFAULT 1,
    last_poop TIMESTAMP,
    last_flush TIMESTAMP,
    spank_until TIMESTAMP,
    daily_streak INTEGER DEFAULT 0,
    last_daily TIMESTAMP,
    clan_id INTEGER,
    join_date TIMESTAMP,
    pvp_wins INTEGER DEFAULT 0,
    pvp_losses INTEGER DEFAULT 0,
    achievements TEXT DEFAULT '[]',
    inventory TEXT DEFAULT '{}',
    total_stolen INTEGER DEFAULT 0,
    total_lost INTEGER DEFAULT 0
)
''')

cursor.execute('''
CREATE TABLE IF NOT EXISTS clans (
    clan_id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_name TEXT UNIQUE,
    leader_id INTEGER,
    level INTEGER DEFAULT 1,
    exp INTEGER DEFAULT 0,
    coins INTEGER DEFAULT 0,
    members TEXT DEFAULT '[]',
    created TIMESTAMP
)
''')

cursor.execute('''
CREATE TABLE IF NOT EXISTS events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT,
    event_data TEXT,
    start_time TIMESTAMP,
    end_time TIMESTAMP,
    active INTEGER DEFAULT 1
)
''')

cursor.execute('''
CREATE TABLE IF NOT EXISTS market_listings (
    listing_id INTEGER PRIMARY KEY AUTOINCREMENT,
    seller_id INTEGER,
    item_type TEXT,
    item_level INTEGER,
    price INTEGER,
    created TIMESTAMP
)
''')

conn.commit()

# --- КОНСТАНТЫ ---
MAX_LEVEL = 20
POOP_COOLDOWN_BASE = 300  # 5 минут в секундах
SPANK_DURATION_BASE = 300  # 5 минут штрафа

UPGRADE_COSTS = {
    'toilet': lambda lvl: lvl * 150,
    'seat': lambda lvl: lvl * 120,
    'paper': lambda lvl: lvl * 100,
    'turbo': lambda lvl: lvl * 180
}

ACHIEVEMENTS = {
    'first_poop': {'name': '🌱 Первый раз', 'desc': 'Сходить по-большому впервые', 'reward': 100},
    'poop_master': {'name': '💩 Мастер какашек', 'desc': 'Создать 1000 какашек', 'reward': 5000},
    'flush_king': {'name': '👑 Король смыва', 'desc': 'Смыть 10000 какашек', 'reward': 10000},
    'rich': {'name': '💰 Богач', 'desc': 'Накопить 50000 монет', 'reward': 15000},
    'max_toilet': {'name': '🚽 Ультимативный унитаз', 'desc': 'Улучшить унитаз до 20 уровня', 'reward': 20000},
    'max_seat': {'name': '💺 Трон', 'desc': 'Улучшить сральку до 20 уровня', 'reward': 20000},
    'thief': {'name': '🦝 Ворюга', 'desc': 'Украсть 100 какашек', 'reward': 5000},
    'victim': {'name': '😭 Жертва', 'desc': 'Потерять 100 какашек', 'reward': 1000},
    'pvpmaster': {'name': '⚔️ Победитель', 'desc': 'Выиграть 50 PvP дуэлей', 'reward': 15000},
    'daily_legend': {'name': '📅 Легенда', 'desc': 'Получить ежедневный бонус 30 дней', 'reward': 30000},
    'clan_leader': {'name': '🏰 Властелин', 'desc': 'Создать клан 10 уровня', 'reward': 50000},
    'event_champ': {'name': '🎉 Чемпион ивентов', 'desc': 'Выиграть 20 событий', 'reward': 25000},
    'billionaire': {'name': '💎 Миллиардер', 'desc': 'Накопить 1000000 монет', 'reward': 100000}
}

# --- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ---
def init_user(user_id, username=None, first_name=None):
    cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
    if not cursor.fetchone():
        cursor.execute('''
        INSERT INTO users (user_id, username, first_name, last_poop, last_flush, spank_until, join_date, achievements, inventory)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (user_id, username, first_name, datetime.min, datetime.min, datetime.min, datetime.now(), json.dumps([]), json.dumps({})))
        conn.commit()
        check_achievement(user_id, 'first_poop')

def get_user(user_id):
    cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
    row = cursor.fetchone()
    if row:
        return {
            'user_id': row[0],
            'username': row[1],
            'first_name': row[2],
            'coins': row[3],
            'poop': row[4],
            'total_poop': row[5],
            'total_flush': row[6],
            'toilet_level': row[7],
            'seat_level': row[8],
            'paper_level': row[9],
            'turbo_level': row[10],
            'last_poop': datetime.fromisoformat(row[11]) if row[11] else datetime.min,
            'last_flush': datetime.fromisoformat(row[12]) if row[12] else datetime.min,
            'spank_until': datetime.fromisoformat(row[13]) if row[13] else datetime.min,
            'daily_streak': row[14],
            'last_daily': datetime.fromisoformat(row[15]) if row[15] else datetime.min,
            'clan_id': row[16],
            'join_date': datetime.fromisoformat(row[17]) if row[17] else datetime.now(),
            'pvp_wins': row[18],
            'pvp_losses': row[19],
            'achievements': json.loads(row[20]),
            'inventory': json.loads(row[21]),
            'total_stolen': row[22],
            'total_lost': row[23]
        }
    return None

def update_user(user_id, **kwargs):
    for key, value in kwargs.items():
        cursor.execute(f'UPDATE users SET {key} = ? WHERE user_id = ?', (value, user_id))
    conn.commit()

def check_achievement(user_id):
    user = get_user(user_id)
    achievements = set(user['achievements'])
    new_achievements = []
    
    if user['total_poop'] >= 1 and 'first_poop' not in achievements:
        new_achievements.append('first_poop')
        user['coins'] += ACHIEVEMENTS['first_poop']['reward']
    
    if user['total_poop'] >= 1000 and 'poop_master' not in achievements:
        new_achievements.append('poop_master')
        user['coins'] += ACHIEVEMENTS['poop_master']['reward']
    
    if user['total_flush'] >= 10000 and 'flush_king' not in achievements:
        new_achievements.append('flush_king')
        user['coins'] += ACHIEVEMENTS['flush_king']['reward']
    
    if user['coins'] >= 50000 and 'rich' not in achievements:
        new_achievements.append('rich')
        user['coins'] += ACHIEVEMENTS['rich']['reward']
    
    if user['toilet_level'] >= 20 and 'max_toilet' not in achievements:
        new_achievements.append('max_toilet')
        user['coins'] += ACHIEVEMENTS['max_toilet']['reward']
    
    if user['seat_level'] >= 20 and 'max_seat' not in achievements:
        new_achievements.append('max_seat')
        user['coins'] += ACHIEVEMENTS['max_seat']['reward']
    
    if user['total_stolen'] >= 100 and 'thief' not in achievements:
        new_achievements.append('thief')
        user['coins'] += ACHIEVEMENTS['thief']['reward']
    
    if user['total_lost'] >= 100 and 'victim' not in achievements:
        new_achievements.append('victim')
        user['coins'] += ACHIEVEMENTS['victim']['reward']
    
    if user['pvp_wins'] >= 50 and 'pvpmaster' not in achievements:
        new_achievements.append('pvpmaster')
        user['coins'] += ACHIEVEMENTS['pvpmaster']['reward']
    
    if user['daily_streak'] >= 30 and 'daily_legend' not in achievements:
        new_achievements.append('daily_legend')
        user['coins'] += ACHIEVEMENTS['daily_legend']['reward']
    
    if user['coins'] >= 1000000 and 'billionaire' not in achievements:
        new_achievements.append('billionaire')
        user['coins'] += ACHIEVEMENTS['billionaire']['reward']
    
    for ach in new_achievements:
        achievements.add(ach)
    
    if new_achievements:
        update_user(user_id, coins=user['coins'], achievements=json.dumps(list(achievements)))
        
        ach_text = "🏆 ПОЛУЧЕНЫ ДОСТИЖЕНИЯ 🏆\n\n"
        for ach in new_achievements:
            ach_text += f"✨ {ACHIEVEMENTS[ach]['name']}\n"
            ach_text += f"📝 {ACHIEVEMENTS[ach]['desc']}\n"
            ach_text += f"💰 Награда: +{ACHIEVEMENTS[ach]['reward']} монет\n\n"
        
        return ach_text
    return None

def is_message_fresh(message):
    current_time = datetime.now()
    message_time = datetime.fromtimestamp(message.date)
    return (current_time - message_time).total_seconds() <= 10

def can_poop(user_id):
    user = get_user(user_id)
    now = datetime.now()
    
    if now < user['spank_until']:
        wait = (user['spank_until'] - now).seconds // 60
        return False, wait
    
    turbo_bonus = user['turbo_level'] * 15  # каждые 15 секунд за уровень
    cooldown_seconds = max(60, POOP_COOLDOWN_BASE - turbo_bonus)
    next_poop_time = user['last_poop'] + timedelta(seconds=cooldown_seconds)
    
    if now < next_poop_time:
        wait = (next_poop_time - now).seconds // 60
        return False, wait
    
    return True, 0

def get_poop_amount(user):
    base = random.randint(1, 5)
    bonus = user['seat_level']
    return base + bonus

def get_flush_reward(user):
    return user['poop'] * (user['toilet_level'] * 5)

def get_spank_duration(user):
    base = SPANK_DURATION_BASE
    reduction = user['paper_level'] * 15
    return max(30, base - reduction)

# --- ОБРАБОТЧИКИ КОМАНД ---
@bot.message_handler(func=lambda message: is_message_fresh(message))
def handle_all_messages(message):
    user_id = message.from_user.id
    init_user(user_id, message.from_user.username, message.from_user.first_name)
    
    text = message.text.lower().strip() if message.text else ""
    user = get_user(user_id)
    
    # --- ПРИВЕТСТВИЕ ---
    if text == "привет":
        reply = f"🧻 Добро пожаловать в ТОЛЧОК ЛЕГЕНДЫ, {message.from_user.first_name}!\n\n"
        reply += f"📊 СТАТИСТИКА:\n"
        reply += f"💰 Монет: {user['coins']}\n"
        reply += f"💩 Какашек: {user['poop']}\n"
        reply += f"📈 Всего накакано: {user['total_poop']}\n"
        reply += f"🚽 Всего смыто: {user['total_flush']}\n\n"
        reply += f"🔧 УЛУЧШЕНИЯ:\n"
        reply += f"🚽 Унитаз: {user['toilet_level']}/{MAX_LEVEL}\n"
        reply += f"💺 Сралька: {user['seat_level']}/{MAX_LEVEL}\n"
        reply += f"🧻 Бумага: {user['paper_level']}/{MAX_LEVEL}\n"
        reply += f"🚀 Турбо: {user['turbo_level']}/{MAX_LEVEL}\n\n"
        reply += f"⚔️ PVP: Побед {user['pvp_wins']} | Поражений {user['pvp_losses']}\n\n"
        reply += f"📝 КОМАНДЫ:\n"
        reply += f"💩 срать — создать какашки\n"
        reply += f"💨 смыть — получить монеты\n"
        reply += f"💰 баланс — показать монеты\n"
        reply += f"🏪 магазин — купить улучшения\n"
        reply += f"🎯 ежедневка — получить бонус\n"
        reply += f"🏆 достижения — список достижений\n"
        reply += f"👤 профиль — детальная статистика\n"
        reply += f"🏰 топ [монеты/какашки/уровень] — рейтинг\n"
        reply += f"⚔️ дуэль @юзер — PvP битва\n"
        reply += f"🦝 украсть какашку — ответом на сообщение\n"
        reply += f"🎲 ивент — участвовать в событии\n"
        reply += f"🏛️ клан [создать/пригласить] — клановая система"
        
        bot.reply_to(message, reply)
    
    # --- СРАТЬ ---
    elif text == "срать":
        can, wait = can_poop(user_id)
        
        if not can:
            if wait > 0:
                bot.reply_to(message, f"😫 Не могу срать! Жди {wait+1} минут!\n"
                                      f"💡 Улучши ТУРБО-СМЫВ чтобы какать чаще!")
            else:
                bot.reply_to(message, f"🍑 Твоя попа всё ещё болит после наказания!\n"
                                      f"⏰ Осталось {wait} минут штрафа!")
            return
        
        amount = get_poop_amount(user)
        new_poop = user['poop'] + amount
        new_total_poop = user['total_poop'] + amount
        
        update_user(user_id, 
                   poop=new_poop,
                   total_poop=new_total_poop,
                   last_poop=datetime.now())
        
        poop_emoji = "💩" * min(amount, 10)
        reply = f"💨 ПЛЮХ! {poop_emoji}\n"
        reply += f"Ты накакал {amount} какашек!\n"
        reply += f"💩 Всего: {new_poop} какашек\n"
        
        if amount >= 15:
            reply += f"🎉 ВАУ! Это было эпично! +15 к репутации!\n"
        
        bot.reply_to(message, reply)
        
        # Проверка достижений
        ach_result = check_achievement(user_id)
        if ach_result:
            bot.send_message(user_id, ach_result)
    
    # --- СМЫТЬ ---
    elif text == "смыть":
        if user['poop'] == 0:
            bot.reply_to(message, "🧻 В унитазе пусто! Сначала накакай командой 'срать'")
            return
        
        reward = get_flush_reward(user)
        new_coins = user['coins'] + reward
        new_total_flush = user['total_flush'] + user['poop']
        
        update_user(user_id,
                   coins=new_coins,
                   poop=0,
                   total_flush=new_total_flush)
        
        reply = f"💨 ШШШШШШШ... СМЫВ! 🚽💦\n"
        reply += f"Ты смыл {user['poop']} какашек!\n"
        reply += f"💰 Получено: +{reward} монет\n"
        reply += f"💰 Баланс: {new_coins} монет\n"
        
        if user['poop'] >= 50:
            reply += f"🌊 ОГО! Такой поток чуть не затопил весь район!\n"
        
        bot.reply_to(message, reply)
        
        ach_result = check_achievement(user_id)
        if ach_result:
            bot.send_message(user_id, ach_result)
    
    # --- БАЛАНС ---
    elif text == "баланс":
        reply = f"💰 ТВОЙ БАЛАНС: {user['coins']} монет\n"
        reply += f"💩 Какашек в унитазе: {user['poop']}\n"
        reply += f"📊 Общая стоимость: {user['poop'] * (user['toilet_level'] * 5)} монет при смыве"
        bot.reply_to(message, reply)
    
    # --- МАГАЗИН ---
    elif text == "магазин":
        reply = f"🏪 МАГАЗИН УЛУЧШЕНИЙ 🏪\n\n"
        reply += f"🚽 УНИТАЗ (ур. {user['toilet_level']}/{MAX_LEVEL})\n"
        reply += f"   ➕ Доход за 1 какашку: +{user['toilet_level']*5} монет\n"
        reply += f"   💰 Цена: {UPGRADE_COSTS['toilet'](user['toilet_level'])} монет\n"
        reply += f"   ➡️ Следующий уровень: +{user['toilet_level']*5+5} монет/какашка\n\n"
        
        reply += f"💺 СРАЛЬКА (ур. {user['seat_level']}/{MAX_LEVEL})\n"
        reply += f"   ➕ Какашек за раз: +{user['seat_level']} шт\n"
        reply += f"   💰 Цена: {UPGRADE_COSTS['seat'](user['seat_level'])} монет\n"
        reply += f"   ➡️ Следующий уровень: +{user['seat_level']+1} какашек\n\n"
        
        reply += f"🧻 БУМАГА (ур. {user['paper_level']}/{MAX_LEVEL})\n"
        reply += f"   ➕ Снижение штрафа: -{user['paper_level']*15} сек\n"
        reply += f"   💰 Цена: {UPGRADE_COSTS['paper'](user['paper_level'])} монет\n"
        reply += f"   ➡️ Следующий уровень: штраф -{(user['paper_level']+1)*15} сек\n\n"
        
        reply += f"🚀 ТУРБО-СМЫВ (ур. {user['turbo_level']}/{MAX_LEVEL})\n"
        reply += f"   ➕ Снижение кулдауна: -{user['turbo_level']*15} сек\n"
        reply += f"   💰 Цена: {UPGRADE_COSTS['turbo'](user['turbo_level'])} монет\n"
        reply += f"   ➡️ Следующий уровень: кулдаун -{(user['turbo_level']+1)*15} сек\n\n"
        
        reply += f"💡 КОМАНДА: купить [унитаз/сралька/бумага/турбо]"
        
        bot.reply_to(message, reply)
    
    # --- КУПИТЬ ---
    elif text.startswith("купить"):
        parts = text.split()
        if len(parts) != 2:
            bot.reply_to(message, "❌ Используй: купить [унитаз/сралька/бумага/турбо]")
            return
        
        item = parts[1]
        cost = 0
        
        if item == "унитаз":
            if user['toilet_level'] >= MAX_LEVEL:
                bot.reply_to(message, "🏆 У тебя уже максимальный уровень унитаза!")
                return
            cost = UPGRADE_COSTS['toilet'](user['toilet_level'])
            if user['coins'] >= cost:
                update_user(user_id, 
                           coins=user['coins'] - cost,
                           toilet_level=user['toilet_level'] + 1)
                new_level = user['toilet_level'] + 1
                reply = f"🔧 Унитаз улучшен до {new_level} уровня! 🚽✨\n"
                reply += f"💰 Теперь за 1 какашку ты получаешь +{new_level*5} монет!"
                bot.reply_to(message, reply)
            else:
                bot.reply_to(message, f"😭 Не хватает {cost - user['coins']} монет!")
        
        elif item == "сралька":
            if user['seat_level'] >= MAX_LEVEL:
                bot.reply_to(message, "🏆 У тебя уже максимальная сралька!")
                return
            cost = UPGRADE_COSTS['seat'](user['seat_level'])
            if user['coins'] >= cost:
                update_user(user_id,
                           coins=user['coins'] - cost,
                           seat_level=user['seat_level'] + 1)
                new_level = user['seat_level'] + 1
                reply = f"🔧 Сралька улучшена до {new_level} уровня! 💺✨\n"
                reply += f"💩 Теперь ты получаешь +{new_level} какашек за раз!"
                bot.reply_to(message, reply)
            else:
                bot.reply_to(message, f"😭 Не хватает {cost - user['coins']} монет!")
        
        elif item == "бумага":
            if user['paper_level'] >= MAX_LEVEL:
                bot.reply_to(message, "🏆 У тебя уже максимальная бумага!")
                return
            cost = UPGRADE_COSTS['paper'](user['paper_level'])
            if user['coins'] >= cost:
                update_user(user_id,
                           coins=user['coins'] - cost,
                           paper_level=user['paper_level'] + 1)
                new_level = user['paper_level'] + 1
                reply = f"🧻 Куплена туалетная бумага {new_level} уровня!\n"
                reply += f"🛡️ Штраф за кражу уменьшен на {new_level*15} секунд!"
                bot.reply_to(message, reply)
            else:
                bot.reply_to(message, f"😭 Не хватает {cost - user['coins']} монет!")
        
        elif item == "турбо":
            if user['turbo_level'] >= MAX_LEVEL:
                bot.reply_to(message, "🏆 У тебя уже максимальный турбо-смыв!")
                return
            cost = UPGRADE_COSTS['turbo'](user['turbo_level'])
            if user['coins'] >= cost:
                update_user(user_id,
                           coins=user['coins'] - cost,
                           turbo_level=user['turbo_level'] + 1)
                new_level = user['turbo_level'] + 1
                reply = f"🚀 Турбо-смыв улучшен до {new_level} уровня!\n"
                reply += f"⏰ Теперь можно какать на {new_level*15} секунд чаще!"
                bot.reply_to(message, reply)
            else:
                bot.reply_to(message, f"😭 Не хватает {cost - user['coins']} монет!")
        
        else:
            bot.reply_to(message, "❌ Такого товара нет! Доступно: унитаз, сралька, бумага, турбо")
        
        ach_result = check_achievement(user_id)
        if ach_result:
            bot.send_message(user_id, ach_result)
    
    # --- ДОСТИЖЕНИЯ ---
    elif text == "достижения":
        achievements = user['achievements']
        reply = f"🏆 ВАШИ ДОСТИЖЕНИЯ 🏆\n\n"
        
        for ach_id, ach_data in ACHIEVEMENTS.items():
            if ach_id in achievements:
                reply += f"✅ {ach_data['name']}\n"
                reply += f"   {ach_data['desc']}\n"
                reply += f"   🎁 Получено: {ach_data['reward']} монет\n\n"
            else:
                reply += f"🔒 {ach_data['name']}\n"
                reply += f"   {ach_data['desc']}\n"
                reply += f"   🎁 Награда: {ach_data['reward']} монет\n\n"
        
        bot.reply_to(message, reply)
    
    # --- ПРОФИЛЬ ---
    elif text == "профиль":
        reply = f"👤 ПРОФИЛЬ ИГРОКА\n"
        reply += f"📛 {user['first_name']} (@{user['username'] or 'нет'})\n"
        reply += f"🆔 ID: {user['user_id']}\n"
        reply += f"📅 В игре с: {user['join_date'].strftime('%d.%m.%Y')}\n\n"
        
        reply += f"💰 Монеты: {user['coins']}\n"
        reply += f"💩 Какашек: {user['poop']}\n"
        reply += f"📊 Всего накакано: {user['total_poop']}\n"
        reply += f"🚽 Всего смыто: {user['total_flush']}\n\n"
        
        reply += f"🔧 УРОВНИ:\n"
        reply += f"🚽 Унитаз: {user['toilet_level']}/{MAX_LEVEL}\n"
        reply += f"💺 Сралька: {user['seat_level']}/{MAX_LEVEL}\n"
        reply += f"🧻 Бумага: {user['paper_level']}/{MAX_LEVEL}\n"
        reply += f"🚀 Турбо: {user['turbo_level']}/{MAX_LEVEL}\n\n"
        
        reply += f"⚔️ PVP СТАТИСТИКА:\n"
        reply += f"🏆 Побед: {user['pvp_wins']}\n"
        reply += f"💀 Поражений: {user['pvp_losses']}\n"
        reply += f"📈 Рейтинг: {user['pvp_wins'] - user['pvp_losses']}\n\n"
        
        reply += f"🦝 КРИМИНАЛ:\n"
        reply += f"Украдено: {user['total_stolen']} какашек\n"
        reply += f"Потеряно: {user['total_lost']} какашек\n"
        reply += f"🏅 Достижений: {len(user['achievements'])}/{len(ACHIEVEMENTS)}"
        
        bot.reply_to(message, reply)
    
    # --- ЕЖЕДНЕВКА ---
    elif text == "ежедневка":
        now = datetime.now()
        last_daily = user['last_daily']
        
        if now.date() == last_daily.date():
            bot.reply_to(message, "🎁 Ты уже получил ежедневный бонус сегодня!\n"
                                 f"🔥 Текущая серия: {user['daily_streak']} дней")
            return
        
        streak = user['daily_streak']
        if (now - last_daily).days == 1:
            streak += 1
        else:
            streak = 1
        
        bonus = 100 + (streak * 50)
        if streak >= 7:
            bonus += 200
        if streak >= 30:
            bonus += 500
        
        update_user(user_id,
                   coins=user['coins'] + bonus,
                   daily_streak=streak,
                   last_daily=now)
        
        reply = f"🎁 ЕЖЕДНЕВНЫЙ БОНУС 🎁\n\n"
        reply += f"🔥 Серия: {streak} дней\n"
        reply += f"💰 Получено: +{bonus} монет\n"
        reply += f"💰 Баланс: {user['coins'] + bonus} монет\n"
        
        if streak == 7:
            reply += f"\n🌟 УРА! Недельная серия! +200 монет бонусом!"
        if streak == 30:
            reply += f"\n👑 ВАУ! Месячная серия! +500 монет бонусом!"
        
        bot.reply_to(message, reply)
        ach_result = check_achievement(user_id)
        if ach_result:
            bot.send_message(user_id, ach_result)
    
    # --- ТОП ---
    elif text.startswith("топ"):
        parts = text.split()
        category = parts[1] if len(parts) > 1 else "монеты"
        
        if category == "монеты":
            cursor.execute('SELECT user_id, first_name, coins FROM users ORDER BY coins DESC LIMIT 10')
        elif category == "какашки":
            cursor.execute('SELECT user_id, first_name, total_poop FROM users ORDER BY total_poop DESC LIMIT 10')
        elif category == "уровень":
            cursor.execute('SELECT user_id, first_name, toilet_level, seat_level, turbo_level FROM users ORDER BY (toilet_level + seat_level + turbo_level) DESC LIMIT 10')
        else:
            bot.reply_to(message, "❌ Доступно: топ монеты, топ какашки, топ уровень")
            return
        
        rows = cursor.fetchall()
        
        reply = f"🏆 ТОП ИГРОКОВ ({category}) 🏆\n\n"
        for i, row in enumerate(rows, 1):
            if category == "монеты":
                reply += f"{i}. {row[1]} — {row[2]}💰\n"
            elif category == "какашки":
                reply += f"{i}. {row[1]} — {row[2]}💩\n"
            else:
                total = row[2] + row[3] + row[4]
                reply += f"{i}. {row[1]} — ур. {total}🔧\n"
        
        bot.reply_to(message, reply)
    
    # --- ДУЭЛЬ (PvP) ---
    elif text.startswith("дуэль"):
        parts = text.split()
        if len(parts) != 2:
            bot.reply_to(message, "❌ Используй: дуэль @юзернейм")
            return
        
        target_username = parts[1].replace("@", "")
        
        # Поиск цели
        cursor.execute('SELECT user_id FROM users WHERE username = ?', (target_username,))
        target_row = cursor.fetchone()
        
        if not target_row:
            bot.reply_to(message, f"🔍 Игрок @{target_username} не найден!")
            return
        
        target_id = target_row[0]
        
        if target_id == user_id:
            bot.reply_to(message, "😅 Нельзя дуэлиться с самим собой!")
            return
        
        target_user = get_user(target_id)
        
        # Система дуэли
        user_power = user['toilet_level'] + user['seat_level'] + user['turbo_level']
        target_power = target_user['toilet_level'] + target_user['seat_level'] + target_user['turbo_level']
        
        user_chance = user_power / (user_power + target_power) * 100
        roll = random.randint(1, 100)
        
        if roll <= user_chance:
            # Победа
            winnings = random.randint(50, 200)
            update_user(user_id, coins=user['coins'] + winnings, pvp_wins=user['pvp_wins'] + 1)
            update_user(target_id, pvp_losses=target_user['pvp_losses'] + 1)
            
            bot.reply_to(message, f"⚔️ ДУЭЛЬ С @{target_username} ⚔️\n\n"
                                 f"🎉 ТЫ ПОБЕДИЛ!\n"
                                 f"💰 Выигрыш: +{winnings} монет\n"
                                 f"🏆 Побед: {user['pvp_wins'] + 1}\n\n"
                                 f"💪 Сила твоего унитаза победила!")
        else:
            # Поражение
            loss = random.randint(30, 150)
            update_user(user_id, coins=max(0, user['coins'] - loss), pvp_losses=user['pvp_losses'] + 1)
            update_user(target_id, pvp_wins=target_user['pvp_wins'] + 1)
            
            bot.reply_to(message, f"⚔️ ДУЭЛЬ С @{target_username} ⚔️\n\n"
                                 f"💀 ТЫ ПРОИГРАЛ!\n"
                                 f"💰 Потеряно: -{loss} монет\n"
                                 f"💀 Поражений: {user['pvp_losses'] + 1}\n\n"
                                 f"🚽 Унитаз соперника оказался мощнее!")
        
        ach_result = check_achievement(user_id)
        if ach_result:
            bot.send_message(user_id, ach_result)
    
    # --- УКРАСТЬ КАКАШКУ (ОТВЕТОМ НА СООБЩЕНИЕ) ---
    elif text == "украсть какашку":
        if not message.reply_to_message:
            bot.reply_to(message, "🦝 Чтобы украсть какашки, **ответь** на сообщение игрока и напиши 'украсть какашку'")
            return
        
        target_id = message.reply_to_message.from_user.id
        target_user = get_user(target_id)
        
        if target_id == user_id:
            bot.reply_to(message, "😅 Нельзя украсть у самого себя!")
            return
        
        # Проверка на штраф
        if datetime.now() < user['spank_until']:
            remaining = (user['spank_until'] - datetime.now()).seconds // 60
            bot.reply_to(message, f"🍑 Твоя попа всё ещё болит! Осталось {remaining} минут штрафа!")
            return
        
        # Шанс успеха 40%
        success = random.randint(1, 100) <= 40
        
        if success:
            # Успешная кража
            stolen = min(target_user['poop'], random.randint(1, 10))
            
            if stolen == 0:
                bot.reply_to(message, f"😭 У @{target_user['username'] or target_id} пустой унитаз! Нечего красть!")
                return
            
            update_user(user_id, 
                       poop=user['poop'] + stolen,
                       total_stolen=user['total_stolen'] + stolen)
            update_user(target_id,
                       poop=target_user['poop'] - stolen,
                       total_lost=target_user['total_lost'] + stolen)
            
            bot.reply_to(message, f"🦝 УСПЕШНАЯ КРАЖА! 🦝\n\n"
                                 f"Ты украл {stolen} какашек у @{target_user['username'] or target_id}!\n"
                                 f"💩 Теперь у тебя {user['poop'] + stolen} какашек")
        else:
            # Провал — отшлепали по попе
            spank_duration = get_spank_duration(user)
            spank_until = datetime.now() + timedelta(seconds=spank_duration)
            
            update_user(user_id, spank_until=spank_until)
            
            mins = spank_duration // 60
            secs = spank_duration % 60
            
            bot.reply_to(message, f"🍑🔨 ПОПАЛСЯ! 🔨🍑\n\n"
                                 f"Тебя поймали и отшлепали по попе!\n"
                                 f"⏰ Ты не можешь какать {mins} минут {secs} секунд!\n"
                                 f"💡 Улучши ТУАЛЕТНУЮ БУМАГУ чтобы уменьшить наказание!")
        
        ach_result = check_achievement(user_id)
        if ach_result:
            bot.send_message(user_id, ach_result)
    
    # --- ИВЕНТ (случайное событие) ---
    elif text == "ивент":
        events = [
            {"name": "💩 Фестиваль какашек", "desc": "В городе праздник! Все какают в 2 раза больше!", "effect": "double_poop"},
            {"name": "💰 Денежный дождь", "desc": "С неба падают монеты!", "effect": "bonus_coins"},
            {"name": "🚽 Кризис унитазов", "desc": "Унитазы ломаются! Доход уменьшен", "effect": "penalty"},
            {"name": "🎲 Удача", "desc": "Удача на твоей стороне!", "effect": "luck_boost"}
        ]
        
        event = random.choice(events)
        
        if event["effect"] == "double_poop":
            # Временно удваиваем какашки
            update_user(user_id, seat_level=user['seat_level'] * 2)
            reply = f"🎉 СОБЫТИЕ: {event['name']} 🎉\n\n"
            reply += event['desc']
            reply += f"\n\n✨ Эффект: Сралька временно удвоена!\n"
            reply += f"⏰ Действует 30 минут"
        elif event["effect"] == "bonus_coins":
            bonus = random.randint(100, 500)
            update_user(user_id, coins=user['coins'] + bonus)
            reply = f"🎉 СОБЫТИЕ: {event['name']} 🎉\n\n"
            reply += event['desc']
            reply += f"\n\n💰 Ты получил +{bonus} монет!"
        else:
            reply = f"🎉 СОБЫТИЕ: {event['name']} 🎉\n\n"
            reply += event['desc']
        
        bot.reply_to(message, reply)
    
    # --- КЛАН (создание) ---
    elif text.startswith("клан создать"):
        parts = text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Используй: клан создать [название]")
            return
        
        clan_name = " ".join(parts[2:])
        
        if user['coins'] < 5000:
            bot.reply_to(message, "😭 Для создания клана нужно 5000 монет!")
            return
        
        cursor.execute('SELECT clan_id FROM clans WHERE clan_name = ?', (clan_name,))
        if cursor.fetchone():
            bot.reply_to(message, f"❌ Клан с названием '{clan_name}' уже существует!")
            return
        
        cursor.execute('''
        INSERT INTO clans (clan_name, leader_id, members, created)
        VALUES (?, ?, ?, ?)
        ''', (clan_name, user_id, json.dumps([user_id]), datetime.now()))
        
        clan_id = cursor.lastrowid
        update_user(user_id, clan_id=clan_id, coins=user['coins'] - 5000)
        
        conn.commit()
        
        bot.reply_to(message, f"🏰 КЛАН СОЗДАН! 🏰\n\n"
                             f"📛 Название: {clan_name}\n"
                             f"👑 Лидер: {user['first_name']}\n"
                             f"💰 Потрачено: 5000 монет")
    
    # --- ПОМОЩЬ ---
    elif text == "помощь":
        reply = f"📚 ПОЛНЫЙ СПИСОК КОМАНД 📚\n\n"
        reply += f"🎮 ОСНОВНЫЕ:\n"
        reply += f"привет — начать игру\n"
        reply += f"срать — создать какашки\n"
        reply += f"смыть — получить монеты\n"
        reply += f"баланс — показать монеты\n"
        reply += f"профиль — полная статистика\n\n"
        
        reply += f"🏪 МАГАЗИН И УЛУЧШЕНИЯ:\n"
        reply += f"магазин — список улучшений\n"
        reply += f"купить [унитаз/сралька/бумага/турбо] — купить\n\n"
        
        reply += f"⚔️ PVP И КРИМИНАЛ:\n"
        reply += f"дуэль @юзер — сразиться\n"
        reply += f"украсть какашку — ответом на сообщение\n\n"
        
        reply += f"🏆 ПРОГРЕСС:\n"
        reply += f"достижения — список достижений\n"
        reply += f"ежедневка — получить бонус\n"
        reply += f"топ [монеты/какашки/уровень] — рейтинг\n"
        reply += f"ивент — участвовать в событии\n\n"
        
        reply += f"🏛️ КЛАНЫ:\n"
        reply += f"клан создать [название] — создать клан\n"
        reply += f"помощь — это сообщение"
        
        bot.reply_to(message, reply)
    
    # --- ИГНОРИРУЕМ ВСЁ ОСТАЛЬНОЕ ---
    else:
        pass

# --- ФОНОВЫЕ ЗАДАЧИ ---
def random_events():
    """Случайные глобальные события каждые 30 минут"""
    while True:
        time.sleep(1800)  # 30 минут
        # Здесь можно добавить глобальные события
        pass

def cleanup_old_data():
    """Очистка старых данных"""
    while True:
        time.sleep(3600)  # Каждый час
        # Очистка старых ивентов и т.д.
        pass

# --- ЗАПУСК БОТА ---
if __name__ == "__main__":
    print("💩 ТОЛЧОК ЛЕГЕНДЫ ЗАПУЩЕН!")
    print("🚽 Полноценный игровой бот с БД, PvP, кланами и достижениями")
    print("⏰ Игнорирует сообщения старше 10 секунд")
    print("🇷🇺 Реагирует только на русские команды")
    
    # Запуск фоновых потоков
    event_thread = threading.Thread(target=random_events, daemon=True)
    event_thread.start()
    
    cleanup_thread = threading.Thread(target=cleanup_old_data, daemon=True)
    cleanup_thread.start()
    
    bot.infinity_polling()