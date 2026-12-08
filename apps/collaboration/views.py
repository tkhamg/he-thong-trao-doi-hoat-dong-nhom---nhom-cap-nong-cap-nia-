import mimetypes
import os
import re
from collections import Counter
from urllib.parse import urlparse

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.files.storage import FileSystemStorage
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.template.defaultfilters import filesizeformat
from django.urls import reverse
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

# Tên nhóm ẩn dùng làm "Kênh chung" của lớp học phần
KENH_CHUNG = "Kênh chung lớp học phần"

# Thư mục lưu tệp: luôn tính từ thư mục gốc dự án, không phụ thuộc nơi chạy lệnh runserver
MEDIA_DIR = os.path.join(str(getattr(settings, "BASE_DIR", os.getcwd())), "media")


# ---------------------------------------------------------------------------
# Phân loại & xem trước tài liệu
# ---------------------------------------------------------------------------
ANH_EXT = {"png", "jpg", "jpeg", "gif", "webp"}

# Đuôi tệp -> cách xem trước trong trình duyệt
#   frame: nhúng trực tiếp (PDF, txt) | image: thẻ <img>
#   docx / xlsx / pptx: dựng lại bằng thư viện JS phía trình duyệt
KIEU_XEM_THEO_EXT = {
    "pdf": "frame", "txt": "frame",
    "png": "image", "jpg": "image", "jpeg": "image", "gif": "image", "webp": "image",
    "docx": "docx",
    "xls": "xlsx", "xlsx": "xlsx", "csv": "xlsx",
    "pptx": "pptx",
}

KHONG_XEM_DUOC = {
    "doc": "Định dạng .doc cũ không xem trước được. Hãy tải về hoặc lưu lại thành .docx.",
    "ppt": "Định dạng .ppt cũ không xem trước được. Hãy tải về hoặc lưu lại thành .pptx.",
}

_GOOGLE_RE = re.compile(
    r"^https?://(?:drive|docs)\.google\.com/(file|document|spreadsheets|presentation)/d/([\w-]+)"
)
_YOUTUBE_RE = re.compile(
    r"^https?://(?:www\.|m\.)?(?:youtube\.com/watch\?(?:[^#]*&)?v=|youtu\.be/)([\w-]{11})"
)


def la_link_hop_le(url):
    return urlparse(url or "").scheme in ("http", "https")


def link_nhung(url):
    """Đổi link Google Drive/Docs/Sheets/Slides/YouTube sang dạng nhúng được.
    Chỉ trả về URL do server tự dựng từ ID, không bao giờ nhúng nguyên link người dùng nhập."""
    m = _GOOGLE_RE.match(url)
    if m:
        kind, file_id = m.groups()
        host = "drive.google.com" if kind == "file" else "docs.google.com"
        return f"https://{host}/{kind}/d/{file_id}/preview"
    m = _YOUTUBE_RE.match(url)
    if m:
        return f"https://www.youtube.com/embed/{m.group(1)}"
    return ""


