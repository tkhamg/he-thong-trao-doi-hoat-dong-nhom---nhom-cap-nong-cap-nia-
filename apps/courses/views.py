import secrets
import string
from datetime import date

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from core.mixins import ActiveSessionMixin
from core.models import (
    HocKy,
    HoSoGiangVien,
    HoSoSinhVien,
    LopHocPhan,
    NhomHocTap,
    TaiLieu,
    ThamGiaLop,
    ThanhVienNhom,
    ThongBao,
    YeuCauVangMat,
)
from .forms import TaoLopHocPhanForm, YeuCauThamGiaForm

REQUESTS_PER_PAGE = 20


def require_role(request, role):
    if request.current_user.vaiTro != role:
        raise PermissionDenied('Bạn không có quyền truy cập chức năng này.')


def lay_hoc_ky_hien_tai():
    hoc_ky_hien_tai = HocKy.objects.filter(tenHocKy='HK1 2026-2027').first()
    if hoc_ky_hien_tai:
        return hoc_ky_hien_tai

    if not HocKy.objects.exists():
        return HocKy.objects.create(
            tenHocKy='HK1 2026-2027',
            ngayBatDau=date(2026, 9, 1),
            ngayKetThuc=date(2027, 1, 31),
        )

    today = timezone.localdate()
    hoc_ky = HocKy.objects.filter(
        ngayBatDau__lte=today,
        ngayKetThuc__gte=today,
    ).order_by('-ngayBatDau').first()
    if hoc_ky:
        return hoc_ky
    return HocKy.objects.filter(ngayBatDau__lte=today).order_by('-ngayBatDau').first()


def tao_ma_tham_gia():
    alphabet = string.ascii_uppercase + string.digits
    for _ in range(100):
        code = ''.join(secrets.choice(alphabet) for _ in range(6))
        if not LopHocPhan.objects.filter(maThamGiaBam=code).exists():
            return code
    raise RuntimeError('Không thể tạo mã tham gia duy nhất.')


class DanhSachLopGiangVienView(ActiveSessionMixin, View):
    def get(self, request):
        require_role(request, 'giang_vien')
        giang_vien = get_object_or_404(
            HoSoGiangVien,
            maTaiKhoan=request.current_user,
        )
        tu_khoa = request.GET.get('q', '').strip()[:100]
        ma_hoc_ky = request.GET.get('hoc_ky', '')

        lop = LopHocPhan.objects.select_related('maHocKy').filter(
            maGiangVien=giang_vien
        ).annotate(
            so_yeu_cau_cho_duyet=Count(
                'thamgialop',
                filter=Q(thamgialop__trangThai='cho_duyet'),
                distinct=True,
            ),
        )
        if tu_khoa:
            lop = lop.filter(
                Q(kyHieuLop__icontains=tu_khoa)
                | Q(tenLopHocPhan__icontains=tu_khoa.upper())
            )
        if ma_hoc_ky.isdecimal() and len(ma_hoc_ky) <= 19:
            lop = lop.filter(maHocKy_id=int(ma_hoc_ky))

        lop = lop.order_by('-maHocKy__ngayBatDau', 'tenLopHocPhan')
        page_obj = Paginator(lop, 10).get_page(request.GET.get('page', 1))
        return render(request, 'courses/giang_vien_ds_lop.html', {
            'current_user': request.current_user,
            'page_obj': page_obj,
            'ds_hoc_ky': HocKy.objects.order_by('-ngayBatDau'),
            'tu_khoa': tu_khoa,
            'hoc_ky_da_chon': ma_hoc_ky,
        })


