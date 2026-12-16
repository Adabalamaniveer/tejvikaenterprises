from django.db import migrations

# Search titles/descriptions for the starting categories (only filled in where still empty).
SEO = {
    "makhana": ("Buy Makhana Online – Raw & Roasted Flavoured | Tejvika",
                "Premium raw makhana (fox nuts) and roasted flavoured makhana – peri peri, cream & onion and more. A high protein, low calorie snack from Hyderabad."),
    "low-gi-foods": ("Low GI Poha & Rice Online | Tejvika Enterprises",
                     "Low glycemic index poha and rice for everyday meals – familiar dishes with slower-release energy. Order online from Tejvika Enterprises, Hyderabad."),
    "atta-flours": ("High Protein Atta with Psyllium Husk | Tejvika",
                    "High protein atta with psyllium husk (isabgol) for soft rotis with more protein and fibre. Order online from Tejvika Enterprises, Hyderabad."),
    "ragi-treats": ("Ragi Laddu & Ragi Cookies Online | Tejvika Enterprises",
                    "Ragi (finger millet) laddus and ragi coconut cookies with no maida – wholesome millet snacks for kids and adults. Order online from Tejvika."),
    "energy-bars": ("Healthy Energy Bars Online | Tejvika Enterprises",
                    "Nutritious energy bars for a quick, filling snack at work, while travelling or after a workout. Order online from Tejvika Enterprises, Hyderabad."),
    "honey": ("Pure Multi-Floral Honey Online | Tejvika Enterprises",
              "Pure, natural multi-floral honey for tea, breakfast and cooking. Order online from Tejvika Enterprises, Hyderabad."),
}


def seed(apps, schema_editor):
    Category = apps.get_model("catalog", "Category")
    for slug, (title, description) in SEO.items():
        Category.objects.filter(slug=slug, seo_title="").update(seo_title=title)
        Category.objects.filter(slug=slug, meta_description="").update(meta_description=description)


class Migration(migrations.Migration):
    dependencies = [("catalog", "0016_seo_titles_and_descriptions")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
