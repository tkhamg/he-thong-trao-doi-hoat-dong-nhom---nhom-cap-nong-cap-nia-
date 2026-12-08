import uuid
from datetime import date, timedelta
from pathlib import Path
import tempfile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from core.models import (
    TaiKhoan, HoSoGiangVien, HoSoSinhVien, PhienDangNhap,
    HocKy, LopHocPhan, ThamGiaLop,
    NhomHocTap, ThanhVienNhom, BangCongViec, CotCongViec, NhiemVu,
    PhanCongNhiemVu, LichSuNhiemVu, TinNhan, TaiLieu, DanhGiaDongGop,
)
from apps.groups.views import SO_THANH_VIEN_MAC_DINH


class GroupsBusinessRulesTestCase(TestCase):
    def setUp(self):
        self.tk_gv = TaiKhoan.objects.create(
            email='gv_test@ued.udn.vn', matKhauBam='123', hoTen='TS. Đặng Hùng Vĩ', vaiTro='giang_vien'
        )
        self.gv = HoSoGiangVien.objects.create(maTaiKhoan=self.tk_gv, maGiangVien='GV001')

        self.tk_gv_khac = TaiKhoan.objects.create(
            email='gv_khac@ued.udn.vn', matKhauBam='123', hoTen='Giảng Viên Lớp Khác', vaiTro='giang_vien'
        )
        self.gv_khac = HoSoGiangVien.objects.create(maTaiKhoan=self.tk_gv_khac, maGiangVien='GV002')

        self.tk_sv_duyet = TaiKhoan.objects.create(
            email='sv_duyet@ued.udn.vn', matKhauBam='123', hoTen='Hoàng Thị Như Quỳnh', vaiTro='sinh_vien'
        )
        self.sv_duyet = HoSoSinhVien.objects.create(maTaiKhoan=self.tk_sv_duyet, maSinhVien='24SPT001')

        self.tk_sv_cho = TaiKhoan.objects.create(
            email='sv_cho@ued.udn.vn', matKhauBam='123', hoTen='Sinh Viên Chờ Duyệt', vaiTro='sinh_vien'
        )
        self.sv_cho = HoSoSinhVien.objects.create(maTaiKhoan=self.tk_sv_cho, maSinhVien='24SPT002')

        self.hk = HocKy.objects.create(
            tenHocKy='HK1 2026-2027',
            ngayBatDau=date(2026, 9, 1),
            ngayKetThuc=date(2027, 1, 15)
        )
        self.lop = LopHocPhan.objects.create(
            kyHieuLop='24SPT_WEB01',
            tenLopHocPhan='Thiết kế và Lập trình Web Python',
            maHocKy=self.hk,
            maGiangVien=self.gv,
            maThamGiaBam='WEB01'
        )
        ThamGiaLop.objects.create(maLopHocPhan=self.lop, maSinhVien=self.sv_duyet, trangThai='da_duyet')
        ThamGiaLop.objects.create(maLopHocPhan=self.lop, maSinhVien=self.sv_cho, trangThai='cho_duyet')

    def _login_session(self, tk):
        """Tạo bản ghi PhienDangNhap hợp lệ khớp 100% với ActiveSessionMixin"""
        now = timezone.now()
        phien = PhienDangNhap.objects.create(
            maTaiKhoan=tk,
            maBamPhien=uuid.uuid4().hex,
            ngayTao=now,
            hetHan=now + timedelta(hours=2)
        )
        session = self.client.session
        session['ma_phien'] = phien.maPhien
        session.save()

    def test_01_tao_nhom_tu_dong_tao_kanban(self):
        """MOD-03-01: Tạo nhóm phải tự động khởi tạo BangCongViec + 3 CotCongViec"""
        self._login_session(self.tk_gv)
        self.client.post(reverse('groups:tao_nhom', args=[self.lop.pk]), {'ten_nhom': 'Nhóm 01'})

        nhom = NhomHocTap.objects.get(tenNhom='Nhóm 01')
        self.assertEqual(nhom.soThanhVienToiDa, SO_THANH_VIEN_MAC_DINH)
        bang = BangCongViec.objects.get(maNhom=nhom)
        cot_names = list(CotCongViec.objects.filter(maBang=bang).order_by('thuTu').values_list('tenCot', flat=True))
        self.assertEqual(cot_names, ['Cần làm', 'Đang làm', 'Hoàn thành'])

    def test_02_rang_buoc_khoa_ngoai_ghep_da_duyet(self):
        """MOD-03-03 & MOD-03-04: Chỉ SV có trangThai='da_duyet' mới được vào nhóm"""
        nhom = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm Test', luuTru=False)

        self._login_session(self.tk_sv_cho)
        self.client.post(reverse('groups:tham_gia_nhom', args=[nhom.pk]))
        self.assertFalse(ThanhVienNhom.objects.filter(maNhom=nhom, maSinhVien=self.sv_cho).exists())

        self._login_session(self.tk_gv)
        self.client.post(reverse('groups:quan_ly_thanh_vien', args=[nhom.pk]), {'ma_sv': self.sv_cho.pk})
        self.assertFalse(ThanhVienNhom.objects.filter(maNhom=nhom, maSinhVien=self.sv_cho).exists())

        self._login_session(self.tk_sv_duyet)
        self.client.post(reverse('groups:tham_gia_nhom', args=[nhom.pk]))
        self.assertTrue(ThanhVienNhom.objects.filter(maNhom=nhom, maSinhVien=self.sv_duyet).exists())

    def test_03_go_thanh_vien_thu_hoi_phan_cong(self):
        """MOD-03-05: Gỡ SV khỏi nhóm phải thu hồi toàn bộ PhanCongNhiemVu của SV đó trong nhóm"""
        nhom = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm Kanban', luuTru=False)
        bang = BangCongViec.objects.create(maNhom=nhom, tenBang='Bảng Kanban')
        cot = CotCongViec.objects.create(maBang=bang, tenCot='Cần làm', thuTu=0)
        nhiem_vu = NhiemVu.objects.create(
            maNhom=nhom,
            maBang=bang,
            maCot=cot,
            tieuDe='Thiết kế DB',
            nguoiTao=self.tk_gv
        )

        ThanhVienNhom.objects.create(
            maNhom=nhom, maSinhVien=self.sv_duyet, maLopHocPhan=self.lop, trangThaiLop='da_duyet'
        )
        PhanCongNhiemVu.objects.create(
            maNhiemVu=nhiem_vu,
            maNhom=nhom,
            maSinhVien=self.sv_duyet,
            nguoiPhanCong=self.tk_gv
        )

        self._login_session(self.tk_gv)
        self.client.post(reverse('groups:go_thanh_vien', args=[nhom.pk, self.sv_duyet.pk]))

        self.assertFalse(PhanCongNhiemVu.objects.filter(maNhom=nhom, maSinhVien=self.sv_duyet).exists())
        self.assertFalse(ThanhVienNhom.objects.filter(maNhom=nhom, maSinhVien=self.sv_duyet).exists())

    def test_04_khoa_thao_tac_khi_luu_tru(self):
        """MOD-03-06: Khi luuTru=True, mọi thao tác tham gia/thêm/gỡ/sửa/xóa đều bị chặn"""
        nhom = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm Lưu Trữ', luuTru=True)

        self._login_session(self.tk_sv_duyet)
        self.client.post(reverse('groups:tham_gia_nhom', args=[nhom.pk]))
        self.assertFalse(ThanhVienNhom.objects.filter(maNhom=nhom, maSinhVien=self.sv_duyet).exists())

        self._login_session(self.tk_gv)
        self.client.post(reverse('groups:quan_ly_thanh_vien', args=[nhom.pk]), {'ma_sv': self.sv_duyet.pk})
        self.assertFalse(ThanhVienNhom.objects.filter(maNhom=nhom, maSinhVien=self.sv_duyet).exists())

        self.client.post(
            reverse('groups:chinh_sua_nhom', args=[nhom.pk]),
            {'ten_nhom': 'Tên Bị Chặn', 'so_thanh_vien_toi_da': 6},
        )
        nhom.refresh_from_db()
        self.assertEqual(nhom.tenNhom, 'Nhóm Lưu Trữ')

    def test_05_chan_giang_vien_khac_lop(self):
        """MOD-03-01..06: Giảng viên khác không phụ trách lớp không được thao tác trên nhóm"""
        nhom = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm Lớp 1', luuTru=False)

        self._login_session(self.tk_gv_khac)
        self.client.post(reverse('groups:tao_nhom', args=[self.lop.pk]), {'ten_nhom': 'Nhóm Trái Phép'})
        self.assertFalse(NhomHocTap.objects.filter(tenNhom='Nhóm Trái Phép').exists())

        self.client.post(
            reverse('groups:chinh_sua_nhom', args=[nhom.pk]),
            {'ten_nhom': 'Đổi Tên Trái Phép', 'so_thanh_vien_toi_da': 6},
        )
        nhom.refresh_from_db()
        self.assertEqual(nhom.tenNhom, 'Nhóm Lớp 1')

        self.client.post(reverse('groups:xoa_nhom', args=[nhom.pk]))
        self.assertTrue(NhomHocTap.objects.filter(pk=nhom.pk).exists())

        self.client.post(reverse('groups:luu_tru_nhom', args=[nhom.pk]))
        nhom.refresh_from_db()
        self.assertFalse(nhom.luuTru)

    def test_06_student_must_confirm_group_join_and_sees_leave_warning(self):
        """Giao diện sinh viên phải hiển thị hộp thoại xác nhận và cảnh báo không thể tự rời nhóm"""
        nhom = NhomHocTap.objects.create(
            maLopHocPhan=self.lop,
            tenNhom='Nhóm xác nhận',
            luuTru=False,
        )
        self._login_session(self.tk_sv_duyet)

        response = self.client.get(
            reverse('groups:danh_sach_nhom', args=[self.lop.pk])
        )

        self.assertContains(response, 'Xác nhận tham gia nhóm')
        self.assertContains(response, 'không thể tự ý rời nhóm')
        self.assertContains(
            response,
            reverse('groups:tham_gia_nhom', args=[nhom.pk]),
        )

    def test_07_dieu_chinh_nhom_va_dong_bo_ten_bang(self):
        """Giảng viên phụ trách đổi tên nhóm phải cập nhật cả tên BangCongViec và chống trùng tên"""
        self._login_session(self.tk_gv)
        self.client.post(reverse('groups:tao_nhom', args=[self.lop.pk]), {'ten_nhom': 'Nhóm Cũ'})
        self.client.post(reverse('groups:tao_nhom', args=[self.lop.pk]), {'ten_nhom': 'Nhóm Đã Có'})
        nhom = NhomHocTap.objects.get(tenNhom='Nhóm Cũ')

        # Thử đổi sang tên trùng với nhóm khác trong lớp -> phải từ chối
        self.client.post(
            reverse('groups:chinh_sua_nhom', args=[nhom.pk]),
            {'ten_nhom': 'Nhóm Đã Có', 'so_thanh_vien_toi_da': 5},
        )
        nhom.refresh_from_db()
        self.assertEqual(nhom.tenNhom, 'Nhóm Cũ')

        # Đổi tên và sĩ số tối đa -> đồng bộ tên bảng Kanban.
        self.client.post(
            reverse('groups:chinh_sua_nhom', args=[nhom.pk]),
            {'ten_nhom': 'Nhóm Mới', 'so_thanh_vien_toi_da': 8},
        )
        nhom.refresh_from_db()
        bang = BangCongViec.objects.get(maNhom=nhom)
        self.assertEqual(nhom.tenNhom, 'Nhóm Mới')
        self.assertEqual(nhom.soThanhVienToiDa, 8)
        self.assertIn('Nhóm Mới', bang.tenBang)

        response = self.client.get(reverse('groups:danh_sach_nhom', args=[self.lop.pk]))
        self.assertContains(response, 'Điều chỉnh nhóm học tập')

    def test_08_xoa_nhom_can_xac_nhan_va_xoa_du_lieu_lien_quan(self):
        """Xóa nhóm sau xác nhận phải dọn dữ liệu liên quan, nhưng giữ đăng ký lớp học"""
        self._login_session(self.tk_gv)
        nhom = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm cần xóa')
        ThanhVienNhom.objects.create(
            maNhom=nhom,
            maSinhVien=self.sv_duyet,
            maLopHocPhan=self.lop,
            trangThaiLop='da_duyet',
        )
        bang = BangCongViec.objects.create(maNhom=nhom, tenBang='Bảng công việc')
        cot = CotCongViec.objects.create(maBang=bang, tenCot='Cần làm', thuTu=0)
        nhiem_vu = NhiemVu.objects.create(
            maNhom=nhom,
            maBang=bang,
            maCot=cot,
            tieuDe='Nhiệm vụ cần xóa',
            nguoiTao=self.tk_gv,
        )
        PhanCongNhiemVu.objects.create(
            maNhiemVu=nhiem_vu,
            maNhom=nhom,
            maSinhVien=self.sv_duyet,
            nguoiPhanCong=self.tk_gv,
        )
        LichSuNhiemVu.objects.create(
            maNhiemVu=nhiem_vu,
            nguoiThucHien=self.tk_gv,
            duLieuMoi={'tieuDe': nhiem_vu.tieuDe},
        )
        TinNhan.objects.create(maNhom=nhom, nguoiGui=self.tk_sv_duyet, noiDung='Tin nhắn nhóm')
        TaiLieu.objects.create(
            maNhom=nhom,
            nguoiTaiLen=self.tk_sv_duyet,
            tenTep='tai-lieu.pdf',
            khoaLuuTru=f'nhom_{nhom.pk}/tai-lieu.pdf',
            dungLuong=10,
            loaiTep='application/pdf',
        )
        DanhGiaDongGop.objects.create(
            maNhom=nhom,
            maSinhVien=self.sv_duyet,
            nguoiDanhGia=self.gv,
            diem=8,
        )

        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                evidence_dir = Path(media_root) / 'kanban_minh_chung' / f'nhom_{nhom.pk}' / f'nv_{nhiem_vu.pk}'
                evidence_dir.mkdir(parents=True)
                (evidence_dir / 'proof.pdf').write_bytes(b'group evidence')

                response = self.client.get(reverse('groups:danh_sach_nhom', args=[self.lop.pk]))
                self.assertContains(response, reverse('groups:xoa_nhom', args=[nhom.pk]))
                self.assertContains(response, 'Không thể hoàn tác.')
                self.assertContains(response, 'Xóa vĩnh viễn')

                self.client.post(reverse('groups:xoa_nhom', args=[nhom.pk]))

                self.assertFalse(NhomHocTap.objects.filter(pk=nhom.pk).exists())
                self.assertFalse(ThanhVienNhom.objects.filter(maNhom=nhom).exists())
                self.assertFalse(NhiemVu.objects.filter(maNhom=nhom).exists())
                self.assertFalse(PhanCongNhiemVu.objects.filter(maNhom=nhom).exists())
                self.assertFalse(LichSuNhiemVu.objects.filter(maNhiemVu=nhiem_vu).exists())
                self.assertFalse(TinNhan.objects.filter(maNhom=nhom).exists())
                self.assertFalse(TaiLieu.objects.filter(maNhom=nhom).exists())
                self.assertFalse(DanhGiaDongGop.objects.filter(maNhom=nhom).exists())
                self.assertFalse(BangCongViec.objects.filter(maNhom=nhom).exists())
                self.assertFalse(CotCongViec.objects.filter(maBang=bang).exists())
                self.assertFalse((Path(media_root) / 'kanban_minh_chung' / f'nhom_{nhom.pk}').exists())
                self.assertTrue(
                    ThamGiaLop.objects.filter(maLopHocPhan=self.lop, maSinhVien=self.sv_duyet).exists()
                )

    def test_08b_gioi_han_nhom_khong_duoc_thap_hon_so_thanh_vien_hien_tai(self):
        nhom = NhomHocTap.objects.create(
            maLopHocPhan=self.lop,
            tenNhom='Nhóm Đang Có Thành Viên',
            soThanhVienToiDa=6,
        )
        for i in range(3):
            tk = TaiKhoan.objects.create(
                email=f'sv_edit_limit_{i}@ued.udn.vn',
                matKhauBam='123',
                hoTen=f'SV điều chỉnh {i}',
                vaiTro='sinh_vien',
            )
            sv = HoSoSinhVien.objects.create(maTaiKhoan=tk, maSinhVien=f'24SPT80{i}')
            ThamGiaLop.objects.create(maLopHocPhan=self.lop, maSinhVien=sv, trangThai='da_duyet')
            ThanhVienNhom.objects.create(
                maNhom=nhom,
                maSinhVien=sv,
                maLopHocPhan=self.lop,
                trangThaiLop='da_duyet',
            )

        self._login_session(self.tk_gv)
        self.client.post(
            reverse('groups:chinh_sua_nhom', args=[nhom.pk]),
            {'ten_nhom': 'Tên không được lưu', 'so_thanh_vien_toi_da': 2},
        )
        nhom.refresh_from_db()
        self.assertEqual(nhom.tenNhom, 'Nhóm Đang Có Thành Viên')
        self.assertEqual(nhom.soThanhVienToiDa, 6)

    def test_09_gioi_han_so_thanh_vien_toi_da(self):
        """Giảng viên chọn giới hạn 3 thành viên lúc tạo nhóm; người thứ 4 bị chặn ở cả 2 luồng"""
        self._login_session(self.tk_gv)
        self.client.post(
            reverse('groups:tao_nhom', args=[self.lop.pk]),
            {'ten_nhom': 'Nhóm Giới Hạn 3', 'so_thanh_vien_toi_da': 3}
        )
        nhom = NhomHocTap.objects.get(tenNhom='Nhóm Giới Hạn 3')
        self.assertEqual(nhom.soThanhVienToiDa, 3)

        for i in range(3):
            tk = TaiKhoan.objects.create(
                email=f'sv_limit_{i}@ued.udn.vn', matKhauBam='123', hoTen=f'SV {i}', vaiTro='sinh_vien'
            )
            sv = HoSoSinhVien.objects.create(maTaiKhoan=tk, maSinhVien=f'24SPT90{i}')
            ThamGiaLop.objects.create(maLopHocPhan=self.lop, maSinhVien=sv, trangThai='da_duyet')
            ThanhVienNhom.objects.create(
                maNhom=nhom, maSinhVien=sv, maLopHocPhan=self.lop, trangThaiLop='da_duyet'
            )

        # Sinh viên thứ 4 tự tham gia -> bị chặn
        self._login_session(self.tk_sv_duyet)
        self.client.post(reverse('groups:tham_gia_nhom', args=[nhom.pk]))
        self.assertEqual(ThanhVienNhom.objects.filter(maNhom=nhom).count(), 3)

        # Giảng viên cố thêm sinh viên thứ 4 -> cũng bị chặn
        self._login_session(self.tk_gv)
        self.client.post(reverse('groups:quan_ly_thanh_vien', args=[nhom.pk]), {'ma_sv': self.sv_duyet.pk})
        self.assertEqual(ThanhVienNhom.objects.filter(maNhom=nhom).count(), 3)

    def test_10_student_can_join_only_one_group_per_course(self):
        nhom_mot = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm Một')
        nhom_hai = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm Hai')
        self._login_session(self.tk_sv_duyet)

        self.client.post(reverse('groups:tham_gia_nhom', args=[nhom_mot.pk]))
        response = self.client.get(reverse('groups:danh_sach_nhom', args=[self.lop.pk]))
        self.assertContains(response, 'Bạn đã tham gia nhóm')
        self.assertContains(response, nhom_mot.tenNhom)

        self.client.post(reverse('groups:tham_gia_nhom', args=[nhom_hai.pk]))
        self.assertEqual(
            ThanhVienNhom.objects.filter(maLopHocPhan=self.lop, maSinhVien=self.sv_duyet).count(),
            1,
        )
        self.assertTrue(ThanhVienNhom.objects.filter(maNhom=nhom_mot, maSinhVien=self.sv_duyet).exists())
        self.assertFalse(ThanhVienNhom.objects.filter(maNhom=nhom_hai, maSinhVien=self.sv_duyet).exists())

        lop_khac = LopHocPhan.objects.create(
            kyHieuLop='24SPT_WEB02',
            tenLopHocPhan='Lớp học phần khác',
            maHocKy=self.hk,
            maGiangVien=self.gv,
            maThamGiaBam='WEB02',
        )
        ThamGiaLop.objects.create(
            maLopHocPhan=lop_khac,
            maSinhVien=self.sv_duyet,
            trangThai='da_duyet',
        )
        nhom_lop_khac = NhomHocTap.objects.create(maLopHocPhan=lop_khac, tenNhom='Nhóm Lớp Khác')
        self.client.post(reverse('groups:tham_gia_nhom', args=[nhom_lop_khac.pk]))
        self.assertTrue(
            ThanhVienNhom.objects.filter(maNhom=nhom_lop_khac, maSinhVien=self.sv_duyet).exists()
        )

    def test_11_teacher_can_add_only_students_without_a_group_in_course(self):
        nhom_da_co_sv = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm Đã Có SV')
        nhom_dich = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm Đích')
        ThanhVienNhom.objects.create(
            maNhom=nhom_da_co_sv,
            maSinhVien=self.sv_duyet,
            maLopHocPhan=self.lop,
            trangThaiLop='da_duyet',
        )

        self._login_session(self.tk_gv)
        response = self.client.get(reverse('groups:quan_ly_thanh_vien', args=[nhom_dich.pk]))
        self.assertNotContains(response, self.sv_duyet.maSinhVien)
        self.assertContains(response, 'chưa thuộc bất kỳ nhóm nào')

        self.client.post(
            reverse('groups:quan_ly_thanh_vien', args=[nhom_dich.pk]),
            {'ma_sv': self.sv_duyet.pk},
        )
        self.assertEqual(
            ThanhVienNhom.objects.filter(maLopHocPhan=self.lop, maSinhVien=self.sv_duyet).count(),
            1,
        )
        self.assertFalse(ThanhVienNhom.objects.filter(maNhom=nhom_dich, maSinhVien=self.sv_duyet).exists())

    def test_12_database_prevents_duplicate_course_membership(self):
        nhom_mot = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm DB Một')
        nhom_hai = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm DB Hai')
        ThanhVienNhom.objects.create(
            maNhom=nhom_mot,
            maSinhVien=self.sv_duyet,
            maLopHocPhan=self.lop,
            trangThaiLop='da_duyet',
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ThanhVienNhom.objects.create(
                    maNhom=nhom_hai,
                    maSinhVien=self.sv_duyet,
                    maLopHocPhan=self.lop,
                    trangThaiLop='da_duyet',
                )