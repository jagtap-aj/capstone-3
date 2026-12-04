from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.dependencies import get_device_repository
from app.models import AlertResponse
from app.repositories.contracts import DeviceRepository


router = APIRouter(
	prefix="/alerts",
	tags=["alerts"],
	dependencies=[Depends(get_current_user)],
)


@router.get("", response_model=list[AlertResponse])
def list_alerts(
	repository: DeviceRepository = Depends(get_device_repository),
) -> list[AlertResponse]:
	return repository.list_alerts()