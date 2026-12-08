from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .accounts import details_complete, details_url, profile_for
from .cart import Cart
from .favourites import Favourites
from .forms import CheckoutForm, EnquiryForm
from .models import Category, Order, OrderItem, Product, SiteSettings
from .notifications import notify_new_order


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
    slides = visible_products().exclude(image="")  # every product with a photo, for the hero slideshow
    return render(request, "catalog/home.html", {"featured": featured, "categories": categories, "slides": slides})


def product_list(request):
    products = visible_products()
    categories = Category.objects.filter(is_active=True)
    current = None
    if slug := request.GET.get("category"):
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
        messages.info(request, "Please log in or create an account to place your order.")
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

    profile = profile_for(request.user)
    initial = {"name": request.user.first_name, "email": request.user.email, "phone": profile.phone,
               "address": profile.address, "city": profile.city, "pincode": profile.pincode}
    form = CheckoutForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            order = form.save(commit=False)
            order.subtotal, order.delivery_charge, order.total = subtotal, delivery, subtotal + delivery
            order.user = request.user
            # Remember the delivery address for next time.
            profile.address, profile.city, profile.pincode = order.address, order.city, order.pincode
            profile.save()
            order.save()
            OrderItem.objects.bulk_create(
                OrderItem(order=order, product=line["product"], product_name=str(line["product"]),
                          net_weight=line["product"].net_weight, price=line["product"].price, quantity=line["quantity"])
                for line in lines
            )
        notify_new_order(order, SiteSettings.load())
        cart.clear()
        request.session["last_order"] = order.pk
        return redirect("catalog:order_success")
    return render(request, "catalog/checkout.html", {"form": form, "lines": lines, "subtotal": subtotal, "delivery": delivery, "total": subtotal + delivery})


def order_success(request):
    order = get_object_or_404(Order.objects.prefetch_related("items"), pk=request.session.get("last_order"))
    whatsapp_text = f"Hi, I have a question about my order {order.number}."
    return render(request, "catalog/order_success.html", {"order": order, "whatsapp_text": whatsapp_text})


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
