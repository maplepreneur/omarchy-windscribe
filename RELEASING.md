# Releasing

**Pushing to `main` makes a build available to users immediately.** Omarchy clones the default branch for new installs. Its updater fetches the default branch’s tip, shows the diff for confirmation, fast-forwards the installed checkout, validates it and reloads plugins. A GitHub release and a verified marketplace listing are separate publication steps.

## Branches

| Branch | Purpose |
| --- | --- |
| `main` | Released code. Every commit here is a tested snapshot. Force-push and deletion are disabled. |
| `staging` | Integration. Every fix and feature merges here first and is run on a real Omarchy machine. |
| `feat/…`, `fix/…` | One change each, branched from `staging`, merged back with `--no-ff`. |

## Day to day

```bash
git switch staging && git pull --ff-only origin staging &&
  git switch -c fix/server-picker
```

After committing and testing the change, merge it into `staging`. Substitute your branch name in both examples.

```bash
git switch staging && git merge --no-ff fix/server-picker && git push origin staging
```

For a desktop test, use a clean test installation in `~/.config/omarchy/plugins/io.github.maplepreneur.omarchy-windscribe`. Fetch and switch to the intended revision there, then verify the loaded manager. If Omarchy keeps the previous widget in memory, run `omarchy restart shell`. Return the test checkout to `main` before using the normal updater.

## Cutting a release

1. On `staging`, bump `version` in [manifest.json](manifest.json). Update the [README](README.md), [security notes](SECURITY.md) and screenshots. Use simulated data for previews and review them for sensitive information.
2. Run `tests/check`, including manifest validation and the isolated window test. Complete the [desktop, routing and recovery checks](docs/windscribe-roadmap.md#7-verify-upgrade-and-release) on a test system. Commit and push the tested `staging` revision.
3. Merge that revision, run the checks on the merge result and publish `main`.

   ```bash
   git switch main && git pull --ff-only origin main &&
     git merge --no-ff staging &&
     tests/check &&
     git push origin main
   ```

4. Create the annotated tag from the manifest version and publish a GitHub release with the change summary, setup steps and known limitations. For version 2.0.0 the tag is `v2.0.0`.

   ```bash
   version=$(jq -er '.version' manifest.json) &&
     git tag -a "v$version" -m "Windscribe $version" &&
     git push origin "refs/tags/v$version" &&
     gh release create "v$version" --verify-tag --title "Windscribe $version"
   ```

## Update the marketplace

Use the [verification form](https://github.com/omacom/omarchy-plugin-marketplace/issues/new?template=verify-plugin.yml) for the [existing listing](https://plugins.omarchy.org/plugin.html?id=io.github.maplepreneur.omarchy-windscribe). Check that the published default branch matches the release commit.

```bash
git rev-parse HEAD
git ls-remote origin HEAD
```

Choose **Verify and publish a newer upstream commit**. Enter `io.github.maplepreneur.omarchy-windscribe`, `https://github.com/maplepreneur/omarchy-windscribe` and the matching 40-character commit SHA. Read the verification acknowledgment. Keep **Manual setup** because the standalone CLI is installed separately.

The [marketplace workflow](https://github.com/omacom/omarchy-plugin-marketplace/blob/main/VERIFICATION.md#promoting-a-plugin-update) validates that commit and requires maintainer approval. If `main` changes during review, update the request and check the new reports. Confirm the listing’s version, preview and verified SHA after publication.

## Commits

Author and committer are the repository owner only. No co-author trailers.
