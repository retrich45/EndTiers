from dotenv import load_dotenv

load_dotenv()
import os
import re
import asyncio
import traceback
import sqlite3
import time
import io
import json
import base64
import urllib.request
import urllib.error
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import discord
from discord.ext import commands
from discord import app_commands

# ==============================
# НАСТРОЙКИ
# ==============================

TOKEN = os.getenv("DISCORD_BOT_TOKEN")
GUILD_ID = 1501095215820181666  # Основной сервер (для старых настроек)
KIT_BY_GUILD = {
    1501095215820181666: "Standart",
    1559112155029180486: "DiaStandart",
    1559132288917315617: "StPro",
    1559879268157104200: "StPlus",
    1559273987027112077: "Buri",
}
GITHUB_REPO = os.getenv("ENDTIERS_GITHUB_REPO", "retrich45/EndTiers")
GITHUB_TOKEN = os.getenv("ENDTIERS_GITHUB_TOKEN")
GITHUB_DATA_PATH = "data.json"
DB_PATH = "endtiers.db"

NORMAL_CATEGORY = "квалификационные тесты"
HIGH_CATEGORY = "ht3+ тесты"
APPLICATION_CATEGORY = "заявки на тестера"
LOGS_CHANNEL = "📠┃logs"
TRANSCRIPTS_CHANNEL = "📑┃transcripts"
PANEL_CHANNEL = "пройти-тест"

RESULTS_CHANNEL = "🥇┃результаты"

TIER_NAMES = {
    "LT5": "Low Tier 5",
    "HT5": "High Tier 5",
    "LT4": "Low Tier 4",
    "HT4": "High Tier 4",
    "LT3": "Low Tier 3",
    "HT3": "High Tier 3",
    "LT2": "Low Tier 2",
    "HT2": "High Tier 2",
    "LT1": "Low Tier 1",
    "HT1": "High Tier 1",
}

# Чем меньше число, тем выше тир.
TIER_RANKS = {
    "LT3": 0,
    "HT3": 1,
    "LT2": 2,
    "HT2": 3,
    "LT1": 4,
    "HT1": 5,
    "HT4": 6,
    "LT4": 7,
    "HT5": 8,
    "LT5": 9,
}

HIGH_TEST_ALLOWED_TIERS = {"LT3", "HT3", "LT2", "HT2", "LT1", "HT1"}

NORMAL_ROLES = [
    "Тиртестер",
    "Старший Тиртестер",
    "Модератор",
    "Network Moderator🛜",
    "Главный Тиртестер",
    "Менеджер Тирлиста",
]

HIGH_ROLES = [
    "Старший Тиртестер",
    "Модератор",
    "Network Moderator🛜",
    "Главный Тиртестер",
    "Менеджер Тирлиста",
]

# ==============================
# ЗАПУСК
# ==============================

print("[1/4] Файл main.py запущен.", flush=True)

if not TOKEN:
    print(
        "[ОШИБКА] Переменная DISCORD_BOT_TOKEN не найдена.",
        flush=True,
    )
    print(
        "Проверь, что переменная задана в Windows.",
        flush=True,
    )
    raise SystemExit(1)

print("[2/4] Токен найден.", flush=True)

intents = discord.Intents.default()
intents.guilds = True
intents.members = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)

# ==============================
# ПРОВЕРКА ПРИВЯЗКИ MINECRAFT-НИКА
# ==============================

def get_linked_minecraft_nickname(guild_id: int, user_id: int):
    """Возвращает привязанный Minecraft-ник или None, если привязки нет."""
    try:
        with sqlite3.connect(DB_PATH, timeout=10) as db:
            row = db.execute(
                "SELECT nickname FROM minecraft_links WHERE guild_id=? AND user_id=?",
                (guild_id, user_id),
            ).fetchone()
        return row[0] if row and row[0] else None
    except sqlite3.Error as error:
        print(f"[ОШИБКА] Проверка Minecraft-привязки: {error}", flush=True)
        return None


# ==============================
# КОМАНДА /link
# ==============================

@bot.tree.command(name="link", description="Привязать Minecraft-ник")
@app_commands.guild_only()
async def link(interaction: discord.Interaction, nickname: str):
    # Сразу подтверждаем получение команды
    await interaction.response.defer(ephemeral=True, thinking=True)

    try:
        nickname = nickname.strip()

        if not re.fullmatch(r"[a-zA-Z0-9_]{3,16}", nickname):
            await interaction.followup.send(
                "❌ Неверный ник! Java-ник должен содержать от 3 до 16 символов: "
                "английские буквы, цифры и знак _.",
                ephemeral=True,
            )
            return

        if interaction.guild_id is None:
            await interaction.followup.send(
                "❌ Команда доступна только на сервере.",
                ephemeral=True,
            )
            return

        with sqlite3.connect(DB_PATH, timeout=10) as db:
            db.execute(
                """
                INSERT INTO minecraft_links (guild_id, user_id, nickname)
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id, user_id)
                DO UPDATE SET nickname = excluded.nickname
                """,
                (interaction.guild_id, interaction.user.id, nickname),
            )

        await interaction.followup.send(
            f"✅ Minecraft-ник **{nickname}** сохранён!",
            ephemeral=True,
        )

    except Exception as error:
        print(f"[ОШИБКА] Команда /link: {error}", flush=True)
        traceback.print_exc()

        await interaction.followup.send(
            "❌ Не удалось сохранить ник. Проверь ошибки в CMD.",
            ephemeral=True,
        )
active_tickets = set()
ticket_lock = asyncio.Lock()
# ==============================
# БАЗА ДАННЫХ КУЛДАУНОВ
# ==============================

COOLDOWN_SECONDS = 7 * 24 * 60 * 60

def init_cooldown_db():
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS ticket_creation_cooldowns (
                guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
                ticket_type TEXT NOT NULL, expires_at INTEGER NOT NULL,
                issued_by INTEGER NOT NULL,
                PRIMARY KEY (guild_id, user_id, ticket_type)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS test_cooldowns (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                test_type TEXT NOT NULL,
                expires_at INTEGER NOT NULL,
                PRIMARY KEY (guild_id, user_id, test_type)
            )
        """)
    columns = {
        row[1]
        for row in db.execute(
            "PRAGMA table_info(minecraft_links)"
        ).fetchall()
    }

    if not columns:
        db.execute("""
            CREATE TABLE minecraft_links (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                nickname TEXT NOT NULL,
                PRIMARY KEY (guild_id, user_id)
            )
        """)

    elif {"discord_id", "minecraft_name"}.issubset(columns):
        db.execute("""
            ALTER TABLE minecraft_links
            RENAME TO minecraft_links_old
        """)

        db.execute("""
            CREATE TABLE minecraft_links (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                nickname TEXT NOT NULL,
                PRIMARY KEY (guild_id, user_id)
            )
        """)

        print(
            "[БАЗА ДАННЫХ] Старая таблица сохранена как "
            "minecraft_links_old.",
            flush=True,
        )

    elif not {"guild_id", "user_id", "nickname"}.issubset(columns):
        raise RuntimeError(
            f"Неизвестная структура minecraft_links: {sorted(columns)}"
        )

    db.execute("""
        CREATE TABLE IF NOT EXISTS test_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            player_id INTEGER NOT NULL,
            tester_id INTEGER NOT NULL,
            previous_tier TEXT,
            new_tier TEXT NOT NULL,
            completed_at TEXT NOT NULL,
            test_type TEXT NOT NULL DEFAULT 'normal'
        )
    """)
    history_columns = {
        row[1] for row in db.execute("PRAGMA table_info(test_history)").fetchall()
    }
    if "test_type" not in history_columns:
        db.execute(
            "ALTER TABLE test_history ADD COLUMN test_type TEXT NOT NULL DEFAULT 'normal'"
        )

def get_cooldown(guild_id, user_id, test_type):
    with sqlite3.connect(DB_PATH) as db:
        row = db.execute("""
            SELECT expires_at
            FROM test_cooldowns
            WHERE guild_id = ? AND user_id = ? AND test_type = ?
        """, (guild_id, user_id, test_type)).fetchone()

    if row is None:
        return 0

    return row[0]


def set_cooldown(guild_id, user_id, test_type):
    expires_at = int(time.time()) + COOLDOWN_SECONDS

    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            INSERT INTO test_cooldowns
                (guild_id, user_id, test_type, expires_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id, user_id, test_type)
            DO UPDATE SET expires_at = excluded.expires_at
        """, (guild_id, user_id, test_type, expires_at))


def format_remaining(seconds):
    days = seconds // 86400
    hours = (seconds % 86400) // 3600
    minutes = (seconds % 3600) // 60

    if days:
        return f"{days} дн. {hours} ч."
    if hours:
        return f"{hours} ч. {minutes} мин."
    return f"{minutes} мин."

async def publish_site_data():
    """Обновляет data.json в GitHub Pages из последней истории тестов по каждому киту."""
    if not GITHUB_TOKEN:
        print("[САЙТ] ENDTIERS_GITHUB_TOKEN не задан — синхронизация пропущена.", flush=True)
        return False
    points = {"HT1": 60, "LT1": 45, "HT2": 30, "LT2": 20, "HT3": 10, "LT3": 6, "HT4": 4, "LT4": 3, "HT5": 2, "LT5": 1}
    players = {}
    with sqlite3.connect(DB_PATH) as db:
        db.row_factory = sqlite3.Row
        for guild_id, kit in KIT_BY_GUILD.items():
            rows = db.execute("""
                SELECT h.player_id, h.new_tier, h.completed_at, m.nickname
                FROM test_history h
                LEFT JOIN minecraft_links m ON m.guild_id=h.guild_id AND m.user_id=h.player_id
                WHERE h.guild_id=?
                ORDER BY h.completed_at DESC
            """, (guild_id,)).fetchall()
            seen=set()
            for row in rows:
                pid=str(row["player_id"])
                if pid in seen: continue
                seen.add(pid)
                nickname=row["nickname"] or f"Discord_{pid[-5:]}"
                entry=players.setdefault(nickname, {"name":nickname,"region":"EU","tiers":{"Standart":None,"DiaStandart":None,"StPro":None,"StPlus":None,"Buri":None}})
                entry["tiers"][kit]=row["new_tier"]
    payload={"updatedAt":datetime.now(timezone.utc).isoformat(),"players":sorted(players.values(), key=lambda p:p["name"].lower())}
    api=f"https://api.github.com/repos/{GITHUB_REPO}/contents/{GITHUB_DATA_PATH}"
    headers={"Authorization":f"Bearer {GITHUB_TOKEN}","Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","User-Agent":"EndTiers-Discord-Bot"}
    def push():
        sha=None
        req=urllib.request.Request(api,headers=headers)
        try:
            with urllib.request.urlopen(req,timeout=20) as response: sha=json.loads(response.read().decode()).get("sha")
        except urllib.error.HTTPError as error:
            if error.code != 404: raise
        body={"message":"Update EndTiers rankings from Discord bot","content":base64.b64encode(json.dumps(payload,ensure_ascii=False,indent=2).encode()).decode(),"branch":"main"}
        if sha: body["sha"]=sha
        request=urllib.request.Request(api,data=json.dumps(body).encode(),headers={**headers,"Content-Type":"application/json"},method="PUT")
        with urllib.request.urlopen(request,timeout=30) as response: return response.status
    try:
        status=await asyncio.to_thread(push)
        print(f"[САЙТ] data.json обновлён на GitHub (HTTP {status}), игроков: {len(players)}",flush=True)
        return True
    except Exception as error:
        print(f"[САЙТ] Ошибка синхронизации GitHub: {error}",flush=True)
        return False


