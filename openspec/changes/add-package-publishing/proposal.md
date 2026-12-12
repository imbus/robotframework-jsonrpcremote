# Proposal

## Why

PyPI has only 0.2.0 of the four packages, uploaded by hand on 2026-06-01. Since then, `main` has gained some 190 commits, among them stdio, pipes, connect retry, the detection of lost connections and remote object references. Anyone who wants to try them must build the packages from a checkout. The documentation site describes `main` and says in a banner that it may differ from the latest release. Nothing in the repository builds or publishes a package: `ci.yml` only lints and tests, and a release is a manual upload after `cz bump`.

RobotCode and PlatynUI solve this with a nightly dev build of `main` on PyPI and a release workflow on version tags. This change does the same here, simplified for four pure-Python packages that share one version.

## What Changes

- **Build in CI:** a new job in `ci.yml` builds the wheels and sdists of the four packages on every run. On a commit after a version tag it first writes the dev version that commitizen derives, such as `0.3.0.dev195`. After a pre-release such as `0.3.0rc0`, that is a dev version of the next pre-release, `0.3.0rc1.dev1`, so that it sorts after the pre-release. On a tagged commit the packages keep the committed version. The job uploads the eight files as one artifact. CI also runs for version tags (`v*`) from now on.
- **Nightly dev builds:** a new workflow `publish.yml` takes the newest CI run for a push to `main` every night at 02:23 Europe/Berlin, or when started by hand. It waits for that run if it is still going, and uploads its packages to PyPI if it succeeded and built a dev version.
- **Releases:** when the CI run of a version tag succeeds, `publish.yml` uploads that run's packages to PyPI. It then creates the GitHub release with the eight files and the version's section of `CHANGELOG.md` as notes. The release itself stays `cz bump` plus a push of the commit and the tag.
- **Trusted Publishing:** uploads use PyPI's Trusted Publishing through the GitHub environment `pypi`. The repository stores no PyPI credential.
- **Exact pins between the packages:** the client and the server require exactly their own version of `jsonrpcpeer` and `robotframework-jsonrpcremote-protocol`, the protocol package requires exactly its own version of `jsonrpcpeer`, and so does the client's extra `server` with the server. `cz bump` updates the pins together with the versions. Without them, installing a dev build of the client would bring the released 0.2.0 of the peer and the protocol.
- **Not published:** the example `simple-robot-jsonrpcserver` and the example in Node.js. `simple-robot-jsonrpcserver` leaves the uv workspace: the dev group installs it as an editable path dependency, and it takes the peer and the protocol from the repository's workspace with `workspace = "../.."`. `uv build --all-packages` then builds the four packages and nothing else.
- No product code and no behavior change, so the change has no spec delta (`skip_specs: true`).

Decisions confirmed on 2026-12-12:

- Dev builds are nightly, as in RobotCode and PlatynUI: only the newest run on `main`, only when it succeeded, and at most one dev version per night. An upload after each green push would be simpler but was not chosen.
- A version tag also creates a GitHub release with the packages and the changelog section.
- `simple-robot-jsonrpcserver` is not published, and it leaves the uv workspace, so that `uv build --all-packages` builds only the four packages. uv then treats it as a project of its own when it is run in the example's folder.

Assumptions recorded for review:

- The sdists are published along with the wheels, as for 0.2.0.
- The page Getting started keeps the install command of the release and adds the one for the dev build, `pip install --pre robotframework-jsonrpcremote robotframework-jsonrpcremote-server`. The README and the package READMEs keep the release command only.
- A night without a dev build ends green: a red `main` already shows in CI.
- The release job refuses a tag of a dev version. Dev versions come only from the nightly upload.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

_None._ The change sets `skip_specs: true`.

## Impact

- **CI:** `.github/workflows/ci.yml` gets the trigger for `v*` tags and the job `build`. The new workflow `.github/workflows/publish.yml` has the jobs `dev` and `release`.
- **Build:**
  - `pyproject.toml`, `packages/protocol/pyproject.toml` and `packages/server/pyproject.toml` get the exact pins, and `[tool.commitizen] version_files` gets their lines.
  - `pyproject.toml` limits the workspace to `packages/*`, drops the `exclude` of the example in Node.js, and gives `simple-robot-jsonrpcserver` a path source. `examples/simple-robot-jsonrpcserver/pyproject.toml` gets its sources from `workspace = "../.."`.
  - `uv.lock` loses only the example from its list of workspace members. The pins change nothing in it, because it records workspace members without version specifiers (both checked on 2026-12-12).
  - `.gitignore` gets the example's own `uv.lock`.
- **Tests:** `tests/test_packaging.py` checks that the four packages share one version and that every dependency on one of them is pinned to it.
- **Docs:** CONTRIBUTING.md (building, releasing, dev builds, one-time setup), AGENTS.md (the build command) and the page Getting started. The roadmap does not change: publishing is no feature of the library.
- **Maintainer setup outside the repository:** a Trusted Publisher on each of the four PyPI projects, for the workflow `publish.yml` and the environment `pypi`. And the GitHub environment `pypi`, limited to `main`. Both were set up on 2026-12-12, before the implementation.
- **Verification:** the workflows can only run on GitHub. Locally, the version step and the build run in a clone, the eight files install together into a new environment, and the search for the newest run runs against the real repository. After the push, the first dev build is started by hand. The release path runs first with the next version tag.
- **Order:** independent of the other changes. The next release can then go through the new workflow.
