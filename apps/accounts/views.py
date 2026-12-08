import secrets
import hashlib
from datetime import timedelta
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.contrib.auth.password_validation import validate_password
from django.shortcuts import render, redirect
from django.urls import reverse
from django.db import transaction, IntegrityError
from django.utils import timezone
from django.contrib import messages
from django.contrib.auth.hashers import make_password, check_password
from django.views.decorators.http import require_http_methods, require_POST
from core.models import (
    TaiKhoan, HoSoSinhVien, HoSoGiangVien,
    PhienDangNhap, NhatKyTaiKhoan,
    LopSinhVien, NganhHoc, Khoa, BoMon
)

EMAIL_DOMAIN_NOI_BO = '@ued.udn.vn'


def _la_email_ued(email):
    """Kiểm tra email có kết thúc bằng @ued.udn.vn và có phần tên phía trước."""
    return email.endswith(EMAIL_DOMAIN_NOI_BO) and len(email) > len(EMAIL_DOMAIN_NOI_BO)


def _lay_ip(request):
    return request.META.get('REMOTE_ADDR') or None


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
    request.current_user = phien.maTaiKhoan
    return phien


# ==============================================================================
# 1. MOD-01-01 & MOD-01-02: ĐĂNG KÝ TÀI KHOẢN SINH VIÊN / GIẢNG VIÊN
# ==============================================================================
@require_http_methods(['GET', 'POST'])
def dang_ky(request):
    if _lay_phien_hop_le(request):
        return redirect('landing')

    active_tab = request.GET.get('role', 'sinh_vien')
    if active_tab not in ['sinh_vien', 'giang_vien']:
        active_tab = 'sinh_vien'

    def render_register():
        return render(request, 'accounts/register.html', {'active_tab': active_tab})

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
            return render_register()

        if not (
            len(ma_dinh_danh) == 10
            and ma_dinh_danh.isascii()
            and ma_dinh_danh.isdigit()
        ):
            ten_ma = "Mã sinh viên" if vai_tro == 'sinh_vien' else "Mã giảng viên"
            messages.error(request, f"{ten_ma} phải gồm đúng 10 chữ số (0-9).")
            return render_register()

        if len(ma_dinh_danh) > 30 or len(ho_ten) > 150 or len(email) > 254 or len(mat_khau) > 256:
            messages.error(request, "Thông tin nhập vượt quá độ dài cho phép.")
            return render_register()

        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, "Email không hợp lệ.")
            return render_register()

        if not _la_email_ued(email):
            messages.error(request, "Hệ thống nội bộ chỉ chấp nhận email trường cấp có đuôi @ued.udn.vn.")
            return render_register()

        # Ràng buộc email sinh viên phải khớp với mã sinh viên (vd: 1122334455@ued.udn.vn)
        if vai_tro == 'sinh_vien' and email != f"{ma_dinh_danh}{EMAIL_DOMAIN_NOI_BO}":
            messages.error(
                request,
                f"Email sinh viên phải trùng khớp với mã sinh viên ({ma_dinh_danh}{EMAIL_DOMAIN_NOI_BO})."
            )
            return render_register()

        if mat_khau != xac_nhan:
            messages.error(request, "Mật khẩu xác nhận không khớp.")
            return render_register()

        loi_mat_khau = []
        if len(mat_khau) < 8:
            loi_mat_khau.append("Mật khẩu phải có ít nhất 8 ký tự.")
        if not any(char.isalpha() for char in mat_khau):
            loi_mat_khau.append("Mật khẩu phải có ít nhất một chữ cái.")
        if not any(char.isdigit() for char in mat_khau):
            loi_mat_khau.append("Mật khẩu phải có ít nhất một chữ số.")
        if loi_mat_khau:
            for loi in loi_mat_khau:
                messages.error(request, loi)
            return render_register()

        try:
            validate_password(mat_khau, TaiKhoan(hoTen=ho_ten, email=email))
        except ValidationError as error:
            for message in error.messages:
                messages.error(request, message)
            return render_register()

        if TaiKhoan.objects.filter(email__iexact=email).exists():
            messages.error(request, "Không thể tạo tài khoản với thông tin này. Vui lòng kiểm tra email và mã định danh.")
            return render_register()

        if vai_tro == 'sinh_vien' and HoSoSinhVien.objects.filter(maSinhVien=ma_dinh_danh).exists():
            messages.error(request, "Không thể tạo tài khoản với thông tin này. Vui lòng kiểm tra email và mã định danh.")
            return render_register()

        if vai_tro == 'giang_vien' and HoSoGiangVien.objects.filter(maGiangVien=ma_dinh_danh).exists():
            messages.error(request, "Không thể tạo tài khoản với thông tin này. Vui lòng kiểm tra email và mã định danh.")
            return render_register()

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
            messages.error(request, "Không thể tạo tài khoản với thông tin này. Vui lòng kiểm tra email và mã định danh.")

    return render_register()


