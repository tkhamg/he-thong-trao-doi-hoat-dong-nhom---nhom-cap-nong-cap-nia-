from django.urls import path, include
from . import views

app_name = 'class_ops'

urlpatterns = [
    path('dev-login/<str:role>/', views.dev_switch_role_view, name='dev_switch_role'),

    # MOD-08: Quản trị tài khoản & Nhật ký (MOD-08-01 -> MOD-08-06)
    path('quan-tri/tai-khoan/', views.QuanLyTaiKhoanView.as_view(), name='quan_ly_tai_khoan'),
    path('quan-tri/nhat-ky/', views.QuanLyTaiKhoanView.as_view(), {'active_tab': 'nhat_ky'}, name='nhat_ky_tai_khoan'),
    path('quan-tri/tai-khoan/tao/', views.TaoTaiKhoanView.as_view(), name='tao_tai_khoan'),
    path('quan-tri/tai-khoan/<int:ma_tai_khoan>/cap-nhat/', views.CapNhatTaiKhoanView.as_view(), name='cap_nhat_tai_khoan'),
    path('quan-tri/tai-khoan/<int:ma_tai_khoan>/khoa-mo/', views.ToggleKhoaTaiKhoanView.as_view(), name='toggle_lock'),

    # MOD-06: Thông báo & Đơn xin vắng lớp học phần (MOD-06-01 -> MOD-06-06)
    path('thong-bao/', views.ThongBaoTuDongRedirectView.as_view(), name='thong_bao_tong_quan'),
    path('lop/<int:ma_lop_hoc_phan>/thong-bao/', views.ThongBaoLopView.as_view(), name='thong_bao_lop'),
    path('lop/<int:ma_lop_hoc_phan>/thong-bao/<int:ma_thong_bao>/sua/', views.SuaThongBaoView.as_view(), name='sua_thong_bao'),
    path('lop/<int:ma_lop_hoc_phan>/thong-bao/<int:ma_thong_bao>/xoa/', views.XoaThongBaoView.as_view(), name='xoa_thong_bao'),
    path('lop/<int:ma_lop_hoc_phan>/xin-vang/', views.GuiYeuCauVangView.as_view(), name='gui_xin_vang'),
    path('lop/<int:ma_lop_hoc_phan>/xin-vang/<int:ma_yeu_cau>/duyet/', views.DuyetYeuCauVangView.as_view(), name='duyet_xin_vang'),
    path('quan-tri/thong-bao/', views.ThongBaoTuDongRedirectView.as_view(), name='quan_tri_thong_bao'),

    # MOD-07: Đánh giá đóng góp nhóm học tập (MOD-07-01 -> MOD-07-03)
    path('danh-gia/', views.DanhGiaDongGopView.as_view(), name='danh_gia_tong_quan'),
    path('nhom/<int:ma_nhom>/danh-gia/', views.DanhGiaDongGopView.as_view(), name='danh_gia_nhom'),
    path('', include('apps.class_ops.admin_urls')),
]