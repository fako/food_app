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
    Recipes were shared by everybody until now: they all go to the first superuser.
    """
    Recipe = apps.get_model("recipes", "Recipe")
    unowned = Recipe.objects.filter(owner__isnull=True)
    if not unowned.exists():
        return
    owner = first_owner(apps)
    if owner is None:
        raise RuntimeError("There are recipes, but no user to own them. Create a superuser and migrate again.")
    unowned.update(owner=owner)


class Migration(migrations.Migration):
    """
    Adds the owner as optional and fills it in. The next migration makes it required: Postgres refuses to alter a
    table after rows changed in the same transaction.
    """

    dependencies = [
        ('recipes', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='recipe',
            name='owner',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE,
                                    related_name='recipes', to=settings.AUTH_USER_MODEL),
        ),
        migrations.RunPython(assign_owner, migrations.RunPython.noop),
    ]
