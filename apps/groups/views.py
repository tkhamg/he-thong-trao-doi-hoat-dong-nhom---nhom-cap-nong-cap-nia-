from datetime import timedelta
from django.utils import timezone
from django.shortcuts import render, get_object_or_404, redirect
from django.views import View
from django.db import transaction, IntegrityError
from django.contrib import messages
from core.mixins import ActiveSessionMixin
from core.models import (
    TaiKhoan, PhienDangNhap, HoSoSinhVien, LopHocPhan, ThamGiaLop,
    NhomHocTap, ThanhVienNhom,
    BangCongViec, CotCongViec, PhanCongNhiemVu
)

class GroupsIndexView(ActiveSessionMixin, View):
    """Điều hướng từ menu thanh bên (/groups/) tới danh sách nhóm của lớp học phần"""
    def get(self, request):
        user_id = request.session.get('ma_tai_khoan')
        vai_tro = request.session.get('vai_tro')

        if vai_tro == 'giang_vien':
            lop = LopHocPhan.objects.filter(maGiangVien_id=user_id).first()
        else:
            tham_gia = ThamGiaLop.objects.filter(
                maSinhVien_id=user_id, trangThai='da_duyet'
            ).select_related('maLopHocPhan').first()
            lop = tham_gia.maLopHocPhan if tham_gia else None

        if not lop:
            lop = LopHocPhan.objects.first()

        if lop:
            return redirect('groups:danh_sach_nhom', ma_lop=lop.maLopHocPhan)

        messages.warning(request, "Hiện chưa có lớp học phần nào để hiển thị nhóm học tập.")
        return redirect('/')

class DanhSachNhomView(ActiveSessionMixin, View):
    """MOD-03-02: Hiển thị danh sách nhóm học tập trong lớp (Màn hình 6)"""
    def get(self, request, ma_lop):
        lop = get_object_or_404(LopHocPhan, pk=ma_lop)
        user_id = request.session.get('ma_tai_khoan')
        vai_tro = request.session.get('vai_tro')

        la_gv_phu_trach = (vai_tro == 'giang_vien' and lop.maGiangVien_id == user_id)
        la_sv_da_duyet = ThamGiaLop.objects.filter(
            maLopHocPhan=lop, maSinhVien_id=user_id, trangThai='da_duyet'
        ).exists()

        if not (la_gv_phu_trach or la_sv_da_duyet):
            messages.error(request, "Bạn chưa được duyệt tham gia lớp học phần này.")
            return redirect('/')

        tu_khoa = request.GET.get('q', '').strip()
        trang_thai = request.GET.get('trang_thai', 'dang_mo')

        ds_nhom = NhomHocTap.objects.filter(maLopHocPhan=lop)
        if tu_khoa:
            ds_nhom = ds_nhom.filter(tenNhom__icontains=tu_khoa)
        if trang_thai == 'dang_mo':
            ds_nhom = ds_nhom.filter(luuTru=False)
        elif trang_thai == 'luu_tru':
            ds_nhom = ds_nhom.filter(luuTru=True)

        nhom_da_tham_gia = set()
        if vai_tro == 'sinh_vien':
            nhom_da_tham_gia = set(
                ThanhVienNhom.objects.filter(
                    maLopHocPhan=lop, maSinhVien_id=user_id
                ).values_list('maNhom_id', flat=True)
            )

        return render(request, 'groups/danh_sach_nhom.html', {
            'lop': lop,
            'ds_nhom': ds_nhom,
            'la_gv_phu_trach': la_gv_phu_trach,
            'nhom_da_tham_gia': nhom_da_tham_gia,
            'tu_khoa': tu_khoa,
            'trang_thai': trang_thai,
        })


class TaoNhomView(ActiveSessionMixin, View):
    """MOD-03-01: Giảng viên tạo nhóm + tự động khởi tạo Bảng Kanban mặc định"""
    def post(self, request, ma_lop):
        lop = get_object_or_404(LopHocPhan, pk=ma_lop)
        user_id = request.session.get('ma_tai_khoan')

        if request.session.get('vai_tro') != 'giang_vien' or lop.maGiangVien_id != user_id:
            messages.error(request, "Chỉ giảng viên phụ trách lớp mới được tạo nhóm.")
            return redirect('groups:danh_sach_nhom', ma_lop=ma_lop)

        ten_nhom = request.POST.get('ten_nhom', '').strip()
        if not ten_nhom:
            messages.error(request, "Tên nhóm không được để trống.")
            return redirect('groups:danh_sach_nhom', ma_lop=ma_lop)

        try:
            with transaction.atomic():
                nhom = NhomHocTap.objects.create(
                    maLopHocPhan=lop,
                    tenNhom=ten_nhom,
                    luuTru=False
                )
                bang = BangCongViec.objects.create(
                    maNhom=nhom,
                    tenBang=f"Bảng công việc - {nhom.tenNhom}"
                )
                CotCongViec.objects.bulk_create([
                    CotCongViec(maBang=bang, tenCot="Cần làm", thuTu=0),
                    CotCongViec(maBang=bang, tenCot="Đang làm", thuTu=1),
                    CotCongViec(maBang=bang, tenCot="Hoàn thành", thuTu=2),
                ])
            messages.success(request, f"Đã tạo '{nhom.tenNhom}' và khởi tạo bảng Kanban.")
        except IntegrityError:
            messages.error(request, "Tên nhóm đã tồn tại trong lớp học phần này.")

        return redirect('groups:danh_sach_nhom', ma_lop=ma_lop)


