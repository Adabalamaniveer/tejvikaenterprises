"""Razorpay online payments (UPI, cards, net banking, wallets), talking to Razorpay's REST API directly.

Set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET (test keys first, live keys after Razorpay activates the account).
RAZORPAY_WEBHOOK_SECRET is optional but recommended: it confirms payments even if the customer closes the
browser before returning to the site.
"""
import base64
import hashlib
import hmac
import json
import os
import urllib.request

API = "https://api.razorpay.com/v1"


def key_id():
    return os.environ.get("RAZORPAY_KEY_ID", "").strip()


def enabled():
    return bool(key_id() and os.environ.get("RAZORPAY_KEY_SECRET", "").strip())


def create_order(amount_rupees, receipt, notes=None):
    """Create a Razorpay order for the amount and return its id (e.g. "order_Nx...")."""
    payload = {"amount": int(round(amount_rupees * 100)), "currency": "INR", "receipt": receipt, "notes": notes or {}}
    credentials = base64.b64encode(f"{key_id()}:{os.environ['RAZORPAY_KEY_SECRET'].strip()}".encode()).decode()
    request = urllib.request.Request(f"{API}/orders", data=json.dumps(payload).encode(), headers={
        "Authorization": f"Basic {credentials}", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read())["id"]


def _matches(message, signature, secret):
    expected = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return bool(signature) and hmac.compare_digest(expected, signature)


def payment_is_genuine(razorpay_order_id, razorpay_payment_id, signature):
    """Check the signature Razorpay's checkout returns, proving the payment is for this order."""
    message = f"{razorpay_order_id}|{razorpay_payment_id}".encode()
    return _matches(message, signature, os.environ.get("RAZORPAY_KEY_SECRET", "").strip())


def webhook_is_genuine(body, signature):
    secret = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "").strip()
    return bool(secret) and _matches(body, signature, secret)
