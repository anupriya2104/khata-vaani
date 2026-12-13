"""Supplier GSTIN: stored, checked (format + official check character), shown with a 'Verify GST' link."""
import pytest
from fastapi.testclient import TestClient

from app import accounts, ledger, main, supplier

GOOD = "27AAPFU0939F1ZV"


@pytest.fixture
def c():
    ledger.reset_demo()
    cl = TestClient(main.app)
    cl.post("/api/auth/demo")
    return cl


def test_valid_gstin_is_saved_upper_case(c):
    r = c.post("/api/suppliers", json={"name": "Gupta Wholesale", "gstin": GOOD.lower() + " "})
    assert r.status_code == 200 and r.json()["gstin"] == GOOD and r.json()["gst_ok"]
    assert any(s["gstin"] == GOOD and s["gst_ok"] for s in c.get("/api/suppliers").json()["suppliers"])


@pytest.mark.parametrize("bad", ["27AAPFU0939F1ZX", "27AAPFU0939F1Z", "ABCDEFGHIJKLMNO", "99AAPFU0939F1ZV1"])
def test_wrong_gstin_is_refused(c, bad):
    assert c.post("/api/suppliers", json={"name": "Bad Traders", "gstin": bad}).status_code == 422


def test_gstin_can_be_added_changed_and_removed(c):
    sid = c.post("/api/suppliers", json={"name": "Mehta Agencies"}).json()["id"]
    assert c.patch(f"/api/suppliers/{sid}", json={"gstin": GOOD}).json()["gstin"] == GOOD
    assert c.patch(f"/api/suppliers/{sid}", json={"phone": "9876543210"}).json()["gstin"] == GOOD   # kept
    assert c.patch(f"/api/suppliers/{sid}", json={"gstin": "27AAPFU0939F1ZX"}).status_code == 422
    assert c.patch(f"/api/suppliers/{sid}", json={"gstin": ""}).json()["gstin"] is None


def test_verify_link_goes_to_the_gst_portal_by_default(monkeypatch):
    monkeypatch.delenv("GST_VERIFY_URL", raising=False)
    assert accounts.gst_verify_url() == "https://services.gst.gov.in/services/searchtp"
    monkeypatch.setenv("GST_VERIFY_URL", "https://example.org/verify")
    assert accounts.gst_verify_url() == "https://example.org/verify"
