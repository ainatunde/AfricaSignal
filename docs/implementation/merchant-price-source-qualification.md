# Merchant price source qualification

Phase P1a decision: hold live merchant acquisition. The foundation can be tested offline.
A provider must supply written rights, a sample and an operating agreement before qualification
is recorded against a current approved SourcePermission. Existing aggregate measurements retain
their existing semantics.

| Candidate | Documented evidence / scope | Decision |
| --- | --- | --- |
| FuelTracker | [Terms](https://fueltracker.ng/terms) describe public research/journalism data access; community reports are unverified and LPG unit semantics require clarification. | Supplemental candidate. Commercial reuse, automated collection, freshness and unit/branch accuracy pending. |
| FuelNaija | [Site](https://www.fuelnaija.com/) describes Lagos crowdsourced fuel prices. | Pending API/redistribution rights and branch evidence. |
| Fuel Price Watch | [About](https://fuelpricewatch.com/about) describes business API access. | Direct-feed candidate subject to contract, sample, quotas, costs and coverage. |
| Shoprite | [Website usage policy](https://shoprite.ng/website-usage-policy/) restricts business content reuse without written permission. | Obtain direct licensed feed. |
| PricePally | [Terms](https://www.pricepally.com/terms) and published terms restrict automated collection/commercial republication. | Obtain direct licensed feed. |
| DEER | [Terms](https://deernigeria.com/terms); checkout pricing may differ. | Obtain direct licensed feed and fulfillment scope. |
| Nigeria Property Centre | [Terms](https://nigeriapropertycentre.com/terms-of-use) authorize specified Market Data under CC BY 4.0; [methodology](https://nigeriapropertycentre.com/market-trends/average-prices/methodology) describes asking-price aggregates. | P4 aggregate candidate; exclude listing/photo content; verify exact dataset and attribution. |
| FEWS NET | [API documentation](https://help.fews.net/fde/v3/fews-net-api), [series permissions](https://help.fews.net/fde/v3/data-usage-policies-and-permissions), [Nigeria weekly staple data](https://fews.net/nigeria-weekly-fews-net-staple-food-price-data). | Market benchmark candidate; check each series license and attribution. |
| World Bank | [Nigeria price estimates](https://microdata.worldbank.org/catalog/4503). | Model-estimated market benchmark candidate; retain methodology and dataset-specific rights. |
| Overture Places | [Places guide](https://docs.overturemaps.org/guides/places/). | Possible branch identity/location evidence subject to per-source license and matching review. |

## Acceptance register

No commercial merchant feed, credential, approved contract or authorized sample was available.
Field completeness, geographic denominators, publication cadence, quota, cost and measured freshness
remain unverified for every merchant provider. No restricted source was scraped or given permission.

For each direct provider, retain:

- Current SourcePermission, contract reference, dataset identity, permitted HTTPS endpoint,
  collection/storage/redistribution rights, attribution, retention and review date.
- Representative sample and delta including stable merchant, branch and SKU/listing IDs, exact
  unit and pack count, NGN price, minimum purchase, availability, fulfillment/online scope,
  observation timestamp, expiry and promotion conditions where applicable.
- Coverage by place/product, cadence, actual update latency, schema/version, access limits,
  cost and explicit unsupported/unknown values.
- Labelled identity and exact price/quantity checks, duplicate and conflicting quote samples,
  branch relocation, expiry and removal behavior.

P1a remains open until a fuel and grocery partner supplies real evidence. P1b offline implementation
may continue. P1c acquisition and public ranking remain gated.


## Public aggregate sample checks

Read-only qualification on 19 December 2026 confirmed two usable aggregate shapes.

- Nigeria Property Centre's [Lagos flat-rent release](https://nigeriapropertycentre.com/market-trends/average-prices/for-rent/flats-apartments/lagos)
  provides November 2026 median annual asking rent (NGN 9.4 million), quartile range,
  21,734 listings, geography, release date (11 December) and a monthly permalink.
  Its published methodology version 2 separates reconstructed historical releases from
  its earlier method. The [terms](https://nigeriapropertycentre.com/terms-of-use) explicitly
  license the aggregate figures under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), with credit, report link, license link and
  adaptation disclosure. This qualifies the published aggregate shape for P4 design.
  Automated recurring access still needs a reviewed robots/rate plan.
- FEWS NET's documented [public market-price API](https://help.fews.net/fde/v3/fews-net-api)
  returned a successful unauthenticated, one-record sample for Nigeria, November 2026,
  using the following bounded query:
  [market price sample](https://fdw.fews.net/api/marketpricefacts.json?country_code=NG&start_date=2026-11-01&end_date=2026-11-30&schedule=Daily&page_size=1).
  The response reported 1,188 matching observations. The first record (ID 50293849,
  series 25400) described market-level retail bread in Biu, Borno, NGN per item,
  dated 4 November, collected weekly, published, with usage policy Public.
  It had stable market and series IDs, product code, date, unit, currency and source
  metadata. Stock availability was null and merchant, branch and SKU were absent.
  The API's count is a record denominator rather than distinct market coverage.
  Per-series usage and attribution metadata must be retained during P4 ingestion.
- World Bank price estimates and Overture Places remain documentation-qualified
  candidates pending dataset-level sample and license checks.

No aggregate observation qualifies as a merchant offer. The P1a direct-provider gate
remains open even with these successful aggregate sample checks.

## P1b private foundation contract

Migration 0074 adds a dedicated merchant source adapter, a database-enforced inactive
state, permission-version-scoped dataset qualification, merchant and branch IDs linked to
Place, normalized product pack variants, exact external listing mappings and immutable
NGN-kobo observations. Operator services audit catalogue registration, qualification,
mapping review, reversible duplicate suppression, quote correction and hold decisions.
The source scheduler and resume action also refuse merchant-price acquisition.

Operators inspect the private console at /admin/merchant-prices. Only a current,
unambiguous, verified observation with retained evidence and its current approved
permission/qualification is eligible for the private preview. The newest ineligible or
conflicting observation suppresses the listing. Source permission changes require
dataset requalification and explicit mapping review. Readiness for ranking also requires
availability, delivery/minimum quantity comparisons, real provider validation and the
future public publication gate.

The new schema has no scheduled workload, provider adapter implementation or public
consumer endpoint. P1c must implement these through the existing source and Guardian
pipeline after sample acceptance.

The first foundation uses reviewed external listing IDs and product-group keys. Separate
provider merchant/branch/SKU catalogues, detailed tax/payment/membership and promotion-reference
fields, independent business-location corroboration, and domain publication checks require
the real provider schema and later acquisition/ranking packages. Coordinates supplied to
branch registration must fall inside an available declared Place boundary; an unverified
coordinate is omitted. Conflicting latest observations are withheld until resolved, including
when an older quote would otherwise still be fresh.

## Local validation

Disposable PostgreSQL 16/PostGIS 3.4 validated migration 0073 to 0074 and downgrade,
existing source preservation, exact mapping replay, concurrent observation replay,
permission revocation and requalification, evidence invalidation, supersession,
suppression of expired/conflicting facts, online scope and coordinate containment.

- Final merchant integration suite: 12 passed.
- Affected integration/migration/admin/source/stream regression rerun: 76 passed.
- Additional broader integration run: 177 passed, 1 skipped, 3 subprocess failures
  caused by a Windows clean-child environment. The system-directory environment
  requirement was corrected and all three passed in the regression rerun.
- Repository Ruff lint, Ruff format and mypy (236 source files): passed.

Hosted CI, genuine provider sample acceptance, staging and the seven-day canary remain
separate release gates.
