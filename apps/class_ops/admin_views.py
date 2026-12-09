from functools import wraps
import platform

import django
from django.contrib import messages
from django.conf import settings
from django.db import connection
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.models import (
    DanhGiaDongGop,
    HoSoGiangVien,
    HoSoSinhVien,
    HocKy,
    LopHocPhan,
    NhatKyTaiKhoan,
    NhiemVu,
    NhomHocTap,
    PhienDangNhap,
    TaiKhoan,
    TaiLieu,
    ThamGiaLop,
    ThanhVienNhom,
    ThongBao,
    YeuCauVangMat,
)


def _get_current_admin(request):
    # 1. Lấy từ request nếu middleware đã gắn sẵn
    for attr in ('current_user', 'user_account', 'tai_khoan'):
        u = getattr(request, attr, None)
        if isinstance(u, TaiKhoan) and u.vaiTro == 'quan_tri_vien':
            return u

    # 2. Lấy theo session của hệ thống
    ma_tk = request.session.get('ma_tai_khoan') or request.session.get('maTaiKhoan') or request.session.get('user_id')
    if ma_tk:
        u = TaiKhoan.objects.filter(maTaiKhoan=ma_tk).first()
        if u and u.vaiTro == 'quan_tri_vien':
            return u

    # 3. Lấy theo ma_phien trong bảng PhienDangNhap
    ma_phien = request.session.get('ma_phien')
    if ma_phien:
        phien = (
            PhienDangNhap.objects.select_related('maTaiKhoan')
            .filter(maPhien=ma_phien, thuHoiLuc__isnull=True)
            .first()
        )
        if phien and phien.maTaiKhoan.vaiTro == 'quan_tri_vien':
            return phien.maTaiKhoan

    return None


def admin_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        admin_user = _get_current_admin(request)
        if not admin_user:
            messages.error(request, 'Bạn cần đăng nhập bằng tài khoản Quản trị viên để truy cập trang này.')
            return redirect('/accounts/login/')
        request.current_user = admin_user
        return view_func(request, *args, **kwargs)
    return _wrapped


@admin_required
def thong_ke_tong_quan(request):
    tong_tai_khoan = TaiKhoan.objects.count()
    so_sinh_vien = TaiKhoan.objects.filter(vaiTro='sinh_vien').count()
    so_giang_vien = TaiKhoan.objects.filter(vaiTro='giang_vien').count()
    so_quan_tri = TaiKhoan.objects.filter(vaiTro='quan_tri_vien').count()
    tai_khoan_bi_khoa = TaiKhoan.objects.filter(biKhoa=True).count()

    tong_lop = LopHocPhan.objects.count()
    lop_dang_mo = LopHocPhan.objects.filter(dongLop=False).count()
    tong_nhom = NhomHocTap.objects.count()
    nhom_hoat_dong = NhomHocTap.objects.filter(luuTru=False).count()

    tong_nhiem_vu = NhiemVu.objects.count()
    nhiem_vu_hoan_thanh = NhiemVu.objects.filter(tienDo=100).count()
    ty_le_hoan_thanh = round((nhiem_vu_hoan_thanh / tong_nhiem_vu * 100), 1) if tong_nhiem_vu else 0

    tong_tai_lieu = TaiLieu.objects.count()
    tong_thong_bao = ThongBao.objects.count()
    don_vang_cho_duyet = YeuCauVangMat.objects.filter(trangThai='cho_duyet').count()
    tong_danh_gia = DanhGiaDongGop.objects.count()

    nhat_ky_gan_day = NhatKyTaiKhoan.objects.select_related('nguoiThucHien', 'maTaiKhoan').order_by('-thoiDiem')[:8]
    top_lop = (
        LopHocPhan.objects.select_related('maHocKy', 'maGiangVien__maTaiKhoan')
        .annotate(
            so_sv=Count('thamgialop', filter=Q(thamgialop__trangThai='da_duyet'), distinct=True),
            so_nhom=Count('nhomhoctap', distinct=True),
        )
        .order_by('-so_sv', '-maLopHocPhan')[:5]
    )

    return render(request, 'class_ops/admin_thong_ke.html', {
        'tong_tai_khoan': tong_tai_khoan,
        'so_sinh_vien': so_sinh_vien,
        'so_giang_vien': so_giang_vien,
        'so_quan_tri': so_quan_tri,
        'tai_khoan_bi_khoa': tai_khoan_bi_khoa,
        'tong_lop': tong_lop,
        'lop_dang_mo': lop_dang_mo,
        'tong_nhom': tong_nhom,
        'nhom_hoat_dong': nhom_hoat_dong,
        'tong_nhiem_vu': tong_nhiem_vu,
        'nhiem_vu_hoan_thanh': nhiem_vu_hoan_thanh,
        'ty_le_hoan_thanh': ty_le_hoan_thanh,
        'tong_tai_lieu': tong_tai_lieu,
        'tong_thong_bao': tong_thong_bao,
        'don_vang_cho_duyet': don_vang_cho_duyet,
        'tong_danh_gia': tong_danh_gia,
        'nhat_ky_gan_day': nhat_ky_gan_day,
        'top_lop': top_lop,
    })


