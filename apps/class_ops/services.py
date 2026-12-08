from decimal import Decimal, InvalidOperation
from datetime import date
from django.db import transaction
from django.db.models import Count, F, IntegerField, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.contrib.auth.hashers import make_password
from django.core.exceptions import PermissionDenied, ValidationError
from core.models import (
    TaiKhoan, HoSoSinhVien, HoSoGiangVien, LopSinhVien, Khoa,
    PhienDangNhap, NhatKyTaiKhoan,
    LopHocPhan, ThamGiaLop,
    ThongBao, ThongBaoDaDoc, YeuCauVangMat, YeuCauVangMatDaXem,
    NhomHocTap, ThanhVienNhom, PhanCongNhiemVu, LichSuNhiemVu, DanhGiaDongGop
)


# --- HÀM GHI NHẬT KÝ HOẠT ĐỘNG TÀI KHOẢN ---

def ghi_nhat_ky_tai_khoan(admin_user: TaiKhoan, target_user: TaiKhoan, hanh_dong: str, thanh_cong: bool = True, ip_addr: str = '127.0.0.1'):
    NhatKyTaiKhoan.objects.create(
        maTaiKhoan=target_user,
        nguoiThucHien=admin_user,
        hanhDong=hanh_dong,
        thanhCong=thanh_cong,
        diaChiMang=ip_addr
    )


# --- 1. CỤM QUẢN TRỊ TÀI KHOẢN (MOD-08-01 -> MOD-08-06) ---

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
        ma_lop_sv_id = None
        ma_khoa_id = None

        if tk.vaiTro == 'sinh_vien' and hasattr(tk, 'hososinhvien'):
            sv = tk.hososinhvien
            ma_dinh_danh = sv.maSinhVien
            ma_lop_sv_id = sv.maLopSinhVien_id
            if sv.maLopSinhVien and sv.maLopSinhVien.maNganh and sv.maLopSinhVien.maNganh.maKhoa:
                ten_khoa = sv.maLopSinhVien.maNganh.maKhoa.tenKhoa

        elif tk.vaiTro == 'giang_vien' and hasattr(tk, 'hosogiangvien'):
            gv = tk.hosogiangvien
            ma_dinh_danh = gv.maGiangVien
            ma_khoa_id = gv.maKhoa_id
            if gv.maKhoa:
                ten_khoa = gv.maKhoa.tenKhoa

        ket_qua.append({
            'maTaiKhoan': tk.maTaiKhoan,
            'ma_dinh_danh': ma_dinh_danh,
            'hoTen': tk.hoTen,
            'email': tk.email,
            'vaiTro': tk.vaiTro,
            'ten_khoa': ten_khoa,
            'ma_lop_sv_id': ma_lop_sv_id,
            'ma_khoa_id': ma_khoa_id,
            'biKhoa': tk.biKhoa,
            'ngayTao': tk.ngayTao,
        })
    return ket_qua


def khoa_hoac_mo_khoa_tai_khoan(admin_user: TaiKhoan, target_ma_tai_khoan: int, ip_addr: str = '127.0.0.1'):
    """MOD-08-02 & MOD-08-03: Khóa/Mở khóa tài khoản & thu hồi toàn bộ phiên đang mở"""
    if admin_user.vaiTro != 'quan_tri_vien':
        raise PermissionDenied("Chỉ quản trị viên mới có quyền thao tác.")

    with transaction.atomic():
        target = TaiKhoan.objects.select_for_update().get(maTaiKhoan=target_ma_tai_khoan)

        if target.vaiTro == 'quan_tri_vien':
            raise ValidationError("Không được phép khóa tài khoản quản trị viên.")

        target.biKhoa = not target.biKhoa
        target.save(update_fields=['biKhoa'])

        if target.biKhoa:
            PhienDangNhap.objects.filter(
                maTaiKhoan=target,
                thuHoiLuc__isnull=True
            ).update(thuHoiLuc=timezone.now())
            hanh_dong = f"Khóa tài khoản ({target.email})"
        else:
            hanh_dong = f"Mở khóa tài khoản ({target.email})"

        ghi_nhat_ky_tai_khoan(admin_user, target, hanh_dong, True, ip_addr)
        return target


