import re

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.text import slugify


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    description = models.TextField(blank=True, help_text="Intro shown under the heading on the category page – a few sentences about these products helps Google too.")
    image = models.ImageField(upload_to="categories/", blank=True)
    display_order = models.PositiveIntegerField(default=0, help_text="Lower numbers show first.")
    is_active = models.BooleanField(default=True, help_text="Untick to hide this category from the website.")
    seo_title = models.CharField("search title", max_length=70, blank=True,
                                 help_text="Title shown in Google results and the browser tab (best under 60 characters). Leave empty for an automatic one.")
    meta_description = models.CharField("search description", max_length=160, blank=True,
                                        help_text="Snippet shown under the title in Google results (best 120–160 characters). Leave empty for an automatic one.")

    class Meta:
        ordering = ["display_order", "name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("catalog:category", args=[self.slug])

    def search_title(self):
        return self.seo_title or f"Buy {self.name} Online | Tejvika Enterprises"

    def search_description(self):
        return self.meta_description or f"Buy {self.name.lower()} online from Tejvika Enterprises, Hyderabad. {self.description}"[:160]


class Benefit(models.Model):
    """Badges such as "High Protein" or "No Preservatives", shared across products."""

    name = models.CharField(max_length=60, unique=True)
    icon = models.CharField(max_length=8, blank=True, help_text="An emoji, e.g. 💪 or 🌿.")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.icon} {self.name}".strip()


class Product(models.Model):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=170, unique=True, blank=True)
    tagline = models.CharField(max_length=150, blank=True, help_text='Flavour or short line, e.g. "Cream & Onion Flavor".')
    short_description = models.CharField(max_length=255, blank=True, help_text="Shown on product cards.")
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to="products/", blank=True, help_text="Main product photo.")

    net_weight = models.CharField(max_length=30, blank=True, help_text='e.g. "80g" or "1kg".')
    price = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True, help_text="Selling price in ₹. Leave empty to show “Price on request”.")
    mrp = models.DecimalField("MRP", max_digits=8, decimal_places=2, null=True, blank=True, help_text="Optional. Shown struck through when higher than the price.")

    benefits = models.ManyToManyField(Benefit, blank=True, related_name="products")
    ingredients = models.TextField(blank=True)
    allergen_info = models.CharField(max_length=255, blank=True)
    storage_instructions = models.TextField(blank=True)
    nutrition_basis = models.CharField(max_length=60, default="per 100g", blank=True)

    seo_title = models.CharField("search title", max_length=70, blank=True,
                                 help_text="Title shown in Google results and the browser tab (best under 60 characters). Leave empty for an automatic one.")
    meta_description = models.CharField("search description", max_length=160, blank=True,
                                        help_text="Snippet shown under the title in Google results (best 120–160 characters). Leave empty for an automatic one.")
    is_active = models.BooleanField("show on website", default=True)
    in_stock = models.BooleanField(default=True)
    is_featured = models.BooleanField("featured on home page", default=False)
    display_order = models.PositiveIntegerField(default=0, help_text="Lower numbers show first.")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "name"]

    def __str__(self):
        return f"{self.name} – {self.tagline}" if self.tagline else self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(f"{self.name} {self.tagline}") or "product"
            slug, n = base, 2
            while Product.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("catalog:product_detail", args=[self.slug])

    def search_title(self):
        return self.seo_title or f"{self} | Tejvika Enterprises"

    def search_description(self):
        weight = f" {self.net_weight} pack." if self.net_weight else ""
        return self.meta_description or f"{self.short_description or self.name}{weight} Order online from Tejvika Enterprises, Hyderabad."[:160]

    @property
    def discount_percent(self):
        if self.price and self.mrp and self.mrp > self.price:
            return round((self.mrp - self.price) / self.mrp * 100)
        return 0


class ProductImage(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="gallery")
    image = models.ImageField(upload_to="products/gallery/")
    caption = models.CharField(max_length=120, blank=True)
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "id"]

    def __str__(self):
        return self.caption or f"Image for {self.product}"


