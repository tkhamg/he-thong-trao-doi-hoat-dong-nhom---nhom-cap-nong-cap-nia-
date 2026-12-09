import os
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse
from django.views.decorators.http import require_POST, require_GET
from django.db import transaction, IntegrityError
from django.db.models import Avg, Max, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.text import slugify
from django.contrib import messages
from core.models import (
    LopHocPhan, NhomHocTap, ThanhVienNhom, BangCongViec, CotCongViec,
    NhiemVu, PhanCongNhiemVu, LichSuNhiemVu, PhienDangNhap
)

ALLOWED_EVIDENCE_EXTS = {
    '.py', '.js', '.html', '.css', '.sql', '.java', '.cpp', '.c', '.cs', '.json',
    '.zip', '.rar', '.7z', '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx',
    '.txt', '.md', '.png', '.jpg', '.jpeg', '.webp'
}
MAX_EVIDENCE_SIZE = 20 * 1024 * 1024  # 20 MB


def _lay_nguoi_thao_tac(request):
    ma_phien = request.session.get('ma_phien')
    if not ma_phien:
        return None
    phien = PhienDangNhap.objects.select_related('maTaiKhoan').filter(
        maPhien=ma_phien,
        thuHoiLuc__isnull=True,
        hetHan__gt=timezone.now()
    ).first()
    if not phien or phien.maTaiKhoan.biKhoa:
        request.session.flush()
        return None
    return phien.maTaiKhoan


def _la_giang_vien_phu_trach(nguoi_dung, nhom):
    if not nguoi_dung:
        return False
    return (
        nguoi_dung.vaiTro == 'giang_vien'
        and hasattr(nguoi_dung, 'hosogiangvien')
        and nhom.maLopHocPhan.maGiangVien_id == nguoi_dung.hosogiangvien.pk
    )


def _la_sinh_vien_trong_nhom(nguoi_dung, nhom):
    if not nguoi_dung or nguoi_dung.vaiTro != 'sinh_vien':
        return False
    if hasattr(nguoi_dung, 'hososinhvien'):
        return ThanhVienNhom.objects.filter(
            maNhom=nhom,
            maSinhVien=nguoi_dung.hososinhvien,
            trangThaiLop='da_duyet'
        ).exists()
    return False


def _co_quyen_xem_nhom(nguoi_dung, nhom):
    if nguoi_dung and nguoi_dung.vaiTro == 'quan_tri_vien':
        return True
    return _la_giang_vien_phu_trach(nguoi_dung, nhom) or _la_sinh_vien_trong_nhom(nguoi_dung, nhom)


def _tinh_tien_do_nhom(nhom):
    tb = NhiemVu.objects.filter(maNhom=nhom).aggregate(tb=Avg('tienDo'))['tb']
    return round(tb or 0, 1)


def _tinh_dong_gop_thanh_vien(nhom):
    ds_tv = ThanhVienNhom.objects.filter(
        maNhom=nhom, trangThaiLop='da_duyet'
    ).select_related('maSinhVien__maTaiKhoan')

    ds_nv = NhiemVu.objects.filter(maNhom=nhom).prefetch_related('phancongnhiemvu_set')

    diem_sv = {tv.maSinhVien_id: 0.0 for tv in ds_tv}
    so_viec_sv = {tv.maSinhVien_id: 0 for tv in ds_tv}
    hoan_thanh_sv = {tv.maSinhVien_id: 0 for tv in ds_tv}

    for nv in ds_nv:
        ds_pc = list(nv.phancongnhiemvu_set.all())
        if not ds_pc:
            continue
        diem_moi_nguoi = nv.tienDo / len(ds_pc)
        for pc in ds_pc:
            sv_id = pc.maSinhVien_id
            if sv_id in diem_sv:
                diem_sv[sv_id] += diem_moi_nguoi
                so_viec_sv[sv_id] += 1
                if nv.tienDo == 100:
                    hoan_thanh_sv[sv_id] += 1

    tong_diem_nhom = sum(diem_sv.values())
    ket_qua = []
    for tv in ds_tv:
        sv_id = tv.maSinhVien_id
        ty_le = round((diem_sv[sv_id] / tong_diem_nhom) * 100, 1) if tong_diem_nhom > 0 else 0.0
        ket_qua.append({
            'sinh_vien': tv.maSinhVien,
            'so_viec': so_viec_sv[sv_id],
            'hoan_thanh': hoan_thanh_sv[sv_id],
            'ty_le_dong_gop': ty_le,
        })

    ket_qua.sort(key=lambda x: x['ty_le_dong_gop'], reverse=True)
    return ket_qua


def _trich_xuat_minh_chung(nv, nguoi_dung_id=None):
    tat_ca_ls = list(nv.lichsunhiemvu_set.all())
    da_thu_hoi_ids = {
        ls.duLieuMoi.get('maLichSuBiThuHoi')
        for ls in tat_ca_ls
        if isinstance(ls.duLieuMoi, dict) and ls.duLieuMoi.get('hanhDong') == 'thu_hoi_minh_chung'
    }

    ds_minh_chung = []
    for ls in tat_ca_ls:
        if ls.maLichSu in da_thu_hoi_ids:
            continue
        dl = ls.duLieuMoi or {}
        if isinstance(dl, dict) and (dl.get('linkMinhChung') or dl.get('fileUrl')):
            ds_minh_chung.append({
                'maLichSu': ls.maLichSu,
                'nguoiNop': ls.nguoiThucHien.hoTen if ls.nguoiThucHien else 'Thành viên',
                'coTheThuHoi': bool(nguoi_dung_id and ls.nguoiThucHien_id == nguoi_dung_id),
                'thoiDiem': timezone.localtime(ls.thoiDiem).strftime('%d/%m/%Y %H:%M'),
                'link': dl.get('linkMinhChung', ''),
                'fileName': dl.get('fileName', ''),
                'fileUrl': dl.get('fileUrl', ''),
            })
    return ds_minh_chung