@admin_required
def thong_tin_he_thong(request):
    database_engine = {
        'postgresql': 'PostgreSQL',
        'sqlite': 'SQLite',
        'mysql': 'MySQL',
        'oracle': 'Oracle',
    }.get(connection.vendor, connection.vendor)

    return render(request, 'class_ops/admin_thong_tin_he_thong.html', {
        'current_user': request.current_user,
        'app_version': settings.APP_VERSION,
        'app_environment': settings.APP_ENVIRONMENT,
        'django_version': django.get_version(),
        'python_version': platform.python_version(),
        'database_engine': database_engine,
        'timezone': settings.TIME_ZONE,
        'debug_enabled': settings.DEBUG,
        'security_settings': [
            ('Chuyển hướng HTTPS', settings.SECURE_SSL_REDIRECT),
            ('Cookie phiên chỉ gửi qua HTTPS', settings.SESSION_COOKIE_SECURE),
            ('Cookie CSRF chỉ gửi qua HTTPS', settings.CSRF_COOKIE_SECURE),
            ('Cookie phiên HttpOnly', settings.SESSION_COOKIE_HTTPONLY),
            ('HSTS', settings.SECURE_HSTS_SECONDS > 0),
        ],
        'system_stats': {
            'accounts': TaiKhoan.objects.count(),
            'courses': LopHocPhan.objects.count(),
            'groups': NhomHocTap.objects.count(),
            'open_courses': LopHocPhan.objects.filter(dongLop=False).count(),
        },
        'checked_at': timezone.localtime(),
    })


@admin_required
def phan_quyen_vai_tro(request):
    if request.method == 'POST':
        ma_tk = request.POST.get('ma_tai_khoan')
        vai_tro_moi = request.POST.get('vai_tro')
        tk = get_object_or_404(TaiKhoan, maTaiKhoan=ma_tk)

        if tk.maTaiKhoan == request.current_user.maTaiKhoan and vai_tro_moi != 'quan_tri_vien':
            messages.warning(request, 'Không thể tự hạ quyền của chính tài khoản Quản trị viên đang đăng nhập.')
            return redirect('/quan-tri/vai-tro/')

        if vai_tro_moi in ('sinh_vien', 'giang_vien', 'quan_tri_vien') and tk.vaiTro != vai_tro_moi:
            vai_tro_cu = tk.vaiTro
            tk.vaiTro = vai_tro_moi
            tk.save(update_fields=['vaiTro'])

            # Đảm bảo có bản ghi hồ sơ tương ứng nếu chuyển sang SV hoặc GV
            if vai_tro_moi == 'sinh_vien' and not HoSoSinhVien.objects.filter(maTaiKhoan=tk).exists():
                HoSoSinhVien.objects.create(maTaiKhoan=tk, maSinhVien=f'SV{tk.maTaiKhoan:06d}')
            elif vai_tro_moi == 'giang_vien' and not HoSoGiangVien.objects.filter(maTaiKhoan=tk).exists():
                HoSoGiangVien.objects.create(maTaiKhoan=tk, maGiangVien=f'GV{tk.maTaiKhoan:06d}')

            NhatKyTaiKhoan.objects.create(
                maTaiKhoan=tk,
                nguoiThucHien=request.current_user,
                hanhDong=f'DOI_VAI_TRO:{vai_tro_cu}->{vai_tro_moi}',
                thanhCong=True,
                thoiDiem=timezone.now(),
            )
            messages.success(request, f'Đã cập nhật vai trò của {tk.hoTen} thành {tk.get_vaiTro_display()}.')
        return redirect('/quan-tri/vai-tro/')

    q = request.GET.get('q', '').strip()
    role_filter = request.GET.get('role', '').strip()
    ds_tai_khoan = TaiKhoan.objects.all().order_by('-ngayTao')
    if q:
        ds_tai_khoan = ds_tai_khoan.filter(Q(hoTen__icontains=q) | Q(email__icontains=q))
    if role_filter:
        ds_tai_khoan = ds_tai_khoan.filter(vaiTro=role_filter)

    return render(request, 'class_ops/admin_vai_tro.html', {
        'ds_tai_khoan': ds_tai_khoan,
        'q': q,
        'role_filter': role_filter,
        'dem_sv': TaiKhoan.objects.filter(vaiTro='sinh_vien').count(),
        'dem_gv': TaiKhoan.objects.filter(vaiTro='giang_vien').count(),
        'dem_admin': TaiKhoan.objects.filter(vaiTro='quan_tri_vien').count(),
    })


