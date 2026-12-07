# Tejvika website (Django)

Product catalogue website for Tejvika Enterprises. All products, categories, prices and photos are managed from the Django admin – no code changes needed.

## Run locally

```bash
cd tejvika
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt   # first time only
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_products        # loads the starting catalogue (safe to re-run)
.venv/bin/python manage.py createsuperuser      # if you don't have an admin login yet
.venv/bin/python manage.py runserver
```

- Website: http://127.0.0.1:8000/
- Admin: http://127.0.0.1:8000/admin/

## Managing products (in the admin)

| Task | Where |
| --- | --- |
| Add a new product | Products → **Add product**. Pick a category, name, flavour/tagline, photo, price, benefits. |
| Change price / stock / featured | Products list – edit price, MRP, in-stock, featured and visible directly in the table, then **Save**. |
| Change photo, description, ingredients | Open the product and edit. Extra photos and nutrition rows are at the bottom. |
| Hide a product without deleting it | Untick **Show on website** (or use the "Hide selected" action). |
| Out of stock | Untick **In stock** (or use "Mark selected as out of stock"). |
| New category (e.g. "Millet Snacks") | Categories → Add. |
| New badge (e.g. "Gluten Free") | Benefits → Add, then tick it on products. |
| Customer enquiries | Enquiries – tick **Is handled** once you've replied. |
| Company phone, email, address, WhatsApp | **Site settings** (in the Catalog section). |
| Logo, tagline, home page heading & intro | **Site settings** → Branding / Home page. |
| Delivery charge & free-delivery amount | **Site settings** → Delivery. |
| Customer orders | **Orders** – change status (New → Confirmed → Shipped → Delivered) from the list. |

Only products with a **price** that are **in stock** can be added to the cart; others show an "Enquire" button. Checkout is cash on delivery.

Leave **Price** empty to show "Price on request". If **MRP** is higher than the price, the site shows the discount automatically.

## Settings (environment variables)

| Variable | Purpose |
| --- | --- |
| `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, `DJANGO_ALLOWED_HOSTS` | Required for production |

## Going live

Set `DJANGO_DEBUG=0`, a strong `DJANGO_SECRET_KEY`, your domain in `DJANGO_ALLOWED_HOSTS`, run `manage.py collectstatic`, and serve with gunicorn behind nginx (nginx also serves `/static/` and `/media/`). Back up `db.sqlite3` and the `media/` folder.