def tao_tai_khoan_moi(admin_user: TaiKhoan, du_lieu: dict, ip_addr: str = '127.0.0.1'):
    """MOD-08-04: Quản trị viên tạo tài khoản mới kèm hồ sơ SV/GV"""
    if admin_user.vaiTro != 'quan_tri_vien':
        raise PermissionDenied("Chỉ quản trị viên mới có quyền tạo tài khoản.")

    ho_ten = (du_lieu.get('ho_ten') or '').strip()
    email = (du_lieu.get('email') or '').strip().lower()
    mat_khau = (du_lieu.get('mat_khau') or '').strip()
    vai_tro = (du_lieu.get('vai_tro') or '').strip()
    ma_dinh_danh = (du_lieu.get('ma_dinh_danh') or '').strip()

    if not ho_ten or not email or not mat_khau:
        raise ValidationError("Họ tên, email và mật khẩu khởi tạo không được để trống.")
    if len(mat_khau) < 6:
        raise ValidationError("Mật khẩu khởi tạo phải có ít nhất 6 ký tự.")
    if vai_tro not in ('sinh_vien', 'giang_vien', 'quan_tri_vien'):
        raise ValidationError("Vai trò tài khoản không hợp lệ.")
    if TaiKhoan.objects.filter(email=email).exists():
        raise ValidationError(f"Email '{email}' đã tồn tại trong hệ thống.")

    if vai_tro in ('sinh_vien', 'giang_vien') and not ma_dinh_danh:
        raise ValidationError("Vui lòng nhập Mã sinh viên hoặc Mã giảng viên.")

    with transaction.atomic():
        if vai_tro == 'sinh_vien' and HoSoSinhVien.objects.filter(maSinhVien=ma_dinh_danh).exists():
            raise ValidationError(f"Mã sinh viên '{ma_dinh_danh}' đã tồn tại.")
        if vai_tro == 'giang_vien' and HoSoGiangVien.objects.filter(maGiangVien=ma_dinh_danh).exists():
            raise ValidationError(f"Mã giảng viên '{ma_dinh_danh}' đã tồn tại.")

        tk = TaiKhoan.objects.create(
            hoTen=ho_ten,
            email=email,
            matKhauBam=make_password(mat_khau),
            vaiTro=vai_tro,
            biKhoa=False
        )

        if vai_tro == 'sinh_vien':
            ma_lop = du_lieu.get('ma_lop_sv') or None
            HoSoSinhVien.objects.create(
                maTaiKhoan=tk,
                vaiTro='sinh_vien',
                maSinhVien=ma_dinh_danh,
                maLopSinhVien_id=ma_lop if ma_lop else None
            )
        elif vai_tro == 'giang_vien':
            ma_khoa = du_lieu.get('ma_khoa') or None
            HoSoGiangVien.objects.create(
                maTaiKhoan=tk,
                vaiTro='giang_vien',
                maGiangVien=ma_dinh_danh,
                maKhoa_id=ma_khoa if ma_khoa else None
            )

        ghi_nhat_ky_tai_khoan(admin_user, tk, f"Tạo tài khoản mới ({vai_tro}: {email})", True, ip_addr)
        return tk