class TaoLopHocPhanView(ActiveSessionMixin, View):
    def get(self, request):
        require_role(request, 'giang_vien')
        get_object_or_404(HoSoGiangVien, maTaiKhoan=request.current_user)
        hoc_ky = lay_hoc_ky_hien_tai()
        return render(request, 'courses/tao_lop.html', {
            'current_user': request.current_user,
            'form': TaoLopHocPhanForm(),
            'hoc_ky_hien_tai': hoc_ky,
        })

    def post(self, request):
        require_role(request, 'giang_vien')
        giang_vien = get_object_or_404(
            HoSoGiangVien,
            maTaiKhoan=request.current_user,
        )
        hoc_ky = lay_hoc_ky_hien_tai()
        if not hoc_ky:
            messages.error(request, 'Chưa cấu hình học kỳ hiện tại.')
            return redirect('courses:giang_vien_ds_lop')
        form = TaoLopHocPhanForm(request.POST)
        if not form.is_valid():
            return render(request, 'courses/tao_lop.html', {
                'current_user': request.current_user,
                'form': form,
                'hoc_ky_hien_tai': hoc_ky,
            })

        try:
            lop = LopHocPhan.objects.create(
                kyHieuLop=form.cleaned_data['ky_hieu_lop'],
                tenLopHocPhan=form.cleaned_data['ten_lop_hoc_phan'],
                maHocKy=hoc_ky,
                maGiangVien=giang_vien,
                maThamGiaBam=tao_ma_tham_gia(),
                dongLop=False,
            )
        except IntegrityError:
            form.add_error('ky_hieu_lop', 'Mã lớp học phần đã được sử dụng.')
            return render(request, 'courses/tao_lop.html', {
                'current_user': request.current_user,
                'form': form,
                'hoc_ky_hien_tai': hoc_ky,
            })

        messages.success(
            request,
            f'Tạo lớp thành công. Mã để sinh viên tham gia: {lop.kyHieuLop}',
        )
        return redirect('courses:duyet_yeu_cau', ma_lop=lop.maLopHocPhan)


class ChinhSuaLopHocPhanView(ActiveSessionMixin, View):
    def get(self, request, ma_lop):
        require_role(request, 'giang_vien')
        lop = get_object_or_404(
            LopHocPhan,
            maLopHocPhan=ma_lop,
            maGiangVien_id=request.current_user.maTaiKhoan,
        )
        return render(request, 'courses/tao_lop.html', {
            'current_user': request.current_user,
            'form': TaoLopHocPhanForm(
                instance=lop,
                initial={
                    'ky_hieu_lop': lop.kyHieuLop,
                    'ten_lop_hoc_phan': lop.tenLopHocPhan,
                },
            ),
            'hoc_ky_hien_tai': lop.maHocKy,
            'lop': lop,
            'dang_chinh_sua': True,
        })

    def post(self, request, ma_lop):
        require_role(request, 'giang_vien')
        lop = get_object_or_404(
            LopHocPhan,
            maLopHocPhan=ma_lop,
            maGiangVien_id=request.current_user.maTaiKhoan,
        )
        form = TaoLopHocPhanForm(request.POST, instance=lop)
        if not form.is_valid():
            return render(request, 'courses/tao_lop.html', {
                'current_user': request.current_user,
                'form': form,
                'hoc_ky_hien_tai': lop.maHocKy,
                'lop': lop,
                'dang_chinh_sua': True,
            })

        try:
            with transaction.atomic():
                lop.kyHieuLop = form.cleaned_data['ky_hieu_lop']
                lop.tenLopHocPhan = form.cleaned_data['ten_lop_hoc_phan']
                lop.save(update_fields=['kyHieuLop', 'tenLopHocPhan'])
        except IntegrityError:
            form.add_error('ky_hieu_lop', 'Mã lớp học phần đã được sử dụng.')
            return render(request, 'courses/tao_lop.html', {
                'current_user': request.current_user,
                'form': form,
                'hoc_ky_hien_tai': lop.maHocKy,
                'lop': lop,
                'dang_chinh_sua': True,
            })

        messages.success(request, 'Đã cập nhật lớp học phần.')
        return redirect('courses:duyet_yeu_cau', ma_lop=lop.maLopHocPhan)


