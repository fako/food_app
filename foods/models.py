from django.conf import settings
from django.db import models
from django.db.models import Case, IntegerField, Value, When
from django.utils import timezone

from common.slugs import unique_slug
from foods.nutrients import Nutrients


# Grams filled in when a food is logged or added to a recipe, unless the food has its own default_quantity
DEFAULT_QUANTITY = 100


def capitalize_first(title: str) -> str:
    """
    Food titles always start with a capital. Only the first letter changes: "greek yoghurt" -> "Greek yoghurt".
    """
    title = " ".join(title.split())
    return title[:1].upper() + title[1:]


class Shop(models.Model):
    """
    An (online) grocery store that sells food items. Nothing links to a shop yet: ordering comes later.
    """
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=200, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title"]

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            self.slug = unique_slug(Shop, self.title, instance=self)
        super().save(*args, **kwargs)


class FoodItemQuerySet(models.QuerySet):

    def owned_by(self, user) -> "FoodItemQuerySet":
        return self.filter(owner=user)

    def search(self, query: str) -> "FoodItemQuerySet":
        """
        Items whose title contains every word of the query, titles that start with the query first.
        """
        query = " ".join(query.split())
        if not query:
            return self.order_by("title")
        queryset = self
        for word in query.split():
            queryset = queryset.filter(title__icontains=word)
        return queryset.annotate(
            rank=Case(
                When(title__iexact=query, then=Value(0)),
                When(title__istartswith=query, then=Value(1)),
                default=Value(2),
                output_field=IntegerField(),
            )
        ).order_by("rank", "title")


class FoodItem(models.Model):
    """
    A food with its nutritional values. Values are stored per gram, the interface shows them per 100 gram.
    Every food belongs to one user and only that user sees it. Slugs are unique per owner.
    """
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="food_items")
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=200, db_index=False)
    # Nutritional values may be unknown (None): a food can be added with just a title and filled in later
    calories = models.FloatField(null=True, blank=True, help_text="kcal per gram")
    carbs = models.FloatField(null=True, blank=True, help_text="gram carbohydrates per gram")
    fat = models.FloatField(null=True, blank=True, help_text="gram fat per gram")
    protein = models.FloatField(null=True, blank=True, help_text="gram protein per gram")
    # The usual amount of this food, like 60 gram for an egg. It has nothing to do with the nutritional values,
    # so changing it leaves a verification in place.
    default_quantity = models.FloatField(default=DEFAULT_QUANTITY, db_default=DEFAULT_QUANTITY,
                                         help_text="gram filled in when this food is logged or added to a recipe")
    # Verification says the values were checked. A person does that now, a verifier (like an LLM checking against
    # sources) could do it later: then verified_by stays empty.
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="verified_food_items")
    shop = models.ForeignKey(Shop, null=True, blank=True, on_delete=models.SET_NULL, related_name="food_items")
    # When the background job last asked an LLM to fill in missing values, so a food it can't answer for
    # waits a while before it is asked about again (see foods.autofill)
    estimation_attempted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = FoodItemQuerySet.as_manager()

    class Meta:
        ordering = ["title"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "slug"], name="unique_food_item_slug_per_owner"),
        ]

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs) -> None:
        self.title = capitalize_first(self.title)
        if not self.slug:
            self.slug = unique_slug(FoodItem, self.title, instance=self, reserved=("new", "estimate"),
                                    scope={"owner_id": self.owner_id})
        super().save(*args, **kwargs)

    @property
    def is_verified(self) -> bool:
        return self.verified_at is not None

    @property
    def is_estimated(self) -> bool:
        """
        Has values that nobody verified yet. Only zeros counts as no values, like the background fill sees it.
        """
        return not self.is_verified and any(value for value in (self.calories, self.carbs, self.fat, self.protein))

    def verify(self, user=None) -> None:
        self.verified_at = timezone.now()
        self.verified_by = user

    def unverify(self) -> None:
        self.verified_at = None
        self.verified_by = None

    @property
    def default_grams(self) -> int:
        """
        The default quantity in whole grams, as a diary log stores it.
        """
        return max(1, round(self.default_quantity))

    @property
    def per_gram(self) -> Nutrients:
        return Nutrients(calories=self.calories, carbs=self.carbs, fat=self.fat, protein=self.protein)

    @property
    def per_100g(self) -> Nutrients:
        return self.per_gram.scale(100)

    def nutrients(self, grams: float) -> Nutrients:
        return self.per_gram.scale(grams)
