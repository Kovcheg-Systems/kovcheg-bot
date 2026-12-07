"""Адаптер MAX (библиотека maxapi): события MAX превращаются в вызовы Flow, ответы рисуются кнопками.
Логика диалога общая с Telegram (flow.py). Всё, что зависит от формата MAX, собрано здесь.
"""
from __future__ import annotations

import logging
from typing import Awaitable, Callable, List, Optional, Sequence

from . import mailer
from .config import Config
from .flow import Flow, Reply, User
from .ids import max_uid, platform_of, raw_id
from .storage import SqliteStore

log = logging.getLogger("kovcheg_bot.max")

SendFn = Callable[[int, Sequence[Reply]], Awaitable[None]]


def keyboard(reply: Reply):
    """Кнопки ответа в виде вложения MAX; None, если кнопок нет."""
    if not reply.rows:
        return None
    from maxapi.types import CallbackButton, LinkButton
    from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    for row in reply.rows:
        builder.row(*[LinkButton(text=b.label, url=b.url) if b.url
                      else CallbackButton(text=b.label, payload=b.data) for b in row])
    return builder.as_markup()


def split_command(text: str):
    """'/start site_x' -> ('start', 'site_x'); '/stats@bot' -> ('stats', ''); обычный текст -> (None, text)."""
    text = (text or "").strip()
    if not text.startswith("/"):
        return None, text
    head, _, rest = text[1:].partition(" ")
    return head.split("@", 1)[0].lower(), rest.strip()


class Handlers:
    """Логика без зависимости от сети: принимает простые значения, отправляет через send."""

    def __init__(self, cfg: Config, send: SendFn, store=None, flow: Optional[Flow] = None):
        self.cfg = cfg
        self.send = send
        self.store = store or SqliteStore(cfg.max_db_path or cfg.db_path)
        self.flow = flow or Flow(self.store, notify=mailer.notifier(cfg),
                                 policy_url=cfg.policy_url, testers_url=cfg.testers_url)

    @staticmethod
    def user(user_id: int, username: Optional[str]) -> User:
        return User(max_uid(user_id), username or "")

    def is_admin(self, user_id: int) -> bool:
        return bool(self.cfg.max_admin_id) and int(user_id) == self.cfg.max_admin_id

    async def reply(self, user_id: int, replies: Sequence[Reply]) -> None:
        await self.send(user_id, replies)

    async def say(self, user_id: int, text: str) -> None:
        await self.send(user_id, [Reply(text)])

    async def on_bot_started(self, user_id: int, username: Optional[str], payload: Optional[str]) -> None:
        await self.reply(user_id, self.flow.start(self.user(user_id, username), payload or ""))

    async def on_text(self, user_id: int, username: Optional[str], text: str) -> None:
        user = self.user(user_id, username)
        command, rest = split_command(text)
        if command == "start":
            await self.reply(user_id, self.flow.start(user, rest))
        elif command == "delete":
            await self.reply(user_id, self.flow.delete(user))
        elif command == "privacy":
            await self.reply(user_id, self.flow.privacy())
        elif command == "myid":
            await self.say(user_id, "Ваш идентификатор в MAX: %d" % int(user_id))
        elif command == "stats":
            if self.is_admin(user_id):
                stats = self.store.stats()
                await self.say(user_id, "Интерес по направлениям:\n" +
                               ("\n".join("%s: %d" % kv for kv in sorted(stats.items())) or "пока пусто"))
        elif command == "apps":
            if self.is_admin(user_id):
                apps = self.store.recent_applications(10)
                lines = ["%s | %s | %s | %s | %s" % (platform_of(a.uid), a.kind, a.tag, a.contact, (a.task or "-")[:80])
                         for a in apps]
                await self.say(user_id, "Последние заявки:\n" + ("\n".join(lines) or "пока пусто"))
        elif command is None:
            await self.reply(user_id, self.flow.text(user, rest))
        # прочие команды молча игнорируем

    async def on_button(self, user_id: int, username: Optional[str], data: str) -> None:
        await self.reply(user_id, self.flow.button(self.user(user_id, username), data or ""))


def build(cfg: Config):
    """Создаёт бота, диспетчер и обработчики MAX (импорт maxapi только здесь: Telegram без него работает)."""
    from maxapi import Bot, Dispatcher
    from maxapi.types import BotStarted, MessageCallback, MessageCreated

    bot = Bot(cfg.max_token)
    dp = Dispatcher()

    async def send(user_id: int, replies: Sequence[Reply]) -> None:
        for reply in replies:
            try:
                markup = keyboard(reply)
                await bot.send_message(user_id=raw_id(user_id), text=reply.text,
                                       attachments=[markup] if markup else None,
                                       disable_link_preview=True)
            except Exception:
                log.exception("MAX: не удалось отправить сообщение пользователю")

    handlers = Handlers(cfg, send)

    @dp.bot_started()
    async def on_started(event: BotStarted):
        await handlers.on_bot_started(event.user.user_id, event.user.username, event.payload)

    @dp.message_callback()
    async def on_callback(event: MessageCallback):
        try:
            await event.ack()
        except Exception:
            log.exception("MAX: не удалось подтвердить нажатие")
        user = event.callback.user
        await handlers.on_button(user.user_id, user.username, event.callback.payload or "")

    @dp.message_created()
    async def on_message(event: MessageCreated):
        sender = event.message.sender
        body = event.message.body
        if sender is None or sender.is_bot or body is None or not body.text:
            return
        await handlers.on_text(sender.user_id, sender.username, body.text)

    return bot, dp, handlers


async def run(cfg: Config) -> None:
    bot, dp, _ = build(cfg)
    me = await bot.get_me()
    log.info("MAX-бот запущен: %s", me.username or me.first_name)
    # Активная подписка на вебхук блокирует получение событий через polling.
    try:
        await bot.delete_webhook()
    except Exception:
        log.warning("MAX: не удалось снять вебхук (возможно, его не было)")
    await dp.start_polling(bot)
