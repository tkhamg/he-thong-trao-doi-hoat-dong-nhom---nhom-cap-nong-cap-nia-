import os
from django.contrib import messages
from django.core.files.storage import FileSystemStorage
from django.http import FileResponse, Http404, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.clickjacking import xframe_options_sameorigin

from core.mixins import ActiveSessionMixin
from core.models import (
    LopHocPhan,
    NhomHocTap,
    TaiLieu,
    ThamGiaLop,
    ThanhVienNhom,
    TinNhan,
)
from .preview import build_document_preview, guess_content_type, resolve_file_path
from . import services


def kiem_tra_quyen_phong(user, loai_phong, ma_doi_tuong):
    """Kiểm tra người dùng có thuộc lớp học phần hoặc nhóm học tập này không."""
    if loai_phong == "NHOM_HOC_TAP":
        nhom = get_object_or_404(NhomHocTap, maNhom=ma_doi_tuong)
        if user.vaiTro == "quan_tri_vien":
            hop_le = True
        elif user.vaiTro == "giang_vien":
            hop_le = False
        else:
            hop_le = ThanhVienNhom.objects.filter(
                maNhom=nhom, maSinhVien__maTaiKhoan=user
            ).exists()
        return nhom, None, hop_le

    lop = get_object_or_404(LopHocPhan, maLopHocPhan=ma_doi_tuong)
    if user.vaiTro == "quan_tri_vien":
        hop_le = True
    elif user.vaiTro == "giang_vien":
        hop_le = lop.maGiangVien.maTaiKhoan_id == user.maTaiKhoan
    else:
        hop_le = ThamGiaLop.objects.filter(
            maLopHocPhan=lop, maSinhVien__maTaiKhoan=user, trangThai="da_duyet"
        ).exists()
    return None, lop, hop_le


class CollaborationHomeView(ActiveSessionMixin, View):
    """Trang danh sách Lớp học & Nhóm kiểu Microsoft Teams."""

    def get(self, request):
        user = request.current_user
        ds_nhom, ds_lop = services.lay_phong_cua_toi(user)
        room_activity = services.lay_noi_dung_chua_xem(user, ds_nhom, ds_lop)
        for nhom in ds_nhom:
            activity = room_activity[("NHOM_HOC_TAP", nhom.maNhom)]
            nhom.tin_nhan_moi = activity["tin_nhan"]
            nhom.tai_lieu_moi = activity["tai_lieu"]
        for lop in ds_lop:
            activity = room_activity[("LOP_HOC_PHAN", lop.maLopHocPhan)]
            lop.tin_nhan_moi = activity["tin_nhan"]
            lop.tai_lieu_moi = activity["tai_lieu"]

        return render(request, "collaboration/home.html", {
            "ds_nhom": ds_nhom,
            "ds_lop": ds_lop,
            "room_activity": room_activity,
        })


