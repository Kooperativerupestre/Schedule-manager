from schedule_manager.core.errors import ConflictError, NotFoundError


class WorkstationExceptionConflictError(ConflictError):
    pass


class WorkstationExceptionNotFoundError(NotFoundError):
    pass
