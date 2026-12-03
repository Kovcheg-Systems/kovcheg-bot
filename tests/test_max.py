from kovcheg_bot.flow import Button, Flow, Reply
from kovcheg_bot.max_app import dispatch, parse_update, to_max_message
from kovcheg_bot.storage import MemoryStore


def test_to_max_message_buttons():
    body = to_max_message(Reply("т", [[Button("Меню", "menu")], [Button("Сайт", url="https://x.ru")]]))
    kb = body["attachments"][0]
    assert kb["type"] == "inline_keyboard"
    assert kb["payload"]["buttons"][0][0] == {"type": "callback", "text": "Меню", "payload": "menu"}
    assert kb["payload"]["buttons"][1][0] == {"type": "link", "text": "Сайт", "url": "https://x.ru"}
    assert "attachments" not in to_max_message(Reply("без кнопок"))


def test_parse_events():
    u = {"user_id": 7, "username": "ivan"}
    assert parse_update({"update_type": "bot_started", "user": u, "payload": "vk"})[0:3] == ("start", parse_update({"update_type": "bot_started", "user": u})[1], "vk")
    cb = parse_update({"update_type": "message_callback", "callback": {"callback_id": "c1", "payload": "m:bar", "user": u}})
    assert (cb[0], cb[2], cb[3], cb[1].id) == ("button", "m:bar", "c1", 7)
    t = parse_update({"update_type": "message_created", "message": {"sender": u, "body": {"text": " привет "}}})
    assert (t[0], t[2]) == ("text", "привет")
    assert parse_update({"update_type": "message_created", "message": {"sender": u, "body": {"text": "/start x1"}}})[0:3:2] == ("start", "x1")
    assert parse_update({"update_type": "message_created", "message": {"sender": u, "body": {"text": "/delete"}}})[0] == "delete"
    assert parse_update({"update_type": "other"}) is None
    assert parse_update({"update_type": "message_created", "message": {"body": {"text": "a"}}}) is None


def test_dispatch_end_to_end():
    flow = Flow(MemoryStore(), channel="max")
    u = {"user_id": 7, "username": "ivan"}
    r = dispatch(flow, parse_update({"update_type": "bot_started", "user": u, "payload": "vk"}))
    assert r[0].rows
    dispatch(flow, parse_update({"update_type": "message_callback", "callback": {"callback_id": "c", "payload": "m:app", "user": u}}))
    dispatch(flow, parse_update({"update_type": "message_callback", "callback": {"callback_id": "c", "payload": "ok", "user": u}}))
    dispatch(flow, parse_update({"update_type": "message_created", "message": {"sender": u, "body": {"text": "вопрос"}}}))
    assert flow.store.recent_applications(1)[0].source == "max/vk"
