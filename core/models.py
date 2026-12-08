from django.db import models
from django.db.models import Q, F
from django.utils import timezone


# ==========================================
# NHÓM 1: DANH MỤC TỔ CHỨC ĐÀO TẠO (5 BẢNG)
# ==========================================

class Khoa(models.Model):
    maKhoa = models.BigAutoField(primary_key=True)
    tenKhoa = models.CharField(max_length=150, unique=True)

    class Meta:
        db_table = 'khoa'

    def __str__(self):
        return self.tenKhoa


class NganhHoc(models.Model):
    maNganh = models.BigAutoField(primary_key=True)
    maKhoa = models.ForeignKey(Khoa, on_delete=models.RESTRICT, db_column='maKhoa')
    tenNganh = models.CharField(max_length=150)

    class Meta:
        db_table = 'nganhhoc'
        unique_together = (('maKhoa', 'tenNganh'),)

    def __str__(self):
        return self.tenNganh


class LopSinhVien(models.Model):
    maLopSinhVien = models.BigAutoField(primary_key=True)
    tenLop = models.CharField(max_length=80, unique=True)
    maNganh = models.ForeignKey(NganhHoc, on_delete=models.RESTRICT, db_column='maNganh')

    class Meta:
        db_table = 'lopsinhvien'

    def __str__(self):
        return self.tenLop


class BoMon(models.Model):
    maBoMon = models.BigAutoField(primary_key=True)
    maKhoa = models.ForeignKey(Khoa, on_delete=models.RESTRICT, db_column='maKhoa')
    tenBoMon = models.CharField(max_length=150)

    class Meta:
        db_table = 'bomon'
        unique_together = (('maKhoa', 'tenBoMon'), ('maBoMon', 'maKhoa'))

    def __str__(self):
        return self.tenBoMon


class HocKy(models.Model):
    maHocKy = models.BigAutoField(primary_key=True)
    tenHocKy = models.CharField(max_length=80, unique=True)
    ngayBatDau = models.DateField()
    ngayKetThuc = models.DateField()

    class Meta:
        db_table = 'hocky'
        constraints = [
            models.CheckConstraint(
                condition=Q(ngayKetThuc__gte=F('ngayBatDau')),
                name='chk_hocky_ngay'
            )
        ]

    def __str__(self):
        return self.tenHocKy


# ==========================================
# NHÓM 2: TÀI KHOẢN, HỒ SƠ & PHIÊN (4 BẢNG)
# ==========================================

class TaiKhoan(models.Model):
    VAI_TRO_CHOICES = [
        ('sinh_vien', 'Sinh viên'),
        ('giang_vien', 'Giảng viên'),
        ('quan_tri_vien', 'Quản trị viên'),
    ]
    maTaiKhoan = models.BigAutoField(primary_key=True)
    hoTen = models.CharField(max_length=150)
    email = models.EmailField(max_length=254, unique=True)
    matKhauBam = models.TextField()
    vaiTro = models.CharField(max_length=20, choices=VAI_TRO_CHOICES)
    biKhoa = models.BooleanField(default=False)
    ngayTao = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'taikhoan'
        unique_together = (('maTaiKhoan', 'vaiTro'),)

    def __str__(self):
        return f"{self.hoTen} ({self.email})"


class HoSoSinhVien(models.Model):
    maTaiKhoan = models.OneToOneField(
        TaiKhoan, on_delete=models.RESTRICT, primary_key=True, db_column='maTaiKhoan'
    )
    vaiTro = models.CharField(max_length=20, default='sinh_vien')
    maSinhVien = models.CharField(max_length=30, unique=True)
    maLopSinhVien = models.ForeignKey(
        LopSinhVien, on_delete=models.RESTRICT, null=True, blank=True, db_column='maLopSinhVien'
    )

    class Meta:
        db_table = 'hososinhvien'
        constraints = [
            models.CheckConstraint(condition=Q(vaiTro='sinh_vien'), name='chk_hssv_vaitro')
        ]


