"""Адаптер MAX (platform-api.max.ru): long polling, те же Flow и тексты, что в Telegram.

ВАЖНО: формы запросов и событий составлены по публичной документации и ещё НЕ проверены с настоящим токеном.
Всё, что зависит от ответа сервера, собрано в чистых функциях parse_update и to_max_message (покрыты тестами);
при расхождении с реальным API правится только этот файл.
"""
from __future__ import annotations

import asyncio
import logging
from typing import List, Optional, Tuple

import aiohttp

from . import mailer
from .config import Config
from .flow import Flow, Reply, User
from .storage import SqliteStore

log = logging.getLogger("kovcheg_bot.max")

API = "https://platform-api.max.ru"
UPDATE_TYPES = "message_created,message_callback,bot_started"


def to_max_message(reply: Reply) -> dict:
    """Reply -> тело сообщения MAX (текст и inline-клавиатура)."""
    body: dict = {"text": reply.text}
    if reply.rows:
        buttons = []
        for row in reply.rows:
            buttons.append([
                {"type": "link", "text": b.label, "url": b.url} if b.url
                else {"type": "callback", "text": b.label, "payload": b.data}
                for b in row])
        body["attachments"] = [{"type": "inline_keyboard", "payload": {"buttons": buttons}}]
    return body


def _user(obj: dict) -> Optional[User]:
    uid = obj.get("user_id")
    if uid is None:
        return None
    return User(int(uid), obj.get("username") or "")


def parse_update(update: dict) -> Optional[Tuple[str, User, str, str]]:
    """Событие MAX -> (вид, пользователь, данные, callback_id). Вид: start | button | text. None, если событие не наше."""
    kind = update.get("update_type")
    if kind == "bot_started":
        user = _user(update.get("user") or {})
        return ("start", user, update.get("payload") or "", "") if user else None
    if kind == "message_callback":
        cb = update.get("callback") or {}
        user = _user(cb.get("user") or {})
        return ("button", user, cb.get("payload") or "", cb.get("callback_id") or "") if user else None
    if kind == "message_created":
        msg = update.get("message") or {}
        user = _user(msg.get("sender") or {})
        if not user:
            return None
        text = ((msg.get("body") or {}).get("text") or "").strip()
        low = text.lower()
        if low.startswith("/start"):
            return ("start", user, text[6:].strip(), "")
        if low in ("/delete", "/privacy"):
            return (low[1:], user, "", "")
        return ("text", user, text, "")
    return None


def dispatch(flow: Flow, parsed: Tuple[str, User, str, str]) -> List[Reply]:
    kind, user, data, _ = parsed
    if kind == "start":
        return flow.start(user, data)
    if kind == "button":
        return flow.button(user, data)
    if kind == "delete":
        return flow.delete(user)
    if kind == "privacy":
        return flow.privacy()
    return flow.text(user, data)


async def _post(session: aiohttp.ClientSession, path: str, params: dict, body: dict) -> None:
    async with session.post(API + path, params=params, json=body) as resp:
        if resp.status >= 400:
            log.warning("MAX %s -> %s %s", path, resp.status, (await resp.text())[:200])


async def run(cfg: Config) -> None:
    store = SqliteStore(cfg.db_for("max"))
    flow = Flow(store, notify=mailer.notifier(cfg), policy_url=cfg.policy_url, channel="max")
    headers = {"Authorization": cfg.max_token}
    marker: Optional[int] = None
    async with aiohttp.ClientSession(headers=headers, timeout=aiohttp.ClientTimeout(total=60)) as session:
        async with session.get(API + "/me") as resp:
            log.info("MAX: бот подключён (статус %s)", resp.status)
        while True:
            try:
                params = {"timeout": 30, "limit": 100, "types": UPDATE_TYPES}
                if marker is not None:
                    params["marker"] = marker
                async with session.get(API + "/updates", params=params) as resp:
                    if resp.status != 200:
                        log.warning("MAX /updates -> %s", resp.status)
                        await asyncio.sleep(5)
                        continue
                    data = await resp.json()
                marker = data.get("marker", marker)
                for update in data.get("updates", []):
                    parsed = parse_update(update)
                    if parsed is None:
                        continue
                    try:
                        replies = dispatch(flow, parsed)
                        if parsed[0] == "button" and parsed[3]:
                            await _post(session, "/answers", {"callback_id": parsed[3]}, {})
                        for reply in replies:
                            await _post(session, "/messages", {"user_id": parsed[1].id}, to_max_message(reply))
                    except Exception:
                        log.exception("Ошибка обработки события MAX")
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Сбой long polling MAX, повтор через 5 с")
                await asyncio.sleep(5)
