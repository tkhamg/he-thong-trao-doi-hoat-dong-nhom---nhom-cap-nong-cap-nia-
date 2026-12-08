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

    def test_registration_emails_are_manual_and_password_bars_are_compact(self):
        response = self.client.get(reverse('accounts:register'))
        self.assertContains(response, 'id="sv-email"')
        self.assertContains(response, 'id="gv-email"')
        self.assertContains(response, 'placeholder="MSSV@ued.udn.vn"')
        self.assertContains(response, 'placeholder="ten@ued.udn.vn"')
        self.assertNotContains(response, 'sv-email-help')
        self.assertNotContains(response, 'readonly')
        self.assertEqual(response.content.count(b'style="height: 4px;"'), 2)


class RegistrationConstraintTests(TestCase):
    def setUp(self):
        self.initial_account_count = TaiKhoan.objects.count()

    def _registration_data(self, role, code='0123456789', **overrides):
        email = (
            f'{code}@ued.udn.vn'
            if role == 'sinh_vien'
            else 'giangvien1@ued.udn.vn'
        )
        data = {
            'vai_tro': role,
            'ma_dinh_danh': code,
            'ho_ten': 'Nguyen Van A',
            'email': email,
            'mat_khau': 'X9q!Lm2z',
            'xac_nhan_mat_khau': 'X9q!Lm2z',
        }
        data.update(overrides)
        return data

    def test_registration_requires_ten_ascii_digits_for_both_roles(self):
        for role in ('sinh_vien', 'giang_vien'):
            for code in ('123456789', '12345678a0', '１２３４５６７８９０'):
                with self.subTest(role=role, code=code):
                    response = self.client.post(
                        reverse('accounts:register'),
                        self._registration_data(role, code=code),
                    )
                    self.assertEqual(response.status_code, 200)
                    self.assertContains(response, 'đúng 10 chữ số')
        self.assertEqual(TaiKhoan.objects.count(), self.initial_account_count)

    def test_registration_rejects_email_outside_ued_domain_for_both_roles(self):
        invalid_emails = {
            'sinh_vien': '0123456789@example.com',
            'giang_vien': 'giangvien@example.com',
        }
        for role, email in invalid_emails.items():
            with self.subTest(role=role):
                response = self.client.post(
                    reverse('accounts:register'),
                    self._registration_data(role, email=email),
                )
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'đuôi @ued.udn.vn')
        self.assertEqual(TaiKhoan.objects.count(), self.initial_account_count)

    def test_registration_requires_password_letter_number_and_eight_characters(self):
        weak_passwords = ('12345678', 'Abcdefgh', 'A1bcdef')
        for role in ('sinh_vien', 'giang_vien'):
            for password in weak_passwords:
                with self.subTest(role=role, password=password):
                    response = self.client.post(
                        reverse('accounts:register'),
                        self._registration_data(
                            role,
                            mat_khau=password,
                            xac_nhan_mat_khau=password,
                        ),
                    )
                    self.assertEqual(response.status_code, 200)
                    self.assertContains(response, 'Mật khẩu phải có')
        self.assertEqual(TaiKhoan.objects.count(), self.initial_account_count)

    def test_registration_accepts_valid_credentials_for_both_roles(self):
        cases = (
            ('sinh_vien', '0123456789'),
            ('giang_vien', '9876543210'),
        )
        for role, code in cases:
            with self.subTest(role=role):
                response = self.client.post(
                    reverse('accounts:register'),
                    self._registration_data(role, code=code),
                )
                self.assertRedirects(
                    response,
                    reverse('accounts:login'),
                    fetch_redirect_response=False,
                )
        self.assertEqual(TaiKhoan.objects.count(), self.initial_account_count + 2)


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