def _dinh_dang_lich_su(nv):
    """Chuyển đổi bản ghi JSON lịch sử thành câu mô tả tiếng Việt ngắn gọn."""
    ket_qua = []
    for ls in nv.lichsunhiemvu_set.all():
        dl = ls.duLieuMoi if isinstance(ls.duLieuMoi, dict) else {}
        cu = ls.duLieuCu if isinstance(ls.duLieuCu, dict) else {}
        hanh_dong = dl.get('hanhDong')

        if hanh_dong == 'tao_moi':
            han_str = ''
            if dl.get('hanHoanThanh'):
                dt = parse_datetime(dl['hanHoanThanh'])
                if dt:
                    han_str = f", hạn {timezone.localtime(dt).strftime('%d/%m %H:%M')}"
            noi_dung = f"Tạo nhiệm vụ ở cột {dl.get('cot', 'Cần làm')} ({dl.get('tienDo', 0)}%{han_str})"
        elif hanh_dong == 'thu_hoi_minh_chung':
            ten_go = dl.get('tenTepDaGo') or 'minh chứng'
            noi_dung = f"Gỡ minh chứng: {ten_go}"
        else:
            cac_phan = []
            if 'cot' in dl:
                cot_cu = cu.get('cot')
                if cot_cu and cot_cu != dl['cot']:
                    cac_phan.append(f"Chuyển cột: {cot_cu} → {dl['cot']}")
                else:
                    cac_phan.append(f"Cột: {dl['cot']}")
            if 'tienDo' in dl:
                td_cu = cu.get('tienDo')
                if td_cu is not None and td_cu != dl['tienDo']:
                    cac_phan.append(f"Tiến độ: {td_cu}% → {dl['tienDo']}%")
                else:
                    cac_phan.append(f"Tiến độ: {dl['tienDo']}%")
            if 'hanHoanThanh' in dl:
                if dl['hanHoanThanh']:
                    dt = parse_datetime(dl['hanHoanThanh'])
                    han_dep = timezone.localtime(dt).strftime('%d/%m/%Y %H:%M') if dt else dl['hanHoanThanh']
                    cac_phan.append(f"Đặt hạn: {han_dep}")
                else:
                    cac_phan.append("Xóa hạn hoàn thành")
            if 'tieuDe' in dl:
                cac_phan.append(f"Đổi tiêu đề thành \"{dl['tieuDe']}\"")
            if 'moTa' in dl:
                cac_phan.append("Cập nhật mô tả")
            if 'fileName' in dl:
                cac_phan.append(f"Nộp tệp: {dl['fileName']}")
            if 'linkMinhChung' in dl:
                cac_phan.append("Nộp liên kết sản phẩm")
            if 'lyDo' in dl:
                cac_phan.append(dl['lyDo'])

            noi_dung = " • ".join(cac_phan) if cac_phan else "Cập nhật thông tin"

        ket_qua.append({
            'nguoiThucHien': ls.nguoiThucHien.hoTen if ls.nguoiThucHien else 'Hệ thống',
            'thoiDiem': timezone.localtime(ls.thoiDiem).strftime('%d/%m %H:%M'),
            'noiDung': noi_dung,
        })
    return ket_qua


def _dam_bao_bang_va_cot_mac_dinh(nhom):
    bang, created = BangCongViec.objects.get_or_create(
        maNhom=nhom,
        defaults={'tenBang': f'Bảng công việc - {nhom.tenNhom}'}
    )
    if created or not bang.cotcongviec_set.exists():
        CotCongViec.objects.bulk_create([
            CotCongViec(maBang=bang, tenCot='Cần làm', thuTu=1),
            CotCongViec(maBang=bang, tenCot='Đang làm', thuTu=2),
            CotCongViec(maBang=bang, tenCot='Hoàn thành', thuTu=3),
        ])
    return bang


def _parse_han_hoan_thanh(han_str):
    if not han_str:
        return None
    dt = parse_datetime(han_str)
    if dt and timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    return dt


def danh_sach_kanban(request):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        messages.warning(request, "Vui lòng đăng nhập để truy cập không gian Kanban.")
        return redirect('accounts:login')

    now = timezone.now()

    # 1. Luồng dành riêng cho Giảng viên / Quản trị viên: Chọn Lớp học phần -> Chọn Nhóm
    if nguoi_dung.vaiTro in ('giang_vien', 'quan_tri_vien'):
        if nguoi_dung.vaiTro == 'giang_vien' and hasattr(nguoi_dung, 'hosogiangvien'):
            ds_lop_qs = LopHocPhan.objects.filter(maGiangVien=nguoi_dung.hosogiangvien).order_by('-maLopHocPhan')
        else:
            ds_lop_qs = LopHocPhan.objects.all().order_by('-maLopHocPhan')

        ma_lop_chon = request.GET.get('lop', '').strip()
        lop_dang_chon = None
        if ma_lop_chon.isdigit():
            lop_dang_chon = ds_lop_qs.filter(pk=int(ma_lop_chon)).first()

        # Nếu chưa chọn lớp -> hiển thị danh sách lớp học phần
        if not lop_dang_chon:
            ds_lop_info = []
            for lop in ds_lop_qs:
                nhom_lop_qs = NhomHocTap.objects.filter(maLopHocPhan=lop).exclude(tenNhom__iexact='Kênh chung lớp học phần')
                nv_lop_qs = NhiemVu.objects.filter(maNhom__in=nhom_lop_qs)
                ds_lop_info.append({
                    'lop': lop,
                    'so_nhom': nhom_lop_qs.count(),
                    'tong_nv': nv_lop_qs.count(),
                    'tre_han': nv_lop_qs.filter(hanHoanThanh__lt=now, tienDo__lt=100).count(),
                })
            return render(request, 'kanban/danh_sach.html', {
                'nguoi_dung': nguoi_dung,
                'che_do_chon_lop': True,
                'ds_lop_info': ds_lop_info,
            })

        # Nếu đã chọn lớp -> hiển thị danh sách nhóm thuộc lớp đó
        ds_nhom = NhomHocTap.objects.select_related('maLopHocPhan').filter(
            maLopHocPhan=lop_dang_chon
        ).exclude(tenNhom__iexact='Kênh chung lớp học phần').order_by('maNhom')

        ket_qua = []
        for nhom in ds_nhom:
            nv_qs = NhiemVu.objects.filter(maNhom=nhom)
            so_tv = ThanhVienNhom.objects.filter(maNhom=nhom, trangThaiLop='da_duyet').count()
            ket_qua.append({
                'nhom': nhom,
                'so_tv': so_tv,
                'tong_nv': nv_qs.count(),
                'tien_do_tb': round(nv_qs.aggregate(tb=Avg('tienDo'))['tb'] or 0, 1),
                'tre_han': nv_qs.filter(hanHoanThanh__lt=now, tienDo__lt=100).count(),
            })

        return render(request, 'kanban/danh_sach.html', {
            'nguoi_dung': nguoi_dung,
            'che_do_chon_lop': False,
            'lop_dang_chon': lop_dang_chon,
            'ket_qua': ket_qua,
        })

    # 2. Luồng dành cho Sinh viên: Hiển thị trực tiếp các nhóm mình tham gia
    if nguoi_dung.vaiTro == 'sinh_vien' and hasattr(nguoi_dung, 'hososinhvien'):
        nhom_ids = ThanhVienNhom.objects.filter(
            maSinhVien=nguoi_dung.hososinhvien,
            trangThaiLop='da_duyet'
        ).values_list('maNhom_id', flat=True)
        ds_nhom = NhomHocTap.objects.select_related('maLopHocPhan').filter(
            maNhom__in=nhom_ids
        ).exclude(tenNhom__iexact='Kênh chung lớp học phần')
    else:
        ds_nhom = NhomHocTap.objects.none()

    ket_qua = []
    for nhom in ds_nhom:
        nv_qs = NhiemVu.objects.filter(maNhom=nhom)
        so_tv = ThanhVienNhom.objects.filter(maNhom=nhom, trangThaiLop='da_duyet').count()
        ket_qua.append({
            'nhom': nhom,
            'so_tv': so_tv,
            'tong_nv': nv_qs.count(),
            'tien_do_tb': round(nv_qs.aggregate(tb=Avg('tienDo'))['tb'] or 0, 1),
            'tre_han': nv_qs.filter(hanHoanThanh__lt=now, tienDo__lt=100).count(),
        })

    return render(request, 'kanban/danh_sach.html', {
        'nguoi_dung': nguoi_dung,
        'che_do_chon_lop': False,
        'lop_dang_chon': None,
        'ket_qua': ket_qua,
    })


