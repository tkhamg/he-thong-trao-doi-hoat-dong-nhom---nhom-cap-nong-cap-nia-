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

    def test_lecturer_course_list_shows_pending_request_count_per_course(self):
        course_with_requests = self.create_course('EDU-REQ001')
        course_without_requests = self.create_course('EDU-REQ002')
        student_profile = HoSoSinhVien.objects.get(maTaiKhoan=self.student)
        another_student = self.create_account(
            'sinh_vien',
            'sv2@example.edu',
            'SV002',
        )
        another_student_profile = HoSoSinhVien.objects.get(
            maTaiKhoan=another_student,
        )
        approved_student = self.create_account(
            'sinh_vien',
            'sv3@example.edu',
            'SV003',
        )
        approved_student_profile = HoSoSinhVien.objects.get(
            maTaiKhoan=approved_student,
        )
        for profile in (student_profile, another_student_profile):
            ThamGiaLop.objects.create(
                maLopHocPhan=course_with_requests,
                maSinhVien=profile,
                trangThai='cho_duyet',
            )
        ThamGiaLop.objects.create(
            maLopHocPhan=course_with_requests,
            maSinhVien=approved_student_profile,
            trangThai='da_duyet',
        )
        self.login_as(self.lecturer)

        response = self.client.get(reverse('courses:giang_vien_ds_lop'))

        self.assertContains(response, '2 chờ duyệt')
        self.assertContains(response, 'Xem yêu cầu')
        courses_by_id = {
            course.pk: course
            for course in response.context['page_obj'].object_list
        }
        self.assertEqual(
            courses_by_id[course_with_requests.pk].so_yeu_cau_cho_duyet,
            2,
        )
        self.assertEqual(
            courses_by_id[course_without_requests.pk].so_yeu_cau_cho_duyet,
            0,
        )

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

    def test_student_can_view_and_resubmit_rejected_request(self):
        course = self.create_course()
        student_profile = HoSoSinhVien.objects.get(maTaiKhoan=self.student)
        rejected_request = ThamGiaLop.objects.create(
            maLopHocPhan=course,
            maSinhVien=student_profile,
            trangThai='tu_choi',
            nguoiDuyet=HoSoGiangVien.objects.get(maTaiKhoan=self.lecturer),
            ngayDuyet=timezone.now(),
        )
        self.login_as(self.student)
        url = reverse('courses:sinh_vien_tham_gia')

        page = self.client.get(url)
        self.assertContains(page, 'Từ chối')
        self.assertContains(page, 'Gửi yêu cầu lại')

        preview = self.client.post(url, {
            'action': 'preview',
            'ma_tham_gia': course.maThamGiaBam,
        })
        self.assertContains(preview, 'Yêu cầu trước đã bị từ chối')
        self.assertContains(preview, 'Gửi yêu cầu lại')

        response = self.client.post(url, {
            'action': 'submit',
            'ma_tham_gia': course.maThamGiaBam,
        })

        self.assertRedirects(response, url)
        rejected_request.refresh_from_db()
        self.assertEqual(rejected_request.trangThai, 'cho_duyet')
        self.assertIsNone(rejected_request.nguoiDuyet_id)
        self.assertIsNone(rejected_request.ngayDuyet)
        self.assertEqual(
            ThamGiaLop.objects.filter(
                maLopHocPhan=course,
                maSinhVien=student_profile,
            ).count(),
            1,
        )

    def test_rejected_request_cannot_be_resubmitted_after_course_closes(self):
        course = self.create_course(closed=True)
        student_profile = HoSoSinhVien.objects.get(maTaiKhoan=self.student)
        rejected_request = ThamGiaLop.objects.create(
            maLopHocPhan=course,
            maSinhVien=student_profile,
            trangThai='tu_choi',
        )
        self.login_as(self.student)
        url = reverse('courses:sinh_vien_tham_gia')

        page = self.client.get(url)
        self.assertContains(page, 'Từ chối')
        self.assertContains(page, 'Lớp đã đóng nhận yêu cầu')
        self.assertNotContains(page, 'Gửi yêu cầu lại')

        response = self.client.post(url, {
            'action': 'submit',
            'ma_tham_gia': course.maThamGiaBam,
        })

        self.assertContains(response, 'đóng nhận yêu cầu')
        rejected_request.refresh_from_db()
        self.assertEqual(rejected_request.trangThai, 'tu_choi')

    def test_invalid_join_code_error_does_not_shift_check_button(self):
        self.login_as(self.student)
        response = self.client.post(reverse('courses:sinh_vien_tham_gia'), {
            'action': 'preview',
            'ma_tham_gia': 'ABC',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '6 ký tự')
        self.assertContains(response, 'order-2 order-md-3')
        self.assertContains(response, 'order-3 order-md-2')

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

    def test_lecturer_edits_owned_course_and_keeps_join_code(self):
        course = self.create_course()
        original_join_code = course.maThamGiaBam
        self.login_as(self.lecturer)
        url = reverse('courses:sua_lop', kwargs={'ma_lop': course.pk})

        page = self.client.get(url)
        self.assertContains(page, course.kyHieuLop)
        response = self.client.post(url, {
            'ky_hieu_lop': 'cs101-a1',
            'ten_lop_hoc_phan': 'cơ sở dữ liệu nâng cao',
        })

        self.assertRedirects(
            response,
            reverse('courses:duyet_yeu_cau', kwargs={'ma_lop': course.pk}),
        )
        course.refresh_from_db()
        self.assertEqual(course.kyHieuLop, 'CS101-A1')
        self.assertEqual(course.tenLopHocPhan, 'cơ sở dữ liệu nâng cao')
        self.assertEqual(course.maThamGiaBam, original_join_code)

    def test_editing_course_to_another_courses_code_is_rejected(self):
        course = self.create_course('EDU-EDIT01')
        existing_course = self.create_course('EDU-EDIT02')
        self.login_as(self.lecturer)

        response = self.client.post(
            reverse('courses:sua_lop', kwargs={'ma_lop': course.pk}),
            {
                'ky_hieu_lop': existing_course.kyHieuLop.lower(),
                'ten_lop_hoc_phan': 'Tên mới',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Mã lớp học phần đã được sử dụng.')
        course.refresh_from_db()
        self.assertEqual(course.kyHieuLop, 'EDU-EDIT01')

    def test_lecturer_cannot_edit_or_delete_another_lecturers_course(self):
        course = self.create_course()
        self.login_as(self.other_lecturer)

        edit_response = self.client.get(reverse(
            'courses:sua_lop',
            kwargs={'ma_lop': course.pk},
        ))
        delete_response = self.client.post(reverse(
            'courses:xoa_lop',
            kwargs={'ma_lop': course.pk},
        ))

        self.assertEqual(edit_response.status_code, 404)
        self.assertEqual(delete_response.status_code, 404)
        self.assertTrue(LopHocPhan.objects.filter(pk=course.pk).exists())

    def test_lecturer_can_delete_unused_course(self):
        course = self.create_course()
        self.login_as(self.lecturer)

        response = self.client.post(reverse(
            'courses:xoa_lop',
            kwargs={'ma_lop': course.pk},
        ))

        self.assertRedirects(response, reverse('courses:giang_vien_ds_lop'))
        self.assertFalse(LopHocPhan.objects.filter(pk=course.pk).exists())

    def test_lecturer_cannot_delete_course_with_join_requests(self):
        course = self.create_course()
        student_profile = HoSoSinhVien.objects.get(maTaiKhoan=self.student)
        request_join = ThamGiaLop.objects.create(
            maLopHocPhan=course,
            maSinhVien=student_profile,
            trangThai='cho_duyet',
        )
        self.login_as(self.lecturer)

        response = self.client.post(reverse(
            'courses:xoa_lop',
            kwargs={'ma_lop': course.pk},
        ), follow=True)

        self.assertContains(response, 'Không thể xóa lớp')
        self.assertTrue(LopHocPhan.objects.filter(pk=course.pk).exists())
        self.assertTrue(ThamGiaLop.objects.filter(pk=request_join.pk).exists())

    def test_lecturer_can_approve_selected_requests_without_touching_others(self):
        course = self.create_course()
        second_student = self.create_account(
            'sinh_vien',
            'sv2@example.edu',
            'SV002',
        )
        selected = ThamGiaLop.objects.create(
            maLopHocPhan=course,
            maSinhVien=HoSoSinhVien.objects.get(maTaiKhoan=self.student),
            trangThai='cho_duyet',
        )
        not_selected = ThamGiaLop.objects.create(
            maLopHocPhan=course,
            maSinhVien=HoSoSinhVien.objects.get(maTaiKhoan=second_student),
            trangThai='cho_duyet',
        )
        self.login_as(self.lecturer)

        response = self.client.post(
            reverse('courses:duyet_yeu_cau', kwargs={'ma_lop': course.pk}),
            {
                'action': 'approve_selected',
                'request_ids': [str(selected.pk)],
            },
        )

        self.assertRedirects(
            response,
            reverse('courses:duyet_yeu_cau', kwargs={'ma_lop': course.pk}),
        )
        selected.refresh_from_db()
        not_selected.refresh_from_db()
        self.assertEqual(selected.trangThai, 'da_duyet')
        self.assertEqual(selected.nguoiDuyet_id, self.lecturer.pk)
        self.assertIsNotNone(selected.ngayDuyet)
        self.assertEqual(not_selected.trangThai, 'cho_duyet')

    def test_lecturer_can_reject_multiple_selected_requests(self):
        course = self.create_course()
        second_student = self.create_account(
            'sinh_vien',
            'sv2@example.edu',
            'SV002',
        )
        selected_requests = [
            ThamGiaLop.objects.create(
                maLopHocPhan=course,
                maSinhVien=HoSoSinhVien.objects.get(maTaiKhoan=account),
                trangThai='cho_duyet',
            )
            for account in (self.student, second_student)
        ]
        self.login_as(self.lecturer)

        response = self.client.post(
            reverse('courses:duyet_yeu_cau', kwargs={'ma_lop': course.pk}),
            {
                'action': 'reject_selected',
                'request_ids': [str(item.pk) for item in selected_requests],
            },
        )

        self.assertRedirects(
            response,
            reverse('courses:duyet_yeu_cau', kwargs={'ma_lop': course.pk}),
        )
        for request_join in selected_requests:
            request_join.refresh_from_db()
            self.assertEqual(request_join.trangThai, 'tu_choi')
            self.assertEqual(request_join.nguoiDuyet_id, self.lecturer.pk)
            self.assertIsNotNone(request_join.ngayDuyet)

    def test_selected_bulk_action_rejects_another_courses_request(self):
        course = self.create_course('EDU-SCOPE1')
        other_course = self.create_course('EDU-SCOPE2')
        student_profile = HoSoSinhVien.objects.get(maTaiKhoan=self.student)
        request_in_course = ThamGiaLop.objects.create(
            maLopHocPhan=course,
            maSinhVien=student_profile,
            trangThai='cho_duyet',
        )
        request_in_other_course = ThamGiaLop.objects.create(
            maLopHocPhan=other_course,
            maSinhVien=student_profile,
            trangThai='cho_duyet',
        )
        self.login_as(self.lecturer)

        response = self.client.post(
            reverse('courses:duyet_yeu_cau', kwargs={'ma_lop': course.pk}),
            {
                'action': 'approve_selected',
                'request_ids': [str(request_in_other_course.pk)],
            },
        )

        self.assertRedirects(
            response,
            reverse('courses:duyet_yeu_cau', kwargs={'ma_lop': course.pk}),
        )
        request_in_course.refresh_from_db()
        request_in_other_course.refresh_from_db()
        self.assertEqual(request_in_course.trangThai, 'cho_duyet')
        self.assertEqual(request_in_other_course.trangThai, 'cho_duyet')

    def test_bulk_decisions_apply_to_every_pending_request_only(self):
        approved_course = self.create_course('EDU-BULK01')
        rejected_course = self.create_course('EDU-BULK02')
        second_student = self.create_account(
            'sinh_vien',
            'sv2@example.edu',
            'SV002',
        )
        first_profile = HoSoSinhVien.objects.get(maTaiKhoan=self.student)
        second_profile = HoSoSinhVien.objects.get(maTaiKhoan=second_student)
        to_approve = [
            ThamGiaLop.objects.create(
                maLopHocPhan=approved_course,
                maSinhVien=profile,
                trangThai='cho_duyet',
            )
            for profile in (first_profile, second_profile)
        ]
        to_reject = ThamGiaLop.objects.create(
            maLopHocPhan=rejected_course,
            maSinhVien=first_profile,
            trangThai='cho_duyet',
        )
        already_rejected = ThamGiaLop.objects.create(
            maLopHocPhan=rejected_course,
            maSinhVien=second_profile,
            trangThai='tu_choi',
        )
        self.login_as(self.lecturer)

        approve_response = self.client.post(
            reverse('courses:duyet_yeu_cau', kwargs={'ma_lop': approved_course.pk}),
            {'action': 'approve_all'},
        )
        reject_response = self.client.post(
            reverse('courses:duyet_yeu_cau', kwargs={'ma_lop': rejected_course.pk}),
            {'action': 'reject_all'},
        )

        self.assertRedirects(
            approve_response,
            reverse('courses:duyet_yeu_cau', kwargs={'ma_lop': approved_course.pk}),
        )
        self.assertRedirects(
            reject_response,
            reverse('courses:duyet_yeu_cau', kwargs={'ma_lop': rejected_course.pk}),
        )
        for request_join in to_approve:
            request_join.refresh_from_db()
            self.assertEqual(request_join.trangThai, 'da_duyet')
            self.assertEqual(request_join.nguoiDuyet_id, self.lecturer.pk)
            self.assertIsNotNone(request_join.ngayDuyet)
        to_reject.refresh_from_db()
        already_rejected.refresh_from_db()
        self.assertEqual(to_reject.trangThai, 'tu_choi')
        self.assertEqual(already_rejected.trangThai, 'tu_choi')

    def test_course_and_request_pages_show_confirmed_management_actions(self):
        course = self.create_course()
        student_profile = HoSoSinhVien.objects.get(maTaiKhoan=self.student)
        ThamGiaLop.objects.create(
            maLopHocPhan=course,
            maSinhVien=student_profile,
            trangThai='cho_duyet',
        )
        self.login_as(self.lecturer)

        course_list = self.client.get(reverse('courses:giang_vien_ds_lop'))
        request_page = self.client.get(reverse(
            'courses:duyet_yeu_cau',
            kwargs={'ma_lop': course.pk},
        ))

        self.assertContains(course_list, reverse('courses:sua_lop', kwargs={'ma_lop': course.pk}))
        self.assertContains(course_list, reverse('courses:xoa_lop', kwargs={'ma_lop': course.pk}))
        self.assertContains(course_list, 'confirm(')
        self.assertContains(course_list, 'Xác nhận xóa lớp học phần này?')
        for action in ('approve_selected', 'reject_selected', 'approve_all', 'reject_all'):
            self.assertContains(request_page, f'value="{action}"')
        self.assertContains(request_page, 'Duyệt tất cả yêu cầu đang chờ của lớp này?')

    def test_request_page_paginates_pending_and_approved_student_lists(self):
        course = self.create_course()
        for index in range(120):
            student = self.create_account(
                'sinh_vien',
                f'sv-page-{index}@example.edu',
                f'SVP{index:03d}',
            )
            student_profile = HoSoSinhVien.objects.get(maTaiKhoan=student)
            ThamGiaLop.objects.create(
                maLopHocPhan=course,
                maSinhVien=student_profile,
                trangThai='cho_duyet' if index < 60 else 'da_duyet',
            )
        self.login_as(self.lecturer)

        response = self.client.get(
            reverse('courses:duyet_yeu_cau', kwargs={'ma_lop': course.pk}),
            {'pending_page': 3, 'approved_page': 3},
        )

        self.assertEqual(response.status_code, 200)
        pending_page = response.context['pending_page_obj']
        approved_page = response.context['approved_page_obj']
        self.assertEqual(pending_page.paginator.count, 60)
        self.assertEqual(approved_page.paginator.count, 60)
        self.assertEqual(pending_page.paginator.num_pages, 3)
        self.assertEqual(approved_page.paginator.num_pages, 3)
        self.assertEqual(len(pending_page), 20)
        self.assertEqual(len(approved_page), 20)
