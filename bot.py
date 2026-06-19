import os
import math
import logging
import html
import traceback
import time

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.constants import ParseMode
from telegram.error import NetworkError, TimedOut
from telegram.request import HTTPXRequest
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
    ContextTypes,
)

import database as db
import keep_alive

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]

_founder_raw = os.environ.get("FOUNDER_ID", "")
try:
    FOUNDER_ID: int | None = int(_founder_raw)
    logger.info(f"Fundador configurado: {FOUNDER_ID}")
except ValueError:
    FOUNDER_ID = None
    logger.warning(
        "FOUNDER_ID '%s' no es un número válido. Usa /myid para obtener tu ID.",
        _founder_raw,
    )

# ─── Rank tables ──────────────────────────────────────────────────────────────

ACTIVITY_RANKS = [
    (7000, "Royalty",    "🌌 『👑 SOBERANÍA SUPREMA 👑』 🌌"),
    (5500, "Noble++",    "💎 〖✧ REALEZA ILUSTRE ✧〗 💎"),
    (4200, "Noble+",     "🏰 〖Pilar Imperial〗 🏰"),
    (3200, "Noble",      "🔥 ⟨Prestigio Alto⟩ 🔥"),
    (2400, "Warrior",    "⚔️ 🔥 ⟨Prestigio Alto⟩ 🔥"),
    (1800, "Featured++", "⚡"),
    (1300, "Featured+",  "⚡"),
    (900,  "Featured",   "⚡"),
    (600,  "Asset+",     "🔮 ⚡"),
    (350,  "Member VIP", "⭐ 📜"),
    (150,  "Member++",   "🚀 📜"),
    (50,   "Member+",    "📈 📜"),
    (0,    "Member",     "📜"),
]

EXCLUSIVE_RANKS = {
    "founder":      ("Founder",      "Imp. 1", "👑 Creador y Soberano absoluto del Palacio"),
    "admin":        ("Admin",        "Imp. 2", "🛡️ Fuerza y administración de la Élite"),
    "veterano":     ("Veteran+",     "Imp. 3", "🎖️ Miembro distinguido de alta trayectoria"),
    "legend":       ("Legend",       "Imp. 4", "✨ Mito viviente de la realeza"),
    "femboy":       ("Femboy",       "Imp. 5", "🌸 La joya más codiciada del Palacio"),
    "femboy lover": ("Femboy Lover", "Imp. 6", "💞 Fiel admirador de la realeza"),
    "trans":        ("Trans",        "Imp. 7", "🏳️‍⚧️ Orgullo, identidad y dignidad en el Palacio"),
    "alianza":      ("Alianza",      "Imp. 8", "🤝 Unión, hermandad y lealtad al Palacio"),
}

NOTE_ASSET = (
    "✨ Al obtener el rango de Asset+ o superior obtendrás tu etiqueta de miembro; "
    "al llegar a Royalty obtendrás etiqueta de admin y permisos especiales."
)

PER_PAGE = 10

# ─── Helpers ──────────────────────────────────────────────────────────────────

def esc(text: str) -> str:
    """Escape HTML special characters in user-supplied text."""
    return html.escape(str(text))


def get_activity_rank(msg_count: int) -> tuple[str, str, int]:
    for threshold, name, symbol in ACTIVITY_RANKS:
        if msg_count >= threshold:
            return name, symbol, threshold
    return "Member", "📜", 0


def get_next_rank_info(msg_count: int) -> tuple[str | None, str | None, int]:
    for i, (threshold, name, symbol) in enumerate(ACTIVITY_RANKS):
        if msg_count >= threshold:
            if i == 0:
                return None, None, 0
            next_threshold, next_name, next_symbol = ACTIVITY_RANKS[i - 1]
            return next_name, next_symbol, next_threshold - msg_count
    top = ACTIVITY_RANKS[-1]
    return top[1], top[2], top[0] - msg_count


def display_name(user_data: dict) -> str:
    username = user_data.get("username") or ""
    first_name = user_data.get("first_name") or ""
    if username:
        return f"@{username}"
    return first_name or "Usuario"


