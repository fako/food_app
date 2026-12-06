from django.db import models
from django.utils.text import slugify


def unique_slug(model: type[models.Model], title: str, instance: models.Model | None = None,
                max_length: int = 200, reserved: tuple[str, ...] = (), scope: dict | None = None) -> str:
    """
    A slug for title that no other row of model uses yet: "apple", "apple-2", "apple-3", ...
    With a scope, like {"owner": user}, only the rows in that scope count, so each owner has their own "apple".
    Reserved slugs are never returned, they are paths of other pages next to the detail pages.
    """
    base = slugify(title)[:max_length - 6].strip("-") or "item"
    queryset = model._default_manager.filter(**(scope or {}))
    if instance is not None and instance.pk:
        queryset = queryset.exclude(pk=instance.pk)
    taken = set(queryset.filter(slug__startswith=base).values_list("slug", flat=True)) | set(reserved)
    slug = base
    counter = 2
    while slug in taken:
        slug = f"{base}-{counter}"
        counter += 1
    return slug