# ==============================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ==============================

def normalized(text):
    return text.casefold().strip()


def find_category(guild, name):
    for category in guild.categories:
        if normalized(category.name) == normalized(name):
            return category
    return None


def find_role(guild, name):
    for role in guild.roles:
        if normalized(role.name) == normalized(name):
            return role
    return None


def ticket_owner(channel):
    if not isinstance(channel, discord.TextChannel):
        return None

    match = re.search(
        r"endtiers_ticket:(normal|high|support|report|tester_application):(\d+)",
        channel.topic or "",
    )

    return int(match.group(2)) if match else None


def ticket_type(channel):
    if not isinstance(channel, discord.TextChannel):
        return None

    match = re.search(
        r"endtiers_ticket:(normal|high|support|report|tester_application):\d+",
        channel.topic or "",
    )

    return match.group(1) if match else None


SUPPORT_ROLES = [
    "Модератор",
    "Network Moderator🛜",
    "Главный Тиртестер",
    "Менеджер Тирлиста",
]


def staff_roles_for(guild, kind):
    if kind == "tester_application":
        names = ["Главный Тиртестер", "Менеджер Тирлиста"]
    elif kind in ("support", "report"):
        names = SUPPORT_ROLES
    else:
        names = NORMAL_ROLES if kind == "normal" else HIGH_ROLES
    return [find_role(guild, name) for name in names]


def is_ticket_staff(member, kind):
    if member.guild_permissions.administrator:
        return True

    roles = [
        role
        for role in staff_roles_for(member.guild, kind)
        if role is not None
    ]

    return any(role in member.roles for role in roles)


# ==============================
# КНОПКА ЗАКРЫТИЯ ТИКЕТА
# ==============================

class TicketCloseView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Закрыть тикет",
        emoji="🔒",
        style=discord.ButtonStyle.danger,
        custom_id="endtiers:close_ticket",
    )
    async def close_ticket(self, interaction, button):
        channel = interaction.channel
        guild = interaction.guild

        if not isinstance(channel, discord.TextChannel) or guild is None:
            await interaction.response.send_message(
                "Не удалось определить канал тикета.",
                ephemeral=True,
            )
            return

        owner_id = ticket_owner(channel)
        kind = ticket_type(channel)

        if owner_id is None or kind is None:
            await interaction.response.send_message(
                "Это не тикет EndTiers BOT.",
                ephemeral=True,
            )
            return

        member = interaction.user

        if not isinstance(member, discord.Member):
            await interaction.response.send_message(
                "Не удалось проверить твои права.",
                ephemeral=True,
            )
            return
        if not (any(r in member.roles for r in staff_roles_for(guild, kind) if r is not None) if kind == "tester_application" else is_ticket_staff(member, kind)):
            await interaction.response.send_message(
                "❌ Закрывать тикеты могут только тестеры с соответствующими ролями.",
                ephemeral=True,
            )
            return
        # Кулдаун нужен только для обычных и высоких тестов.
        if kind in ("normal", "high"):
            set_cooldown(guild.id, owner_id, kind)
            print(
                f"[КУЛДАУН] Для пользователя {owner_id}, тип {kind}: 7 дней.",
                flush=True,
            )

        await interaction.response.send_message(
            "🔒 Тикет будет удалён через 5 секунд.",
            ephemeral=True,
        )

        await create_ticket_transcript(channel, member)
        await send_log(guild, "Тикет закрывается", f"{channel.mention} · тип: `{kind}` · закрыл: {member.mention}")
        async with ticket_lock:
            active_tickets.discard((guild.id, owner_id, kind))
            active_tickets.discard((guild.id, owner_id))

        await asyncio.sleep(5)

        try:
            await channel.delete(reason="Тикет закрыт через EndTiers BOT")
            print(f"[ТИКЕТ] Удалён канал {channel.name}", flush=True)
        except discord.HTTPException as error:
            print(f"[ОШИБКА] Не удалось удалить тикет: {error}", flush=True)


# ==============================
# ПАНЕЛЬ И СОЗДАНИЕ ТИКЕТОВ
# ==============================

class TestPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def create_ticket(self, interaction, kind):
        guild = interaction.guild
        member = interaction.user

        if guild is None or not isinstance(member, discord.Member):
            await interaction.response.send_message(
                "Не удалось определить сервер или пользователя.",
                ephemeral=True,
            )
            return

        # Обычный и высокий тест доступны только после привязки Minecraft-ника через /link.
        if kind in ("normal", "high"):
            linked_nickname = get_linked_minecraft_nickname(guild.id, member.id)
            if not linked_nickname:
                await interaction.response.send_message(
                    "❌ Сначала привяжите свой Minecraft-ник с помощью **/link**, "
                    "чтобы создать тикет обычного или высокого теста.",
                    ephemeral=True,
                )
                return

        blocked, remaining_text = get_ticket_creation_block(guild.id, member.id, kind)
        if blocked:
            await interaction.response.send_message(f"⏳ Создание тикета ограничено ещё на **{remaining_text}**.", ephemeral=True)
            return

        # Высокий тест доступен только игрокам с тиром LT3/HT3/LT2/HT2/LT1/HT1.
        if kind == "high":
            current_tier = next(
                (code for code in HIGH_TEST_ALLOWED_TIERS
                 if (tier_role := find_role(guild, code)) is not None
                 and tier_role in member.roles),
                None,
            )
            if current_tier is None:
                await interaction.response.send_message(
                    "❌ Высокий тест доступен только игрокам с тиром "
                    "**LT3, HT3, LT2, HT2, LT1 или HT1**.",
                    ephemeral=True,
                )
                return

        category_name = (
            NORMAL_CATEGORY if kind == "normal" else HIGH_CATEGORY
        )
        category = find_category(guild, category_name)

        if category is None:
            await interaction.response.send_message(
                f"❌ Не найдена категория «{category_name}».",
                ephemeral=True,
            )
            return
        # Проверяем кулдаун для выбранного типа теста
        expires_at = get_cooldown(guild.id, member.id, kind)
        remaining = expires_at - int(time.time())

        if remaining > 0:
            test_name = "обычный тест" if kind == "normal" else "высокий тест"

            await interaction.response.send_message(
                f"⏳ Ты недавно проходил {test_name}.\n"
                f"Повторно пройти его можно через **{format_remaining(remaining)}**.",
                ephemeral=True,
            )
            return

        role_names = NORMAL_ROLES if kind == "normal" else HIGH_ROLES
        missing_roles = [
            name for name in role_names
            if find_role(guild, name) is None
        ]

        if missing_roles:
            await interaction.response.send_message(
                "❌ Не найдены роли:\n"
                + "\n".join(f"• {name}" for name in missing_roles),
                ephemeral=True,
            )
            return

        key = (guild.id, member.id, kind)

        async with ticket_lock:
            existing = next(
                (
                    channel
                    for channel in guild.text_channels
                    if ticket_owner(channel) == member.id and ticket_type(channel) == kind
                ),
                None,
            )

            if existing is not None:
                await interaction.response.send_message(
                    f"❌ У тебя уже есть тикет: {existing.mention}",
                    ephemeral=True,
                )
                return

            if key in active_tickets:
                await interaction.response.send_message(
                    "❌ Тикет уже создаётся. Подожди немного.",
                    ephemeral=True,
                )
                return

            active_tickets.add(key)

        channel = None

        try:
            bot_member = guild.me

            if bot_member is None:
                bot_member = guild.get_member(bot.user.id)

            if bot_member is None:
                raise RuntimeError("Не удалось определить бота на сервере.")

            overwrites = {
                guild.default_role: discord.PermissionOverwrite(
                    view_channel=False
                ),
                member: discord.PermissionOverwrite(
                    view_channel=True,
                    send_messages=True,
                    read_message_history=True,
                    attach_files=True,
                    embed_links=True,
                ),
                bot_member: discord.PermissionOverwrite(
                    view_channel=True,
                    send_messages=True,
                    read_message_history=True,
                    manage_channels=True,
                ),
            }

            for role in staff_roles_for(guild, kind):
                if role is not None:
                    overwrites[role] = discord.PermissionOverwrite(
                        view_channel=True,
                        send_messages=True,
                        read_message_history=True,
                        attach_files=True,
                        embed_links=True,
                    )

            safe_name = re.sub(
                r"[^a-zA-Z0-9-]",
                "-",
                member.name.lower(),
            ).strip("-")[:40] or "player"

            prefix = "test" if kind == "normal" else "ht3"

            channel = await guild.create_text_channel(
                name=f"{prefix}-{safe_name}",
                category=category,
                overwrites=overwrites,
                topic=f"endtiers_ticket:{kind}:{member.id}",
                reason=f"Тикет создан пользователем {member}",
            )

            title = (
                "✈️ Квалификационный тест"
                if kind == "normal"
                else "⬆️ Высокий тест"
            )

            embed = discord.Embed(
                title=title,
                description=(
                    f"Игрок: {member.mention}\n\n"
                    "Дождись тестера и следуй его инструкциям.\n"
                    "Не закрывай тикет до завершения тестирования."
                ),
                color=discord.Color.blurple(),
            )
            embed.set_footer(text="EndTiers BOT")

            await channel.send(
                content=member.mention,
                embed=embed,
                view=TicketCloseView(),
            )

            await send_log(guild, "Создан тикет", f"{channel.mention} · тип: `{kind}` · пользователь: {member.mention}")
            await interaction.response.send_message(
                f"✅ Тикет создан: {channel.mention}",
                ephemeral=True,
            )

            print(
                f"[ТИКЕТ] Создан {channel.name} для {member} ({kind})",
                flush=True,
            )

        except Exception as error:
            print(f"[ОШИБКА] Не удалось создать тикет: {error}", flush=True)
            traceback.print_exc()

            async with ticket_lock:
                active_tickets.discard(key)

            if channel is not None:
                try:
                    await channel.delete(
                        reason="Очистка после ошибки создания тикета"
                    )
                except discord.HTTPException as delete_error:
                    print(
                        f"[ОШИБКА] Не удалось удалить канал: {delete_error}",
                        flush=True,
                    )

            if not interaction.response.is_done():
                await interaction.response.send_message(
                    "❌ Не удалось создать тикет. Проверь CMD и права бота.",
                    ephemeral=True,
                )

    @discord.ui.button(
        label="Пройти тест",
        emoji="✈️",
        style=discord.ButtonStyle.primary,
        custom_id="endtiers:normal_test",
    )
    async def normal_test(self, interaction, button):
        await self.create_ticket(interaction, "normal")

    @discord.ui.button(
        label="Высокий тест",
        emoji="⬆️",
        style=discord.ButtonStyle.success,
        custom_id="endtiers:high_test",
    )
    async def high_test(self, interaction, button):
        await self.create_ticket(interaction, "high")


