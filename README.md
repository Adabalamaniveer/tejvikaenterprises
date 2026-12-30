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

## Backing up the live website to this computer

`./backup_live.sh` copies everything from the live database (products, slides, settings, offers, customers, orders)
into `backups/tejvika-<date>.json` and makes the local `db.sqlite3` match it. Photos stay on Cloudinary.

- One-time setup: put the live `DATABASE_URL` (from Render → Environment) on one line in `~/.tejvika_live_db`
  and run `chmod 600 ~/.tejvika_live_db`. It lives outside the project, so it is never pushed.
- `./backup_live.sh --file-only` saves the backup file without touching the local database.
- The newest 60 backups are kept. They contain customer details – don't share them.
- Restore the live site from a backup:
  `DATABASE_URL="<live url>" .venv/bin/python manage.py loaddata backups/tejvika-<date>.json`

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
| Offers & discounts | **Offers** → Add offer: headline, % off or ₹ off (or message only), minimum order, optional end date. Shown in the cart and at checkout; the biggest discount the cart qualifies for is applied automatically. |
| Delivery charge & free-delivery amount | **Site settings** → Delivery. |
| Order alerts sent | **Sent messages** – every WhatsApp, Telegram, Google Sheet and email alert, with ✅ sent / ❌ failed and the exact error. |
| Which app customers paid with | **Payment app taps** – every GPay / PhonePe / Paytm / CRED / WhatsApp Pay button tapped on the UPI payment page, per order (also shown at the bottom of each order). |
| WhatsApp message text | **WhatsApp templates** – edit the text with placeholders like `{customer_name}`, then **Submit to Meta for approval** and **Check status at Meta**. |
| Customer orders | **Orders** – change status (New → Confirmed → Shipped → Delivered) from the list. **💬 Message** opens WhatsApp with a confirmation for the customer. |
| Order update emails to customers | Automatic: changing an order's status (Confirmed, Shipped, Delivered, Cancelled) or **Mark selected as paid** emails the customer, if they gave an email. Each one is listed in **Sent messages**. |
| FSSAI number (footer) | **Site settings** → Contact details. |
| Where order alerts are emailed | **Site settings** → Order alerts (empty = company email). |

Only products with a **price** that are **in stock** can be added to the cart; others show an "Enquire" button. Customers create an account (name, mobile, email, password) and log in with their email or mobile number + password, then pay online with Razorpay or choose cash on delivery. **Forgot password?** emails a reset link (needs `BREVO_API_KEY`).

Leave **Price** empty to show "Price on request". If **MRP** is higher than the price, the site shows the discount automatically.

## Going live on Render

The repo includes `render.yaml`, `build.sh` and `start.sh`. Render runs the site with gunicorn; the database and uploaded photos live on a persistent disk at `/var/data` (`DATA_DIR`), so they survive deploys. A paid plan (Starter) is required for the disk – the free plan wipes files on every restart.

1. Render dashboard → **New → Blueprint** → pick this GitHub repo. Render reads `render.yaml`.
2. When asked, enter `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_PASSWORD` (a strong one) and `DJANGO_SUPERUSER_EMAIL`. The admin login is created on first start.
3. On the first start, the catalogue is seeded automatically (only if the database is empty).
4. Check the site at `https://<service>.onrender.com`, then add your domain under **Settings → Custom Domains** and create the DNS records Render shows you at your domain registrar. Render issues the SSL certificate automatically.
5. Once HTTPS works on the domain, optionally set `DJANGO_HSTS_SECONDS=31536000`.

Environment variables used:

| Variable | Purpose |
| --- | --- |
| `DJANGO_DEBUG` | `0` in production |
| `DJANGO_SECRET_KEY` | Required when `DJANGO_DEBUG=0` (Render generates it) |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated domains, e.g. `tejvikaenterprises.in,www.tejvikaenterprises.in` |
| `DATA_DIR` | Folder for `db.sqlite3` and `media/` (`/var/data` on Render) |
| `DJANGO_HSTS_SECONDS` | Optional; enable only after HTTPS is confirmed |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` | Online payments at checkout (UPI, cards, net banking). Without them only cash on delivery is offered |
| `RAZORPAY_WEBHOOK_SECRET` | Confirms payments even if the customer closes the browser – webhook URL `https://tejvikaenterprises.in/payments/razorpay/webhook/`, events `payment.captured` and `order.paid` |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_IDS` | New-order alert on Telegram to each chat id (comma-separated) |
| `GOOGLE_SHEET_URL`, `GOOGLE_SHEET_SECRET` | Adds every order as a row in a Google Sheet – setup steps are in `google_sheet_orders.gs` |
| `BREVO_API_KEY` | Sends order emails via Brevo (Render's free plan blocks normal SMTP email) |
| `GOOGLE_CLIENT_ID` | "Sign in with Google" button and Google One Tap on the log-in forms. Google Cloud → APIs & Services → Credentials → OAuth client ID (Web application), with `https://tejvikaenterprises.in` under Authorised JavaScript origins |
| `DJANGO_FROM_EMAIL` | Sender for order emails; must be verified in Brevo |
| `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID` | Automatic WhatsApp messages through Meta's WhatsApp Cloud API |
| `WHATSAPP_ALERT_TO` | Shop's WhatsApp number (e.g. `919876543210`) – gets the shop-alert template for every order |
| `WHATSAPP_BUSINESS_ACCOUNT_ID` | WhatsApp Business Account ID – lets **WhatsApp templates** in the admin submit templates to Meta and check their status. Tick "use for orders" on a customer template to also message customers |
| `CALLMEBOT_PHONE`, `CALLMEBOT_API_KEY` | Free alternative owner alert (callmebot.com), used only if the Cloud API isn't set |

**Backups:** download `/var/data` regularly (Render Shell / SSH), or enable Render disk snapshots.
