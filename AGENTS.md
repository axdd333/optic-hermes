# Optic for agents

The plugin package root is this repository. Import adapters as `integrations`, not as a nested `optic/` package.

This branch (`cursor/optic-oss-integrations-7f44`) adds optional open-source adapters under `integrations/` and vendored data under `third_party/`. Read `COORDINATION.md` before editing the files it lists.

Another agent (Gemini, in Antigravity, on the owner's local copy) is working on Optic in parallel. Rebase onto that work, or agree who edits a file, before changing anything in the touched list. New behavior belongs in `integrations/` or `third_party/` unless a pipeline hook is required.
