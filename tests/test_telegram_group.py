from kovcheg_bot.telegram_app import is_addressed


def test_mention_and_reply():
    assert is_addressed("привет, @KovchegSystem_bot подскажи", "KovchegSystem_bot", False)
    assert is_addressed("а как?", "KovchegSystem_bot", True)


def test_ordinary_message_ignored():
    assert not is_addressed("всем привет", "KovchegSystem_bot", False)
    assert not is_addressed("", "KovchegSystem_bot", False)
    assert not is_addressed("@kto-to", "", False)
