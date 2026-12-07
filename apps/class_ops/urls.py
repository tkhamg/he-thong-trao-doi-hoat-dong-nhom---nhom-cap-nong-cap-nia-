from django.urls import path
from . import views

app_name = 'class_ops'

urlpatterns = [
    # Nút chuyển nhanh vai trò khi test cục bộ (tạo phiên thật trong PhienDangNhap)
    path('dev-login/<str:role>/', views.dev_switch_role_view, name='dev_switch_role'),

    # Cụm Quản trị tài khoản (MOD-08-01 & MOD-08-02)
    path('quan-tri/tai-khoan/', views.QuanLyTaiKhoanView.as_view(), name='quan_ly_tai_khoan'),
    path('quan-tri/tai-khoan/<int:ma_tai_khoan>/khoa-mo/', views.ToggleKhoaTaiKhoanView.as_view(), name='toggle_lock'),

    # Cụm Thông báo lớp học phần (MOD-06-01 & MOD-06-02)
    path('lop/<int:ma_lop_hoc_phan>/thong-bao/', views.ThongBaoLopView.as_view(), name='thong_bao_lop'),
]