@admin_required
def quan_tri_lop_hoc_phan(request):
    if request.method == 'POST':
        ma_lop = request.POST.get('ma_lop')
        action = request.POST.get('action')
        lop = get_object_or_404(LopHocPhan, maLopHocPhan=ma_lop)
        if action == 'toggle_lock':
            lop.dongLop = not lop.dongLop
            lop.save(update_fields=['dongLop'])
            trang_thai = 'đóng' if lop.dongLop else 'mở lại'
            messages.success(request, f'Đã {trang_thai} lớp học phần "{lop.tenLopHocPhan}".')
        return redirect('/quan-tri/lop-hoc-phan/')

    q = request.GET.get('q', '').strip()
    hk_id = request.GET.get('hoc_ky', '').strip()
    ds_lop = (
        LopHocPhan.objects.select_related('maHocKy', 'maGiangVien__maTaiKhoan')
        .annotate(
            so_sv=Count('thamgialop', filter=Q(thamgialop__trangThai='da_duyet'), distinct=True),
            so_cho_duyet=Count('thamgialop', filter=Q(thamgialop__trangThai='cho_duyet'), distinct=True),
            so_nhom=Count('nhomhoctap', distinct=True),
        )
        .order_by('-maLopHocPhan')
    )
    if q:
        ds_lop = ds_lop.filter(
            Q(kyHieuLop__icontains=q)
            | Q(tenLopHocPhan__icontains=q)
            | Q(maGiangVien__maTaiKhoan__hoTen__icontains=q)
        )
    if hk_id.isdigit():
        ds_lop = ds_lop.filter(maHocKy_id=int(hk_id))

    return render(request, 'class_ops/admin_lop_hoc_phan.html', {
        'ds_lop': ds_lop,
        'ds_hoc_ky': HocKy.objects.all().order_by('-ngayBatDau'),
        'q': q,
        'hk_id': hk_id,
    })


@admin_required
def quan_tri_nhom_hoc_tap(request):
    if request.method == 'POST':
        ma_nhom = request.POST.get('ma_nhom')
        action = request.POST.get('action')
        nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
        if action == 'toggle_archive':
            nhom.luuTru = not nhom.luuTru
            nhom.save(update_fields=['luuTru'])
            trang_thai = 'lưu trữ' if nhom.luuTru else 'khôi phục hoạt động'
            messages.success(request, f'Đã {trang_thai} nhóm "{nhom.tenNhom}".')
        return redirect('/quan-tri/nhom/')

    q = request.GET.get('q', '').strip()
    trang_thai = request.GET.get('trang_thai', '').strip()
    ds_nhom = (
        NhomHocTap.objects.select_related('maLopHocPhan', 'maLopHocPhan__maGiangVien__maTaiKhoan')
        .annotate(
            so_tv=Count('thanhviennhom', distinct=True),
            so_nv=Count('nhiemvu', distinct=True),
        )
        .order_by('-maNhom')
    )
    if q:
        ds_nhom = ds_nhom.filter(
            Q(tenNhom__icontains=q)
            | Q(maLopHocPhan__tenLopHocPhan__icontains=q)
            | Q(maLopHocPhan__kyHieuLop__icontains=q)
        )
    if trang_thai == 'active':
        ds_nhom = ds_nhom.filter(luuTru=False)
    elif trang_thai == 'archived':
        ds_nhom = ds_nhom.filter(luuTru=True)

    return render(request, 'class_ops/admin_nhom_hoc_tap.html', {
        'ds_nhom': ds_nhom,
        'q': q,
        'trang_thai': trang_thai,
    })