def tien_do_nhom_giang_vien(request, ma_lop):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        messages.warning(request, "Vui lòng đăng nhập để xem báo cáo tiến độ.")
        return redirect('accounts:login')

    if nguoi_dung.vaiTro == 'sinh_vien':
        messages.error(request, "Sinh viên không có quyền xem thống kê toàn lớp.")
        return redirect('kanban:danh_sach')

    ds_nhom = NhomHocTap.objects.filter(maLopHocPhan_id=ma_lop).select_related('maLopHocPhan')
    if nguoi_dung.vaiTro == 'giang_vien' and hasattr(nguoi_dung, 'hosogiangvien'):
        ds_nhom = ds_nhom.filter(maLopHocPhan__maGiangVien=nguoi_dung.hosogiangvien)

    now = timezone.now()
    du_lieu_nhom = []
    for nhom in ds_nhom:
        nv_qs = NhiemVu.objects.filter(maNhom=nhom)
        tong_nv = nv_qs.count()
        hoan_thanh = nv_qs.filter(tienDo=100).count()
        tre_han = nv_qs.filter(hanHoanThanh__lt=now, tienDo__lt=100).count()
        tien_do_tb = round(nv_qs.aggregate(tb=Avg('tienDo'))['tb'] or 0, 1)
        du_lieu_nhom.append({
            'nhom': nhom,
            'tong_nv': tong_nv,
            'hoan_thanh': hoan_thanh,
            'tre_han': tre_han,
            'tien_do_tb': tien_do_tb,
        })

    return render(request, 'kanban/tien_do_lop.html', {
        'nguoi_dung': nguoi_dung,
        'du_lieu_nhom': du_lieu_nhom,
        'ma_lop': ma_lop,
    })


