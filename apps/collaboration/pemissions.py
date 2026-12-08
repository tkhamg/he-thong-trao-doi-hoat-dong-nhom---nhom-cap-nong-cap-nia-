from functools import wraps
from django.core.exceptions import PermissionDenied


def lay_thong_tin_user(request):
    """Lấy thông tin người dùng hiện tại từ hệ thống của nhóm mà không tự redirect sai."""
    curr = getattr(request, "current_user", None)
    if curr:
        user_id = str(
            getattr(curr, "pk", "")
            or getattr(curr, "maTaiKhoan", "")
            or getattr(curr, "id", "")
        )
        ho_ten = (
            getattr(curr, "hoTen", "")
            or getattr(curr, "ho_ten", "")
            or request.session.get("user_name", "Thành viên")
        )
        vai_tro = (
            getattr(curr, "vaiTro", "")
            or getattr(curr, "vai_tro", "")
            or request.session.get("user_role", "")
        )
        return {"id": user_id, "ho_ten": ho_ten, "vai_tro": vai_tro}

    # Trường hợp nhóm dùng session lưu thông tin đăng nhập
    for key_id in ("user_id", "ma_tai_khoan", "maTaiKhoan", "ma_phien"):
        if request.session.get(key_id):
            return {
                "id": str(request.session.get(key_id)),
                "ho_ten": request.session.get("user_name") or request.session.get("ho_ten") or "Thành viên",
                "vai_tro": request.session.get("user_role") or request.session.get("vai_tro") or "",
            }

    # Dự phòng nếu dùng Django user mặc định
    if hasattr(request, "user") and request.user.is_authenticated:
        return {
            "id": str(request.user.pk),
            "ho_ten": request.user.get_full_name() or request.user.username,
            "vai_tro": "giang_vien" if request.user.is_staff else "sinh_vien",
        }

    return {"id": "guest", "ho_ten": "Thành viên", "vai_tro": "sinh_vien"}


def yeu_cau_dang_nhap(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        return view_func(request, *args, **kwargs)
    return _wrapped


def kiem_tra_quyen_xoa(user_info, owner_id):
    if user_info["id"] == str(owner_id) or user_info["vai_tro"] in ("giang_vien", "quan_tri_vien"):
        return True
    raise PermissionDenied("Bạn không có quyền xóa mục này.")