# ==============================
# ПАНЕЛЬ ПОДДЕРЖКИ И ЖАЛОБ
# ==============================

class SupportTicketModal(discord.ui.Modal, title="Поддержка"):
    problem = discord.ui.TextInput(
        label="Опишите проблему",
        style=discord.TextStyle.paragraph,
        placeholder="Подробно опишите ваш вопрос или проблему...",
        max_length=2000,
        required=True,
    )

    async def on_submit(self, interaction: discord.Interaction):
        await create_support_ticket(
            interaction,
            "support",
            {"Опишите проблему": self.problem.value},
        )


class ReportTicketModal(discord.ui.Modal, title="Жалоба"):
    nickname = discord.ui.TextInput(
        label="Ваш никнейм",
        placeholder="Ваш Minecraft-ник",
        max_length=16,
        required=True,
    )
    target = discord.ui.TextInput(
        label="На кого жалоба",
        placeholder="Никнейм или Discord-имя нарушителя",
        max_length=100,
        required=True,
    )
    situation = discord.ui.TextInput(
        label="Опишите ситуацию",
        style=discord.TextStyle.paragraph,
        placeholder="Что произошло? Укажите подробности...",
        max_length=2000,
        required=True,
    )
    evidence = discord.ui.TextInput(
        label="Доказательства (если есть)",
        style=discord.TextStyle.paragraph,
        placeholder="Ссылки на скриншоты, видео и другие доказательства",
        max_length=1000,
        required=False,
    )

    async def on_submit(self, interaction: discord.Interaction):
        await create_support_ticket(
            interaction,
            "report",
            {
                "Ваш никнейм": self.nickname.value,
                "На кого жалоба": self.target.value,
                "Опишите ситуацию": self.situation.value,
                "Доказательства": self.evidence.value or "Не предоставлены",
            },
        )


class SupportPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Поддержка",
        emoji="✋",
        style=discord.ButtonStyle.primary,
        custom_id="endtiers:support_open",
    )
    async def support_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(SupportTicketModal())

    @discord.ui.button(
        label="Жалоба",
        emoji="⚠️",
        style=discord.ButtonStyle.danger,
        custom_id="endtiers:report_open",
    )
    async def report_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(ReportTicketModal())


async def create_support_ticket(interaction, kind, answers):
    guild = interaction.guild
    member = interaction.user

    if guild is None or not isinstance(member, discord.Member):
        await interaction.response.send_message(
            "❌ Не удалось определить сервер или пользователя.", ephemeral=True
        )
        return

    category_name = "поддержка" if kind == "support" else "reports"
    category = find_category(guild, category_name)
    if category is None:
        await interaction.response.send_message(
            f"❌ Не найдена категория «{category_name}» на этом сервере.",
            ephemeral=True,
        )
        return

    missing_roles = [name for name in SUPPORT_ROLES if find_role(guild, name) is None]
    if missing_roles:
        await interaction.response.send_message(
            "❌ На сервере не найдены роли:\n" + "\n".join(f"• {name}" for name in missing_roles),
            ephemeral=True,
        )
        return

    key = (guild.id, member.id, kind)
    blocked, remaining_text = get_ticket_creation_block(guild.id, member.id, kind)
    if blocked:
        await interaction.response.send_message(f"⏳ Создание этого типа тикета ограничено ещё на **{remaining_text}**.", ephemeral=True)
        return
    async with ticket_lock:
        existing = next(
            (channel for channel in guild.text_channels if ticket_owner(channel) == member.id and ticket_type(channel) == kind),
            None,
        )
        if existing is not None:
            await interaction.response.send_message(
                f"❌ У тебя уже есть открытый тикет: {existing.mention}",
                ephemeral=True,
            )
            return
        if key in active_tickets:
            await interaction.response.send_message(
                "❌ Тикет уже создаётся. Подожди немного.", ephemeral=True
            )
            return
        active_tickets.add(key)

    channel = None
    try:
        bot_member = guild.me or (guild.get_member(bot.user.id) if bot.user else None)
        if bot_member is None:
            raise RuntimeError("Не удалось определить бота на сервере.")

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            member: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True,
                attach_files=True, embed_links=True,
            ),
            bot_member: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True,
                manage_channels=True,
            ),
        }
        for role in staff_roles_for(guild, kind):
            if role is not None:
                overwrites[role] = discord.PermissionOverwrite(
                    view_channel=True, send_messages=True, read_message_history=True,
                    attach_files=True, embed_links=True,
                )

        safe_name = re.sub(r"[^a-zA-Z0-9-]", "-", member.name.lower()).strip("-")[:35] or "player"
        prefix = "support" if kind == "support" else "report"
        channel = await guild.create_text_channel(
            name=f"{prefix}-{safe_name}",
            category=category,
            overwrites=overwrites,
            topic=f"endtiers_ticket:{kind}:{member.id}",
            reason=f"{kind} ticket created by {member}",
        )

        embed = discord.Embed(
            title="✋ Обращение в поддержку" if kind == "support" else "⚠️ Жалоба",
            color=discord.Color.blurple() if kind == "support" else discord.Color.red(),
        )
        embed.add_field(name="Пользователь Discord", value=member.mention, inline=False)
        for label, value in answers.items():
            embed.add_field(name=label, value=value[:1024] or "—", inline=False)
        embed.set_footer(text="EndTiers BOT")
        await channel.send(content=member.mention, embed=embed, view=TicketCloseView())
        await send_log(guild, "Создан тикет", f"{channel.mention} · тип: `{kind}` · пользователь: {member.mention}")
        await interaction.response.send_message(
            f"✅ Обращение создано: {channel.mention}", ephemeral=True
        )
        print(f"[ТИКЕТ] Создан {kind} канал {channel.name} для {member}", flush=True)

    except Exception as error:
        print(f"[ОШИБКА] Не удалось создать {kind} тикет: {error}", flush=True)
        traceback.print_exc()
        if channel is not None:
            try:
                await channel.delete(reason="Cleanup after ticket creation error")
            except discord.HTTPException:
                pass
        if not interaction.response.is_done():
            await interaction.response.send_message(
                "❌ Не удалось создать обращение. Проверь права бота и логи.",
                ephemeral=True,
            )
    finally:
        async with ticket_lock:
            active_tickets.discard(key)



# ==============================
# ЛОГИ, ТРАНСКРИПТЫ И АДМИН-КУЛДАУНЫ
# ==============================
TICKET_KIND_LABELS = {
    "normal": "Обычный тест", "high": "HT3+ тест", "support": "Поддержка",
    "report": "Жалоба", "tester_application": "Заявка на тестера",
}

def get_ticket_creation_block(guild_id, user_id, kind):
    with sqlite3.connect(DB_PATH) as db:
        row = db.execute("SELECT expires_at FROM ticket_creation_cooldowns WHERE guild_id=? AND user_id=? AND ticket_type=?", (guild_id, user_id, kind)).fetchone()
    if not row:
        return False, ""
    remaining = int(row[0]) - int(time.time())
    if remaining <= 0:
        return False, ""
    return True, format_remaining(remaining)

async def send_log(guild, title, description, color=None):
    if guild is None:
        return
    channel = discord.utils.get(guild.text_channels, name=LOGS_CHANNEL)
    if channel is None:
        print(f"[ЛОГИ] Не найден канал {LOGS_CHANNEL} на сервере {guild.id}", flush=True)
        return
    try:
        embed = discord.Embed(title=title, description=description[:4000], color=color or discord.Color.blurple(), timestamp=datetime.now(timezone.utc))
        await channel.send(embed=embed)
    except discord.HTTPException as exc:
        print(f"[ЛОГИ] Не удалось отправить запись: {exc}", flush=True)

async def create_ticket_transcript(channel, closed_by):
    guild = channel.guild
    destination = discord.utils.get(guild.text_channels, name=TRANSCRIPTS_CHANNEL)
    if destination is None:
        print(f"[ТРАНСКРИПТЫ] Не найден канал {TRANSCRIPTS_CHANNEL} на сервере {guild.id}", flush=True)
        return
    try:
        owner = ticket_owner(channel)
        kind = ticket_type(channel) or "unknown"
        lines = [f"Транскрипт: #{channel.name}", f"Тип: {TICKET_KIND_LABELS.get(kind, kind)}", f"Владелец ID: {owner}", f"Закрыл: {closed_by} ({closed_by.id})", "=" * 72, ""]
        async for msg in channel.history(limit=None, oldest_first=True):
            stamp = msg.created_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            lines.append(f"[{stamp}] {msg.author} ({msg.author.id}):")
            if msg.content:
                lines.append(msg.content)
            for attachment in msg.attachments:
                lines.append(f"[Вложение] {attachment.filename} | {attachment.url} | {attachment.size} bytes")
            for embed in msg.embeds:
                if embed.title: lines.append(f"[Embed title] {embed.title}")
                if embed.url: lines.append(f"[Embed URL] {embed.url}")
                if embed.description: lines.append(f"[Embed] {embed.description}")
            lines.append("")
        payload = "\n".join(lines).encode("utf-8", errors="replace")
        embed = discord.Embed(title="📑 Транскрипт тикета", description=f"Канал: **#{channel.name}**\nТип: **{TICKET_KIND_LABELS.get(kind, kind)}**\nВладелец: <@{owner}>\nЗакрыл: {closed_by.mention}\nРазмер: {len(payload)} байт", color=discord.Color.dark_teal(), timestamp=datetime.now(timezone.utc))
        # Split unusually large transcripts into upload-safe parts.
        chunks = [payload[i:i+7_000_000] for i in range(0, len(payload), 7_000_000)] or ["Пустой транскрипт".encode("utf-8")]
        for index, chunk in enumerate(chunks, 1):
            file = discord.File(io.BytesIO(chunk), filename=f"{channel.name}-transcript-{index}.txt")
            await destination.send(embed=embed if index == 1 else None, file=file)
    except Exception as exc:
        print(f"[ТРАНСКРИПТЫ] Ошибка для {channel.name}: {exc}", flush=True)