def cap_nhat_tai_khoan(admin_user: TaiKhoan, target_ma_tai_khoan: int, du_lieu: dict, ip_addr: str = '127.0.0.1'):
    """MOD-08-05: Cập nhật thông tin tài khoản hoặc đặt lại mật khẩu mới"""
    if admin_user.vaiTro != 'quan_tri_vien':
        raise PermissionDenied("Chỉ quản trị viên mới có quyền cập nhật tài khoản.")

    ho_ten = (du_lieu.get('ho_ten') or '').strip()
    email = (du_lieu.get('email') or '').strip().lower()
    mat_khau_moi = (du_lieu.get('mat_khau_moi') or '').strip()
    ma_dinh_danh = (du_lieu.get('ma_dinh_danh') or '').strip()

    if not ho_ten or not email:
        raise ValidationError("Họ tên và email không được để trống.")
    if mat_khau_moi and len(mat_khau_moi) < 6:
        raise ValidationError("Mật khẩu mới phải có ít nhất 6 ký tự.")

    with transaction.atomic():
        target = TaiKhoan.objects.select_for_update().get(maTaiKhoan=target_ma_tai_khoan)

        if TaiKhoan.objects.filter(email=email).exclude(maTaiKhoan=target.maTaiKhoan).exists():
            raise ValidationError(f"Email '{email}' đã được sử dụng bởi tài khoản khác.")

        target.hoTen = ho_ten
        target.email = email
        update_fields = ['hoTen', 'email']

        if mat_khau_moi:
            target.matKhauBam = make_password(mat_khau_moi)
            update_fields.append('matKhauBam')
            PhienDangNhap.objects.filter(maTaiKhoan=target, thuHoiLuc__isnull=True).update(thuHoiLuc=timezone.now())

        target.save(update_fields=update_fields)

        if target.vaiTro == 'sinh_vien' and hasattr(target, 'hososinhvien'):
            sv = target.hososinhvien
            if ma_dinh_danh:
                if HoSoSinhVien.objects.filter(maSinhVien=ma_dinh_danh).exclude(maTaiKhoan=target).exists():
                    raise ValidationError(f"Mã sinh viên '{ma_dinh_danh}' đã tồn tại.")
                sv.maSinhVien = ma_dinh_danh
            ma_lop = du_lieu.get('ma_lop_sv')
            sv.maLopSinhVien_id = ma_lop if ma_lop else None
            sv.save(update_fields=['maSinhVien', 'maLopSinhVien'])

        elif target.vaiTro == 'giang_vien' and hasattr(target, 'hosogiangvien'):
            gv = target.hosogiangvien
            if ma_dinh_danh:
                if HoSoGiangVien.objects.filter(maGiangVien=ma_dinh_danh).exclude(maTaiKhoan=target).exists():
                    raise ValidationError(f"Mã giảng viên '{ma_dinh_danh}' đã tồn tại.")
                gv.maGiangVien = ma_dinh_danh
            ma_khoa = du_lieu.get('ma_khoa')
            gv.maKhoa_id = ma_khoa if ma_khoa else None
            gv.save(update_fields=['maGiangVien', 'maKhoa'])

        mo_ta = f"Cập nhật thông tin tài khoản ({target.email})"
        if mat_khau_moi:
            mo_ta += " & đặt lại mật khẩu"
        ghi_nhat_ky_tai_khoan(admin_user, target, mo_ta, True, ip_addr)
        return target


def lay_nhat_ky_tai_khoan(limit: int = 30):
    """MOD-08-06: Lấy danh sách nhật ký hoạt động tài khoản mới nhất"""
    return (
        NhatKyTaiKhoan.objects
        .select_related('maTaiKhoan', 'nguoiThucHien')
        .order_by('-thoiDiem', '-maNhatKy')[:limit]
    )


# --- 2. CỤM THÔNG BÁO & ĐƠN XIN VẮNG (MOD-06-01 -> MOD-06-06) ---

