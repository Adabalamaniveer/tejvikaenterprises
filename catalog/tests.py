import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Category, CustomerProfile, Enquiry, HomeSlide, Order, PolicyPage, Product, SentMessage, SiteSettings, WhatsAppTemplate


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
        SiteSettings.objects.create(phone="+91 98765 43210", email="hello@tejvika.com", address="Hyderabad", delivery_charge=40, free_delivery_above=500, allow_cod=True)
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
        SiteSettings.objects.create(email="hello@tejvika.com", whatsapp="919876543210", fssai_number="23626112000310", allow_cod=True)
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
        self.assertIn("❌ WhatsApp (CallMeBot) to +919876543210: OSError: down", Order.objects.get().alert_log)
        self.assertIn("New+order+TJ", urlopen.call_args.args[0])
        self.assertContains(response, "Thank you, Asha")

    def test_automatic_whatsapp_via_cloud_api_to_shop_and_customer(self):
        import json
        import os
        from unittest import mock

        env = {"WHATSAPP_TOKEN": "tok", "WHATSAPP_PHONE_NUMBER_ID": "555", "WHATSAPP_ALERT_TO": "919000000001",
               "CALLMEBOT_PHONE": "+91", "CALLMEBOT_API_KEY": "x"}
        # The shop alert uses the approved new_order_alert template added by a migration; the customer one is added here.
        WhatsAppTemplate.objects.create(name="order_confirmation", purpose="customer", is_active=True, status="approved",
                                        body="Hi {customer_name}, thanks for order {order_number} of {total}. We'll call you soon.")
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
        messages = SentMessage.objects.filter(channel="WhatsApp")
        self.assertEqual(sorted(m.recipient for m in messages), ["919000000001", "919876543210"])
        self.assertTrue(all(m.ok and m.order_id == Order.objects.get().pk for m in messages))
        self.assertIn("[new_order_alert] New order TJ00001 – ₹198", messages.get(recipient="919000000001").content)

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
        self.assertIn("✅ Google Sheet to Orders sheet: sent", log)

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
        with mock.patch.dict(os.environ, env), mock.patch("urllib.request.urlopen", side_effect=error), \
                self.assertLogs("catalog.notifications", "ERROR"):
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


class UpiWhatsAppPaymentTests(TestCase):
    def setUp(self):
        cat = Category.objects.create(name="Makhana")
        self.makhana = Product.objects.create(category=cat, name="Roasted Makhana", price=99, net_weight="80g")
        SiteSettings.objects.create(email="hello@tejvika.com", whatsapp="919848637369", upi_id="tejvika@okaxis", allow_upi=True, allow_cod=True)
        log_in_customer(self.client, email="buyer@example.com", phone="9000000009")
        self.client.post(reverse("catalog:cart_add", args=[self.makhana.pk]), {"quantity": 2})

    def checkout(self, payment):
        return self.client.post(reverse("catalog:checkout"), {"name": "Asha", "phone": "98765 43210", "address": "1 MG Road",
                                                              "city": "Hyderabad", "pincode": "500001", "payment": payment}, follow=True)

    def test_upi_order_sends_customer_to_whatsapp_and_shop_gets_qr_tools(self):
        page = self.client.get(reverse("catalog:checkout"))
        self.assertContains(page, "Pay by UPI")
        self.assertContains(page, "Cash on delivery")
        response = self.checkout("upi")
        order = Order.objects.get()
        self.assertEqual((order.payment_status, order.payment_method), ("unpaid", "UPI (QR)"))
        # The customer stays on the website: payment section straight away, no WhatsApp redirect.
        self.assertContains(response, "Pay ₹198 by UPI")
        self.assertNotContains(response, "Send order on WhatsApp")
        self.assertNotContains(response, "window.location.href = document.getElementById")
        self.assertContains(response, reverse("catalog:upi_qr", args=[order.pay_token]))  # QR shown on the page
        self.assertContains(response, 'data-app="PhonePe"')
        self.assertTrue(SentMessage.objects.exists() or order.alert_log)  # shop alerts still go out

        pay = self.client.get(reverse("catalog:upi_pay", args=[order.pay_token]))
        # One-tap buttons for each UPI app: an Android intent for that exact app, and the iPhone link where there is one.
        self.assertContains(pay, "intent://pay?pa=tejvika%40okaxis&amp;pn=")
        self.assertContains(pay, "package=com.phonepe.app;end")
        self.assertContains(pay, 'data-ios="gpay://upi/pay?pa=tejvika%40okaxis')
        self.assertContains(pay, "package=com.whatsapp;end")
        self.assertContains(pay, "?download=1")
        self.assertContains(pay, "Pay ₹198")
        self.assertContains(pay, f'property="og:image" content="http://testserver/pay/{order.pay_token}/qr.png"')  # QR preview in WhatsApp
        self.assertContains(pay, "upi://pay?pa=tejvika%40okaxis&amp;pn=Tejvika+Enterprises&amp;am=198.00&amp;cu=INR&amp;tn=Order+TJ00001")
        qr = self.client.get(reverse("catalog:upi_qr", args=[order.pay_token]))
        self.assertEqual((qr.status_code, qr["Content-Type"]), (200, "image/png"))
        self.assertEqual(self.client.get(reverse("catalog:upi_pay", args=["forged-token"])).status_code, 404)

        # Each payment app tap is logged against the order.
        tap_url = reverse("catalog:upi_app_tap", args=[order.pay_token])
        with self.assertLogs("catalog.views", "INFO") as logs:
            self.assertEqual(self.client.post(tap_url, {"app": "PhonePe", "device": "Android"}).status_code, 204)
        self.assertIn("Order TJ00001: customer tapped PhonePe (Android)", logs.output[0])
        self.assertEqual(list(order.payment_taps.values_list("app", "device")), [("PhonePe", "Android")])
        self.assertEqual(self.client.post(tap_url, {}).status_code, 400)
        self.assertEqual(self.client.get(tap_url).status_code, 405)
        self.assertEqual(self.client.post(reverse("catalog:upi_app_tap", args=["forged"]), {"app": "x"}).status_code, 404)

        self.client.force_login(User.objects.create_superuser("boss", password="x"))
        change = self.client.get(reverse("admin:catalog_order_change", args=[order.pk]))
        self.assertContains(change, "Send payment QR on WhatsApp")
        self.assertContains(change, "Payment app taps")
        self.assertContains(self.client.get(reverse("admin:catalog_paymentapptap_changelist")), "PhonePe")
        send = self.client.get(reverse("admin:catalog_order_send_upi_qr", args=[order.pk]))
        self.assertTrue(send["Location"].startswith("https://wa.me/919876543210?text=Hi%20Asha"))
        self.assertIn("http%3A//testserver/pay/", send["Location"])
        self.client.post(reverse("admin:catalog_order_changelist"), {"action": "mark_paid", "_selected_action": [order.pk]})
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "paid")
        self.assertContains(self.client.get(reverse("catalog:upi_pay", args=[order.pay_token])), "is paid")

    def test_cod_can_be_switched_off_and_upi_needs_an_id(self):
        SiteSettings.objects.filter(pk=1).update(allow_cod=False)
        page = self.client.get(reverse("catalog:checkout"))
        self.assertNotContains(page, "Cash on delivery")
        self.assertNotContains(page, "cash on delivery")  # the note under the options only mentions what's offered
        self.assertContains(page, "buttons for your payment app")
        self.assertContains(self.checkout("cod"), "Select a valid choice")
        SiteSettings.objects.filter(pk=1).update(upi_id="")  # direct UPI needs an ID
        page = self.client.get(reverse("catalog:checkout"))
        self.assertNotContains(page, "Pay by UPI")
        self.assertNotContains(page, "Place order")  # nothing ticked and no Razorpay keys: no way to order online
        self.assertContains(page, "Online ordering is paused")


