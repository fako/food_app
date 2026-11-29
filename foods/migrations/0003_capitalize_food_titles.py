from django.db import migrations


def capitalize_titles(apps, schema_editor):
    FoodItem = apps.get_model("foods", "FoodItem")
    for food_item in FoodItem.objects.all().only("id", "title"):
        title = " ".join(food_item.title.split())
        title = title[:1].upper() + title[1:]
        if title != food_item.title:
            FoodItem.objects.filter(pk=food_item.pk).update(title=title)


class Migration(migrations.Migration):

    dependencies = [
        ("foods", "0002_optional_nutrition_and_verification"),
    ]

    operations = [
        migrations.RunPython(capitalize_titles, migrations.RunPython.noop),
    ]
