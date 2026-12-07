from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.core.exceptions import PermissionDenied, ValidationError
from core.models import (
    TaiKhoan, HoSoSinhVien, HoSoGiangVien,
    PhienDangNhap, LopHocPhan, ThongBao
)


# --- 1. CỤM QUẢN TRỊ TÀI KHOẢN (MOD-08-01 & MOD-08-02) ---

def lay_danh_sach_tai_khoan(tu_khoa='', vai_tro='', trang_thai=''):
    """MOD-08-01: Tra cứu tài khoản kèm mã định danh (SV/GV) và tên khoa"""
    qs = TaiKhoan.objects.select_related(
        'hososinhvien__maLopSinhVien__maNganh__maKhoa',
        'hosogiangvien__maKhoa'
    ).order_by('maTaiKhoan')

    if tu_khoa:
        kw = tu_khoa.strip()
        qs = qs.filter(
            Q(hoTen__icontains=kw) |
            Q(email__icontains=kw) |
            Q(hososinhvien__maSinhVien__icontains=kw) |
            Q(hosogiangvien__maGiangVien__icontains=kw)
        )

    if vai_tro in ('sinh_vien', 'giang_vien', 'quan_tri_vien'):
        qs = qs.filter(vaiTro=vai_tro)

    if trang_thai == 'hoat_dong':
        qs = qs.filter(biKhoa=False)
    elif trang_thai == 'bi_khoa':
        qs = qs.filter(biKhoa=True)

    ket_qua = []
    for tk in qs:
        ma_dinh_danh = f"QT{tk.maTaiKhoan:03d}"
        ten_khoa = "—"

        if tk.vaiTro == 'sinh_vien' and hasattr(tk, 'hososinhvien'):
            sv = tk.hososinhvien
            ma_dinh_danh = sv.maSinhVien
            if sv.maLopSinhVien and sv.maLopSinhVien.maNganh and sv.maLopSinhVien.maNganh.maKhoa:
                ten_khoa = sv.maLopSinhVien.maNganh.maKhoa.tenKhoa

        elif tk.vaiTro == 'giang_vien' and hasattr(tk, 'hosogiangvien'):
            gv = tk.hosogiangvien
            ma_dinh_danh = gv.maGiangVien
            if gv.maKhoa:
                ten_khoa = gv.maKhoa.tenKhoa

        ket_qua.append({
            'maTaiKhoan': tk.maTaiKhoan,
            'ma_dinh_danh': ma_dinh_danh,
            'hoTen': tk.hoTen,
            'email': tk.email,
            'vaiTro': tk.vaiTro,
            'ten_khoa': ten_khoa,
            'biKhoa': tk.biKhoa,
        })
    return ket_qua


def khoa_hoac_mo_khoa_tai_khoan(admin_user: TaiKhoan, target_ma_tai_khoan: int):
    """MOD-08-02 & MOD-08-03: Khóa/Mở khóa tài khoản & thu hồi toàn bộ phiên đang mở"""
    if admin_user.vaiTro != 'quan_tri_vien':
        raise PermissionDenied("Chỉ quản trị viên mới có quyền thao tác.")

    with transaction.atomic():
        target = TaiKhoan.objects.select_for_update().get(maTaiKhoan=target_ma_tai_khoan)

        if target.vaiTro == 'quan_tri_vien':
            raise ValidationError("Không được phép khóa tài khoản quản trị viên.")

        target.biKhoa = not target.biKhoa
        target.save(update_fields=['biKhoa'])

        # Khi khóa tài khoản -> thu hồi ngay tất cả phiên chưa thu hồi
        if target.biKhoa:
            PhienDangNhap.objects.filter(
                maTaiKhoan=target,
                thuHoiLuc__isnull=True
            ).update(thuHoiLuc=timezone.now())

        return target


# --- 2. CỤM THÔNG BÁO LỚP HỌC PHẦN (MOD-06-01 & MOD-06-02) ---

def lay_danh_sach_thong_bao(lop: LopHocPhan):
    """MOD-06-02: Lấy thông báo của lớp theo thứ tự mới nhất"""
    return (
        ThongBao.objects
        .filter(maLopHocPhan=lop)
        .select_related('nguoiDang__maTaiKhoan')
        .order_by('-ngayDang', '-maThongBao')
    )


def dang_thong_bao_lop(user: TaiKhoan, lop: LopHocPhan, tieu_de: str, noi_dung: str):
    """MOD-06-01: Giảng viên phụ trách đăng thông báo cho lớp"""
    if user.vaiTro != 'giang_vien' or lop.maGiangVien_id != user.maTaiKhoan:
        raise PermissionDenied("Chỉ giảng viên phụ trách lớp này mới được đăng thông báo.")

    tieu_de = (tieu_de or '').strip()
    noi_dung = (noi_dung or '').strip()
    if not tieu_de or not noi_dung:
        raise ValidationError("Tiêu đề và nội dung thông báo không được để trống.")

    with transaction.atomic():
        hoso_gv = HoSoGiangVien.objects.get(maTaiKhoan=user)
        return ThongBao.objects.create(
            maLopHocPhan=lop,
            nguoiDang=hoso_gv,
            tieuDe=tieu_de,
            noiDung=noi_dung
        )