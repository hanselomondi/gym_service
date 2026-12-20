from typing import Any

from django.apps import AppConfig
from django.db.models.signals import pre_migrate


def _ensure_btree_gist(using: str = "default", **kwargs: Any) -> None:
    """The schedule's exclusion constraint needs btree_gist. The migration creates it; this
    covers databases built straight from the models (the test suite runs without migrations)."""
    from django.db import connections

    with connections[using].cursor() as cursor:
        cursor.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")


class SchedulingConfig(AppConfig):
    name = "apps.scheduling"
    label = "scheduling"
    verbose_name = "Schedule"

    def ready(self) -> None:
        pre_migrate.connect(_ensure_btree_gist, sender=self)
