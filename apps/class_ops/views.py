import hashlib
import secrets
from datetime import timedelta
from django.views import View
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.http import Http404
from django.core.paginator import Paginator
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone
from django.conf import settings
from core.mixins import ActiveSessionMixin, RoleRequiredMixin
from core.models import (
    TaiKhoan, PhienDangNhap, LopHocPhan, ThamGiaLop,
    NhomHocTap, ThanhVienNhom, LopSinhVien, Khoa
)
from . import services


def dev_switch_role_view(request, role):
    """Hàm hỗ trợ test cục bộ (DEBUG=True)"""
    if not settings.DEBUG:
        return redirect('/')

    tk = TaiKhoan.objects.filter(vaiTro=role, biKhoa=False).first()
    if not tk:
        messages.error(request, f"Trong CSDL cục bộ chưa có tài khoản mẫu thuộc vai trò '{role}'.")
        return redirect(request.META.get('HTTP_REFERER', '/'))

    raw_token = secrets.token_hex(32)
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    phien = PhienDangNhap.objects.create(
        maTaiKhoan=tk,
        maBamPhien=token_hash,
        hetHan=timezone.now() + timedelta(hours=8),
        diaChiMang=request.META.get('REMOTE_ADDR', '127.0.0.1')
    )
    request.session['ma_phien'] = phien.maPhien
    messages.success(request, f"Đã chuyển sang phiên test: {tk.hoTen} ({role})")

    if role == 'quan_tri_vien':
        return redirect('class_ops:quan_ly_tai_khoan')
    return redirect('class_ops:thong_bao_tong_quan')


# --- VIEW QUẢN TRỊ TÀI KHOẢN (MOD-08-01 -> MOD-08-06) ---

class QuanLyTaiKhoanView(RoleRequiredMixin, View):
    allowed_roles = ['quan_tri_vien']

    def get(self, request, active_tab='tai_khoan'):
        tu_khoa = request.GET.get('q', '')
        vai_tro = request.GET.get('vai_tro', '')
        trang_thai = request.GET.get('trang_thai', '')

        ds_tai_khoan = services.lay_danh_sach_tai_khoan(tu_khoa, vai_tro, trang_thai)
        paginator = Paginator(ds_tai_khoan, 8)
        page_obj = paginator.get_page(request.GET.get('page', 1))

        return render(request, 'class_ops/quan_ly_tai_khoan.html', {
            'current_user': request.current_user,
            'active_tab': active_tab,
            'page_obj': page_obj,
            'total_count': len(ds_tai_khoan),
            'tu_khoa': tu_khoa,
            'vai_tro': vai_tro,
            'trang_thai': trang_thai,
            'ds_lop_sv': LopSinhVien.objects.all().order_by('tenLop'),
            'ds_khoa': Khoa.objects.all().order_by('tenKhoa'),
            'ds_nhat_ky': services.lay_nhat_ky_tai_khoan(30),
        })


class ToggleKhoaTaiKhoanView(RoleRequiredMixin, View):
    """MOD-08-02 & MOD-08-03: Khóa/Mở khóa tài khoản & thu hồi phiên"""
    allowed_roles = ['quan_tri_vien']

    def post(self, request, ma_tai_khoan):
        ip = request.META.get('REMOTE_ADDR', '127.0.0.1')
        try:
            target = services.khoa_hoac_mo_khoa_tai_khoan(request.current_user, ma_tai_khoan, ip)
            trang_thai_moi = "đã khóa" if target.biKhoa else "đã mở khóa"
            messages.success(request, f"Tài khoản {target.hoTen} {trang_thai_moi} thành công.")
        except Exception as e:
            messages.error(request, str(e))
        return redirect('class_ops:quan_ly_tai_khoan')


class TaoTaiKhoanView(RoleRequiredMixin, View):
    """MOD-08-04: Tạo tài khoản người dùng mới"""
    allowed_roles = ['quan_tri_vien']

    def post(self, request):
        ip = request.META.get('REMOTE_ADDR', '127.0.0.1')
        try:
            tk = services.tao_tai_khoan_moi(request.current_user, request.POST, ip)
            messages.success(request, f"Đã tạo thành công tài khoản {tk.hoTen} ({tk.email}).")
        except Exception as e:
            messages.error(request, str(e))
        return redirect('class_ops:quan_ly_tai_khoan')