def gan_thong_tin_hien_thi(tai_lieu):
    """Gắn thêm thuộc tính phục vụ giao diện: loại, nhãn, cách xem trước, URL xem trước..."""
    ext = (tai_lieu.loaiTep or "").lower()
    tai_lieu.link_goc = ""
    tai_lieu.url_xem = ""
    tai_lieu.ly_do = ""

    if ext == "link":
        url = (tai_lieu.khoaLuuTru or "").strip()
        hop_le = la_link_hop_le(url)
        tai_lieu.loai_nhom = "link"
        tai_lieu.nhan_loai = "Liên kết"
        tai_lieu.link_goc = url if hop_le else ""
        tai_lieu.phu_de = urlparse(url).netloc if hop_le else "Liên kết không hợp lệ"
        nhung = link_nhung(url) if hop_le else ""
        if nhung:
            tai_lieu.kieu_xem = "embed"
            tai_lieu.url_xem = nhung
        else:
            tai_lieu.kieu_xem = "none"
            tai_lieu.ly_do = (
                "Trang này không cho xem trước, hãy mở ở tab mới."
                if hop_le else "Liên kết không hợp lệ."
            )
        return tai_lieu

    if ext in ("doc", "docx"):
        tai_lieu.loai_nhom, tai_lieu.nhan_loai = "word", "Word"
    elif ext in ("ppt", "pptx"):
        tai_lieu.loai_nhom, tai_lieu.nhan_loai = "ppt", "PowerPoint"
    elif ext in ("xls", "xlsx", "csv"):
        tai_lieu.loai_nhom, tai_lieu.nhan_loai = "excel", "Excel"
    elif ext == "pdf":
        tai_lieu.loai_nhom, tai_lieu.nhan_loai = "pdf", "PDF"
    elif ext in ANH_EXT:
        tai_lieu.loai_nhom, tai_lieu.nhan_loai = "other", "Hình ảnh"
    else:
        tai_lieu.loai_nhom, tai_lieu.nhan_loai = "other", "Tệp"

    tai_lieu.phu_de = f"{tai_lieu.nhan_loai} · {filesizeformat(tai_lieu.dungLuong)}"
    kieu = KIEU_XEM_THEO_EXT.get(ext)
    if kieu:
        tai_lieu.kieu_xem = kieu
        tai_lieu.url_xem = reverse("collaboration:xem_truoc_tai_lieu", args=[tai_lieu.maTaiLieu])
    else:
        tai_lieu.kieu_xem = "none"
        tai_lieu.ly_do = KHONG_XEM_DUOC.get(ext, "Định dạng này chưa hỗ trợ xem trước, hãy tải về.")
    return tai_lieu


def duong_dan_tep(tai_lieu):
    return os.path.join(MEDIA_DIR, tai_lieu.khoaLuuTru)


def ten_tai_ve(tai_lieu):
    """Tên tệp khi tải về: tự thêm đuôi nếu người dùng đặt tên không có đuôi."""
    ten = tai_lieu.tenTep or "tai-lieu"
    ext = (tai_lieu.loaiTep or "").lower()
    if ext and ext != "file" and not ten.lower().endswith("." + ext):
        ten = f"{ten}.{ext}"
    return ten


# ---------------------------------------------------------------------------
# Kiểm tra quyền
# ---------------------------------------------------------------------------
def kiem_tra_quyen_phong(user, loai_phong, ma_doi_tuong):
    """Kiểm tra quyền vào kênh.
    - Kênh lớp học phần: sinh viên đã được duyệt vào lớp, hoặc giảng viên phụ trách lớp.
    - Kênh nhóm học tập: CHỈ thành viên của nhóm. Giảng viên không vào được chat nhóm."""
    if loai_phong == "NHOM_HOC_TAP":
        nhom = get_object_or_404(NhomHocTap, maNhom=ma_doi_tuong)
        hop_le = user.vaiTro != "giang_vien" and ThanhVienNhom.objects.filter(
            maNhom=nhom, maSinhVien__maTaiKhoan=user
        ).exists()
        return nhom, None, hop_le

    lop = get_object_or_404(LopHocPhan, maLopHocPhan=ma_doi_tuong)
    if user.vaiTro == "giang_vien":
        hop_le = lop.maGiangVien.maTaiKhoan_id == user.maTaiKhoan
    else:
        hop_le = ThamGiaLop.objects.filter(
            maLopHocPhan=lop, maSinhVien__maTaiKhoan=user, trangThai="da_duyet"
        ).exists()
    return None, lop, hop_le


