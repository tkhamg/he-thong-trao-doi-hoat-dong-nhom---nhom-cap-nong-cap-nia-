from django.shortcuts import redirect
from django.contrib import messages
from django.utils import timezone
from core.models import PhienDangNhap, LopHocPhan, ThamGiaLop, NhomHocTap, ThanhVienNhom


class ActiveSessionMixin:
    """Kiểm tra phiên đăng nhập hợp lệ, chưa thu hồi và tài khoản không bị khóa."""
    def dispatch(self, request, *args, **kwargs):
        ma_phien = request.session.get('ma_phien')
        if not ma_phien:
            messages.warning(request, "Vui lòng đăng nhập để tiếp tục.")
            return redirect('accounts:login')

        phien = PhienDangNhap.objects.select_related('maTaiKhoan').filter(
            maPhien=ma_phien,
            thuHoiLuc__isnull=True,
            hetHan__gt=timezone.now()
        ).first()

        if not phien or phien.maTaiKhoan.biKhoa:
            request.session.flush()
            messages.error(request, "Phiên làm việc hết hạn hoặc tài khoản đã bị khóa.")
            return redirect('accounts:login')

        request.current_user = phien.maTaiKhoan
        return super().dispatch(request, *args, **kwargs)


class RoleRequiredMixin(ActiveSessionMixin):
    """Giới hạn quyền truy cập theo vai trò (sinh_vien, giang_vien, quan_tri_vien)."""
    allowed_roles = []

    def dispatch(self, request, *args, **kwargs):
        response = super().dispatch(request, *args, **kwargs)
        if hasattr(request, 'current_user') and request.current_user.vaiTro not in self.allowed_roles:
            messages.error(request, "Bạn không có quyền truy cập chức năng này.")
            return redirect('/')
        return response


class CourseMemberOrOwnerMixin(ActiveSessionMixin):
    """Kiểm tra người dùng là giảng viên phụ trách lớp hoặc sinh viên đã được duyệt vào lớp."""
    def dispatch(self, request, *args, **kwargs):
        response = super().dispatch(request, *args, **kwargs)
        if not hasattr(request, 'current_user'):
            return response

        ma_lop = kwargs.get('ma_lop')
        user = request.current_user
        lop = LopHocPhan.objects.filter(maLopHocPhan=ma_lop).first()

        if not lop:
            messages.error(request, "Lớp học phần không tồn tại.")
            return redirect('/')

        is_owner = (user.vaiTro == 'giang_vien' and lop.maGiangVien_id == user.maTaiKhoan)
        is_member = (
            user.vaiTro == 'sinh_vien' and
            ThamGiaLop.objects.filter(
                maLopHocPhan=lop, maSinhVien_id=user.maTaiKhoan, trangThai='da_duyet'
            ).exists()
        )

        if not (is_owner or is_member):
            messages.error(request, "Bạn chưa được duyệt tham gia lớp học phần này.")
            return redirect('/')

        request.lop_hoc_phan = lop
        request.is_course_owner = is_owner
        return response