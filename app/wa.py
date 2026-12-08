"""WhatsApp links.

api.whatsapp.com/send, not wa.me: wa.me redirects there, and on desktop that redirect breaks emoji in the text
("Namaste Anu ji 🙏" arrived as "Namaste Anu ji �"). The same link opens the WhatsApp app on a phone.
"""
from urllib.parse import quote


def link(text: str, phone: str | None = None) -> str:
    """phone: a 10-digit Indian mobile number (91 is added), or None to pick the chat in WhatsApp."""
    to = f"phone=91{phone}&" if phone else ""
    return f"https://api.whatsapp.com/send?{to}text={quote(text)}"
