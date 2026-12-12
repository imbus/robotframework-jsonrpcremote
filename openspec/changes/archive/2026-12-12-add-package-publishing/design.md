# Design

## Context

See proposal.md for the motivation and the decisions confirmed on 2026-12-12.

**Packages today:** four packages share one version, 0.2.0. These are `robotframework-jsonrpcremote` (root `pyproject.toml`, `src/JsonRpcRemote`), `jsonrpcpeer`, `robotframework-jsonrpcremote-protocol` and `robotframework-jsonrpcremote-server` under `packages/`. All build with `uv_build`. They depend on each other without a version specifier: the client and the server on the peer and the protocol, and the protocol on the peer. `[tool.commitizen]` uses `version_provider = "pep621"`, `version_scheme = "pep440"`, `tag_format = "v$version"` and `major_version_zero`. Its `version_files` list the other three versions and the four `__version__.py`, and its `pre_bump_hooks` run `uv lock` and `git add uv.lock`. The uv workspace (`members = ["packages/*", "examples/*"]`, with the example in Node.js excluded) also holds `examples/simple-robot-jsonrpcserver`, which is not published. The dev group depends on it. `tests/examples/test_example_server.py` imports it, and `tests/docs/test_docs_examples.py` runs its command `simple-robot-jsonrpcserver`.

**CI today:** `ci.yml` (workflow name `CI`) runs for pushes to `main` and for pull requests. It has the jobs `lint` and `test`, the latter with 60 combinations of operating system, Python and Robot Framework, and it builds nothing. Its concurrency group `ci-${{ github.ref }}` cancels an older run of the same ref.

**Checked on 2026-12-12** (uv 0.13.14, commitizen 4.19.3, in a clone of `main`):

- `cz bump --get-next --devrelease 194 --allow-no-commit` gives `0.3.0.dev194` on `main` (194 commits after `v0.2.0`, with `feat` commits).
- After a tag:
  - With only a `fix` or `docs` commit, it gives `0.2.1.dev1`.
  - With a breaking change, it gives `0.3.0.dev2` (`major_version_zero`).
  - Without `--allow-no-commit`, a `docs`-only history gives `0.2.0.dev1`, which PEP 440 sorts before the released 0.2.0.
- After a pre-release, which `cz bump --prerelease rc` starts at `0.3.0rc0`, a `fix` commit gives `0.3.0.dev1`, which PEP 440 sorts before `0.3.0rc0`. With `--prerelease rc` added, a `fix`, a `feat`, a `docs` commit and a breaking change all give `0.3.0rc1.dev<n>`. `--prerelease alpha` after `0.3.0a0` gives `0.3.0a1.dev1`, and `--prerelease beta` after `0.3.0b0` gives `0.3.0b1.dev1`. PEP 440 orders `0.2.0 < 0.3.0.dev5 < 0.3.0a0 < 0.3.0a1.dev1 < 0.3.0a1 < 0.3.0b0 < 0.3.0rc0 < 0.3.0rc1.dev1 < 0.3.0rc1.dev2 < 0.3.0rc1 < 0.3.0 < 0.3.1.dev1` (checked with `packaging`).
- `cz version --project` prints the committed version, such as `0.3.0rc0`.
- `cz bump --version-files-only --devrelease <n> --allow-no-commit --yes` writes the version into the root `pyproject.toml` (pep621 provider), into every entry of `version_files` and into lines of exact pins that a `version_files` regex selects. It runs the `pre_bump_hooks`, appends a changelog section to `CHANGELOG.md`, and commits and tags nothing.
- `uv build --all-packages` builds every workspace member, today the example too, and `uv build` takes only one `--package` per call. uv offers no way to leave a member out.
- With the example out of the workspace (decision 3), `uv build --all-packages` gives exactly `jsonrpcpeer-<v>`, `robotframework_jsonrpcremote-<v>`, `robotframework_jsonrpcremote_protocol-<v>` and `robotframework_jsonrpcremote_server-<v>`, each as `-py3-none-any.whl` and `.tar.gz`. With the pins of decision 2, the metadata of the server wheel holds `Requires-Dist: jsonrpcpeer==<v>`.
- The example out of the workspace:
  - Its sources `workspace = true` then fail ("references a workspace in `tool.uv.sources` ... but is not a workspace member"), and `workspace = "../.."` works.
  - `uv.lock` then loses only the line of the example in its list of workspace members, and still has one `jsonrpcpeer`, the editable one from `packages/jsonrpcpeer`.
  - After `uv sync --all-extras --all-packages --dev`, the example is installed editable with its command. The 10 tests of `tests/examples/test_example_server.py` and `tests/docs/test_docs_examples.py::test_own_server`, which runs it, pass.
  - uv run in the example's folder treats the example as a project of its own: it creates a `uv.lock` and a `.venv` there, with the peer and the protocol editable from `../../packages/`.