async def safe_reply(update: Update, text: str, **kwargs) -> None:
    """Always send as a new message to the chat — never as a reply.
    This avoids 'Message to be replied not found' errors permanently."""
    try:
        await update.effective_chat.send_message(text, **kwargs)
    except Exception as e:
        logger.error(f"send_message failed: {e}")


# ─── Error handler ────────────────────────────────────────────────────────────

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    # Red errors are normal and transient — just log a warning and let the bot continue
    if isinstance(context.error, (TimedOut, NetworkError)):
        logger.warning(f"Error de red transitorio (el bot continúa): {context.error}")
        return
    logger.error("Excepción al manejar un update:", exc_info=context.error)
    tb = "".join(traceback.format_exception(None, context.error, context.error.__traceback__))
    logger.error(tb)


# ─── Rank-up announcement ─────────────────────────────────────────────────────

RANK_THRESHOLDS = {r[0]: (r[1], r[2]) for r in ACTIVITY_RANKS if r[0] > 0}


def get_rankup_message(rank_name: str, rank_symbol: str, name: str, msg_count: int) -> str:
    if rank_name == "Royalty":
        return (
            "🌌✨🌌✨🌌✨🌌✨🌌✨🌌\n"
            "👑 <b>¡SOBERANÍA SUPREMA ALCANZADA!</b> 👑\n"
            "🌌✨🌌✨🌌✨🌌✨🌌✨🌌\n\n"
            f"El Palacio entero se inclina ante <b>{name}</b>.\n"
            f"Con <code>{msg_count:,}</code> mensajes ha conquistado el trono.\n\n"
            f"🏰 <b>ROYALTY</b> — {rank_symbol}\n\n"
            "<i>Que su reinado sea eterno en el Palacio Imperial.</i>\n"
            "👑✨👑✨👑✨👑✨👑✨👑"
        )
    elif rank_name == "Noble++":
        return (
            "✦━━━━━━━━━━━━━━━━━━━━━━✦\n"
            "💎 <b>¡REALEZA ILUSTRE ALCANZADA!</b> 💎\n"
            "✦━━━━━━━━━━━━━━━━━━━━━━✦\n\n"
            f"<b>{name}</b> ha forjado su lugar en la historia del Palacio.\n"
            f"🏅 Nuevo rango: <b>{rank_name}</b> {rank_symbol}\n"
            f"💬 <code>{msg_count:,}</code> mensajes de lealtad.\n\n"
            "<i>La realeza te reconoce como uno de los suyos.</i>"
        )
    elif rank_name == "Noble+":
        return (
            "🏰✦━━━━━━━━━━━━━━━━━━━━━✦🏰\n"
            f"✨ <b>¡PILAR IMPERIAL DESBLOQUEADO!</b> ✨\n"
            "🏰✦━━━━━━━━━━━━━━━━━━━━━✦🏰\n\n"
            f"<b>{name}</b> se eleva como pilar del Palacio.\n"
            f"🏅 Nuevo rango: <b>{rank_name}</b> {rank_symbol}\n"
            f"💬 <code>{msg_count:,}</code> mensajes."
        )
    elif rank_name == "Noble":
        return (
            "🔥 <b>¡PRESTIGIO ALTO ALCANZADO!</b> 🔥\n\n"
            f"<b>{name}</b> demuestra su valía en el Palacio.\n"
            f"⚜️ Nuevo rango: <b>{rank_name}</b> {rank_symbol}\n"
            f"💬 <code>{msg_count:,}</code> mensajes — sigue adelante."
        )
    elif rank_name == "Warrior":
        return (
            "⚔️ <b>¡GUERRERO DEL PALACIO!</b> ⚔️\n\n"
            f"<b>{name}</b> ha demostrado fuerza y constancia.\n"
            f"🛡️ Nuevo rango: <b>{rank_name}</b> {rank_symbol}\n"
            f"💬 <code>{msg_count:,}</code> mensajes de batalla."
        )
    elif rank_name in ("Featured++", "Featured+", "Featured"):
        return (
            f"⚡ <b>¡{name} ha subido de rango!</b>\n"
            f"Nuevo rango: <b>{rank_name}</b> {rank_symbol}\n"
            f"💬 <code>{msg_count:,}</code> mensajes enviados.\n"
            "<i>¡Sigue así!</i>"
        )
    elif rank_name == "Asset+":
        return (
            f"🔮 <b>{name}</b> alcanzó <b>Asset+</b> {rank_symbol}\n"
            f"💬 <code>{msg_count:,}</code> mensajes — ya eres un activo del Palacio."
        )
    elif rank_name == "Member VIP":
        return (
            f"⭐ <b>{name}</b> ahora es <b>Member VIP</b> {rank_symbol}\n"
            f"💬 <code>{msg_count:,}</code> mensajes — ¡bienvenido a la distinción!"
        )
    else:
        return (
            f"📈 <b>{name}</b> alcanzó el rango <b>{rank_name}</b> {rank_symbol}\n"
            f"💬 <code>{msg_count:,}</code> mensajes."
        )


