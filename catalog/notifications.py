"""New-order alerts: Telegram message and Google Sheet row for the shop, email to the shop and the customer,
and WhatsApp messages sent automatically.

WhatsApp uses Meta's WhatsApp Cloud API when WHATSAPP_TOKEN and WHATSAPP_PHONE_NUMBER_ID are set, with the
templates managed under "WhatsApp templates" in the admin; otherwise CallMeBot if configured.

Alerts are sent in a background thread so a slow email or WhatsApp service never delays or breaks checkout.
Every attempt is saved as a SentMessage ("Sent messages" in the admin) showing whether it worked.
"""
import json
import logging
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, NamedTuple

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import connections
from django.utils import timezone

logger = logging.getLogger(__name__)


class Job(NamedTuple):
    """One message to send: where it goes, what it says (for the Sent messages page) and how to send it."""
    channel: str
    recipient: str
    content: str
    send: Callable


def rupees(amount):
    text = f"{amount:,.2f}"
    return f"₹{text.removesuffix('.00')}"


def order_summary(order):
    lines = [f"{item.quantity} × {item.product_name}{f' ({item.net_weight})' if item.net_weight else ''} = {rupees(item.line_total)}"
             for item in order.items.all()]
    if order.discount:
        lines.append(f"Offer ({order.offer_title}): -{rupees(order.discount)}")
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


def send_whatsapp_template(to, template, values, language=None):
    """Send an approved WhatsApp message template through Meta's Cloud API."""
    url = f"{graph_url()}/{os.environ['WHATSAPP_PHONE_NUMBER_ID']}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "template",
        "template": {
            "name": template,
            "language": {"code": language or os.environ.get("WHATSAPP_TEMPLATE_LANGUAGE", "en")},
            "components": [{"type": "body", "parameters": [{"type": "text", "text": one_line(v)} for v in values]}],
        },
    }
    post_json(url, payload, {"Authorization": f"Bearer {os.environ['WHATSAPP_TOKEN']}"})


def graph_url():
    return f"https://graph.facebook.com/{os.environ.get('WHATSAPP_API_VERSION', 'v26.0')}"


def whatsapp_ready():
    return bool(os.environ.get("WHATSAPP_TOKEN") and os.environ.get("WHATSAPP_PHONE_NUMBER_ID"))


# Meta's template statuses → ours.
META_STATUSES = {"APPROVED": "approved", "REJECTED": "rejected", "PAUSED": "paused", "DISABLED": "paused"}


def meta_auth():
    return {"Authorization": f"Bearer {os.environ['WHATSAPP_TOKEN']}"}


def business_account_id():
    account = os.environ.get("WHATSAPP_BUSINESS_ACCOUNT_ID", "").strip()
    if not (account and os.environ.get("WHATSAPP_TOKEN")):
        raise RuntimeError("Add WHATSAPP_BUSINESS_ACCOUNT_ID and WHATSAPP_TOKEN in Render first.")
    return account


def submit_template(template):
    """Send the template's text to Meta for approval – a new template, or an edit of one Meta already has."""
    samples = sample_values(None)
    components = [{"type": "BODY", "text": template.meta_text()}]
    if names := template.placeholders():
        components[0]["example"] = {"body_text": [[samples[name] for name in names]]}
    if template.meta_id:
        post_json(f"{graph_url()}/{template.meta_id}", {"components": components}, meta_auth())
        status = "PENDING"
    else:
        reply = json.loads(post_json(f"{graph_url()}/{business_account_id()}/message_templates", {
            "name": template.name, "language": template.language, "category": "UTILITY", "components": components}, meta_auth()))
        template.meta_id, status = reply.get("id", ""), reply.get("status", "PENDING")
    template.submitted_body, template.meta_message = template.body, ""
    template.status = META_STATUSES.get(status, "pending")
    template.save()


def refresh_template(template):
    """Fetch the template's current status (and any rejection reason) from Meta."""
    query = urllib.parse.urlencode({"name": template.name, "fields": "id,name,language,status,rejected_reason"})
    request = urllib.request.Request(f"{graph_url()}/{business_account_id()}/message_templates?{query}", headers=meta_auth())
    with urllib.request.urlopen(request, timeout=20) as response:
        found = [t for t in json.load(response).get("data", []) if t.get("language") == template.language]
    if not found:
        raise RuntimeError(f"Meta has no template called {template.name} in this language – use “Submit to Meta”.")
    template.meta_id = found[0].get("id", "")
    template.status = META_STATUSES.get(found[0].get("status"), "pending")
    reason = found[0].get("rejected_reason") or ""
    template.meta_message = "" if reason in ("", "NONE") else f"Rejected: {reason}"
    if not template.submitted_body and template.status == "approved":
        template.submitted_body = template.body  # created at Meta by hand – assume the text matches
    template.save()


