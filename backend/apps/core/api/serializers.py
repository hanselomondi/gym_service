from __future__ import annotations

from typing import Any

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.core.fsm import available_transitions


@extend_schema_field(serializers.ListField(child=serializers.CharField()))
class AvailableTransitionsField(serializers.Field):
    """Names of the transitions the current user may run on this object now.

    Clients use it to decide which actions to show, instead of copying the rules.
    """

    def __init__(self, fsm_field: str = "state", **kwargs: Any) -> None:
        kwargs["source"] = "*"
        kwargs["read_only"] = True
        self.fsm_field_name = fsm_field
        super().__init__(**kwargs)

    def to_representation(self, instance: Any) -> list[str]:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        return [t.name for t in available_transitions(instance, user, self.fsm_field_name)]


class TenantModelSerializer(serializers.ModelSerializer):
    """Rejects references to objects that belong to a different gym.

    Querysets are tenant-filtered already, but a request body can still carry
    another gym's ID. This check closes that gap for every related field.
    """

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        attrs = super().validate(attrs)
        gym = getattr(self.context.get("request"), "gym", None)
        if gym is None:
            return attrs
        errors = {
            name: "Not found." for name, value in attrs.items() if hasattr(value, "gym_id") and value.gym_id != gym.id
        }
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class TransitionRequestSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=2000)