class TesterApplicationModal(discord.ui.Modal, title="Заявка на тестера"):
    nickname = discord.ui.TextInput(label="Ваш ник", max_length=100, required=True)
    age = discord.ui.TextInput(label="Сколько вам лет?", max_length=3, required=True)
    about = discord.ui.TextInput(label="Расскажите вкратце о себе", style=discord.TextStyle.paragraph, max_length=1000, required=True)
    experience = discord.ui.TextInput(label="Есть ли у вас опыт?", style=discord.TextStyle.paragraph, max_length=1000, required=True)
    reason = discord.ui.TextInput(label="Почему мы должны принять вашу заявку?", style=discord.TextStyle.paragraph, max_length=1000, required=True)

    async def on_submit(self, interaction: discord.Interaction):
        guild, member = interaction.guild, interaction.user
        if guild is None or not isinstance(member, discord.Member):
            await interaction.response.send_message("❌ Команда доступна только на сервере.", ephemeral=True); return
        eligible = {"LT3", "HT3", "LT2", "HT2", "LT1", "HT1"}
        if not any((role := find_role(guild, tier)) is not None and role in member.roles for tier in eligible):
            await interaction.response.send_message("❌ Подать заявку могут только игроки с тиром LT3 или выше.", ephemeral=True); return
        blocked, left = get_ticket_creation_block(guild.id, member.id, "tester_application")
        if blocked:
            await interaction.response.send_message(f"⏳ Создание заявки ограничено ещё на **{left}**.", ephemeral=True); return
        category = find_category(guild, APPLICATION_CATEGORY)
        if category is None:
            await interaction.response.send_message(f"❌ Не найдена категория «{APPLICATION_CATEGORY}».", ephemeral=True); return
        if any(ticket_owner(ch) == member.id and ticket_type(ch) == "tester_application" for ch in guild.text_channels):
            await interaction.response.send_message("❌ У тебя уже есть открытая заявка.", ephemeral=True); return
        key = (guild.id, member.id, "tester_application")
        async with ticket_lock:
            if key in active_tickets:
                await interaction.response.send_message("❌ Заявка уже создаётся. Подожди немного.", ephemeral=True); return
            active_tickets.add(key)
        channel = None
        try:
            bot_member = guild.me or guild.get_member(bot.user.id)
            overwrites = {
                guild.default_role: discord.PermissionOverwrite(view_channel=False),
                member: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True),
                bot_member: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_channels=True),
            }
            for role_name in ("Главный Тиртестер", "Менеджер Тирлиста"):
                role = find_role(guild, role_name)
                if role is None: raise RuntimeError(f"Не найдена роль {role_name}")
                overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True)
            safe = re.sub(r"[^a-zA-Z0-9-]", "-", member.name.lower()).strip("-")[:35] or "player"
            channel = await guild.create_text_channel(name=f"tester-app-{safe}", category=category, overwrites=overwrites, topic=f"endtiers_ticket:tester_application:{member.id}", reason=f"Заявка на тестера от {member}")
            embed = discord.Embed(title="👥 Заявка на тестера", color=discord.Color.blurple())
            embed.add_field(name="Ваш ник", value=self.nickname.value, inline=False)
            embed.add_field(name="Сколько вам лет?", value=self.age.value, inline=False)
            embed.add_field(name="Расскажите вкратце о себе", value=self.about.value, inline=False)
            embed.add_field(name="Есть ли у вас опыт?", value=self.experience.value, inline=False)
            embed.add_field(name="Почему мы должны принять вашу заявку?", value=self.reason.value, inline=False)
            await channel.send(content=member.mention, embed=embed, view=TicketCloseView())
            await interaction.response.send_message(f"✅ Заявка создана: {channel.mention}", ephemeral=True)
            await send_log(guild, "Подана заявка на тестера", f"{channel.mention} · автор: {member.mention}")
        except Exception as exc:
            print(f"[ЗАЯВКА] Ошибка создания: {exc}", flush=True)
            if channel:
                try: await channel.delete(reason="Ошибка создания заявки")
                except discord.HTTPException: pass
            if not interaction.response.is_done(): await interaction.response.send_message("❌ Не удалось создать заявку. Проверь права бота и настройки категории.", ephemeral=True)
        finally:
            async with ticket_lock: active_tickets.discard(key)

class TesterApplicationPanel(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label="Подать заявку", emoji="📝", style=discord.ButtonStyle.success, custom_id="endtiers:tester_application_open")
    async def apply(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(TesterApplicationModal())

@bot.tree.command(name="cd", description="Выдать ограничение на создание выбранного типа тикета")
@app_commands.guild_only()
@app_commands.choices(ticket_type=[app_commands.Choice(name=v, value=k) for k,v in TICKET_KIND_LABELS.items()])
async def cd(interaction: discord.Interaction, user: discord.Member, ticket_type: app_commands.Choice[str], duration: str):
    guild = interaction.guild
    if guild is None: await interaction.response.send_message("Только на сервере.", ephemeral=True); return
    manager = find_role(guild, "Менеджер Тирлиста")
    if not interaction.user.guild_permissions.administrator and (manager is None or manager not in interaction.user.roles):
        await interaction.response.send_message("❌ Команда доступна только Менеджеру Тирлиста и администраторам.", ephemeral=True); return
    parts = re.findall(r"(\d+)([smhd])", duration.lower().strip())
    if not parts or "".join(a+b for a,b in parts) != duration.lower().replace(" ", ""):
        await interaction.response.send_message("❌ Неверный формат. Пример: `30m`, `2h`, `7d`, `1d12h`.", ephemeral=True); return
    seconds = sum(int(n) * {"s":1,"m":60,"h":3600,"d":86400}[unit] for n,unit in parts)
    if seconds < 60 or seconds > 365*86400:
        await interaction.response.send_message("❌ Укажи срок от 1 минуты до 365 дней.", ephemeral=True); return
    expires = int(time.time()) + seconds
    kind = ticket_type.value
    with sqlite3.connect(DB_PATH) as db:
        db.execute("INSERT INTO ticket_creation_cooldowns(guild_id,user_id,ticket_type,expires_at,issued_by) VALUES(?,?,?,?,?) ON CONFLICT(guild_id,user_id,ticket_type) DO UPDATE SET expires_at=excluded.expires_at, issued_by=excluded.issued_by", (guild.id,user.id,kind,expires,interaction.user.id))
    await interaction.response.send_message(f"✅ Для {user.mention} установлен запрет на создание «{TICKET_KIND_LABELS[kind]}» на **{format_remaining(seconds)}**.", ephemeral=True)
    await send_log(guild, "Выдан CD на создание тикета", f"Кому: {user.mention}\nТип: {TICKET_KIND_LABELS[kind]}\nСрок: {format_remaining(seconds)}\nВыдал: {interaction.user.mention}")


# ==============================
# СОБЫТИЯ БОТА
# ==============================

@bot.event
async def on_ready():
    if not getattr(bot, "views_registered", False):
        bot.add_view(TestPanel())
        bot.add_view(TicketCloseView())
        bot.add_view(SupportPanel())
        bot.add_view(TesterApplicationPanel())
        bot.views_registered = True

    if not getattr(bot, "slash_commands_synced", False):
        all_synced = True
        # Синхронизируем slash-команды на каждом сервере, где находится бот.
        # Настройки ролей, категорий и каналов берутся отдельно из каждого guild.
        for server in bot.guilds:
            try:
                guild_ref = discord.Object(id=server.id)
                bot.tree.copy_global_to(guild=guild_ref)
                synced = await bot.tree.sync(guild=guild_ref)

                print(
                    f"[КОМАНДЫ] Сервер {server.name} ({server.id}): {len(synced)} команд",
                    flush=True,
                )

                for command in synced:
                    if command.name == "highresult":
                        print(
                            f"[HIGHRESULT] Название: {command.name}, "
                            f"параметры: {[option.name for option in command.options]}",
                            flush=True,
                        )

            except Exception as error:
                all_synced = False
                print(
                    f"[ОШИБКА] Не удалось синхронизировать команды на "
                    f"{server.name} ({server.id}): {error}",
                    flush=True,
                )

        if all_synced:
            bot.slash_commands_synced = True

    print(f"[4/4] Бот {bot.user} успешно подключился к Discord!", flush=True)
    print(f"ID бота: {bot.user.id}", flush=True)


@bot.event
async def on_interaction(interaction: discord.Interaction):
    try:
        if interaction.guild and interaction.command and interaction.command.name in {"result", "highresult", "close", "force-close", "promote", "demote", "add", "remove", "removecooldown", "cd"}:
            await send_log(interaction.guild, "Использована административная команда", f"Команда: `/{interaction.command.name}` · пользователь: {interaction.user.mention} · канал: {getattr(interaction.channel, 'mention', 'неизвестно')}")
    except Exception as exc:
        print(f"[ЛОГИ] Ошибка регистрации команды: {exc}", flush=True)


@bot.event
async def on_member_update(before: discord.Member, after: discord.Member):
    if before.guild is None:
        return
    before_ids = {r.id for r in before.roles}
    after_ids = {r.id for r in after.roles}
    added = [r.name for r in after.roles if r.id not in before_ids]
    removed = [r.name for r in before.roles if r.id not in after_ids]
    if added or removed:
        await send_log(after.guild, "Изменились роли участника", f"Участник: {after.mention}\nВыданы: `{', '.join(added) or 'нет'}`\nСняты: `{', '.join(removed) or 'нет'}`")

@bot.event
async def on_connect():
    print("[3/4] Установлено соединение с Discord.", flush=True)


@bot.event
async def on_error(event, *args, **kwargs):
    print(f"[ОШИБКА] Ошибка события: {event}", flush=True)
    traceback.print_exc()


# ==============================
# КОМАНДА !panel
# ==============================

@bot.command(name="panel")
@commands.has_permissions(administrator=True)
async def panel(ctx):
    if not ctx.channel.name.endswith(PANEL_CHANNEL):
        await ctx.send(
            "❌ Используй команду в канале 🎯┃пройти-тест."
        )
        return

    embed = discord.Embed(
        title="EndTiers | Тестирование",
        description=(
            "Добро пожаловать в систему тестирования EndTiers!\n\n"
            "✈️ **Пройти тест**\n"
            "Создай тикет для получения первого тира или его повышения если ваш тир ниже LT3.\n\n"
            "⬆️ **Высокий тест**\n"
            "Создай тикет для тестирования на высокий тир если ваш тир LT3+.\n\n"
            "⏳ **КД на тест — 7 дней**\n"
            "После закрытия тикета необходимо подождать 7 дней "
            "перед повторным тестированием того же типа.\n\n"
            "Нажми нужную кнопку ниже, чтобы пройти тест."
        ),
        color=discord.Color.blurple(),
    )

    embed.set_footer(text="EndTiers BOT • Система тестирования")

    await ctx.send(embed=embed, view=TestPanel())
    print("[ПАНЕЛЬ] Панель тестирования отправлена.", flush=True)


@bot.command(name="testerpanel")
@commands.has_permissions(administrator=True)
async def testerpanel(ctx):
    embed = discord.Embed(title="Заявка на тестера", description="подать ниже ⬇️", color=discord.Color.blurple())
    embed.set_footer(text="EndTiers BOT")
    await ctx.send(embed=embed, view=TesterApplicationPanel())
    await send_log(ctx.guild, "Создана панель заявок на тестера", f"Канал: {ctx.channel.mention} · автор: {ctx.author.mention}")

@testerpanel.error
async def testerpanel_error(ctx, error):
    if isinstance(error, commands.MissingPermissions): await ctx.send("❌ Команда доступна только администраторам.")
    else:
        print(f"[ОШИБКА] Команда !testerpanel: {error}", flush=True)
        await ctx.send("❌ Не удалось создать панель заявок.")


@bot.command(name="supportpanel")
@commands.has_permissions(administrator=True)
async def supportpanel(ctx):
    if not ctx.channel.name.endswith("поддержка"):
        await ctx.send("❌ Используй команду в канале ✋┃поддержка.")
        return

    embed = discord.Embed(
        title="Тех. поддержка",
        description=(
            "Выберите нужную категорию.\n\n"
            "✋ **Поддержка** — задать вопрос по тирлисту и апелляции.\n\n"
            "⚠️ **Жалобы** — пожаловаться на персонал или игрока."
        ),
        color=discord.Color.blurple(),
    )
    embed.set_footer(text="EndTiers BOT")
    await ctx.send(embed=embed, view=SupportPanel())
    print(f"[ПАНЕЛЬ] Панель поддержки отправлена на сервере {ctx.guild.id}.", flush=True)


@supportpanel.error
async def supportpanel_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("❌ Команда доступна только администраторам.")
    else:
        print(f"[ОШИБКА] Команда !supportpanel: {error}", flush=True)
        traceback.print_exc()
        await ctx.send("❌ Не удалось создать панель поддержки. Проверь логи.")


@panel.error
async def panel_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("❌ Команда доступна только администраторам.")
    else:
        print(f"[ОШИБКА] Команда !panel: {error}", flush=True)
        traceback.print_exc()
        await ctx.send("❌ Не удалось создать панель. Проверь CMD.")


@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CommandNotFound):
        return

    print(f"[ОШИБКА] Команда: {error}", flush=True)

