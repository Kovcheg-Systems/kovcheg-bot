import asyncio

import pytest

from kovcheg_bot import texts as T
from kovcheg_bot.config import Config
from kovcheg_bot.flow import Flow
from kovcheg_bot.ids import max_uid, platform_of, raw_id
from kovcheg_bot.max_app import Handlers, split_command
from kovcheg_bot.storage import MemoryStore


def make(admin=0):
    sent = []

    async def send(user_id, replies):
        sent.append((user_id, list(replies)))

    cfg = Config(max_token="x", max_admin_id=admin, policy_url="https://example.org/p")
    store = MemoryStore()
    mails = []
    flow = Flow(store, notify=mails.append, policy_url=cfg.policy_url)
    return Handlers(cfg, send, store=store, flow=flow), sent, store, mails


def run(coro):
    return asyncio.run(coro)


def labels(sent):
    return [b.label for _, replies in sent for r in replies for row in r.rows for b in row]


def test_ids_do_not_collide_with_telegram():
    assert max_uid(5) == -5 and raw_id(-5) == 5 and raw_id(5) == 5
    assert platform_of(-5) == "MAX" and platform_of(5) == "Telegram"


def test_split_command():
    assert split_command("/start site_docs") == ("start", "site_docs")
    assert split_command("/Stats@kovcheg_bot") == ("stats", "")
    assert split_command("привет") == (None, "привет")


def test_bot_started_asks_consent_and_saves_nothing():
    h, sent, store, _ = make()
    run(h.on_bot_started(10, "ivan", "site_barabashka"))
    assert T.CONSENT_BUTTON in labels(sent) and store.profiles == {}
    assert sent[0][0] == 10  # ответ уходит на настоящий id MAX


def test_full_application_flow_in_max():
    h, sent, store, mails = make()
    run(h.on_bot_started(10, "ivan", "site_docs"))
    run(h.on_button(10, "ivan", "ok"))
    run(h.on_button(10, "ivan", "seg:biz"))
    run(h.on_button(10, "ivan", "p:gateway" if "gateway" in T.PRODUCTS else "p:" + T.BIZ_PRODUCTS[0]))
    assert -10 in store.profiles and store.profiles[-10].consent
    run(h.on_button(10, "ivan", "f:call"))
    assert len(mails) == 1 and mails[0].uid == -10 and mails[0].contact == "@ivan"


def test_text_without_username_asks_contact():
    h, sent, store, mails = make()
    run(h.on_button(11, None, "ok"))           # без /start согласие не сохраняется
    run(h.on_bot_started(11, None, ""))
    run(h.on_button(11, None, "ok"))
    run(h.on_button(11, None, "seg:biz"))
    run(h.on_button(11, None, "p:" + T.BIZ_PRODUCTS[0]))
    run(h.on_button(11, None, "a:%s:0" % T.BIZ_PRODUCTS[0]))
    run(h.on_button(11, None, "f:order"))
    run(h.on_text(11, None, "Нужен шлюз для CRM"))
    run(h.on_text(11, None, "mail@example.org"))
    assert mails and mails[0].contact == "mail@example.org"


def test_delete_removes_data():
    h, sent, store, _ = make()
    run(h.on_bot_started(12, "a", ""))
    run(h.on_button(12, "a", "ok"))
    assert -12 in store.profiles
    run(h.on_text(12, "a", "/delete"))
    assert -12 not in store.profiles


def test_admin_commands_only_for_admin():
    h, sent, store, _ = make(admin=99)
    run(h.on_text(5, "x", "/stats"))
    run(h.on_text(5, "x", "/apps"))
    assert sent == []
    run(h.on_text(99, "boss", "/stats"))
    run(h.on_text(99, "boss", "/apps"))
    assert len(sent) == 2 and sent[0][0] == 99


def test_free_text_without_state_shows_menu():
    h, sent, *_ = make()
    run(h.on_text(7, "x", "привет"))
    assert T.MENU_BUTTON in labels(sent)


def test_keyboard_format():
    pytest.importorskip("maxapi")
    from kovcheg_bot.flow import Button, Reply
    from kovcheg_bot.max_app import keyboard
    assert keyboard(Reply("x")) is None
    kb = keyboard(Reply("x", [[Button("Согласен", "ok")], [Button("Политика", url="https://example.org")]]))
    data = kb.model_dump(mode="json", exclude_none=True)
    assert data["type"] == "inline_keyboard"
    rows = data["payload"]["buttons"]
    assert rows[0][0]["type"] == "callback" and rows[0][0]["payload"] == "ok" and rows[0][0]["text"] == "Согласен"
    assert rows[1][0]["type"] == "link" and rows[1][0]["url"] == "https://example.org"


def test_button_labels_fit_max_limits():
    # Ограничения MAX на подписи кнопок не подтверждены документацией; держим подписи короткими на всякий случай.
    labs = [T.CONSENT_BUTTON, T.DECLINE_BUTTON, T.POLICY_BUTTON, T.MENU_BUTTON, T.WHO_HUMAN, T.WHO_BIZ,
            T.FINAL_CALL, T.FINAL_CHAT, T.FINAL_ORDER, T.FINAL_WAIT]
    labs += [v[0] for v in T.PRODUCTS.values()] + [o for v in T.PRODUCTS.values() for o in v[4]]
    assert all(len(x) <= 128 for x in labs)


def test_myid_command_tells_own_id():
    h, sent, *_ = make()
    run(h.on_text(4242, "x", "/myid"))
    assert "4242" in sent[0][1][0].text


def test_config_survives_non_numeric_admin_id(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MAX_BOT_TOKEN", "x")
    monkeypatch.setenv("ADMIN_ID", "@some_bot")
    monkeypatch.setenv("MAX_ADMIN_ID", "id123_bot")
    cfg = Config.from_env()
    assert cfg.admin_id == 0 and cfg.max_admin_id == 0
