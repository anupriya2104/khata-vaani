"""WhatsApp links keep emoji: api.whatsapp.com/send (wa.me's redirect showed "🙏" as "�" on desktop)."""
from urllib.parse import parse_qs, urlparse

from app.wa import link


def test_link_with_and_without_a_number():
    u = link("Namaste Anu ji 🙏 ₹230 बाकी", "9876543210")
    q = parse_qs(urlparse(u).query)
    assert u.startswith("https://api.whatsapp.com/send?") and q["phone"] == ["919876543210"]
    assert q["text"] == ["Namaste Anu ji 🙏 ₹230 बाकी"]
    assert "phone=" not in link("hi") and parse_qs(urlparse(link("ok 🙏")).query)["text"] == ["ok 🙏"]
