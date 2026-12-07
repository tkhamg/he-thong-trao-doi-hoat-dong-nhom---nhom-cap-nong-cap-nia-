from django.apps import apps
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404

from .models import STUDY_GROUP_MODEL


def is_group_member(user, group) -> bool:
    """TODO: nối với model thành viên nhóm của bạn đồng đội.
    Tạm thời: coi là thành viên nếu group.members chứa user."""
    return group.members.filter(pk=user.pk).exists()


def get_group_for_member(user, group_id):
    Group = apps.get_model(STUDY_GROUP_MODEL)
    group = get_object_or_404(Group, pk=group_id)
    if not is_group_member(user, group):
        raise PermissionDenied("Bạn không phải thành viên nhóm này.")
    return group