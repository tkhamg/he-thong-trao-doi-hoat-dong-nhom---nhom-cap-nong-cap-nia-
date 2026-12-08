from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import (
    HocKy,
    HoSoGiangVien,
    HoSoSinhVien,
    LopHocPhan,
    PhienDangNhap,
    TaiKhoan,
    ThamGiaLop,
)


class CourseModuleTests(TestCase):
    def setUp(self):
        self.semester = HocKy.objects.create(
            tenHocKy='HK1 2026-2027',
            ngayBatDau=date(2026, 9, 1),
            ngayKetThuc=date(2027, 1, 31),
        )
        self.lecturer = self.create_account('giang_vien', 'gv1@example.edu', 'GV001')
        self.other_lecturer = self.create_account('giang_vien', 'gv2@example.edu', 'GV002')
        self.student = self.create_account('sinh_vien', 'sv1@example.edu', 'SV001')

    def create_account(self, role, email, identity):
        account = TaiKhoan.objects.create(
            hoTen=email.split('@')[0].upper(),
            email=email,
            matKhauBam='unused',
            vaiTro=role,
        )
        if role == 'giang_vien':
            HoSoGiangVien.objects.create(maTaiKhoan=account, maGiangVien=identity)
        else:
            HoSoSinhVien.objects.create(maTaiKhoan=account, maSinhVien=identity)
        return account

    def login_as(self, account):
        phien = PhienDangNhap.objects.create(
            maTaiKhoan=account,
            maBamPhien=f'session-{account.pk}',
            hetHan=timezone.now() + timedelta(hours=2),
        )
        session = self.client.session
        session['ma_phien'] = phien.maPhien
        session.save()

    def create_course(self, code='EDU-ABC123', owner=None, closed=False):
        gv = HoSoGiangVien.objects.get(maTaiKhoan=owner or self.lecturer)
        join_code = ''.join(ch for ch in code if ch.isalnum())[-6:].upper()
        join_code = join_code.ljust(6, 'X')
        return LopHocPhan.objects.create(
            kyHieuLop=code,
            tenLopHocPhan='LẬP TRÌNH PYTHON',
            maHocKy=self.semester,
            maGiangVien=gv,
            maThamGiaBam=join_code,
            dongLop=closed,
        )

    def test_create_course_preserves_vietnamese_name_and_redirects_to_requests(self):
        self.login_as(self.lecturer)
        response = self.client.post(reverse('courses:tao_lop'), {
            'ky_hieu_lop': 'cs101-a1',
            'ten_lop_hoc_phan': 'lap trinh co ban',
        })
        course = LopHocPhan.objects.get(kyHieuLop='CS101-A1')
        self.assertEqual(course.tenLopHocPhan, 'lap trinh co ban')
        self.assertRedirects(
            response,
            reverse('courses:duyet_yeu_cau', kwargs={'ma_lop': course.pk}),
        )
        self.assertEqual(len(course.maThamGiaBam), 6)
        self.assertTrue(course.maThamGiaBam.isalnum())

    def test_create_course_generates_random_join_code(self):
        self.login_as(self.lecturer)
        response = self.client.post(reverse('courses:tao_lop'), {
            'ky_hieu_lop': 'CSDL-A1',
            'ten_lop_hoc_phan': 'cơ sở dữ liệu',
        })
        course = LopHocPhan.objects.get(kyHieuLop='CSDL-A1')
        self.assertEqual(len(course.maThamGiaBam), 6)
        self.assertTrue(course.maThamGiaBam.isalnum())
        self.assertRedirects(
            response,
            reverse('courses:duyet_yeu_cau', kwargs={'ma_lop': course.pk}),
        )

    def test_lecturer_only_lists_owned_courses(self):
        own = self.create_course('EDU-OWN001')
        self.create_course('EDU-OTHER1', owner=self.other_lecturer)
        self.login_as(self.lecturer)

        response = self.client.get(reverse('courses:giang_vien_ds_lop'))

        self.assertContains(response, own.kyHieuLop)
        self.assertNotContains(response, 'EDU-OTHER1')

    def test_student_previews_and_submits_request_by_join_code(self):
        course = self.create_course()
        student_profile = HoSoSinhVien.objects.get(maTaiKhoan=self.student)
        self.login_as(self.student)
        url = reverse('courses:sinh_vien_tham_gia')

        preview = self.client.post(url, {
            'action': 'preview',
            'ma_tham_gia': course.maThamGiaBam,
        })
        self.assertContains(preview, 'LẬP TRÌNH PYTHON')

        submitted = self.client.post(url, {
            'action': 'submit',
            'ma_tham_gia': course.maThamGiaBam,
        })
        self.assertRedirects(submitted, url)
        request_join = ThamGiaLop.objects.get(
            maLopHocPhan=course,
            maSinhVien=student_profile,
        )
        self.assertEqual(request_join.trangThai, 'cho_duyet')

        repeated = self.client.post(url, {
            'action': 'submit',
            'ma_tham_gia': course.maThamGiaBam,
        })
        self.assertContains(repeated, 'đang chờ')
        self.assertEqual(ThamGiaLop.objects.filter(maSinhVien=student_profile).count(), 1)

    def test_student_only_sees_pending_or_approved_requests(self):
        pending_course = self.create_course('EDU-PENDING')
        approved_course = self.create_course('EDU-APPROVED')
        unjoined_course = self.create_course('EDU-NOTJOIN')
        student_profile = HoSoSinhVien.objects.get(maTaiKhoan=self.student)
        ThamGiaLop.objects.create(
            maLopHocPhan=pending_course,
            maSinhVien=student_profile,
            trangThai='cho_duyet',
        )
        ThamGiaLop.objects.create(
            maLopHocPhan=approved_course,
            maSinhVien=student_profile,
            trangThai='da_duyet',
        )
        self.login_as(self.student)

        response = self.client.get(reverse('courses:sinh_vien_tham_gia'))

        self.assertContains(response, 'EDU-PENDING')
        self.assertContains(response, 'EDU-APPROVED')
        self.assertNotContains(response, unjoined_course.kyHieuLop)

    def test_closed_course_cannot_receive_new_request(self):
        course = self.create_course(closed=True)
        student_profile = HoSoSinhVien.objects.get(maTaiKhoan=self.student)
        self.login_as(self.student)

        response = self.client.post(reverse('courses:sinh_vien_tham_gia'), {
            'action': 'submit',
            'ma_tham_gia': course.maThamGiaBam,
        })

        self.assertContains(response, 'đóng nhận yêu cầu')
        self.assertFalse(ThamGiaLop.objects.filter(
            maLopHocPhan=course,
            maSinhVien=student_profile,
        ).exists())

    def test_lecturer_can_toggle_status_and_process_only_pending_request(self):
        course = self.create_course()
        student_profile = HoSoSinhVien.objects.get(maTaiKhoan=self.student)
        request_join = ThamGiaLop.objects.create(
            maLopHocPhan=course,
            maSinhVien=student_profile,
            trangThai='cho_duyet',
        )
        url = reverse('courses:duyet_yeu_cau', kwargs={'ma_lop': course.pk})
        self.login_as(self.lecturer)

        closed = self.client.post(url, {'action': 'toggle_status'})
        self.assertRedirects(closed, url)
        course.refresh_from_db()
        self.assertTrue(course.dongLop)

        approved = self.client.post(url, {
            'action': 'process_request',
            'ma_tham_gia': request_join.pk,
            'quyet_dinh': 'da_duyet',
        })
        self.assertRedirects(approved, url)
        request_join.refresh_from_db()
        self.assertEqual(request_join.trangThai, 'da_duyet')
        self.assertEqual(request_join.nguoiDuyet_id, self.lecturer.pk)
        self.assertIsNotNone(request_join.ngayDuyet)

    def test_other_lecturer_cannot_access_course_requests(self):
        course = self.create_course()
        self.login_as(self.other_lecturer)

        response = self.client.get(reverse(
            'courses:duyet_yeu_cau',
            kwargs={'ma_lop': course.pk},
        ))

        self.assertEqual(response.status_code, 404)
