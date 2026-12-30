# SPEC-12 · Regulatory precedence and conflict resolution

This specification fixes the rubric BOCG uses when two recorded provisions
bear on the same point at one operating date. It builds on the
[SPEC-11](SPEC-11-regulatory-surface.md) interpretation register and its
temporal rules. The rubric is fixed. Changing sources do not change it, and
recency or staleness of a source never affects a precedence outcome.

An operating date and a knowledge cutoff are always required. The operating
date projects which provisions are in force, using only SPEC-11 issuer-event
rules: only a visible event with effect on or before the operating day can
change the projected status. The knowledge cutoff limits the evidence: an
event or basis document recorded after the cutoff is not known and cannot
participate. Unknown dates stay unknown.

## Resolution steps

A candidate conflict is a pair of provisions asserted to interact. The
rubric applies the following steps in order and records the path taken.

1. **Temporal projection.** Project both provisions at the operating date
   under the knowledge cutoff. A provision whose entire recorded basis is
   later than the cutoff is unknown at that cutoff. A provision withdrawn,
   suspended, superseded or expired by a visible event on or before the
   operating day is not in force. A provision with no recorded issuer event
   is applicable as recorded; the register does not assert commencement.
2. **Harmonisation.** First test whether the provisions can be complied with
   together. Provisions that can be applied concurrently need no resolution.
   Only a conflict entry asserting a genuine conflict proceeds. The register
   records the assertion and its basis; the rubric never infers it.
3. **Explicit overrides.** The register can record that one provision
   overrides another, in the style of LegalRuleML
   `<lrml:Override over under>`. An explicit override statement resolves the
   pair; the recorded winner prevails. Overrides are never inferred from
   text, seniority or dates.
4. **Across legal orders.** When the provisions sit in different legal
   orders, look for a recorded deference determination — equivalence,
   substituted compliance, recognition or passporting, the categories of
   IOSCO FR/06/2020. A deference determination reports the deferring side
   and the kind of deference. Absent a deference determination, **both
   regimes apply**; neither is preferred. Unknown legal orders are treated
   the same way: no order is assumed.
5. **Within one legal order.** Apply, in order:
   - **Lex superior.** The provision on the higher rung of that order's rank
     ladder prevails. A later lower-ranked rule never overrides a
     higher-ranked one, so date never rescues rank.
   - **Lex specialis.** Among provisions of equal rank, the more specific
     one prevails, but only where the register records which provision is
     more specific, with basis. Specificity is never inferred from wording.
   - **Lex posterior.** Among equals without a recorded specialisation, the
     provision that entered force later prevails. The date is the first
     recorded `effective` or `issued` issuer event on or before the
     operating day; absent one, the recorded publication or edition day.
     Unknown or tied dates do not resolve.
6. **Unresolved.** If no step resolves the pair, report it as unresolved
   with the reason. An unresolved conflict is a finding, not a failure of
   the tool, and never falls back to a default winner.

## Rank ladders and recorded basis classification

Rank describes the recorded basis document, not the ultimate instrument a
provision summarises. Where the recorded basis is guidance, an index or an
issuer communication, the rank is that class, and the underlying binding
instrument is unrecorded. Ladders are ordered superior first.

| Legal order | Ladder |
| --- | --- |
| US | primary_legislation, secondary_legislation, sro_rule, guidance |
| EU | eu_act, guidance |
| international | international_standard, guidance |
| private | contract |

The register's source documents classify as follows, from the issuer's own
markings recorded at fetch time. EUR-Lex instrument force follows the CELEX
document-type letter (`R` regulation, `L` directive). An issuer news release
carries no marked class and stays unknown.

| Recorded source type | Legal order | Rank | Binding force |
| --- | --- | --- | --- |
| US Code, 2024 edition | US | primary_legislation | statute |
| CFR annual edition | US | secondary_legislation | regulation |
| Federal Register 78 FR 17766 | US | guidance | guidance |
| FINRA rulebook | US | sro_rule | sro_rule |
| Joint supervisory FAQs, original PDF | US | guidance | guidance |
| Board supervisory notice | US | guidance | guidance |
| Joint release / Joint release 2025-119 | — | unknown | unknown |
| OFAC programme directory | US | guidance | guidance |
| Official Journal, original text | EU | eu_act | CELEX letter |
| EUR-Lex consolidated text | EU | eu_act | CELEX letter |
| ESMA interactive rulebook | EU | eu_act | unknown |
| BCBS standard / BCBS and IOSCO standard | international | international_standard | standard |
| ISDA documentation index | private | contract | contract_terms |
| DC rules index | private | contract | contract_terms |

A source type outside this table fails the build rather than defaulting.
A provision takes the single legal order of its basis documents, or `mixed`
when they span orders, and the most superior rank its basis establishes. An
unranked basis document does not lower a provision's rank. Binding force is
recorded where the issuer marks it and stays `null` otherwise.

## Binding force

`binding_force` records what the issuer marks the provision as: statute,
regulation, directive, sro_rule, standard, contract_terms or guidance. The
United Kingdom analogue is the FCA Handbook's R, E, G and D levels (FCA
Reader's Guide, GEN 2); that marker is recorded verbatim in the same field
when a UK source enters the register. Binding force describes the recorded
basis document. It is evidence for lex superior, not a resolution by itself:
guidance can rank below rules while still being the only recorded
statement on a point.

## Thresholds

A threshold is per provision, never universal. The dimensions are firm
type, client category, product, size or exposure, and date. A provision
whose recorded basis states no threshold has unknown scope: it is never
treated as applying to every firm, client, product, size or date, and its
scope never transfers to another provision. Scope that the register records
only in prose stays in prose until a dated source record supports the
structured field.

## Registers

The interpretation register carries three precedence registers. All entries
require unique ids and basis spans that exist in the register.

- `overrides`: `{id, over, under, basis, note}` — `over` prevails over
  `under`. Both must be recorded provisions.
- `deference`: `{id, kind, home, host, basis, note}` — `kind` is one of
  equivalence, substituted_compliance, recognition, passporting. The host
  order defers to the home order to the extent recorded.
- `conflicts`: `{id, provisions, interaction, more_specific, basis, note}`
  — exactly two provisions; `interaction` is `genuine_conflict` or
  `comply_together`; `more_specific`, where present, must be one of the two
  and supplies the lex specialis fact.

The registers start empty. BOCG records a precedence fact only when a
cited, dated public source supports it; an empty register means unknown, not
absence of law.

## Tools

Run `python3 tools/resolve_precedence.py --operating-date <day>
--knowledge-cutoff <day>` for the projection and conflict resolutions.
The resolver reads the published surface, writes no repository file, and
reports unresolved pairs rather than defaulting. Ad-hoc pairs given on the
command line are treated as asserted genuine conflicts.

Run `python3 tools/check_regulatory_sources.py` to re-fetch the cited
sources, compare them with the stored byte hashes and list candidates for
review. The check never mutates the published surface or the register; it
reports. Recency and staleness apply to the underlying regulatory sources,
not to the precedence rubric. The check is a command, not a service: there
is no daemon and no systemd worker. If it is scheduled, it is scheduled as
a FinExhaust Prefect deployment on the FinExhaust Prefect server at
`127.0.0.1:4201` only (see
[integrations/regulatory-source-check](../integrations/regulatory-source-check/README.md)).

## Consumer contract

The surface carries a `precedence` object: the rubric id, the rank ladders,
the per-provision legal order, rank and binding force derived from the
recorded basis, and counts. It binds to the surface digest. It establishes
no applicability to any firm, product or transaction; that remains a private
determination under SPEC-11's consumer contract.
