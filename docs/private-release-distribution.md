# NexDen private release distribution

Android ARM64 and Steam Deck x86-64 Nightly packages are distributed through the separate private repository `millee91/NexDen-Releases` by the main Nightly workflow. The source and workflow repository remains private.

## Configure in Eden-Nextendo (Settings > Secrets and variables > Actions)

- `RELEASE_READ_TOKEN`: fine-grained PAT restricted to NexDen-Releases, Contents read-only, Metadata read-only. This credential may ultimately be embedded in distributed clients and MUST NOT access the source repository.
- `RELEASE_WRITE_TOKEN`: separate fine-grained PAT restricted to NexDen-Releases, Contents read/write, Metadata read-only. Keep in Actions Secrets only. Never embed in a client.

Discovery checks release tags in NexDen-Releases and publication targets the mirror's main branch (not a source commit SHA). Main has been switched to the separate private repository; missing credentials fail the job rather than falling back to the development repository. Existing releases in the source repository are retained. The next missing Nightly is rebuilt normally. Tokens must never be committed or pasted into chat. Revoke a leaked write token immediately.

The first iteration enables release distribution only. In-app updating requires additional signed client builds; Android's inherited development signing key is not suitable for a trusted update channel. Android must use a dedicated signing key, and Steam Deck must verify update integrity before atomically replacing its own executable. Neither is enabled merely by routing releases to the mirror.

Because a shared read token can be extracted, treat all release assets as accessible to anyone receiving a copy of the app. No source history, credentials, signing keys, firmware or game keys belong in the distribution repository. Preserve attribution and satisfy corresponding-source requirements for recipients under applicable licenses.

Each Nightly is published as one release with Android and Steam Deck assets and a common SHA256SUMS.txt. Both packages must be available before publishing. The workflow reuses verified existing platform-specific r2 releases for migration rather than rebuilding them. Old releases are retained until the combined release is verified.