# ==============================
# ЗАВЕРШЕНИЕ ТЕСТА /close
# ==============================

@bot.tree.command(
    name="close",
    description="Завершить тест и опубликовать результат",
)
@app_commands.choices(
    tier=[
        app_commands.Choice(name="LT5", value="LT5"),
        app_commands.Choice(name="HT5", value="HT5"),
        app_commands.Choice(name="LT4", value="LT4"),
        app_commands.Choice(name="HT4", value="HT4"),
        app_commands.Choice(name="LT3", value="LT3"),
    ]
)
async def close(
    interaction: discord.Interaction,
    tier: app_commands.Choice[str],
    tester_score: app_commands.Range[int, 0, 100] = 0,
    player_score: app_commands.Range[int, 0, 100] = 0,
):
    guild = interaction.guild
    channel = interaction.channel
    print("[DEBUG /close] Команда вызвана.", flush=True)

    if guild is None or not isinstance(channel, discord.TextChannel):
        await interaction.response.send_message(
            "❌ Команда доступна только в тикете на сервере.",
            ephemeral=True,
        )
        return

    # Разрешаем команду только в обычном тесте
    if ticket_type(channel) != "normal":
        await interaction.response.send_message(
            "❌ /close можно использовать только в обычном тесте, не в HT3+.",
            ephemeral=True,
        )
        return

    if not isinstance(interaction.user, discord.Member):
        await interaction.response.send_message(
            "❌ Не удалось определить тестера.",
            ephemeral=True,
        )
        return

    if not is_ticket_staff(interaction.user, "normal"):
        await interaction.response.send_message(
            "❌ У тебя нет прав для завершения этого теста.",
            ephemeral=True,
        )
        return

    player_id = ticket_owner(channel)

    if player_id is None:
        await interaction.response.send_message(
            "❌ Не удалось определить владельца тикета.",
            ephemeral=True,
        )
        return

    player = guild.get_member(player_id)

    if player is None:
        await interaction.response.send_message(
            "❌ Игрок не найден на сервере.",
            ephemeral=True,
        )
        return

    new_tier = tier.value

    # Проверяем, привязан ли Minecraft-ник
    with sqlite3.connect(DB_PATH) as db:
        row = db.execute("""
            SELECT nickname
            FROM minecraft_links
            WHERE guild_id = ? AND user_id = ?
        """, (guild.id, player.id)).fetchone()

    if row is None:
        await interaction.response.send_message(
            f"❌ {player.mention}, сначала используй `/link` "
            "и укажи свой Minecraft-ник.",
            ephemeral=True,
        )
        return

    nickname = row[0]

    # Ищем предыдущий тир игрока
    old_tier_codes = [
        code for code in TIER_RANKS
        if (role := find_role(guild, code)) is not None
        and role in player.roles
    ]

    previous_tier = (
        min(old_tier_codes, key=lambda code: TIER_RANKS[code])
        if old_tier_codes
        else None
    )

    # Определяем результат
    if previous_tier is None:
        phrase = "🎉 **Первый тир получен!**"
    elif TIER_RANKS[new_tier] < TIER_RANKS[previous_tier]:
        phrase = "🎉 **Поздравляем с повышением!**"
    elif TIER_RANKS[new_tier] > TIER_RANKS[previous_tier]:
        phrase = "📉 **Был понижен, сочувствуем.**"
    else:
        phrase = "✅ **Тир подтверждён!**"
    if previous_tier is None:
        phrase = "🎉 **Первый тир получен!**"
    elif TIER_RANKS[new_tier] < TIER_RANKS[previous_tier]:
        phrase = "🎉 **Поздравляем с повышением!**"
    elif TIER_RANKS[new_tier] > TIER_RANKS[previous_tier]:
        phrase = "📉 **Был понижен, сочувствуем.**"
    else:
        phrase = "✅ **Тир подтверждён!**"

    # Находим роль нового тира
    new_role = find_role(guild, new_tier)

    if new_role is None:
        await interaction.response.send_message(
            f"❌ На сервере нет роли `{new_tier}`.",
            ephemeral=True,
        )
        return

    # Находим канал результатов
    results_channel = discord.utils.get(
        guild.text_channels,
        name=RESULTS_CHANNEL,
    )

    if results_channel is None:
        await interaction.response.send_message(
            f"❌ Не найден канал `{RESULTS_CHANNEL}`.",
            ephemeral=True,
        )
        return

    bot_member = guild.me

    if bot_member is None or not bot_member.guild_permissions.manage_roles:
        await interaction.response.send_message(
            "❌ У бота нет разрешения Manage Roles.",
            ephemeral=True,
        )
        return

    if new_role >= bot_member.top_role:
        await interaction.response.send_message(
            "❌ Перемести высшую роль бота выше роли нового тира.",
            ephemeral=True,
        )
        return

    # Собираем старые тиры игрока
    old_roles = [
        role for role in player.roles
        if role.name in TIER_RANKS
    ]

    if any(role >= bot_member.top_role for role in old_roles):
        await interaction.response.send_message(
            "❌ Бот не может управлять одной из старых ролей игрока. "
            "Проверь порядок ролей.",
            ephemeral=True,
        )
        return

    # Проверяем возможность публикации до выдачи нового тира
    permissions = results_channel.permissions_for(bot_member)

    if not (
        permissions.view_channel
        and permissions.send_messages
        and permissions.embed_links
    ):
        await interaction.response.send_message(
            "❌ Боту нужны права View Channel, Send Messages и Embed Links "
            "в канале результатов.",
            ephemeral=True,
        )
        return

    await interaction.response.defer(ephemeral=True)
    print("[DEBUG /close] Discord подтвердил команду.", flush=True)

    # Меняем тир
    try:
        if old_roles:
            await player.remove_roles(
                *old_roles,
                reason=f"Завершение теста EndTiers: {new_tier}",
            )

        await player.add_roles(
            new_role,
            reason=f"Завершение теста EndTiers: {new_tier}",
        )
        print("[DEBUG /close] Роль выдана.", flush=True)

    except discord.HTTPException:
        await interaction.followup.send(
            "❌ Не удалось изменить роли. Проверь права бота и порядок ролей.",
            ephemeral=True,
        )
        return

    print("[DEBUG /close] Начинаем обработку после выдачи роли.", flush=True)

    try:
        now = datetime.now(ZoneInfo("Europe/Berlin"))
        print("[DEBUG /close] Дата получена.", flush=True)
    except Exception as error:
        print(f"[ОШИБКА /close] Дата: {error!r}", flush=True)
        traceback.print_exc()
        await interaction.followup.send(
            "❌ Ошибка при получении даты. Проверь CMD.",
            ephemeral=True,
        )
        return

    previous_text = (
        TIER_NAMES[previous_tier]
        if previous_tier
        else "Не установлен"
    )

    print("[DEBUG /close] Создаём Embed.", flush=True)
    embed = discord.Embed(
        title="🏆 Результат тестирования EndTiers",
        description=(
            f"{phrase}\n\n"
            f"👤 **Игрок:** {player.mention} (`{nickname}`)\n"
            f"📉 **Предыдущий тир:** {previous_text}\n"
            f"🎯 **Тир:** {TIER_NAMES[new_tier]}\n"
            f"🛡️ **Тестер:** {interaction.user.mention}\n"
            f"⚔️ **Счёт (Тестер : Игрок):** {tester_score}-{player_score}\n"
            f"📅 **Дата:** {now.strftime('%d.%m.%Y')}\n\n"
            "✅ Тест завершён!"
        ),
        color=discord.Color.gold(),
    )
    skin_url = f"https://mc-heads.net/avatar/{nickname}/128"
    embed.set_thumbnail(url=skin_url)
    print("[DEBUG /close] Embed создан.", flush=True)

    try:
        print("[DEBUG /close] Отправляем результат в канал.", flush=True)
        await results_channel.send(embed=embed)
        print("[DEBUG /close] Результат отправлен.", flush=True)

    except discord.HTTPException as error:
        print(
            f"[ОШИБКА] Не удалось опубликовать результат: "
            f"{type(error).__name__}: {error}",
            flush=True,
        )
        traceback.print_exc()

        await interaction.followup.send(
            "⚠️ Роль изменена, но результат не опубликован. "
            "Проверь CMD для подробностей.",
            ephemeral=True,
        )
        return

    # Сохраняем историю завершённого теста
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            INSERT INTO test_history (
                guild_id,
                player_id,
                tester_id,
                previous_tier,
                new_tier,
                completed_at,
                test_type
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            guild.id,
            player.id,
            interaction.user.id,
            previous_tier,
            new_tier,
            now.isoformat(),
            "normal",
        ))

    await publish_site_data()

    # Кулдаун на 7 дней для обычного теста
    set_cooldown(guild.id, player.id, "normal")
    await send_log(guild, "Результат обычного теста", f"Игрок: {player.mention} · тир: `{new_tier}` · предыдущий: `{previous_tier or 'нет'}` · тестер: {interaction.user.mention} · счёт: {tester_score}-{player_score}")

    await interaction.followup.send(
        f"✅ Тест завершён! Игроку {player.mention} выдан тир "
        f"`{new_tier}`. Результат опубликован.",
        ephemeral=True,
    )

    # Сохраняем транскрипт до удаления тикета.
    if isinstance(channel, discord.TextChannel) and ticket_type(channel) == "normal":
        await create_ticket_transcript(channel, interaction.user)
        await send_log(guild, "Тикет обычного теста закрывается", f"{channel.name} · игрок: {player.mention}")
    async with ticket_lock:
        active_tickets.discard((guild.id, player.id, "normal"))
        active_tickets.discard((guild.id, player.id))

    await asyncio.sleep(5)

    try:
        await channel.delete(reason="Тест EndTiers завершён")
    except discord.HTTPException as error:
        print(f"[ОШИБКА] Не удалось удалить тикет: {error}", flush=True)
