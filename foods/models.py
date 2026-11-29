from django.db import models
from django.db.models import Case, IntegerField, Value, When

from common.slugs import unique_slug
from foods.nutrients import Nutrients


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
    """
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=200, unique=True)
    calories = models.FloatField(default=0, help_text="kcal per gram")
    carbs = models.FloatField(default=0, help_text="gram carbohydrates per gram")
    fat = models.FloatField(default=0, help_text="gram fat per gram")
    protein = models.FloatField(default=0, help_text="gram protein per gram")
    is_estimated = models.BooleanField(
        default=False,
        help_text="Nutritional values were estimated by a nutrition estimator (an LLM) and not checked by a person",
    )
    shop = models.ForeignKey(Shop, null=True, blank=True, on_delete=models.SET_NULL, related_name="food_items")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = FoodItemQuerySet.as_manager()

    class Meta:
        ordering = ["title"]

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            self.slug = unique_slug(FoodItem, self.title, instance=self, reserved=("new", "estimate"))
        super().save(*args, **kwargs)

    @property
    def per_gram(self) -> Nutrients:
        return Nutrients(calories=self.calories, carbs=self.carbs, fat=self.fat, protein=self.protein)

    @property
    def per_100g(self) -> Nutrients:
        return self.per_gram.scale(100)

    def nutrients(self, grams: float) -> Nutrients:
        return self.per_gram.scale(grams)
