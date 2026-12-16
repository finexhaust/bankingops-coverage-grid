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
