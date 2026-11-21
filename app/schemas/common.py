from pydantic import BaseModel, ConfigDict


class ErrorResponse(BaseModel):
    detail: str

    model_config = ConfigDict(json_schema_extra={"examples": [{"detail": "Öğrenci bulunamadı."}]})


def error_responses(*codes: int) -> dict[int, dict]:
    """Swagger'da gösterilecek hata cevapları."""
    descriptions = {
        400: "Geçersiz istek",
        401: "Giriş yapılmamış veya oturum süresi dolmuş",
        403: "Yetki yok",
        404: "Kayıt bulunamadı",
        409: "Çakışma (tekrarlanan veya ilişkili kayıt)",
    }
    return {code: {"model": ErrorResponse, "description": descriptions[code]} for code in codes}


AUTH_ERRORS = error_responses(401, 403)
