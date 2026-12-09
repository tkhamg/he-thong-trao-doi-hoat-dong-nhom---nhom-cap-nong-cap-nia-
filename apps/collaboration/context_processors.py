from . import services


def collaboration_notification_counts(request):
    user = getattr(request, "current_user", None)
    if not user:
        return {
            "collaboration_unread_messages": 0,
            "collaboration_unread_documents": 0,
            "collaboration_unread_total": 0,
        }

    ds_nhom, ds_lop = services.lay_phong_cua_toi(user)
    room_activity = services.lay_noi_dung_chua_xem(user, ds_nhom, ds_lop)
    messages = sum(room["tin_nhan"] for room in room_activity.values())
    documents = sum(room["tai_lieu"] for room in room_activity.values())
    return {
        "collaboration_unread_messages": messages,
        "collaboration_unread_documents": documents,
        "collaboration_unread_total": messages + documents,
    }
