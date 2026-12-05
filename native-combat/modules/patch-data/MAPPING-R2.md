# A05 R2 mapping assessment (read-only, NOT an adapter)

Target inspected at A00 commit 15944f0caaf071927af604cd3b244ab954006af4, native-combat/contracts/v1/patch.schema.json blob 3b5bf514d46b4de785552fb682340205f9964f1c, common.schema.json blob 8b9f022b95bdfc45b3c4d3ef65123084ec1f70a9. Published contract hash aea5530d5b12c05c394cf5eea4892753c2f5a52865f0c7347e7f56d0b2000d4a. Assessment of this pinned schema, not latest A00 and no schema conformance run.

| A05 tft.patch-data.v1 | A00 tft.patch.v1 | Decision needed |
|---|---|---|
| Local sealed envelope + payload SHA | Top-level schema, contract_version=1.0, contract_sha256; patch_sha256 in common patch_ref | Separate content and contract hashes; define adapter serialization, preserve original envelope hash. |
| identity set/patch/build/mode/region; pin and kind | set/patch strings only | Sidecar or versioned extension for full identity, source pin and synthetic opt-in; never encode UNKNOWN as a valid real patch ID. |
| 9 group maps by ID | flat records with category/content_id/mechanic_status/fields | roster -> champion, abilities -> ability, items -> item, traits -> trait, augments -> augment; stars -> champion-linked stat records or nested fields (A00 decision); pool/levels/shop_odds -> shop_rule/economy_rule as agreed. No direct lossless category for stars. |
| inventory completeness flags | no top-level inventory equivalent | Keep source-backed completeness in separate receipt or explicit supported record mapping; cannot infer complete roster. |
| status known/candidate/unknown/verified + confidence_bp, locator, reason | status unknown/candidate/verified; provenance array | known cannot become verified automatically. Proposed conservative known->candidate with original status/ confidence preserved separately. unknown remains null; verified only after evidence review. Field status is not mechanic_status. |
| sources registry (identity, source SHA, version, URL, date, rights) | field provenance entries source_url/source_version/captured_at/rights/method | Resolve references, retain SHA, source kind, locator, confidence and reason in sidecar or approved extension. No synthetic/real source laundering. |
| ID pattern [A-Za-z0-9_.:-]{1,160} | common id begins alphanumeric, <=128, different allowed characters | Validate target IDs and reject or explicitly map with collision checks. |
| typed bounded numeric values, references, domain cross-checks | field value unconstrained by patch.schema itself; structural constraints | Do not drop A05 validation; verify referential integrity and checked conversion before wiring. |

Target rejects extra properties and has only three field statuses. The existing UNKNOWN receipts are not valid production packs. No mapped pack generated, no adapter implemented, no wiring; mapping requires A00 review, strict schema and losslessness tests, and resolution of R2 opt-in defect. Actual authorization and authenticity are external, not guaranteed by source metadata or hashes. Real patch/build remain UNKNOWN.
