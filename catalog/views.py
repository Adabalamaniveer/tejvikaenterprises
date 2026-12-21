import json
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import payments
from .accounts import details_complete, details_url, profile_for
from .cart import Cart
from .favourites import Favourites
from .forms import CheckoutForm, EnquiryForm
from .models import Category, HomeSlide, Order, PaymentAppTap, PolicyPage, OrderItem, Product, SiteSettings
from .notifications import notify_new_order, rupees

logger = logging.getLogger(__name__)


def visible_products():
    return (
        Product.objects.filter(is_active=True, category__is_active=True)
        .select_related("category")
        .prefetch_related("benefits")
    )


def home(request):
    featured = visible_products().filter(is_featured=True)[:8]
    if not featured:
        featured = visible_products()[:8]
    categories = Category.objects.filter(is_active=True)
    return render(request, "catalog/home.html", {"featured": featured, "categories": categories, "slides": hero_slides()})


def hero_slides():
    """Photos uploaded under Home page slides; until there are any, every product photo is shown instead."""
    uploaded = HomeSlide.objects.filter(is_active=True).select_related("product")
    if uploaded:
        return [{"image": s.image, "url": s.get_absolute_url(), "title": s.title, "subtitle": s.subtitle,
                 "label": s.title or s.product or "Tejvika"} for s in uploaded]
    return [{"image": p.image, "url": p.get_absolute_url(), "title": p.name, "subtitle": p.tagline, "label": p}
            for p in visible_products().exclude(image="")]


def product_list(request, slug=None):
    if not slug and (old_link := request.GET.get("category")):
        # Old /products/?category=x links → the category's own page, so Google sees one address per page.
        category = get_object_or_404(Category, slug=old_link, is_active=True)
        query = f"?{urlencode({'q': request.GET['q']})}" if request.GET.get("q") else ""
        return redirect(category.get_absolute_url() + query, permanent=True)
    products = visible_products()
    categories = Category.objects.filter(is_active=True)
    current = None
    if slug:
        current = get_object_or_404(Category, slug=slug, is_active=True)
        products = products.filter(category=current)
    query = request.GET.get("q", "").strip()
    if query:
        products = products.filter(
            Q(name__icontains=query) | Q(tagline__icontains=query) | Q(short_description__icontains=query) | Q(category__name__icontains=query)
        )
    return render(request, "catalog/product_list.html", {"products": products, "categories": categories, "current": current, "query": query})


def product_detail(request, slug):
    product = get_object_or_404(visible_products().prefetch_related("gallery", "nutrition"), slug=slug)
    related = visible_products().filter(category=product.category).exclude(pk=product.pk)[:4]
    form = EnquiryForm(initial={"product": product, "message": f"I'm interested in {product}."})
    return render(request, "catalog/product_detail.html", {"product": product, "related": related, "form": form})


def about(request):
    return render(request, "catalog/about.html")


def policy(request, slug):
    page = get_object_or_404(PolicyPage, slug=slug, is_published=True)
    return render(request, "catalog/policy.html", {"page": page, "blocks": policy_blocks(page, SiteSettings.load(), request)})


def policy_blocks(page, site, request):
    """Turn the policy text into (kind, content) blocks – headings, lists (of items) and paragraphs – with details filled in."""
    values = {"company": site.company_name, "email": site.email or "our email", "phone": site.phone or "our phone number",
              "address": " ".join(site.address.split()) or "our registered address", "fssai": site.fssai_number or "—",
              "grievance_officer": site.grievance_officer or "Customer Support", "website": request.get_host()}
    text = page.body
    for token in PolicyPage.TOKENS:
        text = text.replace("{" + token + "}", values[token])
    blocks = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("## "):
            blocks.append(("h2", line[3:]))
        elif line.startswith("- "):
            if blocks and blocks[-1][0] == "ul":
                blocks[-1][1].append(line[2:])
            else:
                blocks.append(("ul", [line[2:]]))
        elif line:
            blocks.append(("p", line))
    return blocks