class SentMessagesAndTemplatesTests(TestCase):
    ENV = {"WHATSAPP_TOKEN": "tok", "WHATSAPP_PHONE_NUMBER_ID": "555", "WHATSAPP_ALERT_TO": "919000000001",
           "WHATSAPP_BUSINESS_ACCOUNT_ID": "777"}

    def setUp(self):
        SiteSettings.objects.create(email="hello@tejvika.com")
        self.client.force_login(User.objects.create_superuser("boss", password="x"))

    def meta_error(self):
        import io
        import urllib.error

        body = b'{"error":{"message":"API access blocked.","code":200}}'
        return urllib.error.HTTPError("u", 400, "Bad Request", {}, io.BytesIO(body))

    def test_failed_whatsapp_is_listed_in_sent_messages(self):
        import os
        from unittest import mock

        with mock.patch.dict(os.environ, self.ENV), mock.patch("urllib.request.urlopen", side_effect=self.meta_error()), \
                self.assertLogs("catalog.notifications", "ERROR"):
            self.client.post(reverse("admin:catalog_sitesettings_test_alerts"))
        message = SentMessage.objects.get(channel="WhatsApp")
        self.assertEqual((message.ok, message.is_test, message.recipient), (False, True, "919000000001"))
        self.assertIn("API access blocked", message.error)
        page = self.client.get(reverse("admin:catalog_sentmessage_changelist"))
        self.assertContains(page, "❌ Failed")
        self.assertContains(page, "API access blocked")
        self.assertEqual(self.client.get(reverse("admin:catalog_sentmessage_add")).status_code, 403)

    def test_missing_active_template_is_reported_not_silently_skipped(self):
        import os
        from unittest import mock

        WhatsAppTemplate.objects.update(is_active=False)
        with mock.patch.dict(os.environ, self.ENV):
            response = self.client.post(reverse("admin:catalog_sitesettings_test_alerts"), follow=True)
        self.assertContains(response, "no template is ticked")

    def test_template_placeholders_become_meta_variables(self):
        template = WhatsAppTemplate.objects.get(name="new_order_alert")  # added by a migration, already approved
        self.assertTrue(template.is_active)
        self.assertEqual(template.meta_text().splitlines()[:2], ["New order {{1}} – {{2}}", "Customer: {{3}} ({{4}})"])
        self.assertEqual(template.placeholders(), ["order_number", "total", "customer_name", "phone", "items", "full_address"])
        from django.core.exceptions import ValidationError

        for name, body, problem in [("Bad Name", "Hi {customer_name}.", "lowercase"),
                                    ("ok", "Hi {nickname}, thanks.", "Unknown placeholder"),
                                    ("ok", "{customer_name} ordered", "start or end"),
                                    ("ok", "Total is {total}", "start or end")]:
            with self.assertRaisesMessage(ValidationError, problem):
                WhatsAppTemplate(name=name, body=body).full_clean()
        # Editing approved text means it has to be approved again; until then messages still match the approved text.
        template.body = template.body.replace("Please check", "Kindly check")
        template.save()
        self.assertEqual(template.status, "draft")
        from .notifications import sample_values, template_job

        job = template_job(template, "91", sample_values(None))
        self.assertIn("Please check", job.content)

    def test_only_one_active_template_per_purpose(self):
        new = WhatsAppTemplate.objects.create(name="order_alert_v2", body="Order {order_number} placed.", is_active=True)
        self.assertEqual(list(WhatsAppTemplate.objects.filter(purpose="shop_alert", is_active=True)), [new])

    def test_submit_and_check_status_at_meta_from_admin(self):
        import json
        import os
        from unittest import mock

        template = WhatsAppTemplate.objects.create(name="order_alert_v2", body="Order {order_number} for {customer_name} placed.")
        changelist = reverse("admin:catalog_whatsapptemplate_changelist")
        created = mock.MagicMock()
        created.__enter__.return_value.read.return_value = b'{"id":"9001","status":"PENDING","category":"UTILITY"}'
        with mock.patch.dict(os.environ, self.ENV), mock.patch("urllib.request.urlopen", return_value=created) as urlopen:
            response = self.client.post(changelist, {"action": "submit_to_meta", "_selected_action": [template.pk]}, follow=True)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://graph.facebook.com/v26.0/777/message_templates")
        sent = json.loads(request.data)
        self.assertEqual((sent["name"], sent["category"], sent["components"][0]["text"]), ("order_alert_v2", "UTILITY", "Order {{1}} for {{2}} placed."))
        self.assertEqual(sent["components"][0]["example"]["body_text"], [["TJ01001", "Asha"]])
        self.assertContains(response, "Waiting for Meta")
        template.refresh_from_db()
        self.assertEqual((template.meta_id, template.status), ("9001", "pending"))

        status = mock.MagicMock()
        status.__enter__.return_value = mock.MagicMock()
        listing = {"data": [{"id": "9001", "name": "order_alert_v2", "language": "en", "status": "REJECTED", "rejected_reason": "INVALID_FORMAT"}]}
        with mock.patch.dict(os.environ, self.ENV), mock.patch("urllib.request.urlopen", return_value=status), \
                mock.patch("json.load", return_value=listing):
            response = self.client.post(changelist, {"action": "refresh_from_meta", "_selected_action": [template.pk]}, follow=True)
        self.assertContains(response, "Rejected: INVALID_FORMAT")
        # Meta's errors (e.g. a blocked app) are shown to the admin instead of crashing.
        with mock.patch.dict(os.environ, self.ENV), mock.patch("urllib.request.urlopen", side_effect=self.meta_error()):
            response = self.client.post(changelist, {"action": "refresh_from_meta", "_selected_action": [template.pk]}, follow=True)
        self.assertContains(response, "API access blocked")
        self.assertContains(self.client.get(reverse("admin:catalog_whatsapptemplate_change", args=[template.pk])), "{{1}} = {order_number}")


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

    def test_missing_sender_says_what_to_fix(self):
        from unittest import mock

        from django.core.mail import EmailMessage
        from django.test import override_settings

        with override_settings(EMAIL_BACKEND="catalog.mail.BrevoEmailBackend", BREVO_API_KEY="key"), \
                mock.patch("urllib.request.urlopen") as urlopen, self.assertLogs("catalog.mail", "ERROR"), \
                self.assertRaisesMessage(RuntimeError, "Set DJANGO_FROM_EMAIL in Render"):
            EmailMessage("Hi", "Body", "Tejvika Enterprises <webmaster@localhost>", ["c@d.com"]).send()
        urlopen.assert_not_called()


