from uuid import UUID

from schedule_manager.core.weekly_recurrence import WeeklyTimeRange


class WorkstationAvailabilityResponse(WeeklyTimeRange):
    id: UUID
    workstation_id: UUID
