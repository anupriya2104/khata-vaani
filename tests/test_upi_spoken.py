""""UPI" said aloud: Chrome writes it spelled out or as a near word; the bill's payment question still gets it."""
import pytest

from app import dialog, ledger
from app.lexicon import fix_stt


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


@pytest.mark.parametrize("said", ["UPI", "U.P.I.", "u p i", "you pay", "UBI", "by UPI", "Google Pay", "phone pe",
                                  "यू पी आई"])
def test_upi_answer(said):
    for t in ["2 Maggi 28 rupees", "done", said]:
        r = dialog.handle("upi", fix_stt(t), reply_lang="en")
    assert "by UPI" in r["reply"]["text"]


@pytest.mark.parametrize("said", ["Ramesh paid 500", "you pay 500", "Anup is here", "UP se maal aaya"])
def test_other_sentences_untouched(said):
    assert fix_stt(said) == said
