# Tasks

## 1. Workspace and pins

- [x] 1.1 Take `simple-robot-jsonrpcserver` out of the uv workspace (design decision 3):
  - In `pyproject.toml`, set `members = ["packages/*"]`, remove the `exclude` of the example in Node.js and its comment, and give `simple-robot-jsonrpcserver` the source `{ path = "examples/simple-robot-jsonrpcserver", editable = true }`.
  - In `examples/simple-robot-jsonrpcserver/pyproject.toml`, take both sources from `{ workspace = "../.." }`.
  - Add `examples/simple-robot-jsonrpcserver/uv.lock` to `.gitignore`.
  - Describe `uv build --all-packages` as building the four packages, without the examples: in AGENTS.md (Common Commands) and in CONTRIBUTING.md (Building the Packages).
  - Verify:
    - `uv lock` removes only the example from the list of workspace members in `uv.lock`, which still holds one `jsonrpcpeer`, editable from `packages/jsonrpcpeer`.
    - `uv sync --all-extras --all-packages --dev` succeeds, and `uv run --all-packages pytest tests/examples tests/docs/test_docs_examples.py::test_own_server` passes.
    - `uv build --all-packages` writes the wheels and sdists of the four packages to `dist/` and nothing of the example.
    - `uv lock` in `examples/simple-robot-jsonrpcserver/` writes a lock whose `jsonrpcpeer` and protocol are editable from `../../packages/`, and `git status` does not show that lock.
  - No unit or Robot test: the layout of the workspace is neither package behavior nor visible from Robot Framework. The existing tests of the example check that it stays installed.
- [x] 1.2 Pin the own packages exactly (design decision 2):
  - In `pyproject.toml` and `packages/server/pyproject.toml`, require `jsonrpcpeer==0.2.0` and `robotframework-jsonrpcremote-protocol==0.2.0`.
  - In `packages/protocol/pyproject.toml`, put the dependencies on one line each, and require `jsonrpcpeer==0.2.0`.
  - In `pyproject.toml`, put the extra `server` on its own line, and require `robotframework-jsonrpcremote-server==0.2.0` (added after the first dev build).
  - Add three entries to `[tool.commitizen] version_files`, one per file: `<file>:^    "(jsonrpcpeer|robotframework-jsonrpcremote-(protocol|server))==`.
  - Verify:
    - `uv lock --check` passes; the pins change nothing in `uv.lock`.
    - `uv sync --all-extras --all-packages --dev` succeeds.
    - In a clone of the repository with these edits committed locally, `uv run cz bump --version-files-only --devrelease 1 --allow-no-commit --yes` changes every pin to the new version and leaves `robotframework>=7.2` and `typing_extensions>=4.13.0` as they are.
- [x] 1.3 Add `tests/test_packaging.py::test_the_packages_share_one_version_and_pin_each_other_to_it`: the four `project.version` values are equal, and every dependency of a package on one of the four, in an extra too, is `==` that version. Also add `tests/test_packaging.py::test_every_pin_is_updated_by_cz_bump`: every pin line of a file is selected by a `version_files` regex of that file, matched line by line with `re.search` as commitizen matches it.
  - Counter-checks: dropping the `==0.2.0` of one pin, or of the extra `server`, makes the first test fail. Removing the `version_files` entry of `packages/server/pyproject.toml`, or the server from the regex of `pyproject.toml`, makes the second fail.
  - No Robot test: package metadata cannot be observed from Robot Framework.

## 2. Build in CI

