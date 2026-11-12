# Quantified Self

Bordercore's `/quantified-self/` app records weight, blood pressure, resting heart rate, HRV, steps, and timestamped
sleep awakenings. It includes a dashboard, tracker detail views, editable history,
night completeness review, CSV preview/import, and CSV export. The Wumpus listener
is intentionally not included.

## Setup

Use the intended environment's Django settings/database. Apply the migration with
`python manage.py migrate quantified_self` and build frontend assets with
`NODE_ENV=production npm run vite:build` from `bordercore/`. Deploy both code and
assets together. No scheduler, new Python dependency, or new frontend package is
required. All records are scoped to the signed-in account.

## Measurement rules

- Weight preserves entered lb/kg values and stores normalized kilograms using
  decimal arithmetic. Charts use the selected display unit.
- Blood pressure stores systolic/diastolic together, with optional pulse. Repeated
  measurements on the same day or at the same time remain separate records.
- A measurement date is required; a time is optional. Missing times are not
  converted to midnight. Known times have an IANA timezone and resolved UTC time.
- Ambiguous daylight-saving times require an explicit `utc_offset`; nonexistent
  local times are rejected. Dates before 1900 and future observations are rejected.
- Chart points show daily means, and selecting a day shows individual readings.
  The seven-day trend averages the daily means that exist in that calendar window,
  including up to six days before the selected chart range. Missing days never
  contribute zero. BP summary averages are per reading and show both reading and
  day counts.
- Weight display preference is remembered in this browser and included in the
  bookmarkable filter URL. Latest-reading cards are all-time; charts use the range.

## Nights

A night is a fixed noon-to-noon window in `America/New_York`, labeled by its morning
date. For example, noon October 20 through just before noon October 21 is the
night ending October 21. This is a reporting window, not a sleep-duration estimate.
UTC timestamps distinguish the two occurrences of a local clock time at fall-back.

Unreviewed empty nights are missing data, not zero. Mark a night complete to confirm
its count, including zero. Incomplete and unreviewed nights do not enter the nightly
average, but their recorded events remain visible in charts. New/edited/excluded
events reopen affected nights. Night-review writes require the displayed revision
and reject stale or partially conflicting bulk reviews atomically.

Records can be excluded and restored through Edit. They are retained in history and
exports, with their source identity, so replay cannot resurrect an accidental press.

## Future listener API

`POST /api/quantified-self/awakenings/` uses Bordercore's existing DRF authentication
(`Authorization: Token <token>` for automation; session authentication requires CSRF).
Example JSON:

```json
{
  "source": "Wumpus bedroom button",
  "external_id": "a-stable-unique-event-id",
  "timestamp": "2026-10-21T02:15:00-04:00",
  "note": ""
}
```

All three identity/time fields are required. The authenticated account owns the
record. A new event returns 201. Replaying the same source and external ID returns
200 and the existing record without overwriting website corrections or exclusions.
Automatic switch presses create awakenings only from **22:00 inclusive to 09:00
exclusive in America/New_York**, with daylight saving handled by the timezone.
The filter uses the supplied occurrence timestamp, not the time a delayed request
arrives. Valid daytime presses return HTTP 200 with
`{"status": "ignored", "reason": "outside_sleep_window"}`; the listener should
acknowledge them without retrying. They create no observation, source, or night and
do not change night completeness. Manual entries and CSV imports remain unrestricted.

Every valid delivery, including daytime tests and retries, is logged through
`bordercore.quantified_self.views`: receipt first, then `recorded`, `duplicate`, or
`ignored`. Logs include the account ID, source, external event ID, and New York
occurrence timestamp. A receipt is retained even if the subsequent database write
fails. Development logs go to the server console; production logs go to
`/var/log/django/bordercore.log` under the existing rotation policy. Daytime test
presses are diagnostic log entries, not awakening rows.