# ─── Handlers ─────────────────────────────────────────────────────────────────

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    chat = update.effective_chat
    if not user or user.is_bot:
        return
    if chat.type not in ("group", "supergroup"):
        return

    user_data = db.register_message(user.id, user.username, user.first_name)
    new_count = user_data.get("message_count", 0)

    # Check rank-up (only when new_count exactly hits a threshold)
    if new_count in RANK_THRESHOLDS and not user_data.get("exclusive_rank"):
        rank_name, rank_symbol = RANK_THRESHOLDS[new_count]
        name = esc(display_name({"first_name": user.first_name, "username": user.username}))
        msg = get_rankup_message(rank_name, rank_symbol, name, new_count)
        try:
            await chat.send_message(msg, parse_mode=ParseMode.HTML)
        except Exception as exc:
            logger.warning(f"No se pudo enviar mensaje de rango: {exc}")

    # Auto-promote to admin at Royalty
    if new_count == 7000 and not user_data.get("exclusive_rank"):
        try:
            await context.bot.promote_chat_member(
                chat_id=chat.id,
                user_id=user.id,
                can_manage_chat=True,
                can_delete_messages=False,
                can_manage_video_chats=False,
                can_restrict_members=False,
                can_promote_members=False,
                can_change_info=False,
                can_invite_users=True,
                can_pin_messages=False,
            )
            await context.bot.set_chat_administrator_custom_title(
                chat_id=chat.id,
                user_id=user.id,
                custom_title="👑 SOBERANÍA",
            )
            logger.info(f"Usuario {user.id} promovido a admin (Royalty).")
        except Exception as exc:
            logger.warning(f"No se pudo promover al usuario {user.id}: {exc}")


async def ranked_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return

    logger.info(f"/ranked solicitado por {user.id} ({user.username})")
    user_data = db.get_user(user.id)
    name = esc(display_name({"first_name": user.first_name, "username": user.username}))

    if not user_data:
        await safe_reply(
            update,
            "❌ Aún no tienes actividad registrada.\n"
            "¡Empieza a hablar en el grupo para aparecer en el ranking!",
        )
        return

    exc_key = user_data.get("exclusive_rank")

    if exc_key and exc_key in EXCLUSIVE_RANKS:
        rank_name, imp_lvl, rank_desc = EXCLUSIVE_RANKS[exc_key]
        text = (
            "✦━━━━━━━━━━━━━━━━━━━━━━━━✦\n"
            "      🏰 <b>ÉLITE SUPREMA DEL PALACIO</b> 🏰\n"
            "✦━━━━━━━━━━━━━━━━━━━━━━━━✦\n\n"
            f"👤 <b>{name}</b>\n"
            f"🎖️ <b>Rango Exclusivo:</b> {esc(rank_name)} <i>({esc(imp_lvl)})</i>\n"
            f"📜 <i>{esc(rank_desc)}</i>\n\n"
            f"💬 <b>Mensajes:</b> <code>{user_data['message_count']:,}</code>\n"
            f"⭐ <b>EXP:</b> <code>{user_data['exp']:,}</code>\n\n"
            "╔══════════════════════════╗\n"
            "║  ✨ Eres un miembro exclusivo  ║\n"
            "║      del Palacio Imperial     ║\n"
            "╚══════════════════════════╝\n\n"
            f"<i>{esc(NOTE_ASSET)}</i>"
        )
    else:
        msg_count = user_data["message_count"]
        rank_name, rank_symbol, _ = get_activity_rank(msg_count)
        next_name, next_symbol, msgs_left = get_next_rank_info(msg_count)

        if next_name:
            progress_text = (
                f"📈 <b>Próximo rango:</b> {esc(next_name)} {next_symbol}\n"
                f"🔸 <b>Te faltan:</b> <code>{msgs_left:,}</code> mensajes"
            )
        else:
            progress_text = "🏆 <b>¡Has alcanzado el rango máximo de actividad!</b>"

        text = (
            "📊 <b>PERFIL DE RANGO</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"👤 <b>{name}</b>\n"
            f"🏅 <b>Rango:</b> {esc(rank_name)} {rank_symbol}\n"
            f"💬 <b>Mensajes:</b> <code>{msg_count:,}</code>\n"
            f"⭐ <b>EXP:</b> <code>{user_data['exp']:,}</code>\n\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"{progress_text}\n\n"
            f"<i>{esc(NOTE_ASSET)}</i>"
        )

    await safe_reply(update, text, parse_mode=ParseMode.HTML)


