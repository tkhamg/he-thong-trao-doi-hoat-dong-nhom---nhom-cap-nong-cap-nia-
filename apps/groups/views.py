from django.shortcuts import render, get_object_or_404, redirect
from django.views import View
from django.db import transaction, IntegrityError
from django.contrib import messages
from core.mixins import ActiveSessionMixin
from core.models import (
    TaiKhoan, PhienDangNhap,
    HoSoGiangVien, HoSoSinhVien, LopHocPhan, ThamGiaLop,
    NhomHocTap, ThanhVienNhom,
    BangCongViec, CotCongViec, NhiemVu, PhanCongNhiemVu,
    TinNhan, TaiLieu, DanhGiaDongGop
)

SO_THANH_VIEN_MAC_DINH = 6
SO_THANH_VIEN_MIN = 2
SO_THANH_VIEN_MAX = 15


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


def _doc_so_thanh_vien_toi_da(request):
    value = request.POST.get('so_thanh_vien_toi_da')
    valid_values = {str(size) for size, _ in NhomHocTap.SO_THANH_VIEN_CHOICES}
    return int(value) if value in valid_values else None


def _them_sinh_vien_vao_nhom(ma_nhom, ma_sinh_vien):
    try:
        with transaction.atomic():
            nhom = NhomHocTap.objects.select_for_update().get(pk=ma_nhom)
            if nhom.luuTru:
                return 'archived'

            existing = ThanhVienNhom.objects.filter(
                maLopHocPhan_id=nhom.maLopHocPhan_id,
                maSinhVien_id=ma_sinh_vien,
            ).first()
            if existing:
                return 'same_group' if existing.maNhom_id == nhom.pk else 'other_group'

            member_count = ThanhVienNhom.objects.filter(maNhom=nhom).count()
            if member_count >= nhom.soThanhVienToiDa:
                return 'full'

            ThanhVienNhom.objects.create(
                maNhom=nhom,
                maLopHocPhan_id=nhom.maLopHocPhan_id,
                maSinhVien_id=ma_sinh_vien,
                trangThaiLop='da_duyet',
            )
    except IntegrityError:
        return 'already_assigned'
    return 'added'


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
        ten_nhom_da_tham_gia = None
        if vai_tro == 'sinh_vien' and sv:
            member = ThanhVienNhom.objects.select_related('maNhom').filter(
                maLopHocPhan=lop,
                maSinhVien=sv,
            ).first()
            if member:
                nhom_da_tham_gia = {member.maNhom_id}
                ten_nhom_da_tham_gia = member.maNhom.tenNhom

        return render(request, 'groups/danh_sach_nhom.html', {
            'lop': lop,
            'ds_nhom': ds_nhom,
            'la_gv_phu_trach': la_gv_phu_trach,
            'nhom_da_tham_gia': nhom_da_tham_gia,
            'ten_nhom_da_tham_gia': ten_nhom_da_tham_gia,
            'capacity_choices': NhomHocTap.SO_THANH_VIEN_CHOICES,
            'tu_khoa': tu_khoa,
            'trang_thai': trang_thai,
            'so_thanh_vien_mac_dinh': SO_THANH_VIEN_MAC_DINH,
            'lua_chon_si_so': range(SO_THANH_VIEN_MIN, SO_THANH_VIEN_MAX + 1),
        })


