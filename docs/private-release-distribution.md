# NexDen private release distribution

Android ARM64 and Steam Deck x86-64 Nightly packages are distributed through the separate private repository `millee91/NexDen-Releases` after opt-in. The source and workflow repository remains private.

## Configure in Eden-Nextendo (Settings > Secrets and variables > Actions)

- `RELEASE_READ_TOKEN`: fine-grained PAT restricted to NexDen-Releases, Contents read-only, Metadata read-only. This credential may ultimately be embedded in distributed clients and MUST NOT access the source repository.
- `RELEASE_WRITE_TOKEN`: separate fine-grained PAT restricted to NexDen-Releases, Contents read/write, Metadata read-only. Keep in Actions Secrets only. Never embed in a client.
- Repository variable `NEXDEN_RELEASES_ENABLED`: set to `true` only after both secrets are configured and destination privacy verified.

When disabled, existing publication to the source repository continues. When enabled, discovery checks release tags in NexDen-Releases and publication targets the mirror's main branch (not a source commit SHA). Existing releases in the source repository are retained. The next missing Nightly is rebuilt normally. Tokens must never be committed or pasted into chat. Revoke a leaked write token immediately.

The first iteration enables release distribution only. In-app updating requires additional signed client builds; Android's inherited development signing key is not suitable for a trusted update channel. Android must use a dedicated signing key, and Steam Deck must verify update integrity before atomically replacing its own executable. Neither is enabled merely by routing releases to the mirror.

Because a shared read token can be extracted, treat all release assets as accessible to anyone receiving a copy of the app. No source history, credentials, signing keys, firmware or game keys belong in the distribution repository. Preserve attribution and satisfy corresponding-source requirements for recipients under applicable licenses.
