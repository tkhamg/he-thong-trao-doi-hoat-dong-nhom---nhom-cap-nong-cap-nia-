import os

from django.core.exceptions import ValidationError

MAX_UPLOAD_SIZE = 50 * 1024 * 1024  # 50MB (MOD-05-03)

# Danh sách định dạng cho phép - chỉnh theo thống nhất của nhóm
ALLOWED_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".csv",
    ".zip", ".rar", ".7z", ".png", ".jpg", ".jpeg", ".gif",
}


def validate_file_size(f):
    if f.size > MAX_UPLOAD_SIZE:
        raise ValidationError(
            "Tệp %(size).1f MB vượt quá dung lượng tối đa %(max)d MB.",
            code="file_too_large",
            params={"size": f.size / 1024 / 1024, "max": MAX_UPLOAD_SIZE // 1024 // 1024},
        )


def validate_file_extension(f):
    ext = os.path.splitext(f.name)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationError(
            "Định dạng '%(ext)s' không được hỗ trợ.",
            code="bad_extension",
            params={"ext": ext or "không rõ"},
        )