def build_top_message(
    users: list[dict], page: int, total: int
) -> tuple[str, InlineKeyboardMarkup]:
    total_pages = max(1, math.ceil(total / PER_PAGE))
    start = (page - 1) * PER_PAGE + 1

    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = [
        "🏆 <b>TOP RANKING DEL PALACIO</b>",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"📄 Página {page}/{total_pages}  ·  {total:,} miembros activos",
        "",
    ]

    for i, u in enumerate(users):
        pos = start + i
        badge = medals.get(pos, f"{pos}.")
        name = esc(display_name(u))
        rank_name, rank_symbol, _ = get_activity_rank(u["message_count"])
        lines.append(
            f"{badge} <b>{name}</b> — <code>{u['message_count']:,}</code> msgs · {esc(rank_name)} {rank_symbol}"
        )

    lines += ["", "━━━━━━━━━━━━━━━━━━━━━━━━━━━"]

    prev_btn = InlineKeyboardButton(
        "⬅️", callback_data=f"top:{page - 1}" if page > 1 else "top:noop"
    )
    page_btn = InlineKeyboardButton(f"📄 {page}/{total_pages}", callback_data="top:noop")
    next_btn = InlineKeyboardButton(
        "➡️", callback_data=f"top:{page + 1}" if page < total_pages else "top:noop"
    )
    markup = InlineKeyboardMarkup([[prev_btn, page_btn, next_btn]])
    return "\n".join(lines), markup


async def top_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.info(f"/top solicitado por {update.effective_user.id}")
    page = 1
    total = db.get_top_count()
    users = db.get_top_users(page, PER_PAGE)

    if not users:
        await safe_reply(update, "📭 Aún no hay usuarios registrados en el ranking.")
        return

    text, markup = build_top_message(users, page, total)
    await safe_reply(update, text, parse_mode=ParseMode.HTML, reply_markup=markup)


async def top_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    if query.data == "top:noop":
        return

    try:
        _, page_str = query.data.split(":")
        page = int(page_str)
        total = db.get_top_count()
        users = db.get_top_users(page, PER_PAGE)
        text, markup = build_top_message(users, page, total)
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)
    except Exception as e:
        logger.error(f"Error en top_callback: {e}")


