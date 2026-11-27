# Workflow

Owner: the repository owner; a second maintainer works through pull requests. Code, comments, docs and commits are in English.

## Before a task

1. `roadmap.md` — what to do. Unless the owner names another item, take the top unblocked one in "Now".
   Don't start items that rely on decisions with status `proposed`.
2. `decisions.md` — if the task contradicts an accepted decision, stop and ask the owner.
3. `changelog.md` — what is already done.
4. `README.md` — architecture and event flow.

## Permissions

**Without asking** (within the task):
- change code and tests; add tests and fixtures;
- maintain `roadmap.md`, `changelog.md`, `decisions.md` following the rules in their headers, and `TODO.md`
  (its header says how);
- propose decisions in `decisions.md` with status `proposed`.

**Only after the owner confirms:**
- changes to the shortcut API contract;
- a new schema migration;
- auth and security changes;
- a new dependency in `requirements.txt`;
- deleting or mass-changing data;
- changing a decision's status to `accepted` / `rejected`;
- tasks outside the roadmap.

**Never:**
- commit secrets;
- weaken or delete a test to make it pass;
- edit an applied migration, or released history in `decisions.md` / `changelog.md`;
- `git push`, deploy, touch the real server or bot tokens without a direct request.

## How to work

1. Mark the roadmap item `doing`. Write acceptance criteria into the item if it has none.
2. Unclear, or a fork with different consequences → one short question to the owner before writing code.
3. Minimal change for the task: no drive-by refactoring. A problem nearby → a new item in "Later".
4. Test first: reproduce the bug or pin the new behavior, then write the code.
5. Run the tests (`commands.md`). Don't leave them red; if you can't fix it, say so.
6. In the same change: update `changelog.md` (`[Unreleased]`); a non-obvious choice → `decisions.md`;
   the roadmap item → `done` and a line in "Done"; its line in `TODO.md` is removed. A new roadmap item gets a
   line in `TODO.md` under its kind; an **idea** there becomes work only after it gets a roadmap item.

## Definition of done

- [ ] the roadmap item's acceptance criteria are met;
- [ ] tests pass and new scenarios are covered; e2e was run, or the report says why not;
- [ ] invariants hold (`invariants.md`, especially 1–3);
- [ ] `changelog.md` updated; decisions recorded; the roadmap shows the status;
- [ ] no secrets, real personal data or debug leftovers in the diff.

## Report to the owner

Short and dense: what was done (roadmap item); which tests ran and the result; what was not verified;
open questions and proposed decisions. Don't retell the diff line by line.
