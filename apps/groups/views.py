from django.shortcuts import render, get_object_or_404, redirect
from django.views import View
from django.db import transaction, IntegrityError
from django.contrib import messages
from core.mixins import ActiveSessionMixin
from core.models import (
    TaiKhoan, PhienDangNhap,
    HoSoGiangVien, HoSoSinhVien, LopHocPhan, ThamGiaLop,
    NhomHocTap, ThanhVienNhom,
    BangCongViec, CotCongViec, PhanCongNhiemVu
)


def _get_user_context(request):
    """Lấy chuẩn user_id, vai_tro, HoSoGiangVien, HoSoSinhVien từ current_user hoặc PhienDangNhap"""
    current_user = getattr(request, 'current_user', None)
    if not current_user:
        ma_phien = request.session.get('ma_phien')
        if ma_phien:
            phien = PhienDangNhap.objects.select_related('maTaiKhoan').filter(maPhien=ma_phien).first()
            if phien:
                current_user = phien.maTaiKhoan

    if current_user:
        user_id = current_user.pk
        vai_tro = current_user.vaiTro
    else:
        user_id = request.session.get('ma_tai_khoan') or request.session.get('user_id')
        vai_tro = request.session.get('user_role') or request.session.get('vai_tro')

    gv = HoSoGiangVien.objects.filter(maTaiKhoan_id=user_id).first() if (user_id and vai_tro == 'giang_vien') else None
    sv = HoSoSinhVien.objects.filter(maTaiKhoan_id=user_id).first() if (user_id and vai_tro == 'sinh_vien') else None
    return user_id, vai_tro, gv, sv


def _la_gv_phu_trach_lop(lop, vai_tro, gv):
    """Kiểm tra đúng giảng viên phụ trách lớp học phần đó"""
    return bool(vai_tro == 'giang_vien' and gv and lop.maGiangVien_id == gv.pk)


class GroupsIndexView(ActiveSessionMixin, View):
    """Hiển thị danh sách lớp học phần thuộc phạm vi quyền của người dùng"""
    def get(self, request):
        _, vai_tro, gv, sv = _get_user_context(request)

        if vai_tro == 'giang_vien' and gv:
            ds_lop = LopHocPhan.objects.filter(maGiangVien=gv).select_related('maHocKy', 'maGiangVien__maTaiKhoan')
        elif vai_tro == 'sinh_vien' and sv:
            lop_ids = ThamGiaLop.objects.filter(
                maSinhVien=sv, trangThai='da_duyet'
            ).values_list('maLopHocPhan_id', flat=True)
            ds_lop = LopHocPhan.objects.filter(maLopHocPhan__in=lop_ids).select_related('maHocKy', 'maGiangVien__maTaiKhoan')
        else:
            ds_lop = LopHocPhan.objects.none()

        return render(request, 'groups/index.html', {
            'ds_lop': ds_lop,
            'la_giang_vien': bool(vai_tro == 'giang_vien' and gv),
        })


