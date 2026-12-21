from urllib.parse import quote

from django.contrib import admin, messages
from django import forms
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm
from django.contrib.auth.hashers import UNUSABLE_PASSWORD_PREFIX
from django.contrib.auth.models import User
from django.shortcuts import get_object_or_404, redirect
from django.urls import path
from django.views.decorators.http import require_POST
from django.urls import reverse
from django.utils.html import format_html, format_html_join

from .models import Benefit, Category, CustomerProfile, Enquiry, HomeSlide, NutritionFact, Offer, Order, OrderItem, PaymentAppTap, PolicyPage, Product, ProductImage, SentMessage, SiteSettings, WhatsAppTemplate
from . import notifications, payments
from .notifications import describe_error, rupees, test_alert_channels

admin.site.site_header = "Tejvika Admin"
admin.site.site_title = "Tejvika Admin"
admin.site.index_title = "Manage products, orders and company details"


def thumbnail(image, size=60):
    if image:
        return format_html('<img src="{}" style="height:{}px;width:{}px;object-fit:cover;border-radius:6px">', image.url, size, size)
    return "—"


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "product_count", "display_order", "is_active"]
    list_editable = ["display_order", "is_active"]
    prepopulated_fields = {"slug": ["name"]}

    @admin.display(description="Products")
    def product_count(self, obj):
        return obj.products.count()


@admin.register(Benefit)
class BenefitAdmin(admin.ModelAdmin):
    list_display = ["name", "icon"]
    search_fields = ["name"]


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1
    fields = ["preview", "image", "caption", "display_order"]
    readonly_fields = ["preview"]

    @admin.display(description="Preview")
    def preview(self, obj):
        return thumbnail(obj.image)


class NutritionFactInline(admin.TabularInline):
    model = NutritionFact
    extra = 1
    fields = ["nutrient", "value", "is_sub_item", "display_order"]


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ["preview", "name", "tagline", "category", "net_weight", "price", "mrp", "in_stock", "is_featured", "is_active", "updated_at"]
    list_display_links = ["preview", "name"]
    list_editable = ["price", "mrp", "in_stock", "is_featured", "is_active"]
    list_filter = ["category", "is_active", "in_stock", "is_featured"]
    search_fields = ["name", "tagline", "short_description", "description"]
    prepopulated_fields = {"slug": ["name", "tagline"]}
    filter_horizontal = ["benefits"]
    readonly_fields = ["large_preview", "created_at", "updated_at"]
    inlines = [ProductImageInline, NutritionFactInline]
    actions = ["mark_in_stock", "mark_out_of_stock", "hide_from_site", "show_on_site"]
    save_on_top = True
    fieldsets = [
        (None, {"fields": ["category", "name", "tagline", "slug", "short_description", "description"]}),
        ("Photo", {"fields": ["large_preview", "image"]}),
        ("Pricing & pack", {"fields": ["net_weight", "price", "mrp"]}),
        ("Highlights & details", {"fields": ["benefits", "ingredients", "allergen_info", "storage_instructions", "nutrition_basis"]}),
        ("Visibility", {"fields": ["is_active", "in_stock", "is_featured", "display_order"]}),
        ("Search engines (SEO)", {"fields": ["seo_title", "meta_description"], "classes": ["collapse"],
                                  "description": "Optional – leave empty and the title and description are made from the product name and short description."}),
        ("History", {"fields": ["created_at", "updated_at"], "classes": ["collapse"]}),
    ]

    @admin.display(description="")
    def preview(self, obj):
        return thumbnail(obj.image)

    @admin.display(description="Current photo")
    def large_preview(self, obj):
        return thumbnail(obj.image, size=180)

    @admin.action(description="Mark selected as in stock")
    def mark_in_stock(self, request, queryset):
        queryset.update(in_stock=True)

    @admin.action(description="Mark selected as out of stock")
    def mark_out_of_stock(self, request, queryset):
        queryset.update(in_stock=False)

    @admin.action(description="Hide selected from website")
    def hide_from_site(self, request, queryset):
        queryset.update(is_active=False)

    @admin.action(description="Show selected on website")
    def show_on_site(self, request, queryset):
        queryset.update(is_active=True)


