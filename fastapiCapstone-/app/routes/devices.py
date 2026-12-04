from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, Path, Query, status

from app.auth import get_current_user, require_admin
from app.dependencies import get_device_service
from app.db.models import UserRow
from app.logging_config import safe_device_id
from app.models import DeviceCreate, DeviceResponse, DeviceStatus, DeviceSummary, DeviceType, StatusUpdate
from app.services.device_service import DeviceService
from app.services.probe import simulate_device_probe


router = APIRouter(
	prefix="/devices",
	tags=["devices"],
	dependencies=[Depends(get_current_user)],
)
logger = structlog.get_logger(__name__)


@router.post(
	"",
	response_model=DeviceResponse,
	status_code=status.HTTP_201_CREATED,
	responses={409: {"description": "A device with this ID already exists"}},
)
def register_device(
	device: DeviceCreate,
	service: DeviceService = Depends(get_device_service),
	_admin: UserRow = Depends(require_admin),
) -> DeviceResponse:
	logger.info("device_registration_requested", device_id=safe_device_id(device.device_id))
	return service.register(device)


@router.get("", response_model=list[DeviceResponse])
def list_devices(
	status: DeviceStatus | None = None,
	device_type: DeviceType | None = None,
	search: Annotated[str | None, Query(max_length=255)] = None,
	limit: int | None = Query(default=None, ge=1, le=100),
	offset: int | None = Query(default=None, ge=0),
	service: DeviceService = Depends(get_device_service),
) -> list[DeviceResponse]:
	return service.list(status=status, device_type=device_type, search=search, limit=limit, offset=offset)


@router.get("/summary", response_model=DeviceSummary)
def get_device_summary(
	service: DeviceService = Depends(get_device_service),
) -> DeviceSummary:
	return service.get_device_summary()


@router.get(
	"/{device_id}",
	response_model=DeviceResponse,
	responses={404: {"description": "Device not found"}},
)
def get_device(
	device_id: Annotated[str, Path(min_length=1, max_length=255)],
	service: DeviceService = Depends(get_device_service),
) -> DeviceResponse:
	return service.get_device(device_id)


@router.get(
	"/{device_id}/probe",
	responses={404: {"description": "Device not found"}},
)
async def probe_device(
	device_id: Annotated[str, Path(min_length=1, max_length=255)],
	service: DeviceService = Depends(get_device_service),
) -> dict[str, str | bool]:
	service.get_device(device_id)
	return await simulate_device_probe(device_id)


@router.patch(
	"/{device_id}/status",
	response_model=DeviceResponse,
	responses={404: {"description": "Device not found"}},
)
def update_device_status(
	device_id: Annotated[str, Path(min_length=1, max_length=255)],
	status_update: StatusUpdate,
	service: DeviceService = Depends(get_device_service),
	_admin: UserRow = Depends(require_admin),
) -> DeviceResponse:
	return service.update_status(device_id, status_update)