IDs must identify occurrences, not device names or rounded timestamps. Distinct IDs
at nearby times remain distinct events. Capture and durable retry are the future
listener's responsibility. There is no listener status/heartbeat UI until it exists.

## CSV

Download the tracker-specific template from Imports. Files must be UTF-8, at most
2 MB and 5,000 records. Date format is `YYYY-MM-DD`; awakening timestamps need an
explicit UTC offset. Optional `source` values in rows override the import-level
source name, allowing exports to retain mixed provenance. Optional external IDs
are scoped to source and tracker.

Preview creates only import metadata, not readings. Confirmation revalidates and
commits atomically. Existing IDs never overwrite records; equal measurements without
matching IDs are flagged as possible duplicates and skipped unless explicitly
selected. Replaying a committed file returns its prior result. A changed filename
does not bypass content-based detection. Imports do not mark nights complete.

Exports include excluded records, original units, known-time precision, timezone,
source, and external ID. `csv_format=bordercore-v1` marks exported strings escaped
with a leading apostrophe to prevent spreadsheet formula execution. Reimport removes
that escape exactly, preserving notes, IDs, source names, and offsets. Do not add the
format marker to third-party files unless using the same encoding.

## Apple Health ZIP

Select **Apple Health ZIP** in Imports and upload the iPhone's Export All Health
Data archive. Preview shows totals for weight, blood pressure, resting heart rate,
HRV (SDNN), steps, and sleep intervals, with new/existing counts,
sources, date ranges, pairing warnings, and up to 50 recent readings. The preview
shows counts for each tracker/source pair, with checkboxes and a selected
new/existing total. Choices from the last successful Apple Health import are
preselected for the same account, including across browsers. New pairs start
unchecked; selections remain editable before confirmation. Successful imports
remember both selections and deselections, while retaining defaults for pairs
absent from the current export. Failed imports and previews do not change defaults.
Existing import receipts supply initial defaults from the last imported pairs;
no schema migration is needed. For example, choose only Google Health for sleep while choosing
other sources for weight. Confirm saves only the selected pairs atomically.
Partial selections receive their own repeat-safe import batch; omitted sources
remain available on a later upload. The commit API accepts `selection` as a list
of `{ "kind": "sleep", "source": "Apple Health · Google Health" }` objects.
Empty, null, or unknown selections are rejected. Omitting `selection` retains the
legacy all-source API behavior. Pulse, workouts, and clinical data are not imported.
Migration `0002` adds resting-heart-rate (bpm) and HRV SDNN (ms) tables.
Apply it before serving the updated dashboard. Re-uploading an older export adds
the newly supported metrics while skipping previously imported weight and pressure.

Migration `0003` adds sleep sessions and stage intervals. Apply it before serving
the sleep dashboard. Sleep is available on the overview and its own detail page,
with duration, a seven-calendar-day average, stage intervals, and switch-press
markers. Select a source to inspect its estimates; different sources are never
added together. Missing nights and in-bed-only records do not imply sleep duration.

Apple Health sleep imports `HKCategoryTypeIdentifierSleepAnalysis`: awake, core
(light), deep, REM, unspecified asleep, and in-bed intervals. Identity includes
source, UTC start/end, and stage, so reimporting is safe. Overlapping intervals
within a source are unioned; awake takes precedence, detailed stages override
unspecified asleep, and conflicting detailed stages become unspecified asleep.
In-bed coverage is reported independently and never added to time asleep.

Apple Health copies from `Google Health` are also checked against the same user's
direct `Google Health` import. Identical start/end/stage intervals are skipped;
in-bed intervals are skipped when their bounds exactly match a Google sleep
session. This check includes excluded records, runs again at commit, and does not
merge sources or treat mere overlap as a duplicate. Other sources remain independent.