class Offer(models.Model):
    """An offer shown at the cart and checkout. With a discount, the best offer the cart qualifies for is applied
    automatically; without one it's just an announcement (e.g. "Free delivery this weekend")."""

    class Kind(models.TextChoices):
        NONE = "none", "No discount – show the message only"
        PERCENT = "percent", "% off the order"
        FLAT = "flat", "₹ off the order"

    title = models.CharField(max_length=80, help_text="Short headline, e.g. “10% off on orders above ₹499”.")
    description = models.CharField(max_length=200, blank=True, help_text="Optional details shown under the headline.")
    kind = models.CharField("discount", max_length=10, choices=Kind.choices, default=Kind.PERCENT)
    value = models.DecimalField("discount amount", max_digits=8, decimal_places=2, null=True, blank=True,
                                help_text="10 = 10% off (for % off) or ₹10 off (for ₹ off).")
    max_discount = models.DecimalField("maximum discount (₹)", max_digits=8, decimal_places=2, null=True, blank=True,
                                       help_text="Optional cap for % off, e.g. 10% off up to ₹100.")
    min_order = models.DecimalField("minimum order (₹)", max_digits=8, decimal_places=2, default=0,
                                    help_text="Cart total (before delivery) needed for the offer. 0 = any order.")
    starts_at = models.DateTimeField("starts", null=True, blank=True, help_text="Leave empty to start now.")
    ends_at = models.DateTimeField("ends", null=True, blank=True, help_text="Leave empty to run until you switch it off.")
    is_active = models.BooleanField("show on website", default=True)
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "-id"]

    def __str__(self):
        return self.title

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.kind != self.Kind.NONE and not self.value:
            raise ValidationError({"value": "Enter the discount amount, or choose “No discount”."})
        if self.kind == self.Kind.PERCENT and self.value and self.value > 100:
            raise ValidationError({"value": "A % discount can't be more than 100."})
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError({"ends_at": "The end must be after the start."})

    @classmethod
    def live(cls):
        """Offers switched on whose dates include now."""
        from django.utils import timezone

        now = timezone.now()
        return (cls.objects.filter(is_active=True).filter(models.Q(starts_at__isnull=True) | models.Q(starts_at__lte=now))
                .filter(models.Q(ends_at__isnull=True) | models.Q(ends_at__gt=now)))

    def discount_for(self, subtotal):
        """₹ off this subtotal (0 if the cart doesn't qualify or the offer has no discount)."""
        from decimal import ROUND_HALF_UP, Decimal

        if self.kind == self.Kind.NONE or not self.value or subtotal < self.min_order:
            return Decimal("0")
        amount = subtotal * self.value / 100 if self.kind == self.Kind.PERCENT else self.value
        if self.kind == self.Kind.PERCENT and self.max_discount:
            amount = min(amount, self.max_discount)
        return min(amount, subtotal).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def badge(self):
        """Big text for the offer ticket on the home page: ("10%", "OFF"), ("₹50", "OFF") or ("🎁", "OFFER")."""
        if self.kind == self.Kind.NONE or not self.value:
            return "🎁", "OFFER"
        amount = f"{self.value.normalize():f}"
        return (f"{amount}%", "OFF") if self.kind == self.Kind.PERCENT else (f"₹{amount}", "OFF")

    def conditions(self):
        """Small print for the ticket, e.g. ["On orders above ₹499", "Up to ₹100 off"]."""
        rules = []
        if self.min_order:
            rules.append(f"On orders above ₹{self.min_order.normalize():f}")
        elif self.kind != self.Kind.NONE:
            rules.append("On every order")
        if self.kind == self.Kind.PERCENT and self.max_discount:
            rules.append(f"Up to ₹{self.max_discount.normalize():f} off")
        return rules

    def short_for(self, subtotal):
        """How much more the customer needs to add to get this offer (0 if they already qualify)."""
        return max(self.min_order - subtotal, 0)