class CapNhatTaiKhoanView(RoleRequiredMixin, View):
    """MOD-08-05: Cập nhật thông tin hoặc đặt lại mật khẩu tài khoản"""
    allowed_roles = ['quan_tri_vien']

    def post(self, request, ma_tai_khoan):
        ip = request.META.get('REMOTE_ADDR', '127.0.0.1')
        try:
            tk = services.cap_nhat_tai_khoan(request.current_user, ma_tai_khoan, request.POST, ip)
            messages.success(request, f"Đã cập nhật thông tin tài khoản {tk.hoTen}.")
        except Exception as e:
            messages.error(request, str(e))
        return redirect('class_ops:quan_ly_tai_khoan')


# --- VIEW THÔNG BÁO & ĐƠN XIN VẮNG (MOD-06-01 -> MOD-06-06) ---

class ThongBaoLopView(ActiveSessionMixin, View):
    def _kiem_tra_quyen_lop(self, user, lop):
        la_gv_phu_trach = (
            user.vaiTro == 'giang_vien'
            and lop.maGiangVien_id == user.maTaiKhoan
        )
        la_sv_trong_lop = (
            user.vaiTro == 'sinh_vien'
            and ThamGiaLop.objects.filter(
                maLopHocPhan=lop,
                maSinhVien_id=user.maTaiKhoan,
                trangThai='da_duyet'
            ).exists()
        )
        if not (la_gv_phu_trach or la_sv_trong_lop or user.vaiTro == 'quan_tri_vien'):
            raise PermissionDenied("Bạn không thuộc lớp học phần này.")
        return la_gv_phu_trach

    def _get_ds_lop_cua_toi(self, user):
        return services.lay_ds_lop_cho_thong_bao(user)

    def get(self, request, ma_lop_hoc_phan):
        lop = get_object_or_404(LopHocPhan, maLopHocPhan=ma_lop_hoc_phan)
        co_quyen_dang = self._kiem_tra_quyen_lop(request.current_user, lop)
        ds_thong_bao = services.lay_danh_sach_thong_bao(lop)
        ds_yeu_cau_vang = services.lay_danh_sach_yeu_cau_vang(request.current_user, lop)
        if co_quyen_dang:
            ds_yeu_cau_vang = ds_yeu_cau_vang.filter(trangThai='cho_duyet')
        so_don_vang_cho_duyet = ds_yeu_cau_vang.filter(trangThai='cho_duyet').count()
        so_don_vang_hien_thi = ds_yeu_cau_vang.count()
        hien_tat_ca_don_vang = (
            request.current_user.vaiTro == 'sinh_vien'
            and request.GET.get('xem_them_don_vang') == '1'
        )
        if request.current_user.vaiTro == 'sinh_vien':
            ds_yeu_cau_vang = list(
                ds_yeu_cau_vang if hien_tat_ca_don_vang else ds_yeu_cau_vang[:3]
            )
        ds_da_duyet_qs = (
            services.lay_danh_sach_yeu_cau_vang_da_duyet(lop)
            if co_quyen_dang else None
        )
        so_don_vang_da_duyet = (
            ds_da_duyet_qs.count() if ds_da_duyet_qs is not None else 0
        )
        hien_tat_ca_da_duyet = (
            co_quyen_dang and request.GET.get('xem_them_da_duyet') == '1'
        )
        ds_yeu_cau_vang_da_duyet = (
            list(ds_da_duyet_qs if hien_tat_ca_da_duyet else ds_da_duyet_qs[:2])
            if ds_da_duyet_qs is not None else []
        )
        so_muc_vua_xem = services.danh_dau_lop_da_xem(
            request.current_user,
            ds_thong_bao,
            ds_yeu_cau_vang,
        )

        return render(request, 'class_ops/thong_bao_lop.html', {
            'current_user': request.current_user,
            'lop': lop,
            'ngay_hom_nay': timezone.localdate(),
            'co_quyen_dang': co_quyen_dang,
            'ds_thong_bao': ds_thong_bao,
            'ds_yeu_cau_vang': ds_yeu_cau_vang,
            'so_don_vang_cho_duyet': so_don_vang_cho_duyet,
            'so_don_vang_hien_thi': so_don_vang_hien_thi,
            'hien_tat_ca_don_vang': hien_tat_ca_don_vang,
            'ds_yeu_cau_vang_da_duyet': ds_yeu_cau_vang_da_duyet,
            'so_don_vang_da_duyet': so_don_vang_da_duyet,
            'hien_tat_ca_da_duyet': hien_tat_ca_da_duyet,
            **so_muc_vua_xem,
            'ds_lop_cua_toi': self._get_ds_lop_cua_toi(request.current_user),
        })

    def post(self, request, ma_lop_hoc_phan):
        lop = get_object_or_404(LopHocPhan, maLopHocPhan=ma_lop_hoc_phan)
        self._kiem_tra_quyen_lop(request.current_user, lop)
        tieu_de = request.POST.get('tieu_de')
        noi_dung = request.POST.get('noi_dung')
        try:
            services.dang_thong_bao_lop(request.current_user, lop, tieu_de, noi_dung)
            messages.success(request, "Đăng thông báo cho lớp thành công!")
        except Exception as e:
            messages.error(request, str(e))
        return redirect('class_ops:thong_bao_lop', ma_lop_hoc_phan=ma_lop_hoc_phan)