The one-time Google Health data load retains session totals and stage provenance.
Overlapping Google session estimates prefer `sleep_session_v2` over v1; other
ties prefer the source's update time. Nonoverlapping sessions, including naps,
remain included. Reported sleep duration can differ from summed stage durations.
There is no Google Takeout upload workflow. Sleep morning dates use the same
New York noon-to-noon window as awakenings; elapsed durations use UTC, including
across daylight-saving changes. Device-detected awake stages remain separate from
button presses and do not mark an awakening night complete.

The importer streams only `apple_health_export/export.xml` (or root `export.xml`)
without extracting the archive. Limits: 512 MB ZIP, 4 GB XML, 10,000 archive entries,
5,000,000 relevant XML records, and 500,000 distinct readings. Parsing happens before
acquiring the account write lock. Only selected measurements are saved in the
preview batch; the original ZIP and unrelated health data are not retained.

Production Gunicorn workers allow 300 seconds per request in `bin/gunicorn_start`.
Large exports can exceed Gunicorn's default 30-second timeout while parsing;
progress polling does not keep the busy synchronous worker alive. Activating a
change to this startup option requires a full Gunicorn restart, not the deployment
hook's HUP reload. The longer timeout applies to all requests on these workers.

The import panel reports browser upload bytes, XML scan bytes and discovered
per-tracker counts, duplicate checking, validation, and batched writes. The
browser polls `imports/progress/<uuid>/` while the original preview/commit request
runs. Progress is scoped to the authenticated account, expires after one hour,
and contains only stages/counts, not measurements. It uses the configured Django
cache (shared file cache across production workers, local-memory cache for the
single development process). Multiple app hosts must use a shared cache backend.
Cache failures only disable live progress; the original request remains authoritative.
Saving remains atomic, and completion is published only after the transaction exits.

Sources are named `Apple Health · <sourceName>`. Reading identities hash the tracker,
source, UTC start timestamp, and measurement values, independently of ZIP filename,
record ordering, creation dates, and optional Apple metadata. Weight identity uses
kilograms to six decimal places; stored lb/kg values round to three decimal places
(grams convert to kg). Blood-pressure components pair only when source, start, and
end timestamps match and each component has one distinct value. Repeated top-level
and correlation-nested records collapse; incomplete or ambiguous groups are skipped
and counted in the preview. Pulse matching is deferred.

Resting heart rate imports `HKQuantityTypeIdentifierRestingHeartRate` in
`count/min`, displayed as bpm. HRV imports only
`HKQuantityTypeIdentifierHeartRateVariabilitySDNN` in ms. Both retain six decimal
places and use the same repeat-safe source/timestamp/value identities. Ordinary
heart-rate samples and other HRV definitions are not imported. Detail charts show
daily means and seven-calendar-day trends, averaging only recorded daily means
so days with many samples do not dominate. Missing days remain missing; excluded
readings do not affect statistics. Detail tables paginate through the entire range.

Explicit UTC offsets determine the instant. Display dates/times use `HKTimeZone`
when valid, otherwise America/New_York. This avoids interpreting historical export
offsets as the current daylight-saving offset. Reimport never overwrites website
edits or exclusions. Concurrent commits serialize on the account and recheck IDs;
database uniqueness enforces the source/ID identity. Different sources or changed
measurement values are distinct observations; this is not fuzzy matching against
manually entered readings. Replaying an already committed batch returns its original
result. Invalid relevant records reject the preview without importing any readings.

## Validation

Run `pytest bordercore/quantified_self/tests` against an isolated PostgreSQL test
database, with the repository's normal Elasticsearch mocking enabled. Never assume
`config.settings.dev` selects a local database: it inherits the configured database
host. In `bordercore/`, run `npm test -- front-end/react/quantified-self`,
`npm run typecheck`, and the production Vite build. Browser smoke tests should use
sandbox with synthetic data and the intended code revision.

## Steps

The Steps view shows daily totals, recorded-day averages, a seven-calendar-day
trend, source selection, and the original samples for a selected day. Missing days
are unknown; an explicit zero remains zero. Samples can be added manually, edited,
excluded, deleted, exported, and imported through the usual account-scoped records
and CSV endpoints. The step unit is `count`, with whole values from 0 to 999,999.
An optional `end` timestamp preserves the end of an imported interval.