def lay_ds_lop_cho_thong_bao(user):
    """Lấy các lớp được xem cùng số mục và số mục chưa xem theo tài khoản."""
    if user.vaiTro == 'giang_vien':
        ds_lop = LopHocPhan.objects.filter(maGiangVien_id=user.maTaiKhoan)
        don_vang_filter = Q(yeucauvangmat__trangThai='cho_duyet')
        don_vang_cho_duyet_filter = don_vang_filter
    elif user.vaiTro == 'sinh_vien':
        lop_ids = ThamGiaLop.objects.filter(
            maSinhVien_id=user.maTaiKhoan,
            trangThai='da_duyet',
        ).values_list('maLopHocPhan_id', flat=True)
        ds_lop = LopHocPhan.objects.filter(maLopHocPhan__in=lop_ids)
        don_vang_filter = Q(yeucauvangmat__maSinhVien_id=user.maTaiKhoan)
        don_vang_cho_duyet_filter = don_vang_filter & Q(
            yeucauvangmat__trangThai='cho_duyet',
        )
    elif user.vaiTro == 'quan_tri_vien':
        ds_lop = LopHocPhan.objects.all()
        don_vang_filter = Q(yeucauvangmat__trangThai='cho_duyet')
        don_vang_cho_duyet_filter = don_vang_filter
    else:
        return LopHocPhan.objects.none()

    thong_bao_chua_doc = (
        ThongBao.objects
        .filter(maLopHocPhan_id=OuterRef('pk'))
        .exclude(
            maThongBao__in=ThongBaoDaDoc.objects.filter(
                maTaiKhoan=user,
            ).values('maThongBao_id')
        )
    )
    if user.vaiTro == 'giang_vien':
        thong_bao_chua_doc = thong_bao_chua_doc.exclude(
            nguoiDang__maTaiKhoan_id=user.maTaiKhoan,
        )
    thong_bao_chua_doc = (
        thong_bao_chua_doc
        .order_by()
        .values('maLopHocPhan_id')
        .annotate(tong=Count('pk'))
        .values('tong')[:1]
    )
    if user.vaiTro == 'sinh_vien':
        so_don_vang_chua_xem = Value(0, output_field=IntegerField())
    else:
        don_vang_chua_xem = YeuCauVangMat.objects.filter(
            maLopHocPhan_id=OuterRef('pk'),
        )
        if user.vaiTro == 'giang_vien':
            don_vang_chua_xem = don_vang_chua_xem.filter(trangThai='cho_duyet')
        don_vang_chua_xem = (
            don_vang_chua_xem
            .exclude(
                maYeuCau__in=YeuCauVangMatDaXem.objects.filter(
                    maTaiKhoan=user,
                    trangThaiDaXem=OuterRef('trangThai'),
                ).values('maYeuCau_id')
            )
            .order_by()
            .values('maLopHocPhan_id')
            .annotate(tong=Count('pk'))
            .values('tong')[:1]
        )
        so_don_vang_chua_xem = Coalesce(
            Subquery(don_vang_chua_xem, output_field=IntegerField()),
            Value(0),
        )

    return (
        ds_lop
        .select_related('maHocKy', 'maGiangVien__maTaiKhoan')
        .annotate(
            so_thong_bao=Count('thongbao', distinct=True),
            so_thong_bao_chua_doc=Coalesce(
                Subquery(thong_bao_chua_doc, output_field=IntegerField()),
                Value(0),
            ),
            so_don_vang=Count(
                'yeucauvangmat',
                filter=don_vang_filter,
                distinct=True,
            ),
            so_don_vang_cho_duyet=Count(
                'yeucauvangmat',
                filter=don_vang_cho_duyet_filter,
                distinct=True,
            ),
            so_don_vang_chua_xem=so_don_vang_chua_xem,
        )
        .order_by('-maHocKy__ngayBatDau', 'kyHieuLop')
    )


