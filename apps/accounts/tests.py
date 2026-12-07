from datetime import timedelta

from django.contrib.auth.hashers import make_password
from django.test import SimpleTestCase, TestCase
from django.template.loader import get_template
from django.urls import reverse
from django.utils import timezone

from core.models import (
    BoMon,
    HoSoGiangVien,
    HoSoSinhVien,
    Khoa,
    LopSinhVien,
    NganhHoc,
    PhienDangNhap,
    TaiKhoan,
)


class AccountFlowTests(SimpleTestCase):
    def test_landing_and_account_pages_are_routed(self):
        response = self.client.get(reverse('landing'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse('accounts:login'))
        self.assertContains(response, reverse('accounts:register'))

        self.assertEqual(self.client.get(reverse('accounts:login')).status_code, 200)
        self.assertEqual(self.client.get(reverse('accounts:register')).status_code, 200)

    def test_logout_requires_post_and_returns_to_login(self):
        self.assertEqual(self.client.get(reverse('accounts:logout')).status_code, 405)
        response = self.client.post(reverse('accounts:logout'))
        self.assertRedirects(response, reverse('accounts:login'), fetch_redirect_response=False)

    def test_registration_rejects_weak_password_before_database_access(self):
        response = self.client.post(reverse('accounts:register'), {
            'vai_tro': 'sinh_vien',
            'ma_dinh_danh': 'SV001',
            'ho_ten': 'Nguyen Van A',
            'email': 'student@example.edu',
            'mat_khau': '123',
            'xac_nhan_mat_khau': '123',
        })
        self.assertEqual(response.status_code, 200)

    def test_profile_templates_compile(self):
        self.assertIsNotNone(get_template('accounts/profile_sv.html'))
        self.assertIsNotNone(get_template('accounts/profile_gv.html'))


class ProfileUpdateTests(TestCase):
    def setUp(self):
        self.khoa = Khoa.objects.create(tenKhoa='Khoa Khoa hoc')
        self.khoa_khac = Khoa.objects.create(tenKhoa='Khoa Ngoai ngu')
        self.nganh = NganhHoc.objects.create(maKhoa=self.khoa, tenNganh='Cong nghe')
        self.nganh_khac = NganhHoc.objects.create(
            maKhoa=self.khoa_khac, tenNganh='Tieng Anh'
        )
        self.lop = LopSinhVien.objects.create(tenLop='CNTT-01', maNganh=self.nganh)
        self.lop_khac = LopSinhVien.objects.create(
            tenLop='NNA-01', maNganh=self.nganh_khac
        )
        self.bomon = BoMon.objects.create(maKhoa=self.khoa, tenBoMon='Tin hoc')
        self.bomon_khac = BoMon.objects.create(
            maKhoa=self.khoa_khac, tenBoMon='Tieng Anh'
        )

    def _tao_phien(self, tai_khoan):
        phien = PhienDangNhap.objects.create(
            maTaiKhoan=tai_khoan,
            maBamPhien=f'profile-test-{tai_khoan.maTaiKhoan}',
            hetHan=timezone.now() + timedelta(hours=1),
        )
        session = self.client.session
        session['ma_phien'] = phien.maPhien
        session.save()

    def test_student_updates_identity_and_cascaded_class(self):
        tai_khoan = TaiKhoan.objects.create(
            hoTen='Sinh vien cu',
            email='old-student@example.edu',
            matKhauBam=make_password('not-used', hasher='pbkdf2_sha256'),
            vaiTro='sinh_vien',
        )
        HoSoSinhVien.objects.create(
            maTaiKhoan=tai_khoan,
            maSinhVien='SV001',
            maLopSinhVien=self.lop,
        )
        self._tao_phien(tai_khoan)

        response = self.client.post(reverse('accounts:profile_sv'), {
            'ho_ten': 'Sinh vien moi',
            'email': 'new-student@example.edu',
            'ma_khoa': self.khoa_khac.pk,
            'ma_nganh': self.nganh_khac.pk,
            'ma_lop_sinh_vien': self.lop_khac.pk,
        })

        self.assertRedirects(response, reverse('accounts:profile_sv'))
        tai_khoan.refresh_from_db()
        self.assertEqual(tai_khoan.hoTen, 'Sinh vien moi')
        self.assertEqual(tai_khoan.email, 'new-student@example.edu')
        self.assertEqual(
            HoSoSinhVien.objects.get(maTaiKhoan=tai_khoan).maLopSinhVien_id,
            self.lop_khac.pk,
        )

    def test_student_cannot_save_class_outside_selected_major(self):
        tai_khoan = TaiKhoan.objects.create(
            hoTen='Sinh vien',
            email='student@example.edu',
            matKhauBam=make_password('not-used', hasher='pbkdf2_sha256'),
            vaiTro='sinh_vien',
        )
        HoSoSinhVien.objects.create(maTaiKhoan=tai_khoan, maSinhVien='SV002')
        self._tao_phien(tai_khoan)

        response = self.client.post(reverse('accounts:profile_sv'), {
            'ho_ten': 'Khong duoc luu',
            'email': 'student@example.edu',
            'ma_khoa': self.khoa.pk,
            'ma_nganh': self.nganh.pk,
            'ma_lop_sinh_vien': self.lop_khac.pk,
        })

        self.assertEqual(response.status_code, 200)
        tai_khoan.refresh_from_db()
        self.assertEqual(tai_khoan.hoTen, 'Sinh vien')
        self.assertIsNone(
            HoSoSinhVien.objects.get(maTaiKhoan=tai_khoan).maLopSinhVien_id
        )

    def test_lecturer_updates_identity_and_department(self):
        tai_khoan = TaiKhoan.objects.create(
            hoTen='Giang vien cu',
            email='old-lecturer@example.edu',
            matKhauBam=make_password('not-used', hasher='pbkdf2_sha256'),
            vaiTro='giang_vien',
        )
        HoSoGiangVien.objects.create(
            maTaiKhoan=tai_khoan,
            maGiangVien='GV001',
            maKhoa=self.khoa,
        )
        self._tao_phien(tai_khoan)

        response = self.client.post(reverse('accounts:profile_gv'), {
            'ho_ten': 'Giang vien moi',
            'email': 'new-lecturer@example.edu',
            'ma_khoa': self.khoa_khac.pk,
            'ma_bomon': self.bomon_khac.pk,
        })

        self.assertRedirects(response, reverse('accounts:profile_gv'))
        tai_khoan.refresh_from_db()
        hoso = HoSoGiangVien.objects.get(maTaiKhoan=tai_khoan)
        self.assertEqual(tai_khoan.hoTen, 'Giang vien moi')
        self.assertEqual(tai_khoan.email, 'new-lecturer@example.edu')
        self.assertEqual(hoso.maKhoa_id, self.khoa_khac.pk)
        self.assertEqual(hoso.maBoMon_id, self.bomon_khac.pk)

    def test_lecturer_cannot_choose_department_from_another_faculty(self):
        tai_khoan = TaiKhoan.objects.create(
            hoTen='Giang vien',
            email='lecturer@example.edu',
            matKhauBam=make_password('not-used', hasher='pbkdf2_sha256'),
            vaiTro='giang_vien',
        )
        HoSoGiangVien.objects.create(
            maTaiKhoan=tai_khoan,
            maGiangVien='GV002',
            maKhoa=self.khoa,
        )
        self._tao_phien(tai_khoan)

        response = self.client.post(reverse('accounts:profile_gv'), {
            'ho_ten': 'Khong duoc luu',
            'email': 'lecturer@example.edu',
            'ma_khoa': self.khoa.pk,
            'ma_bomon': self.bomon_khac.pk,
        })

        self.assertEqual(response.status_code, 200)
        tai_khoan.refresh_from_db()
        hoso = HoSoGiangVien.objects.get(maTaiKhoan=tai_khoan)
        self.assertEqual(tai_khoan.hoTen, 'Giang vien')
        self.assertEqual(hoso.maKhoa_id, self.khoa.pk)
        self.assertIsNone(hoso.maBoMon_id)
