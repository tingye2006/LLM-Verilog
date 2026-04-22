# Public Repo Release Design

## Goal

Prepare this repository for publication as a public GitHub repository.

The published repository should be safe to share, easy to understand, and reasonably clean for outside readers. The goal is not a full marketing polish pass. The goal is a controlled release that removes sensitive material, excludes local/runtime noise, and leaves enough documentation for another person to understand what the project does and how to run it.

## Scope

This pass covers:

- removing or neutralizing sensitive local configuration from tracked files
- defining stronger ignore rules for local caches, generated outputs, and temporary artifacts
- improving the repository README so the public repo has a clear project description and basic usage guidance
- checking the working tree after cleanup so we know what should remain tracked before publishing

This pass does not cover:

- creating the GitHub repository itself
- rewriting project architecture
- large feature work or bug fixing unrelated to public release
- adding optional showcase materials unless they are needed to explain the project clearly

## Current State

Based on the repository inspection:

- the project is already a Git repository
- no Git remote is configured yet
- the working tree includes both source changes and many generated/runtime files
- `config.yaml` currently contains a real API key and must not remain suitable for public publication
- `.gitignore` is currently too narrow and does not protect the repository from common Python/runtime artifacts

## Approach Options

### Option 1: Minimal safety pass

Only remove the exposed secret and add a basic `.gitignore`.

Pros:

- fastest path to publish

Cons:

- repo may still look noisy or confusing to outside readers
- README quality may remain uneven

### Option 2: Standard public-release cleanup

Remove sensitive values, strengthen ignore rules, and improve README for public readers.

Pros:

- balances speed, safety, and presentation
- produces a repo that is safe and understandable

Cons:

- slightly more editing than a minimal pass

### Option 3: Showcase packaging

Do the standard cleanup plus extra repository presentation work such as screenshots, roadmap, contribution guidance, and license review.

Pros:

- strongest presentation value

Cons:

- expands scope beyond the immediate need

## Recommended Approach

Use Option 2: standard public-release cleanup.

This is the best fit for the current request because the repository already has meaningful code and documentation, but it still contains sensitive and generated content that should be addressed before publication. A standard cleanup is enough to make the repo public without turning this task into a separate branding project.

## Design

### 1. Sensitive data handling

- remove the real API key from `config.yaml`
- leave `config.example.yaml` as the public-facing example config
- prefer environment-variable guidance in documentation instead of committed secrets
- explicitly call out that the current exposed key should be revoked and replaced outside the repository

Decision:

`config.yaml` will be treated as local-only configuration and should not be a public example file.

### 2. Ignore strategy

Expand `.gitignore` so the repository ignores at least:

- Python caches and bytecode such as `__pycache__/` and `*.py[cod]`
- test caches such as `.pytest_cache/`
- local run outputs such as `outputs/`, `outputs-test_verilog/`, and similar generated folders
- temporary local working folders such as `tmp_*`
- environment or machine-local config files where appropriate

Decision:

Ignore rules should target generated noise without hiding intentional source files, tests, docs, or checked-in examples that are useful to readers.

### 3. README cleanup

Update `README.md` so a public reader can quickly understand:

- what problem the project solves
- the current architecture at a high level
- how to install and run it
- how configuration works without committing secrets
- where outputs go and which files are generated locally

Decision:

README should optimize for clarity and public consumption, not internal-only notes.

### 4. Release verification

After edits:

- inspect `git status` to confirm generated files are no longer candidates for commit
- verify that tracked source/doc/config files still reflect the intended public repository state
- report any remaining manual steps, especially GitHub remote creation and first push

Decision:

Verification will be repository-state based. If lightweight local checks are practical, they can be included, but the key release gate is whether the repo contents are safe and clean to publish.

## Risks And Mitigations

### Risk: secret already exposed in git history

Mitigation:

- revoke and replace the exposed key immediately
- note that removing it from the working tree does not erase past exposure if it was previously committed elsewhere

### Risk: over-ignoring useful project artifacts

Mitigation:

- keep ignore changes focused on caches, generated outputs, and local-only files
- review `git status` after changes to confirm intended source files still appear

### Risk: README cleanup accidentally changes technical meaning

Mitigation:

- preserve the current project positioning and terminology
- focus edits on clarity, structure, and public-safe setup guidance

## Testing And Validation

Validation for this task will include:

- confirming no real secret remains in public-facing tracked config content
- confirming ignore rules suppress generated/runtime noise
- confirming the README presents a coherent public setup story
- confirming the repository state is ready for the user to create a public GitHub remote and push

## Expected Deliverables

- updated `.gitignore`
- sanitized local/public config handling
- improved `README.md`
- a concise summary of any remaining manual publication steps