def danh_dau_lop_da_xem(user: TaiKhoan, ds_thong_bao, ds_yeu_cau_vang):
    """Ghi nhận các thông báo và đơn đang hiển thị đã được tài khoản xem."""
    thong_bao = list(ds_thong_bao)
    if user.vaiTro == 'giang_vien':
        thong_bao = []
    yeu_cau_vang = list(ds_yeu_cau_vang)
    if user.vaiTro == 'sinh_vien':
        yeu_cau_vang = []
    now = timezone.now()

    with transaction.atomic():
        thong_bao_ids = [item.maThongBao for item in thong_bao]
        da_doc_ids = set(
            ThongBaoDaDoc.objects.filter(
                maTaiKhoan=user,
                maThongBao_id__in=thong_bao_ids,
            ).values_list('maThongBao_id', flat=True)
        )
        trang_thai_da_xem = dict(
            YeuCauVangMatDaXem.objects.filter(
                maTaiKhoan=user,
                maYeuCau_id__in=[item.maYeuCau for item in yeu_cau_vang],
            ).values_list('maYeuCau_id', 'trangThaiDaXem')
        )

        ThongBaoDaDoc.objects.bulk_create(
            [
                ThongBaoDaDoc(
                    maTaiKhoan=user,
                    maThongBao_id=thong_bao_id,
                    ngayDoc=now,
                )
                for thong_bao_id in thong_bao_ids
                if thong_bao_id not in da_doc_ids
            ],
            ignore_conflicts=True,
        )
        if yeu_cau_vang:
            YeuCauVangMatDaXem.objects.bulk_create(
                [
                    YeuCauVangMatDaXem(
                        maTaiKhoan=user,
                        maYeuCau=item,
                        trangThaiDaXem=item.trangThai,
                        ngayDoc=now,
                    )
                    for item in yeu_cau_vang
                ],
                update_conflicts=True,
                unique_fields=['maTaiKhoan', 'maYeuCau'],
                update_fields=['trangThaiDaXem', 'ngayDoc'],
            )

    return {
        'so_thong_bao_vua_xem': sum(
            item.maThongBao not in da_doc_ids for item in thong_bao
        ),
        'so_don_vang_vua_xem': sum(
            trang_thai_da_xem.get(item.maYeuCau) != item.trangThai
            for item in yeu_cau_vang
        ),
    }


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


def sua_thong_bao_lop(user: TaiKhoan, lop: LopHocPhan, ma_thong_bao: int, tieu_de: str, noi_dung: str):
    """MOD-06-03a: Giảng viên phụ trách chỉnh sửa thông báo"""
    if user.vaiTro != 'giang_vien' or lop.maGiangVien_id != user.maTaiKhoan:
        raise PermissionDenied("Chỉ giảng viên phụ trách lớp này mới được sửa thông báo.")

    tieu_de = (tieu_de or '').strip()
    noi_dung = (noi_dung or '').strip()
    if not tieu_de or not noi_dung:
        raise ValidationError("Tiêu đề và nội dung không được để trống.")

    with transaction.atomic():
        tb = ThongBao.objects.select_for_update().get(maThongBao=ma_thong_bao, maLopHocPhan=lop)
        tb.tieuDe = tieu_de
        tb.noiDung = noi_dung
        tb.save(update_fields=['tieuDe', 'noiDung'])
        return tb


def xoa_thong_bao_lop(user: TaiKhoan, lop: LopHocPhan, ma_thong_bao: int):
    """MOD-06-03b: Giảng viên phụ trách xóa thông báo"""
    if user.vaiTro != 'giang_vien' or lop.maGiangVien_id != user.maTaiKhoan:
        raise PermissionDenied("Chỉ giảng viên phụ trách lớp này mới được xóa thông báo.")

    with transaction.atomic():
        tb = ThongBao.objects.get(maThongBao=ma_thong_bao, maLopHocPhan=lop)
        tb.delete()


