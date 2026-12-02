from schedule_manager.core.errors import ConflictError, NotFoundError


class HolidayConflictError(ConflictError):
    pass


class HolidayNotFoundError(NotFoundError):
    pass