@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    """Offers shown in the cart and at checkout. The best discount the cart qualifies for is applied automatically."""

    list_display = ["title", "discount_text", "min_order", "starts_at", "ends_at", "running", "is_active", "display_order"]
    list_editable = ["is_active", "display_order"]
    list_filter = ["is_active", "kind"]
    search_fields = ["title", "description"]
    fieldsets = [
        (None, {"fields": ["title", "description", "is_active", "display_order"]}),
        ("Discount", {"fields": ["kind", "value", "max_discount", "min_order"],
                      "description": "If several offers fit the cart, the one giving the biggest discount is applied (offers don't add up)."}),
        ("When", {"fields": ["starts_at", "ends_at"]}),
    ]

    @admin.display(description="Discount")
    def discount_text(self, obj):
        if obj.kind == Offer.Kind.NONE or not obj.value:
            return "Message only"
        if obj.kind == Offer.Kind.PERCENT:
            return f"{obj.value.normalize():f}% off" + (f" (up to {rupees(obj.max_discount)})" if obj.max_discount else "")
        return f"{rupees(obj.value)} off"

    @admin.display(description="On website now", boolean=True)
    def running(self, obj):
        return Offer.live().filter(pk=obj.pk).exists()


@admin.register(HomeSlide)
class HomeSlideAdmin(admin.ModelAdmin):
    list_display = ["preview", "__str__", "product", "display_order", "is_active"]
    list_display_links = ["preview", "__str__"]
    list_editable = ["display_order", "is_active"]
    fields = ["large_preview", "image", "title", "subtitle", "product", "display_order", "is_active"]
    readonly_fields = ["large_preview"]
    autocomplete_fields = ["product"]

    @admin.display(description="Photo")
    def preview(self, obj):
        return thumbnail(obj.image)

    @admin.display(description="Current photo")
    def large_preview(self, obj):
        return thumbnail(obj.image, 160)


@admin.register(Enquiry)
class EnquiryAdmin(admin.ModelAdmin):
    list_display = ["name", "phone", "email", "product", "created_at", "is_handled"]
    list_editable = ["is_handled"]
    list_filter = ["is_handled", "created_at"]
    search_fields = ["name", "phone", "email", "message"]
    readonly_fields = ["name", "phone", "email", "product", "message", "created_at"]


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    fieldsets = [
        ("Branding", {"fields": ["company_name", "logo_preview", "logo", "tagline"]}),
        ("Contact details", {"fields": ["phone", "email", "whatsapp", "address", "fssai_number", "grievance_officer"]}),
        ("Floating WhatsApp button", {"fields": ["whatsapp_button", "whatsapp_button_message"]}),
        ("Order alerts", {"fields": ["order_alert_email"]}),
        ("Home page", {"fields": ["hero_title", "hero_text"]}),
        ("Search engines (SEO)", {"fields": ["home_title", "home_description", "about_title", "about_description",
                                             "contact_title", "contact_description"],
                                  "description": "What Google shows for these pages: a title (best under 60 characters) and a description (120–160 characters)."}),
        ("Delivery", {"fields": ["delivery_charge", "free_delivery_above"]}),
        ("Payments", {"fields": ["allow_online", "razorpay_status", "allow_upi", "upi_id", "allow_cod"],
                      "description": "Checkout shows only the methods ticked here. Online payment (Razorpay) is selected by default."}),
    ]
    readonly_fields = ["logo_preview", "razorpay_status"]

    @admin.display(description="Razorpay keys")
    def razorpay_status(self, obj):
        if payments.enabled():
            mode = "test mode – no real money" if payments.key_id().startswith("rzp_test_") else "live"
            return status_badge(True, f"✅ Set in Render ({mode})")
        return status_badge(False, "❌ Not set – add RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in Render. "
                                   "Until then online payment isn't shown at checkout.")

    @admin.display(description="Current logo")
    def logo_preview(self, obj):
        return format_html('<img src="{}" style="height:60px">', obj.logo.url) if obj.logo else "Default Tejvika logo"

    def has_add_permission(self, request):
        return not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        # Skip the one-row list and open the settings form directly.
        return redirect("admin:catalog_sitesettings_change", SiteSettings.load().pk)

    def get_urls(self):
        test = self.admin_site.admin_view(require_POST(self.test_alerts_view))
        return [path("test-alerts/", test, name="catalog_sitesettings_test_alerts"), *super().get_urls()]

    def test_alerts_view(self, request):
        for channel, ok, detail in test_alert_channels(SiteSettings.load()):
            level = messages.SUCCESS if ok else messages.WARNING if ok is None else messages.ERROR
            self.message_user(request, f"{channel}: {detail}", level)
        return redirect("admin:catalog_sitesettings_change", SiteSettings.load().pk)


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    fields = ["product_name", "net_weight", "price", "quantity", "line_total"]
    readonly_fields = fields
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