class XoaLopHocPhanView(ActiveSessionMixin, View):
    def post(self, request, ma_lop):
        require_role(request, 'giang_vien')
        try:
            with transaction.atomic():
                lop = get_object_or_404(
                    LopHocPhan.objects.select_for_update(),
                    maLopHocPhan=ma_lop,
                    maGiangVien_id=request.current_user.maTaiKhoan,
                )
                if self._co_du_lieu_lien_quan(lop):
                    messages.error(
                        request,
                        'Không thể xóa lớp đã có yêu cầu/sinh viên, nhóm học tập hoặc dữ liệu liên quan.',
                    )
                    return redirect('courses:giang_vien_ds_lop')
                lop.delete()
        except IntegrityError:
            messages.error(
                request,
                'Không thể xóa lớp vì đã phát sinh dữ liệu liên quan. Dữ liệu hiện có được giữ nguyên.',
            )
            return redirect('courses:giang_vien_ds_lop')

        messages.success(request, 'Đã xóa lớp học phần.')
        return redirect('courses:giang_vien_ds_lop')

    @staticmethod
    def _co_du_lieu_lien_quan(lop):
        return ThamGiaLop.objects.filter(maLopHocPhan=lop).exists() or (
            NhomHocTap.objects.filter(maLopHocPhan=lop).exists()
            or ThanhVienNhom.objects.filter(maLopHocPhan=lop).exists()
            or TaiLieu.objects.filter(maLopHocPhan=lop).exists()
            or ThongBao.objects.filter(maLopHocPhan=lop).exists()
            or YeuCauVangMat.objects.filter(maLopHocPhan=lop).exists()
        )


class DanhSachLopSinhVienView(ActiveSessionMixin, View):
    def get(self, request):
        require_role(request, 'sinh_vien')
        sinh_vien = get_object_or_404(
            HoSoSinhVien,
            maTaiKhoan=request.current_user,
        )
        ds_yeu_cau = ThamGiaLop.objects.select_related(
            'maLopHocPhan__maHocKy',
            'maLopHocPhan__maGiangVien__maTaiKhoan',
        ).filter(
            maSinhVien=sinh_vien,
            trangThai__in=('cho_duyet', 'da_duyet', 'tu_choi'),
        ).order_by('trangThai', '-ngayYeuCau')

        return render(request, 'courses/sinh_vien_ds_lop.html', {
            'current_user': request.current_user,
            'ds_yeu_cau': ds_yeu_cau,
            'form': YeuCauThamGiaForm(),
        })

    def post(self, request):
        require_role(request, 'sinh_vien')
        sinh_vien = get_object_or_404(
            HoSoSinhVien,
            maTaiKhoan=request.current_user,
        )
        form = YeuCauThamGiaForm(request.POST)
        action = request.POST.get('action', 'preview')

        if not form.is_valid():
            return self._render(request, sinh_vien, form)

        lop = LopHocPhan.objects.select_related(
            'maHocKy',
            'maGiangVien__maTaiKhoan',
        ).filter(maThamGiaBam__iexact=form.cleaned_data['ma_tham_gia']).first()

        if not lop:
            form.add_error('ma_tham_gia', 'Không tìm thấy lớp học phần với mã tham gia này.')
            return self._render(request, sinh_vien, form)

        existing = ThamGiaLop.objects.filter(
            maLopHocPhan=lop,
            maSinhVien=sinh_vien,
        ).first()

        if action == 'submit':
            if lop.dongLop:
                form.add_error('ma_tham_gia', 'Lớp học phần đã đóng nhận yêu cầu tham gia.')
                return self._render(request, sinh_vien, form)
            if existing and existing.trangThai == 'tu_choi':
                try:
                    with transaction.atomic():
                        existing = ThamGiaLop.objects.select_for_update().get(pk=existing.pk)
                        if existing.trangThai != 'tu_choi':
                            form.add_error(
                                'ma_tham_gia',
                                'Yêu cầu đã được cập nhật. Vui lòng tải lại trang.',
                            )
                            return self._render(request, sinh_vien, form)
                        existing.trangThai = 'cho_duyet'
                        existing.ngayYeuCau = timezone.now()
                        existing.nguoiDuyet = None
                        existing.ngayDuyet = None
                        existing.save(update_fields=[
                            'trangThai',
                            'ngayYeuCau',
                            'nguoiDuyet',
                            'ngayDuyet',
                        ])
                except IntegrityError:
                    form.add_error(
                        'ma_tham_gia',
                        'Yêu cầu tham gia đang chờ xử lý.',
                    )
                    return self._render(request, sinh_vien, form)
                messages.success(request, 'Đã gửi lại yêu cầu tham gia lớp.')
                return redirect('courses:sinh_vien_tham_gia')

            if existing:
                status_text = {
                    'cho_duyet': 'Yêu cầu của bạn đang chờ giảng viên duyệt.',
                    'da_duyet': 'Bạn đã được duyệt tham gia lớp này.',
                    'da_roi': 'Bạn đã rời lớp này.',
                }
                form.add_error(
                    'ma_tham_gia',
                    status_text.get(existing.trangThai, 'Yêu cầu đã tồn tại.'),
                )
                return self._render(request, sinh_vien, form)
            try:
                with transaction.atomic():
                    ThamGiaLop.objects.create(
                        maLopHocPhan=lop,
                        maSinhVien=sinh_vien,
                        trangThai='cho_duyet',
                    )
            except IntegrityError:
                form.add_error('ma_tham_gia', 'Yêu cầu tham gia đã tồn tại.')
                return self._render(request, sinh_vien, form)
            messages.success(request, 'Đã gửi yêu cầu tham gia. Vui lòng chờ giảng viên duyệt.')
            return redirect('courses:sinh_vien_tham_gia')

        return self._render(request, sinh_vien, form, preview_lop=lop, existing=existing)

    def _render(self, request, sinh_vien, form, preview_lop=None, existing=None):
        ds_yeu_cau = ThamGiaLop.objects.select_related(
            'maLopHocPhan__maHocKy',
            'maLopHocPhan__maGiangVien__maTaiKhoan',
        ).filter(
            maSinhVien=sinh_vien,
            trangThai__in=('cho_duyet', 'da_duyet', 'tu_choi'),
        ).order_by('trangThai', '-ngayYeuCau')
        return render(request, 'courses/sinh_vien_ds_lop.html', {
            'current_user': request.current_user,
            'ds_yeu_cau': ds_yeu_cau,
            'form': form,
            'preview_lop': preview_lop,
            'existing_request': existing,
        })


