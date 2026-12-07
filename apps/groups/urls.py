from django.urls import path
from . import views

app_name = 'groups'

urlpatterns = [

    path('', views.GroupsIndexView.as_view(), name='index'),
    # MOD-03-02: Xem danh sách nhóm học tập trong lớp học phần (Màn hình 6)
    path('lop/<int:ma_lop>/nhom/', views.DanhSachNhomView.as_view(), name='danh_sach_nhom'),
    # MOD-03-01: Giảng viên tạo nhóm học tập mới (Màn hình 7)
    path('lop/<int:ma_lop>/nhom/tao/', views.TaoNhomView.as_view(), name='tao_nhom'),
    # MOD-03-03: Sinh viên tự tham gia nhóm học tập
    path('nhom/<int:ma_nhom>/tham-gia/', views.ThamGiaNhomView.as_view(), name='tham_gia_nhom'),
    # MOD-03-04 & MOD-03-05: Giảng viên quản lý thành viên nhóm (Màn hình 9)
    path('nhom/<int:ma_nhom>/thanh-vien/', views.QuanLyThanhVienView.as_view(), name='quan_ly_thanh_vien'),
    path('nhom/<int:ma_nhom>/thanh-vien/<int:ma_sv>/go/', views.GoThanhVienView.as_view(), name='go_thanh_vien'),
    # MOD-03-06: Giảng viên lưu trữ nhóm
    path('nhom/<int:ma_nhom>/luu-tru/', views.LuuTruNhomView.as_view(), name='luu_tru_nhom'),
]