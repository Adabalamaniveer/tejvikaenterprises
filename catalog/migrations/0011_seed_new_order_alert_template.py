from django.db import migrations

# The template already approved at Meta (as {{1}}…{{6}}), written with the admin's placeholders.
BODY = """New order {order_number} – {total}
Customer: {customer_name} ({phone})
Items: {items}
Deliver to: {full_address}
Please check the admin panel to confirm."""


def seed(apps, schema_editor):
    WhatsAppTemplate = apps.get_model("catalog", "WhatsAppTemplate")
    if not WhatsAppTemplate.objects.exists():
        WhatsAppTemplate.objects.create(name="new_order_alert", language="en", purpose="shop_alert", body=BODY,
                                        submitted_body=BODY, status="approved", is_active=True)


class Migration(migrations.Migration):
    dependencies = [("catalog", "0010_sent_messages_and_whatsapp_templates")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
