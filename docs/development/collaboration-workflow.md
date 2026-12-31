# Collaboration workflow

How the backend developer (Developer 1) and the frontend developer (Developer 2) work in parallel without
overwriting each other's work. Ownership rules are in [file-ownership.md](file-ownership.md). The API both sides
build against is in [api-contract.md](api-contract.md).

Commands are for PowerShell on Windows. They work the same in Git Bash.

---

## 1. Branches

| Branch | Purpose | Who |
|---|---|---|
| `main` | Stable, integrated application. Only changed through reviewed pull requests. | nobody pushes directly |
| `feature/backend-<topic>` | Backend features, e.g. `feature/backend-cors`, `feature/backend-config-endpoint` | Developer 1 |
| `feature/phase-5-frontend` | Frontend development (Phase 5). Short-lived sub-branches such as `feature/phase-5-frontend-login` are fine. | Developer 2 |
| `fix/<topic>` | Bug fixes | the owner of the affected files |
| `docs/<topic>` | Documentation-only changes | either; shared docs need the other's review |

## 2. Rules

1. Never work directly on `main`.
2. Each developer works on their own branch.
3. Start every branch from the latest `origin/main`.
4. Commit only files you own (see [file-ownership.md](file-ownership.md)). Shared files follow §6.
5. Open pull requests against `main`.
6. The other developer reviews before merging. A PR that touches the API contract, the WebSocket protocol or a
   shared file needs the other developer's approval.
7. Do not force push (`git push --force`, `--force-with-lease`).
8. Do not rewrite pushed history: no `rebase` of pushed commits, no `commit --amend` after pushing, no
   `filter-branch` or `filter-repo`. Use `git merge origin/main` to update a branch.
9. Do not merge the other developer's PR unless they ask you to.

---

## 3. One-time setup

```powershell
git clone https://github.com/oevwspc/FaceAttend.git
cd FaceAttend
git config user.name "Your Name"
git config user.email "your-github-noreply-address"
```

If your local `main` has no upstream (for example `git pull` says "There is no tracking information"):

```powershell
git branch --set-upstream-to=origin/main main
```

**Backend developer:** follow README → *Hızlı başlangıç* (Docker Desktop, `.env`, `python -m app.database.migrate`).

**Frontend developer:** you still need the backend running locally to develop against. Follow the same README
quick start, then (once `frontend/` exists):

```powershell
cd frontend
npm ci
Copy-Item .env.example .env.local
npm run dev
```

`frontend/.env.local` is git-ignored by the root `.gitignore` rule `.env.*`.

---

## 4. Daily workflow

### Starting new work (both developers)

Branch from `origin/main`, not from a local `main` that might be out of date:

```powershell
git fetch origin
git switch -c feature/backend-cors origin/main          # Developer 1
git switch -c feature/phase-5-frontend origin/main      # Developer 2 (first time only)
```

If `feature/phase-5-frontend` already exists on GitHub:

```powershell
git fetch origin
git switch feature/phase-5-frontend
git pull
```

### Before committing: check you only touched your files

```powershell
git status
git diff --stat
```

Backend developer: nothing under `frontend/` should appear. Frontend developer: everything should be under
`frontend/`. If a shared file appears, stop and follow §6.

Stage files by path. Avoid `git add -A` and `git add .` at the repository root:

```powershell
git add app/api/routes/students.py tests/test_students.py     # Developer 1
git add frontend/                                            # Developer 2
git commit -m "feat: short description"
git push -u origin HEAD
```

### Keeping a long-running branch up to date

Merge `main` into your branch. Do not rebase, because rebasing a pushed branch requires a force push.

```powershell
git fetch origin
git merge origin/main
# fix any conflicts, run the tests, then:
git push
```

Do this at least whenever the other developer's PR is merged.

### Opening a pull request

```powershell
gh pr create --base main --title "feat(backend): add CORS settings" --body "What, why, contract impact, how tested"
```

`gh` may not be on PATH on Windows. Use `& "C:\Program Files\GitHub CLI\gh.exe"` instead, or open the PR on
github.com.

