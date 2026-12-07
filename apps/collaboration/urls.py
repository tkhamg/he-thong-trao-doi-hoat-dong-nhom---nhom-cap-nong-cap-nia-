from django.urls import path

from . import views

app_name = "collaboration"

urlpatterns = [
    path("groups/<int:group_id>/messages/", views.message_history, name="message_history"),          # GET
    path("groups/<int:group_id>/messages/send/", views.send_message, name="send_message"),            # POST
    path("groups/<int:group_id>/documents/", views.list_documents, name="list_documents"),            # GET
    path("groups/<int:group_id>/documents/upload/", views.upload_document, name="upload_document"),   # POST
    path("groups/<int:group_id>/documents/<int:doc_id>/download/", views.download_document, name="download_document"),
]