class SuaThongBaoView(ActiveSessionMixin, View):
    """MOD-06-03a: Sửa thông báo lớp học phần"""
    def post(self, request, ma_lop_hoc_phan, ma_thong_bao):
        lop = get_object_or_404(LopHocPhan, maLopHocPhan=ma_lop_hoc_phan)
        try:
            services.sua_thong_bao_lop(
                request.current_user,
                lop,
                ma_thong_bao,
                request.POST.get('tieu_de'),
                request.POST.get('noi_dung')
            )
            messages.success(request, "Đã cập nhật nội dung thông báo.")
        except Exception as e:
            messages.error(request, str(e))
        return redirect('class_ops:thong_bao_lop', ma_lop_hoc_phan=ma_lop_hoc_phan)


class XoaThongBaoView(ActiveSessionMixin, View):
    """MOD-06-03b: Xóa thông báo lớp học phần"""
    def post(self, request, ma_lop_hoc_phan, ma_thong_bao):
        lop = get_object_or_404(LopHocPhan, maLopHocPhan=ma_lop_hoc_phan)
        try:
            services.xoa_thong_bao_lop(request.current_user, lop, ma_thong_bao)
            messages.success(request, "Đã xóa thông báo khỏi lớp học phần.")
        except Exception as e:
            messages.error(request, str(e))
        return redirect('class_ops:thong_bao_lop', ma_lop_hoc_phan=ma_lop_hoc_phan)


class GuiYeuCauVangView(ActiveSessionMixin, View):
    """MOD-06-04: Sinh viên gửi đơn xin vắng mặt"""
    def post(self, request, ma_lop_hoc_phan):
        lop = get_object_or_404(LopHocPhan, maLopHocPhan=ma_lop_hoc_phan)
        try:
            services.gui_yeu_cau_vang_mat(
                request.current_user,
                lop,
                request.POST.get('ngay_vang'),
                request.POST.get('ly_do')
            )
            messages.success(request, "Đã gửi đơn xin vắng mặt tới giảng viên!")
        except ValidationError as e:
            for error in e.messages:
                messages.error(request, error)
        except Exception as e:
            messages.error(request, str(e))
        return redirect('class_ops:thong_bao_lop', ma_lop_hoc_phan=ma_lop_hoc_phan)


class DuyetYeuCauVangView(ActiveSessionMixin, View):
    """MOD-06-06: Giảng viên duyệt hoặc từ chối đơn xin vắng"""
    def post(self, request, ma_lop_hoc_phan, ma_yeu_cau):
        lop = get_object_or_404(LopHocPhan, maLopHocPhan=ma_lop_hoc_phan)
        quyet_dinh = request.POST.get('quyet_dinh')
        try:
            services.xu_ly_yeu_cau_vang_mat(request.current_user, lop, ma_yeu_cau, quyet_dinh)
            nhan = "chấp nhận" if quyet_dinh == 'chap_nhan' else "từ chối"
            messages.success(request, f"Đã {nhan} đơn xin vắng mặt.")
        except Exception as e:
            messages.error(request, str(e))
        return redirect('class_ops:thong_bao_lop', ma_lop_hoc_phan=ma_lop_hoc_phan)


# --- VIEW ĐÁNH GIÁ ĐÓNG GÓP NHÓM (MOD-07-01 -> MOD-07-03) ---

