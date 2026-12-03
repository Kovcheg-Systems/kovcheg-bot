from kovcheg_bot import texts as T
from kovcheg_bot.flow import Application, Flow, User
from kovcheg_bot.storage import MemoryStore, SqliteStore

U = User(1, "ivan")
NOUSER = User(2, "")


def make(store=None, channel="tg"):
    sent = []
    flow = Flow(store or MemoryStore(), notify=sent.append, policy_url="https://example.org/policy", channel=channel)
    return flow, sent


def labels(replies):
    return [b.label for r in replies for row in r.rows for b in row]


def urls(replies):
    return [b.url for r in replies for row in r.rows for b in row if b.url]


def test_start_shows_menu_and_saves_nothing():
    flow, _ = make()
    r = flow.start(U, "site")
    assert r[0].text == T.WELCOME
    assert [l for l, _ in T.MENU] == labels(r)
    assert flow.store.get(U.id) is None


def test_info_buttons_need_no_consent_and_link_to_site():
    flow, _ = make()
    assert T.BTN_DOWNLOAD_PAGE in labels(flow.button(U, "m:bar")) and T.URL_DOWNLOAD in urls(flow.button(U, "m:bar"))
    assert T.URL_AXEL in urls(flow.button(U, "m:axel"))
    assert T.URL_DOWNLOAD in urls(flow.button(U, "m:dl"))
    assert T.URL_REFUND in urls(flow.button(U, "m:price"))
    assert "349" in flow.button(U, "m:bar")[0].text and "299" in flow.button(U, "m:axel")[0].text
    assert flow.store.get(U.id) is None


def test_privacy_has_policy_and_delete():
    flow, _ = make()
    r = flow.button(U, "m:priv")
    assert "https://example.org/policy" in urls(r) and T.BTN_DELETE in labels(r)


def test_application_requires_consent_then_saves_and_notifies():
    flow, sent = make()
    flow.start(U, "post_vk")
    r = flow.button(U, "m:app")
    assert r[0].text == T.CONSENT and T.BTN_AGREE in labels(r)
    assert flow.store.get(U.id) is None
    assert flow.button(U, "ok")[0].text == T.ASK_TASK
    done = flow.text(U, "Как оплатить?")
    assert done[0].text == T.APPLICATION_OK
    assert len(sent) == 1
    a = sent[0]
    assert (a.kind, a.tag, a.source, a.contact, a.task) == ("question", "question", "tg/post_vk", "@ivan", "Как оплатить?")


def test_no_username_asks_contact():
    flow, sent = make()
    flow.start(NOUSER)
    flow.button(NOUSER, "m:app")
    flow.button(NOUSER, "ok")
    assert flow.text(NOUSER, "Нужна помощь")[0].text == T.ASK_CONTACT
    assert flow.text(NOUSER, "mail@example.org")[0].text == T.APPLICATION_OK
    assert sent[0].contact == "mail@example.org"


def test_decline_saves_nothing():
    flow, sent = make()
    flow.start(U)
    flow.button(U, "m:app")
    assert flow.button(U, "no")[0].text == T.DECLINED
    assert flow.store.get(U.id) is None and not sent


def test_repeat_application_skips_consent():
    flow, sent = make()
    flow.start(U)
    flow.button(U, "m:app"); flow.button(U, "ok"); flow.text(U, "первый")
    assert flow.button(U, "m:app")[0].text == T.ASK_TASK
    flow.text(U, "второй")
    assert [a.task for a in sent] == ["первый", "второй"]


def test_channel_goes_to_source():
    flow, sent = make(channel="max")
    flow.start(U, "bad payload!")
    flow.button(U, "m:app"); flow.button(U, "ok"); flow.text(U, "вопрос")
    assert sent[0].source == "max/direct"


def test_delete_removes_everything():
    flow, _ = make()
    flow.start(U)
    flow.button(U, "m:app"); flow.button(U, "ok"); flow.text(U, "вопрос")
    assert flow.delete(U)[0].text == T.DELETED
    assert flow.store.get(U.id) is None and flow.store.recent_applications(5) == []
    assert flow.delete(U)[0].text == T.NOTHING_TO_DELETE


def test_stray_text_and_unknown_button_show_menu():
    flow, _ = make()
    assert flow.text(U, "привет")[0].text == T.IDLE
    assert flow.button(U, "zzz")[0].text == T.IDLE


def test_notify_failure_does_not_break_flow():
    def boom(app):
        raise RuntimeError("smtp")
    flow = Flow(MemoryStore(), notify=boom)
    flow.start(U); flow.button(U, "m:app"); flow.button(U, "ok")
    assert flow.text(U, "вопрос")[0].text == T.APPLICATION_OK
    assert len(flow.store.recent_applications(5)) == 1


def test_sqlite_store_roundtrip(tmp_path):
    flow, sent = make(SqliteStore(str(tmp_path / "b.db")))
    flow.start(U, "site")
    flow.button(U, "m:app"); flow.button(U, "ok"); flow.text(U, "вопрос")
    assert flow.store.get(U.id).consent is True
    assert flow.store.recent_applications(5)[0].task == "вопрос"
    assert flow.delete(U)[0].text == T.DELETED


def test_all_site_links_are_https_kovcheg():
    for u in (T.URL_DOWNLOAD, T.URL_BARABASHKA, T.URL_AXEL, T.URL_REFUND, T.URL_POLICY, T.URL_OFFER_AXEL):
        assert u.startswith("https://kovcheg-systems.ru/")


def test_mail_message_has_key_fields():
    from kovcheg_bot.config import Config
    from kovcheg_bot.mailer import build_message
    cfg = Config(token="x", mail_to="to@example.org", mail_from="from@example.org")
    msg = build_message(Application(1, "ivan", "question", "question", "max/post", "Нужен API", "@ivan", 0.0), cfg)
    body = msg.get_content()
    assert "Вопрос" in msg["Subject"] and "Нужен API" in body and "@ivan" in body and "max" in body


def test_db_per_channel():
    from kovcheg_bot.config import Config
    cfg = Config(token="x", db_path="/data/bot.db")
    assert cfg.db_for("tg") == "/data/bot.db" and cfg.db_for("max") == "/data/bot-max.db"
