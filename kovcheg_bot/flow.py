"""Логика диалога без привязки к мессенджеру: событие на входе, список ответов на выходе. Проверяется тестами.

Бот работает как справочная «визитка»: меню не требует согласия и ничего не сохраняет.
Согласие и запись в базу появляются только когда человек оставляет вопрос или заявку.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Protocol

from . import texts as T

ST_IDLE = "idle"
ST_TASK = "await_task"
ST_CONTACT = "await_contact"


@dataclass
class Button:
    label: str
    data: str = ""
    url: str = ""


@dataclass
class Reply:
    text: str
    rows: List[List[Button]] = field(default_factory=list)


@dataclass
class User:
    id: int
    username: str = ""


@dataclass
class Profile:
    uid: int
    username: str = ""
    consent: bool = False
    source: str = "direct"
    segment: str = ""
    product: str = ""
    tag: str = ""
    answer: str = ""
    state: str = ST_IDLE
    task: str = ""
    created_at: float = 0.0


@dataclass
class Application:
    uid: int
    username: str
    kind: str               # question
    tag: str
    source: str
    task: str
    contact: str
    created_at: float = 0.0


class Store(Protocol):
    def get(self, uid: int) -> Optional[Profile]: ...
    def save(self, profile: Profile) -> None: ...
    def delete(self, uid: int) -> bool: ...
    def add_application(self, app: Application) -> None: ...


def _link(label: str, url: str) -> List[Button]:
    return [Button(label, url=url)]


def _back() -> List[Button]:
    return [Button(T.BACK, "menu")]


class Flow:
    """Один экземпляр на мессенджер. channel: tg или max (попадает в источник заявки). notify вызывается при новой заявке."""

    def __init__(self, store: Store, notify: Optional[Callable[[Application], None]] = None,
                 policy_url: str = "", channel: str = "tg", now: Callable[[], float] = time.time):
        self.store = store
        self.notify = notify or (lambda app: None)
        self.policy_url = policy_url or T.URL_POLICY
        self.channel = channel
        self.now = now
        self._pending_source: Dict[int, str] = {}

    # ---- входы ----

    def start(self, user: User, payload: str = "") -> List[Reply]:
        self._pending_source[user.id] = self._clean_source(payload)
        profile = self.store.get(user.id)
        if profile is not None and profile.state != ST_IDLE:
            profile.state = ST_IDLE
            self.store.save(profile)
        return [self._menu(T.WELCOME)]

    def button(self, user: User, data: str) -> List[Reply]:
        if data == "menu":
            return [self._menu("Выберите пункт:")]
        if data == "m:bar":
            return [Reply(T.BARABASHKA, [_link(T.BTN_DOWNLOAD_PAGE, T.URL_DOWNLOAD),
                                         _link(T.BTN_BARABASHKA_PAGE, T.URL_BARABASHKA), _back()])]
        if data == "m:axel":
            return [Reply(T.AXEL, [_link(T.BTN_AXEL_PAGE, T.URL_AXEL), _back()])]
        if data == "m:dl":
            return [Reply(T.DOWNLOAD, [_link(T.BTN_DOWNLOAD_PAGE, T.URL_DOWNLOAD), _back()])]
        if data == "m:price":
            return [Reply(T.PRICE, [_link(T.BTN_REFUND, T.URL_REFUND), _back()])]
        if data == "m:priv":
            return self.privacy()
        if data == "m:app":
            return self._ask_or_consent(user)
        if data == "ok":
            return self._consent(user)
        if data == "no":
            self._pending_source.pop(user.id, None)
            return [self._menu(T.DECLINED)]
        if data == "del":
            return self.delete(user)
        return [self._menu(T.IDLE)]

    def text(self, user: User, text: str) -> List[Reply]:
        profile = self.store.get(user.id)
        text = (text or "").strip()
        if profile is None or not profile.consent or profile.state == ST_IDLE or not text:
            return [self._menu(T.IDLE)]
        profile.username = user.username or profile.username
        if profile.state == ST_TASK:
            profile.task = text[:2000]
            if user.username:
                return self._finish(profile, contact="@" + user.username)
            profile.state = ST_CONTACT
            self.store.save(profile)
            return [Reply(T.ASK_CONTACT)]
        if profile.state == ST_CONTACT:
            return self._finish(profile, contact=text[:300])
        return [self._menu(T.IDLE)]

    def delete(self, user: User) -> List[Reply]:
        self._pending_source.pop(user.id, None)
        return [Reply(T.DELETED if self.store.delete(user.id) else T.NOTHING_TO_DELETE)]

    def privacy(self) -> List[Reply]:
        return [Reply(T.POLICY_TEXT, [_link(T.BTN_POLICY, self.policy_url), [Button(T.BTN_DELETE, "del")], _back()])]

    # ---- внутреннее ----

    @staticmethod
    def _menu(text: str) -> Reply:
        return Reply(text, [[Button(label, data)] for label, data in T.MENU])

    def _ask_or_consent(self, user: User) -> List[Reply]:
        profile = self.store.get(user.id)
        if profile is not None and profile.consent:
            return self._ask_task(profile, user)
        rows = [_link(T.BTN_POLICY, self.policy_url), [Button(T.BTN_AGREE, "ok")], [Button(T.BTN_NOT_NOW, "no")]]
        return [Reply(T.CONSENT, rows)]

    def _consent(self, user: User) -> List[Reply]:
        profile = self.store.get(user.id) or Profile(uid=user.id, created_at=self.now())
        profile.username = user.username
        profile.consent = True
        profile.source = "%s/%s" % (self.channel, self._pending_source.pop(user.id, "direct"))
        return self._ask_task(profile, user)

    def _ask_task(self, profile: Profile, user: User) -> List[Reply]:
        profile.username = user.username or profile.username
        profile.tag = "question"
        profile.state = ST_TASK
        profile.task = ""
        self.store.save(profile)
        return [Reply(T.ASK_TASK)]

    def _finish(self, profile: Profile, contact: str) -> List[Reply]:
        profile.state = ST_IDLE
        self.store.save(profile)
        app = Application(uid=profile.uid, username=profile.username, kind="question", tag=profile.tag,
                          source=profile.source, task=profile.task, contact=contact, created_at=self.now())
        self.store.add_application(app)
        try:
            self.notify(app)
        except Exception:   # письмо не ушло: заявка сохранена, человеку об этом знать незачем
            pass
        return [Reply(T.APPLICATION_OK, [[Button(T.BACK, "menu")]])]

    @staticmethod
    def _clean_source(payload: str) -> str:
        payload = (payload or "").strip()
        return payload[:40] if payload and all(c.isalnum() or c in "_-" for c in payload) else "direct"
