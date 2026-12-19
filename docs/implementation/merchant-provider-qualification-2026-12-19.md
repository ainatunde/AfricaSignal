# Fuel and grocery provider qualification

**Decision date** 19 December 2026 (UTC)

**Baseline** `a8e37a89520f206769416464fd8dea59e7b8b4cf`, [merchant foundation PR #39](https://github.com/ainatunde/AfricaSignal/pull/39), green CI.

**Target** Lagos station-level fuel and online grocery offers, initially private.

## Selection

There are **zero production-qualified merchant feeds** today. Dataminal has passed a real grocery
sample and numeric-format check, and is the strongest candidate for online staples after licensed
access. Fuely has the strongest publicly documented station-price API interface, but the Lagos
public view returned no reports. Fuel Price Watch and station-automation provider Epump are
higher-priority Lagos commercial discussions. FuelNaija has useful station identity coverage with
insufficient current observations.

| Provider | Verified evidence | Qualification decision |
| --- | --- | --- |
| Dataminal (grocery) | Documented GET API, live bounded public samples, complete daily release metadata for two online retailers. | Technical sample accepted for packaged online grocery. Obtain written permission for consumer-facing comparisons and production feed. |
| Figures.ng (grocery) | Live attributed public composite JSON, 478 SKU rows. Pro advertises store-level and promotion feeds. | Aggregate benchmark only today. Alternate grocery candidate after store-level sample and redistribution licence. |
| Addide / FoodLocker (grocery) | Direct online retailers in the Dataminal sample. Addide runs a commerce webstore. | Request each retailer's authorized product/stock/price export, which could confer stronger first-party provenance. |
| Fuely (fuel) | Documented station/product identifiers, paid real-time and history APIs, free sandbox. Lagos-filtered public price view has no reports. | Technical sandbox candidate. Do not pay for Lagos acquisition until active station coverage and production rights are confirmed. |
| Fuel Price Watch (fuel) | Station platform and enterprise API claims, Lagos-based organization. Consumer terms prohibit unauthorized redistribution. | Request API documentation, Lagos coverage and explicit license. Live contract/sample not verified. |
| Epump / Fuelmetrics (fuel) | Direct forecourt price-control and inventory automation, Lagos office. | Strong first-party partnership prospect. Request station-owner-authorized read-only pump-price exports. Public data API and license not established. |
| FuelNaija (fuel) | Live Lagos directory with stable visible station IDs, price and queue/status labels. Only six of 421 cards updated within seven days. | Identity or supplementary reporting candidate, not fresh acquisition. Negotiate feed, permission and reporting cadence. |
| VeriPrice (fuel) | Public station-report claims and enterprise/fleet API promotion. | Secondary enterprise prospect. Verify actual endpoint, paid plan, freshness, station sample and redistribution rights. |
| FuelTracker (fuel) | Public export for research, unverified community reports with optional reporter coordinates. | Limited research. Commercial feed rights, stable branch IDs, unit and privacy-safe payload unresolved. |
| PriceRadar (fuel) | Public API license and successful aggregate queries. Current state fuel prices and history are stale. | Reject as live fuel input. Historical benchmarks only after checking underlying publishers' terms. |

## Live qualification evidence

### Dataminal â€” recommended grocery pilot

The provider documents permitted anonymous data samples and production API keys, GET requests over
HTTPS, filtered requests, per-account quotas and response cap signalling. The grocery dataset
represents online shelf prices at retailers delivering in Lagos. It distinguishes retailer products
and registered comparison items, archive readings and the daily series. Published terms require
written agreement for substantial republishing or a competing service, and publisher-specific
conditions still apply. [API documentation](https://dataminal.com/developers),
[dataset](https://dataminal.com/nigeria/daily-food-prices?tab=api),
[terms](https://dataminal.com/terms).

Bounded unauthenticated requests returned HTTP 200 on 19 December. Only aggregate qualification
findings and response digests are retained here.

- [Packaged grocery sample](https://api.dataminal.com/nigeria/daily-food-prices/prices?items=rice_basmati%2Cpoundo_yam&date=2026-12-19&registered=true&limit=10)
  returned five records with an explicit sample flag. All five distinct store/product keys passed
  AfricaSignal's existing `normalize_quantity` service and exact NGN-to-kobo arithmetic. Pack
  quantities were 0.9 kg, 1.8 kg and 5 kg. Comparing provider normalized per-kg figures using
  Decimal gave agreement within one kobo. Two records were in stock and three had unknown stock.
  No GTIN, exact branch ID or delivery fee was supplied. Digest
  `f3c62b52f548b075d249db994e3c518c5295b5d908c50853c6cf876197a90f36`.
- [Local rice sample](https://api.dataminal.com/nigeria/daily-food-prices/prices?items=rice_local&limit=10)
  returned six daily observations over 14â€“19 December for one retailer listing, measured in congos.
  AfricaSignal correctly rejected the ambiguous pack unit because the size cannot be verified in kilograms.
  Digest `c04dc1a9add0de362aa3e51c331e1934ea25dc26213c0de0543f9e19dc452d3f`.
- [Release metadata](https://api.dataminal.com/nigeria/daily-food-prices/releases?from=2026-12-14&to=2026-12-19)
  returned 12 successful store-day readings across six days. On 19 December Addide reported 498
  prices read and 15 comparison items, FoodLocker 193 prices read and 19 comparison items. Two
  registered FoodLocker products were missing. Release IDs, store IDs, zone-aware read times,
  run IDs and parser/pipeline versions are available. These are provider reading counts rather
  than verified or comparable unique SKUs. Digest
  `f249f193161a3d584abcc91c49f01d3004c2d787fc239e4ca1b127df26894c6c`.

Map `store_id + product_key` to the reviewed external listing identity in the qualified dataset.
Use online scope and a confirmed Lagos service place. Use `price_ngn` as the pack price,
`basis_quantity` only where the actual package and unit are verified, and tri-state stock. Link
the store-day release `read_at` to the observation and retain the provider record's evidence
reference. Unknown fees or stock remain unknown. Label shelf prices with their online scope. A missing listing cannot be silently carried forward.

Full access requires a requested and approved key. The published limits are 1,000 rows/response,
60 requests/minute and 5,000/day for Developer, and 5,000 rows/response, 120/minute and 20,000/day
for Production. Actual production licensing and commercial fee are unquoted. Research subscription
pricing is separate. A narrow daily feed should fit comfortably within either technical quota if
licensed. [Access and limits](https://dataminal.com/developers#access),
[pricing](https://dataminal.com/pricing).

**Contact** sales@dataminal.com for an approved production data licence, and legal@dataminal.com
for redistribution and underlying merchant rights if directed by sales. Request an authorized full
store-day sample, exact stock/expiry/removal semantics, service area and a seven-day trial. The six
days of release metadata establish recency, not a completed staging canary.

### Fuel â€” coverage is the critical gap

**Fuely.** The production and historical price API description includes report ID, station and brand
ID, product ID and unit, NGN price, city/state, submission timestamp and pagination metadata. It
offers zero-charge sandbox keys, an account and email verification requirement for access, and
charges NGN 50 for each successful production response with a ten-row page cap. The public terms
describe community reports and their verification limitations but do not establish the rights for
persistent external republication of a station feed. [API](https://www.fuely.ng/developers/docs),
[terms](https://www.fuely.ng/terms), [contact](https://www.fuely.ng/contact).

A single public Lagos-filtered view at
[Fuel prices in Lagos](https://www.fuely.ng/prices?state_id=306) returned HTTP 200, selected Lagos,
and displayed no reports. The general public site displayed recent Kwara and Abuja reports. The
production API was not called without a key. Request the actual Lagos production coverage
before wallet funding. Sandbox rows are synthetic and cannot count as production evidence.
The API example lacks precise station coordinates/address provenance, stock, effective time separate
from submission, expiry and retraction/delta semantics.

Illustrative cost at 20 stations Ã— 2 products = 40 records, assuming four ten-record pages on a
single filter and no additional paid calls:

| Poll frequency | Successful calls/month (30 days) | API charges |
| --- | ---: | ---: |
| Daily | 120 | NGN 6,000 |
| Every six hours | 480 | NGN 24,000 |
| Hourly | 2,880 | NGN 144,000 |

If individual filters, additional pages or retries are required, actual charges can be higher.
Request a bounded delta/bulk feed, rate-limit details and a capped trial instead of unbounded polls.
Contact support@fuely.ng for licensing, a non-billable production-shaped Lagos sample and sandbox
access.

**Fuel Price Watch.** The company describes station-entered/verified reports and an enterprise API
but its published consumer terms prohibit unapproved reproduction or redistribution and disclaim
verification of station-entered figures. A working authenticated API schema or actual sample was
not obtained. Seek documented station and product records, Lagos coverage, agreement and freshness
terms. Contact support@fuelpricewatch.com (published by the provider).
[Enterprise description](https://fuelpricewatch.com/about),
[terms](https://app.fuelpricewatch.com/legal/terms),
[official support contact](https://app.fuelpricewatch.com/legal/refund-policy).

**Epump / Fuelmetrics.** Direct pump automation is a promising route for first-party retail
prices. The system lets participating stations update prices remotely and observe inventory in real
time. Its public materials do not offer a licensed public consumer price feed. Ask for an
operator-consented, read-only pump-price export/API with station ID and effective timestamp,
excluding transaction, margin, employee and detailed inventory data. This avoids a perpetual
dependence on crowdsourced prices. Contact info@epump.africa.
[Price management](https://epumpafrica.com/automate/),
[contact](https://epumpafrica.com/contact/),
[terms](https://epumpafrica.com/terms/).

**FuelNaija.** A read-only browser inspection of the rendered public station directory on
19 December counted 421 unique visible station cards, 299 with a displayed historic price and
122 awaiting a report. The newest displayed update was four days old, with zero within 24 hours, six
within seven days and 29 within 14 days. These counts describe the public directory rather than
interchangeable station coverage commitments. Some cards near the Lagos boundary are outside
the intended pilot. Stable display identifiers, station/brand, area, queue and availability support
a possible mapping relationship, but no licensed API/download or fresh station sample is established.
Contact fuelnaijang@gmail.com.
[Live directory](https://map.fuelnaija.com/stations),
[scope and reporting](https://www.fuelnaija.com/),
[contact](https://www.fuelnaija.com/contact).

**VeriPrice.** Its site advertises a community station network and payment product, and the
company advertises enterprise API access. Public marketing examples cannot establish actual paid
feed accuracy, completeness or licensing. Ask partnerships@veriprice.com.ng for an actual
production test sample, schema and station-update provenance.
[Provider](https://veriprice.com.ng/),
[enterprise guide](https://veriprice.com.ng/guide/api-enterprise),
[company partnership announcement](https://www.linkedin.com/posts/veriprice_veriprice-nigeriabusiness-supplychain-activity-7445757014410129408-5uD9).

**FuelTracker** explicitly allows reading and public download, but advertises export for research
and journalism, and does not expressly settle commercial automated reuse. The site says reports
are unverified by receipt and may include contributors' coordinates. Its gas labels require
unit confirmation. Only request a privacy-safe feed without contributor coordinates, with station
IDs and explicit units, if written rights are obtained.
[Terms](https://fueltracker.ng/terms), [privacy](https://fueltracker.ng/privacy).

**PriceRadar** is an example of rights that do not establish freshness. Its [API docs](https://www.priceradar.ng/api-docs)
and [license page](https://www.priceradar.ng/api-docs/license) explicitly describe public
commercial reuse and CC BY 4.0 attribution. The documented [public petrol endpoint](https://www.priceradar.ng/api/petrol)
returned 37 state records and update date 1 May 2026. The source comment describes monthly
manual refresh. [Lagos petrol series](https://www.priceradar.ng/api/history?series=petrol.lagos)
returned 28 observations ending 19 June 2026, all identical. The 18 December daily request
returned HTTP 404. Do not use this for live ranking or freshness corroboration. It is state
benchmark data sourced partly from NBS and its publishers' terms need separate review.

TomTom's [fuel coverage table](https://docs.tomtom.com/fuel-prices-api/documentation/product-information/market-coverage)
lists Nigeria without price availability, so it is excluded for this pilot.

### Alternative grocery data

**Figures.ng** offers a public composite price index and a paid Pro API advertised for store-level
observations, promotions and exports. Its public floor returned HTTP 200, 478 anonymized SKU
rows all dated 17 December, 249 with venue counts of at least two, and zero with store IDs.
The endpoint requests Figures.ng attribution. The separately published November snapshot is
licensed CC BY 4.0. This is credible aggregate benchmark evidence, while commercial
per-store redistribution and actual freshness/coverage of the gated feed require agreement.
Pro pricing is advertised at USD 100â€“350/month; production/redistribution terms are unquoted.
Contact hello@figures.ng.
[Live floor](https://figures.ng/floor), [public endpoint](https://figures.ng/public/v1/floor.json),
[licensed snapshot and Pro contact](https://huggingface.co/datasets/Figuresdotng/nigeria-fmcg-cbn-price-benchmarks-figures-ng).

**Addide** has an official webstore contact, webstore@addide.com. Its store terms expressly
require written permission for exploitation/reproduction, so seek a merchant-authorized scheduled
catalogue export with product, location, quantity, price, inventory and effective data, rather
than collecting website pages. FoodLocker is a second direct retailer prospect, accessible
through its official contact page. [Addide contact](https://addide.com/pages/contact-us),
[terms](https://addide.com/policies/terms-of-service), [FoodLocker](https://foodlocker.com.ng/).

## Gate for P1c

A signed/provider-authorized feed and sample is required before activating any merchant source.
The two vendors must collectively satisfy the pilot scope, rather than substituting a state
average for a station price or an index for a store price.

- Written permission for collection, caching/history, correction, consumer-facing display and
  comparisons of named merchant prices, derived analytics, attribution and retention. Confirm the
  supplier is authorized to grant underlying merchant rights. Specify allowed endpoint, scope,
  review/termination and deletion process.
- Fuel sample: stable station/brand/product IDs, address with administrative place, verified public
  coordinates if available, exact fuel unit, currency, pump price, observation/effective time and
  revocations, stock/availability wherever genuinely reported. Prefer station-owner supplied data.
  Require evidence of 20 distinct pilot branches with qualifying observations, and report actual
  update gaps. Querying a larger directory does not meet this criterion.
- Grocery sample: store and listing/variant ID, pack quantity and unit, brand, GTIN when available,
  NGN advertised pack price, stock state, service place, observation timestamp, expiry, minimum
  purchase, price type, promotions and known/unknown delivery charges. Require store-level data
  for at least two independently identifiable online merchants in the initial comparison cohort,
  subject to actual provider rights. Preserve store-specific units and exclude unknown sizes.
- Obtain a representative held-out sample, explicit deltas, deletions, conflict/correction cases,
  schema/version, quota/cost and availability SLA. Validate 100 representative labelled identity/
  value/unit cases across the initial cohort with abstention on ambiguity. At least one real
  changed offer and one removed/corrected offer must pass a private staging exercise.
- Record approval and operating bounds in AfricaSignal's existing `SourcePermission` and
  `PriceSourceQualification` through their existing operator service. Keep any unqualified
  provider inactive.

## Acquisition and Guardian handoff

P1b at the qualified baseline is deliberately inactive. Implement the following P1c extensions
only for the approved cohort. This table maps the work to current code, rather than asserting the
checks already exist.

| Requirement | Existing code / P1c implementation and acceptance |
| --- | --- |
| Permission and source admission | Use `sources/console.py`, `sources/permissions.py` and `merchant_prices/service.py`. Introduce a deliberate merchant adapter activation migration and a scoped machine writer through audited services, preserving the existing approved operator actions. No generic admin impersonation. Validate current permission and dataset before each collection and before commit. |
| Bounded request identity | Existing qualification URL validation rejects queries, and both candidate APIs use filters. Extend it with explicit per-provider path and parameter allowlists, normalized request identity and filter-scope verification. Preserve exact query provenance without URL secrets. Authentication stays in server-side secret storage and only flows through scoped headers. Test a wrong host/path/filter, redirect and credential leakage. |
| Source scheduler and durable fetch | Extend `jobs/scheduler.py`, `sources/base.py` and job handler registry for structured rows rather than document-claim extraction. Use existing deduplication, leases, rate limiting, scoped HTTP and evidence capture. A polling slot is a request identity, not an observation time. Checkpoints, response hashes, release IDs and exact observation keys make restarts idempotent. |
| `merchant_source_permission` | Detect absent/expired/revoked permission, qualification mismatch and evidence retention failure. Immediately hold the affected preview and suppress all dependent current offers. Audit the result and require operator rights approval. |
| `merchant_feed_freshness` | Measure newest real eligible quote by store/branch/product scope, separate from HTTP success. Fuel pilot proposed maximum 24h and daily grocery 36h using the provider's actual release timestamp, subject to confirmed cadence/owner gate. Detect empty pages, demo or sample flags, delayed releases and outages. Existing aggregate stale alert (120 days) is unsuitable for merchant freshness. |
| `merchant_feed_completeness` | Compare requested vs ingested page/record counts, release metadata, marker/cursor, observed branch denominator, required field presence and distinct eligible coverage. Detect incomplete pages, duplicates, removed products and silent source disappearance. Preserve unknown availability rather than inventing stock. |
| `merchant_identity_and_units` | Reuse exact canonical mapping and `normalize_quantity`, with reviewed source listing links, check-digit GTIN if supplied, price precision, place-boundary checks, unit dimension and explicit unknowns. Detect outlier prices, scope conflicts and newest-state conflicts. Hold and audit affected records. |
| `merchant_provider_quota` | Reserve cost and requests before each page, persist provider-specific daily spend/request/row counters, enforce hard caps and respect Retry-After. In sandbox assert zero charge. Stop a paid fetch if the cap cannot accommodate it. |
| `merchant_recovery` | Reuse `guardian/remediation.py`, `health_alerts.py`, `GuardianRepairAttempt` and queue lease semantics. Only bounded retries for recognized transport/5xx failures within the same permission, cost and cursor bounds. Require objective recovery via validated new data/current projection rather than a job done status. Auth, terms, parser, ambiguous identity or quota failures escalate/hold. |
| `merchant_preview_consistency` | Reuse `merchant_prices.current_preview` to ensure rights, newest conflicts, expiry, correction tombstones, branch/product scope and stock/fee labels are respected after each simulated correction. Record named checks and evidence via existing audit/Guardian models. No public routes before eligibility acceptance. |

Offline tests should use synthetic fixtures matching the sanctioned sample shape, excluding any actual
provider raw payload from source control. Verify numeric precision, foreign scope, wrong currency,
pagination overlaps, same-time updates, contradictory quantity, unknown stock, removed listings,
expired permission, network retries/cost exhaustion, source format changes and worker kills.

For the first seven-day merchant staging canary, record the fixed image SHA and qualification scopes,
daily eligible and withheld counts, duplicate/parse errors, freshness/coverage, cost and quota,
reconciliation and actual update/correction evidence. Exercise permission revocation, schema
change, upstream empty feed and worker recovery. Existing autonomy PR #38 has its own staging gate.

## Non-binding provider inquiry drafts

These are preparation drafts. No communications have been sent, accounts created, payment made
or provider terms accepted on AfricaSignal's behalf.

### Dataminal â€” sales@dataminal.com

Subject: AfricaSignal â€” Lagos grocery price data licensing and trial

Hello Dataminal team,

We are building AfricaSignal, a Nigerian consumer price intelligence service. Your daily food-price
API looks well suited to showing current online grocery offers from Addide and FoodLocker,
including exact branded pack sizes and clearly identified sources.

Could you share your terms and pricing for a production integration permitting collection,
historical storage, corrections, and consumer-facing merchant price comparisons with attribution?
We would also appreciate a small authorized complete store-day sample and a seven-day trial,
including catalogue identifiers, stock, service area, timestamps, removal/delta behavior,
and known or unknown delivery fees. Please confirm the underlying retailer data rights for this use
and any retention, rate or republication obligations.

We are evaluating options at this stage and are not committing to a subscription.

AfricaSignal

### Fuely â€” support@fuely.ng

Subject: AfricaSignal â€” Lagos station price API qualification

Hello Fuely team,

We are developing AfricaSignal, a consumer price intelligence service for Nigeria. We reviewed
your station-price API and sandbox, and would like to evaluate a read-only integration for petrol
and diesel prices at identified stations.

Could you confirm the number of Lagos stations with reports within 24 hours over the last seven
days, and supply a non-billable production-shaped sample, including station ID, product/unit,
price, observation/effective timestamps, public branch location, availability and corrections?
The Lagos public price view was empty during our check. Please let us know whether the production
feed has different coverage.

We would appreciate terms for authorized collection, historical retention and attributed consumer
price comparisons, a bounded seven-day trial, and bulk/delta pricing or a spend-capped option.
No payment or subscription is requested at this stage.

AfricaSignal

### Fuel Price Watch â€” support@fuelpricewatch.com

Subject: AfricaSignal â€” Lagos fuel station data partnership enquiry

Hello Fuel Price Watch team,

We are evaluating licensed station-level pump prices for AfricaSignal, a Nigerian consumer price
intelligence service. Your station platform appears relevant to our initial Lagos pilot.

Could you share your enterprise API documentation or export format, a small authorized current
Lagos sample, the number of distinct stations with recent petrol/diesel reports, and data rights
and commercial terms for attributed consumer comparisons and historical analysis? We particularly
need stable station/product identifiers, exact units, observation timestamps, effective prices,
availability and corrections. Please indicate whether a bounded seven-day evaluation is available.

We are seeking information only at this stage.

AfricaSignal

### Epump â€” info@epump.africa

Subject: AfricaSignal â€” station-owner-authorized pump price data partnership

Hello Epump team,

We are developing AfricaSignal, a Nigerian consumer price intelligence service, and are exploring
a partnership with forecourt automation providers and their consenting retail operators.

Would Epump be able to provide a read-only feed or regular export of public pump prices from
participating Lagos stations, with effective timestamps and stable station/product IDs, under
operator-approved data-sharing terms? We would like to understand sample coverage, cadence,
data rights for attributed consumer price comparisons and historical analysis, and commercial
trial options. We need public offer prices only and possible availability status, without sales,
transaction, customer, inventory-volume or margin data.

This is a non-binding exploratory request.

AfricaSignal

### Figures.ng â€” hello@figures.ng

Subject: AfricaSignal â€” store-level grocery feed licence

Hello Figures.ng team,

We are evaluating Nigerian grocery offer data for AfricaSignal, a consumer price intelligence
service. The public floor and Pro API are relevant to our initial Lagos pilot.

Could you provide an authorized sample of the granular store/variant pricing and promotions
feed, coverage and refresh delays, along with pricing and explicit terms allowing named-store
price comparisons, historical storage, and attributed derived analytics? We would also like to
understand source rights, SKU/pack identity, fulfillment and stock semantics, and how changes
or removals are represented.

We are assessing data providers and are not committing to a subscription.

AfricaSignal