class HoSoGiangVien(models.Model):
    maTaiKhoan = models.OneToOneField(
        TaiKhoan, on_delete=models.RESTRICT, primary_key=True, db_column='maTaiKhoan'
    )
    vaiTro = models.CharField(max_length=20, default='giang_vien')
    maGiangVien = models.CharField(max_length=30, unique=True)
    maKhoa = models.ForeignKey(
        Khoa, on_delete=models.RESTRICT, null=True, blank=True, db_column='maKhoa'
    )
    maBoMon = models.ForeignKey(
        BoMon, on_delete=models.RESTRICT, null=True, blank=True, db_column='maBoMon'
    )

    class Meta:
        db_table = 'hosogiangvien'
        constraints = [
            models.CheckConstraint(condition=Q(vaiTro='giang_vien'), name='chk_hsgv_vaitro')
        ]


class PhienDangNhap(models.Model):
    maPhien = models.BigAutoField(primary_key=True)
    maTaiKhoan = models.ForeignKey(TaiKhoan, on_delete=models.RESTRICT, db_column='maTaiKhoan')
    maBamPhien = models.TextField(unique=True)
    ngayTao = models.DateTimeField(default=timezone.now)
    hetHan = models.DateTimeField()
    thuHoiLuc = models.DateTimeField(null=True, blank=True)
    diaChiMang = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        db_table = 'phiendangnhap'
        constraints = [
            models.CheckConstraint(condition=Q(hetHan__gt=F('ngayTao')), name='chk_phien_hethan')
        ]


# ==========================================
# NHÓM 3: LỚP HỌC PHẦN & NHÓM HỌC TẬP (4 BẢNG)
# ==========================================

class LopHocPhan(models.Model):
    maLopHocPhan = models.BigAutoField(primary_key=True)
    kyHieuLop = models.CharField(max_length=50, unique=True)
    tenLopHocPhan = models.CharField(max_length=200)
    maHocKy = models.ForeignKey(HocKy, on_delete=models.RESTRICT, db_column='maHocKy')
    maGiangVien = models.ForeignKey(HoSoGiangVien, on_delete=models.RESTRICT, db_column='maGiangVien')
    maThamGiaBam = models.TextField(unique=True, null=True, blank=True)
    dongLop = models.BooleanField(default=False)

    class Meta:
        db_table = 'lophocphan'


class ThamGiaLop(models.Model):
    TRANG_THAI_CHOICES = [
        ('cho_duyet', 'Chờ duyệt'),
        ('da_duyet', 'Đã duyệt'),
        ('tu_choi', 'Từ chối'),
        ('da_roi', 'Đã rời'),
    ]
    maLopHocPhan = models.ForeignKey(LopHocPhan, on_delete=models.RESTRICT, db_column='maLopHocPhan')
    maSinhVien = models.ForeignKey(HoSoSinhVien, on_delete=models.RESTRICT, db_column='maSinhVien')
    trangThai = models.CharField(max_length=20, choices=TRANG_THAI_CHOICES, default='cho_duyet')
    ngayYeuCau = models.DateTimeField(default=timezone.now)
    nguoiDuyet = models.ForeignKey(
        HoSoGiangVien, on_delete=models.RESTRICT, null=True, blank=True, db_column='nguoiDuyet'
    )
    ngayDuyet = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'thamgialop'
        unique_together = (('maLopHocPhan', 'maSinhVien'), ('maLopHocPhan', 'maSinhVien', 'trangThai'))


class NhomHocTap(models.Model):
    SO_THANH_VIEN_CHOICES = tuple((size, str(size)) for size in range(2, 11))

    maNhom = models.BigAutoField(primary_key=True)
    maLopHocPhan = models.ForeignKey(LopHocPhan, on_delete=models.RESTRICT, db_column='maLopHocPhan')
    tenNhom = models.CharField(max_length=120)
    luuTru = models.BooleanField(default=False)
    soThanhVienToiDa = models.PositiveSmallIntegerField(
        choices=SO_THANH_VIEN_CHOICES,
        default=5,
    )

    class Meta:
        db_table = 'nhomhoctap'
        unique_together = (('maNhom', 'maLopHocPhan'), ('maLopHocPhan', 'tenNhom'))
        constraints = [
            models.CheckConstraint(
                condition=models.Q(soThanhVienToiDa__gte=2, soThanhVienToiDa__lte=10),
                name='chk_nhom_soluong_2_10',
            ),
        ]


