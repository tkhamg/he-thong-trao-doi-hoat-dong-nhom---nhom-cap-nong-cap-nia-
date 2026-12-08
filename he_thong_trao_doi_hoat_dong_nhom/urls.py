from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from apps.accounts import views as account_views

urlpatterns = [
    path('', account_views.trang_chu, name='landing'),
    path('admin/', admin.site.urls),
    path('accounts/', include('apps.accounts.urls')),
    path('courses/', include('apps.courses.urls')),
    path('groups/', include('apps.groups.urls')),
    path('kanban/', include('apps.kanban.urls')),
    path('', include('apps.class_ops.urls')),
    path("collaboration/", include("apps.collaboration.urls")),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)