# ==============================================================================
# 2. MOD-01-03: ĐĂNG NHẬP HỆ THỐNG
# ==============================================================================
@require_http_methods(['GET', 'POST'])
def dang_nhap(request):
    phien_hien_tai = _lay_phien_hop_le(request)
    if phien_hien_tai:
        return redirect('landing')

    if request.method == 'POST':
        email = request.POST.get('email', '').strip().lower()
        mat_khau = request.POST.get('mat_khau', '')
        ip_addr = _lay_ip(request)

        if ip_addr and NhatKyTaiKhoan.objects.filter(
            diaChiMang=ip_addr,
            hanhDong='dang_nhap',
            thanhCong=False,
            thoiDiem__gte=timezone.now() - timedelta(minutes=15)
        ).count() >= 10:
            messages.error(request, "Có quá nhiều lần đăng nhập không thành công. Vui lòng thử lại sau.")
            return render(request, 'accounts/login.html', {'email_da_nhap': email})

        tk = TaiKhoan.objects.filter(email__iexact=email).first() if len(email) <= 254 else None

        if not tk or len(mat_khau) > 256 or not check_password(mat_khau, tk.matKhauBam):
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
            messages.error(request, "Email hoặc mật khẩu không đúng.")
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
        request.session.cycle_key()
        request.session.set_expiry(12 * 60 * 60)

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
@require_POST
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


def trang_chu(request):
    phien = _lay_phien_hop_le(request)
    tai_khoan = phien.maTaiKhoan if phien else None
    if tai_khoan and tai_khoan.vaiTro == 'giang_vien':
        profile_url = reverse('accounts:profile_gv')
    elif tai_khoan and tai_khoan.vaiTro == 'sinh_vien':
        profile_url = reverse('accounts:profile_sv')
    elif tai_khoan:
        profile_url = reverse('class_ops:quan_ly_tai_khoan')
    else:
        profile_url = None
    return render(request, 'landing.html', {
        'current_user': tai_khoan,
        'profile_url': profile_url,
    })


def _id_post(request, field_name):
    value = request.POST.get(field_name, '').strip()
    if not value.isdecimal() or len(value) > 19:
        return None
    value = int(value)
    return value if 0 < value <= 9223372036854775807 else None