async def tops_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.info(f"/tops solicitado por {update.effective_user.id}")
    exc_users = db.get_exclusive_users()

    if not exc_users:
        await safe_reply(update, "👑 Aún no hay miembros designados en la Élite Suprema.")
        return

    lines = [
        "✦━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━✦",
        "   👑 <b>ÉLITE SUPREMA DEL PALACIO</b> 👑",
        "✦━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━✦",
        "",
        "🏛️ <i>Los elegidos por la realeza, inmortales en la historia del Palacio.</i>",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
    ]

    for u in exc_users:
        exc_key = u.get("exclusive_rank")
        if exc_key not in EXCLUSIVE_RANKS:
            continue
        rank_name, imp_lvl, rank_desc = EXCLUSIVE_RANKS[exc_key]
        name = esc(display_name(u))
        lines += [
            "",
            f"✨ <b>{name}</b>",
            f"🎖️ <b>{esc(rank_name)}</b> <i>— {esc(imp_lvl)}</i>",
            f"📜 <i>{esc(rank_desc)}</i>",
            f"💬 <code>{u['message_count']:,}</code> mensajes",
        ]

    lines += [
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"<i>{esc(NOTE_ASSET)}</i>",
    ]

    await safe_reply(update, "\n".join(lines), parse_mode=ParseMode.HTML)


async def ranges_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.info(f"/ranges solicitado por {update.effective_user.id}")
    lines = [
        "🏰 <b>RANGOS DEL PALACIO IMPERIAL</b> 🏰",
        "✦━━━━━━━━━━━━━━━━━━━━━━━━━━━━✦",
        "",
        "📜 <b>Rangos de Actividad</b>",
        "<i>Obtenidos automáticamente por mensajes enviados:</i>",
        "",
        "🌌 <b>Royalty</b>  —  <code>7,000</code> mensajes",
        "    『👑 SOBERANÍA SUPREMA 👑』",
        "",
        "💎 <b>Noble++</b>  —  <code>5,500</code> mensajes",
        "    〖✧ REALEZA ILUSTRE ✧〗",
        "",
        "🏰 <b>Noble+</b>  —  <code>4,200</code> mensajes",
        "    〖Pilar Imperial〗",
        "",
        "🔥 <b>Noble</b>  —  <code>3,200</code> mensajes",
        "    ⟨Prestigio Alto⟩",
        "",
        "⚔️ <b>Warrior</b>  —  <code>2,400</code> mensajes",
        "    🔥 ⟨Guerrero del Palacio⟩",
        "",
        "⚡ <b>Featured++</b>  —  <code>1,800</code> mensajes",
        "⚡ <b>Featured+</b>   —  <code>1,300</code> mensajes",
        "⚡ <b>Featured</b>    —  <code>900</code> mensajes",
        "",
        "🔮 <b>Asset+</b>      —  <code>600</code> mensajes",
        "⭐ <b>Member VIP</b>  —  <code>350</code> mensajes",
        "🚀 <b>Member++</b>    —  <code>150</code> mensajes",
        "📈 <b>Member+</b>     —  <code>50</code> mensajes",
        "📜 <b>Member</b>      —  <code>0</code> mensajes <i>(inicio)</i>",
        "",
        "✦━━━━━━━━━━━━━━━━━━━━━━━━━━━━✦",
        "",
        "👑 <b>Rangos Exclusivos de la Élite</b>",
        "<i>Solo asignados por el Fundador:</i>",
        "",
        "👑 <b>Founder</b>      — Imp. 1",
        "🛡️ <b>Admin</b>        — Imp. 2",
        "🎖️ <b>Veteran+</b>     — Imp. 3",
        "✨ <b>Legend</b>       — Imp. 4",
        "🌸 <b>Femboy</b>       — Imp. 5",
        "💞 <b>Femboy Lover</b> — Imp. 6",
        "🏳️‍⚧️ <b>Trans</b>         — Imp. 7",
        "🤝 <b>Alianza</b>      — Imp. 8",
        "",
        "✦━━━━━━━━━━━━━━━━━━━━━━━━━━━━✦",
        f"<i>{esc(NOTE_ASSET)}</i>",
    ]
    await safe_reply(update, "\n".join(lines), parse_mode=ParseMode.HTML)