def kanban_board(request, ma_nhom):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        messages.warning(request, "Vui lòng đăng nhập để truy cập bảng Kanban.")
        return redirect('accounts:login')

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _co_quyen_xem_nhom(nguoi_dung, nhom):
        messages.error(request, "Bạn không có quyền truy cập bảng Kanban của nhóm này.")
        return redirect('kanban:danh_sach')

    la_gv = _la_giang_vien_phu_trach(nguoi_dung, nhom)
    la_sv_nhom = _la_sinh_vien_trong_nhom(nguoi_dung, nhom)

    bang = BangCongViec.objects.filter(maNhom=nhom).first()
    if not bang and (la_gv or la_sv_nhom) and not nhom.luuTru:
        bang = _dam_bao_bang_va_cot_mac_dinh(nhom)

    cac_cot = CotCongViec.objects.filter(maBang=bang).order_by('thuTu') if bang else CotCongViec.objects.none()
    thanh_vien = ThanhVienNhom.objects.filter(maNhom=nhom).select_related('maSinhVien__maTaiKhoan')

    loc_sv = request.GET.get('phu_trach', '').strip()
    chi_cua_toi = request.GET.get('cua_toi') == '1'
    tu_khoa = request.GET.get('q', '').strip()

    sv_hien_tai_id = (
        nguoi_dung.hososinhvien.pk
        if nguoi_dung.vaiTro == 'sinh_vien' and hasattr(nguoi_dung, 'hososinhvien')
        else None
    )

    du_lieu_cot = []
    ds_nv_tong_hop = []
    now = timezone.now()
    min_han_hoan_thanh = timezone.localtime(now).strftime('%Y-%m-%dT%H:%M')

    for cot in cac_cot:
        nv_qs = NhiemVu.objects.filter(maCot=cot).select_related('nguoiTao').prefetch_related(
            'phancongnhiemvu_set__maSinhVien__maTaiKhoan',
            'lichsunhiemvu_set__nguoiThucHien'
        ).order_by('maNhiemVu')

        if tu_khoa:
            nv_qs = nv_qs.filter(Q(tieuDe__icontains=tu_khoa) | Q(moTa__icontains=tu_khoa))
        if chi_cua_toi and sv_hien_tai_id:
            nv_qs = nv_qs.filter(phancongnhiemvu__maSinhVien_id=sv_hien_tai_id).distinct()
        elif loc_sv:
            nv_qs = nv_qs.filter(phancongnhiemvu__maSinhVien_id=loc_sv).distinct()

        ds_nv = list(nv_qs)
        for nv in ds_nv:
            ds_pc = [pc.maSinhVien for pc in nv.phancongnhiemvu_set.all()]
            nv.danhSachPhuTrach = ds_pc
            nv.nguoiPhuTrach = ds_pc[0] if ds_pc else None
            nv.duocGiaoChoToi = bool(sv_hien_tai_id and any(sv.pk == sv_hien_tai_id for sv in ds_pc))
            nv.doGiangVienGiao = bool(nv.nguoiTao and nv.nguoiTao.vaiTro in ('giang_vien', 'quan_tri_vien'))
            nv.quaHan = bool(nv.hanHoanThanh and nv.hanHoanThanh < now and nv.tienDo < 100)
            nv.dsMinhChung = _trich_xuat_minh_chung(nv, nguoi_dung.pk)
            nv.daCoMinhChung = len(nv.dsMinhChung) > 0
            nv.dsLichSuDep = _dinh_dang_lich_su(nv)
            ds_nv_tong_hop.append(nv)

        du_lieu_cot.append({
            'cot': cot,
            'nhiem_vu': ds_nv,
        })

    tien_do_bo_loc = (
        round(sum(nv.tienDo for nv in ds_nv_tong_hop) / len(ds_nv_tong_hop), 1)
        if ds_nv_tong_hop else None
    )

    return render(request, 'kanban/board.html', {
        'nguoi_dung': nguoi_dung,
        'nhom': nhom,
        'bang': bang,
        'du_lieu_cot': du_lieu_cot,
        'cac_cot': cac_cot,
        'thanh_vien': thanh_vien,
        'la_giang_vien': la_gv,
        'la_sv_nhom': la_sv_nhom,
        'tien_do_nhom': _tinh_tien_do_nhom(nhom),
        'dong_gop_thanh_vien': _tinh_dong_gop_thanh_vien(nhom),
        'tien_do_bo_loc': tien_do_bo_loc,
        'loc_sv': loc_sv,
        'chi_cua_toi': chi_cua_toi,
        'tu_khoa': tu_khoa,
        'now': now,
        'min_han_hoan_thanh': min_han_hoan_thanh,
    })


