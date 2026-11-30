import logging

from django.conf import settings

from foods.nutrients import Nutrients
from foods.nutrition.base import NutritionEstimate, NutritionEstimateError, NutritionEstimator


logger = logging.getLogger(__name__)


class OpenAINutritionEstimator(NutritionEstimator):
    """
    Asks an OpenAI model for typical nutritional values, through datagrowth's prompt resource.
    Datagrowth caches each answer on disk (see DATAGROWTH_STORAGE_DIRECTORIES), so asking twice costs nothing.
    """

    name = "openai"
    label = "OpenAI"
    template = "nutrition_estimate.json.tpl"

    def is_available(self) -> bool:
        return bool(settings.OPENAI_API_KEY)

    def estimate(self, title: str, known: Nutrients | None = None) -> NutritionEstimate:
        # Imported here, so the app runs without the LLM dependencies being loaded until they are needed
        import datagrowth.resources.http.extractors.requests  # noqa: F401 (registers the HTTP extractor)
        import datagrowth.resources.storage.file_system  # noqa: F401 (registers the storage)
        from datagrowth.vendors.openai import OPENAI_DEFAULT_TAG, OpenaiPromptResource

        title = " ".join(title.split())
        if not title:
            raise NutritionEstimateError("Give the food a name first.")
        try:
            resource = OpenaiPromptResource(llm=OPENAI_DEFAULT_TAG, config={"_api_key": settings.OPENAI_API_KEY})
            resource = resource.extract(self.template, NutritionEstimate, context={"title": title})
        except Exception as error:  # network problems, missing key and such
            logger.exception("Nutrition estimate failed for %s", title)
            raise NutritionEstimateError("Could not reach the nutrition estimator, try again later.") from error
        if not resource.success:
            logger.warning("Nutrition estimate unsuccessful for %s: %s", title, resource.result)
            raise NutritionEstimateError("The nutrition estimator did not give an answer, try again later.")
        resource.close()
        _, estimate = resource.content
        if not isinstance(estimate, NutritionEstimate):
            raise NutritionEstimateError("The nutrition estimator gave an answer that could not be read.")
        return estimate
