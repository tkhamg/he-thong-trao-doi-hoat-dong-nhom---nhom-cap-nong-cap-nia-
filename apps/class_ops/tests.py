import uuid
from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import (
    HoSoGiangVien,
    HoSoSinhVien,
    HocKy,
    LopHocPhan,
    NhomHocTap,
    PhienDangNhap,
    TaiKhoan,
    ThamGiaLop,
    ThanhVienNhom,
    ThongBao,
    ThongBaoDaDoc,
    YeuCauVangMat,
    YeuCauVangMatDaXem,
)


class CourseOperationsTests(TestCase):
    def setUp(self):
        self.semester = HocKy.objects.create(
            tenHocKy='HK1 2026-2027',
            ngayBatDau=date(2026, 9, 1),
            ngayKetThuc=date(2027, 1, 31),
        )
        self.teacher = self.create_account(
            'giang_vien',
            'teacher@example.edu',
            'GV001',
            'Giảng viên A',
        )
        self.teacher_profile = HoSoGiangVien.objects.get(maTaiKhoan=self.teacher)
        self.other_teacher = self.create_account(
            'giang_vien',
            'other-teacher@example.edu',
            'GV002',
            'Giảng viên B',
        )
        self.student = self.create_account(
            'sinh_vien',
            'student@example.edu',
            'SV001',
            'Sinh viên A',
        )
        self.student_profile = HoSoSinhVien.objects.get(maTaiKhoan=self.student)
        self.other_student = self.create_account(
            'sinh_vien',
            'other-student@example.edu',
            'SV002',
            'Sinh viên B',
        )
        self.other_student_profile = HoSoSinhVien.objects.get(maTaiKhoan=self.other_student)

        self.course_one = self.create_course('CS101-A1', 'Lập trình cơ bản', self.teacher_profile)
        self.course_two = self.create_course('CS102-A1', 'Cơ sở dữ liệu', self.teacher_profile)
        self.other_course = self.create_course(
            'CS201-B1',
            'Mạng máy tính',
            HoSoGiangVien.objects.get(maTaiKhoan=self.other_teacher),
        )

    def create_account(self, role, email, identity, name):
        account = TaiKhoan.objects.create(
            email=email,
            matKhauBam='unused',
            hoTen=name,
            vaiTro=role,
        )
        if role == 'giang_vien':
            HoSoGiangVien.objects.create(maTaiKhoan=account, maGiangVien=identity)
        else:
            HoSoSinhVien.objects.create(maTaiKhoan=account, maSinhVien=identity)
        return account

    def create_course(self, code, name, lecturer):
        return LopHocPhan.objects.create(
            kyHieuLop=code,
            tenLopHocPhan=name,
            maHocKy=self.semester,
            maGiangVien=lecturer,
            maThamGiaBam=code.replace('-', '')[-6:],
        )

    def login_as(self, account):
        session_record = PhienDangNhap.objects.create(
            maTaiKhoan=account,
            maBamPhien=uuid.uuid4().hex,
            hetHan=timezone.now() + timedelta(hours=2),
        )
        session = self.client.session
        session['ma_phien'] = session_record.maPhien
        session.save()

    def test_admin_can_view_system_information_page(self):
        admin = TaiKhoan.objects.create(
            email='admin-system@example.edu',
            matKhauBam='unused',
            hoTen='Quản trị viên',
            vaiTro='quan_tri_vien',
        )
        self.login_as(admin)

        response = self.client.get(reverse('class_ops:admin_thong_tin_he_thong'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Thông tin hệ thống')
        self.assertContains(response, 'EDUGroup')
        self.assertContains(response, 'Cấu hình bảo mật')
        self.assertContains(response, 'Django')
        self.assertContains(response, 'Chưa khai báo')

    def test_non_admin_cannot_view_system_information_page(self):
        self.login_as(self.student)

        response = self.client.get(reverse('class_ops:admin_thong_tin_he_thong'))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/accounts/login/')

    def test_notice_landing_requires_selecting_an_owned_course_first(self):
        self.login_as(self.teacher)

        response = self.client.get(reverse('class_ops:thong_bao_tong_quan'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.course_one.kyHieuLop)
        self.assertContains(response, self.course_two.kyHieuLop)
        self.assertNotContains(response, self.other_course.kyHieuLop)
        self.assertContains(
            response,
            reverse(
                'class_ops:thong_bao_lop',
                kwargs={'ma_lop_hoc_phan': self.course_one.pk},
            ),
        )

    def test_student_notice_landing_only_lists_approved_courses(self):
        ThamGiaLop.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            trangThai='da_duyet',
        )
        ThamGiaLop.objects.create(
            maLopHocPhan=self.course_two,
            maSinhVien=self.student_profile,
            trangThai='cho_duyet',
        )
        self.login_as(self.student)

        response = self.client.get(reverse('class_ops:thong_bao_tong_quan'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.course_one.kyHieuLop)
        self.assertNotContains(response, self.course_two.kyHieuLop)
        self.assertNotContains(response, self.other_course.kyHieuLop)

    def test_notice_landing_shows_course_activity_and_sidebar_badge_counts(self):
        ThongBao.objects.create(
            maLopHocPhan=self.course_one,
            nguoiDang=self.teacher_profile,
            tieuDe='Thông báo lớp một',
            noiDung='Nội dung.',
        )
        ThongBao.objects.create(
            maLopHocPhan=self.course_two,
            nguoiDang=self.teacher_profile,
            tieuDe='Thông báo lớp hai',
            noiDung='Nội dung.',
        )
        YeuCauVangMat.objects.create(
            maLopHocPhan=self.course_two,
            maSinhVien=self.student_profile,
            ngayVang=date(2026, 12, 12),
            lyDo='Xin vắng chờ duyệt',
        )
        self.login_as(self.teacher)

        response = self.client.get(reverse('class_ops:thong_bao_tong_quan'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'thông báo · đã xem')
        self.assertContains(response, '1 đơn chờ duyệt')
        self.assertNotContains(response, '0 đơn chờ duyệt')
        self.assertContains(response, 'bg-warning-subtle text-warning-emphasis')
        self.assertEqual(response.context['class_ops_announcement_count'], 0)
        self.assertEqual(response.context['class_ops_absence_count'], 1)
        self.assertEqual(response.context['class_ops_notification_total'], 1)
        ds_lop = {lop.pk: lop for lop in response.context['ds_lop']}
        self.assertEqual(ds_lop[self.course_one.pk].so_thong_bao, 1)
        self.assertEqual(ds_lop[self.course_two.pk].so_don_vang, 1)

    def test_student_notification_counts_include_announcements_only(self):
        ThamGiaLop.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            trangThai='da_duyet',
        )
        ThongBao.objects.create(
            maLopHocPhan=self.course_one,
            nguoiDang=self.teacher_profile,
            tieuDe='Lịch học',
            noiDung='Nội dung.',
        )
        YeuCauVangMat.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            ngayVang=date(2026, 12, 12),
            lyDo='Đơn của tôi',
        )
        YeuCauVangMat.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.other_student_profile,
            ngayVang=date(2026, 12, 13),
            lyDo='Đơn của sinh viên khác',
        )
        self.login_as(self.student)

        response = self.client.get(reverse('class_ops:thong_bao_tong_quan'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['class_ops_announcement_count'], 1)
        self.assertEqual(response.context['class_ops_absence_count'], 0)
        self.assertEqual(response.context['class_ops_notification_total'], 1)
        self.assertContains(response, '1 thông báo chưa xem')
        self.assertNotContains(response, 'đơn xin vắng chưa xem')
        self.assertNotContains(response, 'đơn của bạn · đã xem')
        lop = response.context['ds_lop'].get(pk=self.course_one.pk)
        self.assertEqual(lop.so_don_vang, 1)
        self.assertEqual(lop.so_don_vang_cho_duyet, 1)
        self.assertEqual(lop.so_don_vang_chua_xem, 0)

    def test_opening_course_marks_visible_activity_as_seen(self):
        ThamGiaLop.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            trangThai='da_duyet',
        )
        notice = ThongBao.objects.create(
            maLopHocPhan=self.course_one,
            nguoiDang=self.teacher_profile,
            tieuDe='Thông báo cần xem',
            noiDung='Nội dung.',
        )
        own_request = YeuCauVangMat.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            ngayVang=date(2026, 12, 12),
            lyDo='Đơn của tôi',
        )
        other_request = YeuCauVangMat.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.other_student_profile,
            ngayVang=date(2026, 12, 13),
            lyDo='Đơn của sinh viên khác',
        )
        self.login_as(self.student)
        class_url = reverse(
            'class_ops:thong_bao_lop',
            kwargs={'ma_lop_hoc_phan': self.course_one.pk},
        )

        before_open = self.client.get(reverse('class_ops:thong_bao_tong_quan'))
        self.assertEqual(before_open.context['class_ops_announcement_count'], 1)
        self.assertEqual(before_open.context['class_ops_absence_count'], 0)

        opened = self.client.get(class_url)

        self.assertContains(
            opened,
            'Đã đánh dấu 1 thông báo là đã xem.',
        )
        self.assertEqual(opened.context['class_ops_notification_total'], 0)
        self.assertTrue(ThongBaoDaDoc.objects.filter(
            maTaiKhoan=self.student,
            maThongBao=notice,
        ).exists())
        self.assertFalse(YeuCauVangMatDaXem.objects.filter(
            maTaiKhoan=self.student,
            maYeuCau=own_request,
        ).exists())
        self.assertFalse(YeuCauVangMatDaXem.objects.filter(
            maTaiKhoan=self.student,
            maYeuCau=other_request,
        ).exists())

        after_open = self.client.get(reverse('class_ops:thong_bao_tong_quan'))
        self.assertEqual(after_open.context['class_ops_notification_total'], 0)
        self.assertNotContains(after_open, 'thông báo chưa xem')
        self.assertNotContains(after_open, 'thông báo · đã xem')
        self.assertEqual(
            after_open.context['ds_lop'].get(pk=self.course_one.pk).so_thong_bao_chua_doc,
            0,
        )

    def test_student_absence_status_changes_do_not_affect_notification_counts(self):
        ThamGiaLop.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            trangThai='da_duyet',
        )
        request = YeuCauVangMat.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            ngayVang=date(2026, 12, 12),
            lyDo='Đơn cần phản hồi',
        )
        self.login_as(self.student)
        class_url = reverse(
            'class_ops:thong_bao_lop',
            kwargs={'ma_lop_hoc_phan': self.course_one.pk},
        )

        self.client.get(class_url)
        request.trangThai = 'chap_nhan'
        request.save(update_fields=['trangThai'])

        changed = self.client.get(reverse('class_ops:thong_bao_tong_quan'))

        self.assertEqual(changed.context['class_ops_absence_count'], 0)
        self.client.get(class_url)
        self.assertFalse(YeuCauVangMatDaXem.objects.filter(
            maTaiKhoan=self.student,
            maYeuCau=request,
        ).exists())
        self.assertEqual(
            self.client.get(reverse('class_ops:thong_bao_tong_quan'))
            .context['class_ops_absence_count'],
            0,
        )

    def test_teacher_marks_class_absence_requests_as_seen(self):
        YeuCauVangMat.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            ngayVang=date(2026, 12, 12),
            lyDo='Đơn cần giảng viên xem',
        )
        YeuCauVangMat.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.other_student_profile,
            ngayVang=date(2026, 12, 13),
            lyDo='Đơn đã xử lý',
            trangThai='chap_nhan',
        )
        self.login_as(self.teacher)

        before_open = self.client.get(reverse('class_ops:thong_bao_tong_quan'))
        self.assertEqual(before_open.context['class_ops_absence_count'], 1)
        opened = self.client.get(reverse(
            'class_ops:thong_bao_lop',
            kwargs={'ma_lop_hoc_phan': self.course_one.pk},
        ))

        self.assertContains(opened, 'Đã đánh dấu 1 đơn xin vắng chờ duyệt là đã xem.')
        self.assertNotContains(opened, 'thông báo · đã xem')
        self.assertContains(opened, 'bg-warning-subtle text-warning-emphasis')
        self.assertNotContains(opened, 'Đơn đã xử lý')
        self.assertContains(opened, 'Đơn cần giảng viên xem')
        self.assertContains(opened, 'Đơn xin vắng đã duyệt')
        self.assertContains(opened, 'SV002')
        self.assertEqual(opened.context['class_ops_notification_total'], 0)
        self.assertTrue(YeuCauVangMatDaXem.objects.filter(
            maTaiKhoan=self.teacher,
            maYeuCau__maLopHocPhan=self.course_one,
        ).exists())

    def test_teacher_without_pending_absences_does_not_see_absence_panel(self):
        notice = ThongBao.objects.create(
            maLopHocPhan=self.course_one,
            nguoiDang=self.teacher_profile,
            tieuDe='Thông báo của giảng viên',
            noiDung='Nội dung.',
        )
        YeuCauVangMat.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            ngayVang=date(2026, 12, 12),
            lyDo='Đơn đã được xử lý',
            trangThai='chap_nhan',
        )
        self.login_as(self.teacher)

        response = self.client.get(reverse(
            'class_ops:thong_bao_lop',
            kwargs={'ma_lop_hoc_phan': self.course_one.pk},
        ))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Đơn xin vắng chờ duyệt')
        self.assertNotContains(response, 'Đơn đã được xử lý')
        self.assertNotContains(response, 'thông báo · đã xem')
        self.assertEqual(response.context['class_ops_notification_total'], 0)
        self.assertFalse(ThongBaoDaDoc.objects.filter(
            maTaiKhoan=self.teacher,
            maThongBao=notice,
        ).exists())

    def test_teacher_approved_absences_show_two_latest_with_expand_control(self):
        third_student = self.create_account(
            'sinh_vien',
            'third-student@example.edu',
            'SV003',
            'Sinh viên C',
        )
        third_student_profile = HoSoSinhVien.objects.get(maTaiKhoan=third_student)
        latest_approval = timezone.now().replace(second=0, microsecond=0)
        approvals = [
            YeuCauVangMat.objects.create(
                maLopHocPhan=self.course_one,
                maSinhVien=profile,
                ngayVang=date(2026, 12, 12 + index),
                lyDo=f'Đơn đã xử lý {index}',
                trangThai='chap_nhan',
                nguoiDuyet=self.teacher_profile,
                ngayDuyet=latest_approval - timedelta(hours=index),
            )
            for index, profile in enumerate([
                self.student_profile,
                self.other_student_profile,
                third_student_profile,
            ])
        ]
        self.login_as(self.teacher)
        class_url = reverse(
            'class_ops:thong_bao_lop',
            kwargs={'ma_lop_hoc_phan': self.course_one.pk},
        )

        recent = self.client.get(class_url)

        self.assertEqual(
            [item.pk for item in recent.context['ds_yeu_cau_vang_da_duyet']],
            [approvals[0].pk, approvals[1].pk],
        )
        self.assertEqual(recent.context['so_don_vang_da_duyet'], 3)
        self.assertContains(recent, 'Xem thêm 1 đơn')
        self.assertNotContains(recent, 'SV003')
        expected_timestamp = timezone.localtime(latest_approval).strftime('%d/%m/%Y %H:%M')
        self.assertContains(recent, expected_timestamp)

        expanded = self.client.get(f'{class_url}?xem_them_da_duyet=1')

        self.assertEqual(
            [item.pk for item in expanded.context['ds_yeu_cau_vang_da_duyet']],
            [item.pk for item in approvals],
        )
        self.assertContains(expanded, 'SV003')
        self.assertContains(expanded, 'Thu gọn danh sách')

    def test_teacher_does_not_track_their_own_announcements_as_unread(self):
        ThamGiaLop.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            trangThai='da_duyet',
        )
        self.login_as(self.teacher)
        class_url = reverse(
            'class_ops:thong_bao_lop',
            kwargs={'ma_lop_hoc_phan': self.course_one.pk},
        )

        posted = self.client.post(class_url, {
            'tieu_de': 'Thông báo của tôi',
            'noi_dung': 'Nội dung thông báo.',
        }, follow=True)

        notice = ThongBao.objects.get(tieuDe='Thông báo của tôi')
        self.assertEqual(posted.status_code, 200)
        self.assertFalse(ThongBaoDaDoc.objects.filter(
            maTaiKhoan=self.teacher,
            maThongBao=notice,
        ).exists())
        self.assertEqual(
            self.client.get(reverse('class_ops:thong_bao_tong_quan'))
            .context['class_ops_announcement_count'],
            0,
        )

        self.login_as(self.student)
        student_landing = self.client.get(reverse('class_ops:thong_bao_tong_quan'))
        self.assertEqual(student_landing.context['class_ops_announcement_count'], 1)

    def test_read_state_is_per_user_and_new_announcements_remain_unread(self):
        ThamGiaLop.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            trangThai='da_duyet',
        )
        ThamGiaLop.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.other_student_profile,
            trangThai='da_duyet',
        )
        ThongBao.objects.create(
            maLopHocPhan=self.course_one,
            nguoiDang=self.teacher_profile,
            tieuDe='Thông báo cũ',
            noiDung='Nội dung.',
        )
        class_url = reverse(
            'class_ops:thong_bao_lop',
            kwargs={'ma_lop_hoc_phan': self.course_one.pk},
        )
        landing_url = reverse('class_ops:thong_bao_tong_quan')
        self.login_as(self.student)
        self.client.get(class_url)

        ThongBao.objects.create(
            maLopHocPhan=self.course_one,
            nguoiDang=self.teacher_profile,
            tieuDe='Thông báo mới',
            noiDung='Nội dung mới.',
        )
        student_landing = self.client.get(landing_url)
        self.assertEqual(student_landing.context['class_ops_announcement_count'], 1)

        self.login_as(self.other_student)
        other_student_landing = self.client.get(landing_url)
        self.assertEqual(other_student_landing.context['class_ops_announcement_count'], 2)

    def test_teacher_posts_notice_to_the_selected_course(self):
        self.login_as(self.teacher)
        selected_url = reverse(
            'class_ops:thong_bao_lop',
            kwargs={'ma_lop_hoc_phan': self.course_two.pk},
        )
        page = self.client.get(selected_url)
        self.assertContains(page, self.course_two.tenLopHocPhan)

        response = self.client.post(selected_url, {
            'tieu_de': 'Lịch kiểm tra',
            'noi_dung': 'Kiểm tra vào tuần tới.',
        })

        self.assertRedirects(response, selected_url)
        notice = ThongBao.objects.get(tieuDe='Lịch kiểm tra')
        self.assertEqual(notice.maLopHocPhan, self.course_two)
        self.assertEqual(notice.nguoiDang, self.teacher_profile)

    def test_teacher_views_absence_requests_for_the_selected_course(self):
        ThamGiaLop.objects.create(
            maLopHocPhan=self.course_two,
            maSinhVien=self.student_profile,
            trangThai='da_duyet',
        )
        YeuCauVangMat.objects.create(
            maLopHocPhan=self.course_two,
            maSinhVien=self.student_profile,
            ngayVang=date(2026, 12, 12),
            lyDo='Xin vắng trong lớp được chọn',
        )
        self.login_as(self.teacher)

        response = self.client.get(reverse(
            'class_ops:thong_bao_lop',
            kwargs={'ma_lop_hoc_phan': self.course_two.pk},
        ))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Xin vắng trong lớp được chọn')
        self.assertContains(response, self.student_profile.maSinhVien)

    def test_student_sees_only_own_absence_requests_in_selected_course(self):
        today = timezone.localdate()
        ThamGiaLop.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            trangThai='da_duyet',
        )
        ThongBao.objects.create(
            maLopHocPhan=self.course_one,
            nguoiDang=self.teacher_profile,
            tieuDe='Lịch học tuần này',
            noiDung='Nội dung thông báo.',
        )
        YeuCauVangMat.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            ngayVang=today + timedelta(days=1),
            lyDo='Lý do của tôi',
        )
        YeuCauVangMat.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.other_student_profile,
            ngayVang=today + timedelta(days=2),
            lyDo='Lý do của sinh viên khác',
        )
        self.login_as(self.student)

        response = self.client.get(reverse(
            'class_ops:thong_bao_lop',
            kwargs={'ma_lop_hoc_phan': self.course_one.pk},
        ))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'min="{today.isoformat()}"')
        self.assertContains(response, 'Lịch học tuần này')
        self.assertContains(response, 'Lý do của tôi')
        self.assertNotContains(response, 'Lý do của sinh viên khác')
        self.assertContains(response, reverse(
            'class_ops:gui_xin_vang',
            kwargs={'ma_lop_hoc_phan': self.course_one.pk},
        ))

        leave_url = reverse(
            'class_ops:gui_xin_vang',
            kwargs={'ma_lop_hoc_phan': self.course_one.pk},
        )
        submitted = self.client.post(leave_url, {
            'ngay_vang': today.isoformat(),
            'ly_do': 'Xin vắng buổi học sau.',
        })
        self.assertRedirects(
            submitted,
            reverse(
                'class_ops:thong_bao_lop',
                kwargs={'ma_lop_hoc_phan': self.course_one.pk},
            ),
        )
        self.assertTrue(YeuCauVangMat.objects.filter(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            ngayVang=today,
        ).exists())

    def test_student_cannot_submit_absence_for_a_past_date(self):
        ThamGiaLop.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            trangThai='da_duyet',
        )
        self.login_as(self.student)
        yesterday = timezone.localdate() - timedelta(days=1)
        leave_url = reverse(
            'class_ops:gui_xin_vang',
            kwargs={'ma_lop_hoc_phan': self.course_one.pk},
        )

        response = self.client.post(leave_url, {
            'ngay_vang': yesterday.isoformat(),
            'ly_do': 'Không được phép gửi đơn cho ngày đã qua.',
        })

        self.assertRedirects(
            response,
            reverse(
                'class_ops:thong_bao_lop',
                kwargs={'ma_lop_hoc_phan': self.course_one.pk},
            ),
        )
        self.assertFalse(YeuCauVangMat.objects.filter(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            ngayVang=yesterday,
        ).exists())

    def test_student_absence_history_shows_three_latest_and_can_expand(self):
        ThamGiaLop.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            trangThai='da_duyet',
        )
        requests = [
            YeuCauVangMat.objects.create(
                maLopHocPhan=self.course_one,
                maSinhVien=self.student_profile,
                ngayVang=timezone.localdate() + timedelta(days=days),
                lyDo=f'Lý do {index}',
            )
            for index, days in enumerate([15, 17, 12, 22, 10])
        ]
        self.login_as(self.student)
        class_url = reverse(
            'class_ops:thong_bao_lop',
            kwargs={'ma_lop_hoc_phan': self.course_one.pk},
        )

        recent = self.client.get(class_url)

        self.assertEqual(recent.context['so_don_vang_hien_thi'], 5)
        self.assertEqual(
            [item.pk for item in recent.context['ds_yeu_cau_vang']],
            [item.pk for item in reversed(requests[2:])],
        )
        self.assertContains(recent, 'Xem thêm 2 đơn')
        self.assertContains(recent, 'Lý do 4')
        self.assertNotContains(recent, 'Lý do 1')

        expanded = self.client.get(f'{class_url}?xem_them_don_vang=1')

        self.assertEqual(
            [item.pk for item in expanded.context['ds_yeu_cau_vang']],
            [item.pk for item in reversed(requests)],
        )
        self.assertContains(expanded, 'Lý do 1')
        self.assertContains(expanded, 'Thu gọn danh sách')

    def test_duplicate_absence_submission_shows_readable_danger_alert(self):
        ThamGiaLop.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            trangThai='da_duyet',
        )
        duplicate_date = timezone.localdate() + timedelta(days=2)
        YeuCauVangMat.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            ngayVang=duplicate_date,
            lyDo='Đơn đã tồn tại',
        )
        self.login_as(self.student)
        leave_url = reverse(
            'class_ops:gui_xin_vang',
            kwargs={'ma_lop_hoc_phan': self.course_one.pk},
        )

        response = self.client.post(leave_url, {
            'ngay_vang': duplicate_date.isoformat(),
            'ly_do': 'Gửi lại cùng ngày.',
        }, follow=True)

        self.assertContains(
            response,
            f'Bạn đã gửi đơn xin vắng cho ngày {duplicate_date} trong lớp này rồi.',
        )
        self.assertContains(response, 'alert-danger')
        self.assertNotContains(response, "['")
        self.assertEqual(
            YeuCauVangMat.objects.filter(
                maLopHocPhan=self.course_one,
                maSinhVien=self.student_profile,
                ngayVang=duplicate_date,
            ).count(),
            1,
        )

    def test_student_cannot_open_an_unapproved_course(self):
        self.login_as(self.student)

        response = self.client.get(reverse(
            'class_ops:thong_bao_lop',
            kwargs={'ma_lop_hoc_phan': self.course_one.pk},
        ))

        self.assertEqual(response.status_code, 403)

    def test_teacher_cannot_open_another_teachers_course(self):
        self.login_as(self.teacher)

        response = self.client.get(reverse(
            'class_ops:thong_bao_lop',
            kwargs={'ma_lop_hoc_phan': self.other_course.pk},
        ))

        self.assertEqual(response.status_code, 403)

    def test_user_without_courses_sees_an_empty_picker(self):
        teacher_without_courses = self.create_account(
            'giang_vien',
            'teacher-empty@example.edu',
            'GV003',
            'Giảng viên chưa có lớp',
        )
        self.login_as(teacher_without_courses)

        response = self.client.get(reverse('class_ops:thong_bao_tong_quan'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Bạn chưa được phân công phụ trách lớp học phần nào.')

    def test_teacher_selects_course_before_seeing_its_groups(self):
        group_one = NhomHocTap.objects.create(
            maLopHocPhan=self.course_one,
            tenNhom='Nhóm lớp một',
        )
        NhomHocTap.objects.create(
            maLopHocPhan=self.course_two,
            tenNhom='Nhóm lớp hai',
        )
        ThanhVienNhom.objects.create(
            maNhom=group_one,
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
        )
        self.login_as(self.teacher)

        response = self.client.get(reverse('class_ops:danh_gia_tong_quan'))

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context['lop_hien_tai'])
        self.assertIsNone(response.context['nhom'])
        self.assertContains(response, self.course_one.kyHieuLop)
        self.assertContains(response, self.course_two.kyHieuLop)

        response = self.client.get(
            reverse('class_ops:danh_gia_tong_quan'),
            {'ma_lop_hoc_phan': self.course_one.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['lop_hien_tai'], self.course_one)
        self.assertEqual(list(response.context['ds_nhom']), [group_one])
        self.assertIsNone(response.context['nhom'])

        response = self.client.get(
            reverse('class_ops:danh_gia_tong_quan'),
            {'ma_lop_hoc_phan': self.course_one.pk, 'ma_nhom': group_one.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['nhom'], group_one)
        self.assertContains(response, 'Minh chứng đã nộp (0)')
        self.assertContains(response, 'Nhiệm vụ được giao (0)')
        self.assertContains(response, 'name="diem"')

    def test_student_only_sees_their_group_in_an_approved_course(self):
        ThamGiaLop.objects.create(
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
            trangThai='da_duyet',
        )
        group_mine = NhomHocTap.objects.create(
            maLopHocPhan=self.course_one,
            tenNhom='Nhóm của tôi',
        )
        group_other = NhomHocTap.objects.create(
            maLopHocPhan=self.course_one,
            tenNhom='Nhóm sinh viên khác',
        )
        ThanhVienNhom.objects.create(
            maNhom=group_mine,
            maLopHocPhan=self.course_one,
            maSinhVien=self.student_profile,
        )
        ThanhVienNhom.objects.create(
            maNhom=group_mine,
            maLopHocPhan=self.course_one,
            maSinhVien=self.other_student_profile,
        )
        third_student = self.create_account(
            'sinh_vien',
            'third-student@example.edu',
            'SV003',
            'Sinh viên C',
        )
        ThanhVienNhom.objects.create(
            maNhom=group_other,
            maLopHocPhan=self.course_one,
            maSinhVien=HoSoSinhVien.objects.get(maTaiKhoan=third_student),
        )
        ThamGiaLop.objects.create(
            maLopHocPhan=self.course_two,
            maSinhVien=self.student_profile,
            trangThai='cho_duyet',
        )
        self.login_as(self.student)

        response = self.client.get(reverse('class_ops:danh_gia_tong_quan'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.course_one.kyHieuLop)
        self.assertNotContains(response, self.course_two.kyHieuLop)

        response = self.client.get(
            reverse('class_ops:danh_gia_tong_quan'),
            {'ma_lop_hoc_phan': self.course_one.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['ds_nhom']), [group_mine])
        self.assertEqual(response.context['nhom'], group_mine)
        self.assertEqual(len(response.context['bang_danh_gia']), 1)
        self.assertEqual(
            response.context['bang_danh_gia'][0]['tai_khoan'],
            self.student,
        )
        self.assertContains(response, group_mine.tenNhom)
        self.assertNotContains(response, self.other_student.hoTen)
        self.assertContains(response, 'Đánh giá cá nhân của bạn')
        self.assertNotContains(response, '2. Chọn nhóm học tập')

        response = self.client.get(
            reverse('class_ops:danh_gia_nhom', kwargs={'ma_nhom': group_other.pk}),
        )
        self.assertEqual(response.status_code, 404)

        response = self.client.get(
            reverse('class_ops:danh_gia_nhom', kwargs={'ma_nhom': group_mine.pk}),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['nhom'], group_mine)

        response = self.client.get(
            reverse('class_ops:danh_gia_tong_quan'),
            {'ma_lop_hoc_phan': 'not-a-number'},
        )
        self.assertEqual(response.status_code, 404)