Apple Health `HKQuantityTypeIdentifierStepCount` records are imported individually.
The identity includes source, start, end, and count, so overlapping exports skip
existing samples and preserve corrections and exclusions. ZIP previews now allow
500,000 distinct supported readings to accommodate years of step samples.

Daily totals sum included samples **within each source**. By default each day uses
the highest source total, with source-name order breaking ties. A source selector
restricts the view to one source. This avoids adding phone and watch copies together;
it does not reproduce Apple's source priorities or merge disjoint device coverage.
The table names the source used for every day. Intervals crossing midnight belong
entirely to their start date in the record's timezone (`HKTimeZone` when present,
otherwise America/New_York), matching other measurement date handling.

`GET /quantified-self/steps/summary/?start=YYYY-MM-DD&end=YYYY-MM-DD&source=<id>`
returns daily totals, trends, sources, and range statistics. Omit `source` for the
highest-source-per-day policy. Aggregation happens in the database so the browser
loads daily totals, then samples for a single day on demand.

Apply migration `0004_stepreading` before serving the updated app. No historical
data is imported by the migration; use Imports → Apple Health and select the step
sources after reviewing the preview.

## Direct iOS Apple Health import

Open **Quantified Self → Import Apple Health** from the native app's home screen.
The import screen requests read-only HealthKit
access, discovers sources, and offers individual tracker/source switches plus
tracker-wide toggles. It supports weight, blood-pressure correlations, resting
heart rate, SDNN HRV, sleep stages, and steps. New sources start unchecked.
No measurements are uploaded until **Sync now** is pressed.

`GET /quantified-self/apple-health/device/` returns the same account-level
`selection` used by the web ZIP preview. `POST` accepts a UUID `session_id`,
`selection` and `available` lists of `{kind, source}`, up to 500 export-shaped
`records`, and a boolean `complete`. Sources use the ZIP importer's canonical
`Apple Health · …` name. Record fields are `type`, `sourceName`, `startDate`,
`endDate`, `value`, `unit`, and optional `timezone`. Blood pressure's two halves
must be sent in one request. Token and session authentication use the existing
DRF configuration; all reads and writes remain account-scoped.

Uploads reuse the ZIP parser, fingerprinting, validation, duplicate checks and
account lock. Quantities use kg, mmHg, count/min, ms and count. Dates use UTC at
export.xml's whole-second precision. Existing readings, edits, exclusions and
known Google Health sleep copies are preserved. A session/content key makes
retries safe. Committed upload chunks use `apple-health-device` receipts; they do
not change remembered choices. Once every selected source finishes, an empty
`complete: true` request records the final choices in an `apple-health` receipt,
which the next web or iOS import reads. Present unchecked pairs replace old
choices; absent pairs retain their defaults. Even an import with no new records
can remember changed choices, and replaying an old completion cannot roll them
back. Partial imports keep their successfully saved records without changing
source preferences.

The phone stores a HealthKit query anchor per account/server and source group,
only after acknowledging a page. Initial imports read all available history;
later imports query new samples. **Recheck all available history** ignores the
saved anchor, for permission changes or records deleted in Bordercore. This is
an additive manual import: HealthKit deletions do not delete Bordercore records.
Keep the app in the foreground; there is no background delivery entitlement.
Apple does not reveal whether read access was denied, so empty sources are not
reported as proof of authorization.

Deploy the backend endpoint and install a new iOS build. The app target includes
the HealthKit entitlement and `NSHealthShareUsageDescription`; the signing
profile/App ID must support HealthKit (refresh automatic signing in Xcode if
needed). No database migration is required. Do not enable HealthKit for the share
extension. Validate authorization and real-device source discovery on an iPhone;
a simulator/unit test cannot establish real Health permission behavior.
