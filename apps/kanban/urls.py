from django.urls import path
from . import views

app_name = 'kanban'

urlpatterns = [
    path('nhom/<int:ma_nhom>/', views.kanban_board, name='board'),
    path('nhom/<int:ma_nhom>/cot/tao/', views.tao_cot, name='tao_cot'),
    path('nhom/<int:ma_nhom>/cot/<int:ma_cot>/doi-ten/', views.doi_ten_cot, name='doi_ten_cot'),
    path('nhom/<int:ma_nhom>/nhiem-vu/tao/', views.tao_nhiem_vu, name='tao_nhiem_vu'),
    path('nhom/<int:ma_nhom>/nhiem-vu/<int:ma_nv>/cap-nhat/', views.cap_nhat_nhiem_vu, name='cap_nhat_nhiem_vu'),
    path('nhom/<int:ma_nhom>/nhiem-vu/<int:ma_nv>/xoa/', views.xoa_nhiem_vu, name='xoa_nhiem_vu'),
]