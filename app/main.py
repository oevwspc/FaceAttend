from fastapi import FastAPI

from app.database.connection import Base, engine
from app.models.student import Student
from app.api.routes.students import router as student_router


app = FastAPI(
    title="FaceAttend API",
    description="Yüz tanıma destekli yoklama sistemi API'si",
    version="0.2.0",
)


@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)


@app.get("/api/v1/health", tags=["System"])
def health_check():
    return {
        "status": "ok",
        "service": "FaceAttend API",
        "version": "0.2.0",
    }


app.include_router(student_router)