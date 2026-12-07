from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/', include('apps.accounts.urls')),
    path('class-ops/', include('apps.class_ops.urls')),
    path('kanban/', include('apps.kanban.urls')),
]
