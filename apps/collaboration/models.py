import os
import uuid

from django.conf import settings
from django.db import models

from .validators import validate_file_extension, validate_file_size

# Model nhóm học tập do bạn đồng đội phụ trách -> đổi cho khớp tên app/model thật.
STUDY_GROUP_MODEL = getattr(settings, "COLLAB_STUDY_GROUP_MODEL", "groups.StudyGroup")


class GroupMessage(models.Model):
    """MOD-05-01 / MOD-05-02: tin nhắn trong nhóm chat của nhóm học tập."""

    group = models.ForeignKey(STUDY_GROUP_MODEL, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="group_messages")
    content = models.TextField(max_length=5000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["group", "id"])]

    def __str__(self):
        return f"#{self.pk} {self.sender_id}: {self.content[:30]}"


def _upload_path(instance, filename):
    # Tên lưu trên đĩa là UUID -> tránh trùng tên, tránh path traversal
    ext = os.path.splitext(filename)[1].lower()
    return f"group_docs/{instance.group_id}/{uuid.uuid4().hex}{ext}"


class GroupDocument(models.Model):
    """MOD-05-03: tài liệu tải lên nhóm."""

    group = models.ForeignKey(STUDY_GROUP_MODEL, on_delete=models.CASCADE, related_name="documents")
    uploader = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="group_documents")
    file = models.FileField(upload_to=_upload_path, validators=[validate_file_size, validate_file_extension])
    original_name = models.CharField(max_length=255)
    size = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.original_name