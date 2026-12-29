# Regulatory source check — FinExhaust Prefect deployment

`flow.py` wraps `tools/check_regulatory_sources.py` (SPEC-12). It re-fetches
the regulatory sources cited by the BOCG interpretation register, compares
them with the stored SHA-256 commitments, and records the changed or
unreachable documents as candidates for review. It never mutates the
published surface, the register or any repository file; reports are written
to the output directory given at run time.

## Scheduling contract

The check is a command, not a service. There is no daemon and no systemd
worker. If it is scheduled, it must be a **FinExhaust Prefect deployment on
the FinExhaust Prefect server at `127.0.0.1:4201`** — never the Structric
Prefect server on `:4200`:

```sh
export PREFECT_API_URL=http://127.0.0.1:4201/api
prefect deploy integrations/regulatory-source-check/flow.py:regulatory_source_check \
  --name bocg-regulatory-source-check \
  --work-pool <finexhaust-work-pool> \
  --cron "0 6 * * 1"   # example: weekly
```

Run it once, ad hoc, with an explicit output directory:

```sh
python3 integrations/regulatory-source-check/flow.py /path/to/reports/dir
```

The repo checkout must be present and clean at the deployment's working
directory; the flow runs the checker from the checkout root so the stored
hashes correspond to the committed register.
