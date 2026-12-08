from django.urls import path

from . import views

app_name = 'courses'

urlpatterns = [
    path(
        'giang-vien/lop-hoc-phan/',
        views.DanhSachLopGiangVienView.as_view(),
        name='giang_vien_ds_lop',
    ),
    path(
        'giang-vien/lop-hoc-phan/tao/',
        views.TaoLopHocPhanView.as_view(),
        name='tao_lop',
    ),
    path(
        'giang-vien/lop-hoc-phan/<int:ma_lop>/sua/',
        views.ChinhSuaLopHocPhanView.as_view(),
        name='sua_lop',
    ),
    path(
        'giang-vien/lop-hoc-phan/<int:ma_lop>/xoa/',
        views.XoaLopHocPhanView.as_view(),
        name='xoa_lop',
    ),
    path(
        'giang-vien/lop-hoc-phan/<int:ma_lop>/yeu-cau/',
        views.DuyetYeuCauView.as_view(),
        name='duyet_yeu_cau',
    ),
    path(
        'sinh-vien/tham-gia-lop/',
        views.DanhSachLopSinhVienView.as_view(),
        name='sinh_vien_tham_gia',
    ),
]
