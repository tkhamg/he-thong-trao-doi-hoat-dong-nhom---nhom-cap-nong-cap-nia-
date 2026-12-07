import secrets
import hashlib
from datetime import timedelta
from django.shortcuts import render, redirect
from django.db import transaction, IntegrityError
from django.utils import timezone
from django.contrib import messages
from django.contrib.auth.hashers import make_password, check_password
from core.models import (
    TaiKhoan, HoSoSinhVien, HoSoGiangVien,
    PhienDangNhap, NhatKyTaiKhoan,
    LopSinhVien, Khoa, BoMon
)


def _lay_ip(request):
    x_forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    return x_forwarded.split(',')[0].strip() if x_forwarded else request.META.get('REMOTE_ADDR')


def _lay_phien_hop_le(request):
    """Kiểm tra phiên đăng nhập hiện tại còn hạn và chưa bị thu hồi."""
    ma_phien = request.session.get('ma_phien')
    if not ma_phien:
        return None
    phien = PhienDangNhap.objects.select_related('maTaiKhoan').filter(
        maPhien=ma_phien,
        thuHoiLuc__isnull=True,
        hetHan__gt=timezone.now()
    ).first()
    if not phien or phien.maTaiKhoan.biKhoa:
        request.session.flush()
        return None
    return phien


# ==============================================================================
# 1. MOD-01-01 & MOD-01-02: ĐĂNG KÝ TÀI KHOẢN SINH VIÊN / GIẢNG VIÊN
# ==============================================================================
def dang_ky(request):
    if _lay_phien_hop_le(request):
        return redirect('/')

    active_tab = request.GET.get('role', 'sinh_vien')

    if request.method == 'POST':
        vai_tro = request.POST.get('vai_tro')
        active_tab = vai_tro if vai_tro in ['sinh_vien', 'giang_vien'] else 'sinh_vien'

        ma_dinh_danh = request.POST.get('ma_dinh_danh', '').strip()
        ho_ten = request.POST.get('ho_ten', '').strip()
        email = request.POST.get('email', '').strip().lower()
        mat_khau = request.POST.get('mat_khau', '')
        xac_nhan = request.POST.get('xac_nhan_mat_khau', '')
        ip_addr = _lay_ip(request)

        if vai_tro not in ['sinh_vien', 'giang_vien']:
            messages.error(request, "Vai trò không hợp lệ.")
            return render(request, 'accounts/register.html', {'active_tab': active_tab})

        if not all([ma_dinh_danh, ho_ten, email, mat_khau]):
            messages.error(request, "Vui lòng điền đầy đủ tất cả các trường bắt buộc.")
            return render(request, 'accounts/register.html', {'active_tab': active_tab})

        if mat_khau != xac_nhan:
            messages.error(request, "Mật khẩu xác nhận không khớp.")
            return render(request, 'accounts/register.html', {'active_tab': active_tab})

        if len(mat_khau) < 8:
            messages.error(request, "Mật khẩu phải từ 8 ký tự trở lên.")
            return render(request, 'accounts/register.html', {'active_tab': active_tab})

        if TaiKhoan.objects.filter(email=email).exists():
            messages.error(request, "Email này đã tồn tại trên hệ thống.")
            return render(request, 'accounts/register.html', {'active_tab': active_tab})

        if vai_tro == 'sinh_vien' and HoSoSinhVien.objects.filter(maSinhVien=ma_dinh_danh).exists():
            messages.error(request, "Mã sinh viên này đã được đăng ký.")
            return render(request, 'accounts/register.html', {'active_tab': active_tab})

        if vai_tro == 'giang_vien' and HoSoGiangVien.objects.filter(maGiangVien=ma_dinh_danh).exists():
            messages.error(request, "Mã giảng viên này đã được đăng ký.")
            return render(request, 'accounts/register.html', {'active_tab': active_tab})

        mat_khau_bam = make_password(mat_khau, hasher='argon2')

        try:
            with transaction.atomic():
                tk = TaiKhoan.objects.create(
                    hoTen=ho_ten,
                    email=email,
                    matKhauBam=mat_khau_bam,
                    vaiTro=vai_tro,
                    biKhoa=False
                )
                if vai_tro == 'sinh_vien':
                    HoSoSinhVien.objects.create(
                        maTaiKhoan=tk, vaiTro='sinh_vien', maSinhVien=ma_dinh_danh
                    )
                else:
                    HoSoGiangVien.objects.create(
                        maTaiKhoan=tk, vaiTro='giang_vien', maGiangVien=ma_dinh_danh
                    )

                NhatKyTaiKhoan.objects.create(
                    maTaiKhoan=tk, nguoiThucHien=tk,
                    hanhDong='dang_ky', thanhCong=True, diaChiMang=ip_addr
                )

            messages.success(request, "Đăng ký thành công! Mời bạn đăng nhập.")
            return redirect('accounts:login')
        except IntegrityError:
            messages.error(request, "Lỗi dữ liệu khi tạo tài khoản, vui lòng thử lại.")

    return render(request, 'accounts/register.html', {'active_tab': active_tab})