def price_order(subtotal, site):
    """Subtotal → offers, best discount, delivery and total – the same sums for the cart, checkout and the order."""
    from decimal import Decimal

    offers = list(Offer.live())
    best, discount = None, Decimal("0")
    for offer in offers:
        offer.needed = offer.short_for(subtotal) if offer.kind != Offer.Kind.NONE else 0  # shown as "add ₹… more"
        amount = offer.discount_for(subtotal)
        if amount > discount:
            best, discount = offer, amount
    delivery = site.delivery_for(subtotal) if subtotal else Decimal("0")
    return {"offers": offers, "offer": best, "discount": discount, "subtotal": subtotal, "delivery": delivery,
            "total": subtotal - discount + delivery}


class HomeSlide(models.Model):
    """A photo in the scrolling slideshow at the top of the home page."""
    image = models.ImageField(upload_to="home/slides/", help_text="Wide or square photo; it is shown cropped to fill the slideshow.")
    title = models.CharField(max_length=80, blank=True, help_text="Optional text shown over the photo.")
    subtitle = models.CharField(max_length=120, blank=True)
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                help_text="Optional – clicking the photo opens this product. Leave empty to open the products page.")
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField("show on site", default=True)

    class Meta:
        ordering = ["display_order", "id"]
        verbose_name = "home page slide"

    def __str__(self):
        return self.title or f"Slide {self.pk}"

    def get_absolute_url(self):
        if self.product_id and self.product.is_active:
            return self.product.get_absolute_url()
        return reverse("catalog:product_list")


class NutritionFact(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="nutrition")
    nutrient = models.CharField(max_length=60, help_text='e.g. "Protein"')
    value = models.CharField(max_length=30, help_text='e.g. "6.5 g"')
    is_sub_item = models.BooleanField("indent (sub-item)", default=False, help_text='Tick for lines like "Added Sugars" under Carbohydrates.')
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "id"]

    def __str__(self):
        return f"{self.nutrient}: {self.value}"


class Enquiry(models.Model):
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="enquiries")
    message = models.TextField()
    is_handled = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "enquiries"

    def __str__(self):
        return f"{self.name} ({self.phone})"


