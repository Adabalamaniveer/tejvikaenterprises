SESSION_KEY = "favourites"


class Favourites:
    """Products a visitor has hearted, kept in their session as a list of product ids."""

    def __init__(self, request):
        self.session = request.session
        self.ids = self.session.setdefault(SESSION_KEY, [])

    def toggle(self, product):
        """Add or remove the product; returns True if it is now a favourite."""
        if product.pk in self.ids:
            self.ids.remove(product.pk)
            added = False
        else:
            self.ids.append(product.pk)
            added = True
        self.session.modified = True
        return added

    def __contains__(self, product):
        return product.pk in self.ids

    @property
    def count(self):
        return len(self.ids)
