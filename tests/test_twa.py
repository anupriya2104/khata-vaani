"""Android app via PWABuilder: the logged-out start page offers the manifest, and assetlinks comes from the env."""
import json

from fastapi.testclient import TestClient

from app.main import app


def test_login_page_offers_the_app():
    c = TestClient(app)
    page = c.get("/", follow_redirects=True)
    assert 'rel="manifest" href="/manifest.webmanifest"' in page.text and 'register("/sw.js")' in page.text
    m = c.get("/manifest.webmanifest").json()
    assert m["short_name"] == "Khata Vaani" and m["display"] == "standalone"
    assert c.get("/sw.js").status_code == 200


def test_assetlinks_from_env(monkeypatch):
    c = TestClient(app)
    monkeypatch.delenv("ASSETLINKS_JSON", raising=False)
    assert c.get("/.well-known/assetlinks.json").status_code == 404
    links = [{"relation": ["delegate_permission/common.handle_all_urls"],
              "target": {"namespace": "android_app", "package_name": "com.khatavaani.app",
                         "sha256_cert_fingerprints": ["AB:CD"]}}]
    monkeypatch.setenv("ASSETLINKS_JSON", json.dumps(links))
    r = c.get("/.well-known/assetlinks.json")
    assert r.status_code == 200 and r.json() == links and r.headers["content-type"].startswith("application/json")
