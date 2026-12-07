from django.contrib import admin
from django.urls import path, include
from django.views.generic import RedirectView

urlpatterns = [
    path('', RedirectView.as_view(pattern_name='kanban:danh_sach', permanent=False)),
    path('login/', RedirectView.as_view(pattern_name='accounts:login', permanent=False)),
    path('admin/', admin.site.urls),
    path('accounts/', include('apps.accounts.urls')),
    path('class-ops/', include('apps.class_ops.urls')),
    path('groups/', include('apps.groups.urls')),
    path('kanban/', include('apps.kanban.urls')),
]
