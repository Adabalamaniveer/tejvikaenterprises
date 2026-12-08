"""New-order alerts: Telegram message and Google Sheet row for the shop, email to the shop and the customer,
and WhatsApp messages sent automatically.

WhatsApp uses Meta's WhatsApp Cloud API when WHATSAPP_TOKEN and WHATSAPP_PHONE_NUMBER_ID are set
(alert to the shop, plus an optional confirmation to the customer); otherwise CallMeBot if configured.

Alerts are sent in a background thread so a slow email or WhatsApp service never delays or breaks checkout.
"""
import json
import logging
import os
import threading
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import connections
from django.utils import timezone

logger = logging.getLogger(__name__)


def rupees(amount):
    text = f"{amount:,.2f}"
    return f"₹{text.removesuffix('.00')}"


def order_summary(order):
    lines = [f"{item.quantity} × {item.product_name}{f' ({item.net_weight})' if item.net_weight else ''} = {rupees(item.line_total)}"
             for item in order.items.all()]
    lines.append(f"Delivery: {rupees(order.delivery_charge) if order.delivery_charge else 'Free'}")
    lines.append(f"Total: {rupees(order.total)} ({order.get_payment_status_display()})")
    return "\n".join(lines)


def shop_alert_text(order):
    lines = [f"New order {order.number}", "", order_summary(order), "",
             f"Customer: {order.name}", f"Phone: {order.phone}"]
    if order.email:
        lines.append(f"Email: {order.email}")
    lines.append(f"Address: {order.address}, {order.city} - {order.pincode}")
    if order.notes:
        lines.append(f"Notes: {order.notes}")
    return "\n".join(lines)


def customer_email_text(order, site):
    contact = " or ".join(x for x in [site.phone, site.email] if x)
    lines = [f"Hi {order.name},", "", f"Thank you for your order! Your order number is {order.number}.", "",
             order_summary(order), "", f"Delivery address: {order.address}, {order.city} - {order.pincode}", "",
             f"We'll call you on {order.phone} to confirm delivery."]
    if contact:
        lines.append(f"Questions? Contact us on {contact}.")
    lines += ["", site.company_name, site.tagline]
    return "\n".join(lines)


def one_line(text, limit=500):
    """WhatsApp template values can't contain line breaks or long runs of spaces."""
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def items_line(order):
    return ", ".join(f"{item.quantity} × {item.product_name}" for item in order.items.all())


def send_whatsapp_template(to, template, values):
    """Send an approved WhatsApp message template through Meta's Cloud API."""
    version = os.environ.get("WHATSAPP_API_VERSION", "v26.0")
    url = f"https://graph.facebook.com/{version}/{os.environ['WHATSAPP_PHONE_NUMBER_ID']}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "template",
        "template": {
            "name": template,
            "language": {"code": os.environ.get("WHATSAPP_TEMPLATE_LANGUAGE", "en")},
            "components": [{"type": "body", "parameters": [{"type": "text", "text": one_line(v)} for v in values]}],
        },
    }
    request = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={
        "Authorization": f"Bearer {os.environ['WHATSAPP_TOKEN']}", "Content-Type": "application/json"})
    urllib.request.urlopen(request, timeout=20).close()


def whatsapp_jobs(order, alert):
    if not (os.environ.get("WHATSAPP_TOKEN") and os.environ.get("WHATSAPP_PHONE_NUMBER_ID")):
        return [("shop WhatsApp (CallMeBot)", lambda: send_whatsapp(alert))]
    jobs = []
    if shop := os.environ.get("WHATSAPP_ALERT_TO"):
        values = [order.number, rupees(order.total), order.name, order.phone, items_line(order),
                  f"{order.address}, {order.city} - {order.pincode}"]
        jobs.append(("shop WhatsApp", lambda v=values: send_whatsapp_template(shop, "new_order_alert", v)))
    if os.environ.get("WHATSAPP_CUSTOMER_CONFIRMATION") == "1" and order.whatsapp_number:
        values = [order.name, order.number, rupees(order.total)]
        jobs.append(("customer WhatsApp", lambda v=values: send_whatsapp_template(order.whatsapp_number, "order_confirmation", v)))
    return jobs


