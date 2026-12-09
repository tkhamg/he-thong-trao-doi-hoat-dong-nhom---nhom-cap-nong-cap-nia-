from django.urls import path
from . import views

app_name = "collaboration"

urlpatterns = [
    path("", views.CollaborationHomeView.as_view(), name="index"),
    path("danh-sach/", views.CollaborationHomeView.as_view(), name="danh_sach"),
    path("phong/<str:loai_phong>/<int:ma_doi_tuong>/", views.CollaborationRoomView.as_view(), name="room"),
    path(
        "phong/<str:loai_phong>/<int:ma_doi_tuong>/da-xem/",
        views.MarkRoomReadView.as_view(),
        name="mark_room_read",
    ),
    path(
        "thong-bao-chua-doc/",
        views.CollaborationUnreadSummaryView.as_view(),
        name="unread_summary",
    ),
    path("thao-luan/xoa/<int:pk>/", views.XoaThaoLuanView.as_view(), name="xoa_thao_luan"),
    path("tai-lieu/xoa/<int:pk>/", views.XoaTaiLieuView.as_view(), name="xoa_tai_lieu"),
    path("tai-lieu/xem-truoc/<int:pk>/", views.XemTruocTaiLieuView.as_view(), name="xem_truoc_tai_lieu"),
    path("tai-lieu/noi-dung/<int:pk>/", views.NoiDungTaiLieuView.as_view(), name="noi_dung_tai_lieu"),
    path("tai-lieu/tai-xuong/<int:pk>/", views.TaiXuongTaiLieuView.as_view(), name="tai_xuong_tai_lieu"),
]
