import re
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .accounts import check_login_code
from .models import Category, CustomerProfile, Enquiry, HomeSlide, LoginCode, Order, Product, SiteSettings


def setUpModule():
    # Send order alerts in the test's own thread (the real site sends them in a background thread).
    from unittest import mock

    from . import notifications

    global _alerts_patch
    _alerts_patch = mock.patch.object(notifications, "run_in_background", notifications._send_all)
    _alerts_patch.start()


def tearDownModule():
    _alerts_patch.stop()


def log_in_customer(client, email="asha@example.com", phone="9876543210"):
    """Checkout needs a logged-in customer with delivery details saved."""
    user = User.objects.create_user(email, email, "Makhana@2026!", first_name="Asha")
    CustomerProfile.objects.create(user=user, phone=phone, address="1 MG Road", city="Hyderabad", pincode="500001")
    client.force_login(user)
    return user


class CatalogTests(TestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="Makhana")
        self.product = Product.objects.create(category=self.cat, name="Roasted Makhana", tagline="Peri Peri Flavor", price=99, mrp=120)
        self.hidden = Product.objects.create(category=self.cat, name="Secret Snack", is_active=False)

    def test_slug_is_generated_and_unique(self):
        twin = Product.objects.create(category=self.cat, name="Roasted Makhana", tagline="Peri Peri Flavor")
        self.assertEqual(self.product.slug, "roasted-makhana-peri-peri-flavor")
        self.assertEqual(twin.slug, "roasted-makhana-peri-peri-flavor-2")

    def test_pages_render_and_hide_inactive_products(self):
        for url in [reverse("catalog:home"), reverse("catalog:product_list"), self.cat.get_absolute_url(),
                    reverse("catalog:about"), reverse("catalog:contact"), self.product.get_absolute_url()]:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertNotContains(response, "Secret Snack")
        self.assertEqual(self.client.get(self.hidden.get_absolute_url()).status_code, 404)
        self.assertContains(self.client.get(self.product.get_absolute_url()), "18% off")

    def test_enquiry_is_saved(self):
        response = self.client.post(reverse("catalog:contact"), {"name": "Asha", "phone": "9876543210", "message": "Bulk order", "product": self.product.pk})
        self.assertRedirects(response, reverse("catalog:contact"))
        self.assertEqual(Enquiry.objects.get().product, self.product)

    def test_admin_can_add_product(self):
        self.client.force_login(User.objects.create_superuser("boss", password="x"))
        data = {"category": self.cat.pk, "name": "Ragi Laddu", "slug": "", "nutrition_basis": "per 100g", "is_active": "on", "in_stock": "on",
                "display_order": 0, "gallery-TOTAL_FORMS": 0, "gallery-INITIAL_FORMS": 0, "nutrition-TOTAL_FORMS": 0, "nutrition-INITIAL_FORMS": 0}
        response = self.client.post(reverse("admin:catalog_product_add"), data)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and response.context["adminform"].form.errors)
        self.assertTrue(Product.objects.filter(slug="ragi-laddu").exists())


class CartAndCheckoutTests(TestCase):
    def setUp(self):
        cat = Category.objects.create(name="Makhana")
        self.makhana = Product.objects.create(category=cat, name="Roasted Makhana", tagline="Peri Peri Flavor", price=99, net_weight="80g")
        self.no_price = Product.objects.create(category=cat, name="Ragi Laddu")
        SiteSettings.objects.create(phone="+91 98765 43210", email="hello@tejvika.com", address="Hyderabad", delivery_charge=40, free_delivery_above=500)
        log_in_customer(self.client)

    def add(self, product, qty=1):
        return self.client.post(reverse("catalog:cart_add", args=[product.pk]), {"quantity": qty})

    def test_contact_details_come_from_admin_settings(self):
        response = self.client.get(reverse("catalog:home"))
        self.assertContains(response, "hello@tejvika.com")
        self.assertContains(response, "Hyderabad")
        self.assertContains(response, "Health in Every Bite")

    def test_add_update_remove(self):
        self.add(self.makhana, 2)
        self.add(self.makhana)
        response = self.client.get(reverse("catalog:cart"))
        self.assertContains(response, "₹297")
        self.assertContains(response, "₹40")  # delivery below the free-delivery threshold
        self.client.post(reverse("catalog:cart_update", args=[self.makhana.pk]), {"quantity": 6})
        self.assertContains(self.client.get(reverse("catalog:cart")), "Free")
        self.client.post(reverse("catalog:cart_remove", args=[self.makhana.pk]))
        self.assertContains(self.client.get(reverse("catalog:cart")), "Your cart is empty")

    def test_cannot_add_unpriced_or_out_of_stock(self):
        self.add(self.no_price)
        self.makhana.in_stock = False
        self.makhana.save()
        self.add(self.makhana)
        self.assertFalse(self.client.session.get("cart"))

    def test_checkout_creates_order_and_clears_cart(self):
        self.add(self.makhana, 2)
        response = self.client.post(reverse("catalog:checkout"), {
            "name": "Asha", "phone": "98765 43210", "address": "1 MG Road", "city": "Hyderabad", "pincode": "500001", "payment": "cod"})
        self.assertRedirects(response, reverse("catalog:order_success"))
        order = Order.objects.get()
        self.assertEqual((order.subtotal, order.delivery_charge, order.total), (198, 40, 238))
        self.assertEqual(order.items.get().product_name, "Roasted Makhana – Peri Peri Flavor")
        self.assertEqual(self.client.session["cart"], {})
        self.assertContains(self.client.get(reverse("catalog:order_success")), order.number)

    def test_checkout_validates_pincode(self):
        self.add(self.makhana)
        response = self.client.post(reverse("catalog:checkout"), {
            "name": "Asha", "phone": "9876543210", "address": "x", "city": "Hyd", "pincode": "12", "payment": "cod"})
        self.assertContains(response, "6-digit pincode")
        self.assertFalse(Order.objects.exists())

    def test_admin_settings_page_opens(self):
        self.client.force_login(User.objects.create_superuser("boss", password="x"))
        response = self.client.get(reverse("admin:catalog_sitesettings_changelist"), follow=True)
        self.assertContains(response, "Contact details")


