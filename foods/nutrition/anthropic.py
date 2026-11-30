import logging
from functools import cache

from django.conf import settings
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from foods.nutrients import Nutrients
from foods.nutrition.base import NutritionEstimate, NutritionEstimateError, NutritionEstimator


logger = logging.getLogger(__name__)


HAIKU = "anthropic/claude-haiku-5-5"


class NutritionAnswer(BaseModel):
    """
    The JSON schema Claude answers in. Anthropic refuses schemas with extra properties or numeric bounds,
    so the bounds are checked afterwards, by turning the answer into a NutritionEstimate.
    """
    model_config = ConfigDict(extra="forbid")

    calories: float = Field(description="Energy in kcal per 100 gram")
    carbs: float = Field(description="Carbohydrates in gram per 100 gram")
    fat: float = Field(description="Fat in gram per 100 gram")
    protein: float = Field(description="Protein in gram per 100 gram")


@cache
def prompt_resource_class() -> type:
    """
    Datagrowth's AnthropicPromptResource with the file system storage, which caches answers like the OpenAI resource
    does. Built on first use, so the app runs without the LLM dependencies being loaded until they are needed.
    """
    import datagrowth.resources.storage.file_system  # noqa: F401 (registers the storage)
    from datagrowth.registry import Tag
    from datagrowth.vendors import AnthropicPromptResource

    class NutritionPromptResource(AnthropicPromptResource):
        STORAGE = Tag(category="storage", value="file_system")
        DEFAULT_MODEL = Tag(category="llm", value=HAIKU)

    return NutritionPromptResource


class AnthropicNutritionEstimator(NutritionEstimator):
    """
    Asks Claude Haiku for typical nutritional values, through datagrowth's prompt resource.
    Datagrowth caches each answer on disk (see DATAGROWTH_STORAGE_DIRECTORIES), so asking twice costs nothing.
    """

    name = "anthropic"
    label = "Claude"
    template = "nutrition_fill.json.tpl"
    options = {"effort": "low", "max_tokens": 4096}

    def is_available(self) -> bool:
        return bool(settings.ANTHROPIC_API_KEY)

    def estimate(self, title: str, known: Nutrients | None = None) -> NutritionEstimate:
        title = " ".join(title.split())
        if not title:
            raise NutritionEstimateError("Give the food a name first.")
        context = {"title": title, "known": self.describe_known(known)}
        try:
            # A key starting with _ is protected: datagrowth leaves it out of the responses it stores on disk
            resource = prompt_resource_class()(llm=None, config={"_api_key": settings.ANTHROPIC_API_KEY})
            resource = resource.extract(self.template, NutritionAnswer, context=context, options=self.options)
        except Exception as error:  # network problems, missing key and such
            logger.exception("Nutrition estimate failed for %s", title)
            raise NutritionEstimateError("Could not reach the nutrition estimator, try again later.") from error
        if not resource.success:
            logger.warning("Nutrition estimate unsuccessful for %s: %s", title, resource.result)
            raise NutritionEstimateError("The nutrition estimator did not give an answer, try again later.")
        resource.close()
        _, answer = resource.content
        if not isinstance(answer, NutritionAnswer):
            raise NutritionEstimateError("The nutrition estimator gave an answer that could not be read.")
        try:
            return NutritionEstimate(**answer.model_dump())
        except ValidationError as error:
            logger.warning("Nutrition estimate for %s out of bounds: %s", title, answer)
            raise NutritionEstimateError("The nutrition estimator gave values that can't be right.") from error

    @staticmethod
    def describe_known(known: Nutrients | None) -> list[str]:
        """
        The values a food already has, per 100 gram, as lines for the prompt.
        """
        if known is None:
            return []
        lines = []
        for label, value, unit in [("Calories", known.calories, "kcal"), ("Carbohydrates", known.carbs, "g"),
                                   ("Fat", known.fat, "g"), ("Protein", known.protein, "g")]:
            if value is not None:
                lines.append(f"{label}: {round(value, 1):g} {unit}")
        return lines