def gui_yeu_cau_vang_mat(user: TaiKhoan, lop: LopHocPhan, ngay_vang, ly_do: str):
    """MOD-06-04: Sinh viên trong lớp nộp đơn xin vắng mặt"""
    if user.vaiTro != 'sinh_vien':
        raise PermissionDenied("Chỉ sinh viên mới có thể gửi đơn xin vắng.")

    da_tham_gia = ThamGiaLop.objects.filter(
        maLopHocPhan=lop, maSinhVien_id=user.maTaiKhoan, trangThai='da_duyet'
    ).exists()
    if not da_tham_gia:
        raise PermissionDenied("Bạn chưa được duyệt vào lớp học phần này.")

    ly_do = (ly_do or '').strip()
    if isinstance(ngay_vang, str):
        ngay_vang = parse_date(ngay_vang)
    if not isinstance(ngay_vang, date) or not ly_do:
        raise ValidationError("Vui lòng chọn ngày vắng và nhập lý do cụ thể.")
    if ngay_vang < timezone.localdate():
        raise ValidationError("Không thể gửi đơn xin vắng cho ngày trong quá khứ.")

    with transaction.atomic():
        hoso_sv = HoSoSinhVien.objects.get(maTaiKhoan=user)
        if YeuCauVangMat.objects.filter(
            maLopHocPhan=lop, maSinhVien=hoso_sv, ngayVang=ngay_vang
        ).exists():
            raise ValidationError(f"Bạn đã gửi đơn xin vắng cho ngày {ngay_vang} trong lớp này rồi.")

        return YeuCauVangMat.objects.create(
            maLopHocPhan=lop,
            maSinhVien=hoso_sv,
            ngayVang=ngay_vang,
            lyDo=ly_do,
            trangThai='cho_duyet'
        )


def lay_danh_sach_yeu_cau_vang(user: TaiKhoan, lop: LopHocPhan):
    """MOD-06-05: Lấy danh sách đơn xin vắng (GV thấy cả lớp, SV chỉ thấy đơn của mình)"""
    qs = (
        YeuCauVangMat.objects
        .filter(maLopHocPhan=lop)
        .select_related('maSinhVien__maTaiKhoan', 'nguoiDuyet__maTaiKhoan')
        .order_by('-ngayVang', '-maYeuCau')
    )
    if user.vaiTro == 'sinh_vien':
        qs = qs.filter(maSinhVien_id=user.maTaiKhoan).order_by('-maYeuCau')
    return qs


def lay_danh_sach_yeu_cau_vang_da_duyet(lop: LopHocPhan):
    """Lấy các đơn đã được chấp nhận, mới xử lý gần đây nhất trước."""
    return (
        YeuCauVangMat.objects
        .filter(maLopHocPhan=lop, trangThai='chap_nhan')
        .select_related('maSinhVien__maTaiKhoan')
        .order_by(F('ngayDuyet').desc(nulls_last=True), '-maYeuCau')
    )


def xu_ly_yeu_cau_vang_mat(user: TaiKhoan, lop: LopHocPhan, ma_yeu_cau: int, quyet_dinh: str):
    """MOD-06-06: Giảng viên duyệt (chap_nhan) hoặc từ chối (tu_choi) đơn xin vắng"""
    if user.vaiTro != 'giang_vien' or lop.maGiangVien_id != user.maTaiKhoan:
        raise PermissionDenied("Chỉ giảng viên phụ trách lớp mới có quyền duyệt đơn vắng.")

    if quyet_dinh not in ('chap_nhan', 'tu_choi'):
        raise ValidationError("Trạng thái duyệt không hợp lệ.")

    with transaction.atomic():
        yc = YeuCauVangMat.objects.select_for_update().get(maYeuCau=ma_yeu_cau, maLopHocPhan=lop)
        if yc.trangThai != 'cho_duyet':
            raise ValidationError("Đơn xin vắng này đã được xử lý trước đó.")

        hoso_gv = HoSoGiangVien.objects.get(maTaiKhoan=user)
        yc.trangThai = quyet_dinh
        yc.nguoiDuyet = hoso_gv
        yc.ngayDuyet = timezone.now()
        yc.save(update_fields=['trangThai', 'nguoiDuyet', 'ngayDuyet'])
        return yc


# --- 3. CỤM ĐÁNH GIÁ ĐÓNG GÓP NHÓM (MOD-07-01 -> MOD-07-03) ---

