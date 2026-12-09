import os
from django.core.exceptions import ValidationError


def validate_file_size_and_ext(value):
    ext = os.path.splitext(value.name)[1].lower()
    valid_extensions = [
        ".pdf", ".doc", ".docx", ".xls", ".xlsx",
        ".ppt", ".pptx", ".zip", ".rar", ".txt",
        ".png", ".jpg", ".jpeg",
    ]
    if ext not in valid_extensions:
        raise ValidationError(f"Định dạng file '{ext}' không được hỗ trợ.")
    if value.size > 15 * 1024 * 1024:
        raise ValidationError("Dung lượng tệp tối đa cho phép là 15MB.")