- `uv lock` leaves `uv.lock` unchanged when the exact pins are added, because it records workspace members as `{ name = "jsonrpcpeer", editable = "packages/jsonrpcpeer" }` without a specifier.
- A dev set installs with pip and with uv when the root package is pinned (`==0.3.0.dev195`) or required as `>=0.3.0.dev0`, and with `--pre` or `--prerelease allow`. The pinned dev versions of the peer and the protocol then come along.
- `cz changelog --dry-run v0.2.0` refuses with "--incremental cannot be combined with a rev_range", because `changelog_incremental = true`.
- GitHub Actions supports `timezone` in `on.schedule`. A `workflow_run` job runs with `GITHUB_REF` set to the default branch.

## Goals / Non-Goals

**Goals:**

- What is tested is what is published: both jobs of `publish.yml` upload the artifact of one CI run, never a build of their own.
- A job that holds the upload token runs no code from the repository.

**Non-Goals:**

- Version lines started by a `-dev.0` tag, as PlatynUI has them.
- A test upload to TestPyPI.
- Changing how a release is made: `cz bump` locally, signed commit and tag, push.
- Publishing the examples.

## Decisions

### 1. commitizen derives the dev version in the build job

The job `build` checks out the full history (`fetch-depth: 0`, which brings the tags). It counts the commits since the newest version tag: `git describe --tags --abbrev=0 --match 'v[0-9]*'`, then `git rev-list --count <tag>..HEAD`. If the count is above zero, it runs `uv run cz bump --version-files-only --devrelease <count> --allow-no-commit --yes`. If the committed version (`cz version --project`) is a pre-release, the step adds `--prerelease` with its phase: `alpha` for `a`, `beta` for `b`, `rc` for `rc`. On the tagged commit itself the count is zero, and the committed version, which `cz bump` wrote for the release, stays.

- commitizen already applies this repository's rules for the next version: Conventional Commits, `major_version_zero` and the PEP 440 scheme. So the dev version is the version that the next `cz bump` would create, followed by `.dev<count>`. The count grows with every commit on `main`, so later builds get higher numbers.
- `--allow-no-commit` makes a history without `feat` or `fix` a patch increment, so a dev version always sorts after the last release.
- `--prerelease` with the phase of a pre-release makes its dev versions those of the next pre-release of the same phase, such as `0.3.0rc1.dev1` after `0.3.0rc0`. Without it, commitizen gives `0.3.0.dev1`, which sorts before the pre-release, so an installer with `--pre` would keep choosing `0.3.0rc0` (checked). A tag of the next phase, such as `v0.3.0rc0` after `0.3.0b1.dev4`, still sorts after the dev versions before it.
- The appended changelog section and the `uv lock` of the hooks only change the runner's checkout. Neither goes into a package.
- **Alternative:** port PlatynUI's `scripts/tools.py` and `update-git-versions.py`. About 150 lines that repeat commitizen's increment rules, with their own tests.
- **Alternative:** dynamic versions from git (`hatch-vcs`, `setuptools-scm`). Needs another build backend and changes the release, because the committed version would no longer be the release's.

### 2. Exact pins, kept by `cz bump`

