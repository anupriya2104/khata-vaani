"""Moving around the app by voice."""
import pytest

from app import dialog, ledger


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


@pytest.mark.parametrize("lang,said,tab", [("hi", "स्टॉक दिखाओ", "stock"), ("en", "open stock", "stock"),
                                           ("en", "show suppliers", "supplier"), ("hi", "बही खोलो", "bahi"),
                                           ("en", "show ledger", "bahi"), ("mr", "स्टॉक दाखवा", "stock")])
def test_tabs_by_voice(lang, said, tab):
    assert dialog.handle("n", said, reply_lang=lang)["action"] == {"type": "show_tab", "tab": tab, "nav": True}


def test_settings_and_customer_and_help():
    assert dialog.handle("n", "सेटिंग खोलो")["action"] == {"type": "open_settings"}
    a = dialog.handle("n", "रमेश का खाता खोलो")["action"]
    assert a["type"] == "open_customer"
    assert "Ramesh 50 on credit" in dialog.handle("n", "what can you do", reply_lang="en")["reply"]["text"]


@pytest.mark.parametrize("said", ["एंट्री हटाओ", "रमेश को 50 उधार", "मैगी कितनी बची है", "show me 2 maggi"])
def test_not_navigation(said):
    a = dialog.handle("n", said)["action"] or {}
    assert a.get("type") not in ("open_settings", "open_customer") and not a.get("nav")
