# Eden-Nextendo

Private experimental Android port for Retroid Pocket 6 (Snapdragon 8 Gen 2).

## Sources
- Eden upstream: https://git.eden-emu.dev/eden-emu/eden
- Initial baseline: Eden Nightly 2026-11-26, `1cd2ecd562c5679c3220129259b64d3f38b862cf`.
- DEN reference: https://github.com/Dmr77680/Den2
- Common base: `20e7c13f0856dff28a80e1aede1f63a331ae93b4`.
- DEN snapshot: `ecb1273661c0b2859811db580de629e8c0995bed`.

## Status and workflow
The main branch contains integration tooling; the import workflow creates an unmodified `upstream-nightly` branch. Its audit artifact contains the DEN diff inventory, a provisional core-only patch, and three-way application/conflict reports. This patch is NOT a complete implementation and is not compiled or published.

Run Actions > Import Eden and audit Nextendo port. Review the artifact before creating a port branch.

## Port policy
- Preserve Eden's CPU and GPU implementation; review only necessary compatibility fixes.
- Port account, matchmaking and networking code, then minimal Android UI and separate app identity.
- Review mixed-purpose changes, remove unrelated chat/updater/telemetry/branding, verify TLS handling, and obtain an authorized Nextendo client identity before login tests.
- Preserve original license and attribution notices. Do not distribute keys, firmware or games.
- Build Android ARM64 only after conflict resolution; test offline parity and online functionality before enabling scheduled updates.

Unofficial project; not affiliated with Eden, DEN or Nextendo.
