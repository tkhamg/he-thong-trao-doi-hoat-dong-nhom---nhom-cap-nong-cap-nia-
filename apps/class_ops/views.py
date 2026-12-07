import hashlib
import secrets
from datetime import timedelta
from django.views import View
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.core.paginator import Paginator
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from django.conf import settings
from core.mixins import ActiveSessionMixin, RoleRequiredMixin
from core.models import TaiKhoan, PhienDangNhap, LopHocPhan, ThamGiaLop
from . import services


def dev_switch_role_view(request, role):
    """
    Hàm hỗ trợ test cục bộ (chỉ chạy khi DEBUG=True):
    Tạo phiên đăng nhập thật trong bảng PhienDangNhap cho vai trò được chọn.
    """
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
    lop = LopHocPhan.objects.first()
    if lop:
        return redirect('class_ops:thong_bao_lop', ma_lop_hoc_phan=lop.maLopHocPhan)
    return redirect('/')


# --- VIEW QUẢN TRỊ TÀI KHOẢN (MOD-08-01 & MOD-08-02) ---

class QuanLyTaiKhoanView(RoleRequiredMixin, View):
    allowed_roles = ['quan_tri_vien']

    def get(self, request):
        tu_khoa = request.GET.get('q', '')
        vai_tro = request.GET.get('vai_tro', '')
        trang_thai = request.GET.get('trang_thai', '')

        ds_tai_khoan = services.lay_danh_sach_tai_khoan(tu_khoa, vai_tro, trang_thai)
        paginator = Paginator(ds_tai_khoan, 6)
        page_obj = paginator.get_page(request.GET.get('page', 1))

        return render(request, 'class_ops/quan_ly_tai_khoan.html', {
            'current_user': request.current_user,
            'page_obj': page_obj,
            'total_count': len(ds_tai_khoan),
            'tu_khoa': tu_khoa,
            'vai_tro': vai_tro,
            'trang_thai': trang_thai,
        })


class ToggleKhoaTaiKhoanView(RoleRequiredMixin, View):
    allowed_roles = ['quan_tri_vien']

    def post(self, request, ma_tai_khoan):
        try:
            target = services.khoa_hoac_mo_khoa_tai_khoan(request.current_user, ma_tai_khoan)
            trang_thai_moi = "đã khóa" if target.biKhoa else "đã mở khóa"
            messages.success(request, f"Tài khoản {target.hoTen} {trang_thai_moi} thành công.")
        except Exception as e:
            messages.error(request, str(e))
        return redirect('class_ops:quan_ly_tai_khoan')


# --- VIEW THÔNG BÁO LỚP HỌC PHẦN (MOD-06-01 & MOD-06-02) ---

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
        if user.vaiTro == 'giang_vien':
            return LopHocPhan.objects.filter(maGiangVien_id=user.maTaiKhoan)
        lop_ids = ThamGiaLop.objects.filter(
            maSinhVien_id=user.maTaiKhoan, trangThai='da_duyet'
        ).values_list('maLopHocPhan_id', flat=True)
        return LopHocPhan.objects.filter(maLopHocPhan__in=lop_ids)

    def get(self, request, ma_lop_hoc_phan):
        lop = get_object_or_404(LopHocPhan, maLopHocPhan=ma_lop_hoc_phan)
        co_quyen_dang = self._kiem_tra_quyen_lop(request.current_user, lop)
        ds_thong_bao = services.lay_danh_sach_thong_bao(lop)
        return render(request, 'class_ops/thong_bao_lop.html', {
            'current_user': request.current_user,
            'lop': lop,
            'co_quyen_dang': co_quyen_dang,
            'ds_thong_bao': ds_thong_bao,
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