class FavouritesTests(TestCase):
    def setUp(self):
        cat = Category.objects.create(name="Makhana")
        self.product = Product.objects.create(category=cat, name="Premium Makhana")

    def toggle(self):
        return self.client.post(reverse("catalog:favourite_toggle", args=[self.product.pk]), {"next": "/"})

    def test_toggle_adds_and_removes(self):
        self.assertContains(self.client.get(reverse("catalog:favourites")), "haven't saved any favourites")
        self.toggle()
        response = self.client.get(reverse("catalog:favourites"))
        self.assertContains(response, "Premium Makhana")
        self.assertContains(response, 'aria-pressed="true"')
        self.assertContains(response, 'class="icon-count">1<')
        self.toggle()
        self.assertContains(self.client.get(reverse("catalog:favourites")), "haven't saved any favourites")

    def test_works_for_products_without_price(self):
        # Favourites, unlike the cart, don't need a price or stock.
        self.toggle()
        self.assertEqual(self.client.session["favourites"], [self.product.pk])

    def test_hidden_product_drops_out_of_favourites_page(self):
        self.toggle()
        self.client.get("/")  # consume the "Added to favourites" flash message
        self.product.is_active = False
        self.product.save()
        self.assertNotContains(self.client.get(reverse("catalog:favourites")), "Premium Makhana")


class CloudinaryStorageTests(TestCase):
    def test_upload_url_and_delete(self):
        from unittest import mock

        from django.core.files.base import ContentFile

        from .storage import CloudinaryMediaStorage

        storage = CloudinaryMediaStorage()
        with mock.patch("cloudinary.uploader.upload") as upload, mock.patch("cloudinary.uploader.destroy") as destroy:
            name = storage.save("products/poha.jpg", ContentFile(b"img"))
            self.assertRegex(name, r"^products/poha_[0-9a-f]{8}\.jpg$")
            self.assertEqual(upload.call_args.kwargs["public_id"], f"tejvika/{name[:-4]}")
            storage.delete(name)
            destroy.assert_called_once_with(f"tejvika/{name[:-4]}", resource_type="image")
        with mock.patch.dict("os.environ", {"CLOUDINARY_URL": "cloudinary://key:secret@demo"}):
            import cloudinary
            cloudinary.reset_config()
            url = storage.url("products/poha_ab12cd34.jpg")
        cloudinary.reset_config()
        self.assertTrue(url.startswith("https://res.cloudinary.com/demo/image/upload/"), url)
        self.assertIn("f_auto", url)
        self.assertTrue(url.endswith("tejvika/products/poha_ab12cd34.jpg"), url)


class HealthCheckTests(TestCase):
    def test_healthz_is_ok_without_database_queries(self):
        with self.assertNumQueries(0):
            response = self.client.get("/healthz/")
        self.assertEqual((response.status_code, response.content), (200, b"ok"))