class DuyetYeuCauView(ActiveSessionMixin, View):
    def get(self, request, ma_lop):
        require_role(request, 'giang_vien')
        lop = get_object_or_404(
            LopHocPhan.objects.select_related('maHocKy'),
            maLopHocPhan=ma_lop,
            maGiangVien_id=request.current_user.maTaiKhoan,
        )
        pending = ThamGiaLop.objects.select_related(
            'maSinhVien__maTaiKhoan',
        ).filter(maLopHocPhan=lop, trangThai='cho_duyet').order_by('ngayYeuCau')
        approved = ThamGiaLop.objects.select_related(
            'maSinhVien__maTaiKhoan',
        ).filter(maLopHocPhan=lop, trangThai='da_duyet').order_by('maSinhVien__maSinhVien')
        pending_page_obj = Paginator(
            pending,
            REQUESTS_PER_PAGE,
        ).get_page(request.GET.get('pending_page', 1))
        approved_page_obj = Paginator(
            approved,
            REQUESTS_PER_PAGE,
        ).get_page(request.GET.get('approved_page', 1))
        return render(request, 'courses/duyet_yeu_cau.html', {
            'current_user': request.current_user,
            'lop': lop,
            'pending_page_obj': pending_page_obj,
            'approved_page_obj': approved_page_obj,
        })

    def post(self, request, ma_lop):
        require_role(request, 'giang_vien')
        lop = get_object_or_404(
            LopHocPhan,
            maLopHocPhan=ma_lop,
            maGiangVien_id=request.current_user.maTaiKhoan,
        )

        action = request.POST.get('action')
        if action == 'toggle_status':
            lop.dongLop = not lop.dongLop
            lop.save(update_fields=['dongLop'])
            messages.success(
                request,
                'Đã đóng nhận yêu cầu tham gia.' if lop.dongLop
                else 'Đã mở lại nhận yêu cầu tham gia.',
            )
            return redirect('courses:duyet_yeu_cau', ma_lop=lop.maLopHocPhan)

        bulk_actions = {
            'approve_selected': ('da_duyet', True),
            'reject_selected': ('tu_choi', True),
            'approve_all': ('da_duyet', False),
            'reject_all': ('tu_choi', False),
        }
        if action in bulk_actions:
            decision, selected_only = bulk_actions[action]
            selected_ids = request.POST.getlist('request_ids')
            request_ids = []
            if selected_only:
                if not selected_ids:
                    messages.error(request, 'Chọn ít nhất một yêu cầu để xử lý.')
                    return redirect('courses:duyet_yeu_cau', ma_lop=lop.maLopHocPhan)
                if len(selected_ids) > 1000:
                    messages.error(request, 'Mỗi lần chỉ có thể xử lý tối đa 1000 yêu cầu đã chọn.')
                    return redirect('courses:duyet_yeu_cau', ma_lop=lop.maLopHocPhan)
                if any(
                    not value.isascii()
                    or not value.isdigit()
                    or len(value) > 19
                    or int(value) > 9223372036854775807
                    for value in selected_ids
                ):
                    messages.error(request, 'Danh sách yêu cầu được chọn không hợp lệ.')
                    return redirect('courses:duyet_yeu_cau', ma_lop=lop.maLopHocPhan)
                request_ids = list(dict.fromkeys(int(value) for value in selected_ids))

            with transaction.atomic():
                pending_query = ThamGiaLop.objects.select_for_update().filter(
                    maLopHocPhan=lop,
                    trangThai='cho_duyet',
                )
                if selected_only:
                    pending_query = pending_query.filter(pk__in=request_ids)
                pending_requests = list(pending_query.order_by('pk'))

                if selected_only and len(pending_requests) != len(request_ids):
                    messages.error(
                        request,
                        'Một hoặc nhiều yêu cầu đã được xử lý hoặc không thuộc lớp này. Không có thay đổi nào được lưu.',
                    )
                    return redirect('courses:duyet_yeu_cau', ma_lop=lop.maLopHocPhan)
                if not pending_requests:
                    messages.warning(request, 'Hiện không có yêu cầu chờ duyệt để xử lý.')
                    return redirect('courses:duyet_yeu_cau', ma_lop=lop.maLopHocPhan)

                now = timezone.now()
                for request_join in pending_requests:
                    request_join.trangThai = decision
                    request_join.nguoiDuyet_id = request.current_user.maTaiKhoan
                    request_join.ngayDuyet = now
                ThamGiaLop.objects.bulk_update(
                    pending_requests,
                    ['trangThai', 'nguoiDuyet', 'ngayDuyet'],
                )

            action_text = 'duyệt' if decision == 'da_duyet' else 'từ chối'
            messages.success(
                request,
                f'Đã {action_text} {len(pending_requests)} yêu cầu tham gia.',
            )
            return redirect('courses:duyet_yeu_cau', ma_lop=lop.maLopHocPhan)

        ma_tham_gia = request.POST.get('ma_tham_gia', '')
        decision = request.POST.get('quyet_dinh')
        if (
            action != 'process_request'
            or decision not in ('da_duyet', 'tu_choi')
            or not ma_tham_gia.isdecimal()
        ):
            messages.error(request, 'Yêu cầu xử lý không hợp lệ.')
            return redirect('courses:duyet_yeu_cau', ma_lop=lop.maLopHocPhan)

        with transaction.atomic():
            request_join = ThamGiaLop.objects.select_for_update().filter(
                pk=int(ma_tham_gia),
                maLopHocPhan=lop,
                trangThai='cho_duyet',
            ).first()
            if not request_join:
                messages.error(request, 'Yêu cầu không còn chờ duyệt.')
                return redirect('courses:duyet_yeu_cau', ma_lop=lop.maLopHocPhan)

            request_join.trangThai = decision
            request_join.nguoiDuyet_id = request.current_user.maTaiKhoan
            request_join.ngayDuyet = timezone.now()
            request_join.save(update_fields=['trangThai', 'nguoiDuyet', 'ngayDuyet'])

        messages.success(
            request,
            'Đã duyệt sinh viên vào lớp.' if decision == 'da_duyet'
            else 'Đã từ chối yêu cầu tham gia.',
        )
        return redirect('courses:duyet_yeu_cau', ma_lop=lop.maLopHocPhan)