def _trich_xuat_bai_nop_tu_lich_su(ls: LichSuNhiemVu):
    """Trích xuất liên kết/tệp/ghi chú bài nộp từ LichSuNhiemVu.duLieuMoi."""
    dl = ls.duLieuMoi if isinstance(ls.duLieuMoi, dict) else {}
    link_minh_chung = (dl.get('linkMinhChung') or '').strip()
    file_url = (dl.get('fileUrl') or '').strip()
    url_xem = file_url or link_minh_chung
    if not url_xem:
        return None

    tieu_de_nop = (
        dl.get('tenTep')
        or dl.get('tenFile')
        or dl.get('tieuDeBaiNop')
        or ('Tệp sản phẩm đã nộp' if file_url else 'Liên kết minh chứng đã nộp')
    )
    ghi_chu = (dl.get('ghiChu') or dl.get('moTa') or dl.get('noiDung') or '').strip()
    return {
        'ma_lich_su': ls.maLichSu,
        'ma_nhiem_vu_id': ls.maNhiemVu_id,
        'tieu_de_nhiem_vu': ls.maNhiemVu.tieuDe if ls.maNhiemVu else '',
        'tieu_de_nop': str(tieu_de_nop),
        'url_xem': url_xem,
        'link_minh_chung': link_minh_chung,
        'file_url': file_url,
        'ghi_chu': str(ghi_chu),
        'nguoi_thuc_hien': ls.nguoiThucHien.hoTen if ls.nguoiThucHien else '',
        'thoi_diem': ls.thoiDiem,
    }


def lay_bang_danh_gia_nhom(nhom: NhomHocTap, ma_sinh_vien_id=None):
    """MOD-07-01 & MOD-07-03: Tổng hợp chỉ số đóng góp Kanban, bài nộp từ lịch sử nhiệm vụ và kết quả đánh giá"""
    thanh_vien_qs = ThanhVienNhom.objects.filter(maNhom=nhom)
    if ma_sinh_vien_id is not None:
        thanh_vien_qs = thanh_vien_qs.filter(maSinhVien_id=ma_sinh_vien_id)
    thanh_vien_qs = thanh_vien_qs.select_related(
        'maSinhVien__maTaiKhoan'
    ).order_by('maSinhVien__maSinhVien')

    phan_cong_query = PhanCongNhiemVu.objects.filter(maNhom=nhom)
    if ma_sinh_vien_id is not None:
        phan_cong_query = phan_cong_query.filter(maSinhVien_id=ma_sinh_vien_id)
    phan_cong_qs = list(phan_cong_query.select_related(
        'maNhiemVu__maCot', 'maNhiemVu__nguoiTao'
    ).order_by('-maNhiemVu__ngayTao', '-maNhiemVu__maNhiemVu'))

    all_task_ids = [pc.maNhiemVu_id for pc in phan_cong_qs if pc.maNhiemVu_id]
    lich_su_theo_nv = {}
    if all_task_ids:
        lich_su_qs = (
            LichSuNhiemVu.objects
            .filter(maNhiemVu_id__in=all_task_ids)
            .select_related('maNhiemVu', 'nguoiThucHien')
            .order_by('-thoiDiem', '-maLichSu')
        )
        for ls in lich_su_qs:
            bai = _trich_xuat_bai_nop_tu_lich_su(ls)
            if bai:
                lich_su_theo_nv.setdefault(ls.maNhiemVu_id, []).append(bai)

    danh_gia_query = DanhGiaDongGop.objects.filter(maNhom=nhom)
    if ma_sinh_vien_id is not None:
        danh_gia_query = danh_gia_query.filter(maSinhVien_id=ma_sinh_vien_id)
    danh_gia_map = {
        dg.maSinhVien_id: dg
        for dg in danh_gia_query.select_related('nguoiDanhGia__maTaiKhoan')
    }

    ket_qua = []
    for tv in thanh_vien_qs:
        sv = tv.maSinhVien
        phan_cong_sv = [pc for pc in phan_cong_qs if pc.maSinhVien_id == sv.maTaiKhoan_id]
        tasks_cua_sv = [pc.maNhiemVu for pc in phan_cong_sv if pc.maNhiemVu is not None]
        tong_nv = len(tasks_cua_sv)
        hoan_thanh = sum(1 for t in tasks_cua_sv if t.tienDo == 100)
        tien_do_tb = round(sum(t.tienDo for t in tasks_cua_sv) / tong_nv) if tong_nv > 0 else 0
        ty_le_ht = round((hoan_thanh / tong_nv) * 100) if tong_nv > 0 else 0

        bai_nop_cua_sv = []
        seen_ids = set()
        for nv in tasks_cua_sv:
            for bai in lich_su_theo_nv.get(nv.maNhiemVu, []):
                if bai['ma_lich_su'] not in seen_ids:
                    seen_ids.add(bai['ma_lich_su'])
                    bai_nop_cua_sv.append(bai)

        nhiem_vu_chi_tiet = [
            {
                'nhiem_vu': nv,
                'tieu_de': nv.tieuDe,
                'mo_ta': nv.moTa or '',
                'ten_cot': nv.maCot.tenCot if nv.maCot else '',
                'tien_do': nv.tienDo,
                'da_hoan_thanh': nv.tienDo == 100,
                'han_hoan_thanh': nv.hanHoanThanh,
                'ngay_tao': nv.ngayTao,
                'bai_nop_list': lich_su_theo_nv.get(nv.maNhiemVu, []),
            }
            for nv in tasks_cua_sv
        ]

        ket_qua.append({
            'sinh_vien': sv,
            'tai_khoan': sv.maTaiKhoan,
            'tong_nv': tong_nv,
            'hoan_thanh': hoan_thanh,
            'ty_le_ht': ty_le_ht,
            'tien_do_tb': tien_do_tb,
            'nhiem_vu_chi_tiet': nhiem_vu_chi_tiet,
            'bai_nop_cua_sv': bai_nop_cua_sv,
            'danh_gia': danh_gia_map.get(sv.maTaiKhoan_id),
        })
    return ket_qua