class DanhSachNhomView(ActiveSessionMixin, View):
    """MOD-03-02: Xem danh sách nhóm học tập trong lớp"""
    def get(self, request, ma_lop):
        lop = get_object_or_404(LopHocPhan, pk=ma_lop)
        _, vai_tro, gv, sv = _get_user_context(request)

        la_gv_phu_trach = _la_gv_phu_trach_lop(lop, vai_tro, gv)
        la_sv_da_duyet = bool(
            sv and ThamGiaLop.objects.filter(
                maLopHocPhan=lop, maSinhVien=sv, trangThai='da_duyet'
            ).exists()
        )

        # Ràng buộc quyền truy cập lớp: Chỉ GV phụ trách lớp hoặc SV đã duyệt (da_duyet)
        if not (la_gv_phu_trach or la_sv_da_duyet):
            messages.error(request, "Bạn không có quyền truy cập lớp học phần này.")
            return redirect('groups:index')

        tu_khoa = request.GET.get('q', '').strip()
        trang_thai = request.GET.get('trang_thai', 'dang_mo')

        ds_nhom = NhomHocTap.objects.filter(maLopHocPhan=lop).prefetch_related('thanhviennhom_set__maSinhVien__maTaiKhoan')
        if tu_khoa:
            ds_nhom = ds_nhom.filter(tenNhom__icontains=tu_khoa)
        if trang_thai == 'dang_mo':
            ds_nhom = ds_nhom.filter(luuTru=False)
        elif trang_thai == 'luu_tru':
            ds_nhom = ds_nhom.filter(luuTru=True)

        nhom_da_tham_gia = set()
        if vai_tro == 'sinh_vien' and sv:
            nhom_da_tham_gia = set(
                ThanhVienNhom.objects.filter(
                    maLopHocPhan=lop, maSinhVien=sv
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
    """MOD-03-01: Giảng viên phụ trách tạo nhóm học tập + khởi tạo Bảng Kanban mặc định"""
    def post(self, request, ma_lop):
        lop = get_object_or_404(LopHocPhan, pk=ma_lop)
        _, vai_tro, gv, _ = _get_user_context(request)

        if not _la_gv_phu_trach_lop(lop, vai_tro, gv):
            messages.error(request, "Chỉ giảng viên phụ trách lớp này mới được tạo nhóm học tập.")
            return redirect('groups:index')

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
            messages.success(request, f"Đã tạo '{nhom.tenNhom}' và khởi tạo bảng Kanban mặc định.")
        except IntegrityError:
            messages.error(request, "Tên nhóm đã tồn tại trong lớp học phần này.")

        return redirect('groups:danh_sach_nhom', ma_lop=ma_lop)


class ThamGiaNhomView(ActiveSessionMixin, View):
    """MOD-03-03: Sinh viên tự tham gia nhóm học tập thuộc lớp đã được duyệt"""
    def post(self, request, ma_nhom):
        nhom = get_object_or_404(NhomHocTap, pk=ma_nhom)
        _, _, _, sv = _get_user_context(request)

        if not sv:
            messages.error(request, "Không tìm thấy hồ sơ sinh viên.")
            return redirect('groups:index')

        if nhom.luuTru:
            messages.error(request, "Nhóm đã lưu trữ (luuTru=True), không thể tham gia mới.")
            return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)

        tham_gia_lop = ThamGiaLop.objects.filter(
            maLopHocPhan_id=nhom.maLopHocPhan_id,
            maSinhVien=sv,
            trangThai='da_duyet'
        ).first()
        if not tham_gia_lop:
            messages.error(request, "Bạn chưa được duyệt (da_duyet) vào lớp học phần này.")
            return redirect('groups:index')

        _, created = ThanhVienNhom.objects.get_or_create(
            maNhom=nhom,
            maSinhVien=sv,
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
    """MOD-03-04: Giảng viên phụ trách thêm sinh viên đã duyệt vào nhóm"""
    def get(self, request, ma_nhom):
        nhom = get_object_or_404(NhomHocTap, pk=ma_nhom)
        _, vai_tro, gv, _ = _get_user_context(request)

        if not _la_gv_phu_trach_lop(nhom.maLopHocPhan, vai_tro, gv):
            messages.error(request, "Chỉ giảng viên phụ trách lớp này mới được quản lý thành viên nhóm.")
            return redirect('groups:index')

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
        _, vai_tro, gv, _ = _get_user_context(request)

        if not _la_gv_phu_trach_lop(nhom.maLopHocPhan, vai_tro, gv):
            messages.error(request, "Không có quyền thao tác trên lớp học phần này.")
            return redirect('groups:index')

        if nhom.luuTru:
            messages.error(request, "Nhóm đã lưu trữ (luuTru=True), đã khóa thao tác thêm thành viên.")
            return redirect('groups:quan_ly_thanh_vien', ma_nhom=ma_nhom)

        ma_sv = request.POST.get('ma_sv')
        if ma_sv:
            hop_le = ThamGiaLop.objects.filter(
                maLopHocPhan=nhom.maLopHocPhan, maSinhVien_id=ma_sv, trangThai='da_duyet'
            ).exists()
            if not hop_le:
                messages.error(request, "Sinh viên chưa được duyệt (da_duyet) vào lớp học phần này.")
                return redirect('groups:quan_ly_thanh_vien', ma_nhom=ma_nhom)

            ThanhVienNhom.objects.get_or_create(
                maNhom=nhom,
                maSinhVien_id=ma_sv,
                defaults={'maLopHocPhan': nhom.maLopHocPhan, 'trangThaiLop': 'da_duyet'}
            )
            messages.success(request, "Đã thêm sinh viên vào nhóm.")
        return redirect('groups:quan_ly_thanh_vien', ma_nhom=ma_nhom)


class GoThanhVienView(ActiveSessionMixin, View):
    """MOD-03-05: Gỡ sinh viên khỏi nhóm - Khóa hàng và thu hồi phân công nhiệm vụ trước trong 1 transaction"""
    def post(self, request, ma_nhom, ma_sv):
        nhom = get_object_or_404(NhomHocTap, pk=ma_nhom)
        _, vai_tro, gv, _ = _get_user_context(request)

        if not _la_gv_phu_trach_lop(nhom.maLopHocPhan, vai_tro, gv):
            messages.error(request, "Không có quyền thao tác trên lớp học phần này.")
            return redirect('groups:index')

        if nhom.luuTru:
            messages.error(request, "Nhóm đã lưu trữ (luuTru=True), đã khóa thao tác gỡ thành viên.")
            return redirect('groups:quan_ly_thanh_vien', ma_nhom=ma_nhom)

        with transaction.atomic():
            thanh_vien = ThanhVienNhom.objects.select_for_update().filter(
                maNhom=nhom, maSinhVien_id=ma_sv
            ).first()
            if not thanh_vien:
                messages.warning(request, "Sinh viên này hiện không còn thuộc nhóm.")
                return redirect('groups:quan_ly_thanh_vien', ma_nhom=ma_nhom)

            so_phan_cong, _ = PhanCongNhiemVu.objects.filter(
                maNhom=nhom, maSinhVien_id=ma_sv
            ).delete()
            thanh_vien.delete()

        messages.success(
            request,
            f"Đã gỡ sinh viên khỏi nhóm và thu hồi {so_phan_cong} phân công nhiệm vụ liên quan."
        )
        return redirect('groups:quan_ly_thanh_vien', ma_nhom=ma_nhom)


class LuuTruNhomView(ActiveSessionMixin, View):
    """MOD-03-06: Giảng viên phụ trách lưu trữ nhóm khi kết thúc hoạt động"""
    def post(self, request, ma_nhom):
        nhom = get_object_or_404(NhomHocTap, pk=ma_nhom)
        _, vai_tro, gv, _ = _get_user_context(request)

        if not _la_gv_phu_trach_lop(nhom.maLopHocPhan, vai_tro, gv):
            messages.error(request, "Không có quyền thao tác trên lớp học phần này.")
            return redirect('groups:index')

        if nhom.luuTru:
            messages.info(request, f"Nhóm '{nhom.tenNhom}' đã ở trạng thái lưu trữ từ trước.")
            return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)

        nhom.luuTru = True
        nhom.save(update_fields=['luuTru'])
        messages.success(request, f"Đã chuyển '{nhom.tenNhom}' sang trạng thái lưu trữ và khóa mọi chỉnh sửa.")
        return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)


class MoLuuTruNhomView(ActiveSessionMixin, View):
    """Giảng viên phụ trách mở lại (bỏ lưu trữ) nhóm đã lưu trữ"""
    def post(self, request, ma_nhom):
        nhom = get_object_or_404(NhomHocTap, pk=ma_nhom)
        _, vai_tro, gv, _ = _get_user_context(request)

        if not _la_gv_phu_trach_lop(nhom.maLopHocPhan, vai_tro, gv):
            messages.error(request, "Không có quyền thao tác trên lớp học phần này.")
            return redirect('groups:index')

        if not nhom.luuTru:
            messages.info(request, f"Nhóm '{nhom.tenNhom}' hiện đang hoạt động.")
            return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)

        nhom.luuTru = False
        nhom.save(update_fields=['luuTru'])
        messages.success(request, f"Đã mở lại '{nhom.tenNhom}' và khôi phục quyền quản lý thành viên.")
        return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)