def _validate_profile_identity(request, account, ma_sinh_vien=None):
    ho_ten = request.POST.get('ho_ten', '').strip()
    email = request.POST.get('email', '').strip().lower()

    if not ho_ten or not email:
        messages.error(request, "Vui lòng nhập họ tên và email.")
        return None
    if len(ho_ten) > 150 or len(email) > 254:
        messages.error(request, "Họ tên hoặc email vượt quá độ dài cho phép.")
        return None
    try:
        validate_email(email)
    except ValidationError:
        messages.error(request, "Email không hợp lệ.")
        return None
    if not _la_email_ued(email):
        messages.error(request, "Hệ thống nội bộ chỉ chấp nhận email trường cấp có đuôi @ued.udn.vn.")
        return None
    if ma_sinh_vien and email != f"{ma_sinh_vien}{EMAIL_DOMAIN_NOI_BO}":
        messages.error(
            request,
            f"Email sinh viên phải trùng khớp với mã sinh viên ({ma_sinh_vien}{EMAIL_DOMAIN_NOI_BO})."
        )
        return None
    if TaiKhoan.objects.filter(email__iexact=email).exclude(pk=account.pk).exists():
        messages.error(request, "Email này đã được tài khoản khác sử dụng.")
        return None
    return ho_ten, email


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
    if not hoso:
        messages.error(request, "Không tìm thấy hồ sơ sinh viên của tài khoản này.")
        return redirect('landing')

    if request.method == 'POST':
        form_data = {
            'ho_ten': request.POST.get('ho_ten', ''),
            'email': request.POST.get('email', ''),
            'ma_khoa': _id_post(request, 'ma_khoa'),
            'ma_nganh': _id_post(request, 'ma_nganh'),
            'ma_lop_sinh_vien': _id_post(request, 'ma_lop_sinh_vien'),
        }
    else:
        current_class = hoso.maLopSinhVien
        form_data = {
            'ho_ten': tk.hoTen,
            'email': tk.email,
            'ma_khoa': current_class.maNganh.maKhoa_id if current_class else None,
            'ma_nganh': current_class.maNganh_id if current_class else None,
            'ma_lop_sinh_vien': current_class.maLopSinhVien if current_class else None,
        }

    if request.method == 'POST':
        identity = _validate_profile_identity(request, tk, ma_sinh_vien=hoso.maSinhVien)
        khoa_id = form_data['ma_khoa']
        nganh_id = form_data['ma_nganh']
        lop_id = form_data['ma_lop_sinh_vien']

        if identity and not all([khoa_id, nganh_id, lop_id]):
            messages.error(request, "Vui lòng chọn đầy đủ Khoa, Ngành và Lớp.")
        elif identity:
            nganh_obj = NganhHoc.objects.filter(maNganh=nganh_id, maKhoa_id=khoa_id).first()
            lop_obj = LopSinhVien.objects.filter(
                maLopSinhVien=lop_id, maNganh_id=nganh_id
            ).first() if nganh_obj else None
            if not nganh_obj or not lop_obj:
                messages.error(request, "Ngành hoặc Lớp không thuộc Khoa đã chọn.")
            else:
                try:
                    with transaction.atomic():
                        tk.hoTen, tk.email = identity
                        tk.save(update_fields=['hoTen', 'email'])
                        hoso.maLopSinhVien = lop_obj
                        hoso.save(update_fields=['maLopSinhVien'])
                except IntegrityError:
                    messages.error(request, "Email này đã được tài khoản khác sử dụng.")
                else:
                    messages.success(request, "Đã cập nhật hồ sơ sinh viên thành công!")
                    return redirect('accounts:profile_sv')

    ds_khoa = Khoa.objects.order_by('tenKhoa')
    ds_nganh = NganhHoc.objects.select_related('maKhoa').order_by('tenNganh')
    ds_lop = LopSinhVien.objects.select_related('maNganh__maKhoa').order_by('tenLop')
    return render(request, 'accounts/profile_sv.html', {
        'tai_khoan': tk,
        'hoso': hoso,
        'ds_khoa': ds_khoa,
        'ds_nganh': ds_nganh,
        'ds_lop': ds_lop,
        'form_data': form_data,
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
    if not hoso:
        messages.error(request, "Không tìm thấy hồ sơ giảng viên của tài khoản này.")
        return redirect('landing')

    if request.method == 'POST':
        bomon_raw = request.POST.get('ma_bomon', '').strip()
        form_data = {
            'ho_ten': request.POST.get('ho_ten', ''),
            'email': request.POST.get('email', ''),
            'ma_khoa': _id_post(request, 'ma_khoa'),
            'ma_bomon': _id_post(request, 'ma_bomon'),
        }
    else:
        selected_faculty = (
            hoso.maBoMon.maKhoa_id if hoso.maBoMon_id else hoso.maKhoa_id
        )
        form_data = {
            'ho_ten': tk.hoTen,
            'email': tk.email,
            'ma_khoa': selected_faculty,
            'ma_bomon': hoso.maBoMon_id,
        }

    if request.method == 'POST':
        identity = _validate_profile_identity(request, tk)
        khoa_id = form_data['ma_khoa']
        bomon_id = form_data['ma_bomon']

        if identity and bomon_raw and not bomon_id:
            messages.error(request, "Bộ môn được chọn không hợp lệ.")
        elif identity and not khoa_id:
            messages.error(request, "Vui lòng chọn Khoa công tác.")
        elif identity:
            khoa_obj = Khoa.objects.filter(maKhoa=khoa_id).first()
            bomon_obj = BoMon.objects.filter(
                maBoMon=bomon_id, maKhoa_id=khoa_id
            ).first() if bomon_id else None
            if not khoa_obj or (bomon_id and not bomon_obj):
                messages.error(request, "Bộ môn phải trực thuộc Khoa đã chọn.")
            else:
                try:
                    with transaction.atomic():
                        tk.hoTen, tk.email = identity
                        tk.save(update_fields=['hoTen', 'email'])
                        hoso.maKhoa = khoa_obj
                        hoso.maBoMon = bomon_obj
                        hoso.save(update_fields=['maKhoa', 'maBoMon'])
                except IntegrityError:
                    messages.error(request, "Email này đã được tài khoản khác sử dụng.")
                else:
                    messages.success(request, "Đã cập nhật hồ sơ giảng viên thành công!")
                    return redirect('accounts:profile_gv')

    ds_khoa = Khoa.objects.order_by('tenKhoa')
    ds_bomon = BoMon.objects.select_related('maKhoa').order_by('tenBoMon')
    return render(request, 'accounts/profile_gv.html', {
        'tai_khoan': tk,
        'hoso': hoso,
        'ds_khoa': ds_khoa,
        'ds_bomon': ds_bomon,
        'form_data': form_data,
    })