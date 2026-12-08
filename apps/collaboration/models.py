import os
import uuid

from django.conf import settings
from django.db import models

from .validators import validate_file_extension, validate_file_size

STUDY_GROUP_MODEL = getattr(settings, "COLLAB_STUDY_GROUP_MODEL", "core.NhomHocTap")


class ThaoLuan(models.Model):
    LOAI_PHONG = (
        ("NHOM_HOC_TAP", "Nhóm học tập"),
        ("LOP_HOC_PHAN", "Thảo luận chung lớp học phần"),
    )

    loai_phong = models.CharField(
        max_length=20,
        choices=LOAI_PHONG,
        default="NHOM_HOC_TAP",
        verbose_name="Loại phòng",
    )
    ma_doi_tuong = models.IntegerField(
        help_text="ID của Nhóm học tập hoặc Lớp học phần",
        verbose_name="Mã đối tượng",
    )
    nguoi_gui = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ds_thao_luan",
        verbose_name="Người gửi",
    )
    noi_dung = models.TextField(verbose_name="Nội dung")
    file_dinh_kem = models.FileField(
        upload_to="collaboration/chat_files/%Y/%m/",
        null=True,
        blank=True,
        verbose_name="Tệp đính kèm",
    )
    ngay_tao = models.DateTimeField(auto_now_add=True, verbose_name="Thời gian gửi")

    class Meta:
        ordering = ["ngay_tao"]
        verbose_name = "Thảo luận"
        verbose_name_plural = "Danh sách thảo luận"

    def __str__(self):
        return f"[{self.get_loai_phong_display()} #{self.ma_doi_tuong}] {self.nguoi_gui}: {self.noi_dung[:30]}"


class TaiLieu(models.Model):
    ma_nhom = models.IntegerField(
        help_text="ID của Nhóm học tập",
        verbose_name="Mã nhóm",
    )
    tieu_de = models.CharField(max_length=255, verbose_name="Tiêu đề tài liệu")
    mo_ta = models.TextField(blank=True, verbose_name="Mô tả")
    tep_tin = models.FileField(
        upload_to="collaboration/documents/%Y/%m/",
        null=True,
        blank=True,
        verbose_name="Tệp tin",
    )
    lien_ket = models.URLField(
        blank=True,
        help_text="Link Google Drive / GitHub nếu có",
        verbose_name="Liên kết ngoài",
    )
    nguoi_dang = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ds_tai_lieu",
        verbose_name="Người đăng",
    )
    ngay_dang = models.DateTimeField(auto_now_add=True, verbose_name="Ngày đăng")

    class Meta:
        ordering = ["-ngay_dang"]
        verbose_name = "Tài liệu"
        verbose_name_plural = "Kho tài liệu nhóm"

    def __str__(self):
        return f"[Nhóm #{self.ma_nhom}] {self.tieu_de}"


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