class ThamGiaNhomView(ActiveSessionMixin, View):
    """MOD-03-03: Sinh viên tự tham gia nhóm thuộc lớp đã được duyệt"""
    def post(self, request, ma_nhom):
        nhom = get_object_or_404(NhomHocTap, pk=ma_nhom)
        user_id = request.session.get('ma_tai_khoan')

        if nhom.luuTru:
            messages.error(request, "Nhóm đã lưu trữ, không thể tham gia mới.")
            return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)

        tham_gia_lop = ThamGiaLop.objects.filter(
            maLopHocPhan_id=nhom.maLopHocPhan_id,
            maSinhVien_id=user_id,
            trangThai='da_duyet'
        ).first()
        if not tham_gia_lop:
            messages.error(request, "Bạn chưa được duyệt vào lớp học phần này.")
            return redirect('/')

        _, created = ThanhVienNhom.objects.get_or_create(
            maNhom=nhom,
            maSinhVien_id=user_id,
            defaults={
                'maLopHocPhan_id': nhom.maLopHocPhan_id,
                'trangThaiLop': 'da_duyet'
            }
        )
        if created:
            messages.success(request, f"Bạn đã tham gia {nhom.tenNhom}.")
        else:
            messages.info(request, "Bạn đã là thành viên của nhóm này.")

        return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)


class QuanLyThanhVienView(ActiveSessionMixin, View):
    """MOD-03-04: Giảng viên xem và thêm sinh viên đã duyệt vào nhóm (Màn hình 9)"""
    def get(self, request, ma_nhom):
        nhom = get_object_or_404(NhomHocTap, pk=ma_nhom)
        user_id = request.session.get('ma_tai_khoan')
        if nhom.maLopHocPhan.maGiangVien_id != user_id:
            messages.error(request, "Chỉ giảng viên phụ trách mới được quản lý thành viên nhóm.")
            return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)

        thanh_vien = ThanhVienNhom.objects.filter(maNhom=nhom).select_related('maSinhVien__maTaiKhoan')
        da_trong_nhom_ids = thanh_vien.values_list('maSinhVien_id', flat=True)

        sv_kha_dung = ThamGiaLop.objects.filter(
            maLopHocPhan=nhom.maLopHocPhan, trangThai='da_duyet'
        ).exclude(maSinhVien_id__in=da_trong_nhom_ids).select_related('maSinhVien__maTaiKhoan')

        return render(request, 'groups/quan_ly_thanh_vien.html', {
            'nhom': nhom,
            'thanh_vien': thanh_vien,
            'sv_kha_dung': sv_kha_dung,
        })

    def post(self, request, ma_nhom):
        nhom = get_object_or_404(NhomHocTap, pk=ma_nhom)
        user_id = request.session.get('ma_tai_khoan')
        if nhom.maLopHocPhan.maGiangVien_id != user_id:
            messages.error(request, "Không có quyền thao tác.")
            return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)

        ma_sv = request.POST.get('ma_sv')
        if ma_sv and not nhom.luuTru:
            hop_le = ThamGiaLop.objects.filter(
                maLopHocPhan=nhom.maLopHocPhan, maSinhVien_id=ma_sv, trangThai='da_duyet'
            ).exists()
            if hop_le:
                ThanhVienNhom.objects.get_or_create(
                    maNhom=nhom,
                    maSinhVien_id=ma_sv,
                    defaults={'maLopHocPhan': nhom.maLopHocPhan, 'trangThaiLop': 'da_duyet'}
                )
                messages.success(request, "Đã thêm sinh viên vào nhóm.")
        return redirect('groups:quan_ly_thanh_vien', ma_nhom=ma_nhom)


class GoThanhVienView(ActiveSessionMixin, View):
    """MOD-03-05: Gỡ SV khỏi nhóm - Thu hồi phân công nhiệm vụ trước trong 1 transaction"""
    def post(self, request, ma_nhom, ma_sv):
        nhom = get_object_or_404(NhomHocTap, pk=ma_nhom)
        user_id = request.session.get('ma_tai_khoan')
        if nhom.maLopHocPhan.maGiangVien_id != user_id:
            messages.error(request, "Không có quyền thao tác.")
            return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)

        with transaction.atomic():
            PhanCongNhiemVu.objects.filter(maNhom=nhom, maSinhVien_id=ma_sv).delete()
            ThanhVienNhom.objects.filter(maNhom=nhom, maSinhVien_id=ma_sv).delete()

        messages.success(request, "Đã gỡ sinh viên khỏi nhóm và thu hồi các phân công liên quan.")
        return redirect('groups:quan_ly_thanh_vien', ma_nhom=ma_nhom)


class LuuTruNhomView(ActiveSessionMixin, View):
    """MOD-03-06: Giảng viên lưu trữ nhóm khi kết thúc hoạt động"""
    def post(self, request, ma_nhom):
        nhom = get_object_or_404(NhomHocTap, pk=ma_nhom)
        user_id = request.session.get('ma_tai_khoan')
        if nhom.maLopHocPhan.maGiangVien_id != user_id:
            messages.error(request, "Không có quyền thao tác.")
            return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)

        nhom.luuTru = True
        nhom.save(update_fields=['luuTru'])
        messages.success(request, f"Đã chuyển '{nhom.tenNhom}' sang trạng thái lưu trữ.")
        return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)