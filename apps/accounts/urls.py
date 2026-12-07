from django.urls import path
from . import views

app_name = 'accounts'

urlpatterns = [
    path('register/', views.dang_ky, name='register'),
    path('login/', views.dang_nhap, name='login'),
    path('logout/', views.dang_xuat, name='logout'),
    path('profile/student/', views.ho_so_sinh_vien, name='profile_sv'),
    path('profile/lecturer/', views.ho_so_giang_vien, name='profile_gv'),
]