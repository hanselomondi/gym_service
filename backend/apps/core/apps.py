from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "apps.core"
    label = "core"

    def ready(self) -> None:
        from django_fsm.signals import post_transition

        from .fsm import log_transition

        post_transition.connect(log_transition, dispatch_uid="core.log_transition")