class CollaborationRoomView(ActiveSessionMixin, View):
    """Không gian kênh Chung: Tab Thảo luận (Messenger) & Tab Đã chia sẻ (Tệp)."""

    def get(self, request, loai_phong, ma_doi_tuong):
        if loai_phong not in ("NHOM_HOC_TAP", "LOP_HOC_PHAN"):
            return redirect("collaboration:index")

        nhom, lop, hop_le = kiem_tra_quyen_phong(request.current_user, loai_phong, ma_doi_tuong)
        if not hop_le:
            messages.error(request, "Bạn không có quyền truy cập kênh trao đổi này.")
            return redirect("collaboration:index")

        if loai_phong == "NHOM_HOC_TAP":
            doi_tuong = nhom
            tin_nhan_list = (
                TinNhan.objects.filter(maNhom=nhom)
                .select_related("nguoiGui")
                .order_by("ngayGui")
            )
            tai_lieu_list = (
                TaiLieu.objects.filter(maNhom=nhom)
                .select_related("nguoiTaiLen")
                .order_by("-ngayTaiLen")
            )
        else:
            doi_tuong = lop
            tin_nhan_list = (
                TinNhan.objects.filter(maNhom__maLopHocPhan=lop, maNhom__tenNhom="K\u00eanh chung l\u1edbp h\u1ecdc ph\u1ea7n")
                .select_related("nguoiGui")
                .order_by("ngayGui")
            )
            tai_lieu_list = (
                TaiLieu.objects.filter(maLopHocPhan=lop)
                .select_related("nguoiTaiLen")
                .order_by("-ngayTaiLen")
            )

        if request.GET.get("ajax") == "messages":
            ids = list(tin_nhan_list.values_list("maTinNhan", flat=True))
            after_raw = request.GET.get("after", "").strip()
            qs = tin_nhan_list.filter(maTinNhan__gt=int(after_raw)) if after_raw.isdigit() else tin_nhan_list
            messages_data = []
            for m in qs:
                dt = timezone.localtime(m.ngayGui) if timezone.is_aware(m.ngayGui) else m.ngayGui
                ho_ten = m.nguoiGui.hoTen or "Th\u00e0nh vi\u00ean"
                is_mine = m.nguoiGui_id == request.current_user.maTaiKhoan
                messages_data.append({
                    "id": m.maTinNhan,
                    "sender_id": m.nguoiGui_id,
                    "sender_name": ho_ten,
                    "avatar_text": ho_ten[:2].upper(),
                    "is_lecturer": m.nguoiGui.vaiTro == "giang_vien",
                    "is_mine": is_mine,
                    "can_delete": is_mine or request.current_user.vaiTro == "giang_vien",
                    "delete_url": reverse("collaboration:xoa_thao_luan", args=[m.maTinNhan]),
                    "content": m.noiDung,
                    "time": dt.strftime("%H:%M"),
                    "full_time": dt.strftime("%H:%M %d/%m/%Y"),
                    "date_iso": dt.strftime("%Y-%m-%d"),
                    "date_label": dt.strftime("%d/%m/%Y"),
                    "ts": int(dt.timestamp()),
                })
            return JsonResponse({"count": len(ids), "ids": ids, "messages": messages_data})

        tab = request.GET.get("tab", "").strip().lower()
        active_tab = "files" if tab in ("files", "tai-lieu", "tai_lieu", "da-chia-se") else "posts"
        services.danh_dau_phong_da_xem(
            request.current_user,
            loai_phong,
            ma_doi_tuong,
            active_tab,
        )
        room_activity = services.lay_noi_dung_chua_xem(
            request.current_user,
            [nhom] if nhom else [],
            [lop] if lop else [],
        ).get((loai_phong, int(ma_doi_tuong)), {"tin_nhan": 0, "tai_lieu": 0})

        return render(request, "collaboration/room.html", {
            "loai_phong": loai_phong,
            "ma_doi_tuong": ma_doi_tuong,
            "doi_tuong": doi_tuong,
            "tin_nhan_list": tin_nhan_list,
            "tai_lieu_list": tai_lieu_list,
            "current_user": request.current_user,
            "active_tab": active_tab,
            "room_unread_messages": room_activity["tin_nhan"],
            "room_unread_documents": room_activity["tai_lieu"],
        })

    def post(self, request, loai_phong, ma_doi_tuong):
        user = request.current_user
        nhom, lop, hop_le = kiem_tra_quyen_phong(user, loai_phong, ma_doi_tuong)
        if not hop_le:
            messages.error(request, "Bạn không có quyền thao tác trong kênh này.")
            return redirect("collaboration:index")

        action = request.POST.get("action")

        if action == "send_chat":
            noi_dung = request.POST.get("noi_dung", "").strip()
            if noi_dung:
                target_nhom = nhom
                if target_nhom is None and lop is not None:
                    target_nhom, _ = NhomHocTap.objects.get_or_create(
                        maLopHocPhan=lop,
                        tenNhom="Kênh chung lớp học phần",
                    )
                TinNhan.objects.create(
                    maNhom=target_nhom,
                    nguoiGui=user,
                    noiDung=noi_dung,
                )
                messages.success(request, "Đã gửi tin nhắn.")

        elif action == "upload_doc":
            ten_tep = request.POST.get("tieu_de", "").strip()
            khoa_luu_tru = request.POST.get("lien_ket", "").strip()
            uploaded_file = request.FILES.get("tep_tin")

            if uploaded_file:
                fs = FileSystemStorage(location="media/collaboration")
                saved_name = fs.save(uploaded_file.name, uploaded_file)
                ten_tep = ten_tep or uploaded_file.name
                dung_luong = uploaded_file.size
                loai_tep = (
                    uploaded_file.name.split(".")[-1].lower()
                    if "." in uploaded_file.name
                    else "file"
                )
                khoa_luu_tru = f"collaboration/{saved_name}"
            else:
                dung_luong = 1
                loai_tep = "link"

            if ten_tep and khoa_luu_tru:
                TaiLieu.objects.create(
                    maNhom=nhom,
                    maLopHocPhan=lop,
                    nguoiTaiLen=user,
                    tenTep=ten_tep,
                    khoaLuuTru=khoa_luu_tru,
                    dungLuong=dung_luong,
                    loaiTep=loai_tep,
                )
                messages.success(request, "Đã tải tài liệu lên thư mục General.")
            else:
                messages.error(request, "Vui lòng nhập tên tài liệu và chọn tệp hoặc dán liên kết.")

        return redirect("collaboration:room", loai_phong=loai_phong, ma_doi_tuong=ma_doi_tuong)


