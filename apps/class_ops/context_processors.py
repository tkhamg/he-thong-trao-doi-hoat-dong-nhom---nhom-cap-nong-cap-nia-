from . import services


def class_ops_notification_counts(request):
    user = getattr(request, 'current_user', None)
    if not user:
        return {
            'class_ops_announcement_count': 0,
            'class_ops_absence_count': 0,
            'class_ops_notification_total': 0,
        }

    ds_lop = services.lay_ds_lop_cho_thong_bao(user)
    totals = {
        'class_ops_announcement_count': 0,
        'class_ops_absence_count': 0,
    }
    for lop in ds_lop:
        if user.vaiTro != 'giang_vien':
            totals['class_ops_announcement_count'] += lop.so_thong_bao_chua_doc
        totals['class_ops_absence_count'] += lop.so_don_vang_chua_xem
    totals['class_ops_notification_total'] = (
        totals['class_ops_announcement_count'] + totals['class_ops_absence_count']
    )
    return totals
