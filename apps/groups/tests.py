import uuid
from datetime import date, timedelta
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from core.models import (
    TaiKhoan, HoSoGiangVien, HoSoSinhVien, PhienDangNhap,
    HocKy, LopHocPhan, ThamGiaLop,
    NhomHocTap, ThanhVienNhom, BangCongViec, CotCongViec, NhiemVu, PhanCongNhiemVu
)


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
        self.client.post(reverse('groups:tao_nhom', args=[self.lop.pk]), {
            'ten_nhom': 'Nhóm 01',
            'so_thanh_vien_toi_da': '4',
        })

        nhom = NhomHocTap.objects.get(tenNhom='Nhóm 01')
        self.assertEqual(nhom.soThanhVienToiDa, 4)
        group_list = self.client.get(reverse('groups:danh_sach_nhom', args=[self.lop.pk]))
        self.assertContains(group_list, 'name="so_thanh_vien_toi_da"')
        self.assertContains(group_list, '<option value="5" selected>5 thành viên</option>', html=True)
        bang = BangCongViec.objects.get(maNhom=nhom)
        cot_names = list(CotCongViec.objects.filter(maBang=bang).order_by('thuTu').values_list('tenCot', flat=True))
        self.assertEqual(cot_names, ['Cần làm', 'Đang làm', 'Hoàn thành'])

    def test_group_capacity_rejects_values_outside_dropdown_range(self):
        self._login_session(self.tk_gv)

        self.client.post(reverse('groups:tao_nhom', args=[self.lop.pk]), {
            'ten_nhom': 'Nhóm sai giới hạn',
            'so_thanh_vien_toi_da': '11',
        })

        self.assertFalse(NhomHocTap.objects.filter(tenNhom='Nhóm sai giới hạn').exists())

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
        """MOD-03-06: Khi luuTru=True, mọi thao tác tham gia/thêm/gỡ thành viên đều bị chặn"""
        nhom = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm Lưu Trữ', luuTru=True)

        self._login_session(self.tk_sv_duyet)
        self.client.post(reverse('groups:tham_gia_nhom', args=[nhom.pk]))
        self.assertFalse(ThanhVienNhom.objects.filter(maNhom=nhom, maSinhVien=self.sv_duyet).exists())

        self._login_session(self.tk_gv)
        self.client.post(reverse('groups:quan_ly_thanh_vien', args=[nhom.pk]), {'ma_sv': self.sv_duyet.pk})
        self.assertFalse(ThanhVienNhom.objects.filter(maNhom=nhom, maSinhVien=self.sv_duyet).exists())

    def test_05_chan_giang_vien_khac_lop(self):
        """MOD-03-01..06: Giảng viên khác không phụ trách lớp không được tạo, thêm/gỡ hoặc lưu trữ nhóm"""
        nhom = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm Lớp 1', luuTru=False)

        self._login_session(self.tk_gv_khac)
        self.client.post(reverse('groups:tao_nhom', args=[self.lop.pk]), {'ten_nhom': 'Nhóm Trái Phép'})
        self.assertFalse(NhomHocTap.objects.filter(tenNhom='Nhóm Trái Phép').exists())

        self.client.post(reverse('groups:quan_ly_thanh_vien', args=[nhom.pk]), {'ma_sv': self.sv_duyet.pk})
        self.assertFalse(ThanhVienNhom.objects.filter(maNhom=nhom, maSinhVien=self.sv_duyet).exists())

        self.client.post(reverse('groups:luu_tru_nhom', args=[nhom.pk]))
        nhom.refresh_from_db()
        self.assertFalse(nhom.luuTru)

    def test_06_student_must_confirm_group_join_and_sees_leave_warning(self):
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

    def test_student_cannot_join_multiple_groups_in_the_same_course(self):
        first_group = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm Một')
        second_group = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm Hai')
        self._login_session(self.tk_sv_duyet)

        self.client.post(reverse('groups:tham_gia_nhom', args=[first_group.pk]))
        group_list = self.client.get(reverse('groups:danh_sach_nhom', args=[self.lop.pk]))
        self.assertContains(group_list, 'Bạn đã thuộc nhóm Nhóm Một trong lớp này')
        self.client.post(reverse('groups:tham_gia_nhom', args=[second_group.pk]))

        self.assertEqual(
            ThanhVienNhom.objects.filter(
                maLopHocPhan=self.lop,
                maSinhVien=self.sv_duyet,
            ).count(),
            1,
        )
        self.assertTrue(ThanhVienNhom.objects.filter(
            maNhom=first_group,
            maSinhVien=self.sv_duyet,
        ).exists())
        self.assertFalse(ThanhVienNhom.objects.filter(
            maNhom=second_group,
            maSinhVien=self.sv_duyet,
        ).exists())

    def test_lecturer_cannot_add_student_who_belongs_to_another_group(self):
        first_group = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm Một')
        second_group = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm Hai')
        ThanhVienNhom.objects.create(
            maNhom=first_group,
            maLopHocPhan=self.lop,
            maSinhVien=self.sv_duyet,
        )
        self._login_session(self.tk_gv)
        url = reverse('groups:quan_ly_thanh_vien', args=[second_group.pk])

        response = self.client.get(url)
        self.assertNotContains(response, f'value="{self.sv_duyet.pk}"')
        self.client.post(url, {'ma_sv': self.sv_duyet.pk})

        self.assertEqual(
            ThanhVienNhom.objects.filter(
                maLopHocPhan=self.lop,
                maSinhVien=self.sv_duyet,
            ).count(),
            1,
        )

    def test_group_capacity_limits_joins_and_can_be_adjusted_safely(self):
        nhom = NhomHocTap.objects.create(
            maLopHocPhan=self.lop,
            tenNhom='Nhóm Giới hạn',
            soThanhVienToiDa=2,
        )
        ThanhVienNhom.objects.create(
            maNhom=nhom,
            maLopHocPhan=self.lop,
            maSinhVien=self.sv_duyet,
        )
        ThamGiaLop.objects.filter(
            maLopHocPhan=self.lop,
            maSinhVien=self.sv_cho,
        ).update(trangThai='da_duyet')
        self._login_session(self.tk_gv)
        member_url = reverse('groups:quan_ly_thanh_vien', args=[nhom.pk])
        capacity_page = self.client.get(member_url)
        self.assertContains(capacity_page, 'id="group-capacity"')
        self.assertContains(capacity_page, '<option value="2" selected>', html=False)

        self.client.post(member_url, {'ma_sv': self.sv_cho.pk})
        self.assertEqual(ThanhVienNhom.objects.filter(maNhom=nhom).count(), 2)

        third_account = TaiKhoan.objects.create(
            email='sv_thu3@ued.udn.vn',
            matKhauBam='123',
            hoTen='Sinh Viên Thứ Ba',
            vaiTro='sinh_vien',
        )
        third_student = HoSoSinhVien.objects.create(
            maTaiKhoan=third_account,
            maSinhVien='24SPT003',
        )
        ThamGiaLop.objects.create(
            maLopHocPhan=self.lop,
            maSinhVien=third_student,
            trangThai='da_duyet',
        )
        self._login_session(self.tk_gv)
        self.client.post(member_url, {'ma_sv': third_student.pk})
        self.assertFalse(ThanhVienNhom.objects.filter(
            maNhom=nhom,
            maSinhVien=third_student,
        ).exists())
        self._login_session(third_account)
        self.client.post(reverse('groups:tham_gia_nhom', args=[nhom.pk]))
        self.assertFalse(ThanhVienNhom.objects.filter(
            maNhom=nhom,
            maSinhVien=third_student,
        ).exists())

        self._login_session(self.tk_gv)
        self.client.post(member_url, {
            'action': 'update_capacity',
            'so_thanh_vien_toi_da': '1',
        })
        nhom.refresh_from_db()
        self.assertEqual(nhom.soThanhVienToiDa, 2)
        self.client.post(member_url, {
            'action': 'update_capacity',
            'so_thanh_vien_toi_da': '3',
        })
        nhom.refresh_from_db()
        self.assertEqual(nhom.soThanhVienToiDa, 3)

    def test_database_prevents_student_from_belonging_to_two_groups_in_one_course(self):
        first_group = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm Một')
        second_group = NhomHocTap.objects.create(maLopHocPhan=self.lop, tenNhom='Nhóm Hai')
        ThanhVienNhom.objects.create(
            maNhom=first_group,
            maLopHocPhan=self.lop,
            maSinhVien=self.sv_duyet,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ThanhVienNhom.objects.create(
                    maNhom=second_group,
                    maLopHocPhan=self.lop,
                    maSinhVien=self.sv_duyet,
                )

        other_course = LopHocPhan.objects.create(
            kyHieuLop='24SPT_WEB02',
            tenLopHocPhan='Thiết kế API',
            maHocKy=self.hk,
            maGiangVien=self.gv,
            maThamGiaBam='WEB02',
        )
        other_group = NhomHocTap.objects.create(
            maLopHocPhan=other_course,
            tenNhom='Nhóm Khác Lớp',
        )
        ThanhVienNhom.objects.create(
            maNhom=other_group,
            maLopHocPhan=other_course,
            maSinhVien=self.sv_duyet,
        )
        self.assertEqual(
            ThanhVienNhom.objects.filter(maSinhVien=self.sv_duyet).count(),
            2,
        )