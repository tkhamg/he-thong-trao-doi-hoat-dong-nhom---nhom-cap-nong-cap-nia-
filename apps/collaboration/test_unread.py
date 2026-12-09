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
    TaiLieu,
    ThamGiaLop,
    ThanhVienNhom,
    TinNhan,
)


class CollaborationUnreadTests(TestCase):
    def setUp(self):
        self.semester = HocKy.objects.create(
            tenHocKy="HK1 2026-2027",
            ngayBatDau=date(2026, 9, 1),
            ngayKetThuc=date(2027, 1, 31),
        )
        self.teacher = self.create_account("giang_vien", "teacher@example.edu", "GV001")
        self.teacher_profile = HoSoGiangVien.objects.get(maTaiKhoan=self.teacher)
        self.student = self.create_account("sinh_vien", "student@example.edu", "SV001")
        self.student_profile = HoSoSinhVien.objects.get(maTaiKhoan=self.student)
        self.other_student = self.create_account(
            "sinh_vien",
            "other-student@example.edu",
            "SV002",
        )
        self.course = LopHocPhan.objects.create(
            kyHieuLop="CS101-A1",
            tenLopHocPhan="Lập trình cơ bản",
            maHocKy=self.semester,
            maGiangVien=self.teacher_profile,
            maThamGiaBam="CS101A1",
        )
        self.group = NhomHocTap.objects.create(
            maLopHocPhan=self.course,
            tenNhom="Nhóm Alpha",
        )
        ThanhVienNhom.objects.create(
            maNhom=self.group,
            maLopHocPhan=self.course,
            maSinhVien=self.student_profile,
        )
        ThamGiaLop.objects.create(
            maLopHocPhan=self.course,
            maSinhVien=self.student_profile,
            trangThai="da_duyet",
        )
        self.login_as(self.student)

    def create_account(self, role, email, identity):
        account = TaiKhoan.objects.create(
            email=email,
            matKhauBam="unused",
            hoTen=identity,
            vaiTro=role,
        )
        if role == "giang_vien":
            HoSoGiangVien.objects.create(
                maTaiKhoan=account,
                maGiangVien=identity,
            )
        else:
            HoSoSinhVien.objects.create(
                maTaiKhoan=account,
                maSinhVien=identity,
            )
        return account

    def login_as(self, account):
        session_record = PhienDangNhap.objects.create(
            maTaiKhoan=account,
            maBamPhien=uuid.uuid4().hex,
            hetHan=timezone.now() + timedelta(hours=2),
        )
        session = self.client.session
        session["ma_phien"] = session_record.maPhien
        session.save()

    def test_home_and_nav_show_unread_messages_and_documents_per_room(self):
        TinNhan.objects.create(
            maNhom=self.group,
            nguoiGui=self.other_student,
            noiDung="Tin nhắn mới trong nhóm Alpha",
        )
        TinNhan.objects.create(
            maNhom=self.group,
            nguoiGui=self.student,
            noiDung="Tin của chính tôi",
        )
        TaiLieu.objects.create(
            maNhom=self.group,
            nguoiTaiLen=self.other_student,
            tenTep="Slide tuần 1",
            khoaLuuTru="https://example.edu/slide-1",
            dungLuong=1,
            loaiTep="link",
        )

        response = self.client.get(reverse("collaboration:index"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["ds_nhom"][0].tin_nhan_moi, 1)
        self.assertEqual(response.context["ds_nhom"][0].tai_lieu_moi, 1)
        self.assertContains(response, "1 tin nhắn mới")
        self.assertContains(response, "1 tài liệu mới")
        self.assertContains(response, 'id="collaboration-unread-badge"')
        self.assertContains(response, "2 nội dung mới")

    def test_opening_each_tab_marks_only_that_content_as_read(self):
        TinNhan.objects.create(
            maNhom=self.group,
            nguoiGui=self.other_student,
            noiDung="Tin cần đọc",
        )
        TaiLieu.objects.create(
            maNhom=self.group,
            nguoiTaiLen=self.other_student,
            tenTep="Tài liệu mới",
            khoaLuuTru="https://example.edu/document",
            dungLuong=1,
            loaiTep="link",
        )
        room_url = reverse(
            "collaboration:room",
            args=["NHOM_HOC_TAP", self.group.maNhom],
        )

        room = self.client.get(room_url)

        self.assertEqual(room.status_code, 200)
        self.assertEqual(room.context["room_unread_messages"], 0)
        self.assertEqual(room.context["room_unread_documents"], 1)
        self.assertContains(room, 'data-room-unread="files"')

        summary = self.client.get(reverse("collaboration:unread_summary")).json()
        self.assertEqual(summary["tin_nhan_moi"], 0)
        self.assertEqual(summary["tai_lieu_moi"], 1)

        marked = self.client.post(
            reverse(
                "collaboration:mark_room_read",
                args=["NHOM_HOC_TAP", self.group.maNhom],
            ),
            {"tab": "files"},
        )

        self.assertEqual(marked.status_code, 200)
        summary = self.client.get(reverse("collaboration:unread_summary")).json()
        self.assertEqual(summary["tong_noi_dung_moi"], 0)

    def test_course_activity_is_attributed_to_the_course_room(self):
        course_channel = NhomHocTap.objects.create(
            maLopHocPhan=self.course,
            tenNhom="Kênh chung lớp học phần",
        )
        TinNhan.objects.create(
            maNhom=course_channel,
            nguoiGui=self.other_student,
            noiDung="Tin nhắn chung lớp",
        )
        TaiLieu.objects.create(
            maLopHocPhan=self.course,
            nguoiTaiLen=self.other_student,
            tenTep="Đề cương học phần",
            khoaLuuTru="https://example.edu/syllabus",
            dungLuong=1,
            loaiTep="link",
        )

        response = self.client.get(reverse("collaboration:index"))

        self.assertEqual(response.status_code, 200)
        course = response.context["ds_lop"][0]
        self.assertEqual(course.tin_nhan_moi, 1)
        self.assertEqual(course.tai_lieu_moi, 1)
        self.assertEqual(response.context["ds_nhom"][0].tin_nhan_moi, 0)
        self.assertEqual(response.context["ds_nhom"][0].tai_lieu_moi, 0)

        room_response = self.client.get(reverse(
            "collaboration:room",
            args=["LOP_HOC_PHAN", self.course.maLopHocPhan],
        ))

        self.assertEqual(room_response.status_code, 200)
        summary = self.client.get(reverse("collaboration:unread_summary")).json()
        self.assertEqual(summary["tin_nhan_moi"], 0)
        self.assertEqual(summary["tai_lieu_moi"], 1)
