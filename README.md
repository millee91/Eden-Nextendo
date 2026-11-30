# NexDen

A fork of Eden featuring Nextendo Network integration, bundled GPU drivers on Android and automated builds based on the latest Eden Nightly.

Currently a private experimental project. Public distribution is pending licensing, signing and online-service review.

## Credits & acknowledgements

NexDen is based on Eden, not DEN. We gratefully acknowledge the original developers and contributors:

### Emulation & online services
- [Eden](https://git.eden-emu.dev/eden-emu/eden) — emulation core and upstream Nightly builds.
- [DEN / DEN2](https://github.com/Dmr77680/Den2) — source of ported Nextendo integration code.
- [Nextendo Network](https://nextendo.network/) — online services and multiplayer infrastructure.
- **yuzu** — original emulation foundation.

### GPU drivers
- [MaliSX2](https://github.com/bmdhacks/malisx2) — ARMSX2 and bmdhacks.
- [faux123 PanVK](https://github.com/faux123/panvk-faux123-driver-rg556) — faux123.
- [JimVulkan PanVK](https://github.com/JimVulkan/mali-panvk) — JimVulkan.
- [FristOneRR PanVK](https://github.com/FristOneRR/FristOneRR-Panvk-Driver) — FristOneRR.
- [TurnipZ](https://github.com/AlexSanz0902/turnip-sd865-z) — AlexSanz0902.
- [Mesa](https://mesa3d.org/) — underlying graphics driver infrastructure.

All credit for original implementations belongs to their respective developers. Original copyright and license notices remain applicable. See upstream projects for complete contributor lists. NexDen is unofficial and is not affiliated with or endorsed by Eden, DEN, Nextendo or Nintendo.

## Nightly builds

- Android ARM64: stable and prerelease Mali and Adreno driver bundles, when available.
- Steam Deck: Linux x86-64 AppImage.
- ARMadaOS: Linux AArch64 AppImage using system graphics drivers.
- ROCKNIX: Linux AArch64 Ports package with optional native MaliSX2 drivers, when available.

Builds track the official Eden Nightly; no separate stable channel is maintained. Physical-device compatibility and online support vary and are not universally verified.

## Sources and build workflow

- Eden baseline: `1cd2ecd562c5679c3220129259b64d3f38b862cf` (2026-11-26).
- DEN reference snapshot: `ecb1273661c0b2859811db580de629e8c0995bed`.
- Common base: `20e7c13f0856dff28a80e1aede1f63a331ae93b4`.
- Main contains integration tooling; upstream-nightly tracks the imported baseline. Reviewed port branches are applied to official upstream Nightly source by GitHub Actions.
- Preserve Eden's CPU/GPU implementation, original notices and authenticated TLS. Use authorized Nextendo clients only. Do not distribute games, firmware or keys.

## License

GPL-3.0-or-later for the combined emulator; third-party components retain their applicable licenses and notices. Public binary distribution requires access to corresponding source and required license materials. Driver licenses are retained by the bundling process.
