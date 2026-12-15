"""sitemap.xml for Google and other search engines: the main pages, every visible product and category, and the policies."""
from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from .models import Category, PolicyPage, Product


class HttpsSitemap(Sitemap):
    protocol = "https"


class StaticPagesSitemap(HttpsSitemap):
    changefreq = "weekly"

    def items(self):
        return ["catalog:home", "catalog:product_list", "catalog:about", "catalog:contact"]

    def location(self, name):
        return reverse(name)

    def priority(self, name):
        return 1.0 if name == "catalog:home" else 0.8


class ProductSitemap(HttpsSitemap):
    changefreq = "weekly"
    priority = 0.9

    def items(self):
        return Product.objects.filter(is_active=True, category__is_active=True)

    def lastmod(self, product):
        return product.updated_at


class CategorySitemap(HttpsSitemap):
    changefreq = "weekly"
    priority = 0.7

    def items(self):
        return Category.objects.filter(is_active=True)


class PolicySitemap(HttpsSitemap):
    changefreq = "yearly"
    priority = 0.3

    def items(self):
        return PolicyPage.objects.filter(is_published=True)

    def lastmod(self, page):
        return page.updated_at


SITEMAPS = {"pages": StaticPagesSitemap, "products": ProductSitemap, "categories": CategorySitemap, "policies": PolicySitemap}