def luu_danh_gia_dong_gop(user: TaiKhoan, nhom: NhomHocTap, ma_sinh_vien_id: int, diem_str: str, nhan_xet: str):
    """MOD-07-02: Giảng viên phụ trách lớp chấm điểm (0-10) và nhận xét đóng góp cho thành viên"""
    lop = nhom.maLopHocPhan
    if user.vaiTro != 'giang_vien' or lop.maGiangVien_id != user.maTaiKhoan:
        raise PermissionDenied("Chỉ giảng viên phụ trách lớp mới có quyền đánh giá đóng góp.")

    if not ThanhVienNhom.objects.filter(maNhom=nhom, maSinhVien_id=ma_sinh_vien_id).exists():
        raise ValidationError("Sinh viên này không thuộc nhóm học tập đang đánh giá.")

    try:
        diem = Decimal((diem_str or '').strip())
    except InvalidOperation:
        raise ValidationError("Điểm đóng góp phải là số hợp lệ (từ 0 đến 10).")

    if diem < Decimal('0') or diem > Decimal('10'):
        raise ValidationError("Điểm đóng góp phải nằm trong khoảng từ 0.00 đến 10.00.")

    nhan_xet = (nhan_xet or '').strip()

    with transaction.atomic():
        hoso_gv = HoSoGiangVien.objects.get(maTaiKhoan=user)
        hoso_sv = HoSoSinhVien.objects.get(maTaiKhoan_id=ma_sinh_vien_id)
        dg, _ = DanhGiaDongGop.objects.update_or_create(
            maNhom=nhom,
            maSinhVien=hoso_sv,
            defaults={
                'nguoiDanhGia': hoso_gv,
                'diem': diem,
                'nhanXet': nhan_xet,
                'ngayDanhGia': timezone.now(),
            }
        )
        return dg