def send_whatsapp(text):
    """Send a WhatsApp message to the shop owner through CallMeBot (free, owner's own number only)."""
    phone, api_key = os.environ.get("CALLMEBOT_PHONE"), os.environ.get("CALLMEBOT_API_KEY")
    if not (phone and api_key):
        return
    query = urllib.parse.urlencode({"phone": phone, "text": text, "apikey": api_key})
    urllib.request.urlopen(f"https://api.callmebot.com/whatsapp.php?{query}", timeout=20).close()


def post_json(url, payload, headers=None):
    request = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read().decode(errors="replace")


def telegram_token():
    """The bot token from @BotFather, forgiving stray spaces/quotes or a pasted "bot" prefix."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip().strip("\"'")
    return token.removeprefix("bot")


def telegram_jobs(alert):
    """One message per chat in TELEGRAM_CHAT_IDS (comma-separated), sent by the shop's Telegram bot."""
    token = telegram_token()
    chat_ids = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_IDS", "").split(",") if c.strip()]
    if not token:
        return []
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    return [(f"Telegram to {chat_id}", lambda chat_id=chat_id: post_json(url, {"chat_id": chat_id, "text": f"🛒 {alert}"}))
            for chat_id in chat_ids]


# Column titles used when the sheet is blank. If the sheet already has its own table (e.g. a tracker template),
# the Apps Script matches these fields to its columns by title instead (see google_sheet_orders.gs).
SHEET_HEADERS = ["Order ID", "Order Date", "Customer Name", "Phone Number", "Email Address", "Shipping Address",
                 "Product / Item Name", "Variant / SKU", "Quantity", "Unit Price", "Shipping Fee", "Total Amount",
                 "Payment Method", "Payment Status", "Order Status", "Notes"]


def sheet_text(value):
    """Stop customer-typed text like "=..." or "+91..." being treated as a spreadsheet formula."""
    return f"'{value}" if value[:1] in ("=", "+", "-", "@") else value


def sheet_fields(order):
    items = list(order.items.all())
    fields = {
        "Order ID": order.number,
        "Order Date": timezone.localtime(order.created_at).strftime("%Y-%m-%d %H:%M"),
        "Customer Name": order.name,
        "Phone Number": order.phone,
        "Email Address": order.email,
        "Shipping Address": f"{order.address}, {order.city} - {order.pincode}",
        "City": order.city,
        "Pincode": order.pincode,
        "Product / Item Name": ", ".join(f"{item.quantity} × {item.product_name}" for item in items),
        "Variant / SKU": ", ".join(item.net_weight for item in items if item.net_weight),
        "Quantity": sum(item.quantity for item in items),
        "Unit Price": float(items[0].price) if len(items) == 1 else "",
        "Subtotal": float(order.subtotal),
        "Shipping Fee": float(order.delivery_charge),
        "Discount": 0,
        "Total Amount": float(order.total),
        "Payment Method": order.payment_method,
        "Payment Status": "Paid" if order.payment_status == order.Payment.PAID else "Unpaid",
        "Order Status": "New",
        "Notes": order.notes,
    }
    return {k: sheet_text(v) if isinstance(v, str) else v for k, v in fields.items()}


def send_to_sheet(fields):
    """Add an order to the shop's Google Sheet through its Apps Script web app (see google_sheet_orders.gs)."""
    reply = post_json(os.environ["GOOGLE_SHEET_URL"], {"secret": os.environ.get("GOOGLE_SHEET_SECRET", ""),
                                                       "headers": SHEET_HEADERS, "fields": fields})
    if reply.strip() != "ok":
        raise RuntimeError(f"Google Sheet script replied: {reply[:200]}")


def describe_error(error):
    if isinstance(error, urllib.error.HTTPError):
        return f"HTTP {error.code}: {error.read().decode(errors='replace')[:200]}"
    return f"{type(error).__name__}: {error}"[:250]