Every PR description states:
- **Scope:** backend, frontend, or shared.
- **Contract impact:** none / additive / breaking. Link the `api-contract.md` or `websocket-protocol.md` change.
- **Shared files touched:** list them and say why.
- **How it was tested.**

### Reviewing the other developer's PR

```powershell
gh pr checkout <number>
```

Backend checks (run from the repository root):

```powershell
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe -m ruff check --select F,E9,B,S --ignore S101 app scripts tests
```

Frontend checks (exact scripts are defined in `frontend/package.json` once it exists):

```powershell
cd frontend
npm ci
npm run lint
npm run test
npm run build
```

Approve or comment on GitHub, then switch back to your own branch:

```powershell
git switch -
```

The **author** merges after approval, unless they ask the reviewer to.

---

## 5. Changing the API contract

The frontend codes against `api-contract.md` and `websocket-protocol.md`. To keep both sides in sync:

1. **Frontend needs something new:** open an issue titled `API: <need>` that describes the screen and the data
   it needs. Do not work around it with frontend-side business logic. Until it exists, build the screen against
   a clearly marked mock in `frontend/`.
2. **Backend proposes the shape:** reply in the issue with method, path, roles, request and response. If it is
   non-trivial, open a `docs/` PR that changes `api-contract.md` only, and get it approved first.
3. **Backend implements it** in a `feature/backend-*` PR with tests. The same PR updates `api-contract.md`.
4. **Frontend switches** from the mock to the real endpoint after that PR is merged into `main`.

Breaking changes (removed or renamed fields, changed types or enum values, changed status codes or roles) need
the frontend developer's approval before merge. Prefer additive changes.

---

## 6. Changing a shared file

Shared files are listed in [file-ownership.md §3](file-ownership.md#3-shared-files--coordinate-before-changing).

1. **Check:** ask the other developer whether they are editing it. Look at open PRs:
   `gh pr list --state open` and `gh pr diff <number> --name-only`.
2. **Agree** on the change in an issue or chat.
3. **Keep it minimal:** only the lines you need. No reformatting, reordering or unrelated cleanup.
4. **Explain** the impact in the PR description and request the other developer's review.
5. **Prefer a small separate PR** (`docs/*` or `fix/*`) for shared-file changes, so they don't hold up a large
   feature PR.

---

## 7. Resolving conflicts

- **Conflict in a file you own:** resolve it yourself.
- **Conflict in a file the other developer owns:** you should not have changed it. Keep their version
  (`git checkout --theirs <file>` while merging `origin/main`, then `git add <file>`) and raise your need as
  an issue.
- **Conflict in a shared file:** resolve it together. Keep both intents and ask the other developer to review the
  merge commit.

Never resolve a conflict by deleting the other developer's work.

---

## 8. Recommended parallel plan for Phase 5

1. **Merge this collaboration setup into `main`.** Both developers start from it.
2. **Frontend developer** creates `feature/phase-5-frontend` and scaffolds `frontend/` (Vite + React + TS +
   Tailwind + Router). First screens use endpoints that already exist: login, `/auth/me`, dashboard, and the
   student, teacher, course and classroom lists. In development, use the Vite proxy (see
   [api-contract.md § Calling the API from the browser](api-contract.md#calling-the-api-from-the-browser)).
3. **Shared-file PR (small, early):** `.gitignore` image exceptions for `frontend/`, `frontend` in
   `.dockerignore`, and a README section on how to run the frontend. Both developers review it.
4. **Backend developer** works on the items in
   [api-contract.md § Missing capabilities](api-contract.md#missing-capabilities), in the order the frontend
   needs them. Each item is its own `feature/backend-*` PR with tests and a contract update.
5. **Live camera and review screens** use the existing WebSocket and candidate endpoints. Any protocol change goes
   through §5.
6. **Integration (Phase 6)** starts when both sides are merged into `main`. Add a `frontend` service to
   `compose.yaml` only then, as a shared-file change.

Because each developer edits only their own tree, the two branches merge into `main` without conflicts. The
exceptions are the shared files, which are kept small and reviewed by both.
