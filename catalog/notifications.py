"""New-order alerts: email to the shop and the customer, and a WhatsApp message to the shop.

Alerts are sent in a background thread so a slow email or WhatsApp service never delays or breaks checkout.
"""
import logging
import os
import threading
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.mail import EmailMessage

logger = logging.getLogger(__name__)


def rupees(amount):
    text = f"{amount:,.2f}"
    return f"₹{text.removesuffix('.00')}"


def order_summary(order):
    lines = [f"{item.quantity} × {item.product_name}{f' ({item.net_weight})' if item.net_weight else ''} = {rupees(item.line_total)}"
             for item in order.items.all()]
    lines.append(f"Delivery: {rupees(order.delivery_charge) if order.delivery_charge else 'Free'}")
    lines.append(f"Total: {rupees(order.total)} ({order.payment_method})")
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


def send_whatsapp(text):
    """Send a WhatsApp message to the shop owner through CallMeBot (free, owner's own number only)."""
    phone, api_key = os.environ.get("CALLMEBOT_PHONE"), os.environ.get("CALLMEBOT_API_KEY")
    if not (phone and api_key):
        return
    query = urllib.parse.urlencode({"phone": phone, "text": text, "apikey": api_key})
    urllib.request.urlopen(f"https://api.callmebot.com/whatsapp.php?{query}", timeout=20).close()


def _send_all(jobs):
    for description, job in jobs:
        try:
            job()
        except Exception:
            logger.exception("Order alert failed: %s", description)


def run_in_background(jobs):
    threading.Thread(target=_send_all, args=(jobs,), daemon=True).start()


def notify_new_order(order, site):
    """Build all messages now (while the database is available), then send them in the background."""
    jobs = []
    alert = shop_alert_text(order)
    if shop_email := site.order_alert_email or site.email:
        message = EmailMessage(f"New order {order.number} – {rupees(order.total)}", alert, settings.DEFAULT_FROM_EMAIL,
                               [shop_email], reply_to=[order.email] if order.email else None)
        jobs.append(("shop email", message.send))
    if order.email:
        message = EmailMessage(f"Your {site.company_name} order {order.number}", customer_email_text(order, site),
                               settings.DEFAULT_FROM_EMAIL, [order.email], reply_to=[site.email] if site.email else None)
        jobs.append(("customer email", message.send))
    jobs.append(("shop WhatsApp", lambda: send_whatsapp(alert)))
    run_in_background(jobs)