class SiteSettings(models.Model):
    """Company details shown across the website. There is only ever one row, edited in the admin."""

    company_name = models.CharField(max_length=100, default="Tejvika Enterprises")
    logo = models.ImageField(upload_to="branding/", blank=True, help_text="Leave empty to use the default Tejvika logo.")
    tagline = models.CharField(max_length=100, default="Health in Every Bite")
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    whatsapp = models.CharField(max_length=20, blank=True, help_text="Digits with country code, e.g. 919876543210. Turns on WhatsApp buttons.")
    WHATSAPP_BUTTON_PLACES = [
        ("bottom-right", "Bottom right"),
        ("bottom-left", "Bottom left"),
        ("middle-right", "Middle right"),
        ("middle-left", "Middle left"),
        ("off", "Don't show"),
    ]
    whatsapp_button = models.CharField(
        "floating WhatsApp button", max_length=12, choices=WHATSAPP_BUTTON_PLACES, default="bottom-right",
        help_text="Round WhatsApp button that stays on screen while scrolling. Needs the WhatsApp number above.")
    whatsapp_button_message = models.CharField(
        max_length=200, blank=True, default="Hi Tejvika, I have a question.",
        help_text="Message already typed in for the customer when they tap the button.")
    address = models.TextField(blank=True)
    fssai_number = models.CharField("FSSAI registration / licence no.", max_length=20, blank=True, help_text="Shown in the website footer.")
    grievance_officer = models.CharField("grievance officer name", max_length=100, blank=True,
                                         help_text="Required by India's e-commerce rules – shown on the policy pages with the phone and email above.")
    order_alert_email = models.EmailField(blank=True, help_text="New orders are emailed here. Leave empty to use the company email above.")
    home_title = models.CharField("home page search title", max_length=70,
                                  default="Tejvika Enterprises – Healthy Makhana & Low GI Foods",
                                  help_text="Title in Google results and the browser tab (best under 60 characters).")
    home_description = models.CharField("home page search description", max_length=160, default=(
        "Buy premium makhana, low GI poha & rice, high protein atta, ragi treats, energy bars and honey "
        "from Tejvika Enterprises, Hyderabad. High protein, low calorie."))
    about_title = models.CharField("about page search title", max_length=70, default="About Tejvika Enterprises – Healthy Food from Hyderabad")
    about_description = models.CharField("about page search description", max_length=160, default=(
        "Tejvika Enterprises makes high protein, high fibre foods in Hyderabad – no maida, no added preservatives, "
        "hygienically made with premium ingredients."))
    contact_title = models.CharField("contact page search title", max_length=70, default="Contact Tejvika Enterprises – Hyderabad, Telangana")
    contact_description = models.CharField("contact page search description", max_length=160, default=(
        "Contact Tejvika Enterprises in Hyderabad, Telangana for orders and bulk or retail enquiries – makhana, "
        "low GI foods, atta, ragi treats and honey."))
    hero_title = models.CharField("home page heading", max_length=120, default="Healthy food for a healthier you")
    hero_text = models.TextField(
        "home page intro",
        default="At Tejvika we are focused on making healthy food that helps people live healthier lives. "
                "Every product is high in protein and fibre, low in calories, hygienically prepared and made with premium-quality ingredients.",
    )
    # Checkout shows only the payment methods ticked here; the first one offered (Razorpay) is selected by default.
    allow_online = models.BooleanField("offer online payment (Razorpay)", default=True,
                                       help_text="UPI apps, cards and net banking; the order is marked paid automatically. "
                                                 "Needs the Razorpay keys in Render.")
    allow_upi = models.BooleanField("offer direct UPI (QR code)", default=False,
                                    help_text="Customer pays your UPI ID directly; you check the money arrived and mark the order paid.")
    upi_id = models.CharField("UPI ID", max_length=60, blank=True, help_text="e.g. tejvika@okaxis – used for direct UPI.")
    allow_cod = models.BooleanField("offer cash on delivery", default=False)
    delivery_charge = models.DecimalField(max_digits=7, decimal_places=2, default=0, help_text="Added to every order (₹).")
    free_delivery_above = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True, help_text="Orders at or above this amount get free delivery. Leave empty to always charge.")

    class Meta:
        verbose_name = verbose_name_plural = "site settings"

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.allow_upi and not self.upi_id.strip():
            raise ValidationError({"upi_id": "Enter your UPI ID to offer direct UPI payments."})

    def __str__(self):
        return "Site settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]

    def delivery_for(self, subtotal):
        if self.free_delivery_above is not None and subtotal >= self.free_delivery_above:
            return 0
        return self.delivery_charge


def mobile_digits(phone):
    """Last 10 digits of a phone number, so "+91 98765 43210" and "9876543210" match."""
    return "".join(c for c in phone if c.isdigit())[-10:]