# ==============================================================================
# 2. MOD-01-03: ĐĂNG NHẬP HỆ THỐNG
# ==============================================================================
def dang_nhap(request):
    phien_hien_tai = _lay_phien_hop_le(request)
    if phien_hien_tai:
        return redirect('/')

    if request.method == 'POST':
        email = request.POST.get('email', '').strip().lower()
        mat_khau = request.POST.get('mat_khau', '')
        ip_addr = _lay_ip(request)

        tk = TaiKhoan.objects.filter(email=email).first()

        if not tk or not check_password(mat_khau, tk.matKhauBam):
            NhatKyTaiKhoan.objects.create(
                maTaiKhoan=tk, nguoiThucHien=tk,
                hanhDong='dang_nhap', thanhCong=False, diaChiMang=ip_addr
            )
            messages.error(request, "Email hoặc mật khẩu không đúng.")
            return render(request, 'accounts/login.html', {'email_da_nhap': email})

        if tk.biKhoa:
            NhatKyTaiKhoan.objects.create(
                maTaiKhoan=tk, nguoiThucHien=tk,
                hanhDong='dang_nhap', thanhCong=False, diaChiMang=ip_addr
            )
            messages.error(request, "Tài khoản đang bị khóa. Liên hệ Quản trị viên để mở khóa.")
            return render(request, 'accounts/login.html', {'email_da_nhap': email})

        raw_token = secrets.token_urlsafe(32)
        ma_bam_phien = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()
        now = timezone.now()

        with transaction.atomic():
            phien = PhienDangNhap.objects.create(
                maTaiKhoan=tk,
                maBamPhien=ma_bam_phien,
                ngayTao=now,
                hetHan=now + timedelta(hours=12),
                diaChiMang=ip_addr
            )
            NhatKyTaiKhoan.objects.create(
                maTaiKhoan=tk, nguoiThucHien=tk,
                hanhDong='dang_nhap', thanhCong=True, diaChiMang=ip_addr
            )

        request.session['ma_phien'] = phien.maPhien
        request.session['user_name'] = tk.hoTen
        request.session['user_role'] = tk.vaiTro

        messages.success(request, f"Đăng nhập thành công. Xin chào {tk.hoTen}!")
        if tk.vaiTro == 'sinh_vien':
            return redirect('accounts:profile_sv')
        elif tk.vaiTro == 'giang_vien':
            return redirect('accounts:profile_gv')
        return redirect('/')

    return render(request, 'accounts/login.html')


# ==============================================================================
# 3. MOD-01-04: ĐĂNG XUẤT HỆ THỐNG
# ==============================================================================
def dang_xuat(request):
    ma_phien = request.session.get('ma_phien')
    ip_addr = _lay_ip(request)

    if ma_phien:
        phien = PhienDangNhap.objects.select_related('maTaiKhoan').filter(
            maPhien=ma_phien, thuHoiLuc__isnull=True
        ).first()
        if phien:
            with transaction.atomic():
                phien.thuHoiLuc = timezone.now()
                phien.save(update_fields=['thuHoiLuc'])
                NhatKyTaiKhoan.objects.create(
                    maTaiKhoan=phien.maTaiKhoan, nguoiThucHien=phien.maTaiKhoan,
                    hanhDong='dang_xuat', thanhCong=True, diaChiMang=ip_addr
                )

    request.session.flush()
    messages.info(request, "Bạn đã đăng xuất an toàn.")
    return redirect('accounts:login')


