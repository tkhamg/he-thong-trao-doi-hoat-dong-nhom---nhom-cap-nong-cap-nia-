from django.contrib import admin

from .models import GroupDocument, GroupMessage

admin.site.register(GroupMessage)
admin.site.register(GroupDocument)