class ThanhVienNhom(models.Model):
    maNhom = models.ForeignKey(NhomHocTap, on_delete=models.RESTRICT, db_column='maNhom')
    maLopHocPhan = models.ForeignKey(LopHocPhan, on_delete=models.RESTRICT, db_column='maLopHocPhan')
    maSinhVien = models.ForeignKey(HoSoSinhVien, on_delete=models.RESTRICT, db_column='maSinhVien')
    trangThaiLop = models.CharField(max_length=20, default='da_duyet')
    ngayThamGia = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'thanhviennhom'
        unique_together = (('maNhom', 'maSinhVien'),)
        constraints = [
            models.UniqueConstraint(
                fields=('maLopHocPhan', 'maSinhVien'),
                name='uniq_tvnhom_lop_sinhvien',
            ),
        ]


# ==========================================
# NHÓM 4: BẢNG KANBAN & NHIỆM VỤ (4 BẢNG)
# ==========================================

class BangCongViec(models.Model):
    maBang = models.BigAutoField(primary_key=True)
    maNhom = models.OneToOneField(NhomHocTap, on_delete=models.RESTRICT, db_column='maNhom')
    tenBang = models.CharField(max_length=120)

    class Meta:
        db_table = 'bangcongviec'
        unique_together = (('maBang', 'maNhom'),)


class CotCongViec(models.Model):
    maCot = models.BigAutoField(primary_key=True)
    maBang = models.ForeignKey(BangCongViec, on_delete=models.RESTRICT, db_column='maBang')
    tenCot = models.CharField(max_length=100)
    thuTu = models.IntegerField()

    class Meta:
        db_table = 'cotcongviec'
        unique_together = (('maCot', 'maBang'), ('maBang', 'thuTu'))
        constraints = [
            models.CheckConstraint(condition=Q(thuTu__gte=0), name='chk_cot_thutu')
        ]


class NhiemVu(models.Model):
    maNhiemVu = models.BigAutoField(primary_key=True)
    maNhom = models.ForeignKey(NhomHocTap, on_delete=models.RESTRICT, db_column='maNhom')
    maBang = models.ForeignKey(BangCongViec, on_delete=models.RESTRICT, db_column='maBang')
    maCot = models.ForeignKey(CotCongViec, on_delete=models.RESTRICT, db_column='maCot')
    tieuDe = models.CharField(max_length=200)
    moTa = models.TextField(null=True, blank=True)
    nguoiTao = models.ForeignKey(TaiKhoan, on_delete=models.RESTRICT, db_column='nguoiTao')
    ngayTao = models.DateTimeField(default=timezone.now)
    hanHoanThanh = models.DateTimeField(null=True, blank=True)
    tienDo = models.SmallIntegerField(default=0)
    phienBan = models.IntegerField(default=1)

    class Meta:
        db_table = 'nhiemvu'
        unique_together = (('maNhiemVu', 'maNhom'),)
        constraints = [
            models.CheckConstraint(condition=Q(tienDo__gte=0) & Q(tienDo__lte=100), name='chk_nv_tiendo'),
            models.CheckConstraint(condition=Q(phienBan__gt=0), name='chk_nv_phienban'),
        ]


class PhanCongNhiemVu(models.Model):
    maNhiemVu = models.ForeignKey(NhiemVu, on_delete=models.RESTRICT, db_column='maNhiemVu')
    maNhom = models.ForeignKey(NhomHocTap, on_delete=models.RESTRICT, db_column='maNhom')
    maSinhVien = models.ForeignKey(HoSoSinhVien, on_delete=models.RESTRICT, db_column='maSinhVien')
    nguoiPhanCong = models.ForeignKey(TaiKhoan, on_delete=models.RESTRICT, db_column='nguoiPhanCong')
    ngayPhanCong = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'phancongnhiemvu'
        unique_together = (('maNhiemVu', 'maSinhVien'),)


