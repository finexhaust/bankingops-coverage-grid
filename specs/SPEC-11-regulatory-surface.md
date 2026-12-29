# SPEC-11 · Regulatory coverage by operating area

This specification defines a public, reproducible index of regulatory context.
The input population is exactly the current BOCG matrix selected in
`reference/taxonomy-source.json`. The generator visits every area before it
examines any cell. Institutional records, task outcomes, corpus density,
model responses and downstream scores cannot add or remove an area.

## Identity and inheritance

An area retains its exact division key, reference, descriptive consensus tier,
corroboration status and context links. Prior-only areas remain separately
addressable. No parent, neighbouring area, transaction standard or institution
can supply a missing legal perimeter. Tier measures consensus in the source
panel. BOCG assigns no economic ranking through this index.

Each A1 anchor joins its corroboration row by exact area and anchor text.
Its ID binds the area and wording. Its evidence digest binds the complete
corroboration record. Preserve all states. Exclude refuted material from
positive support and retain its rejection history. A verified citation still
needs a legal interpretation and a dated perimeter determination.

Each control point belongs to its own declared division. Follow its direct
citations, then the exact proposed obligation, layer, clock and citations where
present. No match means a visible gap. Preserve unallocated layers and clocks.
An ISDA reference is discoverable on exactly the same basis as any other
source. A private contract, market convention, membership rule, supervisory
guidance and binding law can coexist and have different effects.

Functions and tasks inherit the area's **candidate context** through their
released division keys. No cross-product of tasks and control points is
asserted. Inclusion establishes no applicability, performance, authority,
breach, culpability or right to act.

## Consumer contract

Bind the release manifest, surface digest, area, anchor or cell ID, source
digest and definition digest. The immutable public index remains separate
from a private, signed applicability overlay. Bind that overlay to particular
legal persons and capacities, instrument versions, governing locations,
activities, factual triggers, dates, exceptions, evidence and decisions.
Operational evidence can support a private determination. It cannot mutate a
public definition. A changed dependency reopens its interpretation.

Run `python3 tools/build_regulatory_surface.py` for generation. The release
builder recomputes the index, checks all dependencies are in the manifest
and refuses mismatches. The surface digest is SHA-256 of the compact, sorted
UTF-8 JSON object without `surface_sha256`. Source hashes bind exact bytes.
See [the schema](regulatory-surface.schema.json) and
[the generated index](../reference/regulatory-surface.v1.json).

## Temporal review of public provisions

`reference/regulatory-interpretations.v1.json` adds a dated interpretation
register. Each current area poses its own operational question. Every anchor
and control point has a decision keyed by the original identifier and a
digest of the exact definition. Quarantine, corrections, scope limitations
and prior proposals remain visible. A correction is a new lead. It does
not rewrite the historical corroboration result. Count each provision once
per area, even when several references point to it. Counts of original
proposal cells and counts of candidate interpretations are distinct.

Each interpretation states the relevant actor, trigger, action, timing,
discriminator and evidence. Its basis consists of archived public documents
and exact byte ranges with separate SHA-256 commitments. A span can identify
an article, a section or a complete dated publication. The paragraph
locator narrows the question within that source. Local evidence holders
recheck bytes. This public index carries metadata and original analysis.
Source verification confers no institutional approval.

Always project an operating date and a knowledge cutoff. The recorded
observation timestamp, publication day, consolidation or edition day and
legal effect date are distinct. Unknown dates stay unknown. A historical
edition is evidence of text on a date. It cannot by itself establish when
that text commenced or ceased to apply. Never infer an uninterrupted
interval from matching snapshots. Use a new dated source record for a
subsequent edition and preserve the predecessor. Changed section text
requires interpretation. The section comparisons use whitespace-normalised
XML text, including editorial notes. They make no claim of legal change.

Issuer events are ordered per instrument and issuer. Announcement, issuance,
commencement, scope notices and withdrawal remain separately evidenced.
Only a visible event with effect on or before the selected day can change
the projected status. Later material belongs in a reconstructed view with
its own explicit cutoff. A withdrawal closes the relevant instrument for
the named issuer. It cannot close another authority’s position or extinguish
an accrued duty by implication. Day-resolution records are unsuitable for
an intraday decision. No public projection establishes what a firm or
analyst saw, grants a mandate or proves a breach.

When two recorded provisions bear on the same point, [SPEC-12](SPEC-12-regulatory-precedence.md)
fixes the precedence rubric: harmonisation first, explicit overrides, then
deference across legal orders or lex superior, lex specialis and lex
posterior within one, and unresolved otherwise.