class CustomerProfile(models.Model):
    """Extra details for a customer account (the login itself is Django's User: email, password, name)."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    phone = models.CharField(max_length=20, blank=True)
    phone_digits = models.CharField(max_length=10, blank=True, db_index=True, editable=False)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=60, blank=True)
    pincode = models.CharField(max_length=10, blank=True)

    def __str__(self):
        return f"Profile of {self.user}"

    def save(self, *args, **kwargs):
        self.phone_digits = mobile_digits(self.phone)
        super().save(*args, **kwargs)


class Order(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "New"
        CONFIRMED = "confirmed", "Confirmed"
        SHIPPED = "shipped", "Shipped"
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="orders", verbose_name="customer account")
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    address = models.TextField()
    city = models.CharField(max_length=60)
    pincode = models.CharField(max_length=10)
    notes = models.TextField(blank=True)
    subtotal = models.DecimalField(max_digits=10, decimal_places=2)
    delivery_charge = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    offer_title = models.CharField("offer applied", max_length=80, blank=True)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    class Payment(models.TextChoices):
        COD = "cod", "Cash on delivery"
        PENDING = "pending", "Awaiting online payment"
        UNPAID = "unpaid", "Awaiting UPI payment"
        PAID = "paid", "Paid"

    payment_method = models.CharField(max_length=30, default="Cash on delivery")
    payment_status = models.CharField(max_length=10, choices=Payment.choices, default=Payment.COD)
    razorpay_order_id = models.CharField(max_length=40, blank=True, db_index=True)
    razorpay_payment_id = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NEW)
    alert_log = models.TextField("order alerts", blank=True, help_text="What happened when Telegram, Google Sheet, email and WhatsApp alerts were sent.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Order {self.number}"

    @property
    def number(self):
        return f"TJ{self.pk:05d}"

    def upi_link(self, site):
        """UPI payment link for this order's exact amount – what the QR code contains."""
        from urllib.parse import urlencode

        return "upi://pay?" + urlencode({"pa": site.upi_id, "pn": site.company_name, "am": f"{self.total:.2f}",
                                         "cu": "INR", "tn": f"Order {self.number}"})

    @property
    def pay_token(self):
        from django.core import signing

        return signing.dumps(self.pk, salt="tejvika.upi-pay")

    @property
    def whatsapp_number(self):
        """Customer's phone in wa.me format (country code, digits only); assumes India for 10-digit numbers."""
        digits = "".join(c for c in self.phone if c.isdigit()).lstrip("0")
        return f"91{digits}" if len(digits) == 10 else digits


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True)
    # Copied at order time so later product edits don't change past orders.
    product_name = models.CharField(max_length=200)
    net_weight = models.CharField(max_length=30, blank=True)
    price = models.DecimalField(max_digits=8, decimal_places=2)
    quantity = models.PositiveIntegerField()

    def __str__(self):
        return f"{self.quantity} × {self.product_name}"

    @property
    def line_total(self):
        return self.price * self.quantity


