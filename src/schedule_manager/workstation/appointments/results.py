from enum import Enum


class AppointmentCreateResult(str, Enum):
    CREATED = "created"
    WORKER_NOT_FOUND = "worker_not_found"
    NOT_CREATED = "not_created"
