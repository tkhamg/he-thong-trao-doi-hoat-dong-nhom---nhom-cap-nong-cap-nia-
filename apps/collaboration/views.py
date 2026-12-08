from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from core.mixins import ActiveSessionMixin
from core.models import (
    LopHocPhan,
    NhomHocTap,
    TaiLieu,
    ThamGiaLop,
    ThanhVienNhom,
    TinNhan,
)


class CollaborationHomeView(ActiveSessionMixin, View):
    """Trang danh sách phòng Thảo luận & Tài liệu của người dùng."""

    def get(self, request):
        user = request.current_user
        ds_nhom = []
        ds_lop = []

        if user.vaiTro == "giang_vien":
            ds_lop = list(LopHocPhan.objects.filter(maGiangVien__maTaiKhoan=user))
            ds_nhom = list(NhomHocTap.objects.filter(maLopHocPhan__in=ds_lop))
        else:
            # Sinh viên: lấy các nhóm đã tham gia và lớp đã được duyệt
            nhom_ids = ThanhVienNhom.objects.filter(
                maSinhVien__maTaiKhoan=user
            ).values_list("maNhom_id", flat=True)
            ds_nhom = list(NhomHocTap.objects.filter(maNhom__in=nhom_ids))

            lop_ids = ThamGiaLop.objects.filter(
                maSinhVien__maTaiKhoan=user,
                trangThai="da_duyet",
            ).values_list("maLopHocPhan_id", flat=True)
            ds_lop = list(LopHocPhan.objects.filter(maLopHocPhan__in=lop_ids))

        return render(request, "collaboration/home.html", {
            "ds_nhom": ds_nhom,
            "ds_lop": ds_lop,
        })


class CollaborationRoomView(ActiveSessionMixin, View):
    """Không gian trao đổi thảo luận & quản lý tài liệu chi tiết."""

    def get(self, request, loai_phong, ma_doi_tuong):
        if loai_phong not in ("NHOM_HOC_TAP", "LOP_HOC_PHAN"):
            return redirect("collaboration:index")

        if loai_phong == "NHOM_HOC_TAP":
            doi_tuong = get_object_or_404(NhomHocTap, maNhom=ma_doi_tuong)
            tin_nhan_list = TinNhan.objects.filter(maNhom=doi_tuong).select_related("nguoiGui").order_by("ngayGui")
            tai_lieu_list = TaiLieu.objects.filter(maNhom=doi_tuong).select_related("nguoiTaiLen").order_by("-ngayTaiLen")
        else:
            doi_tuong = get_object_or_404(LopHocPhan, maLopHocPhan=ma_doi_tuong)
            tin_nhan_list = TinNhan.objects.filter(maLopHocPhan=doi_tuong).select_related("nguoiGui").order_by("ngayGui")
            tai_lieu_list = TaiLieu.objects.filter(maLopHocPhan=doi_tuong).select_related("nguoiTaiLen").order_by("-ngayTaiLen")

        return render(request, "collaboration/room.html", {
            "loai_phong": loai_phong,
            "ma_doi_tuong": ma_doi_tuong,
            "doi_tuong": doi_tuong,
            "tin_nhan_list": tin_nhan_list,
            "tai_lieu_list": tai_lieu_list,
            "current_user": request.current_user,
        })

    def post(self, request, loai_phong, ma_doi_tuong):
        user = request.current_user
        action = request.POST.get("action")

        if loai_phong == "NHOM_HOC_TAP":
            nhom = get_object_or_404(NhomHocTap, maNhom=ma_doi_tuong)
            lop = None
        else:
            lop = get_object_or_404(LopHocPhan, maLopHocPhan=ma_doi_tuong)
            nhom = None

        if action == "send_chat":
            noi_dung = request.POST.get("noi_dung", "").strip()
            if noi_dung:
                TinNhan.objects.create(
                    maNhom=nhom,
                    maLopHocPhan=lop,
                    nguoiGui=user,
                    noiDung=noi_dung,
                )
        elif action == "upload_doc":
            ten_tep = request.POST.get("tieu_de", "").strip()
            khoa_luu_tru = request.POST.get("lien_ket", "").strip()
            uploaded_file = request.FILES.get("tep_tin")

            if uploaded_file:
                ten_tep = ten_tep or uploaded_file.name
                dung_luong = uploaded_file.size
                loai_tep = uploaded_file.name.split(".")[-1].lower() if "." in uploaded_file.name else "file"
                khoa_luu_tru = f"uploads/{uploaded_file.name}"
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
                messages.success(request, "Đã thêm tài liệu thành công.")
            else:
                messages.error(request, "Vui lòng nhập tên tài liệu và chọn tệp hoặc liên kết.")

        return redirect("collaboration:room", loai_phong=loai_phong, ma_doi_tuong=ma_doi_tuong)


class XoaThaoLuanView(ActiveSessionMixin, View):
    def post(self, request, pk):
        tin_nhan = get_object_or_404(TinNhan, maTinNhan=pk)
        if tin_nhan.nguoiGui == request.current_user or request.current_user.vaiTro == "giang_vien":
            loai = "NHOM_HOC_TAP" if tin_nhan.maNhom_id else "LOP_HOC_PHAN"
            ma_dt = tin_nhan.maNhom_id or tin_nhan.maLopHocPhan_id
            tin_nhan.delete()
            messages.success(request, "Đã thu hồi tin nhắn.")
            return redirect("collaboration:room", loai_phong=loai, ma_doi_tuong=ma_dt)
        messages.error(request, "Bạn không có quyền thu hồi tin nhắn này.")
        return redirect("collaboration:index")


class XoaTaiLieuView(ActiveSessionMixin, View):
    def post(self, request, pk):
        tai_lieu = get_object_or_404(TaiLieu, maTaiLieu=pk)
        if tai_lieu.nguoiTaiLen == request.current_user or request.current_user.vaiTro == "giang_vien":
            loai = "NHOM_HOC_TAP" if tai_lieu.maNhom_id else "LOP_HOC_PHAN"
            ma_dt = tai_lieu.maNhom_id or tai_lieu.maLopHocPhan_id
            tai_lieu.delete()
            messages.success(request, "Đã xóa tài liệu.")
            return redirect("collaboration:room", loai_phong=loai, ma_doi_tuong=ma_dt)
        messages.error(request, "Bạn không có quyền xóa tài liệu này.")
        return redirect("collaboration:index")