class PaymentAppTapInline(admin.TabularInline):
    model = PaymentAppTap
    fields = ["created_at", "app", "device"]
    readonly_fields = fields
    extra = 0
    can_delete = False
    verbose_name_plural = "Payment app taps (which app the customer tried to pay with)"

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(PaymentAppTap)
class PaymentAppTapAdmin(admin.ModelAdmin):
    """Every payment app button customers tapped on the payment page. Nothing here can be edited."""

    list_display = ["created_at", "app", "device", "order_link", "order_paid"]
    list_filter = ["app", "device", "created_at"]
    search_fields = ["app", "order__id", "order__name", "order__phone"]
    date_hierarchy = "created_at"
    fields = ["created_at", "app", "device", "order_link", "order_paid", "user_agent"]
    readonly_fields = fields
    list_per_page = 50

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="Order", ordering="order")
    def order_link(self, obj):
        return format_html('<a href="{}">{} – {}</a>', reverse("admin:catalog_order_change", args=[obj.order_id]),
                           obj.order.number, obj.order.name)

    @admin.display(description="Payment")
    def order_paid(self, obj):
        return obj.order.get_payment_status_display()


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ["number", "name", "phone", "whatsapp_customer", "city", "total", "payment_status", "status", "created_at"]
    list_editable = ["status"]
    list_filter = ["status", "payment_status", "created_at"]
    search_fields = ["id", "name", "phone", "email", "city", "pincode"]
    readonly_fields = ["number", "user", "whatsapp_customer", "subtotal", "offer_title", "discount", "delivery_charge", "total", "payment_method",
                       "payment_status", "upi_payment", "razorpay_order_id", "razorpay_payment_id", "created_at", "alerts"]
    fields = ["number", "status", "user", "name", "phone", "whatsapp_customer", "email", "address", "city", "pincode", "notes",
              "subtotal", "offer_title", "discount", "delivery_charge", "total", "payment_method", "payment_status", "upi_payment", "razorpay_order_id",
              "razorpay_payment_id", "created_at", "alerts"]
    inlines = [OrderItemInline, PaymentAppTapInline]
    actions = ["mark_paid"]

    @admin.action(description="Mark selected as paid (UPI / cash received)")
    def mark_paid(self, request, queryset):
        site, count = SiteSettings.load(), 0
        for order in queryset.exclude(payment_status=Order.Payment.PAID):
            order.payment_status = Order.Payment.PAID
            order.save(update_fields=["payment_status"])
            notifications.notify_order_update(order, site, "paid")
            count += 1
        self.message_user(request, f"{count} order(s) marked as paid. Customers with an email get a payment receipt.",
                          messages.SUCCESS)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        # Status changed (on the order page or in the orders list): email the customer the update.
        if change and "status" in form.changed_data:
            notifications.notify_order_update(obj, SiteSettings.load(), obj.status)

    def get_urls(self):
        send_qr = self.admin_site.admin_view(self.send_upi_qr_view)
        return [path("<int:pk>/send-upi-qr/", send_qr, name="catalog_order_send_upi_qr"), *super().get_urls()]

    def send_upi_qr_view(self, request, pk):
        """Opens WhatsApp to the customer with the payment link (QR code for the exact amount) ready to send."""
        order = get_object_or_404(Order, pk=pk)
        pay_url = request.build_absolute_uri(reverse("catalog:upi_pay", args=[order.pay_token]))
        text = (f"Hi {order.name}, thank you for your order {order.number} from {SiteSettings.load().company_name}. "
                f"Please pay {rupees(order.total)} by UPI – scan the QR code or tap to pay: {pay_url}")
        return redirect(f"https://wa.me/{order.whatsapp_number}?text={quote(text)}")

    @admin.display(description="UPI payment")
    def upi_payment(self, obj):
        site = SiteSettings.load()
        if not obj.pk or obj.payment_status != Order.Payment.UNPAID:
            return "—"
        if not site.upi_id:
            return "Add your UPI ID in Site settings → Payments to make the QR code."
        qr = reverse("catalog:upi_qr", args=[obj.pay_token])
        return format_html(
            '<img src="{}" width="140" height="140" style="display:block;margin-bottom:8px;border:1px solid #ddd;border-radius:8px">'
            '<a class="button" href="{}" target="_blank" rel="noopener">💬 Send payment QR on WhatsApp</a> '
            '&nbsp;<a href="{}?download=1">⬇ Download QR image</a>'
            '<p style="color:#777;margin:6px 0 0">When the money arrives, use “Mark selected as paid” on the orders list.</p>',
            qr, reverse("admin:catalog_order_send_upi_qr", args=[obj.pk]), qr)

    @admin.display(description="Order no.", ordering="id")
    def number(self, obj):
        return obj.number

    @admin.display(description="Order alerts")
    def alerts(self, obj):
        link = format_html('<a href="{}?order__id__exact={}">See these messages in Sent messages →</a>',
                           reverse("admin:catalog_sentmessage_changelist"), obj.pk) if obj.pk else ""
        return format_html('<pre style="margin:0 0 6px;white-space:pre-wrap;font:inherit">{}</pre>{}', obj.alert_log or "Not sent yet", link)

    @admin.display(description="WhatsApp")
    def whatsapp_customer(self, obj):
        """Opens WhatsApp with a ready-made confirmation message to the customer."""
        if not obj.pk or not obj.whatsapp_number:
            return "—"
        site = SiteSettings.load()
        text = (f"Hi {obj.name}, thank you for your order {obj.number} from {site.company_name} "
                f"(total {rupees(obj.total)}). Your order is confirmed and we'll update you when it's shipped.")
        return format_html('<a href="https://wa.me/{}?text={}" target="_blank" rel="noopener">💬 Message</a>',
                           obj.whatsapp_number, quote(text))