# ==============================
# РЕЗУЛЬТАТ ВЫСОКОГО ТЕСТА /highresult
# ==============================

@bot.tree.command(name="highresult", description="Опубликовать результат высокого теста")
@app_commands.guild_only()
@app_commands.choices(tier=[
    app_commands.Choice(name="LT3", value="LT3"),
    app_commands.Choice(name="HT3", value="HT3"),
    app_commands.Choice(name="LT2", value="LT2"),
    app_commands.Choice(name="HT2", value="HT2"),
    app_commands.Choice(name="LT1", value="LT1"),
    app_commands.Choice(name="HT1", value="HT1"),
])
@app_commands.describe(player="Игрок, которому выдать тир", tier="Тир по итогам высокого теста")
async def highresult(
    interaction: discord.Interaction,
    player: discord.Member,
    tier: app_commands.Choice[str],
):
    guild, channel = interaction.guild, interaction.channel
    if guild is None:
        await interaction.response.send_message("❌ Команда доступна только на сервере.", ephemeral=True)
        return
    if not isinstance(interaction.user, discord.Member) or not is_ticket_staff(interaction.user, "high"):
        await interaction.response.send_message(
            "❌ Команда доступна только ролям: Старший Тиртестер, Модератор, Network Moderator🛜, Главный Тиртестер, Менеджер Тирлиста.",
            ephemeral=True,
        )
        return

    with sqlite3.connect(DB_PATH) as db:
        row = db.execute("SELECT nickname FROM minecraft_links WHERE guild_id = ? AND user_id = ?", (guild.id, player.id)).fetchone()
    if row is None:
        await interaction.response.send_message(f"❌ {player.mention}, сначала привяжи Minecraft-ник через `/link`.", ephemeral=True)
        return
    nickname = row[0]
    new_tier = tier.value
    new_role = find_role(guild, new_tier)
    if new_role is None:
        await interaction.response.send_message(f"❌ На сервере нет роли `{new_tier}`.", ephemeral=True)
        return
    results_channel = discord.utils.get(guild.text_channels, name=RESULTS_CHANNEL)
    bot_member = guild.me
    if results_channel is None:
        await interaction.response.send_message(f"❌ Не найден канал `{RESULTS_CHANNEL}`.", ephemeral=True)
        return
    if bot_member is None or not bot_member.guild_permissions.manage_roles or new_role >= bot_member.top_role:
        await interaction.response.send_message("❌ Проверь право Manage Roles и подними роль бота выше ролей тиров.", ephemeral=True)
        return

    old_tier_codes = [code for code in TIER_RANKS if (role := find_role(guild, code)) is not None and role in player.roles]
    previous_tier = min(old_tier_codes, key=lambda code: TIER_RANKS[code]) if old_tier_codes else None
    if previous_tier is None:
        phrase = "🎉 **Первый тир получен!**"
    elif TIER_RANKS[new_tier] < TIER_RANKS[previous_tier]:
        phrase = "🎉 **Поздравляем с повышением!**"
    elif TIER_RANKS[new_tier] > TIER_RANKS[previous_tier]:
        phrase = "📉 **Тир изменён в меньшую сторону.**"
    else:
        phrase = "✅ **Тир подтверждён!**"

    await interaction.response.defer(ephemeral=True, thinking=True)
    old_roles = [role for role in player.roles if role.name in TIER_RANKS]
    try:
        if old_roles:
            await player.remove_roles(*old_roles, reason=f"Высокий тест EndTiers: {new_tier}")
        await player.add_roles(new_role, reason=f"Высокий тест EndTiers: {new_tier}")
    except discord.HTTPException as error:
        print(f"[ОШИБКА /highresult] Не удалось изменить роли: {error}", flush=True)
        await interaction.followup.send("❌ Не удалось изменить роли. Проверь права бота и порядок ролей.", ephemeral=True)
        return

    now = datetime.now(ZoneInfo("Europe/Berlin"))
    embed = discord.Embed(
        title="🏆 Результат высокого теста EndTiers",
        description=(f"{phrase}\n\n👤 **Игрок:** {player.mention} (`{nickname}`)\n"
                     f"📉 **Предыдущий тир:** {previous_tier or 'Не установлен'}\n"
                     f"🎯 **Тир:** {TIER_NAMES[new_tier]}\n"
                     f"🛡️ **Тестер:** {interaction.user.mention}\n"
                     f"📅 **Дата:** {now.strftime('%d.%m.%Y')}\n\n"
                     "Тикет останется открытым. После проверки используй `/force-close`."),
        color=discord.Color.gold(),
    )
    embed.set_thumbnail(url=f"https://mc-heads.net/avatar/{nickname}/128")
    try:
        await results_channel.send(embed=embed)
        with sqlite3.connect(DB_PATH) as db:
            db.execute("INSERT INTO test_history (guild_id, player_id, tester_id, previous_tier, new_tier, completed_at, test_type) VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (guild.id, player.id, interaction.user.id, previous_tier, new_tier, now.isoformat(), "high"))
        await publish_site_data()
    except (discord.HTTPException, sqlite3.Error) as error:
        print(f"[ОШИБКА /highresult] {error}", flush=True)
        await interaction.followup.send("⚠️ Тир выдан, но не удалось опубликовать или сохранить результат. Проверь CMD.", ephemeral=True)
        return

    await send_log(guild, "Результат высокого теста", f"Игрок: {player.mention} · тир: `{new_tier}` · предыдущий: `{previous_tier or 'нет'}` · тестер: {interaction.user.mention}")

    # Если команда вызвана внутри тикета высокого теста, помечаем его для /force-close.
    if isinstance(channel, discord.TextChannel) and ticket_type(channel) == "high" and ticket_owner(channel) == player.id:
        await channel.edit(topic=f"endtiers_ticket:high:{player.id}:result_done")
        tail = " Тикет оставлен открытым — после проверки используй `/force-close`."
    else:
        tail = " Команду можно было вызвать из любого канала; тикет не изменялся."
    await interaction.followup.send(
        f"✅ Результат высокого теста опубликован. Игроку {player.mention} выдан тир `{new_tier}`.{tail}",
        ephemeral=True,
    )

@bot.tree.command(name="promote", description="Повысить участника")
@app_commands.guild_only()
@app_commands.describe(
    player="Участник, которого нужно повысить",
    role="Роль, которую нужно выдать"
)
async def promote(
    interaction: discord.Interaction,
    player: discord.Member,
    role: discord.Role
):
    guild = interaction.guild
    user_roles = {r.name for r in interaction.user.roles}

    # Проверка прав вызывающего
    is_admin = (
        interaction.user.guild_permissions.administrator
        or "Administrator" in user_roles
    )

    if is_admin:
        allowed_roles = [
            "Тиртестер",
            "Старший Тиртестер",
            "Модератор",
            "Network Moderator🛜",
            "Главный Тиртестер",
            "Менеджер Тирлиста"
        ]

    elif "Менеджер Тирлиста" in user_roles:
        allowed_roles = [
            "Тиртестер",
            "Старший Тиртестер",
            "Модератор",
            "Network Moderator🛜",
            "Главный Тиртестер"
        ]

    elif "Главный Тиртестер" in user_roles:
        allowed_roles = ["Тиртестер"]

    else:
        await interaction.response.send_message(
            "❌ У тебя нет прав для использования этой команды.",
            ephemeral=True
        )
        return

    # Проверка разрешённой роли
    if role.name not in allowed_roles:
        await interaction.response.send_message(
            "❌ Ты не можешь выдавать эту роль.",
            ephemeral=True
        )
        return

    if role not in guild.roles:
        await interaction.response.send_message(
            "❌ Эта роль не найдена на сервере.",
            ephemeral=True
        )
        return

    if role in player.roles:
        await interaction.response.send_message(
            f"❌ У {player.mention} уже есть эта роль.",
            ephemeral=True
        )
        return

    # Проверка прав бота и иерархии ролей
    bot_member = guild.get_member(bot.user.id)

    if bot_member is None:
        await interaction.response.send_message(
            "❌ Не удалось определить бота на сервере.",
            ephemeral=True
        )
        return

    if not bot_member.guild_permissions.manage_roles:
        await interaction.response.send_message(
            "❌ Боту не хватает права Manage Roles.",
            ephemeral=True
        )
        return

    if role >= bot_member.top_role:
        await interaction.response.send_message(
            "❌ Роль бота должна находиться выше выдаваемой роли.",
            ephemeral=True
        )
        return

    # Выдача роли
    try:
        await player.add_roles(
            role,
            reason=f"Повышение через /promote пользователем {interaction.user}"
        )

    except discord.Forbidden:
        await interaction.response.send_message(
            "❌ Боту не хватает прав для выдачи этой роли.",
            ephemeral=True
        )
        return

    except discord.HTTPException:
        await interaction.response.send_message(
            "❌ Не удалось выдать роль. Попробуй ещё раз.",
            ephemeral=True
        )
        return

    # Поиск канала стафф-мувмент
    channel = discord.utils.get(
        guild.text_channels,
        name="📬┃стафф-мувмент"
    )

    # Сообщение о повышении
    if channel:
        embed = discord.Embed(
            title=f"{player.display_name} повышен!",
            description=(
                f"Никнейм {player.display_name}\n\n"
                f"Повышен до \n"
                f"{role.mention}\n\n"
                f"ID {player.id}"
            ),
            color=discord.Color.green()
        )

        # Голова Minecraft-скина
        embed.set_thumbnail(
            url=f"https://mc-heads.net/avatar/{player.display_name}/100"
        )

        try:
            await channel.send(
                content=player.mention,
                embed=embed
            )
        except discord.HTTPException as error:
            print(
                f"[ОШИБКА /promote] Не удалось отправить сообщение: {error}",
                flush=True
            )

    # Ответ на команду
    await interaction.response.send_message(
        f"✅ {player.mention} получил роль {role.mention}!"
    )


# ==============================
# DEMOTE — РАЗЖАЛОВАНИЕ
# ==============================

@bot.tree.command(name="demote", description="Разжаловать участника")
@app_commands.guild_only()
@app_commands.describe(
    player="Участник, которого нужно разжаловать",
    reason="Причина разжалования"
)
async def demote(
    interaction: discord.Interaction,
    player: discord.Member,
    reason: str
):
    guild = interaction.guild
    user_roles = {role.name for role in interaction.user.roles}

    is_admin = (
        interaction.user.guild_permissions.administrator
        or "Administrator" in user_roles
    )

    staff_role_names = [
        "Тиртестер",
        "Старший Тиртестер",
        "Модератор",
        "Network Moderator🛜",
        "Главный Тиртестер",
        "Менеджер Тирлиста"
    ]

    if is_admin:
        allowed_roles = staff_role_names

    elif "Менеджер Тирлиста" in user_roles:
        allowed_roles = [
            "Тиртестер",
            "Старший Тиртестер",
            "Модератор",
            "Network Moderator🛜",
            "Главный Тиртестер"
        ]

    elif "Главный Тиртестер" in user_roles:
        allowed_roles = ["Тиртестер"]

    else:
        await interaction.response.send_message(
            "❌ У тебя нет прав для использования этой команды.",
            ephemeral=True
        )
        return

    # Получаем стафф-роли участника
    staff_roles = [
        role for role in player.roles
        if role.name in staff_role_names
    ]

    if not staff_roles:
        await interaction.response.send_message(
            "❌ У участника нет стафф-ролей.",
            ephemeral=True
        )
        return

    # Проверяем, имеет ли вызывающий право снять каждую роль
    forbidden_roles = [
        role for role in staff_roles
        if role.name not in allowed_roles
    ]

    if forbidden_roles:
        await interaction.response.send_message(
            "❌ У тебя нет прав разжаловать этого участника.",
            ephemeral=True
        )
        return

    # Находим Member
    member_role = discord.utils.get(guild.roles, name="𝙢𝙚𝙢𝙗𝙚𝙧")

    if member_role is None:
        await interaction.response.send_message(
            "❌ Роль Member не найдена.",
            ephemeral=True
        )
        return

    # Проверяем права бота
    bot_member = guild.get_member(bot.user.id)

    if (
        bot_member is None
        or not bot_member.guild_permissions.manage_roles
    ):
        await interaction.response.send_message(
            "❌ У бота нет права Manage Roles.",
            ephemeral=True
        )
        return

    if player.top_role >= bot_member.top_role:
        await interaction.response.send_message(
            "❌ Роль бота должна находиться выше ролей участника.",
            ephemeral=True
        )
        return

    if member_role >= bot_member.top_role:
        await interaction.response.send_message(
            "❌ Роль Member должна находиться ниже роли бота.",
            ephemeral=True
        )
        return

    # Получаем Minecraft-ник из базы данных
    nickname = player.display_name

    try:
        with sqlite3.connect(DB_PATH) as db:
            row = db.execute(
                """
                SELECT nickname
                FROM minecraft_links
                WHERE guild_id = ? AND user_id = ?
                """,
                (guild.id, player.id)
            ).fetchone()

        if row and row[0]:
            nickname = row[0]

    except sqlite3.Error as error:
        print(f"[DEMOTE DB ERROR] {error}", flush=True)

    # Снимаем стафф-роли и выдаём Member
    new_roles = [
        role for role in player.roles
        if role not in staff_roles and role != member_role
    ]

    new_roles.append(member_role)

    try:
        await player.edit(
            roles=new_roles,
            reason=f"Разжалование: {reason} | Автор: {interaction.user}"
        )

    except discord.Forbidden:
        await interaction.response.send_message(
            "❌ Боту не хватает прав для изменения ролей.",
            ephemeral=True
        )
        return

    except discord.HTTPException as error:
        await interaction.response.send_message(
            "❌ Не удалось разжаловать участника.",
            ephemeral=True
        )
        print(f"[DEMOTE ERROR] {error}", flush=True)
        return

    # Отправляем сообщение в staff-movement
    channel = discord.utils.get(
        guild.text_channels,
        name="📬┃стафф-мувмент"
    )

    if channel:
        embed = discord.Embed(
            title=f"{nickname} разжалован!",
            description=(
                f"Никнейм **{nickname}**\n\n"
                f"Разжалован до {member_role.mention}\n\n"
                f"Причина: {reason}\n\n"
                f"ID {player.id}"
            ),
            color=discord.Color.red()
        )

        embed.set_thumbnail(
            url=f"https://mc-heads.net/avatar/{nickname}/100"
        )

        try:
            await channel.send(
                content=player.mention,
                embed=embed
            )
        except discord.HTTPException as error:
            print(f"[DEMOTE LOG ERROR] {error}", flush=True)

    await interaction.response.send_message(
        f"✅ {player.mention} успешно разжалован до {member_role.mention}!"
    )

# ==============================
# ОБЫЧНЫЙ РЕЗУЛЬТАТ /result (доступен из любого канала)
# ==============================

@bot.tree.command(name="result", description="Опубликовать обычный результат тестирования")
@app_commands.guild_only()
@app_commands.choices(tier=[
    app_commands.Choice(name="LT5", value="LT5"),
    app_commands.Choice(name="HT5", value="HT5"),
    app_commands.Choice(name="LT4", value="LT4"),
    app_commands.Choice(name="HT4", value="HT4"),
    app_commands.Choice(name="LT3", value="LT3"),
])
@app_commands.describe(player="Игрок, которому выдать тир", tier="Тир по итогам теста")
async def result_command(
    interaction: discord.Interaction,
    player: discord.Member,
    tier: app_commands.Choice[str],
):
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message("❌ Команда доступна только на сервере.", ephemeral=True)
        return
    # Проверка прав для /result
    allowed_result_roles = {
        "Старший Тиртестер",
        "Модератор",
        "Network Moderator🛜",
        "Главный Тиртестер",
        "Менеджер Тирлиста",
    }

    if not isinstance(interaction.user, discord.Member) or (
        not interaction.user.guild_permissions.administrator
        and not any(
            role.name in allowed_result_roles
            for role in interaction.user.roles
        )
    ):
        await interaction.response.send_message(
            "❌ У тебя нет прав. Команда доступна только указанным ролям и администраторам.",
            ephemeral=True,
        )
        return
    with sqlite3.connect(DB_PATH) as db:
        row = db.execute(
            "SELECT nickname FROM minecraft_links WHERE guild_id = ? AND user_id = ?",
            (guild.id, player.id),
        ).fetchone()

    if row is None:
        await interaction.response.send_message(
            f"❌ {player.mention}, сначала привяжи Minecraft-ник через `/link`.",
            ephemeral=True,
        )
        return

    nickname = row[0]
    new_tier = tier.value
    new_role = find_role(guild, new_tier)
    if new_role is None:
        await interaction.response.send_message(f"❌ На сервере нет роли `{new_tier}`.", ephemeral=True)
        return

    results_channel = discord.utils.get(guild.text_channels, name=RESULTS_CHANNEL)
    bot_member = guild.me
    if results_channel is None:
        await interaction.response.send_message(f"❌ Не найден канал `{RESULTS_CHANNEL}`.", ephemeral=True)
        return
    if bot_member is None or not bot_member.guild_permissions.manage_roles or new_role >= bot_member.top_role:
        await interaction.response.send_message("❌ Проверь право Manage Roles и подними роль бота выше ролей тиров.", ephemeral=True)
        return

    old_tier_codes = [code for code in TIER_RANKS if (role := find_role(guild, code)) is not None and role in player.roles]
    previous_tier = min(old_tier_codes, key=lambda code: TIER_RANKS[code]) if old_tier_codes else None
    if previous_tier is None:
        phrase = "🎉 **Первый тир получен!**"
    elif TIER_RANKS[new_tier] < TIER_RANKS[previous_tier]:
        phrase = "🎉 **Поздравляем с повышением!**"
    elif TIER_RANKS[new_tier] > TIER_RANKS[previous_tier]:
        phrase = "📉 **Был понижен, сочувствуем.**"
    else:
        phrase = "✅ **Тир подтверждён!**"

    old_roles = [role for role in player.roles if role.name in TIER_RANKS]
    if any(role >= bot_member.top_role for role in old_roles):
        await interaction.response.send_message("❌ Бот не может управлять одной из старых ролей игрока. Проверь порядок ролей.", ephemeral=True)
        return
    perms = results_channel.permissions_for(bot_member)
    if not (perms.view_channel and perms.send_messages and perms.embed_links):
        await interaction.response.send_message("❌ Боту нужны права View Channel, Send Messages и Embed Links в канале результатов.", ephemeral=True)
        return

    await interaction.response.defer(ephemeral=True)
    try:
        if old_roles:
            await player.remove_roles(*old_roles, reason=f"Обычный результат EndTiers: {new_tier}")
        await player.add_roles(new_role, reason=f"Обычный результат EndTiers: {new_tier}")
    except discord.HTTPException as error:
        print(f"[ОШИБКА /result] Не удалось изменить роли: {error}", flush=True)
        await interaction.followup.send("❌ Не удалось изменить роли. Проверь права бота и порядок ролей.", ephemeral=True)
        return

    now = datetime.now(ZoneInfo("Europe/Berlin"))
    embed = discord.Embed(
        title="🏆 Результат тестирования EndTiers",
        description=(
            f"{phrase}\n\n"
            f"👤 **Игрок:** {player.mention} (`{nickname}`)\n"
            f"📉 **Предыдущий тир:** {TIER_NAMES[previous_tier] if previous_tier else 'Не установлен'}\n"
            f"🎯 **Тир:** {TIER_NAMES[new_tier]}\n"
            f"🛡️ **Тестер:** {interaction.user.mention}\n"
            f"📅 **Дата:** {now.strftime('%d.%m.%Y')}\n\n"
            "✅ Результат опубликован."
        ),
        color=discord.Color.gold(),
    )
    embed.set_thumbnail(url=f"https://mc-heads.net/avatar/{nickname}/128")
    try:
        await results_channel.send(embed=embed)
        with sqlite3.connect(DB_PATH) as db:
            db.execute(
                "INSERT INTO test_history (guild_id, player_id, tester_id, previous_tier, new_tier, completed_at, test_type) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (guild.id, player.id, interaction.user.id, previous_tier, new_tier, now.isoformat(), "normal"),
            )
        await publish_site_data()
    except (discord.HTTPException, sqlite3.Error) as error:
        print(f"[ОШИБКА /result] {error}", flush=True)
        await interaction.followup.send("⚠️ Тир выдан, но не удалось опубликовать или сохранить результат. Проверь CMD.", ephemeral=True)
        return

    await interaction.followup.send(f"✅ Обычный результат опубликован. Игроку {player.mention} выдан тир `{new_tier}`.", ephemeral=True)




# ==============================
# ПРОФИЛЬ ТЕСТЕРА /profile
# ==============================

@bot.tree.command(name="profile", description="Посмотреть статистику тестера")
@app_commands.guild_only()
@app_commands.describe(tester="Тестер, статистику которого нужно посмотреть")
async def profile(
    interaction: discord.Interaction,
    tester: discord.Member,
):
    guild = interaction.guild
    caller = interaction.user

    if guild is None or not isinstance(caller, discord.Member):
        await interaction.response.send_message(
            "❌ Команда доступна только на сервере.", ephemeral=True
        )
        return

    allowed_roles = {
        "Тиртестер",
        "Старший Тиртестер",
        "Модератор",
        "Network Moderator🛜",
        "Главный Тиртестер",
        "Менеджер Тирлиста",
    }
    if (
        not caller.guild_permissions.administrator
        and not any(role.name in allowed_roles for role in caller.roles)
    ):
        await interaction.response.send_message(
            "❌ У тебя нет прав. Команда доступна только персоналу EndTiers.",
            ephemeral=True,
        )
        return

    now = datetime.now(ZoneInfo("Europe/Berlin"))
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    try:
        with sqlite3.connect(DB_PATH, timeout=10) as db:
            rows = db.execute(
                """
                SELECT test_type, completed_at
                FROM test_history
                WHERE guild_id = ? AND tester_id = ?
                """,
                (guild.id, tester.id),
            ).fetchall()
    except sqlite3.Error as error:
        print(f"[ОШИБКА /profile] {error}", flush=True)
        await interaction.response.send_message(
            "❌ Не удалось получить статистику из базы данных.", ephemeral=True
        )
        return

    total_qual = total_high = month_qual = month_high = 0
    for test_type, completed_at in rows:
        if test_type not in ("normal", "high"):
            test_type = "normal"
        if test_type == "high":
            total_high += 1
        else:
            total_qual += 1
        try:
            completed = datetime.fromisoformat(completed_at)
            if completed.tzinfo is None:
                completed = completed.replace(tzinfo=ZoneInfo("Europe/Berlin"))
            else:
                completed = completed.astimezone(ZoneInfo("Europe/Berlin"))
        except (TypeError, ValueError):
            continue
        if completed >= month_start:
            if test_type == "high":
                month_high += 1
            else:
                month_qual += 1

    total_all = total_qual + total_high
    month_all = month_qual + month_high
    embed = discord.Embed(
        title="📊 Профиль тестера",
        description=f"**Тестер:** {tester.mention}",
        color=discord.Color.blurple(),
        timestamp=now,
    )
    embed.add_field(
        name="📝 Квалификационные тесты",
        value=f"За месяц: **{month_qual}**\nЗа всё время: **{total_qual}**",
        inline=True,
    )
    embed.add_field(
        name="⬆️ Высокие тесты",
        value=f"За месяц: **{month_high}**\nЗа всё время: **{total_high}**",
        inline=True,
    )
    embed.add_field(
        name="📚 Всего тестов",
        value=f"За месяц: **{month_all}**\nЗа всё время: **{total_all}**",
        inline=False,
    )
    embed.set_footer(text="EndTiers BOT • Статистика по завершённым тестам")
    await interaction.response.send_message(embed=embed)

# ==============================
# ПРИНУДИТЕЛЬНОЕ ЗАКРЫТИЕ ВЫСОКОГО ТИКЕТА /force-close
# ==============================

@bot.tree.command(name="force-close", description="Закрыть тикет высокого теста после результата")
@app_commands.guild_only()
async def force_close(interaction: discord.Interaction):
    guild, channel = interaction.guild, interaction.channel
    if guild is None or not isinstance(channel, discord.TextChannel) or ticket_type(channel) != "high":
        await interaction.response.send_message("❌ `/force-close` можно использовать только в тикете высокого теста.", ephemeral=True)
        return
    if not isinstance(interaction.user, discord.Member) or not is_ticket_staff(interaction.user, "high"):
        await interaction.response.send_message("❌ У тебя нет прав закрывать высокий тикет.", ephemeral=True)
        return
    owner_id = ticket_owner(channel)
    if owner_id is None:
        await interaction.response.send_message("❌ Не удалось определить владельца тикета.", ephemeral=True)
        return
    if not (channel.topic or "").endswith(":result_done"):
        await interaction.response.send_message("❌ Сначала используй `/highresult`, затем `/force-close`.", ephemeral=True)
        return
    await interaction.response.send_message("🔒 Высокий тикет будет удалён через 5 секунд. КД на высокий тест — 7 дней.", ephemeral=True)
    set_cooldown(guild.id, owner_id, "high")
    await create_ticket_transcript(channel, interaction.user)
    await send_log(guild, "Закрытие высокого теста", f"{channel.mention} · владелец: <@{owner_id}> · закрыл: {interaction.user.mention}")
    async with ticket_lock:
        active_tickets.discard((guild.id, owner_id, "high"))
        active_tickets.discard((guild.id, owner_id))
    await asyncio.sleep(5)
    try:
        await channel.delete(reason="Высокий тест завершён через /force-close")
    except discord.HTTPException as error:
        print(f"[ОШИБКА /force-close] {error}", flush=True)


# ==============================
# ДОБАВЛЕНИЕ УЧАСТНИКА/РОЛИ В ТИКЕТ /add
# ==============================

@bot.tree.command(name="add", description="Добавить пользователя и/или роль в текущий тикет")
@app_commands.guild_only()
@app_commands.describe(user="Пользователь, которому открыть доступ", role="Роль, которой открыть доступ")
async def add_to_ticket(interaction: discord.Interaction, user: discord.Member | None = None, role: discord.Role | None = None):
    guild, channel = interaction.guild, interaction.channel
    if guild is None or not isinstance(channel, discord.TextChannel) or ticket_type(channel) is None:
        await interaction.response.send_message("❌ Команда доступна только внутри тикета EndTiers.", ephemeral=True)
        return
    kind = ticket_type(channel)
    if not isinstance(interaction.user, discord.Member) or not is_ticket_staff(interaction.user, kind):
        await interaction.response.send_message("❌ Добавлять участников могут только тестеры с доступом к этому типу тикета.", ephemeral=True)
        return
    if user is None and role is None:
        await interaction.response.send_message("❌ Укажи параметр `user`, `role` или оба.", ephemeral=True)
        return
    overwrites = dict(channel.overwrites)
    overwrites[guild.default_role] = discord.PermissionOverwrite(view_channel=False)
    if user is not None:
        overwrites[user] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True)
    if role is not None:
        overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True)
    try:
        await channel.edit(overwrites=overwrites, reason=f"Доступ в тикет выдан {interaction.user}")
    except discord.HTTPException as error:
        print(f"[ОШИБКА /add] {error}", flush=True)
        await interaction.response.send_message("❌ Не удалось выдать доступ. Проверь права бота.", ephemeral=True)
        return
    details = []
    if user is not None:
        details.append(user.mention)
    if role is not None:
        details.append(role.mention)
    await interaction.response.send_message("✅ Доступ к тикету выдан: " + ", ".join(details), ephemeral=True)