def template_values(order, site):
    """What each template placeholder ({order_number}, {total}, …) stands for in this order."""
    return {
        "order_number": order.number,
        "total": rupees(order.total),
        "customer_name": order.name,
        "phone": order.phone,
        "email": order.email,
        "items": items_line(order),
        "full_address": f"{order.address}, {order.city} - {order.pincode}",
        "city": order.city,
        "pincode": order.pincode,
        "payment": f"{order.payment_method} ({order.get_payment_status_display()})",
        "notes": order.notes,
        "company": site.company_name,
    }


def template_job(template, to, values):
    """A WhatsApp job filling the template's placeholders – in the order of the text Meta approved."""
    text = template.submitted_body or template.body
    params = [values.get(name) or "-" for name in template.placeholders(text)]  # Meta rejects empty values
    preview = template.PLACEHOLDER_RE.sub(lambda m: values.get(m.group(1)) or "-", text)
    return Job("WhatsApp", to, f"[{template.name}] {preview}",
               lambda: send_whatsapp_template(to, template.name, params, template.language))


def failing_job(channel, recipient, reason):
    def fail():
        raise RuntimeError(reason)
    return Job(channel, recipient, "", fail)


def active_template(purpose):
    from .models import WhatsAppTemplate

    return WhatsAppTemplate.objects.filter(purpose=purpose, is_active=True).first()