class TaoNhomView(ActiveSessionMixin, View):
    """MOD-03-01: Giảng viên phụ trách tạo nhóm học tập + tùy chọn giới hạn thành viên + Kanban mặc định"""
    def post(self, request, ma_lop):
        lop = get_object_or_404(LopHocPhan, pk=ma_lop)
        _, vai_tro, gv, _ = _get_user_context(request)

        if not _la_gv_phu_trach_lop(lop, vai_tro, gv):
            messages.error(request, "Chỉ giảng viên phụ trách lớp này mới được tạo nhóm học tập.")
            return redirect('groups:index')

        ten_nhom = request.POST.get('ten_nhom', '').strip()
        so_thanh_vien_toi_da = _doc_so_thanh_vien_toi_da(request)
        if not ten_nhom:
            messages.error(request, "Tên nhóm không được để trống.")
            return redirect('groups:danh_sach_nhom', ma_lop=ma_lop)
        if so_thanh_vien_toi_da is None:
            messages.error(request, "Số thành viên tối đa phải từ 2 đến 10.")
            return redirect('groups:danh_sach_nhom', ma_lop=ma_lop)

        raw_gioi_han = request.POST.get('so_thanh_vien_toi_da', str(SO_THANH_VIEN_MAC_DINH)).strip()
        try:
            gioi_han = int(raw_gioi_han)
        except ValueError:
            gioi_han = SO_THANH_VIEN_MAC_DINH

        if not (SO_THANH_VIEN_MIN <= gioi_han <= SO_THANH_VIEN_MAX):
            messages.error(
                request,
                f"Giới hạn thành viên phải nằm trong khoảng từ {SO_THANH_VIEN_MIN} đến {SO_THANH_VIEN_MAX} sinh viên."
            )
            return redirect('groups:danh_sach_nhom', ma_lop=ma_lop)

        try:
            with transaction.atomic():
                nhom = NhomHocTap.objects.create(
                    maLopHocPhan=lop,
                    tenNhom=ten_nhom,
                    soThanhVienToiDa=gioi_han,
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
            messages.success(
                request,
                f"Đã tạo '{nhom.tenNhom}' (tối đa {nhom.soThanhVienToiDa} thành viên) và khởi tạo bảng Kanban."
            )
        except IntegrityError:
            messages.error(request, "Tên nhóm đã tồn tại trong lớp học phần này.")

        return redirect('groups:danh_sach_nhom', ma_lop=ma_lop)


class SuaTenNhomView(ActiveSessionMixin, View):
    """Giảng viên phụ trách đổi tên nhóm học tập khi nhóm chưa lưu trữ"""
    def post(self, request, ma_nhom):
        nhom = get_object_or_404(NhomHocTap, pk=ma_nhom)
        _, vai_tro, gv, _ = _get_user_context(request)

        if not _la_gv_phu_trach_lop(nhom.maLopHocPhan, vai_tro, gv):
            messages.error(request, "Chỉ giảng viên phụ trách lớp này mới được sửa tên nhóm.")
            return redirect('groups:index')

        if nhom.luuTru:
            messages.error(request, "Nhóm đã lưu trữ, không thể chỉnh sửa tên.")
            return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)

        ten_moi = request.POST.get('ten_nhom', '').strip()
        if not ten_moi:
            messages.error(request, "Tên nhóm mới không được để trống.")
            return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)

        if len(ten_moi) > 120:
            messages.error(request, "Tên nhóm không được vượt quá 120 ký tự.")
            return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)

        if ten_moi == nhom.tenNhom:
            return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)

        try:
            with transaction.atomic():
                nhom.tenNhom = ten_moi
                nhom.save(update_fields=['tenNhom'])
                BangCongViec.objects.filter(maNhom=nhom).update(tenBang=f"Bảng công việc - {ten_moi}")
            messages.success(request, f"Đã đổi tên nhóm thành '{ten_moi}'.")
        except IntegrityError:
            messages.error(request, f"Tên nhóm '{ten_moi}' đã tồn tại trong lớp học phần này.")

        return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)


