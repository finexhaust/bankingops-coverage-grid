# SPEC-10 — Financial-work context

Version 0.3.0. Status: **PROPOSED**. This extends BOCG's public reference model;
it does not constitute a new independently elicited or ratified coverage grid.

## Purpose

Readers need to understand how advisory, financing, investment activity,
transaction processing and control belong to a common financial-work surface.
An alphabetical division list hides that context and mixes business activities
with functions that support several businesses. This extension adds a parent
domain scheme, a separate capability vocabulary, and a reusable cross-cutting
concern vocabulary to the existing references.

The common root is **institutional finance and capital markets**. Proposed
domains are advisory/origination, investment management, markets/financing,
operations/servicing, and risk/control. A public area may have more than one
proposed parent. These are conceptual relationships, never an organisation chart
or an assertion that an institution performs the work.

Capabilities describe interpret, analyse, reconcile, decide, authorise, execute,
escalate, verify, and challenge/falsify. They are optional, unordered descriptors.
One valuable escalation or falsification may be sufficient for a useful task.
There is no requirement to demonstrate every capability and no admission filter.

A cross-cutting concern is commercial territory that spans several existing
consensus divisions, one or more product axes, and, where it applies, a
governance facet. It is not a division, not a domain, and not a capability.
A task stays placed on the division that carries the work and may be tagged
with the concern and facet.

## Public artifacts and derivation

- `reference/financial-work-context-proposals.v1.json` records the proposed
  definitions, placements, basis, method and public input paths.
- `reference/financial-work-context.v1.json` is the reproducible catalogue.
- `specs/financial-work-context.schema.json` describes the public output.
- `specs/financial-work-placement.schema.json` describes an optional,
  consumer-owned sidecar to an existing evidence surface.
- `tools/build_financial_work_context.py` builds, resolves or projects context.

The builder reads the public 42-area and 25-area matrix generations. Their union
contains 48 distinct division keys: 25 current and 23 historical-only. No
division is renamed, merged or declared retired. In particular, M&A remains
resolvable through its historical binding. Similar names and combined labels
never create an equivalence or automatic upgrade of an earlier reference.

The context proposal is model-assisted work requested by the owner. Public
BOCG definitions are its derivation inputs; no private corpus, seller coverage
or benchmark placements are inputs. The authoring agent had project context:
this is not a blind exercise or an independent multi-model result. Every new
domain, capability and parent placement is labelled PROPOSED. A later consensus
claim requires its own frozen, unseeded protocol. SPEC-01's existing prompts and
results are unchanged; these proposals are not inserted as elicitation examples.

Each source is hashed. The context digest covers the complete canonical JSON,
excluding only its own `context_sha256`. The release manifest includes the
catalogue, proposal inputs, schemas, builder and both source matrices. Definition
and membership changes require a new context revision and digest. Existing
operating-catalogue, task, control-point and evidence references retain their
original versions and meanings.

## Owner-ruled areas

An owner may add an area that no taxonomy generation names. The proposals file
lists it under `owner_ruled_areas` with its scope, its ruling and
`model_consensus: false`. The builder gives it `current_presence: owner_ruled`
and no snapshot binding, so it cannot be read as an elicited or corroborated
result. It adds no matrix row, tier, anchor or control point, and it changes no
generation gate. A later generation that names the same key must replace the
ruling explicitly; the builder rejects a key that has both.

No owner-ruled area is current in this revision.

## Cross-cutting concerns

The proposals file lists each concern under `cross_cutting_concerns`. A concern
has a key, a scope, the product axes it uses, and facets drawn from `equities`,
`credit`, `governance` and `multi`. It maps onto existing division keys and
records the functions or tasks on those divisions that carry it. Each concern
is labelled `OWNER_RULED` or `PROPOSED` and `model_consensus: false`. A concern
adds no matrix row, tier, anchor or generation gate.

`corporate_actions` is the owner-ruled concern. Owner direction of 29 Dec 2026
recasts it as cross-cutting commercial territory spanning equity, debt and
corporate governance. That ruling supersedes the 21 Dec 2026 owner ruling that
had added `corporate_actions` as a standalone context area. The earlier ruling
remains in `superseded_rulings` so the history stays traceable. The key is no
longer an area.

The concern spans these existing divisions, using the grid's own definitions
and the stored-run mention count as a below-division observation, never as
consensus:

