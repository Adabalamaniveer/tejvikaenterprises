from django.db import migrations

# The refund page switches to "no returns" – only if it still has the first draft's text (admin edits are kept).
OLD = """Because our products are food, we can't take back opened or used items for hygiene and safety reasons. We will always put things right if something is wrong with your order.

## Cancelling an order
- You can cancel free of charge before your order is dispatched – message us on WhatsApp or call {phone} with your order number.
- Once an order is dispatched it can't be cancelled.

## Damaged, wrong or expired items
- Tell us within 48 hours of delivery, with your order number and photos of the product and packaging.
- After checking, we will send a replacement or give you a refund, as you prefer.
- We can't accept returns for change of mind, or for products that have been opened (unless they were faulty).

## Refunds
- Refunds go back to the original payment method – UPI/online payments to the same account, and cash-on-delivery orders by UPI to a number you give us.
- We start the refund within 2 business days of approving it; banks usually take 5–7 business days to show it.

## Contact
{grievance_officer}, {company}. Email {email}, phone {phone}."""

NEW = """All sales are final. As a new company, and because our products are food, we don't accept returns or exchanges – including for change of mind or for opened products.

## Cancelling an order
- You can cancel free of charge before your order is dispatched – message us on WhatsApp or call {phone} with your order number. Any amount paid is refunded in full.
- Once an order is dispatched it can't be cancelled.

## If an item arrives damaged or wrong
Our no-returns policy doesn't affect your rights if a product arrives damaged, tampered with, past its expiry date, or isn't what you ordered:
- Tell us within 48 hours of delivery, with your order number and photos of the product and packaging.
- After checking, we'll send a replacement or refund that item. You don't need to send the product back.

## Refunds
- Refunds (for cancelled orders and the cases above) go back to the original payment method – UPI/online payments to the same account, and cash-on-delivery orders by UPI to a number you give us.
- We start the refund within 2 business days of approving it; banks usually take 5–7 business days to show it.

## Contact
{grievance_officer}, {company}. Email {email}, phone {phone}."""


def update(apps, schema_editor):
    apps.get_model("catalog", "PolicyPage").objects.filter(slug="refund-cancellation", body=OLD).update(body=NEW)


class Migration(migrations.Migration):
    dependencies = [("catalog", "0014_seed_policy_pages")]
    operations = [migrations.RunPython(update, migrations.RunPython.noop)]
