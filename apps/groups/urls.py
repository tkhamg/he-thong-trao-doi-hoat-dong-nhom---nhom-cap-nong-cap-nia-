from django.urls import path
from . import views

app_name = 'groups'

urlpatterns = [
    path('', views.GroupsIndexView.as_view(), name='index'),
    # MOD-03-02: Xem danh sách nhóm học tập trong lớp học phần
    path('lop/<int:ma_lop>/nhom/', views.DanhSachNhomView.as_view(), name='danh_sach_nhom'),
    # MOD-03-01: Giảng viên phụ trách tạo nhóm học tập mới
    path('lop/<int:ma_lop>/nhom/tao/', views.TaoNhomView.as_view(), name='tao_nhom'),
    # Nâng cấp MOD-03: Giảng viên sửa tên nhóm & xóa nhóm (khi chưa có dữ liệu)
    path('nhom/<int:ma_nhom>/sua-ten/', views.SuaTenNhomView.as_view(), name='sua_ten_nhom'),
    path('nhom/<int:ma_nhom>/xoa/', views.XoaNhomView.as_view(), name='xoa_nhom'),
    # MOD-03-03: Sinh viên tự tham gia nhóm học tập trong lớp đã duyệt
    path('nhom/<int:ma_nhom>/tham-gia/', views.ThamGiaNhomView.as_view(), name='tham_gia_nhom'),
    # MOD-03-04 & MOD-03-05: Giảng viên phụ trách thêm/gỡ thành viên nhóm
    path('nhom/<int:ma_nhom>/thanh-vien/', views.QuanLyThanhVienView.as_view(), name='quan_ly_thanh_vien'),
    path('nhom/<int:ma_nhom>/thanh-vien/<int:ma_sv>/go/', views.GoThanhVienView.as_view(), name='go_thanh_vien'),
    # MOD-03-06: Giảng viên phụ trách lưu trữ & mở lại nhóm học tập
    path('nhom/<int:ma_nhom>/luu-tru/', views.LuuTruNhomView.as_view(), name='luu_tru_nhom'),
    path('nhom/<int:ma_nhom>/mo-luu-tru/', views.MoLuuTruNhomView.as_view(), name='mo_luu_tru_nhom'),
]