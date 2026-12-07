from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET, require_POST

from .forms import DocumentUploadForm, MessageForm
from .models import GroupDocument, GroupMessage
from .permissions import get_group_for_member

PAGE_SIZE = 30


def _msg_json(m):
    return {
        "id": m.id,
        "sender_id": m.sender_id,
        "sender": m.sender.get_username(),
        "content": m.content,
        "created_at": m.created_at.isoformat(),
    }


def _doc_json(d):
    return {
        "id": d.id,
        "name": d.original_name,
        "size": d.size,
        "uploader": d.uploader.get_username(),
        "created_at": d.created_at.isoformat(),
        "download_url": f"/collab/groups/{d.group_id}/documents/{d.id}/download/",
    }


# MOD-05-01 Gửi tin nhắn nhóm
@login_required
@require_POST
def send_message(request, group_id):
    group = get_group_for_member(request.user, group_id)
    form = MessageForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors.get_json_data()}, status=400)
    msg = GroupMessage.objects.create(group=group, sender=request.user, content=form.cleaned_data["content"])
    return JsonResponse(_msg_json(msg), status=201)


# MOD-05-02 Xem lịch sử trò chuyện (phân trang kiểu cursor: ?before=<id>)
@login_required
@require_GET
def message_history(request, group_id):
    group = get_group_for_member(request.user, group_id)
    qs = GroupMessage.objects.filter(group=group).select_related("sender")
    before = request.GET.get("before")
    if before:
        if not before.isdigit():
            return JsonResponse({"errors": "before phải là số"}, status=400)
        qs = qs.filter(id__lt=int(before))
    page = list(qs.order_by("-id")[: PAGE_SIZE + 1])
    has_more = len(page) > PAGE_SIZE
    page = page[:PAGE_SIZE][::-1]  # trả về theo thứ tự cũ -> mới
    return JsonResponse({"messages": [_msg_json(m) for m in page], "has_more": has_more})


# MOD-05-03 Tải tài liệu lên nhóm (tối đa 50MB)
@login_required
@require_POST
def upload_document(request, group_id):
    group = get_group_for_member(request.user, group_id)
    form = DocumentUploadForm(request.POST, request.FILES)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors.get_json_data()}, status=400)
    f = form.cleaned_data["file"]
    doc = form.save(commit=False)
    doc.group, doc.uploader = group, request.user
    doc.original_name, doc.size = f.name[:255], f.size
    doc.save()
    return JsonResponse(_doc_json(doc), status=201)


@login_required
@require_GET
def list_documents(request, group_id):
    group = get_group_for_member(request.user, group_id)
    docs = GroupDocument.objects.filter(group=group).select_related("uploader")
    return JsonResponse({"documents": [_doc_json(d) for d in docs]})


@login_required
@require_GET
def download_document(request, group_id, doc_id):
    group = get_group_for_member(request.user, group_id)
    doc = get_object_or_404(GroupDocument, pk=doc_id, group=group)
    try:
        return FileResponse(doc.file.open("rb"), as_attachment=True, filename=doc.original_name)
    except FileNotFoundError:
        raise Http404("Tệp không còn tồn tại.")