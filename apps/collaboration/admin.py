from django.contrib import admin
from .models import TaiLieu, ThaoLuan


@admin.register(ThaoLuan)
class ThaoLuanAdmin(admin.ModelAdmin):
    list_display = ("id", "loai_phong", "ma_doi_tuong", "nguoi_gui", "noi_dung", "ngay_tao")
    list_filter = ("loai_phong", "ngay_tao")
    search_fields = ("noi_dung", "nguoi_gui__username")


@admin.register(TaiLieu)
class TaiLieuAdmin(admin.ModelAdmin):
    list_display = ("id", "ma_nhom", "tieu_de", "nguoi_dang", "ngay_dang")
    list_filter = ("ngay_dang",)
    search_fields = ("tieu_de", "mo_ta", "nguoi_dang__username")
