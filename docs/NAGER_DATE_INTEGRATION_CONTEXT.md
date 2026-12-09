# Nager.Date v4 integration context

This document is a handoff for implementing the Nager.Date integration. It
records the current project contracts, the user's requirements, and unresolved
decisions. Do not treat unresolved items as permission to change the database
model or API contract.

## User requirements

- Integrate with **Nager.Date API v4**, not v3.
- Put the integration under
  `src/schedule_manager/unit/holidays/external_source_api/`.
- Hide Nager.Date's interface behind our own country enum and translate those
  values to the provider's country codes.
- Return application-owned holiday models, not provider response objects.
- Do not integrate the external source with appointment scheduling or other
  scheduling behavior.
- If the provider returns data that the local holiday table/model cannot
  represent, ask the user before adapting the local model or schema.

The project's existing appointment rules already use **locally stored**
holidays. The new external-source integration must not change those rules.

## Existing holiday behavior and model

Holidays are implemented under `unit/holidays/` and are scoped to a unit:

- The SQLAlchemy `Holiday` model stores `id`, `unit_id`, `name`, and `period`.
- `period` is a finite, non-empty, half-open PostgreSQL `TSTZRANGE`, normalized
  to UTC. The GiST exclusion constraint `no_overlapping_unit_holidays`
  prevents overlapping holidays within the same unit.
- The database snapshot is documented at migration `0000010` in
  `docs/DATABASE_SCHEMA.md`. Do not edit an applied migration; any approved
  schema change must use a new incremental migration.
- The existing `HolidayInput` and `HolidayResponse` schemas represent a named
  time interval. `HolidayResponse` also requires a local UUID and `unit_id`.
- The existing CRUD router is `/units/{unit_id}/holidays`. Reads require
  authentication; writes require unit ownership.
- Holiday CRUD and appointment interactions are described in
  `docs/HOLIDAYS.md` and `docs/APPOINTMENTS.md`.

Relevant files:

- `src/schedule_manager/unit/holidays/model.py`
- `src/schedule_manager/unit/holidays/schemas.py`
- `src/schedule_manager/unit/holidays/schema_translator.py`
- `src/schedule_manager/unit/holidays/service.py`
- `src/schedule_manager/unit/holidays/router.py`
- `src/schedule_manager/main.py`
- `src/schedule_manager/core/timezones.py`
- `src/schedule_manager/core/countries.py`
- `src/schedule_manager/unit/holidays/external_source_api/schemas.py`
- `src/schedule_manager/unit/holidays/external_source_api/schema_translator.py`
- `tests/core/test_countries.py`
- `src/schedule_manager/unit/service.py`
- `docs/DATABASE_SCHEMA.md`
- `docs/HOLIDAYS.md`

The `external_source_api/` package exists. Its initial transport DTO and JSON
parsers are implemented in `schemas.py` and `schema_translator.py`, with
focused parser tests. The Nager.Date country enum is implemented in
`src/schedule_manager/core/countries.py` and tested in
`tests/core/test_countries.py`. The two integration setup steps are complete:
`httpx` is a direct dependency, and `Settings` exposes the Nager.Date v4 base
URL and positive timeout from environment configuration. The HTTP client and
internal service remain pending.

## Nager.Date v4 contract observed

The v4 documentation currently describes this endpoint:

```text
GET /api/v4/Holidays/{CountryCode}/{Year}
```

The documented response fields are:

- `date` — calendar date, with no time or timezone.
- `name` — common English name.
- `countryCode` — ISO 3166-1 alpha-2 code.
- `nationalHoliday` — boolean.
- `subdivisionCodes` — nullable list of subdivision codes.
- `holidayTypes` — list; documented values include `Public`, `Bank`, `School`,
  `Authorities`, `Optional`, and `Observance`.

Reference: [Nager.Date API documentation](https://date.nager.at/Api). Verify the
current v4 contract and supported countries before implementation; do not use
v3 endpoints or response shapes.

The initial transport DTO mirrors all six documented response fields, keeping
the provider's country code as a string and preserving each field for
field-by-field review. This does not decide which metadata belongs in a later
application-level result contract.

## Gaps requiring user input

The local model cannot represent all documented v4 response data. In
particular, it has no `countryCode`, `nationalHoliday`, `subdivisionCodes`, or
`holidayTypes` fields. Also, the provider's `date` is not a UTC interval and
does not supply the local UUID or `unit_id` required by `HolidayResponse`.

Before changing the local table, persistence model, or existing holiday
response contract, show the user this mismatch and ask what should be
preserved. Do not silently drop provider fields or add fields/migrations on
their behalf.

Resolved decisions:

1. The initial public enum contains Brazil (`BR`), the United States (`US`),
   and Germany (`DE`). The application-owned `Country` enum is implemented in
   `core/countries.py`; each member maps to Nager.Date's ISO 3166-1 alpha-2
   country code.
2. External-source results will use a separate application DTO rather than
   `HolidayResponse`. The DTO is not a persisted holiday and does not require
   a local UUID or `unit_id`.
3. The integration will initially be an internal provider client/service,
   without a new public HTTP endpoint.
4. If an external holiday is persisted later, a provider calendar date should
   become an all-day interval for the unit: local midnight at the start of the
   date through local midnight on the following date, normalized to UTC.

Choices still to clarify:

1. Which provider metadata fields should remain in the final application-level
   result contract and how they should be used. The transport DTO currently
   preserves all documented fields so they can be reviewed individually.
2. Whether subdivision filtering or filtering by holiday type is in scope.
3. Whether persistence and import/sync behavior will be added in a later phase,
   and, if so, which operation owns merging and conflict handling.

## Suggested implementation sequence after clarification

1. Reconfirm the current v4 endpoint, JSON schema, country catalog, and error
   behavior from the provider's documentation.
2. The public country enum and its explicit alpha-2 country-code values are
   implemented in `core/countries.py`. Use this enum in the provider client
   rather than exposing provider response values as the application interface.
3. Agree on the external result DTO and whether it is distinct from the
   persisted `Holiday`/`HolidayResponse`.
4. Resolve the provider-field mismatch with the user before any local schema
   change. If approved, add a new migration rather than editing revisions up
   to `0000010`.
5. Implement the provider adapter inside
   `unit/holidays/external_source_api/`, following existing project layering.
   Keep provider JSON types behind that boundary and surface failures
   explicitly.
6. If date-to-interval conversion is approved, use the unit's required IANA
   timezone; keep persisted instants in UTC and test DST boundaries.
7. Add focused tests for country-code mapping, v4 response parsing, provider
   errors, date/timezone conversion if in scope, and the agreed output shape.
   Do not add scheduling integration.
8. Update the holiday documentation and run the relevant tests, Ruff, and
   Pyright.
