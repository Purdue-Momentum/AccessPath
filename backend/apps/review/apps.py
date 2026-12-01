from django.apps import AppConfig


class ReviewConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.review"

    def ready(self):
        from . import signals  # noqa: F401  (connects the revise_node completion hook)