def _send_all(jobs, order_id=None):
    """Send each alert; record the outcome on the order so it can be checked in the admin."""
    from .models import Order

    results = []
    for description, job in jobs:
        try:
            job()
            results.append(f"✅ {description}: sent")
        except Exception as error:
            logger.exception("Order alert failed: %s", description)
            results.append(f"❌ {description}: {describe_error(error)}")
    if order_id:
        log = "\n".join(results) or "No alerts are set up (no Telegram, Google Sheet, email or WhatsApp settings in Render)."
        Order.objects.filter(pk=order_id).update(alert_log=f"{timezone.localtime():%d %b %Y %H:%M}\n{log}")


def run_in_background(jobs, order_id=None):
    def send():
        try:
            _send_all(jobs, order_id)
        finally:
            connections.close_all()  # this thread opened its own database connection

    threading.Thread(target=send, daemon=True).start()


def notify_new_order(order, site):
    """Build all messages now (while the database is available), then send them in the background."""
    jobs = []
    alert = shop_alert_text(order)
    jobs += telegram_jobs(alert)
    if os.environ.get("GOOGLE_SHEET_URL"):
        jobs.append(("Google Sheet", lambda fields=sheet_fields(order): send_to_sheet(fields)))
    if shop_email := site.order_alert_email or site.email:
        message = EmailMessage(f"New order {order.number} – {rupees(order.total)}", alert, settings.DEFAULT_FROM_EMAIL,
                               [shop_email], reply_to=[order.email] if order.email else None)
        jobs.append(("shop email", message.send))
    if order.email:
        message = EmailMessage(f"Your {site.company_name} order {order.number}", customer_email_text(order, site),
                               settings.DEFAULT_FROM_EMAIL, [order.email], reply_to=[site.email] if site.email else None)
        jobs.append(("customer email", message.send))
    jobs += whatsapp_jobs(order, alert)
    run_in_background(jobs, order.pk)


def test_alert_channels(site):
    """Send a test through every alert channel right now and report what happened (used by the admin button).

    Returns (channel, ok, detail) tuples; ok is None when a channel isn't set up.
    """
    results = []

    def attempt(channel, send):
        try:
            send()
            results.append((channel, True, "sent"))
        except Exception as error:
            results.append((channel, False, describe_error(error)))

    text = f"✅ Test alert from the {site.company_name} website – order alerts are working."
    token = telegram_token()
    chat_ids = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_IDS", "").split(",") if c.strip()]
    if not token:
        results.append(("Telegram", None, "not set up – TELEGRAM_BOT_TOKEN is missing in Render"))
    elif not chat_ids:
        results.append(("Telegram", False, "TELEGRAM_CHAT_IDS is missing in Render"))
    for chat_id in chat_ids if token else []:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        attempt(f"Telegram ({chat_id})", lambda chat_id=chat_id: post_json(url, {"chat_id": chat_id, "text": text}))

    if os.environ.get("GOOGLE_SHEET_URL"):
        fields = {"Order ID": "TEST", "Order Date": timezone.localtime().strftime("%Y-%m-%d %H:%M"),
                  "Customer Name": "Test alert – delete this row"}
        attempt("Google Sheet", lambda: send_to_sheet(fields))
    else:
        results.append(("Google Sheet", None, "not set up – GOOGLE_SHEET_URL is missing in Render"))

    shop_email = site.order_alert_email or site.email
    if not shop_email:
        results.append(("Email", None, "not set up – add an email in Site settings"))
    elif not settings.BREVO_API_KEY:
        results.append(("Email", None, "not set up – BREVO_API_KEY is missing in Render"))
    else:
        attempt(f"Email ({shop_email})", lambda: EmailMessage("Test alert", text, settings.DEFAULT_FROM_EMAIL, [shop_email]).send())

    if os.environ.get("WHATSAPP_TOKEN") and os.environ.get("WHATSAPP_PHONE_NUMBER_ID") and os.environ.get("WHATSAPP_ALERT_TO"):
        values = ["TEST", "₹0", "Test customer", "-", "Test alert", "-"]
        attempt("WhatsApp", lambda: send_whatsapp_template(os.environ["WHATSAPP_ALERT_TO"], "new_order_alert", values))
    return results
