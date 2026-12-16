# Workstation appointments

Appointments are a workstation subdomain, persisted in the existing `appointments` table. An appointment has a maker, assigned worker, workstation, half-open time period (`[begin, end)`), and one of `pending`, `cancelled`, or `successful`.

## Timezone and ranges

All application datetimes must be timezone-aware and UTC. Naive values are invalid; values with another explicit offset are normalized to UTC. PostgreSQL stores appointment periods as `TSTZRANGE`. Periods must be non-empty, finite, lower-inclusive, and upper-exclusive. Adjacent appointments (one ending when another begins) do not overlap.

`AppointmentService.get_in_range` returns appointments whose periods overlap the requested range, including appointments that begin before the range but extend into it. Canceled appointments remain retrievable, but do not prevent scheduling.

## Scheduling and concurrency

`WorkstationService.can_schedule` (implemented by the appointments subdomain) is an advisory read that returns whether a single weekly availability entry covers the requested period and no active appointment currently overlaps it. It is not a reservation and its result can become stale immediately.

Unit holiday periods also make overlapping appointment periods unavailable across every workstation in that unit. An open workstation exception takes precedence over a holiday for the time covered by the exception: a holiday overlap is allowed only when the overlapping part of the appointment is covered by open exception intervals. Closed exceptions continue to reject appointments. Appointment scheduling locks the unit row while checking holidays; holiday create, update, and delete operations lock that same row so a holiday write cannot race past the check. Weekly availability is matched against the appointment's local weekday and clock time in the unit's timezone, regardless of the timezone offset used by the client. A holiday conflict is reported as `NO_AVAILABLE_HOURS` by both `can_schedule` and appointment creation.

`AppointmentService.create` coordinates on the workstation row and locks its weekly availability and exception rows with `SELECT FOR UPDATE`. Closed exceptions override weekly availability and reject any overlapping appointment. Open exceptions allow an appointment wholly within the exception; they can also extend a weekly availability interval when the ranges touch or overlap, allowing an appointment to span both intervals. A positive gap is never bridged. Without an exception extension, the complete appointment must fit within a single weekly availability entry for the same weekday; adjacent weekly entries are not combined. Schedule mutations lock the same workstation row, so inserts, updates, and deletes cannot race an in-progress scheduling decision, including when a schedule row does not yet exist. Existing appointments remain valid if availability or exceptions are later changed.

The service does not query appointments for an overlap before inserting. PostgreSQL's `no_overlapping_appointments` exclusion constraint is the atomic source of truth; an exclusion violation becomes `AppointmentCreateResult.APPOINTMENT_OVERLAP`. The service returns `AppointmentCreateResult.NO_AVAILABLE_HOURS` when no single weekly entry covers the requested period, and `AppointmentCreateResult.WORKER_NOT_FOUND` when the composite worker/workstation foreign key rejects the assignment. Successful insertion returns `AppointmentCreateResult.CREATED`; other database errors are raised. The database operation is isolated in a savepoint so a rejected appointment does not invalidate the caller's transaction.

The exclusion constraint is scoped to one workstation and excludes canceled appointments. Concurrency tests must use independent sessions/connections and verify that simultaneous overlapping requests cannot create more than one active appointment.

## Cancellation and completion

Only the appointment maker, its assigned worker, or a unit owner can cancel it. Only its assigned worker can mark it successful. These transitions apply only while the appointment is pending and use an atomic conditional update. The service returns a result enum that distinguishes success, missing appointments, unauthorized requests, and appointments already canceled or completed. Deleting a worker keeps appointment history and clears the worker assignment; that detached appointment can still be canceled by its maker or a unit owner but cannot be completed by a worker.

Migration `0000006` adds worker assignment to the existing appointments table and requires the table to be empty when applied because existing appointments cannot be safely assigned to workers automatically.

## HTTP API

The authenticated endpoints are nested under `/workstations/{workstation_id}/appointments`. Users must be unit members to list, create, inspect, or delete appointments at a workstation. New appointments use the authenticated user as their maker; the maker ID is not accepted from the request body.

- `POST /workstations/{workstation_id}/appointments` accepts `worker_id`, `begin_at`, and `end_at`, then creates an appointment using the authenticated user as maker. It returns `{"result": "created"}` (201), `{"result": "appointment_overlap"}` or `{"result": "no_available_hours"}` (200), or `{"result": "worker_not_found"}` when the worker is not assigned to that workstation (404).
- `GET /workstations/{workstation_id}/appointments?begin_at=...&end_at=...` lists overlapping appointments.
- `GET /workstations/{workstation_id}/appointments/availability?begin_at=...&end_at=...` returns the advisory `can_schedule` result.
- `GET` and `DELETE /workstations/{workstation_id}/appointments/{appointment_id}` inspect or remove one appointment.
- `POST /workstations/{workstation_id}/appointments/{appointment_id}/cancel` and `/complete` return the service action result enum. Cancellation/completion authorization is based on the appointment maker, assigned worker, or unit owner as described above, not on general unit membership.
