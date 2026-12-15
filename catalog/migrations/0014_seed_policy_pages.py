from django.db import migrations

# A starting draft for a small Indian packaged-food shop. {tokens} are filled in from Site settings when shown.
PAGES = [
    ("Terms & Conditions", "terms", """These terms apply to every purchase from {website}, run by {company}. By using the website or placing an order you agree to them.

## About us
{company}, {address}. FSSAI Reg. No. {fssai}. Email {email}, phone {phone}.

## Products
- Product photos are for illustration; packaging may vary slightly.
- Nutrition, ingredient and allergen details are shown on each product page and on the pack. Please read them before buying, especially if you have an allergy or a medical condition. Our products are food, not medicine.
- Prices are in Indian Rupees (₹) and include applicable taxes unless stated otherwise. Delivery charges, if any, are shown at checkout.

## Orders
- An order is confirmed once we accept it – for UPI or online payment, when the payment is received.
- We may cancel an order if a product is out of stock, the price was shown in error, the address can't be served, or the order looks fraudulent. Any amount paid is then refunded in full.
- You can cancel an order as described in our Refund & Cancellation Policy.

## Payment
We accept UPI (QR code), online payment (cards, UPI, net banking through our payment partner) and, where offered, cash on delivery. We never ask for your card details, UPI PIN or OTP over phone, WhatsApp or email.

## Your account
Keep your password private; you are responsible for orders placed from your account. Please give correct contact and delivery details.

## Liability
We take care that our products are safe and correctly described. To the extent the law allows, our liability for any order is limited to the amount paid for it. Nothing here limits your rights under the Consumer Protection Act, 2019.

## Website content
The text, photos, logo and brand name on this website belong to {company} and may not be copied without permission.

## Governing law
These terms are governed by the laws of India. Courts in Hyderabad, Telangana have jurisdiction.

## Grievance officer
{grievance_officer}, {company}. Email {email}, phone {phone}. We acknowledge complaints within 48 hours and resolve them within one month.

## Changes
We may update these terms; the version on this page applies to orders placed after the update."""),

    ("Privacy Policy", "privacy", """This policy explains how {company} ("we") collects and uses your personal data on {website}, in line with the Digital Personal Data Protection Act, 2023 and the Information Technology Act, 2000.

## What we collect
- Account details: name, mobile number, email address and password (stored only in encrypted form).
- Delivery details: address, city and pincode.
- Order details: items, amounts, payment method and status. We do not see or store your card details or UPI PIN.
- Messages you send us through the contact form or WhatsApp.

## How we use it
- To process, deliver and support your orders, and to contact you about them.
- To keep your account and order history.
- To meet legal and tax requirements.
We do not sell your data, and we don't send marketing messages unless you ask for them.

## Who we share it with
Only as needed to serve you: delivery partners (name, phone, address), payment providers for online payments, and the service providers that host our website, database and order records. They may use your data only for these purposes.

## Cookies
We use essential cookies to keep you logged in and remember your cart and favourites. We don't use advertising cookies.

## How long we keep it
Account data is kept while your account is active. Order records are kept as long as tax and accounting laws require.

## Your rights
You can ask us to access, correct or delete your personal data, or withdraw consent, by contacting the grievance officer below. Some order records must be kept by law even after an account is deleted.

## Security
We use HTTPS and access controls to protect your data. No system is completely secure; please tell us straight away if you suspect misuse of your account.

## Grievance officer
{grievance_officer}, {company}, {address}. Email {email}, phone {phone}."""),

    ("Refund & Cancellation Policy", "refund-cancellation", """All sales are final. As a new company, and because our products are food, we don't accept returns or exchanges – including for change of mind or for opened products.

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
{grievance_officer}, {company}. Email {email}, phone {phone}."""),

    ("Shipping & Delivery Policy", "shipping-delivery", """## Where we deliver
We deliver across India to serviceable pincodes. If we can't deliver to your pincode, we'll contact you and refund any amount paid.

## Dispatch and delivery times
- Orders are usually dispatched within 1–3 business days of confirmation (for UPI or online payment, after the payment is received).
- Delivery normally takes 2–7 business days after dispatch, depending on your location.
- These are estimates; delays from courier partners, weather or holidays can happen. We'll keep you updated on WhatsApp.

## Delivery charges
Any delivery charge is shown in your cart and at checkout before you pay. Orders above the free-delivery amount, where offered, ship free.

## At delivery
Please check the package when it arrives. If it's damaged or tampered with, take photos and tell us within 48 hours – see our Refund & Cancellation Policy.

## Contact
For questions about your delivery, message us on WhatsApp or contact {email} / {phone}."""),
]


def seed(apps, schema_editor):
    PolicyPage = apps.get_model("catalog", "PolicyPage")
    for order, (title, slug, body) in enumerate(PAGES):
        PolicyPage.objects.get_or_create(slug=slug, defaults={"title": title, "body": body, "display_order": order})


class Migration(migrations.Migration):
    dependencies = [("catalog", "0013_policy_pages")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