class OrderAlertTests(TestCase):
    def setUp(self):
        from unittest import mock

        from . import notifications

        # Send alerts straight away instead of in a background thread, so the test can check them.
        patcher = mock.patch.object(notifications, "run_in_background", notifications._send_all)
        patcher.start()
        self.addCleanup(patcher.stop)
        cat = Category.objects.create(name="Makhana")
        self.makhana = Product.objects.create(category=cat, name="Roasted Makhana", tagline="Peri Peri Flavor", price=99, net_weight="80g")
        SiteSettings.objects.create(email="hello@tejvika.com", whatsapp="919876543210", fssai_number="23626112000310")
        log_in_customer(self.client, email="buyer@example.com", phone="9000000009")

    def place_order(self, **extra):
        self.client.post(reverse("catalog:cart_add", args=[self.makhana.pk]), {"quantity": 2})
        data = {"name": "Asha", "phone": "98765 43210", "address": "1 MG Road", "city": "Hyderabad", "pincode": "500001",
                "payment": "cod", **extra}
        return self.client.post(reverse("catalog:checkout"), data, follow=True)

    def test_shop_and_customer_are_emailed(self):
        from django.core import mail

        response = self.place_order(email="asha@example.com")
        order = Order.objects.get()
        shop, customer = mail.outbox
        self.assertEqual(shop.to, ["hello@tejvika.com"])
        self.assertIn(order.number, shop.subject)
        self.assertIn("2 × Roasted Makhana – Peri Peri Flavor (80g) = ₹198", shop.body)
        self.assertIn("98765 43210", shop.body)
        self.assertEqual(customer.to, ["asha@example.com"])
        self.assertIn("Thank you for your order", customer.body)
        self.assertContains(response, "https://wa.me/919876543210?text=")

    def test_alert_email_setting_overrides_company_email_and_no_customer_email_without_address(self):
        from django.core import mail

        SiteSettings.objects.filter(pk=1).update(order_alert_email="orders@tejvika.com")
        self.place_order()
        self.assertEqual([m.to for m in mail.outbox], [["orders@tejvika.com"]])

    def test_whatsapp_alert_sent_when_configured_and_failures_do_not_break_checkout(self):
        import os
        from unittest import mock

        env = {"CALLMEBOT_PHONE": "+919876543210", "CALLMEBOT_API_KEY": "123"}
        with mock.patch.dict(os.environ, env), mock.patch("urllib.request.urlopen", side_effect=OSError("down")) as urlopen, \
                self.assertLogs("catalog.notifications", "ERROR"):
            response = self.place_order()
        self.assertIn("api.callmebot.com", urlopen.call_args.args[0])
        self.assertIn("❌ shop WhatsApp (CallMeBot): OSError: down", Order.objects.get().alert_log)
        self.assertIn("New+order+TJ", urlopen.call_args.args[0])
        self.assertContains(response, "Thank you, Asha")

    def test_automatic_whatsapp_via_cloud_api_to_shop_and_customer(self):
        import json
        import os
        from unittest import mock

        env = {"WHATSAPP_TOKEN": "tok", "WHATSAPP_PHONE_NUMBER_ID": "555", "WHATSAPP_ALERT_TO": "919000000001",
               "WHATSAPP_CUSTOMER_CONFIRMATION": "1", "CALLMEBOT_PHONE": "+91", "CALLMEBOT_API_KEY": "x"}
        with mock.patch.dict(os.environ, env), mock.patch("urllib.request.urlopen") as urlopen:
            self.place_order(notes="Ring\nthe bell")
        shop, customer = [call.args[0] for call in urlopen.call_args_list]
        self.assertEqual(shop.full_url, "https://graph.facebook.com/v26.0/555/messages")
        self.assertEqual(shop.headers["Authorization"], "Bearer tok")
        body = json.loads(shop.data)
        self.assertEqual((body["to"], body["template"]["name"]), ("919000000001", "new_order_alert"))
        values = [p["text"] for p in body["template"]["components"][0]["parameters"]]
        self.assertEqual(values, ["TJ00001", "₹198", "Asha", "98765 43210", "2 × Roasted Makhana – Peri Peri Flavor",
                                  "1 MG Road, Hyderabad - 500001"])
        body = json.loads(customer.data)
        self.assertEqual((body["to"], body["template"]["name"]), ("919876543210", "order_confirmation"))
        self.assertEqual([p["text"] for p in body["template"]["components"][0]["parameters"]], ["Asha", "TJ00001", "₹198"])

    def test_telegram_and_google_sheet(self):
        import json
        import os
        from unittest import mock

        env = {"TELEGRAM_BOT_TOKEN": " botbot:tok\n", "TELEGRAM_CHAT_IDS": "111, 222", "GOOGLE_SHEET_URL": "https://script.google.com/x/exec",
               "GOOGLE_SHEET_SECRET": "s3cret"}
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b"ok"
        with mock.patch.dict(os.environ, env), mock.patch("urllib.request.urlopen", return_value=response) as urlopen:
            self.place_order(phone="+91 98765 43210", notes="=HYPERLINK(1)")
        sent = [(call.args[0].full_url, json.loads(call.args[0].data)) for call in urlopen.call_args_list]
        telegram = [body for url, body in sent if url == "https://api.telegram.org/botbot:tok/sendMessage"]
        self.assertEqual([body["chat_id"] for body in telegram], ["111", "222"])
        self.assertTrue(telegram[0]["text"].startswith("🛒 New order TJ00001"))
        [sheet] = [body for url, body in sent if url == "https://script.google.com/x/exec"]
        self.assertEqual(sheet["secret"], "s3cret")
        self.assertEqual(sheet["headers"][0], "Order ID")
        f = sheet["fields"]
        self.assertEqual((f["Order ID"], f["Total Amount"], f["Quantity"], f["Unit Price"], f["Variant / SKU"]), ("TJ00001", 198.0, 2, 99.0, "80g"))
        self.assertEqual((f["Phone Number"], f["Notes"], f["Order Status"]), ("'+91 98765 43210", "'=HYPERLINK(1)", "New"))
        self.assertEqual(f["Shipping Address"], "1 MG Road, Hyderabad - 500001")
        log = Order.objects.get().alert_log
        self.assertIn("✅ Telegram to 111: sent", log)
        self.assertIn("✅ Google Sheet: sent", log)

    def test_admin_test_alerts_button_reports_each_channel(self):
        import io
        import os
        import urllib.error
        from unittest import mock

        self.client.force_login(User.objects.create_superuser("boss", password="x"))
        change_url = reverse("admin:catalog_sitesettings_change", args=[1])
        self.assertContains(self.client.get(change_url), "Send test alerts")
        error = urllib.error.HTTPError("u", 400, "Bad Request", {}, io.BytesIO(b'{"description":"chat not found"}'))
        env = {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_IDS": "111"}
        with mock.patch.dict(os.environ, env), mock.patch("urllib.request.urlopen", side_effect=error):
            response = self.client.post(reverse("admin:catalog_sitesettings_test_alerts"), follow=True)
        self.assertContains(response, "Telegram (111): HTTP 400: {&quot;description&quot;:&quot;chat not found&quot;}")
        self.assertContains(response, "Google Sheet: not set up")
        self.assertContains(response, "Email: not set up – BREVO_API_KEY is missing")

    def test_fssai_number_in_footer_and_admin_whatsapp_link(self):
        self.place_order()
        for page in ["catalog:home", "catalog:about"]:
            response = self.client.get(reverse(page))
            self.assertContains(response, "Reg. No. 23626112000310")
            self.assertContains(response, "img/fssai-logo")
        self.client.force_login(User.objects.create_superuser("boss", password="x"))
        self.assertContains(self.client.get(reverse("admin:catalog_order_changelist")), "https://wa.me/919876543210?text=Hi%20Asha")


class BrevoBackendTests(TestCase):
    def test_sends_through_api(self):
        import json
        from unittest import mock

        from django.core.mail import EmailMessage
        from django.test import override_settings

        with override_settings(EMAIL_BACKEND="catalog.mail.BrevoEmailBackend", BREVO_API_KEY="key"), \
                mock.patch("urllib.request.urlopen") as urlopen:
            EmailMessage("Hi", "Body", "Tejvika <orders@tejvika.com>", ["a@example.com"], reply_to=["b@example.com"]).send()
        request = urlopen.call_args.args[0]
        self.assertEqual(request.headers["Api-key"], "key")
        self.assertEqual(json.loads(request.data), {
            "sender": {"email": "orders@tejvika.com", "name": "Tejvika"}, "to": [{"email": "a@example.com"}],
            "subject": "Hi", "textContent": "Body", "replyTo": {"email": "b@example.com"}})

    def test_rejection_reason_is_kept(self):
        import io
        import urllib.error
        from unittest import mock

        from django.core.mail import EmailMessage
        from django.test import override_settings

        error = urllib.error.HTTPError("u", 403, "Forbidden", {}, io.BytesIO(b'{"code":"permission_denied"}'))
        with override_settings(EMAIL_BACKEND="catalog.mail.BrevoEmailBackend", BREVO_API_KEY="key"), \
                mock.patch("urllib.request.urlopen", side_effect=error), self.assertLogs("catalog.mail", "ERROR"), \
                self.assertRaisesMessage(RuntimeError, 'HTTP 403: {"code":"permission_denied"}'):
            EmailMessage("Hi", "Body", "a@b.com", ["c@d.com"]).send()


class CustomerAccountTests(TestCase):
    """Customers log in with a 6-digit code emailed to them – no passwords."""

    def setUp(self):
        cat = Category.objects.create(name="Makhana")
        self.makhana = Product.objects.create(category=cat, name="Roasted Makhana", tagline="Peri Peri Flavor", price=99, net_weight="80g")
        SiteSettings.objects.create(email="hello@tejvika.com")

    def request_code(self, email="Asha@Example.com", next_url=""):
        from django.core import mail

        response = self.client.post(reverse("catalog:login"), {"email": email, "next": next_url})
        self.code = re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1) if mail.outbox else None
        return response

    def enter_code(self, code=None, next_url=""):
        return self.client.post(reverse("catalog:login_verify"), {"code": code or self.code, "next": next_url})

    def complete_details(self, next_url, phone="+91 98765 43210"):
        return self.client.post(reverse("catalog:account_details"), {
            "name": "Asha Rao", "phone": phone, "address": "1 MG Road", "city": "Hyderabad",
            "pincode": "500001", "next": next_url, "welcome": "1"})

    def test_new_customer_logs_in_with_emailed_code_then_adds_details(self):
        from django.core import mail

        self.assertRedirects(self.request_code(), reverse("catalog:login_verify") + "?next=")
        self.assertEqual(mail.outbox[0].to, ["asha@example.com"])
        self.assertIn(self.code, mail.outbox[0].subject)
        self.assertContains(self.client.get(reverse("catalog:login_verify")), "asha@example.com")
        wrong = "000000" if self.code != "000000" else "111111"
        self.assertContains(self.enter_code(wrong), "That code is wrong or has expired")
        details = reverse("catalog:account_details") + "?next=%2Faccount%2F&welcome=1"
        self.assertRedirects(self.enter_code(), details)
        user = User.objects.get()
        self.assertEqual((user.username, user.email, user.has_usable_password()), ("asha@example.com", "asha@example.com", False))
        self.assertContains(self.client.get(details), "Complete your details")
        self.assertContains(self.client.post(details, {"name": "", "phone": "9876543210", "address": "", "city": "",
                                                       "pincode": "12", "welcome": "1"}), "6-digit pincode")
        self.assertRedirects(self.complete_details("/account/"), reverse("catalog:account"))
        self.assertContains(self.client.get(reverse("catalog:home")), "Account")
        # Returning customer: straight to their account.
        self.client.post(reverse("catalog:logout"))
        self.assertContains(self.client.get(reverse("catalog:home")), "Login")
        LoginCode.objects.update(created_at=timezone.now() - timedelta(minutes=2))  # past the resend wait
        self.request_code("asha@example.com")
        self.assertRedirects(self.enter_code(), reverse("catalog:account"))
        self.assertEqual(User.objects.count(), 1)

    def test_code_rules(self):
        from django.core import mail

        self.request_code()
        first = self.code
        self.assertContains(self.request_code(), "please wait a few seconds")  # resend too soon
        self.assertEqual(len(mail.outbox), 1)
        # Expired codes don't work.
        LoginCode.objects.update(created_at=timezone.now() - timedelta(minutes=11))
        self.assertContains(self.enter_code(first), "wrong or has expired")
        # A fresh code is locked after 5 wrong guesses, even if the right one comes next.
        self.request_code()
        wrong = "000000" if self.code != "000000" else "111111"
        for _ in range(5):
            self.enter_code(wrong)
        self.assertContains(self.enter_code(), "wrong or has expired")
        # A new code cancels the previous one, and each code works only once.
        LoginCode.objects.update(created_at=timezone.now() - timedelta(minutes=2))
        self.request_code()
        older = self.code
        LoginCode.objects.update(created_at=timezone.now() - timedelta(minutes=2))
        self.request_code()
        self.assertFalse(check_login_code("asha@example.com", older))
        self.assertTrue(check_login_code("asha@example.com", self.code))
        self.assertFalse(check_login_code("asha@example.com", self.code))
        # At most 5 codes per hour per email.
        LoginCode.objects.update(created_at=timezone.now() - timedelta(minutes=5))
        LoginCode.objects.bulk_create(LoginCode(email="asha@example.com", code_hash="x") for _ in range(5))
        self.assertContains(self.request_code(), "Too many codes requested")

    def test_email_failure_shows_a_message(self):
        from unittest import mock

        with mock.patch("catalog.accounts.EmailMessage.send", side_effect=OSError("down")), self.assertLogs("catalog.accounts", "ERROR"):
            response = self.client.post(reverse("catalog:login"), {"email": "asha@example.com"})
        self.assertContains(response, "couldn&#x27;t send the code")
        self.assertFalse(LoginCode.objects.exists())

    def test_existing_customer_with_password_account_uses_the_same_account(self):
        user = log_in_customer(self.client, email="asha@example.com")
        self.client.post(reverse("catalog:logout"))
        self.request_code("ASHA@example.com")
        self.assertRedirects(self.enter_code(), reverse("catalog:account"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_account_page_needs_login_and_old_signup_link_redirects(self):
        self.assertRedirects(self.client.get(reverse("catalog:account")), reverse("catalog:login") + "?next=/account/")
        self.assertRedirects(self.client.get("/account/signup/?next=/checkout/"), reverse("catalog:login") + "?next=/checkout/")

    def test_checkout_needs_login_then_details_and_orders_are_private(self):
        self.client.post(reverse("catalog:cart_add", args=[self.makhana.pk]), {"quantity": 2})
        self.assertRedirects(self.client.get(reverse("catalog:checkout")), reverse("catalog:login") + "?next=/checkout/")
        self.assertContains(self.client.get(reverse("catalog:cart")), 'data-auth-open="login" data-next="/checkout/"')
        self.request_code(next_url="/checkout/")
        self.assertRedirects(self.enter_code(next_url="/checkout/"), reverse("catalog:account_details") + "?next=%2Fcheckout%2F&welcome=1")
        self.assertRedirects(self.complete_details("/checkout/"), "/checkout/")
        response = self.client.get(reverse("catalog:checkout"))  # cart kept through login; details prefilled
        self.assertContains(response, 'value="Asha Rao"')
        self.assertContains(response, 'value="asha@example.com"')
        self.client.post(reverse("catalog:checkout"), {"name": "Asha Rao", "phone": "9876543210", "address": "1 MG Road",
                                                       "city": "Hyderabad", "pincode": "500001", "payment": "cod"})
        order = Order.objects.get()
        self.assertEqual((order.user.email, order.payment_status), ("asha@example.com", "cod"))
        response = self.client.get(reverse("catalog:account"))
        self.assertContains(response, order.number)
        self.assertContains(response, "2 × Roasted Makhana – Peri Peri Flavor")
        details = self.client.get(reverse("catalog:account_details"))
        self.assertContains(details, "✏️ Edit")
        self.assertNotContains(details, 'name="address"')  # read-only until Edit is clicked
        self.assertContains(self.client.get(reverse("catalog:account_details") + "?edit=1"), 'name="address"')
        self.client.post(reverse("catalog:logout"))
        log_in_customer(self.client, email="other@example.com", phone="9000000005")
        self.assertNotContains(self.client.get(reverse("catalog:account")), order.number)

    def test_home_slideshow_has_every_product_with_a_photo(self):
        cat = self.makhana.category
        for name in ["Low GI Poha", "Ragi Laddu"]:
            Product.objects.create(category=cat, name=name, image=f"products/{name}.jpg")
        Product.objects.create(category=cat, name="No Photo Bar")
        response = self.client.get(reverse("catalog:home"))
        self.assertContains(response, "hero-slide-caption", count=2)
        self.assertContains(response, 'data-interval="3000"')
        self.assertNotContains(response, "Show No Photo Bar")

    def test_home_slideshow_uses_uploaded_slides_when_there_are_any(self):
        Product.objects.create(category=self.makhana.category, name="Ragi Laddu", image="products/Ragi_Laddu.jpg")
        HomeSlide.objects.create(image="home/slides/a.jpg", title="Festive offer", product=self.makhana)
        HomeSlide.objects.create(image="home/slides/b.jpg")
        HomeSlide.objects.create(image="home/slides/hidden.jpg", title="Old banner", is_active=False)
        response = self.client.get(reverse("catalog:home"))
        self.assertContains(response, '<a class="hero-slide', count=2)
        self.assertContains(response, "Festive offer")
        self.assertContains(response, self.makhana.get_absolute_url())
        self.assertNotContains(response, "Old banner")
        self.assertNotContains(response, "Show Ragi Laddu")

    def test_popup_shown_only_to_visitors(self):
        response = self.client.get(reverse("catalog:home"))
        self.assertContains(response, 'id="auth-modal"')
        self.assertContains(response, 'name="email"')
        log_in_customer(self.client)
        self.assertNotContains(self.client.get(reverse("catalog:home")), 'id="auth-modal"')

    def test_external_next_links_are_ignored(self):
        self.request_code(next_url="https://evil.example.com/")
        self.assertRedirects(self.enter_code(next_url="https://evil.example.com/"),
                             reverse("catalog:account_details") + "?next=%2Faccount%2F&welcome=1")
        self.assertRedirects(self.complete_details("https://evil.example.com/"), reverse("catalog:account_details"),
                             fetch_redirect_response=False)

    def test_staff_still_use_password_for_admin_and_customers_cant_open_it(self):
        User.objects.create_superuser("admin", password="x-Strong-Pass-1")
        response = self.client.post(reverse("admin:login"), {"username": "admin", "password": "x-Strong-Pass-1", "next": "/admin/"})
        self.assertRedirects(response, "/admin/")
        self.client.post(reverse("catalog:logout"))
        customer = log_in_customer(self.client, phone="+91 98765 43210")
        self.assertNotEqual(self.client.get(reverse("admin:index")).status_code, 200)
        self.client.force_login(User.objects.get(username="admin"))
        self.assertContains(self.client.get(reverse("admin:auth_user_changelist")), "+91 98765 43210")
        self.assertContains(self.client.get(reverse("admin:auth_user_change", args=[customer.pk])), "Customer details")


class PaymentTests(TestCase):
    """Razorpay online payments and cash on delivery."""

    def setUp(self):
        import os
        from unittest import mock

        env = mock.patch.dict(os.environ, {"RAZORPAY_KEY_ID": "rzp_test_abc", "RAZORPAY_KEY_SECRET": "sekret",
                                           "RAZORPAY_WEBHOOK_SECRET": "hooksecret"})
        env.start()
        self.addCleanup(env.stop)
        cat = Category.objects.create(name="Makhana")
        self.makhana = Product.objects.create(category=cat, name="Roasted Makhana", price=99, net_weight="80g")
        SiteSettings.objects.create(email="hello@tejvika.com")
        self.customer = log_in_customer(self.client)
        self.client.post(reverse("catalog:cart_add", args=[self.makhana.pk]), {"quantity": 2})

    def checkout(self, payment="online", razorpay_reply=b'{"id": "order_TEST123"}'):
        from unittest import mock

        reply = mock.MagicMock()
        reply.__enter__.return_value.read.return_value = razorpay_reply
        data = {"name": "Asha", "phone": "9876543210", "email": "asha@example.com", "address": "1 MG Road",
                "city": "Hyderabad", "pincode": "500001", "payment": payment}
        with mock.patch("urllib.request.urlopen", return_value=reply) as urlopen:
            response = self.client.post(reverse("catalog:checkout"), data)
        self.razorpay_calls = urlopen.call_args_list
        return response

    def sign(self, message, secret="sekret"):
        import hashlib
        import hmac

        return hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()

    def pay(self, signature=None):
        return self.client.post(reverse("catalog:payment_done"), {
            "razorpay_order_id": "order_TEST123", "razorpay_payment_id": "pay_ABC",
            "razorpay_signature": signature or self.sign("order_TEST123|pay_ABC")})

    def webhook(self, signature=None, event="payment.captured"):
        import json

        body = json.dumps({"event": event, "payload": {"payment": {"entity": {"id": "pay_ABC", "order_id": "order_TEST123"}}}})
        return self.client.post(reverse("catalog:razorpay_webhook"), body, content_type="application/json",
                                HTTP_X_RAZORPAY_SIGNATURE=signature or self.sign(body, "hooksecret"))

    def test_checkout_offers_both_and_online_opens_razorpay(self):
        import base64
        import json

        from django.core import mail

        page = self.client.get(reverse("catalog:checkout"))
        self.assertContains(page, "Pay online – UPI, cards, net banking")
        self.assertContains(page, "Cash on delivery")
        self.assertRedirects(self.checkout(), reverse("catalog:payment"))
        request = self.razorpay_calls[0].args[0]
        self.assertEqual(request.full_url, "https://api.razorpay.com/v1/orders")
        self.assertEqual(request.headers["Authorization"], "Basic " + base64.b64encode(b"rzp_test_abc:sekret").decode())
        self.assertEqual(json.loads(request.data)["amount"], 19800)
        order = Order.objects.get()
        self.assertEqual((order.payment_status, order.razorpay_order_id), ("pending", "order_TEST123"))
        self.assertEqual(mail.outbox, [])  # no alerts until it's paid
        self.assertEqual(self.client.session["cart"], {str(self.makhana.pk): 2})  # cart kept until paid
        self.assertNotContains(self.client.get(reverse("catalog:account")), order.number)  # unpaid attempts are hidden
        page = self.client.get(reverse("catalog:payment"))
        self.assertContains(page, "checkout.razorpay.com/v1/checkout.js")
        self.assertContains(page, '"rzp_test_abc"')
        self.assertContains(page, '"order_TEST123"')
        self.assertContains(page, "amount: 19800")

    def test_genuine_payment_confirms_order_and_sends_alerts_once(self):
        from django.core import mail

        self.checkout()
        self.assertRedirects(self.pay(signature="forged"), reverse("catalog:payment"))
        self.assertEqual(Order.objects.get().payment_status, "pending")
        self.assertRedirects(self.pay(), reverse("catalog:order_success"))
        order = Order.objects.get()
        self.assertEqual((order.payment_status, order.razorpay_payment_id), ("paid", "pay_ABC"))
        self.assertEqual(len(mail.outbox), 2)  # shop + customer
        self.assertIn("Paid online", mail.outbox[0].body)
        self.assertFalse(self.client.session.get("cart"))
        self.assertContains(self.client.get(reverse("catalog:order_success")), "Your payment was successful")
        self.assertContains(self.client.get(reverse("catalog:account")), "paid online")
        self.webhook()  # Razorpay's webhook arriving afterwards doesn't send alerts again
        self.assertEqual(len(mail.outbox), 2)

    def test_webhook_confirms_payment_if_customer_closes_the_browser(self):
        from django.core import mail

        self.checkout()
        self.assertEqual(self.webhook(signature="forged").status_code, 400)
        self.assertEqual(Order.objects.get().payment_status, "pending")
        self.assertEqual(self.webhook().status_code, 200)
        self.assertEqual(Order.objects.get().payment_status, "paid")
        self.assertEqual(len(mail.outbox), 2)
        # If the browser does come back afterwards, the customer still gets the thank-you page, without repeat alerts.
        self.assertRedirects(self.pay(), reverse("catalog:order_success"))
        self.assertEqual(len(mail.outbox), 2)

    def test_switch_to_cash_on_delivery_and_plain_cod(self):
        from django.core import mail

        self.checkout()
        self.assertRedirects(self.client.post(reverse("catalog:payment_cod")), reverse("catalog:order_success"))
        order = Order.objects.get()
        self.assertEqual((order.payment_status, order.payment_method), ("cod", "Cash on delivery"))
        self.assertEqual(len(mail.outbox), 2)
        self.client.post(reverse("catalog:cart_add", args=[self.makhana.pk]))
        self.assertRedirects(self.checkout(payment="cod"), reverse("catalog:order_success"))
        self.assertEqual(self.razorpay_calls, [])  # COD never contacts Razorpay
        self.assertEqual(Order.objects.filter(payment_status="cod").count(), 2)

    def test_razorpay_down_keeps_cart_and_creates_no_order(self):
        from unittest import mock

        with mock.patch("catalog.payments.create_order", side_effect=OSError("down")), self.assertLogs("catalog.views", "ERROR"):
            response = self.client.post(reverse("catalog:checkout"), {"name": "Asha", "phone": "9876543210", "address": "x",
                                                                      "city": "Hyd", "pincode": "500001", "payment": "online"})
        self.assertContains(response, "Online payment isn&#x27;t available right now")
        self.assertFalse(Order.objects.exists())

    def test_without_keys_only_cash_on_delivery_is_offered(self):
        import os
        from unittest import mock

        with mock.patch.dict(os.environ, {"RAZORPAY_KEY_ID": "", "RAZORPAY_KEY_SECRET": ""}):
            page = self.client.get(reverse("catalog:checkout"))
            self.assertNotContains(page, "Pay online")
            self.assertEqual(self.checkout(payment="online").status_code, 200)  # not a valid choice now
        self.assertFalse(Order.objects.exists())



class FaviconTests(TestCase):
    def test_pages_link_the_brand_icon(self):
        response = self.client.get(reverse("catalog:home"))
        self.assertContains(response, 'rel="icon"')
        self.assertContains(response, "img/icon-512.png")
        self.assertRedirects(self.client.get("/favicon.ico"), "/static/img/favicon.ico", fetch_redirect_response=False, status_code=301)


class WhatsAppButtonTests(TestCase):
    def test_floating_button_follows_site_settings(self):
        site = SiteSettings.load()
        self.assertNotContains(self.client.get(reverse("catalog:home")), "wa-float")  # no number yet
        site.whatsapp = "919876543210"
        site.save()
        response = self.client.get(reverse("catalog:about"))
        self.assertContains(response, 'class="wa-float wa-bottom-right"')
        self.assertContains(response, "https://wa.me/919876543210?text=Hi%20Tejvika%2C%20I%20have%20a%20question.")
        site.whatsapp_button = "middle-left"
        site.save()
        self.assertContains(self.client.get(reverse("catalog:home")), 'class="wa-float wa-middle-left"')
        site.whatsapp_button = "off"
        site.save()
        self.assertNotContains(self.client.get(reverse("catalog:home")), "wa-float")
