from decimal import Decimal

from .models import Product

SESSION_KEY = "cart"
MAX_QTY = 50


class Cart:
    """Shopping cart kept in the visitor's session as {product_id: quantity}."""

    def __init__(self, request):
        self.session = request.session
        self.data = self.session.setdefault(SESSION_KEY, {})

    def add(self, product, quantity=1):
        key = str(product.pk)
        self.set(product, self.data.get(key, 0) + quantity)

    def set(self, product, quantity):
        key = str(product.pk)
        if quantity <= 0:
            self.data.pop(key, None)
        else:
            self.data[key] = min(quantity, MAX_QTY)
        self.session.modified = True

    def remove(self, product):
        self.set(product, 0)

    def clear(self):
        self.session[SESSION_KEY] = {}
        self.data = self.session[SESSION_KEY]

    def items(self):
        """Purchasable lines only; anything that went off sale or lost its price is dropped."""
        products = Product.objects.filter(
            pk__in=self.data.keys(), is_active=True, in_stock=True, price__isnull=False
        ).select_related("category")
        lines = []
        for product in products:
            qty = self.data[str(product.pk)]
            lines.append({"product": product, "quantity": qty, "line_total": product.price * qty})
        stale = set(self.data) - {str(line["product"].pk) for line in lines}
        for key in stale:
            self.data.pop(key)
        if stale:
            self.session.modified = True
        return lines

    @property
    def count(self):
        return sum(self.data.values())

    def subtotal(self, lines=None):
        return sum((line["line_total"] for line in (lines if lines is not None else self.items())), Decimal("0"))