- [x] 2.1 In `.github/workflows/ci.yml` (design decisions 1 and 4):
  - Add `tags: ["v*"]` under `push`.
  - Add the job `build` on `ubuntu-latest` with `timeout-minutes: 20`. It checks out with `fetch-depth: 0` and installs uv like the other jobs. A bash step writes the dev version: it counts the commits since `git describe --tags --abbrev=0 --match 'v[0-9]*'`, and only above zero runs `uv run cz bump --version-files-only --devrelease "$commits" --allow-no-commit --yes`. When `uv run cz version --project` is a pre-release, it adds `--prerelease alpha`, `beta` or `rc` for `a`, `b` or `rc`. The next step runs `uv build --all-packages`. Last, `actions/upload-artifact@v7` uploads `dist/` as `dist` with `if-no-files-found: error`.
  - Verify by running the two steps' commands in the clone of task 1.2:
    - `dist/` holds eight files, the four wheels and four sdists of `0.3.0.dev<count>`, and nothing of `simple-robot-jsonrpcserver`.
    - The `METADATA` of the server wheel requires `jsonrpcpeer==0.3.0.dev<count>` and `robotframework-jsonrpcremote-protocol==0.3.0.dev<count>`.
    - With pip, `pip install --find-links dist "robotframework-jsonrpcremote==<v>" "robotframework-jsonrpcremote-server==<v>"` in a new environment installs all four at `<v>`. `python -c "import JsonRpcRemote, robot_jsonrpcremote_server, jsonrpcpeer, robot_jsonrpcremote_protocol"` then works, and each package's `__version__` is `<v>`.
    - With a local tag `v0.2.1` on the clone's `HEAD`, the version step changes no file.
    - After `cz bump --prerelease rc --yes` in the clone (with `gpg_sign = false` there) and one `fix` commit, the version step writes `0.3.0rc1.dev1`. Without the `--prerelease` part of the step, it would write `0.3.0.dev1`.
    - `yaml.safe_load` of the workflow shows `push.tags == ["v*"]` and the job `build` with `timeout-minutes: 20`.

## 3. Publishing workflow

