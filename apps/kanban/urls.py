from django.urls import path
from . import views

app_name = 'kanban'

urlpatterns = [
    path('', views.danh_sach_kanban, name='danh_sach'),
    path('lop/<int:ma_lop>/tien-do/', views.tien_do_nhom_giang_vien, name='tien_do_lop'),
    path('nhom/<int:ma_nhom>/', views.kanban_board, name='board'),
    path('nhom/<int:ma_nhom>/bang/tao/', views.tao_bang_cong_viec, name='tao_bang'),
    path('nhom/<int:ma_nhom>/cot/tao/', views.tao_cot, name='tao_cot'),
    path('nhom/<int:ma_nhom>/cot/<int:ma_cot>/doi-ten/', views.doi_ten_cot, name='doi_ten_cot'),
    path('nhom/<int:ma_nhom>/nhiem-vu/tao/', views.tao_nhiem_vu, name='tao_nhiem_vu'),
    path('nhom/<int:ma_nhom>/nhiem-vu/<int:ma_nv>/cap-nhat/', views.cap_nhat_nhiem_vu, name='cap_nhat_nhiem_vu'),
    path('nhom/<int:ma_nhom>/nhiem-vu/<int:ma_nv>/thu-hoi-minh-chung/<int:ma_ls>/', views.thu_hoi_minh_chung, name='thu_hoi_minh_chung'),
    path('nhom/<int:ma_nhom>/nhiem-vu/<int:ma_nv>/phan-cong/', views.phan_cong_nhiem_vu, name='phan_cong_nhiem_vu'),
    path('nhom/<int:ma_nhom>/nhiem-vu/<int:ma_nv>/thu-hoi-phan-cong/', views.thu_hoi_phan_cong, name='thu_hoi_phan_cong'),
    path('nhom/<int:ma_nhom>/nhiem-vu/<int:ma_nv>/lich-su/', views.lich_su_nhiem_vu, name='lich_su_nhiem_vu'),
    path('nhom/<int:ma_nhom>/nhiem-vu/<int:ma_nv>/xoa/', views.xoa_nhiem_vu, name='xoa_nhiem_vu'),
]