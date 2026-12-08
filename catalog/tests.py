from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Category, Enquiry, Order, Product, SiteSettings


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
            "name": "Asha", "phone": "98765 43210", "address": "1 MG Road", "city": "Hyderabad", "pincode": "500001"})
        self.assertRedirects(response, reverse("catalog:order_success"))
        order = Order.objects.get()
        self.assertEqual((order.subtotal, order.delivery_charge, order.total), (198, 40, 238))
        self.assertEqual(order.items.get().product_name, "Roasted Makhana – Peri Peri Flavor")
        self.assertEqual(self.client.session["cart"], {})
        self.assertContains(self.client.get(reverse("catalog:order_success")), order.number)

    def test_checkout_validates_pincode(self):
        self.add(self.makhana)
        response = self.client.post(reverse("catalog:checkout"), {
            "name": "Asha", "phone": "9876543210", "address": "x", "city": "Hyd", "pincode": "12"})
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

    def place_order(self, **extra):
        self.client.post(reverse("catalog:cart_add", args=[self.makhana.pk]), {"quantity": 2})
        data = {"name": "Asha", "phone": "98765 43210", "address": "1 MG Road", "city": "Hyderabad", "pincode": "500001", **extra}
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
        row = dict(zip(sheet["headers"], sheet["row"]))
        self.assertEqual((row["Order no."], row["Total"], row["Phone"], row["Notes"]), ("TJ00001", 198.0, "'+91 98765 43210", "'=HYPERLINK(1)"))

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
        self.assertContains(self.client.get(reverse("catalog:home")), "FSSAI Reg. No. 23626112000310")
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