# ==============================
# УДАЛЕНИЕ УЧАСТНИКА/РОЛИ ИЗ ТИКЕТА /remove
# ==============================

@bot.tree.command(name="remove", description="Убрать пользователя и/или роль из текущего тикета")
@app_commands.guild_only()
@app_commands.describe(
    user="Пользователь, которому закрыть доступ",
    role="Роль, которой закрыть доступ"
)
async def remove_from_ticket(
    interaction: discord.Interaction,
    user: discord.Member | None = None,
    role: discord.Role | None = None
):
    guild, channel = interaction.guild, interaction.channel

    if guild is None or not isinstance(channel, discord.TextChannel) or ticket_type(channel) is None:
        await interaction.response.send_message(
            "❌ Команда доступна только внутри тикета EndTiers.",
            ephemeral=True
        )
        return

    kind = ticket_type(channel)

    if not isinstance(interaction.user, discord.Member) or not is_ticket_staff(interaction.user, kind):
        await interaction.response.send_message(
            "❌ Убирать участников могут только тестеры с доступом к этому типу тикета.",
            ephemeral=True
        )
        return

    if user is None and role is None:
        await interaction.response.send_message(
            "❌ Укажи параметр `user`, `role` или оба.",
            ephemeral=True
        )
        return

    overwrites = dict(channel.overwrites)

    removed = []

    if user is not None:
        if user in overwrites:
            del overwrites[user]
            removed.append(user.mention)

    if role is not None:
        if role in overwrites:
            del overwrites[role]
            removed.append(role.mention)

    if not removed:
        await interaction.response.send_message(
            "❌ У указанного пользователя или роли нет отдельного доступа к этому тикету.",
            ephemeral=True
        )
        return

    try:
        await channel.edit(
            overwrites=overwrites,
            reason=f"Доступ в тикет убран {interaction.user}"
        )

    except discord.HTTPException as error:
        print(f"[ОШИБКА /remove] {error}", flush=True)
        await interaction.response.send_message(
            "❌ Не удалось убрать доступ. Проверь права бота.",
            ephemeral=True
        )
        return

    await interaction.response.send_message(
        "✅ Доступ к тикету убран: " + ", ".join(removed),
        ephemeral=True
    )

