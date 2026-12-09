from django.urls import path
from . import admin_views

urlpatterns = [
    path('quan-tri/', admin_views.thong_ke_tong_quan, name='admin_thong_ke'),
    path(
        'quan-tri/he-thong/',
        admin_views.thong_tin_he_thong,
        name='admin_thong_tin_he_thong',
    ),
    path('quan-tri/vai-tro/', admin_views.phan_quyen_vai_tro, name='admin_vai_tro'),
    path('quan-tri/lop-hoc-phan/', admin_views.quan_tri_lop_hoc_phan, name='admin_lop_hoc_phan'),
    path('quan-tri/nhom/', admin_views.quan_tri_nhom_hoc_tap, name='admin_nhom_hoc_tap'),
]