class MarkRoomReadView(ActiveSessionMixin, View):
    def post(self, request, loai_phong, ma_doi_tuong):
        nhom, lop, hop_le = kiem_tra_quyen_phong(
            request.current_user,
            loai_phong,
            ma_doi_tuong,
        )
        if not hop_le:
            return JsonResponse({"error": "Bạn không có quyền truy cập kênh này."}, status=403)

        tab = request.POST.get("tab", "")
        if not services.danh_dau_phong_da_xem(
            request.current_user,
            loai_phong,
            ma_doi_tuong,
            tab,
        ):
            return JsonResponse({"error": "Tab không hợp lệ."}, status=400)

        return JsonResponse({"ok": True})


class CollaborationUnreadSummaryView(ActiveSessionMixin, View):
    def get(self, request):
        ds_nhom, ds_lop = services.lay_phong_cua_toi(request.current_user)
        room_activity = services.lay_noi_dung_chua_xem(
            request.current_user,
            ds_nhom,
            ds_lop,
        )
        tin_nhan_moi = sum(room["tin_nhan"] for room in room_activity.values())
        tai_lieu_moi = sum(room["tai_lieu"] for room in room_activity.values())
        rooms = [
            {
                "loai_phong": "NHOM_HOC_TAP",
                "ma_doi_tuong": nhom.maNhom,
                "ten_phong": nhom.tenNhom,
                **room_activity[("NHOM_HOC_TAP", nhom.maNhom)],
            }
            for nhom in ds_nhom
        ] + [
            {
                "loai_phong": "LOP_HOC_PHAN",
                "ma_doi_tuong": lop.maLopHocPhan,
                "ten_phong": lop.tenLopHocPhan,
                **room_activity[("LOP_HOC_PHAN", lop.maLopHocPhan)],
            }
            for lop in ds_lop
        ]
        return JsonResponse({
            "tin_nhan_moi": tin_nhan_moi,
            "tai_lieu_moi": tai_lieu_moi,
            "tong_noi_dung_moi": tin_nhan_moi + tai_lieu_moi,
            "rooms": rooms,
        })


def _kiem_tra_quyen_tai_lieu(user, tai_lieu):
    loai_phong = "NHOM_HOC_TAP" if tai_lieu.maNhom_id else "LOP_HOC_PHAN"
    ma_doi_tuong = tai_lieu.maNhom_id or tai_lieu.maLopHocPhan_id
    if not ma_doi_tuong:
        return user.vaiTro == "quan_tri_vien"
    _, _, hop_le = kiem_tra_quyen_phong(user, loai_phong, ma_doi_tuong)
    return hop_le


def _ten_tep_co_duoi(tai_lieu, file_path):
    ten = (tai_lieu.tenTep or "").strip() or os.path.basename(file_path)
    ext = (tai_lieu.loaiTep or "").strip().lower()
    if ext and ext not in ("link", "file") and not ten.lower().endswith(f".{ext}"):
        return f"{ten}.{ext}"
    return ten


class XemTruocTaiLieuView(ActiveSessionMixin, View):
    """Trả về dữ liệu JSON để hiển thị modal xem trước tài liệu."""

    def get(self, request, pk):
        tai_lieu = get_object_or_404(TaiLieu.objects.select_related("nguoiTaiLen"), maTaiLieu=pk)
        if not _kiem_tra_quyen_tai_lieu(request.current_user, tai_lieu):
            return JsonResponse({"error": "Bạn không có quyền xem tài liệu này."}, status=403)

        raw_url = reverse("collaboration:noi_dung_tai_lieu", args=[tai_lieu.maTaiLieu])
        download_url = (
            tai_lieu.khoaLuuTru
            if tai_lieu.loaiTep == "link"
            else reverse("collaboration:tai_xuong_tai_lieu", args=[tai_lieu.maTaiLieu])
        )
        data = build_document_preview(tai_lieu, raw_url=raw_url, download_url=download_url)
        return JsonResponse(data)