def kiem_tra_quyen_tai_lieu(user, tai_lieu):
    """Chỉ thành viên của nhóm/lớp chứa tài liệu mới được xem hoặc tải."""
    if tai_lieu.maNhom_id:
        _, _, hop_le = kiem_tra_quyen_phong(user, "NHOM_HOC_TAP", tai_lieu.maNhom_id)
    else:
        _, _, hop_le = kiem_tra_quyen_phong(user, "LOP_HOC_PHAN", tai_lieu.maLopHocPhan_id)
    return hop_le


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------
class CollaborationHomeView(ActiveSessionMixin, View):
    """Trang danh sách Lớp học & Nhóm kiểu Microsoft Teams."""

    def get(self, request):
        user = request.current_user
        ds_nhom = []
        ds_lop = []

        if user.vaiTro == "giang_vien":
            # Giảng viên chỉ thấy kênh lớp; chat của từng nhóm là riêng tư với thành viên nhóm
            ds_lop = list(LopHocPhan.objects.filter(maGiangVien__maTaiKhoan=user))
        else:
            nhom_ids = ThanhVienNhom.objects.filter(
                maSinhVien__maTaiKhoan=user
            ).values_list("maNhom_id", flat=True)
            ds_nhom = list(
                NhomHocTap.objects.filter(maNhom__in=nhom_ids)
                .exclude(tenNhom=KENH_CHUNG)
                .select_related("maLopHocPhan")
            )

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
            tai_lieu_qs = (
                TaiLieu.objects.filter(maNhom=nhom)
                .select_related("nguoiTaiLen")
                .order_by("-ngayTaiLen")
            )
        else:
            doi_tuong = lop
            tin_nhan_list = (
                TinNhan.objects.filter(maNhom__maLopHocPhan=lop, maNhom__tenNhom=KENH_CHUNG)
                .select_related("nguoiGui")
                .order_by("ngayGui")
            )
            tai_lieu_qs = (
                TaiLieu.objects.filter(maLopHocPhan=lop)
                .select_related("nguoiTaiLen")
                .order_by("-ngayTaiLen")
            )

        tai_lieu_list = [gan_thong_tin_hien_thi(tl) for tl in tai_lieu_qs]
        dem = Counter(tl.loai_nhom for tl in tai_lieu_list)
        dem_loai = {k: dem.get(k, 0) for k in ("word", "ppt", "excel", "pdf", "link", "other")}
        dem_loai["all"] = len(tai_lieu_list)

        return render(request, "collaboration/room.html", {
            "loai_phong": loai_phong,
            "ma_doi_tuong": ma_doi_tuong,
            "doi_tuong": doi_tuong,
            "tin_nhan_list": tin_nhan_list,
            "tai_lieu_list": tai_lieu_list,
            "dem_loai": dem_loai,
            "co_quyen_kiem_duyet": request.current_user.vaiTro == "giang_vien" and loai_phong == "LOP_HOC_PHAN",
            "current_user": request.current_user,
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
                        tenNhom=KENH_CHUNG,
                    )
                TinNhan.objects.create(
                    maNhom=target_nhom,
                    nguoiGui=user,
                    noiDung=noi_dung,
                )

        elif action == "upload_doc":
            ten_tep = request.POST.get("tieu_de", "").strip()
            khoa_luu_tru = request.POST.get("lien_ket", "").strip()
            uploaded_file = request.FILES.get("tep_tin")
            loi = ""

            if uploaded_file:
                fs = FileSystemStorage(location=os.path.join(MEDIA_DIR, "collaboration"))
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
                if khoa_luu_tru and not la_link_hop_le(khoa_luu_tru):
                    loi = "Liên kết phải bắt đầu bằng http:// hoặc https://"

            if loi:
                messages.error(request, loi)
            elif ten_tep and khoa_luu_tru:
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


class TaiXuongTaiLieuView(ActiveSessionMixin, View):
    """Cho phép thành viên trong lớp/nhóm tải tệp vật lý về máy."""

    def get(self, request, pk):
        tai_lieu = get_object_or_404(TaiLieu, maTaiLieu=pk)
        if not kiem_tra_quyen_tai_lieu(request.current_user, tai_lieu):
            raise PermissionDenied("Bạn không có quyền tải tài liệu này.")

        if tai_lieu.loaiTep == "link":
            if la_link_hop_le(tai_lieu.khoaLuuTru):
                return redirect(tai_lieu.khoaLuuTru)
            raise Http404("Liên kết không hợp lệ.")

        file_path = duong_dan_tep(tai_lieu)
        if not os.path.exists(file_path):
            messages.error(
                request,
                f"Tệp \"{tai_lieu.tenTep}\" không còn trên máy chủ. Hãy nhờ người đăng tải lại.",
            )
            if tai_lieu.maNhom_id:
                return redirect("collaboration:room", loai_phong="NHOM_HOC_TAP", ma_doi_tuong=tai_lieu.maNhom_id)
            return redirect("collaboration:room", loai_phong="LOP_HOC_PHAN", ma_doi_tuong=tai_lieu.maLopHocPhan_id)

        return FileResponse(open(file_path, "rb"), as_attachment=True, filename=ten_tai_ve(tai_lieu))


@method_decorator(xframe_options_sameorigin, name="dispatch")
class XemTruocTaiLieuView(ActiveSessionMixin, View):
    """Trả tệp để xem trực tiếp trong trình duyệt (không ép tải về).
    Cho phép nhúng iframe cùng domain (Django mặc định chặn bằng X-Frame-Options: DENY).
    Chỉ phục vụ các đuôi tệp an toàn trong KIEU_XEM_THEO_EXT, không bao giờ phục vụ html/svg."""

    def get(self, request, pk):
        tai_lieu = get_object_or_404(TaiLieu, maTaiLieu=pk)
        if not kiem_tra_quyen_tai_lieu(request.current_user, tai_lieu):
            raise PermissionDenied("Bạn không có quyền xem tài liệu này.")

        ext = (tai_lieu.loaiTep or "").lower()
        if ext not in KIEU_XEM_THEO_EXT:
            raise Http404("Định dạng này không hỗ trợ xem trước.")

        file_path = duong_dan_tep(tai_lieu)
        if not os.path.exists(file_path):
            raise Http404("Tệp tin không còn tồn tại trên máy chủ.")

        content_type = mimetypes.guess_type(file_path)[0] or "application/octet-stream"
        if content_type == "text/plain":
            content_type += "; charset=utf-8"
        return FileResponse(open(file_path, "rb"), content_type=content_type)


class XoaThaoLuanView(ActiveSessionMixin, View):
    def post(self, request, pk):
        tin_nhan = get_object_or_404(TinNhan, maTinNhan=pk)
        user = request.current_user
        nhom = tin_nhan.maNhom
        la_kenh_lop = bool(nhom) and nhom.tenNhom == KENH_CHUNG
        gv_cua_lop = (
            la_kenh_lop
            and user.vaiTro == "giang_vien"
            and kiem_tra_quyen_phong(user, "LOP_HOC_PHAN", nhom.maLopHocPhan_id)[2]
        )
        if tin_nhan.nguoiGui == user or gv_cua_lop:
            tin_nhan.delete()
            messages.success(request, "Đã thu hồi tin nhắn.")
            if nhom and nhom.tenNhom == KENH_CHUNG:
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
        user = request.current_user
        gv_cua_lop = (
            not tai_lieu.maNhom_id
            and user.vaiTro == "giang_vien"
            and kiem_tra_quyen_phong(user, "LOP_HOC_PHAN", tai_lieu.maLopHocPhan_id)[2]
        )
        if tai_lieu.nguoiTaiLen == user or gv_cua_lop:
            loai = "NHOM_HOC_TAP" if tai_lieu.maNhom_id else "LOP_HOC_PHAN"
            ma_dt = tai_lieu.maNhom_id or tai_lieu.maLopHocPhan_id
            if tai_lieu.loaiTep != "link":
                file_path = duong_dan_tep(tai_lieu)
                if os.path.exists(file_path):
                    os.remove(file_path)
            tai_lieu.delete()
            messages.success(request, "Đã xóa tài liệu.")
            return redirect("collaboration:room", loai_phong=loai, ma_doi_tuong=ma_dt)
        messages.error(request, "Bạn không có quyền xóa tài liệu này.")
        return redirect("collaboration:index")