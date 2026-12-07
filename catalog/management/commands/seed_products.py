"""Load Tejvika's starting catalogue. Safe to re-run: existing records are left untouched,
so edits made in the admin are never overwritten."""
from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand

from catalog.models import Benefit, Category, Product

SEED_IMAGES = Path(__file__).resolve().parents[2] / "seed_images"

BENEFITS = {
    "kids": ("Kids Safe", "🧒"),
    "lowcal": ("Low Calories", "🍃"),
    "protein": ("High Protein", "💪"),
    "fibre": ("High Fibre", "🌾"),
    "nopres": ("No Preservatives", "🚫"),
    "nochem": ("No Chemicals", "🧪"),
    "vegan": ("Vegan Food", "🌱"),
    "lowgi": ("Low Glycemic Index", "💧"),
    "sugar": ("Helps Control Blood Sugar", "🩸"),
    "digest": ("Easy to Digest", "🫶"),
    "nomaida": ("No Maida", "✅"),
    "energy": ("Lasting Energy", "⚡"),
}

CATEGORIES = [
    ("Makhana", "Raw and roasted fox nuts – the crunchy, guilt-free snack."),
    ("Low GI Foods", "Poha and rice with a low glycemic index for steady energy."),
    ("Atta & Flours", "Protein-rich flours for stronger, healthier rotis."),
    ("Ragi Treats", "Laddus, cookies and more made with wholesome finger millet."),
    ("Energy Bars", "Nutritious bars for on-the-go energy."),
    ("Honey", "Pure, natural honey."),
]

PRODUCTS = [
    {
        "category": "Makhana", "name": "Premium Makhana", "tagline": "Raw Lotus Seeds", "net_weight": "80g",
        "image": "premium-makhana.jpg", "is_featured": True, "display_order": 1,
        "short_description": "Hand-picked, premium-grade raw makhana – roast, cook or snack as you like.",
        "description": "Our premium makhana (popped lotus seeds) are carefully hand-picked and graded for size and crunch. "
                       "Naturally light, rich in protein and fibre, and perfect for roasting at home, adding to kheer or curries, or enjoying as a healthy snack.",
        "ingredients": "Makhana (Popped Lotus Seeds).",
        "storage_instructions": "Store in a cool, dry and hygienic place away from direct sunlight. Reseal the zip-lock tightly after opening.",
        "benefits": ["kids", "lowcal", "protein", "fibre", "nopres", "nochem", "vegan"],
    },
    {
        "category": "Makhana", "name": "Roasted Makhana", "tagline": "Cream & Onion Flavor", "net_weight": "80g",
        "image": "cream-onion-makhana.jpg", "is_featured": True, "display_order": 2,
        "short_description": "Slow-roasted lotus seeds tossed in creamy, aromatic onion & herb seasoning.",
        "description": "Crafted with care: hand-picked lotus seeds slow-roasted to crispy perfection and tossed in creamy, aromatic onion & herb seasoning. "
                       "A guilt-free crunch made for the whole family – great for kids' tiffin, tea time and travel.",
        "ingredients": "Makhana (Popped Lotus Seeds), Edible Vegetable Oil (Rice Bran / Olive Oil), Seasoning Mix (Onion Powder, Milk Solids / Cream Powder, "
                       "Garlic Powder, Salt, Sugar, Dried Parsley, Chives, Spices & Condiments).",
        "allergen_info": "Contains milk solids.",
        "storage_instructions": "Store in a cool, dry and hygienic place away from direct sunlight. Reseal the zip-lock tightly after opening to retain crispness.",
        "benefits": ["kids", "lowcal", "protein", "fibre", "nopres", "nochem"],
        "nutrition": [
            ("Energy", "416 kcal"), ("Protein", "6.5 g"), ("Carbohydrates", "72.0 g"),
            ("Total Sugars", "3.5 g", True), ("Added Sugars", "1.5 g", True), ("Total Fat", "9.6 g"),
            ("Saturated Fat", "1.6 g", True), ("Trans Fat", "0.0 g", True), ("Dietary Fibre", "7.2 g"), ("Sodium", "620 mg"),
        ],
    },
    {
        "category": "Makhana", "name": "Roasted Makhana", "tagline": "Peri Peri Flavor", "net_weight": "80g",
        "image": "peri-peri-makhana.jpg", "is_featured": True, "display_order": 3,
        "short_description": "Crunchy roasted makhana with a fiery peri peri kick.",
        "description": "Hand-picked lotus seeds slow-roasted to crispy perfection and tossed in a bold, tangy peri peri seasoning. "
                       "All the spice you crave, without the guilt.",
        "storage_instructions": "Store in a cool, dry and hygienic place away from direct sunlight. Reseal the zip-lock tightly after opening to retain crispness.",
        "benefits": ["kids", "lowcal", "protein", "fibre", "nopres", "nochem", "vegan"],
    },
    {
        "category": "Atta & Flours", "name": "High Protein Atta", "tagline": "With Psyllium Husk", "net_weight": "1kg",
        "image": "high-protein-atta.jpg", "is_featured": True, "display_order": 4,
        "short_description": "Packed with 40g protein per 100g, with psyllium husk for added fibre and better digestion.",
        "description": "Nutritious atta for a balanced life. Our high protein atta is packed with 40g protein per 100g and enriched with psyllium husk "
                       "for added fibre and better digestion. Make soft, wholesome rotis that help build lean muscle and support healthy blood sugar levels.",
        "benefits": ["protein", "fibre", "sugar", "digest", "nomaida", "nopres"],
    },
    {
        "category": "Low GI Foods", "name": "Low GI Poha", "tagline": "Goodness in Every Bite", "net_weight": "500g",
        "image": "low-gi-poha.jpg", "is_featured": True, "display_order": 5,
        "short_description": "Light, wholesome poha with a low glycemic index – a smart choice for a healthy breakfast.",
        "description": "Healthy choice… tasty too! Our low GI poha gives you lasting energy and helps control blood sugar, "
                       "while staying light and easy to digest. Rich in fibre and nutrition.",
        "benefits": ["lowgi", "sugar", "energy", "fibre", "digest"],
    },
    {
        "category": "Low GI Foods", "name": "Low GI Rice", "net_weight": "1kg", "display_order": 6,
        "short_description": "Rice with a low glycemic index for steady energy and better blood sugar control.",
        "benefits": ["lowgi", "sugar", "energy", "fibre"],
    },
    {
        "category": "Ragi Treats", "name": "Ragi Laddu", "display_order": 7,
        "short_description": "Traditional laddus made with nutritious ragi (finger millet).",
        "benefits": ["kids", "fibre", "nomaida", "nopres"],
    },
    {
        "category": "Ragi Treats", "name": "Ragi Coconut Cookies", "display_order": 8,
        "short_description": "Crunchy cookies made with ragi and coconut – a wholesome tea-time treat.",
        "benefits": ["kids", "fibre", "nomaida", "nopres"],
    },
    {
        "category": "Energy Bars", "name": "Energy Bar", "display_order": 9,
        "short_description": "Nutritious bars for on-the-go energy.",
        "benefits": ["energy", "protein", "nopres"],
    },
    {
        "category": "Honey", "name": "Multi Floral Honey", "display_order": 10,
        "image": "multi-floral-honey.jpg",
        "short_description": "Pure honey collected from a rich variety of wildflowers.",
        "description": "Golden, aromatic multi-floral honey gathered by bees from a meadow of wildflowers – natural sweetness for your tea, toast and desserts.",
        "benefits": ["nopres", "nochem"],
    },
]


