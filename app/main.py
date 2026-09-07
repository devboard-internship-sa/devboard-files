from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config.internal import verify_internal_service_key
from app.config.minio import get_storage_service
from app.config.settings import settings
from app.routers.files import router as files_router
from app.routers.internal import router as internal_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    storage_service = get_storage_service()
    storage_service.verify_bucket_security(settings.MINIO_BUCKET_NAME)

    yield


app = FastAPI(title="DevBoard Files", lifespan=lifespan)

origins = [settings.DEVBOARD_ISSUE_TRACKER_URL]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(files_router)
app.include_router(internal_router)


@app.get("/", dependencies=[Depends(verify_internal_service_key)])
def read_root():
    return {"message": "DevBoard Files Microservice Running"}
