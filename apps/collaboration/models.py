from django.conf import settings
from django.db import models
from django.db.models import Q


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


class RoomReadState(models.Model):
    ROOM_TYPES = (
        ("NHOM_HOC_TAP", "Nhóm học tập"),
        ("LOP_HOC_PHAN", "Lớp học phần"),
    )

    maTaiKhoan = models.ForeignKey(
        "core.TaiKhoan",
        on_delete=models.CASCADE,
        related_name="collaboration_room_read_states",
    )
    loai_phong = models.CharField(max_length=20, choices=ROOM_TYPES)
    ma_doi_tuong = models.PositiveBigIntegerField()
    thao_luan_da_xem_luc = models.DateTimeField(null=True, blank=True)
    tai_lieu_da_xem_luc = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("maTaiKhoan", "loai_phong", "ma_doi_tuong"),
                name="uq_collab_readstate_user_room",
            ),
            models.CheckConstraint(
                condition=Q(loai_phong__in=("NHOM_HOC_TAP", "LOP_HOC_PHAN")),
                name="chk_collab_readstate_room_type",
            ),
        ]