# ==========================================
# NHÓM 5: TRAO ĐỔI, TÀI LIỆU, THÔNG BÁO, VẮNG & ĐÁNH GIÁ (5 BẢNG)
# ==========================================

class TinNhan(models.Model):
    maTinNhan = models.BigAutoField(primary_key=True)
    maNhom = models.ForeignKey(NhomHocTap, on_delete=models.RESTRICT, db_column='maNhom')
    nguoiGui = models.ForeignKey(TaiKhoan, on_delete=models.RESTRICT, db_column='nguoiGui')
    noiDung = models.TextField()
    ngayGui = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'tinnhan'


class TaiLieu(models.Model):
    TRANG_THAI_QUET_CHOICES = [
        ('cho_quet', 'Chờ quét'),
        ('an_toan', 'An toàn'),
        ('nguy_hai', 'Nguy hại'),
    ]
    maTaiLieu = models.BigAutoField(primary_key=True)
    maLopHocPhan = models.ForeignKey(
        LopHocPhan, on_delete=models.RESTRICT, null=True, blank=True, db_column='maLopHocPhan'
    )
    maNhom = models.ForeignKey(
        NhomHocTap, on_delete=models.RESTRICT, null=True, blank=True, db_column='maNhom'
    )
    nguoiTaiLen = models.ForeignKey(TaiKhoan, on_delete=models.RESTRICT, db_column='nguoiTaiLen')
    tenTep = models.CharField(max_length=255)
    khoaLuuTru = models.TextField(unique=True)
    dungLuong = models.BigIntegerField()
    loaiTep = models.CharField(max_length=100)
    trangThaiQuet = models.CharField(
        max_length=20, choices=TRANG_THAI_QUET_CHOICES, default='cho_quet'
    )
    ngayTaiLen = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'tailieu'
        constraints = [
            models.CheckConstraint(
                condition=Q(dungLuong__gte=1) & Q(dungLuong__lte=52428800),
                name='chk_tailieu_dungluong'
            ),
            models.CheckConstraint(
                condition=(
                    (Q(maLopHocPhan__isnull=False) & Q(maNhom__isnull=True)) |
                    (Q(maLopHocPhan__isnull=True) & Q(maNhom__isnull=False))
                ),
                name='chk_tailieu_phamvi_duynhat'
            )
        ]


class ThongBao(models.Model):
    maThongBao = models.BigAutoField(primary_key=True)
    maLopHocPhan = models.ForeignKey(LopHocPhan, on_delete=models.RESTRICT, db_column='maLopHocPhan')
    nguoiDang = models.ForeignKey(HoSoGiangVien, on_delete=models.RESTRICT, db_column='nguoiDang')
    tieuDe = models.CharField(max_length=200)
    noiDung = models.TextField()
    ngayDang = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'thongbao'


class YeuCauVangMat(models.Model):
    TRANG_THAI_CHOICES = [
        ('cho_duyet', 'Chờ duyệt'),
        ('chap_nhan', 'Chấp nhận'),
        ('tu_choi', 'Từ chối'),
    ]
    maYeuCau = models.BigAutoField(primary_key=True)
    maLopHocPhan = models.ForeignKey(LopHocPhan, on_delete=models.RESTRICT, db_column='maLopHocPhan')
    maSinhVien = models.ForeignKey(HoSoSinhVien, on_delete=models.RESTRICT, db_column='maSinhVien')
    ngayVang = models.DateField()
    lyDo = models.TextField()
    trangThai = models.CharField(max_length=20, choices=TRANG_THAI_CHOICES, default='cho_duyet')
    nguoiDuyet = models.ForeignKey(
        HoSoGiangVien, on_delete=models.RESTRICT, null=True, blank=True, db_column='nguoiDuyet'
    )
    ngayDuyet = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'yeucauvangmat'
        unique_together = (('maLopHocPhan', 'maSinhVien', 'ngayVang'),)


