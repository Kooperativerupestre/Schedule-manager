# Workstation availability

Each workstation can have multiple weekly availability intervals. Every interval belongs to one workstation and is persisted in the `workstation_availabilities` table with its own ID and a PostgreSQL `TSRANGE`, which stores local clock values without a timezone.

## Weekly recurrence representation

The reusable `WeeklyTimeRange` model, `Weekday` enum, and anchor constants live in `schedule_manager.core.weekly_recurrence`, outside the workstation domain so other domains can use the same representation. API inputs contain a weekday and timezone-neutral start/end times. They are encoded in a `TSRANGE` using a fixed calendar anchor only to represent the weekday and clock values; when scheduling appointments, the recurrence is interpreted in the workstation unit's IANA timezone. Thus a weekly `09:30` opening remains `09:30` in that unit across daylight-saving changes.

To represent recurrence with a range, all weekly intervals use the first ISO week of 2000 as a fixed anchor: Monday, January 3 through Sunday, January 9. Each interval is half-open (`[start, end)`), so adjacent intervals do not overlap. Intervals that cross midnight are currently rejected; supporting overnight recurring intervals requires deciding how to represent them and is intentionally deferred.

## Rules and concurrency

Only a unit owner may create, update, or delete availability intervals for workstations in that unit. Any unit member may list or inspect them. The database enforces non-overlap for each workstation with a GiST exclusion constraint over `workstation_id` and the range. Overlapping intervals for different workstations are allowed. The exclusion constraint is authoritative under concurrent writes; rejected overlaps return HTTP 409. Deleting a workstation cascades to its availability intervals.

Appointment scheduling locks the workstation's availability rows with `SELECT FOR UPDATE` and retains those locks until transaction completion. Updating or deleting a locked interval therefore waits until that scheduling attempt commits. A booking must fit inside one entry; adjacent entries are not combined. Availability changes do not invalidate appointments that were already created. Appointment overlaps are not checked with a preliminary query: the appointments exclusion constraint decides them atomically on insert.

Date-specific workstation exceptions are documented and exposed through the same workstation scope. An exception is an absolute UTC interval, not a weekly recurrence, so the same calendar interval in different years is distinct. Its status is `open` or `closed`; closed exceptions override weekly hours, while open exceptions allow scheduling outside them. An open exception extends a weekly interval when their boundaries touch or overlap, with no gap. In that case appointments may span the combined interval. Exceptions cannot overlap one another for the same workstation, regardless of status.

## HTTP API

- `POST /workstations/{workstation_id}/availability` accepts `weekday`, `start_time`, and `end_time`, and returns the created interval including its ID.
- `GET /workstations/{workstation_id}/availability` lists the workstation's intervals; `GET /workstations/{workstation_id}/availability/{availability_id}` retrieves one.
- `PUT /workstations/{workstation_id}/availability/{availability_id}` replaces an interval's weekday and times; `DELETE` on the same path removes it.

The authenticated user must be a unit member to read availability and a unit owner to create, replace, or delete it.

The exception CRUD is under `/workstations/{workstation_id}/exceptions`. It accepts timezone-aware `begin_at`, `end_at`, and `status` (`open` or `closed`); unit members may list or inspect exceptions, while only unit owners may create, replace, or delete them. The database enforces non-overlap with a GiST exclusion constraint.