The root and the server package require `jsonrpcpeer==<v>` and `robotframework-jsonrpcremote-protocol==<v>`, the protocol package requires `jsonrpcpeer==<v>`, and the root package's extra `server` requires `robotframework-jsonrpcremote-server==<v>`. The protocol's dependency list and the extra move to one entry per line, like the other dependency lists. Then one `version_files` entry per file, `<file>:^    "(jsonrpcpeer|robotframework-jsonrpcremote-(protocol|server))==`, selects exactly the pin lines. commitizen replaces the old version only on lines that the regex selects, so `robotframework>=7.2` and `typing_extensions>=4.13.0` stay as they are.

- A new test in `tests/test_packaging.py` checks two things. First, the four packages have one version, and every dependency on one of them, in an extra too, is `==` that version. Second, every pin line is selected by a `version_files` regex of its file. The first catches a pin that a hand edit left behind. The second catches a pin that the next `cz bump` and the build job would leave behind.
- The extra was left out at first. The first dev build showed it: `robotframework-jsonrpcremote[server]==0.3.0.dev196` installed the server 0.2.0, so the pin and the tests' look at the extras came with a fix afterwards.
- **Alternative:** a minimum (`>=<v>`). Installing a newer client next to an older server package would then be allowed. The four packages are only tested together at one version, and the users keep them in step.

### 3. The example leaves the uv workspace

The root `pyproject.toml` sets `members = ["packages/*"]`. The `exclude` of the example in Node.js is no longer needed, because nothing under `examples/` is a member. `simple-robot-jsonrpcserver` gets the source `{ path = "examples/simple-robot-jsonrpcserver", editable = true }`, so the dev group still installs it, editable and with its command. Its own `pyproject.toml` takes `jsonrpcpeer` and `robotframework-jsonrpcremote-protocol` from `{ workspace = "../.." }`, the repository's workspace. `.gitignore` gets `examples/simple-robot-jsonrpcserver/uv.lock`, the lock that uv writes when it runs in the example's folder.

- `uv build --all-packages` then builds the four packages and nothing else, in CI (decision 4) and locally, as AGENTS.md and CONTRIBUTING.md describe it.
- In its folder, the example behaves like the server project of a user: an environment of its own, with this repository's peer and protocol.
- **Alternative:** keep the member and build with one `uv build --package` per package. Then `--all-packages` keeps building the example locally.
- **Alternative:** `[tool.uv] package = false` for the example. uv would no longer install it, so its command and its module would be missing for the tests.

### 4. One artifact with the whole set

The job `build` runs on Linux for every push, pull request and version tag. It builds with `uv build --all-packages`, which writes to `dist/`, and uploads `dist/` as the artifact `dist`, with `if-no-files-found: error`. CI itself uploads nothing to PyPI. The job gets `timeout-minutes: 20` like the others, and `ci.yml` gets `tags: ["v*"]` under `push`.

- Building on pull requests checks the packaging before the merge. The artifact of such a run is never published, because `publish.yml` takes only push runs of `main` and of tags.
- **Alternative:** build in `publish.yml`. Then the published files would not be the ones the tested run built, and the job holding the token would run the build backend from the repository.

### 5. The nightly job finds the newest run on `main` and waits for it

The job `dev` of `publish.yml` runs on `schedule` (`23 2 * * *`, `timezone: Europe/Berlin`) and on `workflow_dispatch`. It has a concurrency group `publish-dev` without cancelling. It checks out nothing and needs only `gh` and uv (`astral-sh/setup-uv` without cache). Its steps, in bash:

1. Ask `gh run list --workflow ci.yml --branch main --event push --limit 1` for the newest run with its id, status and conclusion. While that run is not completed, it waits 60 seconds and asks again, at most two hours. A run that a newer push starts meanwhile takes the place of the old one.
2. If the newest run did not succeed, is not done in time, or does not exist, the job says so and ends green. An older green run is never taken: on `main` it may be an unfinished state between two commits of one piece of work.
3. Download the artifact `dist` of that run with `gh run download`. If the root wheel carries no `.dev` version, the run built a release commit and its tag publishes it, so the job ends.
4. Upload in dependency order: `jsonrpcpeer`, the protocol, the server, the client. Each package goes up in its own call, `uv publish --trusted-publishing always --check-url https://pypi.org/simple/ <wheel> <sdist>`. The client comes last, so PyPI never offers a client whose pins cannot be met. `--check-url` skips files that PyPI already has, so a repeated run uploads only what is missing.