async def command_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.info(f"/command solicitado por {update.effective_user.id}")
    text = (
        "📋 <b>COMANDOS DEL PALACIO</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "👤 <b>Tu perfil</b>\n"
        "  /ranked — Ver tu rango, mensajes, EXP y progreso.\n\n"
        "🏆 <b>Ranking general</b>\n"
        "  /top — Top 10 de los miembros más activos (con paginación).\n\n"
        "👑 <b>Élite Suprema</b>\n"
        "  /tops — Lista de los miembros con rangos exclusivos.\n\n"
        "🏅 <b>Rangos</b>\n"
        "  /ranges — Lista de todos los rangos y mensajes necesarios.\n\n"
        "ℹ️ <b>Ayuda</b>\n"
        "  /command — Muestra esta lista de comandos.\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "📌 <i>Los rangos se otorgan automáticamente según tu número de mensajes en el grupo.</i>\n\n"
        f"<i>{esc(NOTE_ASSET)}</i>"
    )
    await safe_reply(update, text, parse_mode=ParseMode.HTML)


async def myid_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return
    await safe_reply(
        update,
        f"🆔 Tu ID de Telegram es: <code>{user.id}</code>",
        parse_mode=ParseMode.HTML,
    )


async def promv_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or FOUNDER_ID is None or user.id != FOUNDER_ID:
        await safe_reply(update, "❌ Solo el Fundador puede usar este comando.")
        return

    logger.info(f"/promv solicitado por Fundador {user.id}")

    if not update.message.reply_to_message:
        await safe_reply(
            update,
            "❌ Responde al mensaje del usuario al que quieres asignar el rango.\n\n"
            "Uso: responde con <code>/promv &lt;rango&gt;</code>\n"
            "Rangos: <code>founder</code> | <code>admin</code> | <code>veterano</code> | "
            "<code>legend</code> | <code>femboy</code> | <code>femboy lover</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    if not context.args:
        await safe_reply(
            update,
            "❌ Especifica el rango. Ej: <code>/promv admin</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    rank_key = " ".join(context.args).lower().strip()
    if rank_key not in EXCLUSIVE_RANKS:
        await safe_reply(
            update,
            f"❌ Rango desconocido: <code>{esc(rank_key)}</code>\n"
            "Rangos válidos: <code>founder</code> | <code>admin</code> | <code>veterano</code> | "
            "<code>legend</code> | <code>femboy</code> | <code>femboy lover</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    target = update.message.reply_to_message.from_user
    if not target or target.is_bot:
        await safe_reply(update, "❌ No puedes asignar rangos a bots.")
        return

    if not db.get_user(target.id):
        db.register_message(target.id, target.username, target.first_name)

    db.set_exclusive_rank(target.id, rank_key)

    rank_name, imp_lvl, rank_desc = EXCLUSIVE_RANKS[rank_key]
    target_name = esc(f"@{target.username}" if target.username else target.first_name)

    await safe_reply(
        update,
        f"✅ <b>Rango exclusivo asignado correctamente.</b>\n\n"
        f"👤 <b>{target_name}</b> ahora es:\n"
        f"🎖️ <b>{esc(rank_name)}</b> <i>({esc(imp_lvl)})</i>\n"
        f"📜 <i>{esc(rank_desc)}</i>",
        parse_mode=ParseMode.HTML,
    )


async def codigo_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or FOUNDER_ID is None or user.id != FOUNDER_ID:
        await safe_reply(update, "❌ Solo el Fundador puede usar este comando.")
        return

    logger.info(f"/codigo solicitado por Fundador {user.id}")

    base_dir = os.path.dirname(os.path.abspath(__file__))
    files = [
        ("bot.py",          "📄 bot.py — Lógica principal del bot"),
        ("database.py",     "🗄️ database.py — Base de datos SQLite"),
        ("keep_alive.py",   "🌐 keep_alive.py — Servidor keep-alive"),
        ("requirements.txt","📦 requirements.txt — Dependencias Python"),
    ]

    await safe_reply(
        update,
        "📁 <b>Código completo del Bot del Palacio</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "Enviando archivos...",
        parse_mode=ParseMode.HTML,
    )

    for filename, caption in files:
        filepath = os.path.join(base_dir, filename)
        if not os.path.exists(filepath):
            continue
        try:
            with open(filepath, "rb") as f:
                await update.effective_chat.send_document(
                    document=f,
                    filename=filename,
                    caption=caption,
                )
        except Exception as e:
            logger.error(f"Error enviando {filename}: {e}")

    await safe_reply(
        update,
        "✅ <b>Todos los archivos enviados.</b>\n\n"
        "<b>Variables de entorno necesarias:</b>\n"
        "<code>TELEGRAM_BOT_TOKEN=tu_token</code>\n"
        "<code>FOUNDER_ID=tu_id_numerico</code>\n"
        "<code>PORT=8080</code>\n\n"
        "<b>Instalar y ejecutar:</b>\n"
        "<code>pip install -r requirements.txt</code>\n"
        "<code>python bot.py</code>",
        parse_mode=ParseMode.HTML,
    )


async def demorate_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or FOUNDER_ID is None or user.id != FOUNDER_ID:
        await safe_reply(update, "❌ Solo el Fundador puede usar este comando.")
        return

    logger.info(f"/demorate solicitado por Fundador {user.id}")

    if not update.message.reply_to_message:
        await safe_reply(
            update,
            "❌ Responde al mensaje del usuario al que quieres retirar el rango exclusivo.",
        )
        return

    target = update.message.reply_to_message.from_user
    if not target or target.is_bot:
        await safe_reply(update, "❌ No puedes modificar rangos de bots.")
        return

    target_data = db.get_user(target.id)
    target_name = esc(f"@{target.username}" if target.username else target.first_name)

    if not target_data or not target_data.get("exclusive_rank"):
        await safe_reply(
            update,
            f"ℹ️ <b>{target_name}</b> no tiene un rango exclusivo asignado.",
            parse_mode=ParseMode.HTML,
        )
        return

    db.remove_exclusive_rank(target.id)
    target_data = db.get_user(target.id)
    rank_name, rank_symbol, _ = get_activity_rank(target_data["message_count"])

    await safe_reply(
        update,
        f"✅ Rango exclusivo de <b>{target_name}</b> eliminado.\n"
        f"↩️ Ha vuelto a su rango: <b>{esc(rank_name)}</b> {rank_symbol}",
        parse_mode=ParseMode.HTML,
    )


# ─── Entry point ──────────────────────────────────────────────────────────────

def main() -> None:
    db.init_db()

    # Explicit HTTP timeouts so a network hiccup never stalls the bot silently
    request = HTTPXRequest(
        connect_timeout=30.0,
        read_timeout=30.0,
        write_timeout=30.0,
        pool_timeout=30.0,
        connection_pool_size=8,
    )

    app = (
        Application.builder()
        .token(TOKEN)
        .request(request)
        .build()
    )

    app.add_error_handler(error_handler)

    app.add_handler(CommandHandler("ranked",   ranked_command))
    app.add_handler(CommandHandler("top",      top_command))
    app.add_handler(CommandHandler("tops",     tops_command))
    app.add_handler(CommandHandler("ranges",   ranges_command))
    app.add_handler(CommandHandler("command",  command_list))
    app.add_handler(CommandHandler("myid",     myid_command))
    app.add_handler(CommandHandler("promv",    promv_command))
    app.add_handler(CommandHandler("demorate", demorate_command))
    app.add_handler(CommandHandler("codigo",   codigo_command))
    app.add_handler(CallbackQueryHandler(top_callback, pattern=r"^top:"))
    app.add_handler(
        MessageHandler(
            filters.TEXT & filters.ChatType.GROUPS & ~filters.COMMAND,
            handle_message,
        )
    )

    logger.info("🤖 Bot del Palacio iniciado correctamente.")
    app.run_polling(
        allowed_updates=Update.ALL_TYPES,
        timeout=30,               # long poll: Telegram holds the connection 30s waiting for updates
        poll_interval=0.0,        # reconnect immediately after each response
        drop_pending_updates=True, # discard stale commands from before startup
    )


if __name__ == "__main__":
    keep_alive.keep_alive()   # HTTP server en hilo daemon — mantiene Replit despierto
    RETRY_DELAY = 5  # seconds between restarts
    while True:
        try:
            main()
        except KeyboardInterrupt:
            logger.info("Bot detenido manualmente.")
            break
        except Exception as e:
            logger.error(f"El bot se cayó con un error inesperado: {e}")
            logger.error(traceback.format_exc())
            logger.info(f"Reiniciando en {RETRY_DELAY} segundos...")
            time.sleep(RETRY_DELAY)
