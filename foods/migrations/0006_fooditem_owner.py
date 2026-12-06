from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def first_owner(apps):
    """
    The first superuser, or the first user when there is no superuser.
    """
    User = apps.get_model(settings.AUTH_USER_MODEL)
    return User.objects.filter(is_superuser=True).order_by("pk").first() or User.objects.order_by("pk").first()


def assign_owner(apps, schema_editor):
    """
    Foods were shared by everybody until now: they all go to the first superuser.
    """
    FoodItem = apps.get_model("foods", "FoodItem")
    unowned = FoodItem.objects.filter(owner__isnull=True)
    if not unowned.exists():
        return
    owner = first_owner(apps)
    if owner is None:
        raise RuntimeError("There are foods, but no user to own them. Create a superuser and migrate again.")
    unowned.update(owner=owner)


class Migration(migrations.Migration):
    """
    Adds the owner as optional and fills it in. The next migration makes it required: Postgres refuses to alter a
    table after rows changed in the same transaction.
    """

    dependencies = [
        ('foods', '0005_default_quantity'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='fooditem',
            name='owner',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE,
                                    related_name='food_items', to=settings.AUTH_USER_MODEL),
        ),
        migrations.RunPython(assign_owner, migrations.RunPython.noop),
    ]