- current: `clearing_settlement_custody`, `trade_lifecycle_operations`,
  `prime_brokerage_financing`, `buyside_portfolio_management`,
  `equity_derivatives_structured`, `equities_trading`,
  `regulatory_reporting_conduct_compliance`
- historical-only: `custody_asset_servicing`, `buyside_investment_operations`,
  `product_control_ipv`, `market_risk_valuation_control`

Existing corporate-action control-point cells keep their current division keys
and are linked from the concern: custody-position reconciliation, dividend
entitlement, authoritative records, valuation-input control, payment approval
and redress scope.

Two further concerns are proposed from the same public evidence, not owner-ruled
and not model consensus. `client_onboarding_kyc` spans the retained historical
`client_lifecycle_kyc` area and current divisions whose stored responses or
definitions carry onboarding, classification or eligibility work.
`reference_static_data` spans trade lifecycle, regulatory reporting and the
historical municipal division, where stored responses place static-data and
security-master checks. Neither proposal restores a current division.

`reference/stored-run-mentions.v1.json` counts where stored responses mention
corporate actions below division level. The owner ruling cites it. The count
admits no area or concern and is not a consensus result.

## Consumer placement

A consumer placement may state `product` on an area touchpoint, using the
SPEC-01 `axis.product` values. It names the instrument the work concerns, so
one function can be read across products. It does not assert that a product desk
did the work.

A task is placed on its division:

- `area_touchpoints[].division_key` — the existing consensus or historical key
- `area_touchpoints[].mapping_status`
- `area_touchpoints[].evidence_refs`

The same touchpoint may be tagged:

- `area_touchpoints[].cross_cutting_concern` — the concern key, for example
  `corporate_actions`
- `area_touchpoints[].facet` — `equities`, `credit`, `governance` or `multi`;
  required when a concern is named
- `area_touchpoints[].product` — optional SPEC-01 product axis

`corporate_actions` is not a valid current `division_key`. A consumer that
previously placed work on that standalone area re-anchors each task to the
division that carried it and tags `cross_cutting_concern: corporate_actions`
with the facet of the instrument or governance event.

## Semantic contract

The extension uses the existing SPEC-04 standards layer: `skos:Concept`,
`skos:broader`, `skos:related`, and `prov:wasDerivedFrom`. See the
[SKOS reference](https://www.w3.org/TR/skos-reference/) and
[PROV-O](https://www.w3.org/TR/prov-o/).

Context membership is separate from a claim of exercised capability or coverage.
M&A and margin can share the institutional-finance root without being equivalent
activities, comparable evaluations or evidence for one another. A domain does
not inherit coverage from one child. A capability is never assigned to a task
solely because the task mentions a division. A concern tag does not move a task
off its division and does not create coverage.

Consumers may attach optional capability touchpoints with their own evidence
references, mapping status and review history. The sidecar pins the context
version and digest and carries opaque subject/evidence references only. Source
text, people, employer records, occurrence details and adjudication stay private.
This does not replace SPEC-08 or reinterpret its evidence-depth rule.

Projection preserves each consumer mapping status. Proposed placements do not
raise evidence depth, convert a candidate into an accepted task, or paint the
qualified public benchmark overlay. Unknown areas remain unresolved on the
output, not dropped. Invalid context pins, capability identifiers, concern keys
or facets are metadata errors; they are not reasons to reject otherwise useful
trace candidates.

## Reading and using the catalogue

```sh
python3 tools/build_financial_work_context.py
python3 tools/build_financial_work_context.py --resolve ma_advisory
python3 tools/build_financial_work_context.py --resolve-concern corporate_actions
python3 tools/build_financial_work_context.py --project /path/to/consumer-placement.json
```

The first command produces public definitions without model calls or tests.
Resolution exposes the contextual parents and all source-snapshot bindings.
Concern resolution exposes the spanned divisions, recorded functions and tasks,
facets and linked control points. Projection consumes a private sidecar and
writes its result to stdout; it never adds that occurrence to the public
catalogue. Empty capability lists are valid.

Consumer graphics can display benchmarks and corpus-derived candidates on this
common surface, distinguishing context status, candidate association and
qualified evidence. Any concentration of a consumer's cases is a result of that
consumer's feedstock and review subset. It is not a limit of the contextual
vocabulary or evidence of market-wide saturation, model headroom or uplift.