class Command(BaseCommand):
    help = "Load Tejvika's starting categories, benefits and products (skips anything that already exists)."

    def add_arguments(self, parser):
        parser.add_argument("--if-empty", action="store_true", help="Do nothing if any product already exists (used on server start-up).")

    def handle(self, *args, **options):
        if options["if_empty"] and Product.objects.exists():
            self.stdout.write("Products already exist – skipping seed.")
            return
        benefits = {
            key: Benefit.objects.get_or_create(name=name, defaults={"icon": icon})[0]
            for key, (name, icon) in BENEFITS.items()
        }
        categories = {}
        for order, (name, description) in enumerate(CATEGORIES, start=1):
            categories[name], _ = Category.objects.get_or_create(
                name=name, defaults={"description": description, "display_order": order}
            )

        created = 0
        for data in PRODUCTS:
            data = dict(data)
            category = categories[data.pop("category")]
            image = data.pop("image", None)
            benefit_keys = data.pop("benefits", [])
            nutrition = data.pop("nutrition", [])

            product, is_new = Product.objects.get_or_create(
                category=category, name=data["name"], tagline=data.get("tagline", ""), defaults=data
            )
            if not is_new:
                continue
            created += 1
            if image:
                with open(SEED_IMAGES / image, "rb") as f:
                    product.image.save(image, File(f), save=True)
            product.benefits.set(benefits[k] for k in benefit_keys)
            for order, row in enumerate(nutrition):
                nutrient, value, *sub = row
                product.nutrition.create(nutrient=nutrient, value=value, is_sub_item=bool(sub), display_order=order)

            # Use the first product photo in each category as that category's tile image.
            if product.image and not category.image:
                category.image = product.image.name
                category.save(update_fields=["image"])

        self.stdout.write(self.style.SUCCESS(f"Done. {created} new product(s) added; {len(PRODUCTS) - created} already existed."))