class CustomerProfileInline(admin.StackedInline):
    model = CustomerProfile
    can_delete = False
    verbose_name = verbose_name_plural = "Customer details"


class PasswordStatusWidget(forms.Widget):
    """Shows only whether a password is set – not Django's scrambled password summary, which looks like a real password."""

    def render(self, name, value, attrs=None, renderer=None):
        if value and not value.startswith(UNUSABLE_PASSWORD_PREFIX):
            status, button = "✅ Set. Stored encrypted – nobody, including admins, can see it.", "Change password"
        else:
            status, button = "Not set – this customer signs in with Google.", "Set password"
        return format_html('<div style="padding-top:4px">{} &nbsp;<a class="button" href="../password/">{}</a></div>', status, button)


class CustomerUserChangeForm(UserChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password"].widget = PasswordStatusWidget()
        self.fields["password"].help_text = ""


admin.site.unregister(User)


@admin.register(User)
class CustomerUserAdmin(UserAdmin):
    """Website customers and staff. Use "Change password" on a customer to reset a forgotten password."""

    form = CustomerUserChangeForm
    inlines = [CustomerProfileInline]
    list_display = ["email", "first_name", "phone", "is_staff", "date_joined"]
    search_fields = ["username", "email", "first_name", "profile__phone"]

    @admin.display(description="Mobile")
    def phone(self, obj):
        return getattr(getattr(obj, "profile", None), "phone", "")


def status_badge(ok, text):
    colour = {True: "#1e7e34", False: "#c62828", None: "#8a6d3b"}[ok]
    return format_html('<b style="color:{}">{}</b>', colour, text)


@admin.register(SentMessage)
class SentMessageAdmin(admin.ModelAdmin):
    """Every alert the website tried to send, and whether it worked. Nothing here can be edited."""

    list_display = ["created_at", "channel", "recipient", "order_link", "result", "short_error", "is_test"]
    list_filter = ["ok", "channel", "is_test", "created_at"]
    search_fields = ["recipient", "content", "error", "order__id", "order__name"]
    date_hierarchy = "created_at"
    fields = ["created_at", "channel", "recipient", "order_link", "result", "is_test", "content", "error"]
    readonly_fields = fields
    list_per_page = 50

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="Result", ordering="ok")
    def result(self, obj):
        return status_badge(obj.ok, "✅ Sent" if obj.ok else "❌ Failed")

    @admin.display(description="Error")
    def short_error(self, obj):
        return obj.error[:120] + ("…" if len(obj.error) > 120 else "")

    @admin.display(description="Order", ordering="order")
    def order_link(self, obj):
        if not obj.order_id:
            return "—"
        return format_html('<a href="{}">{}</a>', reverse("admin:catalog_order_change", args=[obj.order_id]), obj.order.number)