- **Alternative:** a Python script with unit tests, like PlatynUI's `publish_dev.py` and `release_wheels.py`. That is right for 23 wheels on nine platforms. For eight files of four pure-Python packages, a few lines of shell in the workflow are enough.
- **Alternative:** upload after every green push (`workflow_run`). Simpler, but not chosen (proposal).

### 6. The release job uploads the tag's run, then creates the GitHub release

The job `release` runs on `workflow_run` of `CI` with `types: [completed]`. It runs only if the run succeeded, is a `push`, comes from this repository and has a `head_branch` that starts with `v`. CI runs for pushes only on `main` and on `v*` tags, so such a run is a version tag. Its steps:

1. Check out the tag's commit (`ref: head_sha`, `persist-credentials: false`), for `CHANGELOG.md` only.
2. Take the version from the tag (`v0.3.0` → `0.3.0`). Refuse a dev version, because dev versions come only from the nightly upload and their numbers would collide.
3. Download the artifact `dist` of the triggering run. Check that it holds exactly eight files, all of that version.
4. Upload to PyPI as in decision 5.
5. Cut the section `## v<version> ...` up to the next `## ` out of `CHANGELOG.md` with `awk`. It fails if the section is empty. Then create the release with `gh release create <tag> --verify-tag --title v<version> --notes-file <notes> dist/*`, with `--prerelease` for a version with `a`, `b` or `rc`.

- PyPI comes before the GitHub release. If the release fails, the packages are out and a re-run of the job skips them through `--check-url`. The other order would leave a release without packages, and a re-run would fail at `gh release create`.
- **Alternative:** `cz changelog --dry-run <version>` for the notes. It refuses a version with `changelog_incremental = true` (checked).
- **Alternative:** GitHub's generated notes. They list pull requests, and changes here go to `main` directly.

### 7. Trusted Publishing with the environment `pypi`

Both jobs use the environment `pypi`, whose deployment branches are limited to `main`. The workflow has `permissions: { actions: read, contents: read }`. Each job adds `id-token: write`, and `release` adds `contents: write` for the GitHub release. `schedule` and `workflow_run` run on the default branch, so both pass the branch rule. A `workflow_dispatch` from another branch does not. Each of the four PyPI projects gets a Trusted Publisher for owner `imbus`, repository `robotframework-jsonrpcremote`, workflow `publish.yml` and environment `pypi`.

- **Alternative:** a PyPI API token as a repository secret. A long-lived credential that every workflow of the repository could read.

## Risks / Trade-offs

- **[The workflows only run on GitHub]** → The steps run locally where possible (tasks). After the push, the first dev build is started by hand. The release path runs first with the next version tag, and its checks stop before any upload if the set is wrong.
- **[An upload stops halfway]** → Dependency order with the client last. `--check-url` makes the next run, the next night or a re-run of the release, upload only what is missing.
- **[PyPI accepts a file name only once]** → Both jobs upload the files of one CI run's artifact, so a re-run sends the same files. Only a rewritten history on `main` could produce a number again. `uv publish` then fails on the file of the same name, and the night's run is red. That is the right signal: `main` is never rewritten here.
- **[The setup outside the repository is missing]** → Without a Trusted Publisher or the environment, `uv publish` fails with an error about the missing OIDC token or publisher. The build job is unaffected. The tasks and CONTRIBUTING.md name the setup.
- **[`--pre` also admits pre-releases of other packages]** `pip install --pre` takes a pre-release of Robot Framework too, if there is a newer one. → Installing a pinned dev version (`==0.3.0.dev195`) avoids that, and its own dependencies come along (checked). Getting started shows `--pre` as the short form.
- **[uv in the example's folder makes a second environment]** → It uses the repository's peer and protocol through `workspace = "../.."`, and its `uv.lock` is ignored. From the repository's root, everything stays as before.
- **[A tag runs the whole test matrix again]** The release commit runs once for `main` and once for its tag. → Accepted. The tag's run is the one that gets released.