class XoaNhomView(ActiveSessionMixin, View):
    """Giảng viên phụ trách xóa nhóm khi nhóm chưa phát sinh thành viên hoặc dữ liệu hoạt động"""
    def post(self, request, ma_nhom):
        nhom = get_object_or_404(NhomHocTap, pk=ma_nhom)
        ma_lop = nhom.maLopHocPhan_id
        _, vai_tro, gv, _ = _get_user_context(request)

        if not _la_gv_phu_trach_lop(nhom.maLopHocPhan, vai_tro, gv):
            messages.error(request, "Chỉ giảng viên phụ trách lớp này mới được xóa nhóm.")
            return redirect('groups:index')

        if nhom.luuTru:
            messages.error(request, "Nhóm đang ở trạng thái lưu trữ, vui lòng mở lưu trữ trước nếu cần thao tác.")
            return redirect('groups:danh_sach_nhom', ma_lop=ma_lop)

        with transaction.atomic():
            nhom_locked = NhomHocTap.objects.select_for_update().get(pk=ma_nhom)
            co_thanh_vien = ThanhVienNhom.objects.filter(maNhom=nhom_locked).exists()
            co_nhiem_vu = NhiemVu.objects.filter(maNhom=nhom_locked).exists()
            co_tin_nhan = TinNhan.objects.filter(maNhom=nhom_locked).exists()
            co_tai_lieu = TaiLieu.objects.filter(maNhom=nhom_locked).exists()
            co_danh_gia = DanhGiaDongGop.objects.filter(maNhom=nhom_locked).exists()

            if any([co_thanh_vien, co_nhiem_vu, co_tin_nhan, co_tai_lieu, co_danh_gia]):
                messages.error(
                    request,
                    f"Không thể xóa '{nhom_locked.tenNhom}' vì đã có thành viên hoặc dữ liệu hoạt động. Hãy dùng chức năng 'Lưu trữ' để bảo toàn lịch sử."
                )
                return redirect('groups:danh_sach_nhom', ma_lop=ma_lop)

            ten_da_xoa = nhom_locked.tenNhom
            bang = BangCongViec.objects.filter(maNhom=nhom_locked).first()
            if bang:
                CotCongViec.objects.filter(maBang=bang).delete()
                bang.delete()
            nhom_locked.delete()

        messages.success(request, f"Đã xóa vĩnh viễn nhóm '{ten_da_xoa}'.")
        return redirect('groups:danh_sach_nhom', ma_lop=ma_lop)


class ThamGiaNhomView(ActiveSessionMixin, View):
    """MOD-03-03: Sinh viên tự tham gia nhóm học tập (kiểm tra giới hạn riêng của từng nhóm)"""
    def post(self, request, ma_nhom):
        nhom = get_object_or_404(NhomHocTap, pk=ma_nhom)
        _, _, _, sv = _get_user_context(request)

        if not sv:
            messages.error(request, "Không tìm thấy hồ sơ sinh viên.")
            return redirect('groups:index')

        tham_gia_lop = ThamGiaLop.objects.filter(
            maLopHocPhan_id=nhom.maLopHocPhan_id,
            maSinhVien=sv,
            trangThai='da_duyet'
        ).first()
        if not tham_gia_lop:
            messages.error(request, "Bạn chưa được duyệt (da_duyet) vào lớp học phần này.")
            return redirect('groups:index')

        with transaction.atomic():
            nhom_locked = NhomHocTap.objects.select_for_update().get(pk=ma_nhom)
            if nhom_locked.luuTru:
                messages.error(request, "Nhóm đã lưu trữ (luuTru=True), không thể tham gia mới.")
                return redirect('groups:danh_sach_nhom', ma_lop=nhom_locked.maLopHocPhan_id)

            if ThanhVienNhom.objects.filter(maNhom=nhom_locked, maSinhVien=sv).exists():
                messages.info(request, "Bạn đã là thành viên của nhóm này.")
                return redirect('groups:danh_sach_nhom', ma_lop=nhom_locked.maLopHocPhan_id)

            so_tv_hien_tai = ThanhVienNhom.objects.filter(maNhom=nhom_locked).count()
            if so_tv_hien_tai >= nhom_locked.soThanhVienToiDa:
                messages.error(
                    request,
                    f"Nhóm '{nhom_locked.tenNhom}' đã đạt giới hạn tối đa ({nhom_locked.soThanhVienToiDa} thành viên)."
                )
                return redirect('groups:danh_sach_nhom', ma_lop=nhom_locked.maLopHocPhan_id)

            ThanhVienNhom.objects.create(
                maNhom=nhom_locked,
                maSinhVien=sv,
                maLopHocPhan_id=nhom_locked.maLopHocPhan_id,
                trangThaiLop='da_duyet'
            )

        messages.success(request, f"Bạn đã tham gia {nhom.tenNhom}.")
        return redirect('groups:danh_sach_nhom', ma_lop=nhom.maLopHocPhan_id)


