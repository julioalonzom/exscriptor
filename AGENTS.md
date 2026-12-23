# Exscriptor agent guide

Generic tooling for digitizing scanned texts (README.md has usage). `main`
is what every job runs, and nobody reads this code but agents: a change
merges on its checks, not on anyone's reading.

- **Work-agnostic.** A work, an edition or a publisher is a parameter, never
  a name in `src/`. The spelling list and `skills/` are the corpus's shipped
  policy; the rule holds in the skills too.
- **Friction is a bug here.** Fix it in this repo with a test, through a pull
  request; a copy patched into your own project is the fork this library
  exists to avoid.
- **A change is a pull request** from a short-lived branch in your own
  worktree, one concern each, its commit message saying what changed and
  why, with auto-merge armed as you open it:
  `gh pr merge <PR> --auto --merge`. A red check is yours: its output says
  what it wants; push the fix to the same branch.
- **Taking out is a change too.** What no job has run in weeks and nothing
  imports goes, with its tests: a pull request titled `remove: …` that adds
  nothing to `src/` passes `proof`. Say in it how you know it is unused.
- **`guardrail` red is the maintainer's call.** Tell them in your
  conversation what the change does to the guardrail and why. Add
  `maintainer-approved` on their yes for that head, and only then.
- **Auto-merge is for the project's own pull requests.** One opened from
  outside goes to the maintainer unmerged and unlabelled: the checks prove
  a change works, not that it is well meant, and this code holds the agent
  token.
- **A merged change that turns out wrong** is reverted by pull request,
  with the test that would have caught it.
- `python3 scripts/review.py <PR>` is a read-only second opinion for a risk
  no test sees (a skill's wording, a judgment in a gate). Decide each
  finding yourself; its verdict blocks nothing.