# ==============================================================================
# 4. MOD-01-05 & MOD-01-06: XEM & CẬP NHẬT HỒ SƠ SINH VIÊN
# ==============================================================================
def ho_so_sinh_vien(request):
    phien = _lay_phien_hop_le(request)
    if not phien:
        messages.warning(request, "Vui lòng đăng nhập để xem hồ sơ.")
        return redirect('accounts:login')

    tk = phien.maTaiKhoan
    if tk.vaiTro != 'sinh_vien':
        messages.error(request, "Trang này chỉ dành cho Sinh viên.")
        return redirect('/')

    hoso = HoSoSinhVien.objects.select_related(
        'maLopSinhVien__maNganh__maKhoa'
    ).filter(maTaiKhoan=tk).first()

    if request.method == 'POST':
        ma_lop_id = request.POST.get('ma_lop_sinh_vien')
        if not ma_lop_id:
            messages.error(request, "Vui lòng chọn lớp sinh hoạt từ danh sách.")
        else:
            lop_obj = LopSinhVien.objects.filter(maLopSinhVien=ma_lop_id).first()
            if not lop_obj:
                messages.error(request, "Lớp sinh hoạt không tồn tại.")
            else:
                with transaction.atomic():
                    hoso.maLopSinhVien = lop_obj
                    hoso.save(update_fields=['maLopSinhVien'])
                messages.success(request, "Đã cập nhật thông tin lớp sinh hoạt thành công!")
                return redirect('accounts:profile_sv')

    ds_lop = LopSinhVien.objects.select_related('maNganh__maKhoa').order_by('tenLop')
    return render(request, 'accounts/profile_sv.html', {
        'tai_khoan': tk,
        'hoso': hoso,
        'ds_lop': ds_lop,
    })


# ==============================================================================
# 5. MOD-01-07 & MOD-01-08: XEM & CẬP NHẬT HỒ SƠ GIẢNG VIÊN
# ==============================================================================
def ho_so_giang_vien(request):
    phien = _lay_phien_hop_le(request)
    if not phien:
        messages.warning(request, "Vui lòng đăng nhập để xem hồ sơ.")
        return redirect('accounts:login')

    tk = phien.maTaiKhoan
    if tk.vaiTro != 'giang_vien':
        messages.error(request, "Trang này chỉ dành cho Giảng viên.")
        return redirect('/')

    hoso = HoSoGiangVien.objects.select_related('maKhoa', 'maBoMon').filter(maTaiKhoan=tk).first()

    if request.method == 'POST':
        ma_khoa_id = request.POST.get('ma_khoa') or None
        ma_bomon_id = request.POST.get('ma_bomon') or None

        khoa_obj = Khoa.objects.filter(maKhoa=ma_khoa_id).first() if ma_khoa_id else None
        bomon_obj = BoMon.objects.filter(maBoMon=ma_bomon_id).first() if ma_bomon_id else None

        if bomon_obj and khoa_obj and bomon_obj.maKhoa_id != khoa_obj.maKhoa:
            messages.error(request, "Bộ môn được chọn không trực thuộc Khoa này. Vui lòng chọn lại.")
        elif bomon_obj and not khoa_obj:
            khoa_obj = bomon_obj.maKhoa
            with transaction.atomic():
                hoso.maKhoa = khoa_obj
                hoso.maBoMon = bomon_obj
                hoso.save(update_fields=['maKhoa', 'maBoMon'])
            messages.success(request, "Cập nhật hồ sơ giảng viên thành công!")
            return redirect('accounts:profile_gv')
        else:
            with transaction.atomic():
                hoso.maKhoa = khoa_obj
                hoso.maBoMon = bomon_obj
                hoso.save(update_fields=['maKhoa', 'maBoMon'])
            messages.success(request, "Cập nhật hồ sơ giảng viên thành công!")
            return redirect('accounts:profile_gv')

    ds_khoa = Khoa.objects.order_by('tenKhoa')
    ds_bomon = BoMon.objects.select_related('maKhoa').order_by('tenBoMon')
    return render(request, 'accounts/profile_gv.html', {
        'tai_khoan': tk,
        'hoso': hoso,
        'ds_khoa': ds_khoa,
        'ds_bomon': ds_bomon,
    })