def whatsapp_jobs(order, alert, site):
    from .models import WhatsAppTemplate

    if not whatsapp_ready():
        if os.environ.get("CALLMEBOT_PHONE") and os.environ.get("CALLMEBOT_API_KEY"):
            return [Job("WhatsApp (CallMeBot)", os.environ["CALLMEBOT_PHONE"], alert, lambda: send_whatsapp(alert))]
        return []
    jobs, values = [], template_values(order, site)
    if shop := os.environ.get("WHATSAPP_ALERT_TO"):
        if template := active_template(WhatsAppTemplate.Purpose.SHOP_ALERT):
            jobs.append(template_job(template, shop, values))
        else:
            jobs.append(failing_job("WhatsApp", shop, "No WhatsApp template is ticked “use for orders” for shop alerts (Admin → WhatsApp templates)."))
    if order.whatsapp_number and (template := active_template(WhatsAppTemplate.Purpose.CUSTOMER)):
        jobs.append(template_job(template, order.whatsapp_number, values))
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
    text = f"🛒 {alert}"
    return [Job("Telegram", chat_id, text, lambda chat_id=chat_id: post_json(url, {"chat_id": chat_id, "text": text}))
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
        "Discount": float(order.discount),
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


def _send_all(jobs, order_id=None, is_test=False):
    """Send each message and save the outcome (Sent messages in the admin, plus a summary on the order).

    Returns (job, error) pairs; error is None when it was sent.
    """
    from .models import Order, SentMessage

    results = []
    for job in jobs:
        try:
            job.send()
            error = None
        except Exception as exc:
            logger.exception("Order alert failed: %s to %s", job.channel, job.recipient)
            error = describe_error(exc)
        results.append((job, error))
        SentMessage.objects.create(order_id=order_id, channel=job.channel, recipient=job.recipient, content=job.content,
                                   ok=error is None, error=error or "", is_test=is_test)
    if order_id:
        log = "\n".join(f"✅ {job.channel} to {job.recipient}: sent" if error is None else f"❌ {job.channel} to {job.recipient}: {error}"
                        for job, error in results)
        log = log or "No alerts are set up (no Telegram, Google Sheet, email or WhatsApp settings in Render)."
        Order.objects.filter(pk=order_id).update(alert_log=f"{timezone.localtime():%d %b %Y %H:%M}\n{log}")
    return results


def run_in_background(jobs, order_id=None):
    def send():
        try:
            _send_all(jobs, order_id)
        finally:
            connections.close_all()  # this thread opened its own database connection

    threading.Thread(target=send, daemon=True).start()


def notify_new_order(order, site):
    """Build all messages now (while the database is available), then send them in the background."""
    alert = shop_alert_text(order)
    jobs = telegram_jobs(alert)
    if os.environ.get("GOOGLE_SHEET_URL"):
        jobs.append(Job("Google Sheet", "Orders sheet", f"Row for order {order.number}",
                        lambda fields=sheet_fields(order): send_to_sheet(fields)))
    if shop_email := site.order_alert_email or site.email:
        message = EmailMessage(f"New order {order.number} – {rupees(order.total)}", alert, settings.DEFAULT_FROM_EMAIL,
                               [shop_email], reply_to=[order.email] if order.email else None)
        jobs.append(Job("Email", shop_email, f"{message.subject}\n\n{alert}", message.send))
    if order.email:
        message = EmailMessage(f"Your {site.company_name} order {order.number}", customer_email_text(order, site),
                               settings.DEFAULT_FROM_EMAIL, [order.email], reply_to=[site.email] if site.email else None)
        jobs.append(Job("Email", order.email, f"{message.subject}\n\n{message.body}", message.send))
    jobs += whatsapp_jobs(order, alert, site)
    run_in_background(jobs, order.pk)


# What the customer is told when the shop changes their order in the admin.
ORDER_UPDATES = {
    "paid": ("Payment received for order {number}",
             "We've received your payment of {total} for order {number}. Thank you! We'll pack your order and let you "
             "know when it's on its way."),
    "confirmed": ("Your order {number} is confirmed",
                  "Your order {number} is confirmed. We'll email you again when it's shipped."),
    "shipped": ("Your order {number} has been shipped",
                "Good news – your order {number} has been shipped and is on its way to:\n{address}"),
    "delivered": ("Your order {number} has been delivered",
                  "Your order {number} has been delivered. We hope you enjoy it! If anything isn't right, reply to "
                  "this email within 48 hours."),
    "cancelled": ("Your order {number} has been cancelled",
                  "Your order {number} has been cancelled. If you already paid, the full amount will be refunded to "
                  "your original payment method within 5–7 business days."),
}


def notify_order_update(order, site, event):
    """Email the customer that their order is paid / confirmed / shipped / delivered / cancelled (if they gave an email)."""
    if event not in ORDER_UPDATES or not order.email:
        return
    subject, text = (part.format(number=order.number, total=rupees(order.total),
                                 address=f"{order.address}, {order.city} - {order.pincode}") for part in ORDER_UPDATES[event])
    contact = " or ".join(x for x in [site.phone, site.email] if x)
    body = "\n".join([f"Hi {order.name},", "", text, "", order_summary(order), "",
                      *([f"Questions? Contact us on {contact}."] if contact else []), "", site.company_name, site.tagline])
    message = EmailMessage(subject, body, settings.DEFAULT_FROM_EMAIL, [order.email],
                           reply_to=[site.email] if site.email else None)
    run_in_background([Job("Email", order.email, f"{subject}\n\n{body}", message.send)], order.pk)


def sample_values(site):
    """Example values for every placeholder – used for test messages and the examples Meta asks for."""
    from .models import WhatsAppTemplate

    values = {name: sample for name, (_, sample) in WhatsAppTemplate.PLACEHOLDERS.items()}
    if site:
        values.update(order_number="TEST", company=site.company_name)
    return values


def test_alert_channels(site):
    """Send a test through every alert channel right now and report what happened (used by the admin button).

    Returns (channel, ok, detail) tuples; ok is None when a channel isn't set up.
    """
    from .models import WhatsAppTemplate

    not_set_up, jobs = [], []
    text = f"✅ Test alert from the {site.company_name} website – order alerts are working."
    token = telegram_token()
    chat_ids = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_IDS", "").split(",") if c.strip()]
    if not token:
        not_set_up.append(("Telegram", None, "not set up – TELEGRAM_BOT_TOKEN is missing in Render"))
    elif not chat_ids:
        not_set_up.append(("Telegram", False, "TELEGRAM_CHAT_IDS is missing in Render"))
    else:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        jobs += [Job("Telegram", chat_id, text, lambda chat_id=chat_id: post_json(url, {"chat_id": chat_id, "text": text}))
                 for chat_id in chat_ids]

    if os.environ.get("GOOGLE_SHEET_URL"):
        fields = {"Order ID": "TEST", "Order Date": timezone.localtime().strftime("%Y-%m-%d %H:%M"),
                  "Customer Name": "Test alert – delete this row"}
        jobs.append(Job("Google Sheet", "Orders sheet", "Test row", lambda: send_to_sheet(fields)))
    else:
        not_set_up.append(("Google Sheet", None, "not set up – GOOGLE_SHEET_URL is missing in Render"))

    shop_email = site.order_alert_email or site.email
    if not shop_email:
        not_set_up.append(("Email", None, "not set up – add an email in Site settings"))
    elif not settings.BREVO_API_KEY:
        not_set_up.append(("Email", None, "not set up – BREVO_API_KEY is missing in Render"))
    else:
        jobs.append(Job("Email", shop_email, text, EmailMessage("Test alert", text, settings.DEFAULT_FROM_EMAIL, [shop_email]).send))

    shop_whatsapp = os.environ.get("WHATSAPP_ALERT_TO")
    if not (whatsapp_ready() and shop_whatsapp):
        not_set_up.append(("WhatsApp", None, "not set up – WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID or WHATSAPP_ALERT_TO is missing in Render"))
    elif template := active_template(WhatsAppTemplate.Purpose.SHOP_ALERT):
        jobs.append(template_job(template, shop_whatsapp, sample_values(site)))
    else:
        not_set_up.append(("WhatsApp", False, "no template is ticked “use for orders” for shop alerts (Admin → WhatsApp templates)"))

    sent = [(f"{job.channel} ({job.recipient})", error is None, error or "sent") for job, error in _send_all(jobs, is_test=True)]
    return sent + not_set_up
