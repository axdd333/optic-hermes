# Copyleft and share-alike isolation

This folder is the only place Optic vendors GPL, AGPL, CC BY-SA or CC BY-NC-SA material.
Optic's own code stays MIT and talks to these files through `integrations/`.
Delete this folder to drop those inputs; the audit still runs.

Nothing GPL or AGPL is copied here. The candidates that use those licenses
(TruffleHog, theHarvester, holehe, web-check, git-filter-repo) were not vendored.
Reasons are in `THIRD_PARTY.md`.

| Path | Upstream | License |
| --- | --- | --- |
| `whatsmyname/` | WebBreacher/WhatsMyName `wmn-data.json` | CC BY-SA 4.0 |
| `badbool/` | yaelwrites/Big-Ass-Data-Broker-Opt-Out-List | CC BY-NC-SA 4.0 (non-commercial) |
