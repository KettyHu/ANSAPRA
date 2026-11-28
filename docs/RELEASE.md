# Release Process

SemVer for an application whose surface is a website plus a local runner.

| Bump | When |
| --- | --- |
| **MAJOR** | Breaking change to the `users.json` schema, prompt contract, or public API paths |
| **MINOR** | New capability (streaming, chart type, export) without breaking existing data |
| **PATCH** | Fixes, prompt tuning, copy changes, dependency bumps |

## Pre-release checklist

- [ ] `DEEPSEEK_API_KEY` / `SECRET_KEY` read from env only; `git grep -n "sk-"` returns nothing
- [ ] `python -m compileall app.py` clean
- [ ] Smoke test: register → questionnaire → upload PDF → interpret → chart → chat
- [ ] `/health` returns 200 on the deployed instance
- [ ] `CHANGELOG.md` has an `## [Unreleased]` section ready to promote
- [ ] `README.md` version badge resolves to the new tag after publishing
- [ ] Uploads directory and `data/` are not staged

## Tag and publish

```bash
# 1. Promote the changelog
#    move entries from [Unreleased] under [X.Y.Z] - YYYY-MM-DD

git switch main && git pull
git add CHANGELOG.md
git commit -m "chore(release): vX.Y.Z / 发布 vX.Y.Z"

# 2. Annotated tag
git tag -a vX.Y.Z -m "ANSAPRA vX.Y.Z"

# 3. Push
git push origin main --follow-tags
```

Pushing the tag triggers `.github/workflows/release.yml`, which:

1. builds a source archive (`ansapra-X.Y.Z.tar.gz`, excluding `.venv`, `data/`, `uploads/`),
2. extracts the matching `CHANGELOG.md` section,
3. creates the GitHub Release with the archive attached and notes generated from commits.

## Release body template

```markdown
## ANSAPRA vX.Y.Z — <short name>

**Live:** https://ansapra.com

### Added
- ...

### Changed
- ...

### Fixed
- ...

### Security
- ...

### Upgrade notes
- Schema change? migration command:
- Env vars added?

**Local install**
```bash
git clone --branch vX.Y.Z https://github.com/KettyHu/ANSAPRA.git
cd ANSAPRA && pip install -r requirements.txt
cp .env.example .env   # add DEEPSEEK_API_KEY
python scripts/setup_local.py && python app.py
```

> Network note: the hosted instance sits on a server with regional access policy; from outside that region, use the local install instead.
```

## Hotfix path

```bash
git switch -c hotfix/security-<slug> main
# fix, test
git commit -m "fix(security): ... / 修复 ..."
git switch main && git merge --no-ff hotfix/security-<slug>
git tag -a vX.Y.Z+1 -m "ANSAPRA vX.Y.(Z+1) hotfix"
git push origin main --follow-tags
```

## Rollback

1. Deploy the previous tag on the server: `git checkout vX.Y.(Z-1) && gunicorn -c gunicorn_config.py app:app`.
2. Mark the bad release as **pre-release** in GitHub UI rather than deleting it — the audit trail matters if it involved a data migration.
3. If a credential leaked, revoke first, roll back second.

## Versioning note on the current history

`v1` was published as a bare URL with no artifact. Treat `v1.0.0` as the retrospective baseline for the deployed site, and start the real cadence at `v1.1.0` — which is the security-hardening release, and must not be tagged until the exposed key has been rotated and purged.
