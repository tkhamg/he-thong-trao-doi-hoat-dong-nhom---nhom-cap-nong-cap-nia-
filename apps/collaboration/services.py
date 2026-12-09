from django.db.models import Count, Q
from django.utils import timezone

from core.models import (
    LopHocPhan,
    NhomHocTap,
    TaiLieu,
    ThamGiaLop,
    ThanhVienNhom,
    TinNhan,
)
from .models import RoomReadState


TEN_KENH_CHUNG_LOP = "Kênh chung lớp học phần"


def lay_phong_cua_toi(user):
    if user.vaiTro == "giang_vien":
        ds_lop = list(
            LopHocPhan.objects.filter(maGiangVien__maTaiKhoan=user)
            .select_related("maHocKy")
        )
        return [], ds_lop

    nhom_ids = ThanhVienNhom.objects.filter(
        maSinhVien__maTaiKhoan=user
    ).values_list("maNhom_id", flat=True)
    ds_nhom = list(
        NhomHocTap.objects.filter(maNhom__in=nhom_ids)
        .select_related("maLopHocPhan")
    )
    lop_ids = ThamGiaLop.objects.filter(
        maSinhVien__maTaiKhoan=user,
        trangThai="da_duyet",
    ).values_list("maLopHocPhan_id", flat=True)
    ds_lop = list(
        LopHocPhan.objects.filter(maLopHocPhan__in=lop_ids)
        .select_related("maHocKy")
    )
    return ds_nhom, ds_lop


def lay_noi_dung_chua_xem(user, ds_nhom, ds_lop):
    """Đếm tin nhắn và tài liệu mới cho từng phòng người dùng được phép xem."""
    room_counts = {}
    room_state_query = Q()
    room_groups = {}
    course_ids = []

    for nhom in ds_nhom:
        key = ("NHOM_HOC_TAP", nhom.maNhom)
        room_counts[key] = {"tin_nhan": 0, "tai_lieu": 0}
        room_groups[nhom.maNhom] = key
        room_state_query |= Q(loai_phong=key[0], ma_doi_tuong=key[1])

    for lop in ds_lop:
        key = ("LOP_HOC_PHAN", lop.maLopHocPhan)
        room_counts[key] = {"tin_nhan": 0, "tai_lieu": 0}
        course_ids.append(lop.maLopHocPhan)
        room_state_query |= Q(loai_phong=key[0], ma_doi_tuong=key[1])

    if not room_counts:
        return room_counts

    room_states = {
        (state.loai_phong, state.ma_doi_tuong): state
        for state in RoomReadState.objects.filter(
            maTaiKhoan=user,
        ).filter(room_state_query)
    }

    if course_ids:
        class_channel_ids = NhomHocTap.objects.filter(
            maLopHocPhan_id__in=course_ids,
            tenNhom=TEN_KENH_CHUNG_LOP,
        ).values_list("maNhom", flat=True)
        for group_id, course_id in NhomHocTap.objects.filter(
            maNhom__in=class_channel_ids,
        ).values_list("maNhom", "maLopHocPhan_id"):
            room_groups[group_id] = ("LOP_HOC_PHAN", course_id)

    message_query = Q()
    has_message_room = False
    for group_id, key in room_groups.items():
        if key not in room_counts:
            continue
        branch = Q(maNhom_id=group_id)
        state = room_states.get(key)
        if state and state.thao_luan_da_xem_luc:
            branch &= Q(ngayGui__gt=state.thao_luan_da_xem_luc)
        message_query |= branch
        has_message_room = True

    if has_message_room:
        messages_by_group = (
            TinNhan.objects.filter(message_query)
            .exclude(nguoiGui=user)
            .values("maNhom_id")
            .annotate(total=Count("maTinNhan"))
        )
        for item in messages_by_group:
            key = room_groups[item["maNhom_id"]]
            room_counts[key]["tin_nhan"] += item["total"]

    document_query = Q()
    has_document_room = False
    for group_id, key in room_groups.items():
        if key not in room_counts:
            continue
        state = room_states.get(key)
        branch = Q(maNhom_id=group_id)
        if state and state.tai_lieu_da_xem_luc:
            branch &= Q(ngayTaiLen__gt=state.tai_lieu_da_xem_luc)
        document_query |= branch
        has_document_room = True

    for course_id in course_ids:
        key = ("LOP_HOC_PHAN", course_id)
        state = room_states.get(key)
        branch = Q(maLopHocPhan_id=course_id)
        if state and state.tai_lieu_da_xem_luc:
            branch &= Q(ngayTaiLen__gt=state.tai_lieu_da_xem_luc)
        document_query |= branch
        has_document_room = True

    if has_document_room:
        documents_by_room = (
            TaiLieu.objects.filter(document_query)
            .exclude(nguoiTaiLen=user)
            .values("maNhom_id", "maLopHocPhan_id")
            .annotate(total=Count("maTaiLieu"))
        )
        for item in documents_by_room:
            key = (
                ("NHOM_HOC_TAP", item["maNhom_id"])
                if item["maNhom_id"] is not None
                else ("LOP_HOC_PHAN", item["maLopHocPhan_id"])
            )
            if key in room_counts:
                room_counts[key]["tai_lieu"] += item["total"]

    return room_counts


def danh_dau_phong_da_xem(user, loai_phong, ma_doi_tuong, tab):
    field = {
        "posts": "thao_luan_da_xem_luc",
        "files": "tai_lieu_da_xem_luc",
    }.get(tab)
    if not field:
        return False

    state, _ = RoomReadState.objects.get_or_create(
        maTaiKhoan=user,
        loai_phong=loai_phong,
        ma_doi_tuong=ma_doi_tuong,
    )
    setattr(state, field, timezone.now())
    state.save(update_fields=[field])
    return True