class CustomerAccountTests(TestCase):
    """Customers create an account, then log in with their email or mobile number and password."""

    def setUp(self):
        cat = Category.objects.create(name="Makhana")
        self.makhana = Product.objects.create(category=cat, name="Roasted Makhana", tagline="Peri Peri Flavor", price=99, net_weight="80g")
        SiteSettings.objects.create(email="hello@tejvika.com", allow_cod=True)

    PASSWORD = "Makhana@2026!"

    def sign_up(self, next_url="", email="Asha@Example.com", phone="+91 98765 43210", password=PASSWORD, confirm=None):
        return self.client.post(reverse("catalog:signup"), {
            "name": "Asha Rao", "phone": phone, "email": email, "password1": password,
            "password2": confirm or password, "next": next_url})

    def log_in(self, username, password=PASSWORD, next_url=""):
        return self.client.post(reverse("catalog:login"), {"username": username, "password": password, "next": next_url})

    def complete_details(self, next_url, phone="+91 98765 43210"):
        return self.client.post(reverse("catalog:account_details"), {
            "name": "Asha Rao", "phone": phone, "address": "1 MG Road", "city": "Hyderabad",
            "pincode": "500001", "next": next_url, "welcome": "1"})

    def test_new_customer_creates_account_then_adds_details(self):
        details = reverse("catalog:account_details") + "?next=%2Faccount%2F&welcome=1"
        self.assertRedirects(self.sign_up(), details)
        user = User.objects.get()
        self.assertEqual((user.username, user.email, user.first_name), ("asha@example.com", "asha@example.com", "Asha Rao"))
        self.assertTrue(user.check_password(self.PASSWORD))
        self.assertEqual(user.profile.phone_digits, "9876543210")
        self.assertContains(self.client.get(details), "Complete your details")
        self.assertContains(self.client.post(details, {"name": "", "phone": "9876543210", "address": "", "city": "",
                                                       "pincode": "12", "welcome": "1"}), "6-digit pincode")
        self.assertRedirects(self.complete_details("/account/"), reverse("catalog:account"))
        self.assertContains(self.client.get(reverse("catalog:home")), "Account")

    def test_returning_customer_logs_in_with_email_or_mobile(self):
        self.sign_up()
        self.complete_details("/account/")
        for username in ["asha@example.com", "ASHA@example.com", "9876543210", "+91 98765 43210"]:
            self.client.post(reverse("catalog:logout"))
            self.assertContains(self.client.get(reverse("catalog:home")), "Login")
            self.assertRedirects(self.log_in(username), reverse("catalog:account"), msg_prefix=username)
        self.client.post(reverse("catalog:logout"))
        self.assertContains(self.log_in("asha@example.com", "wrong-password"), "Wrong email / mobile number or password")
        self.assertContains(self.log_in("nobody@example.com"), "Wrong email / mobile number or password")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_signup_checks(self):
        self.assertContains(self.sign_up(confirm="Something-else-1"), "The two passwords don")
        self.assertContains(self.sign_up(password="12345678"), "too common")
        self.assertContains(self.sign_up(phone="12345"), "valid 10-digit mobile number")
        self.assertFalse(User.objects.exists())
        self.sign_up()
        self.client.post(reverse("catalog:logout"))
        self.assertContains(self.sign_up(email="asha@EXAMPLE.com", phone="9000000001"), "already exists")
        self.assertContains(self.sign_up(email="new@example.com", phone="98765 43210"), "already used by another account")
        self.assertEqual(User.objects.count(), 1)

    def test_account_page_needs_login(self):
        self.assertRedirects(self.client.get(reverse("catalog:account")), reverse("catalog:login") + "?next=/account/")
        self.assertContains(self.client.get(reverse("catalog:login") + "?next=/checkout/"), "/account/signup/?next=/checkout/")

    def test_checkout_needs_login_then_details_and_orders_are_private(self):
        self.client.post(reverse("catalog:cart_add", args=[self.makhana.pk]), {"quantity": 2})
        self.assertRedirects(self.client.get(reverse("catalog:checkout")), reverse("catalog:login") + "?next=/checkout/")
        self.assertContains(self.client.get(reverse("catalog:cart")), 'data-auth-open="login" data-next="/checkout/"')
        self.assertRedirects(self.sign_up(next_url="/checkout/"), reverse("catalog:account_details") + "?next=%2Fcheckout%2F&welcome=1")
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
        self.assertContains(response, 'id="popup_login_username"')
        self.assertContains(response, 'id="popup_signup_password2"')
        self.assertNotContains(response, "code")
        log_in_customer(self.client)
        self.assertNotContains(self.client.get(reverse("catalog:home")), 'id="auth-modal"')

    def test_external_next_links_are_ignored(self):
        self.assertRedirects(self.sign_up(next_url="https://evil.example.com/"),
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
        SiteSettings.objects.create(email="hello@tejvika.com", allow_cod=True)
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
        self.assertIn("Total: ₹198 (Paid)", mail.outbox[0].body)
        self.assertFalse(self.client.session.get("cart"))
        self.assertContains(self.client.get(reverse("catalog:order_success")), "Your payment was successful")
        self.assertContains(self.client.get(reverse("catalog:account")), "Total (paid)")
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


class PolicyPageTests(TestCase):
    def test_policy_pages_are_linked_and_filled_in_from_site_settings(self):
        SiteSettings.objects.create(email="sales@tejvika.in", phone="9398614620", address="Flat 204,\nKothapet-500035",
                                    fssai_number="23626112000310", grievance_officer="Greeshma Achanta")
        self.assertEqual([p.slug for p in PolicyPage.objects.all()], ["terms", "privacy", "refund-cancellation", "shipping-delivery"])
        home = self.client.get(reverse("catalog:home"))
        for page in PolicyPage.objects.all():
            self.assertContains(home, f'href="{page.get_absolute_url()}"')
        terms = self.client.get(reverse("catalog:policy", args=["terms"]))
        self.assertContains(terms, "<h1>Terms &amp; Conditions</h1>", html=False)
        self.assertContains(terms, "Greeshma Achanta, Tejvika Enterprises. Email sales@tejvika.in, phone 9398614620.")
        self.assertContains(terms, "Flat 204, Kothapet-500035. FSSAI Reg. No. 23626112000310")
        self.assertContains(terms, "<ul><li>Product photos are for illustration", html=False)
        self.assertNotContains(terms, "{grievance_officer}")
        PolicyPage.objects.filter(slug="privacy").update(is_published=False)
        self.assertEqual(self.client.get(reverse("catalog:policy", args=["privacy"])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("catalog:home")), '<a href="/policies/privacy/">Privacy Policy</a>')  # gone from the footer

    def test_checkout_and_signup_mention_the_terms(self):
        SiteSettings.objects.create()
        self.assertContains(self.client.get(reverse("catalog:signup")), "/policies/terms/")
        cat = Category.objects.create(name="Makhana")
        product = Product.objects.create(category=cat, name="Makhana", price=99)
        log_in_customer(self.client)
        self.client.post(reverse("catalog:cart_add", args=[product.pk]), {"quantity": 1})
        checkout = self.client.get(reverse("catalog:checkout"))
        self.assertContains(checkout, "By placing your order you agree to our")
        self.assertContains(checkout, "All sales are final")
        refund = self.client.get(reverse("catalog:policy", args=["refund-cancellation"]))
        self.assertContains(refund, "we don&#x27;t accept returns or exchanges")
        self.assertContains(refund, "You don&#x27;t need to send the product back")


class SearchEngineTests(TestCase):
    def test_sitemap_lists_visible_pages_only(self):
        cat = Category.objects.create(name="Makhana")
        shown = Product.objects.create(category=cat, name="Roasted Makhana", price=99)
        Product.objects.create(category=cat, name="Secret Bar", is_active=False)
        response = self.client.get("/sitemap.xml")
        self.assertEqual(response["Content-Type"], "application/xml")
        for url in ["https://testserver/", "https://testserver/products/", "https://testserver/about/",
                    f"https://testserver{shown.get_absolute_url()}", "https://testserver/policies/terms/"]:
            self.assertContains(response, f"<loc>{url}</loc>")
        self.assertNotContains(response, "secret-bar")
        self.assertNotContains(response, "/admin/")

    def test_robots_txt_points_to_sitemap_and_hides_private_pages(self):
        response = self.client.get("/robots.txt")
        self.assertContains(response, "Disallow: /admin/")
        self.assertContains(response, "Disallow: /checkout/")
        self.assertContains(response, "Sitemap: https://testserver/sitemap.xml")


class SeoTests(TestCase):
    def setUp(self):
        SiteSettings.objects.create()
        self.cat = Category.objects.create(name="Makhana", description="Crunchy fox nuts.")
        self.product = Product.objects.create(category=self.cat, name="Roasted Makhana", tagline="Peri Peri", price=99,
                                              net_weight="80g", short_description="Crunchy roasted makhana.")

    def head(self, url):
        import re

        html = self.client.get(url).content.decode()
        return (re.search(r"<title>(.*?)</title>", html).group(1),
                re.search(r'<meta name="description" content="(.*?)">', html).group(1),
                re.search(r'<link rel="canonical" href="(.*?)">', html).group(1))

    def test_each_page_has_its_own_title_and_description(self):
        pages = {url: self.head(url) for url in ["/", "/about/", "/contact/", "/products/", self.cat.get_absolute_url(),
                                                 self.product.get_absolute_url()]}
        self.assertEqual(len({title for title, _, _ in pages.values()}), len(pages))
        self.assertEqual(len({desc for _, desc, _ in pages.values()}), len(pages))
        self.assertEqual(pages["/"][0], "Tejvika Enterprises – Healthy Makhana &amp; Low GI Foods")
        self.assertIn("Hyderabad, Telangana", pages["/contact/"][0])
        self.assertEqual(pages["/category/makhana/"][0], "Buy Makhana Online | Tejvika Enterprises")
        self.assertEqual(pages[self.product.get_absolute_url()][1],
                         "Crunchy roasted makhana. 80g pack. Order online from Tejvika Enterprises, Hyderabad.")
        self.assertEqual(pages["/category/makhana/"][2], "https://testserver/category/makhana/")

    def test_admin_overrides_and_old_category_links_redirect(self):
        self.product.seo_title, self.product.meta_description = "Peri Peri Makhana 80g", "Spicy roasted fox nuts."
        self.product.save()
        self.assertEqual(self.head(self.product.get_absolute_url())[:2], ("Peri Peri Makhana 80g", "Spicy roasted fox nuts."))
        old = self.client.get("/products/?category=makhana&q=peri")
        self.assertRedirects(old, "/category/makhana/?q=peri", status_code=301)
        self.assertContains(self.client.get("/category/makhana/?q=peri"), "Roasted Makhana")
        self.assertEqual(self.client.get("/category/nope/").status_code, 404)

    def test_starting_categories_get_search_text_from_the_migration(self):
        from importlib import import_module

        seeds = import_module("catalog.migrations.0017_seed_category_seo").SEO
        self.assertTrue(all(len(t) <= 70 and len(d) <= 160 for t, d in seeds.values()))


class ForgotPasswordAndGoogleTests(TestCase):
    def setUp(self):
        SiteSettings.objects.create(email="hello@tejvika.com")
        self.user = User.objects.create_user("asha@example.com", email="asha@example.com", password="old-pass-123", first_name="Asha")
        CustomerProfile.objects.create(user=self.user, phone="9876543210", address="1 MG Road", city="Hyderabad", pincode="500001")

    def test_forgot_password_emails_a_link_that_sets_a_new_password(self):
        from django.core import mail

        self.assertContains(self.client.get(reverse("catalog:login")), reverse("catalog:password_reset"))
        self.assertContains(self.client.get("/"), "Forgot password?")  # in the log-in pop-up too
        response = self.client.post(reverse("catalog:password_reset"), {"email": "ASHA@example.com"})
        self.assertRedirects(response, reverse("catalog:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Hi Asha", mail.outbox[0].body)
        link = next(line for line in mail.outbox[0].body.splitlines() if "/account/password-reset/" in line).strip()
        page = self.client.get(link, follow=True)  # Django swaps the token for a session value, then shows the form
        self.assertContains(page, "Set a new password")
        done = self.client.post(page.redirect_chain[-1][0], {"new_password1": "brand-new-pass-9", "new_password2": "brand-new-pass-9"})
        self.assertRedirects(done, reverse("catalog:password_reset_complete"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("brand-new-pass-9"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)  # logged straight in
        self.client.logout()
        self.assertContains(self.client.get(link), "Link expired")  # each link works once

    def test_unknown_email_gets_the_same_answer_but_no_email(self):
        from django.core import mail

        response = self.client.post(reverse("catalog:password_reset"), {"email": "nobody@example.com"})
        self.assertRedirects(response, reverse("catalog:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(SentMessage.objects.get().error, "Not sent – no customer account uses this email address.")

    def test_older_account_with_email_only_as_username_gets_the_link(self):
        from django.core import mail

        old = User.objects.create_user("ravi@example.com", password="old-pass-123")  # email field left empty
        self.client.post(reverse("catalog:password_reset"), {"email": "Ravi@Example.com"})
        self.assertEqual(mail.outbox[-1].to, ["ravi@example.com"])
        old.refresh_from_db()
        self.assertEqual(old.email, "ravi@example.com")

    def test_reset_attempts_are_listed_in_sent_messages(self):
        from unittest import mock

        self.client.post(reverse("catalog:password_reset"), {"email": "asha@example.com"})
        self.assertTrue(SentMessage.objects.get(recipient="asha@example.com").ok)
        google_user = User.objects.create_user("ravi@gmail.com", email="ravi@gmail.com")  # made with Google, no password
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=RuntimeError("Brevo rejected the email")), \
                self.assertLogs("catalog.accounts", "ERROR"):
            response = self.client.post(reverse("catalog:password_reset"), {"email": google_user.email})
        self.assertRedirects(response, reverse("catalog:password_reset_done"))  # the customer still sees the normal page
        failed = SentMessage.objects.get(recipient="ravi@gmail.com")
        self.assertEqual((failed.ok, failed.error), (False, "Brevo rejected the email"))

    def test_google_button_only_when_client_id_is_set(self):
        self.assertNotContains(self.client.get(reverse("catalog:login")), "accounts.google.com/gsi/client")
        with self.settings(GOOGLE_CLIENT_ID="abc.apps.googleusercontent.com"):
            page = self.client.get(reverse("catalog:login"))
            self.assertContains(page, "accounts.google.com/gsi/client")
            self.assertContains(page, 'data-client_id="abc.apps.googleusercontent.com"')
            self.assertContains(page, 'class="g_id_signin"')

    def google_post(self, info, next_url="/cart/"):
        from unittest import mock

        with self.settings(GOOGLE_CLIENT_ID="abc.apps.googleusercontent.com"), \
                mock.patch("catalog.accounts.verify_google_credential", return_value=info):
            return self.client.post(reverse("catalog:google_login"), {"credential": "token", "next": next_url})

    def test_google_logs_in_existing_account_or_creates_one(self):
        response = self.google_post({"email": "Asha@Example.com", "name": "Asha G"})
        self.assertRedirects(response, "/cart/", fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)
        self.client.logout()

        response = self.google_post({"email": "ravi@gmail.com", "name": "Ravi Kumar"})
        ravi = User.objects.get(email="ravi@gmail.com")
        self.assertEqual(ravi.first_name, "Ravi Kumar")
        self.assertFalse(ravi.has_usable_password())
        self.assertTrue(response["Location"].startswith(reverse("catalog:account_details")))  # asks for phone and address

    def test_google_rejected_tokens_and_staff_accounts(self):
        response = self.google_post(None)
        self.assertRedirects(response, reverse("catalog:login"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)
        User.objects.create_user("boss", email="boss@tejvika.com", password="x", is_staff=True)
        self.google_post({"email": "boss@tejvika.com", "name": "Boss"})
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_google_token_must_be_for_this_site(self):
        from unittest import mock

        from .accounts import verify_google_credential

        def google_says(info):
            response = mock.MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(info).encode()
            return mock.patch("urllib.request.urlopen", return_value=response)

        good = {"aud": "abc.apps.googleusercontent.com", "iss": "https://accounts.google.com", "email": "a@b.com", "email_verified": "true"}
        with self.settings(GOOGLE_CLIENT_ID="abc.apps.googleusercontent.com"), self.assertLogs("catalog.accounts", "WARNING"):
            with google_says(good):
                self.assertEqual(verify_google_credential("t")["email"], "a@b.com")
            with google_says({**good, "aud": "someone-else"}):
                self.assertIsNone(verify_google_credential("t"))
            with google_says({**good, "email_verified": "false"}):
                self.assertIsNone(verify_google_credential("t"))

    def test_checkout_and_details_forms_have_autofill_hints(self):
        from .forms import CheckoutForm

        html = str(CheckoutForm())
        for hint in ["name", "tel", "email", "street-address", "address-level2", "postal-code"]:
            self.assertIn(f'autocomplete="{hint}"', html)

    def test_payment_app_logos(self):
        from django.contrib.staticfiles import finders

        from .views import UPI_APPS

        for name, logo, *_ in UPI_APPS:
            self.assertTrue(finders.find(f"img/pay/{logo}"), name)


class OrderUpdateEmailTests(TestCase):
    def setUp(self):
        from decimal import Decimal

        SiteSettings.objects.create(email="sales@tejvika.com", phone="9398614620")
        self.order = Order.objects.create(name="Asha", phone="9876543210", email="asha@example.com", address="1 MG Road",
                                          city="Hyderabad", pincode="500001", subtotal=Decimal("198"), total=Decimal("198"),
                                          payment_method="UPI (QR)", payment_status=Order.Payment.UNPAID)
        self.client.force_login(User.objects.create_superuser("boss", password="x"))

    def change_status(self, status):
        url = reverse("admin:catalog_order_changelist")
        return self.client.post(url, {"form-TOTAL_FORMS": "1", "form-INITIAL_FORMS": "1", "form-0-id": self.order.pk,
                                      "form-0-status": status, "_save": "Save"})

    def test_status_changes_and_payment_email_the_customer(self):
        from django.core import mail

        self.client.post(reverse("admin:catalog_order_changelist"), {"action": "mark_paid", "_selected_action": [self.order.pk]})
        self.assertEqual(mail.outbox[-1].subject, "Payment received for order TJ00001")
        self.assertIn("We've received your payment of ₹198", mail.outbox[-1].body)
        self.change_status("shipped")
        self.assertEqual(mail.outbox[-1].subject, "Your order TJ00001 has been shipped")
        self.assertIn("1 MG Road, Hyderabad - 500001", mail.outbox[-1].body)
        self.assertEqual(mail.outbox[-1].to, ["asha@example.com"])
        self.assertEqual(len(mail.outbox), 2)
        self.change_status("shipped")  # nothing changed – no email
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(SentMessage.objects.filter(order=self.order, ok=True).count(), 2)  # listed in Sent messages

    def test_no_email_address_no_email(self):
        from django.core import mail

        Order.objects.filter(pk=self.order.pk).update(email="")
        self.change_status("confirmed")
        self.assertEqual(Order.objects.get().status, "confirmed")
        self.assertEqual(len(mail.outbox), 0)


class UserAdminPasswordTests(TestCase):
    def test_user_page_shows_password_status_not_the_hash(self):
        self.client.force_login(User.objects.create_superuser("boss", password="x"))
        customer = User.objects.create_user("asha@example.com", "asha@example.com", "Makhana@2026!")
        page = self.client.get(reverse("admin:auth_user_change", args=[customer.pk]))
        self.assertContains(page, "nobody, including admins, can see it")
        self.assertNotContains(page, "pbkdf2")
        self.assertNotContains(page, customer.password[-20:])
        google = User.objects.create_user("ravi@gmail.com", "ravi@gmail.com")
        self.assertContains(self.client.get(reverse("admin:auth_user_change", args=[google.pk])), "signs in with Google")
        self.assertEqual(self.client.get(reverse("admin:auth_user_password_change", args=[customer.pk])).status_code, 200)


class PaymentChoiceTests(TestCase):
    def test_only_razorpay_by_default_others_when_ticked_in_admin(self):
        import os
        from unittest import mock

        from django.core.exceptions import ValidationError

        site = SiteSettings.objects.create(email="hello@tejvika.com", upi_id="tejvika@okaxis")
        Product.objects.create(category=Category.objects.create(name="Makhana", slug="makhana"), name="Makhana", slug="m", price=99)
        log_in_customer(self.client)
        self.client.post(reverse("catalog:cart_add", args=[Product.objects.get().pk]), {"quantity": 1})
        with mock.patch.dict(os.environ, {"RAZORPAY_KEY_ID": "rzp_test_abc", "RAZORPAY_KEY_SECRET": "s"}):
            page = self.client.get(reverse("catalog:checkout"))
            self.assertContains(page, 'value="online" required id="id_payment_0" checked')
            self.assertNotContains(page, "Cash on delivery")
            self.assertNotContains(page, "Pay by UPI")
            SiteSettings.objects.filter(pk=site.pk).update(allow_upi=True, allow_cod=True)
            page = self.client.get(reverse("catalog:checkout"))
            self.assertContains(page, "Pay by UPI")
            self.assertContains(page, "Cash on delivery")
            self.assertContains(page, 'value="online" required id="id_payment_0" checked')  # still the default

            self.client.force_login(User.objects.create_superuser("boss", password="x"))
            self.assertContains(self.client.get(reverse("admin:catalog_sitesettings_change", args=[site.pk])),
                                "Set in Render (test mode")
        with self.assertRaises(ValidationError):
            SiteSettings(allow_upi=True, upi_id="").clean()


class OfferTests(TestCase):
    def setUp(self):
        SiteSettings.objects.create(email="hello@tejvika.com", allow_cod=True, delivery_charge=40, free_delivery_above=1000)
        self.product = Product.objects.create(category=Category.objects.create(name="Makhana", slug="makhana"),
                                              name="Makhana", slug="m", price=250)
        log_in_customer(self.client)

    def add_to_cart(self, quantity):
        self.client.post(reverse("catalog:cart_add", args=[self.product.pk]), {"quantity": quantity})

    def test_best_offer_is_applied_and_saved_on_the_order(self):
        from datetime import timedelta
        from decimal import Decimal

        from django.core import mail
        from django.utils import timezone

        from .models import Offer

        Offer.objects.create(title="₹50 off above ₹499", kind="flat", value=50, min_order=499)
        Offer.objects.create(title="10% off up to ₹60", kind="percent", value=10, max_discount=60, min_order=0)
        Offer.objects.create(title="Free gift above ₹2000", kind="none")
        Offer.objects.create(title="Expired", kind="flat", value=500, ends_at=timezone.now() - timedelta(days=1))
        Offer.objects.create(title="Switched off", kind="flat", value=500, is_active=False)
        Offer.objects.create(title="Coming soon", kind="flat", value=500, starts_at=timezone.now() + timedelta(days=1))

        self.add_to_cart(1)  # ₹250: only the 10% offer fits → ₹25 off
        cart = self.client.get(reverse("catalog:cart"))
        self.assertContains(cart, "Offer: 10% off up to ₹60")
        self.assertContains(cart, "−₹25")
        self.assertContains(cart, "Add ₹249 more to unlock")
        self.assertContains(cart, "Free gift above ₹2000")
        self.assertNotContains(cart, "Expired")
        self.assertNotContains(cart, "Switched off")
        self.assertNotContains(cart, "Coming soon")

        self.add_to_cart(2)  # ₹750: 10% (capped at ₹60) beats the flat ₹50
        page = self.client.get(reverse("catalog:checkout"))
        self.assertContains(page, "−₹60")
        self.assertContains(page, "A bigger offer is already applied")
        self.client.post(reverse("catalog:checkout"), {"name": "Asha", "phone": "9876543210", "email": "asha@example.com",
                                                       "address": "1 MG Road", "city": "Hyderabad", "pincode": "500001",
                                                       "payment": "cod"})
        order = Order.objects.get()
        self.assertEqual((order.subtotal, order.discount, order.delivery_charge, order.total),
                         (Decimal("750"), Decimal("60"), Decimal("40"), Decimal("730")))
        self.assertEqual(order.offer_title, "10% off up to ₹60")
        self.assertIn("Offer (10% off up to ₹60): -₹60", mail.outbox[-1].body)

    def test_live_offers_on_the_home_page(self):
        from .models import Offer

        self.assertNotContains(self.client.get("/"), "Today's offers")  # no section until an offer is added
        Offer.objects.create(title="10% off above ₹499", kind="percent", value=10, max_discount=100, min_order=499)
        Offer.objects.create(title="Flat ₹50 off", kind="flat", value=50)
        Offer.objects.create(title="Free cookies with honey", kind="none")
        Offer.objects.create(title="Hidden one", kind="flat", value=5, is_active=False)
        home = self.client.get("/")
        self.assertContains(home, "Today's offers")
        self.assertContains(home, '<span class="offer-big">10%</span>')
        self.assertContains(home, '<span class="offer-big">₹50</span>')
        self.assertContains(home, '<span class="offer-big">🎁</span>')
        self.assertContains(home, "On orders above ₹499")
        self.assertContains(home, "Up to ₹100 off")
        self.assertNotContains(home, "Hidden one")

    def test_offer_rules_in_admin(self):
        from django.core.exceptions import ValidationError

        from .models import Offer

        for bad in [Offer(title="x", kind="percent"), Offer(title="x", kind="percent", value=150)]:
            with self.assertRaises(ValidationError):
                bad.clean()
        Offer(title="Just a message", kind="none").clean()
        self.client.force_login(User.objects.create_superuser("boss", password="x"))
        Offer.objects.create(title="10% off", kind="percent", value=10, max_discount=100)
        self.assertContains(self.client.get(reverse("admin:catalog_offer_changelist")), "10% off (up to ₹100)")
