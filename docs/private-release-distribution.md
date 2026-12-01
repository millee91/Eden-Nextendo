# NexDen private release distribution

Android ARM64 and Steam Deck x86-64 Nightly packages are distributed through the separate private repository `millee91/NexDen-Releases` by the main Nightly workflow. The source and workflow repository remains private.

## Configure in Eden-Nextendo (Settings > Secrets and variables > Actions)

- `RELEASE_READ_TOKEN`: fine-grained PAT restricted to NexDen-Releases, Contents read-only, Metadata read-only. This credential may ultimately be embedded in distributed clients and MUST NOT access the source repository.
- `RELEASE_WRITE_TOKEN`: separate fine-grained PAT restricted to NexDen-Releases, Contents read/write, Metadata read-only. Keep in Actions Secrets only. Never embed in a client.

Discovery checks release tags in NexDen-Releases and publication targets the mirror's main branch (not a source commit SHA). Main has been switched to the separate private repository; missing credentials fail the job rather than falling back to the development repository. Existing releases in the source repository are retained. The next missing Nightly is rebuilt normally. Tokens must never be committed or pasted into chat. Revoke a leaked write token immediately.

## Enable in-app updates (r3)

The Nightly workflow injects the NexDen updater on both platforms when all three dedicated signing secrets are present. Until then, ordinary r2 Nightlies continue without the updater. The first r3 release rebuilds both platforms even if the same upstream Nightly already has an r2 release; it publishes one combined release and an update.json manifest with the build number and SHA-256 checksums. Existing cache optimizations remain in place.

Generate a persistent Android signing key on a trusted local machine with Java's keytool. Store a secure offline backup of the keystore and its password; do not generate a new key for every release.

    keytool -genkeypair -keystore nexden-signing.p12 -storetype PKCS12 -alias nexden -keyalg RSA -keysize 3072 -validity 10000

Add the following repository Actions secrets in Eden-Nextendo (not NexDen-Releases):

- NEXDEN_ANDROID_KEYSTORE_B64: base64 of the PKCS12 file.
- NEXDEN_ANDROID_KEYSTORE_PASS: the password chosen when creating it.
- NEXDEN_ANDROID_KEY_ALIAS: nexden (or the chosen alias).

The key password must match the store password. In PowerShell, with GitHub CLI installed and authenticated, use:

    [Convert]::ToBase64String([IO.File]::ReadAllBytes((Resolve-Path .\nexden-signing.p12).Path)) | gh secret set NEXDEN_ANDROID_KEYSTORE_B64 --repo millee91/Eden-Nextendo
    gh secret set NEXDEN_ANDROID_KEYSTORE_PASS --repo millee91/Eden-Nextendo
    gh secret set NEXDEN_ANDROID_KEY_ALIAS --repo millee91/Eden-Nextendo --body nexden

Trigger the Nightly workflow manually or allow the next scheduled run. The dedicated key is used only to sign the APK after compilation; it is not embedded in either application. The embedded read token is recoverable and must remain restricted to release contents.

On Android, export app data (including saves and configuration) before removing the old r2 development-signed APK. Android will not install a differently signed APK over the existing package. Install the first r3 APK manually and import the data. Future updates are available under Settings > Check for updates. Enable installation from NexDen when Android asks and confirm the system installer. The updater verifies package name, increasing version, SHA-256 and matching signing certificates.

On Steam Deck, install the first r3 AppImage manually. Use Updates > Check for NexDen updates; the updater verifies the size and SHA-256 before atomically replacing a writable AppImage. Restart NexDen afterwards. The desktop integrity check trusts the authenticated release repository and TLS; there is not yet a separate cryptographic signature for its manifest.

Both updaters select the newest published r3 release and reject non-newer workflow build numbers. Device-level update installation has not yet been validated. If the read token expires or is revoked, existing clients may need a manually installed build with a replacement credential.

Because a shared read token can be extracted, treat all release assets as accessible to anyone receiving a copy of the app. No source history, credentials, signing keys, firmware or game keys belong in the distribution repository. Preserve attribution and satisfy corresponding-source requirements for recipients under applicable licenses.

Each Nightly is published as one release with Android and Steam Deck assets and a common SHA256SUMS.txt. Both packages must be available before publishing. The workflow reuses verified existing platform-specific r2 releases for migration rather than rebuilding them. Old releases are retained until the combined release is verified.
