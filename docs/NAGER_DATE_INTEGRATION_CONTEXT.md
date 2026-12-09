# Nager.Date v4 integration context

This document is a handoff for the implemented Nager.Date integration. It
records the current project contracts, the user's requirements, implementation
decisions, and potential future scope. Do not treat future-scope items as
permission to change the database model or API contract.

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
- `src/schedule_manager/unit/holidays/external_source_api/client.py`
- `src/schedule_manager/unit/holidays/external_source_api/results.py`
- `src/schedule_manager/unit/holidays/external_source_api/schemas.py`
- `src/schedule_manager/unit/holidays/external_source_api/schema_translator.py`
- `tests/core/test_countries.py`
- `tests/unit/holidays/external_source_api/test_client.py`
- `tests/unit/holidays/external_source_api/test_schema_translator.py`
- `tests/unit/holidays/test_router.py`
- `tests/unit/holidays/test_service.py`
- `src/schedule_manager/unit/service.py`
- `docs/DATABASE_SCHEMA.md`
- `docs/HOLIDAYS.md`

The `external_source_api/` package exists. Its initial transport DTO and JSON
parsers are implemented in `schemas.py` and `schema_translator.py`, with
focused parser tests. The Nager.Date country enum is implemented in
`src/schedule_manager/core/countries.py` and tested in
`tests/core/test_countries.py`. Units now require a country code from this
enum; it is stored as `VARCHAR(2)` rather than a PostgreSQL enum, so extending
the application enum does not require changing the database type. A holiday
already belongs to one unit through `unit_id`, so its country is obtained from
that unit. Keeping a second country column on holidays would duplicate the
same fact and allow it to disagree with the owning unit. The country is
therefore stored only on units and passed explicitly to the provider client.
The same rationale is recorded in migration `0000011`. The two integration
setup steps are complete:
`httpx` is a direct dependency, and `Settings` exposes the Nager.Date v4 base
URL and positive timeout from environment configuration.

`NagerDateClient` is implemented with an async HTTPX client and context-manager
cleanup. `get_health()` probes `/Countries/Available` and returns
`NagerDateHealthStatus`: successful responses map to `OK`, 5xx responses to
`EXTERNAL_SERVER_ERROR`, and request/network errors to `UNAVAILABLE`. Client
4xx responses raise `httpx.HTTPStatusError`. This is a health probe using an
existing API endpoint; Nager.Date does not document a dedicated health
endpoint. No connection/retry method is used.

`supports_country(Country)` calls `/Countries/{countryCode}`, translating via
the application enum. A 404 returns `False`; other non-success HTTP responses
are raised. `get_holidays(Country, year)` requests the v4 holiday list and
validates its response. Invalid provider JSON is surfaced as
`NagerDateResponseError`.

