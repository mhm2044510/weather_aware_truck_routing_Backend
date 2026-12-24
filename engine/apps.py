from django.apps import AppConfig


class EngineConfig(AppConfig):
    # inspectdb leaves out integer primary keys named "id" and relies on this.
    default_auto_field = "django.db.models.AutoField"
    name = "engine"