class WhatsAppTemplate(models.Model):
    """A WhatsApp message template, written with friendly placeholders and sent to Meta for approval from the admin.

    Meta only delivers templates it has approved, so a change to the text must be submitted (and approved) again.
    Meta numbers the variables {{1}}, {{2}}, …; we convert the placeholders below in the order they appear.
    """

    PLACEHOLDERS = {
        "order_number": ("Order number", "TJ01001"),
        "total": ("Order total", "₹299"),
        "customer_name": ("Customer's name", "Asha"),
        "phone": ("Customer's phone", "9876543210"),
        "email": ("Customer's email", "asha@example.com"),
        "items": ("Items ordered", "2 × Roasted Makhana"),
        "full_address": ("Address, city and pincode", "1 MG Road, Hyderabad - 500001"),
        "city": ("City", "Hyderabad"),
        "pincode": ("Pincode", "500001"),
        "payment": ("Payment method and status", "Cash on delivery (COD)"),
        "notes": ("Customer's notes", "Please call before delivery"),
        "company": ("Company name", "Tejvika Enterprises"),
    }
    PLACEHOLDER_RE = re.compile(r"\{(\w+)\}")

    class Purpose(models.TextChoices):
        SHOP_ALERT = "shop_alert", "New-order alert to the shop (WHATSAPP_ALERT_TO)"
        CUSTOMER = "customer", "Order confirmation to the customer"

    class Status(models.TextChoices):
        DRAFT = "draft", "Not sent to Meta yet"
        PENDING = "pending", "Waiting for Meta's approval"
        APPROVED = "approved", "Approved – ready to use"
        REJECTED = "rejected", "Rejected by Meta"
        PAUSED = "paused", "Paused / disabled by Meta"

    name = models.CharField(max_length=100, help_text="Lowercase letters, numbers and _ only, e.g. new_order_alert. Must match the name at Meta.")
    language = models.CharField(max_length=10, default="en", choices=[("en", "English"), ("en_US", "English (US)"), ("hi", "Hindi"), ("te", "Telugu")])
    purpose = models.CharField(max_length=20, choices=Purpose.choices, default=Purpose.SHOP_ALERT)
    body = models.TextField(help_text="Message text. Use placeholders like {order_number} – see the list below. "
                                      "Meta doesn't allow the message to start or end with a placeholder.")
    is_active = models.BooleanField("use for orders", default=False,
                                    help_text="Only one template per purpose is used; ticking this unticks the others.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, editable=False)
    submitted_body = models.TextField(blank=True, editable=False, help_text="The text Meta last received – messages are filled in to match it.")
    meta_id = models.CharField("Meta template ID", max_length=40, blank=True, editable=False)
    meta_message = models.CharField("note from Meta", max_length=300, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["purpose", "-is_active", "name"]
        verbose_name = "WhatsApp template"
        constraints = [models.UniqueConstraint(fields=["name", "language"], name="unique_whatsapp_template")]

    def __str__(self):
        return f"{self.name} ({self.get_language_display()})"

    def placeholders(self, text=None):
        return self.PLACEHOLDER_RE.findall(self.body if text is None else text)

    def meta_text(self):
        """The body as Meta wants it: {order_number} → {{1}}, {total} → {{2}}, …"""
        counter = iter(range(1, 1000))
        return self.PLACEHOLDER_RE.sub(lambda m: "{{%d}}" % next(counter), self.body)

    def clean(self):
        from django.core.exceptions import ValidationError

        if not re.fullmatch(r"[a-z0-9_]+", self.name or ""):
            raise ValidationError({"name": "Use lowercase letters, numbers and _ only (no spaces)."})
        unknown = sorted(set(self.placeholders()) - set(self.PLACEHOLDERS))
        if unknown:
            raise ValidationError({"body": f"Unknown placeholder(s): {', '.join('{' + u + '}' for u in unknown)}. "
                                           f"Available: {', '.join('{' + p + '}' for p in self.PLACEHOLDERS)}."})
        text = (self.body or "").strip()
        if re.match(r"\{\w+\}", text) or re.search(r"\{\w+\}$", text):
            raise ValidationError({"body": "Meta doesn't allow the message to start or end with a placeholder – add some words before/after it."})

    def save(self, *args, **kwargs):
        if self.submitted_body and self.body != self.submitted_body and self.status != self.Status.DRAFT:
            self.status = self.Status.DRAFT  # edited since Meta approved it: needs submitting again
            self.meta_message = "Text changed – use “Submit to Meta” to get the new text approved."
        super().save(*args, **kwargs)
        if self.is_active:
            WhatsAppTemplate.objects.filter(purpose=self.purpose, is_active=True).exclude(pk=self.pk).update(is_active=False)


class SentMessage(models.Model):
    """One alert we tried to send (WhatsApp, Telegram, Google Sheet or email) and whether it worked."""

    order = models.ForeignKey(Order, on_delete=models.SET_NULL, null=True, blank=True, related_name="messages")
    channel = models.CharField(max_length=30)
    recipient = models.CharField(max_length=200, blank=True)
    content = models.TextField("message", blank=True)
    ok = models.BooleanField("sent")
    error = models.TextField(blank=True)
    is_test = models.BooleanField("test", default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "sent message"

    def __str__(self):
        return f"{self.channel} to {self.recipient or '—'}"


class PaymentAppTap(models.Model):
    """A customer tapped a payment app button (GPay, PhonePe, …) or saved the QR on an order's payment page."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="payment_taps")
    app = models.CharField(max_length=40)
    device = models.CharField(max_length=20, blank=True, help_text="Android, iPhone or Computer")
    user_agent = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "payment app tap"

    def __str__(self):
        return f"{self.app} – order {self.order.number}"


class PolicyPage(models.Model):
    """Terms & conditions, privacy, refund and shipping policies – edited in the admin, linked in the footer.

    The text can use {company}, {email}, {phone}, {address}, {fssai}, {grievance_officer} and {website}, which are
    filled in from Site settings. Lines starting with "## " become headings and lines starting with "- " list items.
    """

    TOKENS = ["company", "email", "phone", "address", "fssai", "grievance_officer", "website"]

    title = models.CharField(max_length=100)
    slug = models.SlugField(unique=True, help_text="Web address, e.g. terms → /policies/terms/")
    body = models.TextField(help_text="Use ## for headings, - for list items, and {company}, {email}, {phone}, {address}, "
                                      "{fssai}, {grievance_officer}, {website} to fill in your details.")
    display_order = models.PositiveIntegerField(default=0)
    is_published = models.BooleanField("show on site", default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "title"]
        verbose_name = "policy page"

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("catalog:policy", args=[self.slug])