The provider DTO preserves all six Nager.Date response fields. The translator
to the existing Schedule Manager `HolidayInput` deliberately keeps only
`name`, `begin_at`, and `end_at`; provider-only metadata remains available on
the provider DTO and is not added to the local holiday model. The canonical
policy for date conversion, national-only filtering, owner authorization,
idempotency, and overlap conflicts is documented in
[HOLIDAYS](HOLIDAYS.md#nager-date-annual-import-policy); keep those rules there
rather than duplicating their details in this handoff.

The annual import is implemented in `HolidayService.import_year()` and
exposed by the holidays router. It verifies the requester is a unit owner,
queries Nager.Date using the unit country, checks returned country codes,
translates holidays using the unit timezone, and applies the canonical import
policy atomically. Provider HTTP or response errors are returned as `502`;
holiday overlaps are returned as `409`.

### Annual import implementation: what and why

The public operation is
`POST /units/{unit_id}/holidays/import?year={year}`. It returns the local
`HolidayResponse` records that were created or matched to exact existing
holidays. The implementation is split across the external client, holiday
service, and router so provider transport/parsing, domain policy, and HTTP
error handling remain in their existing layers.

1. The client requests
   `GET /Holidays/{countryCode}/{year}` with the unit's application-owned
   `Country` value and parses the response into the existing provider DTO. It
   raises `NagerDateResponseError` for malformed JSON or a response that does
   not match that DTO. This makes provider failures explicit instead of
   returning incomplete or success-shaped data.
2. The service checks that the unit exists and that the requester owns it
   before making the external request. This prevents an unauthorized caller
   from using the import operation to trigger provider traffic. The response
   country codes are then checked against the unit's country so an unexpected
   provider response cannot be imported into the wrong unit.
3. Provider DTOs are translated to the existing `HolidayInput`, using the
   unit's timezone. Only national holidays are translated because units do not
   record a subdivision; regional applicability therefore cannot be inferred
   safely. The exact date-to-interval policy is documented in
   [HOLIDAYS](HOLIDAYS.md#nager-date-annual-import-policy). No provider-only
   fields or country column were added to `Holiday`: its unit already
   determines its country, and the existing model represents the agreed name
   and interval without a schema change.
4. After the network request, ownership is checked again through the existing
   unit-locking write path. This avoids holding a database row lock during
   network I/O while still revalidating authorization before persistence.
   The import compares translated records using the fields represented by the
   local holiday model. Exact matching and repeat-import behavior are defined
   in the canonical policy. This key is deliberately based on local model
   fields; the provider DTO has no persisted external identifier.
5. New records are written inside a savepoint for the whole import. If any
   conflict covered by the canonical policy occurs, the savepoint removes
   every record newly written by that import. Existing holidays are never
   edited or deleted. The operation is additive rather than a synchronization
   or upsert because the local model does not track provider identity and
   replacing user-managed holidays was not part of the approved behavior.
6. The router maps provider transport/status and invalid-response errors to
   `502 Bad Gateway`; domain authorization, not-found, and overlap errors use
   the application's existing error handling. The detailed externally
   observable import policy remains canonical in
   [HOLIDAYS](HOLIDAYS.md#nager-date-annual-import-policy).

Focused tests cover the client path and response parsing, service
authorization/country/timezone behavior, national-only filtering, idempotency,
atomic overlap rollback, and router authentication/argument forwarding. See
`tests/unit/holidays/external_source_api/test_client.py`,
`tests/unit/holidays/test_service.py`, and
`tests/unit/holidays/test_router.py`.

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

The current v4 contract was checked against the
[Nager.Date API documentation](https://date.nager.at/Api) and its
[Community v4 OpenAPI schema](https://nagerholidays.com/openapi/community-v4.json).
Recheck the contract if the provider changes it; do not use v3 endpoints or
response shapes.

The transport DTO mirrors all six documented response fields, keeps the
provider's country code as a string, and preserves each field. `Country` on
the owning unit is the application's country source of truth; the provider
DTO's `country_code`, `national_holiday`, `subdivision_codes`, and
`holiday_types` are not copied to `HolidayInput` or persisted `Holiday`.

## Provider data intentionally not persisted

The persisted `Holiday` cannot represent provider-only metadata, nor does the
external response provide the local UUID or `unit_id` required by
`HolidayResponse`. These fields remain in the provider DTO and are
intentionally not copied into the existing Schedule Manager holiday model.
Do not add provider metadata to the local table or response contract without
asking first.

Resolved decisions:

1. The initial public enum contains Brazil (`BR`), the United States (`US`),
   and Germany (`DE`). The application-owned `Country` enum is implemented in
   `core/countries.py`; each member maps to Nager.Date's ISO 3166-1 alpha-2
   country code.
2. Translate external-source holidays to the existing application-owned
   `HolidayInput`, not `HolidayResponse`. The input is not a persisted holiday
   and does not require a local UUID or `unit_id`.
3. An annual holiday import service and public HTTP router are implemented.
4. See the canonical import policy in
   [HOLIDAYS](HOLIDAYS.md#nager-date-annual-import-policy) for the agreed
   date conversion and import behavior.
5. The client health probe uses `/Countries/Available`. It returns `OK` for
   2xx, `EXTERNAL_SERVER_ERROR` for 5xx, and `UNAVAILABLE` for request errors.
   It does not retry. Client 4xx errors are raised; for country lookup, 404
   specifically means unsupported country and returns `False`.
6. The external DTO preserves all provider metadata. The translated
   `HolidayInput` contains only the agreed Schedule Manager fields: `name`,
   `begin_at`, and `end_at`. Country belongs to `Unit`, not to `Holiday`.

Potential future scope (not part of this import):

1. The current import keeps all national holidays, regardless of
   `holidayTypes`. Add type filtering only if it becomes a defined product
   requirement.
2. A future synchronization operation could update or remove previously
   imported holidays, but would need an explicit policy and a way to distinguish
   provider-managed records from user-managed holidays.