class ThongBaoDaDoc(models.Model):
    maThongBaoDaDoc = models.BigAutoField(primary_key=True)
    maTaiKhoan = models.ForeignKey(
        TaiKhoan,
        on_delete=models.CASCADE,
        db_column='maTaiKhoan',
        related_name='thong_bao_da_doc',
    )
    maThongBao = models.ForeignKey(
        ThongBao,
        on_delete=models.CASCADE,
        db_column='maThongBao',
        related_name='luot_xem',
    )
    ngayDoc = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'thongbaodadoc'
        constraints = [
            models.UniqueConstraint(
                fields=('maTaiKhoan', 'maThongBao'),
                name='uq_tb_read_user_notice',
            ),
        ]


class YeuCauVangMatDaXem(models.Model):
    maYeuCauDaXem = models.BigAutoField(primary_key=True)
    maTaiKhoan = models.ForeignKey(
        TaiKhoan,
        on_delete=models.CASCADE,
        db_column='maTaiKhoan',
        related_name='don_vang_da_xem',
    )
    maYeuCau = models.ForeignKey(
        YeuCauVangMat,
        on_delete=models.CASCADE,
        db_column='maYeuCau',
        related_name='luot_xem',
    )
    trangThaiDaXem = models.CharField(max_length=20, choices=YeuCauVangMat.TRANG_THAI_CHOICES)
    ngayDoc = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'yeucauvangmatdaxem'
        constraints = [
            models.UniqueConstraint(
                fields=('maTaiKhoan', 'maYeuCau'),
                name='uq_absence_read_user_request',
            ),
        ]


class DanhGiaDongGop(models.Model):
    maDanhGia = models.BigAutoField(primary_key=True)
    maNhom = models.ForeignKey(NhomHocTap, on_delete=models.RESTRICT, db_column='maNhom')
    maSinhVien = models.ForeignKey(HoSoSinhVien, on_delete=models.RESTRICT, db_column='maSinhVien')
    nguoiDanhGia = models.ForeignKey(HoSoGiangVien, on_delete=models.RESTRICT, db_column='nguoiDanhGia')
    diem = models.DecimalField(max_digits=4, decimal_places=2)
    nhanXet = models.TextField(null=True, blank=True)
    ngayDanhGia = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'danhgiadonggop'
        unique_together = (('maNhom', 'maSinhVien'),)
        constraints = [
            models.CheckConstraint(condition=Q(diem__gte=0) & Q(diem__lte=10), name='chk_dg_diem')
        ]


# ==========================================
# NHÓM 6: NHẬT KÝ & PHIÊN BẢN CSDL (3 BẢNG)
# ==========================================

class NhatKyTaiKhoan(models.Model):
    maNhatKy = models.BigAutoField(primary_key=True)
    maTaiKhoan = models.ForeignKey(
        TaiKhoan, on_delete=models.RESTRICT, null=True, blank=True,
        related_name='nhat_ky_doi_tuong', db_column='maTaiKhoan'
    )
    nguoiThucHien = models.ForeignKey(
        TaiKhoan, on_delete=models.RESTRICT, null=True, blank=True,
        related_name='nhat_ky_thuc_hien', db_column='nguoiThucHien'
    )
    hanhDong = models.CharField(max_length=80)
    thanhCong = models.BooleanField()
    thoiDiem = models.DateTimeField(default=timezone.now)
    diaChiMang = models.GenericIPAddressField(null=True, blank=True)
    maLienKet = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        db_table = 'nhatkytaikhoan'


class LichSuNhiemVu(models.Model):
    maLichSu = models.BigAutoField(primary_key=True)
    maNhiemVu = models.ForeignKey(NhiemVu, on_delete=models.RESTRICT, db_column='maNhiemVu')
    nguoiThucHien = models.ForeignKey(
        TaiKhoan, on_delete=models.RESTRICT, null=True, blank=True, db_column='nguoiThucHien'
    )
    thoiDiem = models.DateTimeField(default=timezone.now)
    duLieuCu = models.JSONField(null=True, blank=True)
    duLieuMoi = models.JSONField()

    class Meta:
        db_table = 'lichsunhiemvu'


class PhienBanCoSoDuLieu(models.Model):
    soPhienBan = models.IntegerField(primary_key=True)
    ngayApDung = models.DateTimeField(default=timezone.now)
    moTa = models.TextField()

    class Meta:
        db_table = 'phienbancosodulieu'