- [x] 3.1 Add `.github/workflows/publish.yml` (workflow name `publish`) with the job `dev` (design decisions 5 and 7):
  - Triggers: `schedule` with `cron: "23 2 * * *"` and `timezone: "Europe/Berlin"`, and `workflow_dispatch`.
  - Permissions: `actions: read` and `contents: read` at workflow level. At job level, `environment: pypi`, `id-token: write`, the concurrency group `publish-dev` with `cancel-in-progress: false`, and `timeout-minutes: 150`.
  - Steps: no checkout. `astral-sh/setup-uv@v10.3.3` with `enable-cache: false` and `ignore-empty-workdir: true` (added after the first dev build, which warned about the empty working directory). The `gh` steps get `GH_TOKEN: ${{ github.token }}` and `GH_REPO: ${{ github.repository }}`, the latter because there is no checkout.
    1. The search step: find the newest CI run for a push to `main`, wait up to two hours, hand on its id only when it succeeded, and end green otherwise.
    2. Download `dist` with `gh run download`.
    3. End when the root wheel carries no `.dev` version.
    4. Upload in dependency order with `uv publish --trusted-publishing always --check-url https://pypi.org/simple/`.
  - Verify:
    - Run the search step locally with `GH_REPO=imbus/robotframework-jsonrpcremote` and `GITHUB_OUTPUT` set to a scratch file. It reports the newest run on `main` and, if that run succeeded, writes its id.
    - Run steps 3 and 4 on the `dist/` of task 2.1, with `--dry-run --trusted-publishing never` added to `uv publish`. They check the eight files in the order peer, protocol, server, client.
    - With `dist/` of a version without `.dev` (task 2.1's tagged clone), step 3 ends before any upload.
- [x] 3.2 Add the job `release` to `publish.yml` (design decisions 6 and 7):
  - Trigger: `workflow_run` of `CI` with `types: [completed]`. Condition: success, event `push`, `head_branch` starting with `v`, and `head_repository.full_name == github.repository`.
  - Permissions: `environment: pypi`, `actions: read`, `contents: write` and `id-token: write`, and a concurrency group per tag.
  - Steps:
    1. Check out `head_sha` with `persist-credentials: false`.
    2. Take the version from the tag and refuse a `.dev` version.
    3. Download `dist` of the triggering run (`github.event.workflow_run.id`) with `gh run download`, with `GH_TOKEN` and `GH_REPO` as in 3.1, and check eight files of that version.
    4. Upload as in 3.1.
    5. Cut the notes out of `CHANGELOG.md` with `awk`, failing on an empty section, then `gh release create "$TAG" --verify-tag --title "v$VERSION" --notes-file <notes> dist/*`, with `--prerelease` for `a`, `b` or `rc`.
  - Verify by running the steps' shell locally with the variables set:
    - `0.2.0` against `CHANGELOG.md` gives the section of v0.2.0, starting with `### Feat`.
    - A version without a section fails.
    - `0.3.0.dev5` is refused.
    - Seven files, or a file of another version, are refused.
    - `1.0.0rc1` adds `--prerelease`, and `0.3.0` does not.
    - `yaml.safe_load` of `publish.yml` shows both jobs with `environment: pypi`, their permissions and their triggers.
- [x] 3.3 Rewrite "Releasing (Maintainers)" in CONTRIBUTING.md:
  - **Release:** `cz bump`, then push `main` and the tag. The tag's CI run builds, and the job `release` uploads to PyPI and creates the GitHub release. A failed tag build publishes nothing. Do not tag dev versions.
  - **Nightly dev builds:** when they run, which run they take, the waiting, the nights without a build, and how to install one (`pip install --pre`, or pinned `==<version>`).
  - **One-time setup:** a Trusted Publisher on each of the four PyPI projects (owner `imbus`, repository `robotframework-jsonrpcremote`, workflow `publish.yml`, environment `pypi`), and the GitHub environment `pypi` limited to `main`.
  - **Pre-releases:** after a pre-release such as `0.3.0rc0`, the dev builds are dev versions of the next pre-release of the same phase, `0.3.0rc1.dev<n>`.
  - Verify the commands and names against `ci.yml`, `publish.yml` and `[tool.commitizen]`.
- [x] 3.4 On the page Getting started (`docs/src/content/docs/getting-started.mdx`), add the dev build of `main` after the install command: `pip install --pre robotframework-jsonrpcremote robotframework-jsonrpcremote-server`, published every night. The README, the package READMEs and the roadmap stay as they are (proposal). Verify with `npm run build` in `docs/` and `uv run --all-packages pytest tests/docs/test_docs_examples.py`.

## 4. Integration checks

- [x] 4.1 Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and `uv run --all-packages pytest`; verify all pass.
- [x] 4.2 Run `uv run --all-packages robotcode run`; verify all Robot suites pass. This change adds no Robot test: it changes CI, publishing and package metadata, which Robot Framework cannot observe.
- [x] 4.3 Commit the three `pyproject.toml` with pins, the example's `pyproject.toml`, `uv.lock`, `.gitignore`, `tests/test_packaging.py`, both workflows, AGENTS.md, CONTRIBUTING.md, the page Getting started and the planning artifacts as one signed commit on `main` (`git commit -S` with explicit paths, after checking `git status` for files of other sessions).
  - Subject: `chore(build): publish nightly dev builds and releases to PyPI`.
  - Body: the missing builds since 0.2.0, the dev version from commitizen, the build job, the two jobs of `publish.yml` with Trusted Publishing, the exact pins, and the example out of the workspace. No `Refs`, no co-author.
  - Verify with `uv run cz check --rev-range HEAD~1..HEAD` and `git log --show-signature -1`.

## Workflow follow-up

- Done on 2026-12-12: Daniel set up the Trusted Publisher on the four PyPI projects, and the GitHub environment `pypi` limited to `main` was created at his go.
- Push `main` once Daniel agrees. The CI run passes, including the job `build`, and its artifact `dist` holds eight files of `0.3.0.dev<count>`.
- Start `publish` by hand (Actions → publish → Run workflow). The first dev build arrives on PyPI. In a new environment, check `pip install --pre robotframework-jsonrpcremote robotframework-jsonrpcremote-server` and `uv pip install --prerelease allow` with the same two packages: both install the dev version of all four packages. Check the next night's run too.
- Archive the change with `/openspec-archive-change`. It has no delta specs. Commit the archive as `docs(openspec): archive add-package-publishing`.
- The next release (`cz bump`, push with tag) runs the job `release` for the first time. Check the PyPI pages and the GitHub release.
