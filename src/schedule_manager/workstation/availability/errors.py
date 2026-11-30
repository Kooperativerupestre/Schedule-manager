from schedule_manager.core.errors import ConflictError, NotFoundError


class WorkstationAvailabilityConflictError(ConflictError):
    pass


class WorkstationAvailabilityNotFoundError(NotFoundError):
    pass