class QuanLyThanhVienView(ActiveSessionMixin, View):
    """MOD-03-04: Giảng viên phụ trách thêm sinh viên đã duyệt vào nhóm (kiểm tra giới hạn của nhóm)"""
    def get(self, request, ma_nhom):
        nhom = get_object_or_404(NhomHocTap, pk=ma_nhom)
        _, vai_tro, gv, _ = _get_user_context(request)

        if not _la_gv_phu_trach_lop(nhom.maLopHocPhan, vai_tro, gv):
            messages.error(request, "Chỉ giảng viên phụ trách lớp này mới được quản lý thành viên nhóm.")
            return redirect('groups:index')

        thanh_vien = ThanhVienNhom.objects.filter(maNhom=nhom).select_related('maSinhVien__maTaiKhoan')
        da_trong_nhom_ids = ThanhVienNhom.objects.filter(
            maLopHocPhan=nhom.maLopHocPhan,
        ).values_list('maSinhVien_id', flat=True)
        member_count = thanh_vien.count()

        sv_kha_dung = ThamGiaLop.objects.filter(
            maLopHocPhan=nhom.maLopHocPhan, trangThai='da_duyet'
        ).exclude(maSinhVien_id__in=da_trong_nhom_ids).select_related('maSinhVien__maTaiKhoan')

        return render(request, 'groups/quan_ly_thanh_vien.html', {
            'nhom': nhom,
            'thanh_vien': thanh_vien,
            'sv_kha_dung': sv_kha_dung,
            'so_thanh_vien_toi_da': nhom.soThanhVienToiDa,
            'da_day_nhom': thanh_vien.count() >= nhom.soThanhVienToiDa,
        })

    def post(self, request, ma_nhom):
        nhom = get_object_or_404(NhomHocTap, pk=ma_nhom)
        _, vai_tro, gv, _ = _get_user_context(request)

        if not _la_gv_phu_trach_lop(nhom.maLopHocPhan, vai_tro, gv):
            messages.error(request, "Không có quyền thao tác trên lớp học phần này.")
            return redirect('groups:index')

        ma_sv = request.POST.get('ma_sv')
        if ma_sv:
            hop_le = ThamGiaLop.objects.filter(
                maLopHocPhan=nhom.maLopHocPhan, maSinhVien_id=ma_sv, trangThai='da_duyet'
            ).exists()
            if not hop_le:
                messages.error(request, "Sinh viên chưa được duyệt (da_duyet) vào lớp học phần này.")
                return redirect('groups:quan_ly_thanh_vien', ma_nhom=ma_nhom)

            with transaction.atomic():
                nhom_locked = NhomHocTap.objects.select_for_update().get(pk=ma_nhom)
                if nhom_locked.luuTru:
                    messages.error(request, "Nhóm đã lưu trữ (luuTru=True), đã khóa thao tác thêm thành viên.")
                    return redirect('groups:quan_ly_thanh_vien', ma_nhom=ma_nhom)

                if ThanhVienNhom.objects.filter(maNhom=nhom_locked, maSinhVien_id=ma_sv).exists():
                    messages.info(request, "Sinh viên đã có mặt trong nhóm.")
                    return redirect('groups:quan_ly_thanh_vien', ma_nhom=ma_nhom)

                if ThanhVienNhom.objects.filter(maNhom=nhom_locked).count() >= nhom_locked.soThanhVienToiDa:
                    messages.error(
                        request,
                        f"Nhóm đã đạt sĩ số tối đa ({nhom_locked.soThanhVienToiDa} thành viên), không thể thêm mới."
                    )
                    return redirect('groups:quan_ly_thanh_vien', ma_nhom=ma_nhom)

                ThanhVienNhom.objects.create(
                    maNhom=nhom_locked,
                    maSinhVien_id=ma_sv,
                    maLopHocPhan=nhom_locked.maLopHocPhan,
                    trangThaiLop='da_duyet'
                )
            messages.success(request, "Đã thêm sinh viên vào nhóm.")
        elif result == 'same_group':
            messages.info(request, "Sinh viên đã thuộc nhóm này.")
        elif result == 'other_group':
            messages.error(request, "Sinh viên đã thuộc một nhóm khác trong lớp học phần này.")
        elif result == 'full':
            messages.error(request, "Nhóm đã đủ số lượng thành viên tối đa.")
        elif result == 'archived':
            messages.error(request, "Nhóm đã lưu trữ, không thể thêm thành viên.")
        else:
            messages.error(request, "Sinh viên vừa được thêm vào một nhóm khác trong lớp này.")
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