import os

from django.core.exceptions import ValidationError

MAX_UPLOAD_SIZE = 50 * 1024 * 1024
ALLOWED_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".csv",
    ".zip", ".rar", ".7z", ".png", ".jpg", ".jpeg", ".gif",
}

FORM_ALLOWED_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".zip", ".rar",
    ".txt", ".png", ".jpg", ".jpeg",
}
FORM_MAX_UPLOAD_SIZE = 15 * 1024 * 1024


def validate_file_size(file):
    if file.size > MAX_UPLOAD_SIZE:
        raise ValidationError(
            "Tệp %(size).1f MB vượt quá dung lượng tối đa %(max)d MB.",
            code="file_too_large",
            params={"size": file.size / 1024 / 1024, "max": MAX_UPLOAD_SIZE // 1024 // 1024},
        )


def validate_file_extension(file):
    ext = os.path.splitext(file.name)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationError(
            "Định dạng '%(ext)s' không được hỗ trợ.",
            code="bad_extension",
            params={"ext": ext or "không rõ"},
        )


def validate_file_size_and_ext(value):
    ext = os.path.splitext(value.name)[1].lower()
    if ext not in FORM_ALLOWED_EXTENSIONS:
        raise ValidationError(f"Định dạng file '{ext}' không được hỗ trợ.")
    if value.size > FORM_MAX_UPLOAD_SIZE:
        raise ValidationError("Dung lượng tệp tối đa cho phép là 15MB.")
