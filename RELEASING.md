# Releasing chip

This checklist is the canonical release path. If anything here is wrong
or missing, update this file *first*, then run the release.

## Versioning

`chipspec` is a single package with one version, tracked in four places
that must move together:

- `pyproject.toml` (`[project].version`)
- `src/chip/version.py`
- `.claude-plugin/plugin.json` (`version`)
- `.codex-plugin/plugin.json` (`version`)

Version bump rules:

- **Patch (0.1.0 → 0.1.1)** — bug fixes, doc updates, wire-format
  clarifications. No spec changes, no API additions.
- **Minor (0.1.1 → 0.2.0)** — new spec surface (ports, stages, receipt
  fields) or validator API that stays backward-compatible.
- **Major (0.x → 1.0)** — a deliberate stability declaration for the
  spec, not a routine feature release.

## The checklist

1. **All tests pass locally.**
   ```bash
   uv run pytest -q
   ```

2. **Bump all version strings.**
   ```bash
   OLD=0.1.0; NEW=0.1.1
   sed -i "s/version = \"$OLD\"/version = \"$NEW\"/" pyproject.toml
   sed -i "s/VERSION = \"$OLD\"/VERSION = \"$NEW\"/" src/chip/version.py
   sed -i "s/\"version\": \"$OLD\"/\"version\": \"$NEW\"/" \
     .claude-plugin/plugin.json .codex-plugin/plugin.json
   ```

2b. **Re-sync the plugin skills tree.** `src/chip/skills/` is canonical and ships
   with the package; `skills/` is the plugin copy used by both
   `.claude-plugin/plugin.json` and `.codex-plugin/plugin.json`.
   ```bash
   rm -rf skills && cp -r src/chip/skills skills
   ```
   `tests/test_plugin_skills.py` fails on any drift in either direction and
   verifies that `.claude-plugin/plugin.json` and `.codex-plugin/plugin.json`
   both match `src/chip/version.py`, so this is checked rather than remembered.

3. **Update `CHANGELOG.md`.** Add a new dated heading at the top:
   ```markdown
   ## [X.Y.Z] — YYYY-MM-DD

   ### Added
   - …

   ### Fixed
   - …
   ```
   Be specific. Future-you and downstream hosts both read this.

4. **Update `docs/index.html`.** The GitHub Pages landing page is a
   marketing surface, not auto-generated — it lags if we forget.
   Minimum edits on every release: both version markers — the header badge
   (`.mark-sub`, line 26) and the "Where it stands" status paragraph
   (`#status`, line 582).

5. **Run the test suite one more time.** Version bumps occasionally
   touch version-format tests.
   ```bash
   uv run pytest -q
   ```

6. **Commit the release.**
   ```bash
   git add pyproject.toml src/chip/version.py \
     .claude-plugin/plugin.json .codex-plugin/plugin.json \
     skills CHANGELOG.md docs/index.html
   git commit -m "chore(release): X.Y.Z"
   ```

7. **Tag and push.**
   ```bash
   git tag -a vX.Y.Z -m "vX.Y.Z — one-line summary"
   git push origin main
   git push origin vX.Y.Z
   ```

8. **Create the GitHub release.** Use `gh release create` with
   `--notes` via a heredoc so Markdown renders cleanly:
   ```bash
   gh release create vX.Y.Z \
     --title "vX.Y.Z — short tagline" \
     --notes "$(cat <<'EOF'
   ## Highlights
   …

   **Full diff:** https://github.com/lavallee/chip/compare/vX.Y.Z-1...vX.Y.Z
   EOF
   )"
   ```
   `.github/workflows/publish.yml` is currently `workflow_dispatch`-only
   (trusted publishing via OIDC, `skip-existing`, `pypi-chipspec` environment)
   pending PyPI trusted publisher registration — creating a GitHub release
   does **not** trigger it yet. Once the pending publisher is registered on
   PyPI, dispatch `publish.yml` manually (or restore its `release:
   types: [published]` trigger) rather than running `uv publish` locally.

## Post-release

- Confirm the release at https://github.com/lavallee/chip/releases.
- If `docs/index.html` changed, wait ~1 minute for GitHub Pages to
  deploy, then verify both version markers updated.
- Once PyPI trusted publishing is registered, dispatch `.github/workflows/publish.yml`
  (or verify the release-triggered run once restored) and confirm the new
  version shows on https://pypi.org/project/chipspec/.