def contact(request):
    if request.method == "POST":
        form = EnquiryForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Thank you! We've received your enquiry and will get back to you soon.")
            return redirect(request.POST.get("next") or "catalog:contact")
    else:
        form = EnquiryForm()
    return render(request, "catalog/contact.html", {"form": form})


def cart_detail(request):
    cart = Cart(request)
    lines = cart.items()
    subtotal = cart.subtotal(lines)
    settings_ = SiteSettings.load()
    delivery = settings_.delivery_for(subtotal) if lines else 0
    return render(request, "catalog/cart.html", {"lines": lines, "subtotal": subtotal, "delivery": delivery, "total": subtotal + delivery})


def _qty(request):
    try:
        return int(request.POST.get("quantity", 1))
    except ValueError:
        return 1


@require_POST
def cart_add(request, product_id):
    product = get_object_or_404(visible_products(), pk=product_id)
    if product.price is None or not product.in_stock:
        messages.error(request, f"{product} can't be ordered online right now – please send us an enquiry.")
        return redirect(product)
    Cart(request).add(product, max(_qty(request), 1))
    messages.success(request, f"Added {product} to your cart.")
    return redirect(request.POST.get("next") or "catalog:cart")


@require_POST
def cart_update(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    Cart(request).set(product, _qty(request))
    return redirect("catalog:cart")


@require_POST
def cart_remove(request, product_id):
    Cart(request).remove(get_object_or_404(Product, pk=product_id))
    return redirect("catalog:cart")


def checkout(request):
    if not request.user.is_authenticated:
        messages.info(request, "Please log in to place your order.")
        return redirect(f"{reverse('catalog:login')}?next={reverse('catalog:checkout')}")
    if not details_complete(request.user):
        return redirect(details_url(reverse("catalog:checkout")))
    cart = Cart(request)
    lines = cart.items()
    if not lines:
        messages.error(request, "Your cart is empty.")
        return redirect("catalog:product_list")
    subtotal = cart.subtotal(lines)
    delivery = SiteSettings.load().delivery_for(subtotal)

    site = SiteSettings.load()
    profile = profile_for(request.user)
    initial = {"name": request.user.first_name, "email": request.user.email, "phone": profile.phone,
               "address": profile.address, "city": profile.city, "pincode": profile.pincode}
    form = CheckoutForm(request.POST or None, initial=initial, online_payments=site.allow_online and payments.enabled(),
                        upi=bool(site.allow_upi and site.upi_id), cod=site.allow_cod)
    if request.method == "POST" and form.is_valid():
        online = form.cleaned_data["payment"] == CheckoutForm.PAY_ONLINE
        upi = form.cleaned_data["payment"] == CheckoutForm.PAY_UPI
        try:
            with transaction.atomic():
                order = form.save(commit=False)
                order.subtotal, order.delivery_charge, order.total = subtotal, delivery, subtotal + delivery
                order.user = request.user
                if online:
                    order.payment_method, order.payment_status = "Online (Razorpay)", Order.Payment.PENDING
                elif upi:
                    order.payment_method, order.payment_status = "UPI (QR)", Order.Payment.UNPAID
                # Remember the delivery address for next time.
                profile.address, profile.city, profile.pincode = order.address, order.city, order.pincode
                profile.save()
                order.save()
                OrderItem.objects.bulk_create(
                    OrderItem(order=order, product=line["product"], product_name=str(line["product"]),
                              net_weight=line["product"].net_weight, price=line["product"].price, quantity=line["quantity"])
                    for line in lines
                )
                if online:
                    order.razorpay_order_id = payments.create_order(order.total, order.number, {"order": order.number})
                    order.save(update_fields=["razorpay_order_id"])
        except Exception:
            if not online:
                raise
            logger.exception("Could not start a Razorpay payment")
            messages.error(request, "Online payment isn't available right now. Please try again, or choose cash on delivery.")
        else:
            if online:
                request.session["paying_order"] = order.pk
                return redirect("catalog:payment")
            return place_order(request, order)
    pay_options = [value for value, _ in form.fields["payment"].choices]
    return render(request, "catalog/checkout.html", {"form": form, "lines": lines, "subtotal": subtotal, "delivery": delivery,
                                                     "total": subtotal + delivery, "pay_options": pay_options})


def place_order(request, order):
    """The order is confirmed (cash on delivery, or paid online): send alerts, empty the cart, show the thank-you page."""
    notify_new_order(order, SiteSettings.load())
    Cart(request).clear()
    request.session.pop("paying_order", None)
    request.session["last_order"] = order.pk
    return redirect("catalog:order_success")


def _paying_order(request):
    return get_object_or_404(Order.objects.prefetch_related("items"), pk=request.session.get("paying_order"),
                             user=request.user, payment_status=Order.Payment.PENDING)


@login_required
def payment(request):
    """Opens Razorpay's payment window for the order the customer just placed."""
    order = _paying_order(request)
    return render(request, "catalog/payment.html", {"order": order, "razorpay_key": payments.key_id(),
                                                    "amount_paise": int(round(order.total * 100))})


@login_required
@require_POST
def payment_done(request):
    """Razorpay's checkout sends the customer here after paying; we check the signature before trusting it."""
    order = get_object_or_404(Order, pk=request.session.get("paying_order"), user=request.user)
    payment_id = request.POST.get("razorpay_payment_id", "")
    genuine = (order.razorpay_order_id and request.POST.get("razorpay_order_id") == order.razorpay_order_id
               and payments.payment_is_genuine(order.razorpay_order_id, payment_id, request.POST.get("razorpay_signature", "")))
    if not genuine:
        messages.error(request, "We couldn't confirm that payment. If money was taken, contact us with your order number.")
        return redirect("catalog:payment")
    if mark_paid(order, payment_id):
        return place_order(request, Order.objects.get(pk=order.pk))
    # Razorpay's webhook already confirmed it (and sent the alerts) – just finish up for the customer.
    Cart(request).clear()
    request.session.pop("paying_order", None)
    request.session["last_order"] = order.pk
    return redirect("catalog:order_success")


@login_required
@require_POST
def payment_cod(request):
    """Customer gave up on paying online and switches the order to cash on delivery."""
    order = _paying_order(request)
    order.payment_method, order.payment_status = "Cash on delivery", Order.Payment.COD
    order.save(update_fields=["payment_method", "payment_status"])
    return place_order(request, order)


def mark_paid(order, payment_id):
    """Mark a pending order as paid. True only for the first caller, so alerts are never sent twice."""
    return bool(Order.objects.filter(pk=order.pk, payment_status=Order.Payment.PENDING)
                .update(payment_status=Order.Payment.PAID, razorpay_payment_id=payment_id))


@csrf_exempt
@require_POST
def razorpay_webhook(request):
    """Razorpay calls this when a payment succeeds – covers customers who close the browser before returning."""
    if not payments.webhook_is_genuine(request.body, request.headers.get("X-Razorpay-Signature", "")):
        return HttpResponseBadRequest("bad signature")
    event = json.loads(request.body)
    if event.get("event") in ("payment.captured", "order.paid"):
        entity = event["payload"]["payment"]["entity"]
        order = Order.objects.filter(razorpay_order_id=entity.get("order_id")).first()
        if order and mark_paid(order, entity["id"]):
            notify_new_order(Order.objects.get(pk=order.pk), SiteSettings.load())
    return HttpResponse("ok")


def order_success(request):
    order = get_object_or_404(Order.objects.prefetch_related("items"), pk=request.session.get("last_order"))
    context = {"order": order}
    if order.payment_status == Order.Payment.UNPAID:
        upi_link = order.upi_link(SiteSettings.load())
        context.update(pay_token=order.pay_token, upi_link=upi_link, upi_apps=upi_apps(upi_link))
    context["whatsapp_text"] = f"Hi, I have a question about my order {order.number}."
    return render(request, "catalog/order_success.html", context)


# UPI apps a customer can pay with: (name, logo in static/img/pay/, Android package, iPhone link prefix or "" if none).
# On Android an intent:// link opens that exact app (or its Play Store page); on iPhone each app has its own scheme.
UPI_APPS = [
    ("Google Pay", "gpay.svg", "com.google.android.apps.nbu.paisa.user", "gpay://upi/pay?"),
    ("PhonePe", "phonepe.svg", "com.phonepe.app", "phonepe://pay?"),
    ("Paytm", "paytm.svg", "net.one97.paytm", "paytmmp://pay?"),
    ("CRED", "cred.svg", "com.dreamplug.androidapp", "credpay://upi/pay?"),
    ("WhatsApp Pay", "whatsapp.svg", "com.whatsapp", ""),
]


def upi_apps(upi_link):
    """Buttons that open the payment for this exact amount straight in GPay, PhonePe, Paytm, CRED or WhatsApp Pay."""
    query = upi_link.split("?", 1)[1]
    return [{"name": name, "logo": f"img/pay/{logo}", "android": f"intent://pay?{query}#Intent;scheme=upi;package={package};end",
             "ios": f"{ios}{query}" if ios else ""} for name, logo, package, ios in UPI_APPS]


def _order_from_pay_token(token):
    from django.core import signing

    try:
        pk = signing.loads(token, salt="tejvika.upi-pay")
    except signing.BadSignature:
        raise Http404
    return get_object_or_404(Order, pk=pk)


def upi_pay(request, token):
    """Payment page the shop sends on WhatsApp: QR code for the exact amount, and a button that opens a UPI app."""
    order, site = _order_from_pay_token(token), SiteSettings.load()
    if not site.upi_id:
        raise Http404
    upi_link = order.upi_link(site)
    return render(request, "catalog/upi_pay.html",
                  {"order": order, "upi_link": upi_link, "upi_apps": upi_apps(upi_link), "token": token})


@csrf_exempt  # the signed token already proves which order this is; nothing but the log is written
@require_POST
def upi_app_tap(request, token):
    """Logs which payment app button the customer tapped (sent in the background from the payment page)."""
    order = _order_from_pay_token(token)
    app, device = request.POST.get("app", "")[:40], request.POST.get("device", "")[:20]
    if not app:
        return HttpResponseBadRequest()
    PaymentAppTap.objects.create(order=order, app=app, device=device,
                                 user_agent=request.META.get("HTTP_USER_AGENT", "")[:300])
    logger.info("Order %s: customer tapped %s (%s)", order.number, app, device or "unknown device")
    return HttpResponse(status=204)


def upi_qr(request, token):
    """The QR code as a PNG – shown on the payment page, and downloadable from the admin to attach in WhatsApp."""
    import io

    import qrcode

    order, site = _order_from_pay_token(token), SiteSettings.load()
    if not site.upi_id:
        raise Http404
    image = qrcode.make(order.upi_link(site), box_size=10, border=3)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    response = HttpResponse(buffer.getvalue(), content_type="image/png")
    if "download" in request.GET:
        response["Content-Disposition"] = f'attachment; filename="{order.number}-upi-qr.png"'
    return response


def favourites(request):
    ids = Favourites(request).ids
    products = sorted(visible_products().filter(pk__in=ids), key=lambda p: ids.index(p.pk), reverse=True)
    return render(request, "catalog/favourites.html", {"products": products})


@require_POST
def favourite_toggle(request, product_id):
    product = get_object_or_404(visible_products(), pk=product_id)
    if Favourites(request).toggle(product):
        messages.success(request, f"Added {product} to your favourites.")
    else:
        messages.success(request, f"Removed {product} from your favourites.")
    return redirect(request.POST.get("next") or "catalog:favourites")
