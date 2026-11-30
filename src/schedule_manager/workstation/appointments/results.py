from enum import Enum


class AppointmentCreateResult(str, Enum):
    CREATED = "created"
    WORKER_NOT_FOUND = "worker_not_found"
    NO_AVAILABLE_HOURS = "no_available_hours"
    APPOINTMENT_OVERLAP = "appointment_overlap"


class AppointmentSchedulingConflict(str, Enum):
    OK = "ok"
    NO_AVAILABLE_HOURS = "no_available_hours"