@admin.register(WhatsAppTemplate)
class WhatsAppTemplateAdmin(admin.ModelAdmin):
    """WhatsApp templates: write the text here, send it to Meta for approval, then tick "use for orders"."""

    list_display = ["name", "language", "purpose", "status_display", "is_active", "updated_at"]
    list_filter = ["purpose", "status", "is_active"]
    actions = ["submit_to_meta", "refresh_from_meta", "send_test"]
    fields = ["name", "language", "purpose", "body", "placeholder_help", "meta_preview", "is_active",
              "status_display", "meta_message", "meta_id"]
    readonly_fields = ["placeholder_help", "meta_preview", "status_display", "meta_message", "meta_id"]

    def get_readonly_fields(self, request, obj=None):
        # Meta never allows renaming a template or changing its language – make a new one instead.
        locked = ["name", "language"] if obj and obj.meta_id else []
        return [*locked, *self.readonly_fields]

    @admin.display(description="Status", ordering="status")
    def status_display(self, obj):
        ok = {"approved": True, "rejected": False, "paused": False}.get(obj.status)
        return status_badge(ok, obj.get_status_display())

    @admin.display(description="Placeholders you can use")
    def placeholder_help(self, obj):
        rows = format_html_join("", "<tr><td><code>{{{}}}</code></td><td>{}</td><td style='color:#777'>e.g. {}</td></tr>",
                                ((name, label, sample) for name, (label, sample) in WhatsAppTemplate.PLACEHOLDERS.items()))
        return format_html('<table style="margin:0">{}</table>', rows)

    @admin.display(description="What Meta receives")
    def meta_preview(self, obj):
        if not obj or not obj.body:
            return "Save the template to see how it's sent to Meta."
        mapping = ", ".join(f"{{{{{i}}}}} = {{{name}}}" for i, name in enumerate(obj.placeholders(), 1))
        return format_html('<pre style="margin:0;white-space:pre-wrap;font:inherit">{}</pre><p style="color:#777;margin:6px 0 0">{}</p>',
                           obj.meta_text(), mapping)

    def _for_each(self, request, queryset, work, done):
        for template in queryset:
            try:
                work(template)
                template.refresh_from_db()
                self.message_user(request, f"{template}: {done(template)}", messages.SUCCESS)
            except Exception as error:
                self.message_user(request, f"{template}: {describe_error(error)}", messages.ERROR)

    @admin.action(description="Submit to Meta for approval")
    def submit_to_meta(self, request, queryset):
        self._for_each(request, queryset, notifications.submit_template,
                       lambda t: f"sent to Meta – {t.get_status_display()}. Use “Check status at Meta” in a few minutes.")

    @admin.action(description="Check status at Meta")
    def refresh_from_meta(self, request, queryset):
        self._for_each(request, queryset, notifications.refresh_template,
                       lambda t: f"{t.get_status_display()}{' – ' + t.meta_message if t.meta_message else ''}")

    @admin.action(description="Send a test message (to WHATSAPP_ALERT_TO)")
    def send_test(self, request, queryset):
        import os

        to = os.environ.get("WHATSAPP_ALERT_TO")
        if not (notifications.whatsapp_ready() and to):
            self.message_user(request, "Add WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID and WHATSAPP_ALERT_TO in Render first.", messages.ERROR)
            return
        values = notifications.sample_values(SiteSettings.load())
        jobs = [notifications.template_job(template, to, values) for template in queryset]
        for job, error in notifications._send_all(jobs, is_test=True):
            self.message_user(request, f"{job.content[:60]}… → {'sent' if error is None else error}",
                              messages.SUCCESS if error is None else messages.ERROR)


@admin.register(PolicyPage)
class PolicyPageAdmin(admin.ModelAdmin):
    """Terms, privacy, refund and shipping pages. They're a starting draft – have them checked before relying on them."""

    list_display = ["title", "view_on_site_link", "display_order", "is_published", "updated_at"]
    list_editable = ["display_order", "is_published"]
    prepopulated_fields = {"slug": ["title"]}

    @admin.display(description="Page")
    def view_on_site_link(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener">{}</a>', obj.get_absolute_url(), obj.get_absolute_url())
