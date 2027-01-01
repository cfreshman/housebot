# Development

The maintained release, external home configuration and optional local adapter projects have distinct lifecycles. Document contract changes and upgrade paths. Never make one home's local patch a required product dependency.

This file governs development of housebot. See SETUP.md for installation.

- Keep app-specific code in apps, shared UI and wire protocols in packages, authorities in services, hardware-specific code in native, and optional agent tools in harness. Ordinary home startup must work without the harness.
- Use `modules/layout.json` to locate an existing implementation. Change a shared source once, review aliases, and keep path rewrites in `tools/installation_layout.py` or the overlay map. Never edit a generated installation as the canonical source. Run the [assembly checks](docs/CUTOVER.md) for provider changes.
- Keep one enrollment broker and one grant registry. Preserve authenticated owner checks, viewer, host and endpoint identities, scopes and existing device completion.
- Retain observation identity, nullable physical time, raw archive isolation and direct UDP delivery. Use established algorithms. Distinguish observed facts, estimates and physical effects.
- Use lowercase housebot and housebot harness. Both import packages/ui. Define colors in packages/ui/theme.css. Preserve full motion with both OS settings. Test touch, long content, first use and scrolling at 393 × 793 CSS pixels at 3× and desktop.
- Use disposable fixtures. Keep tests away from live devices, private deployments and real data. Run `npm test`, `node tests/clean-install.mjs` and the browser checks in docs/VERIFICATION.md. Inspect renders.
- Review changes to source hashes before importing upstream work. Keep deployment output, private identities, state and media outside the tree. Update the export manifest after reviewing the file list.
- Find live module ownership and the current receipt with [development paths](docs/DEVELOPMENT-PATHS.md) and `python -B tools/component.py FILENAME --installed ../housebot-local/current`.