# ==============================
# СНЯТИЕ КУЛДАУНА
# ==============================

@bot.tree.command(
    name="removecooldown",
    description="Снять кулдаун игрока",
)
@discord.app_commands.default_permissions(administrator=True)
@discord.app_commands.describe(
    member="Игрок, которому нужно снять кулдаун",
    test_type="Тип теста",
)
@discord.app_commands.choices(
    test_type=[
        discord.app_commands.Choice(name="Обычный тест", value="normal"),
        discord.app_commands.Choice(name="Высокий тест", value="high"),
    ]
)
async def removecooldown(
    interaction: discord.Interaction,
    member: discord.Member,
    test_type: discord.app_commands.Choice[str],
):
    if interaction.guild is None:
        await interaction.response.send_message(
            "❌ Команда доступна только на сервере.",
            ephemeral=True,
        )
        return

    with sqlite3.connect(DB_PATH) as db:
        cursor = db.execute(
            """
            DELETE FROM test_cooldowns
            WHERE guild_id = ? AND user_id = ? AND test_type = ?
            """,
            (interaction.guild.id, member.id, test_type.value),
        )

    if cursor.rowcount > 0:
        await interaction.response.send_message(
            f"✅ Кулдаун игрока {member.mention} снят "
            f"для типа «{test_type.name}».",
            ephemeral=True,
        )
    else:
        await interaction.response.send_message(
            f"ℹ️ У игрока {member.mention} нет кулдауна "
            f"для типа «{test_type.name}».",
            ephemeral=True,
        )

# ==============================
# ЗАПУСК БОТА
# ==============================

# Инициализация базы данных кулдаунов
init_cooldown_db()
print("[БАЗА ДАННЫХ] Кулдауны готовы.", flush=True)

if __name__ == "__main__":
    try:
        print("[ЗАПУСК] Подключаем бота к Discord...", flush=True)
        bot.run(TOKEN, log_handler=None)
    except KeyboardInterrupt:
        print("[СТОП] Бот остановлен пользователем.", flush=True)
    except Exception as error:
        print(f"[КРИТИЧЕСКАЯ ОШИБКА] {error}", flush=True)
        traceback.print_exc()