@method_decorator(xframe_options_sameorigin, name="dispatch")
class NoiDungTaiLieuView(ActiveSessionMixin, View):
    """Phục vụ tệp tin inline (PDF/ảnh) để nhúng trong modal hoặc mở tab mới."""

    def get(self, request, pk):
        tai_lieu = get_object_or_404(TaiLieu, maTaiLieu=pk)
        if not _kiem_tra_quyen_tai_lieu(request.current_user, tai_lieu):
            return HttpResponseForbidden("Bạn không có quyền xem tài liệu này.")
        if tai_lieu.loaiTep == "link":
            return redirect(tai_lieu.khoaLuuTru)

        file_path = resolve_file_path(tai_lieu.khoaLuuTru)
        if not file_path:
            raise Http404("Tệp tin không còn tồn tại trên máy chủ.")

        ext = (tai_lieu.loaiTep or "").strip().lower()
        content_type = guess_content_type(file_path, ext)
        filename = _ten_tep_co_duoi(tai_lieu, file_path)
        return FileResponse(
            open(file_path, "rb"),
            as_attachment=False,
            filename=filename,
            content_type=content_type,
        )


class TaiXuongTaiLieuView(ActiveSessionMixin, View):
    """Cho phép thành viên trong lớp/nhóm tải tệp vật lý về máy."""

    def get(self, request, pk):
        tai_lieu = get_object_or_404(TaiLieu, maTaiLieu=pk)
        if not _kiem_tra_quyen_tai_lieu(request.current_user, tai_lieu):
            return HttpResponseForbidden("Bạn không có quyền tải tài liệu này.")
        if tai_lieu.loaiTep == "link":
            return redirect(tai_lieu.khoaLuuTru)

        file_path = resolve_file_path(tai_lieu.khoaLuuTru)
        if not file_path:
            raise Http404("Tệp tin không còn tồn tại trên máy chủ.")

        filename = _ten_tep_co_duoi(tai_lieu, file_path)
        return FileResponse(open(file_path, "rb"), as_attachment=True, filename=filename)


class XoaThaoLuanView(ActiveSessionMixin, View):
    def post(self, request, pk):
        tin_nhan = get_object_or_404(TinNhan, maTinNhan=pk)
        if tin_nhan.nguoiGui == request.current_user or request.current_user.vaiTro == "giang_vien":
            nhom = tin_nhan.maNhom
            tin_nhan.delete()
            messages.success(request, "Đã thu hồi tin nhắn.")
            if nhom and nhom.tenNhom == "Kênh chung lớp học phần":
                return redirect(
                    "collaboration:room",
                    loai_phong="LOP_HOC_PHAN",
                    ma_doi_tuong=nhom.maLopHocPhan_id,
                )
            if nhom:
                return redirect(
                    "collaboration:room",
                    loai_phong="NHOM_HOC_TAP",
                    ma_doi_tuong=nhom.maNhom,
                )
            return redirect("collaboration:index")
        messages.error(request, "Bạn không có quyền thu hồi tin nhắn này.")
        return redirect("collaboration:index")


class XoaTaiLieuView(ActiveSessionMixin, View):
    def post(self, request, pk):
        tai_lieu = get_object_or_404(TaiLieu, maTaiLieu=pk)
        if tai_lieu.nguoiTaiLen == request.current_user or request.current_user.vaiTro == "giang_vien":
            loai = "NHOM_HOC_TAP" if tai_lieu.maNhom_id else "LOP_HOC_PHAN"
            ma_dt = tai_lieu.maNhom_id or tai_lieu.maLopHocPhan_id
            if tai_lieu.loaiTep != "link":
                file_path = os.path.join("media", tai_lieu.khoaLuuTru)
                if os.path.exists(file_path):
                    os.remove(file_path)
            tai_lieu.delete()
            messages.success(request, "Đã xóa tài liệu.")
            return redirect("collaboration:room", loai_phong=loai, ma_doi_tuong=ma_dt)
        messages.error(request, "Bạn không có quyền xóa tài liệu này.")
        return redirect("collaboration:index")