@require_POST
def tao_bang_cong_viec(request, ma_nhom):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _la_giang_vien_phu_trach(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Chỉ giảng viên phụ trách mới được tạo bảng công việc.'}, status=403)
    if nhom.luuTru:
        return JsonResponse({'ok': False, 'error': 'Nhóm đã lưu trữ, không thể tạo mới.'}, status=400)

    ten_bang = request.POST.get('ten_bang', '').strip() or f'Bảng công việc - {nhom.tenNhom}'
    bang, created = BangCongViec.objects.get_or_create(
        maNhom=nhom,
        defaults={'tenBang': ten_bang}
    )
    return JsonResponse({'ok': True, 'created': created, 'maBang': bang.maBang, 'tenBang': bang.tenBang})


@require_POST
def tao_cot(request, ma_nhom):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _la_giang_vien_phu_trach(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Chỉ giảng viên phụ trách mới được tạo cột.'}, status=403)
    if nhom.luuTru:
        return JsonResponse({'ok': False, 'error': 'Nhóm đã lưu trữ, không thể thêm cột.'}, status=400)

    bang = _dam_bao_bang_va_cot_mac_dinh(nhom)
    ten_cot = request.POST.get('ten_cot', '').strip()
    if not ten_cot:
        return JsonResponse({'ok': False, 'error': 'Tên cột không được để trống.'}, status=400)

    thu_tu_str = request.POST.get('thu_tu', '').strip()
    if thu_tu_str.isdigit():
        thu_tu = int(thu_tu_str)
        if CotCongViec.objects.filter(maBang=bang, thuTu=thu_tu).exists():
            return JsonResponse({'ok': False, 'error': 'Thứ tự cột đã tồn tại trong bảng.'}, status=400)
    else:
        thu_tu_max = CotCongViec.objects.filter(maBang=bang).aggregate(m=Max('thuTu'))['m'] or 0
        thu_tu = thu_tu_max + 1

    cot = CotCongViec.objects.create(maBang=bang, tenCot=ten_cot, thuTu=thu_tu)
    return JsonResponse({'ok': True, 'maCot': cot.maCot, 'tenCot': cot.tenCot, 'thuTu': cot.thuTu})


@require_POST
def doi_ten_cot(request, ma_nhom, ma_cot):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _la_giang_vien_phu_trach(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Chỉ giảng viên phụ trách mới được chỉnh sửa cột.'}, status=403)
    if nhom.luuTru:
        return JsonResponse({'ok': False, 'error': 'Nhóm đã lưu trữ, không thể chỉnh sửa cột.'}, status=400)

    cot = get_object_or_404(CotCongViec, maCot=ma_cot, maBang__maNhom=nhom)
    ten_moi = request.POST.get('ten_cot', '').strip()
    thu_tu_moi_str = request.POST.get('thu_tu', '').strip()

    if not ten_moi and not thu_tu_moi_str:
        return JsonResponse({'ok': False, 'error': 'Cần nhập tên cột hoặc thứ tự mới.'}, status=400)

    try:
        with transaction.atomic():
            if ten_moi:
                cot.tenCot = ten_moi

            if thu_tu_moi_str:
                if not thu_tu_moi_str.isdigit():
                    return JsonResponse({'ok': False, 'error': 'Thứ tự cột phải là số nguyên không âm.'}, status=400)
                thu_tu_moi = int(thu_tu_moi_str)
                if thu_tu_moi != cot.thuTu:
                    cot_trung = CotCongViec.objects.filter(maBang=cot.maBang, thuTu=thu_tu_moi).first()
                    if cot_trung:
                        thu_tu_cu = cot.thuTu
                        thu_tu_tam = (CotCongViec.objects.filter(maBang=cot.maBang).aggregate(m=Max('thuTu'))['m'] or 0) + 100
                        cot_trung.thuTu = thu_tu_tam
                        cot_trung.save(update_fields=['thuTu'])
                        cot.thuTu = thu_tu_moi
                        cot.save(update_fields=['tenCot', 'thuTu'])
                        cot_trung.thuTu = thu_tu_cu
                        cot_trung.save(update_fields=['thuTu'])
                        return JsonResponse({'ok': True, 'tenCot': cot.tenCot, 'thuTu': cot.thuTu})

            cot.save(update_fields=['tenCot', 'thuTu'])
    except IntegrityError:
        return JsonResponse({'ok': False, 'error': 'Xung đột thứ tự cột, vui lòng tải lại trang.'}, status=409)

    return JsonResponse({'ok': True, 'tenCot': cot.tenCot, 'thuTu': cot.thuTu})


@require_POST
def tao_nhiem_vu(request, ma_nhom):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    la_gv = _la_giang_vien_phu_trach(nguoi_dung, nhom)
    la_sv_nhom = _la_sinh_vien_trong_nhom(nguoi_dung, nhom)

    if not (la_gv or la_sv_nhom):
        return JsonResponse({'ok': False, 'error': 'Bạn không có quyền tạo nhiệm vụ trong nhóm này.'}, status=403)
    if nhom.luuTru:
        return JsonResponse({'ok': False, 'error': 'Nhóm đã lưu trữ, không thể tạo nhiệm vụ.'}, status=400)

    bang = _dam_bao_bang_va_cot_mac_dinh(nhom)
    tieu_de = request.POST.get('tieu_de', '').strip()
    if not tieu_de:
        return JsonResponse({'ok': False, 'error': 'Tiêu đề nhiệm vụ là bắt buộc.'}, status=400)

    ma_cot = request.POST.get('ma_cot')
    cot = get_object_or_404(CotCongViec, maCot=ma_cot, maBang=bang)
    mo_ta = request.POST.get('mo_ta', '').strip()
    han_hoan_thanh = _parse_han_hoan_thanh(request.POST.get('han_hoan_thanh', '').strip())

    now = timezone.now()
    if han_hoan_thanh and han_hoan_thanh < now:
        return JsonResponse({'ok': False, 'error': 'Thời gian hoàn thành phải tính từ hiện tại đến tương lai.'}, status=400)

    if la_gv:
        ds_ma_sv = list(dict.fromkeys([s.strip() for s in request.POST.getlist('nguoi_phu_trach') if s.strip()]))
    else:
        ds_ma_sv = [str(nguoi_dung.hososinhvien.pk)]

    ten_cot_lower = cot.tenCot.lower()
    if 'hoàn thành' in ten_cot_lower:
        tien_do_khoi_tao = 100
    elif 'đang làm' in ten_cot_lower:
        tien_do_khoi_tao = 10
    else:
        tien_do_khoi_tao = 0

    with transaction.atomic():
        nv = NhiemVu.objects.create(
            maNhom=nhom,
            maBang=bang,
            maCot=cot,
            tieuDe=tieu_de,
            moTa=mo_ta,
            nguoiTao=nguoi_dung,
            hanHoanThanh=han_hoan_thanh,
            tienDo=tien_do_khoi_tao,
            phienBan=1,
        )

        if ds_ma_sv:
            thanh_vien_hop_le = ThanhVienNhom.objects.filter(
                maNhom=nhom,
                maSinhVien_id__in=ds_ma_sv,
                trangThaiLop='da_duyet'
            ).select_related('maSinhVien')

            if thanh_vien_hop_le.count() != len(ds_ma_sv):
                transaction.set_rollback(True)
                return JsonResponse({'ok': False, 'error': 'Có sinh viên không thuộc nhóm học tập này.'}, status=400)

            PhanCongNhiemVu.objects.bulk_create([
                PhanCongNhiemVu(
                    maNhiemVu=nv,
                    maNhom=nhom,
                    maSinhVien=tv.maSinhVien,
                    nguoiPhanCong=nguoi_dung,
                )
                for tv in thanh_vien_hop_le
            ])

        LichSuNhiemVu.objects.create(
            maNhiemVu=nv,
            nguoiThucHien=nguoi_dung,
            duLieuCu=None,
            duLieuMoi={
                'hanhDong': 'tao_moi',
                'tieuDe': nv.tieuDe,
                'cot': cot.tenCot,
                'tienDo': tien_do_khoi_tao,
                'hanHoanThanh': nv.hanHoanThanh.isoformat() if nv.hanHoanThanh else None,
            }
        )

    return JsonResponse({
        'ok': True,
        'maNhiemVu': nv.maNhiemVu,
        'phienBan': nv.phienBan,
        'tienDoNhom': _tinh_tien_do_nhom(nhom),
    })


@require_POST
def cap_nhat_nhiem_vu(request, ma_nhom, ma_nv):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if nhom.luuTru:
        return JsonResponse({'ok': False, 'error': 'Nhóm đã lưu trữ, không thể cập nhật nhiệm vụ.'}, status=400)

    la_sv_nhom = _la_sinh_vien_trong_nhom(nguoi_dung, nhom)
    if not la_sv_nhom:
        return JsonResponse(
            {'ok': False, 'error': 'Chỉ sinh viên trong nhóm mới được phép kéo thả, nộp bài và cập nhật tiến độ.'},
            status=403
        )

    link_minh_chung = request.POST.get('link_minh_chung', '').strip()
    tep_minh_chung = request.FILES.get('tep_minh_chung')

    if link_minh_chung and not link_minh_chung.startswith(('http://', 'https://')):
        return JsonResponse({'ok': False, 'error': 'Đường dẫn minh chứng phải bắt đầu bằng http:// hoặc https://'}, status=400)

    if tep_minh_chung:
        if tep_minh_chung.size > MAX_EVIDENCE_SIZE:
            return JsonResponse({'ok': False, 'error': 'Dung lượng tệp minh chứng tối đa là 20MB.'}, status=400)
        ext = os.path.splitext(tep_minh_chung.name)[1].lower()
        if ext not in ALLOWED_EVIDENCE_EXTS:
            return JsonResponse({'ok': False, 'error': f'Định dạng tệp {ext} không được hỗ trợ.'}, status=400)

    with transaction.atomic():
        nv = get_object_or_404(NhiemVu.objects.select_for_update(), maNhiemVu=ma_nv, maNhom=nhom)
        la_nhiem_vu_cua_gv = bool(nv.nguoiTao and nv.nguoiTao.vaiTro in ('giang_vien', 'quan_tri_vien'))

        duoc_phan_cong = PhanCongNhiemVu.objects.filter(
            maNhiemVu=nv,
            maNhom=nhom,
            maSinhVien=nguoi_dung.hososinhvien
        ).exists()
        la_nguoi_tao_viec_nho = (not la_nhiem_vu_cua_gv and nv.nguoiTao_id == nguoi_dung.pk)

        if not (duoc_phan_cong or la_nguoi_tao_viec_nho):
            return JsonResponse(
                {'ok': False, 'error': 'Bạn chỉ được cập nhật nhiệm vụ được giao cho mình hoặc do bạn tự tạo.'},
                status=403
            )

        if la_nhiem_vu_cua_gv and request.POST.get('tieu_de') and request.POST.get('tieu_de').strip() != nv.tieuDe:
            return JsonResponse({'ok': False, 'error': 'Không được sửa tiêu đề nhiệm vụ do giảng viên giao.'}, status=403)
        if 'nguoi_phu_trach' in request.POST:
            return JsonResponse({'ok': False, 'error': 'Sinh viên không được phép thay đổi danh sách phân công.'}, status=403)

        phien_ban_gui = request.POST.get('phien_ban', '').strip()
        if phien_ban_gui:
            if not phien_ban_gui.isdigit() or int(phien_ban_gui) != nv.phienBan:
                return JsonResponse(
                    {
                        'ok': False,
                        'conflict': True,
                        'error': 'Nhiệm vụ vừa được người khác cập nhật. Vui lòng tải lại trang để lấy dữ liệu mới nhất.'
                    },
                    status=409
                )

        du_lieu_cu = {
            'cot': nv.maCot.tenCot,
            'tieuDe': nv.tieuDe,
            'moTa': nv.moTa,
            'tienDo': nv.tienDo,
            'hanHoanThanh': nv.hanHoanThanh.isoformat() if nv.hanHoanThanh else None,
        }
        thay_doi = {}

        if tep_minh_chung:
            thu_muc_luu = os.path.join(settings.MEDIA_ROOT, 'kanban_minh_chung', f'nhom_{nhom.maNhom}', f'nv_{nv.maNhiemVu}')
            os.makedirs(thu_muc_luu, exist_ok=True)
            fs = FileSystemStorage(location=thu_muc_luu)
            goc, duoi = os.path.splitext(tep_minh_chung.name)
            ten_an_toan = f"{slugify(goc) or 'minh_chung'}{duoi.lower()}"
            ten_tep_da_luu = fs.save(ten_an_toan, tep_minh_chung)
            media_prefix = settings.MEDIA_URL if settings.MEDIA_URL.startswith('/') else f'/{settings.MEDIA_URL}'
            thay_doi['fileName'] = tep_minh_chung.name
            thay_doi['fileUrl'] = f"{media_prefix.rstrip('/')}/kanban_minh_chung/nhom_{nhom.maNhom}/nv_{nv.maNhiemVu}/{ten_tep_da_luu}"

        if link_minh_chung:
            thay_doi['linkMinhChung'] = link_minh_chung

        da_co_minh_chung_cu = len(_trich_xuat_minh_chung(nv)) > 0
        hop_le_minh_chung = da_co_minh_chung_cu or bool(link_minh_chung or tep_minh_chung)

        if not la_nhiem_vu_cua_gv:
            tieu_de_moi = request.POST.get('tieu_de')
            if tieu_de_moi is not None:
                tieu_de_sach = tieu_de_moi.strip()
                if not tieu_de_sach:
                    return JsonResponse({'ok': False, 'error': 'Tiêu đề nhiệm vụ không được rỗng.'}, status=400)
                if tieu_de_sach != nv.tieuDe:
                    thay_doi['tieuDe'] = tieu_de_sach
                    nv.tieuDe = tieu_de_sach

            if 'mo_ta' in request.POST:
                mo_ta_moi = request.POST.get('mo_ta', '').strip()
                if mo_ta_moi != (nv.moTa or ''):
                    thay_doi['moTa'] = mo_ta_moi
                    nv.moTa = mo_ta_moi

        da_doi_cot = False
        ma_cot_moi = request.POST.get('ma_cot')
        if ma_cot_moi and str(nv.maCot_id) != str(ma_cot_moi):
            cot_moi = get_object_or_404(CotCongViec, maCot=ma_cot_moi, maBang=nv.maBang)
            ten_cot_lower = cot_moi.tenCot.lower()

            if 'hoàn thành' in ten_cot_lower and not hop_le_minh_chung:
                transaction.set_rollback(True)
                return JsonResponse(
                    {'ok': False, 'error': 'Vui lòng mở "Nộp bài & Tiến độ" để nộp tệp sản phẩm hoặc dán link bài làm trước khi chuyển sang Hoàn thành.'},
                    status=400
                )

            thay_doi['cot'] = cot_moi.tenCot
            nv.maCot = cot_moi
            da_doi_cot = True

            if 'tien_do' not in request.POST:
                if 'hoàn thành' in ten_cot_lower and nv.tienDo < 100:
                    nv.tienDo = 100
                    thay_doi['tienDo'] = 100
                elif 'đang làm' in ten_cot_lower and nv.tienDo == 0:
                    nv.tienDo = 10
                    thay_doi['tienDo'] = 10
                elif 'cần làm' in ten_cot_lower and nv.tienDo == 100:
                    nv.tienDo = 0
                    thay_doi['tienDo'] = 0

        if 'tien_do' in request.POST:
            try:
                td = int(request.POST.get('tien_do'))
                if td < 0 or td > 100:
                    transaction.set_rollback(True)
                    return JsonResponse({'ok': False, 'error': 'Tiến độ phải nằm trong khoảng từ 0 đến 100.'}, status=400)

                if td == 100 and not hop_le_minh_chung:
                    transaction.set_rollback(True)
                    return JsonResponse(
                        {'ok': False, 'error': 'Bạn cần tải lên tệp bài làm hoặc dán link sản phẩm minh chứng trước khi xác nhận hoàn thành 100%.'},
                        status=400
                    )

                if td != nv.tienDo:
                    thay_doi['tienDo'] = td
                    nv.tienDo = td

                if not da_doi_cot:
                    if td == 100:
                        cot_ht = CotCongViec.objects.filter(maBang=nv.maBang, tenCot__icontains='hoàn thành').first()
                        if cot_ht and nv.maCot_id != cot_ht.maCot:
                            nv.maCot = cot_ht
                            thay_doi['cot'] = cot_ht.tenCot
                    elif 0 < td < 100 and 'cần làm' in nv.maCot.tenCot.lower():
                        cot_dl = CotCongViec.objects.filter(maBang=nv.maBang, tenCot__icontains='đang làm').first()
                        if cot_dl:
                            nv.maCot = cot_dl
                            thay_doi['cot'] = cot_dl.tenCot
            except ValueError:
                transaction.set_rollback(True)
                return JsonResponse({'ok': False, 'error': 'Giá trị tiến độ không hợp lệ.'}, status=400)

        if 'han_hoan_thanh' in request.POST:
            han_str = request.POST.get('han_hoan_thanh', '').strip()
            dt = _parse_han_hoan_thanh(han_str) if han_str else None
            if dt and dt != nv.hanHoanThanh and dt < timezone.now():
                transaction.set_rollback(True)
                return JsonResponse({'ok': False, 'error': 'Thời gian hoàn thành mới phải từ hiện tại đến tương lai.'}, status=400)
            if dt != nv.hanHoanThanh:
                thay_doi['hanHoanThanh'] = dt.isoformat() if dt else None
                nv.hanHoanThanh = dt

        nv.phienBan += 1
        nv.save()

        if thay_doi:
            LichSuNhiemVu.objects.create(
                maNhiemVu=nv,
                nguoiThucHien=nguoi_dung,
                duLieuCu=du_lieu_cu,
                duLieuMoi=thay_doi
            )

    return JsonResponse({
        'ok': True,
        'phienBan': nv.phienBan,
        'tienDoNhom': _tinh_tien_do_nhom(nhom),
    })


@require_POST
def thu_hoi_minh_chung(request, ma_nhom, ma_nv, ma_ls):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if nhom.luuTru:
        return JsonResponse({'ok': False, 'error': 'Nhóm đã lưu trữ, không thể thu hồi minh chứng.'}, status=400)

    if not _la_sinh_vien_trong_nhom(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Chỉ sinh viên trong nhóm mới có quyền thực hiện.'}, status=403)

    with transaction.atomic():
        nv = get_object_or_404(NhiemVu.objects.select_for_update(), maNhiemVu=ma_nv, maNhom=nhom)
        ls_goc = get_object_or_404(LichSuNhiemVu, maLichSu=ma_ls, maNhiemVu=nv)

        if ls_goc.nguoiThucHien_id != nguoi_dung.pk:
            return JsonResponse({'ok': False, 'error': 'Bạn chỉ có thể gỡ minh chứng do chính mình nộp.'}, status=403)

        dl_goc = ls_goc.duLieuMoi or {}
        if not isinstance(dl_goc, dict) or not (dl_goc.get('linkMinhChung') or dl_goc.get('fileUrl')):
            return JsonResponse({'ok': False, 'error': 'Bản ghi này không chứa minh chứng hợp lệ.'}, status=400)

        da_thu_hoi = LichSuNhiemVu.objects.filter(
            maNhiemVu=nv,
            duLieuMoi__hanhDong='thu_hoi_minh_chung',
            duLieuMoi__maLichSuBiThuHoi=ma_ls
        ).exists()
        if da_thu_hoi:
            return JsonResponse({'ok': False, 'error': 'Minh chứng này đã được gỡ trước đó.'}, status=400)

        file_url = dl_goc.get('fileUrl', '')
        if file_url:
            media_prefix = settings.MEDIA_URL if settings.MEDIA_URL.startswith('/') else f'/{settings.MEDIA_URL}'
            rel_path = file_url[len(media_prefix):].lstrip('/') if file_url.startswith(media_prefix) else ''
            if rel_path:
                abs_path = os.path.normpath(os.path.join(settings.MEDIA_ROOT, rel_path))
                if abs_path.startswith(os.path.abspath(settings.MEDIA_ROOT)) and os.path.isfile(abs_path):
                    try:
                        os.remove(abs_path)
                    except OSError:
                        pass

        LichSuNhiemVu.objects.create(
            maNhiemVu=nv,
            nguoiThucHien=nguoi_dung,
            duLieuCu={'maLichSu': ma_ls, 'fileName': dl_goc.get('fileName'), 'linkMinhChung': dl_goc.get('linkMinhChung')},
            duLieuMoi={
                'hanhDong': 'thu_hoi_minh_chung',
                'maLichSuBiThuHoi': ma_ls,
                'tenTepDaGo': dl_goc.get('fileName') or dl_goc.get('linkMinhChung') or '',
            }
        )

        con_minh_chung = len(_trich_xuat_minh_chung(nv)) > 0
        if not con_minh_chung and (nv.tienDo == 100 or 'hoàn thành' in nv.maCot.tenCot.lower()):
            du_lieu_cu_nv = {'cot': nv.maCot.tenCot, 'tienDo': nv.tienDo}
            nv.tienDo = 90
            cot_dl = CotCongViec.objects.filter(maBang=nv.maBang, tenCot__icontains='đang làm').first()
            if cot_dl:
                nv.maCot = cot_dl
            nv.phienBan += 1
            nv.save(update_fields=['tienDo', 'maCot', 'phienBan'])
            LichSuNhiemVu.objects.create(
                maNhiemVu=nv,
                nguoiThucHien=nguoi_dung,
                duLieuCu=du_lieu_cu_nv,
                duLieuMoi={'tienDo': 90, 'cot': nv.maCot.tenCot, 'lyDo': 'Tự động hạ tiến độ do gỡ hết minh chứng'}
            )

    return JsonResponse({'ok': True, 'tienDoNhom': _tinh_tien_do_nhom(nhom)})


@require_POST
def phan_cong_nhiem_vu(request, ma_nhom, ma_nv):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _la_giang_vien_phu_trach(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Chỉ giảng viên phụ trách mới được phân công nhiệm vụ.'}, status=403)
    if nhom.luuTru:
        return JsonResponse({'ok': False, 'error': 'Nhóm đã lưu trữ.'}, status=400)

    nv = get_object_or_404(NhiemVu, maNhiemVu=ma_nv, maNhom=nhom)
    ds_ma_sv = list(dict.fromkeys([s.strip() for s in request.POST.getlist('ma_sinh_vien') if s.strip()]))
    if not ds_ma_sv:
        return JsonResponse({'ok': False, 'error': 'Vui lòng chọn ít nhất một sinh viên.'}, status=400)

    with transaction.atomic():
        thanh_vien_hop_le = ThanhVienNhom.objects.filter(
            maNhom=nhom,
            maSinhVien_id__in=ds_ma_sv,
            trangThaiLop='da_duyet'
        ).select_related('maSinhVien')

        if thanh_vien_hop_le.count() != len(ds_ma_sv):
            return JsonResponse({'ok': False, 'error': 'Có sinh viên không thuộc nhóm học tập này.'}, status=400)

        for tv in thanh_vien_hop_le:
            PhanCongNhiemVu.objects.get_or_create(
                maNhiemVu=nv,
                maSinhVien=tv.maSinhVien,
                defaults={
                    'maNhom': nhom,
                    'nguoiPhanCong': nguoi_dung,
                }
            )

    return JsonResponse({'ok': True})


@require_POST
def thu_hoi_phan_cong(request, ma_nhom, ma_nv):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _la_giang_vien_phu_trach(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Chỉ giảng viên phụ trách mới được thu hồi phân công.'}, status=403)

    nv = get_object_or_404(NhiemVu, maNhiemVu=ma_nv, maNhom=nhom)
    ma_sv = request.POST.get('ma_sinh_vien', '').strip()
    if not ma_sv:
        return JsonResponse({'ok': False, 'error': 'Thiếu mã sinh viên cần thu hồi.'}, status=400)

    with transaction.atomic():
        deleted_count, _ = PhanCongNhiemVu.objects.filter(
            maNhiemVu=nv,
            maNhom=nhom,
            maSinhVien_id=ma_sv
        ).delete()

        ma_sv_thay_the = request.POST.get('ma_sinh_vien_thay_the', '').strip()
        if ma_sv_thay_the:
            tv_moi = ThanhVienNhom.objects.filter(
                maNhom=nhom,
                maSinhVien_id=ma_sv_thay_the,
                trangThaiLop='da_duyet'
            ).select_related('maSinhVien').first()
            if not tv_moi:
                transaction.set_rollback(True)
                return JsonResponse({'ok': False, 'error': 'Sinh viên thay thế không thuộc nhóm.'}, status=400)
            PhanCongNhiemVu.objects.get_or_create(
                maNhiemVu=nv,
                maSinhVien=tv_moi.maSinhVien,
                defaults={'maNhom': nhom, 'nguoiPhanCong': nguoi_dung}
            )

    return JsonResponse({'ok': True, 'daThuHoi': deleted_count > 0})


@require_GET
def lich_su_nhiem_vu(request, ma_nhom, ma_nv):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _la_giang_vien_phu_trach(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Chỉ giảng viên phụ trách mới được xem lịch sử nhiệm vụ.'}, status=403)

    nv = get_object_or_404(NhiemVu, maNhiemVu=ma_nv, maNhom=nhom)
    ds_lich_su = LichSuNhiemVu.objects.filter(maNhiemVu=nv).select_related('nguoiThucHien').order_by('thoiDiem', 'maLichSu')

    ket_qua = [
        {
            'maLichSu': ls.maLichSu,
            'nguoiThucHien': ls.nguoiThucHien.hoTen if ls.nguoiThucHien else 'Hệ thống',
            'vaiTro': ls.nguoiThucHien.vaiTro if ls.nguoiThucHien else '',
            'thoiDiem': timezone.localtime(ls.thoiDiem).strftime('%d/%m/%Y %H:%M:%S'),
            'duLieuCu': ls.duLieuCu,
            'duLieuMoi': ls.duLieuMoi,
        }
        for ls in ds_lich_su
    ]
    return JsonResponse({'ok': True, 'tieuDe': nv.tieuDe, 'lichSu': ket_qua})


@require_POST
def xoa_nhiem_vu(request, ma_nhom, ma_nv):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if nhom.luuTru:
        return JsonResponse({'ok': False, 'error': 'Nhóm đã lưu trữ, không thể xóa dữ liệu.'}, status=400)

    nv = get_object_or_404(NhiemVu, maNhiemVu=ma_nv, maNhom=nhom)
    la_gv = _la_giang_vien_phu_trach(nguoi_dung, nhom)
    la_nhiem_vu_cua_gv = bool(nv.nguoiTao and nv.nguoiTao.vaiTro in ('giang_vien', 'quan_tri_vien'))
    la_sv_xoa_viec_nho = (_la_sinh_vien_trong_nhom(nguoi_dung, nhom) and not la_nhiem_vu_cua_gv)

    if not (la_gv or la_sv_xoa_viec_nho):
        return JsonResponse({'ok': False, 'error': 'Bạn không có quyền xóa nhiệm vụ này.'}, status=403)

    with transaction.atomic():
        PhanCongNhiemVu.objects.filter(maNhiemVu=nv).delete()
        LichSuNhiemVu.objects.filter(maNhiemVu=nv).delete()
        nv.delete()

    return JsonResponse({'ok': True, 'tienDoNhom': _tinh_tien_do_nhom(nhom)})