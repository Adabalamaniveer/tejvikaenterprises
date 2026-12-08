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
