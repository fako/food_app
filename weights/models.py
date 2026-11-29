from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class WeightLog(models.Model):
    """
    Body weight in kg on a day. One per user per day: logging a day again replaces its weight.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="weight_logs")
    day = models.DateField()
    weight = models.DecimalField(
        max_digits=4, decimal_places=1, validators=[MinValueValidator(1), MaxValueValidator(999)],
        help_text="kg",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-day"]
        constraints = [
            models.UniqueConstraint(fields=["user", "day"], name="unique_weight_log_per_day"),
        ]

    def __str__(self) -> str:
        return f"{self.day}: {self.weight} kg"