class DanhGiaDongGopView(ActiveSessionMixin, View):
    def _parse_id(self, value):
        if value in (None, ''):
            return None
        try:
            return int(value)
        except (TypeError, ValueError) as exc:
            raise Http404 from exc

    def _lay_lop_cua_toi(self, user):
        if user.vaiTro == 'giang_vien':
            return LopHocPhan.objects.filter(
                maGiangVien_id=user.maTaiKhoan
            ).order_by('kyHieuLop')
        if user.vaiTro == 'sinh_vien':
            lop_ids = ThamGiaLop.objects.filter(
                maSinhVien_id=user.maTaiKhoan,
                trangThai='da_duyet',
            ).values_list('maLopHocPhan_id', flat=True)
            return LopHocPhan.objects.filter(
                maLopHocPhan__in=lop_ids
            ).order_by('kyHieuLop')
        if user.vaiTro == 'quan_tri_vien':
            return LopHocPhan.objects.all().order_by('kyHieuLop')
        return LopHocPhan.objects.none()

    def _lay_nhom_trong_lop(self, user, lop):
        nhom_qs = NhomHocTap.objects.filter(maLopHocPhan=lop)
        if user.vaiTro == 'giang_vien':
            nhom_qs = nhom_qs.filter(maLopHocPhan__maGiangVien_id=user.maTaiKhoan)
        elif user.vaiTro == 'sinh_vien':
            nhom_ids = ThanhVienNhom.objects.filter(
                maSinhVien_id=user.maTaiKhoan
            ).values_list('maNhom_id', flat=True)
            nhom_qs = nhom_qs.filter(maNhom__in=nhom_ids)
        elif user.vaiTro != 'quan_tri_vien':
            return NhomHocTap.objects.none()
        return nhom_qs.select_related(
            'maLopHocPhan'
        ).order_by('tenNhom')

    def get(self, request, ma_nhom=None):
        user = request.current_user
        ds_lop = self._lay_lop_cua_toi(user)
        if ma_nhom:
            nhom_duoc_chon = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
            ma_lop_hoc_phan = nhom_duoc_chon.maLopHocPhan_id
        else:
            ma_lop_hoc_phan = self._parse_id(request.GET.get('ma_lop_hoc_phan'))

        lop_hien_tai = None
        if ma_lop_hoc_phan:
            lop_hien_tai = get_object_or_404(ds_lop, pk=ma_lop_hoc_phan)
        ds_nhom = (
            self._lay_nhom_trong_lop(user, lop_hien_tai)
            if lop_hien_tai else NhomHocTap.objects.none()
        )

        co_quyen_cham = False
        bang_danh_gia = []
        nhom_hien_tai = None
        ma_nhom_duoc_chon = ma_nhom or self._parse_id(request.GET.get('ma_nhom'))
        if user.vaiTro == 'sinh_vien' and lop_hien_tai:
            nhom_hien_tai = ds_nhom.first()
            if ma_nhom_duoc_chon and (
                not nhom_hien_tai or nhom_hien_tai.maNhom != ma_nhom_duoc_chon
            ):
                raise Http404
        elif ma_nhom_duoc_chon and lop_hien_tai:
            nhom_hien_tai = get_object_or_404(ds_nhom, maNhom=ma_nhom_duoc_chon)

        if nhom_hien_tai:
            lop = nhom_hien_tai.maLopHocPhan
            la_gv = (user.vaiTro == 'giang_vien' and lop.maGiangVien_id == user.maTaiKhoan)
            co_quyen_cham = la_gv
            bang_danh_gia = services.lay_bang_danh_gia_nhom(
                nhom_hien_tai,
                ma_sinh_vien_id=user.maTaiKhoan if user.vaiTro == 'sinh_vien' else None,
            )

        return render(request, 'class_ops/danh_gia_dong_gop.html', {
            'current_user': user,
            'ds_lop': ds_lop,
            'lop_hien_tai': lop_hien_tai,
            'ds_nhom': ds_nhom,
            'nhom': nhom_hien_tai,
            'co_quyen_cham': co_quyen_cham,
            'bang_danh_gia': bang_danh_gia,
        })

    def post(self, request, ma_nhom):
        nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
        ma_sv = request.POST.get('ma_sinh_vien')
        diem = request.POST.get('diem')
        nhan_xet = request.POST.get('nhan_xet')
        try:
            dg = services.luu_danh_gia_dong_gop(request.current_user, nhom, ma_sv, diem, nhan_xet)
            messages.success(request, f"Đã lưu điểm đánh giá ({dg.diem}/10) cho {dg.maSinhVien.maTaiKhoan.hoTen}.")
        except Exception as e:
            messages.error(request, str(e))
        return redirect('class_ops:danh_gia_nhom', ma_nhom=ma_nhom)


class ThongBaoTuDongRedirectView(RoleRequiredMixin, View):
    allowed_roles = ["giang_vien", "sinh_vien", "quan_tri_vien"]

    def get(self, request):
        user = request.current_user
        return render(request, 'class_ops/chon_lop_hoc_phan.html', {
            'current_user': user,
            'ds_lop': services.lay_ds_lop_cho_thong_bao(user),
        })