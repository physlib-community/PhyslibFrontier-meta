# Code for the reviewer servers

A reviewer server watches the Core server for changes, reviews each new patch set and votes on it. Each server is run by a trusted person, with its own Gerrit account and its own API key. Every server runs the same code with the same settings.

| File | What it is |
| --- | --- |
| [`reviewer.toml`](reviewer.toml) | Settings shared by every reviewer server: votes, sandbox limits, allowed dependency sources, the AI model. |
| [`initial-setup`](initial-setup) | Sets up a reviewer server, checks its secrets, and starts it. |
| [`server/`](server) | The reviewer program: finds changes, runs CI, asks the AI, votes. |
| [`sandbox/`](sandbox) | The image that builds and tests changes. |
| [`CI-scripts/`](CI-scripts) | Extra CI checks. Every executable file here runs after the build. |
| [`Code-Review/Prompt.md`](Code-Review/Prompt.md) | Instructions for the AI code review. |
| [`Security-Checks/Prompt.md`](Security-Checks/Prompt.md) | Instructions for the AI security review. |

## Review process

Each reviewer server repeats this process for every pending change.
The security check comes first and reads the change only as text, so none of a change's code runs until it has passed.
CI and the code review return either a go-ahead or feedback on what needs to change.
The security check returns only a verdict, with no feedback.

```mermaid
flowchart TB
  find["Find a commit<br/>pending change on the Core server"]

  subgraph securityReview["AI security check: reads the change as text, runs nothing"]
    sec["Look for security flaws<br/>and anything dangerous"]
  end

  secOK{"Safe?"}
  secBlock["Block<br/>verdict only, no feedback<br/>the change is never built"]

  update["Update the sandbox<br/>with the code in the commit"]

  subgraph ci["CI: the change's code runs here, in the sandbox"]
    build["Build the project<br/>no warnings, no sorry"]
    scripts["Run every script in ./CI-scripts<br/>on the changed files"]
  end

  ciOK{"CI passes?"}
  ciFb["Feedback<br/>what failed and needs to change"]

  subgraph codeReview["AI code review: one reviewer per handbook page"]
    pages["Check the change against each page<br/>of the contribution handbook"]
  end

  crOK{"Every page<br/>passes?"}
  crGo["Go-ahead"]
  crFb["Feedback<br/>what each failing page needs changed"]

  find --> sec --> secOK
  secOK -- no --> secBlock
  secOK -- yes --> update --> build --> scripts --> ciOK
  ciOK -- no --> ciFb
  ciOK -- yes --> pages --> crOK
  crOK -- yes --> crGo
  crOK -- no --> crFb

  classDef untrusted fill:#FAECE7,stroke:#993C1D,color:#712B13
  classDef trusted fill:#E1F5EE,stroke:#0F6E56,color:#085041
  classDef neutral fill:#F1EFE8,stroke:#5F5E5A,color:#444441
  classDef go fill:#E1F5EE,stroke:#0F6E56,color:#085041,stroke-width:2px
  classDef stop fill:#FAECE7,stroke:#993C1D,color:#712B13,stroke-width:2px
  class update,build,scripts untrusted
  class pages,sec trusted
  class find,ciOK,crOK,secOK neutral
  class crGo go
  class ciFb,crFb,secBlock stop
  style ci fill:none,stroke:#993C1D,stroke-dasharray:4 4
  style codeReview fill:none,stroke:#0F6E56,stroke-dasharray:4 4
  style securityReview fill:none,stroke:#0F6E56,stroke-dasharray:4 4
```

## What a review does

Every `poll_seconds`, the reviewer asks Gerrit for open changes on `main` that aren't work in progress. It reviews each patch set it hasn't reviewed yet, oldest first, one at a time.

0. **Task permissions.** The commit must name a task from [`Writer/tasks.toml`](../Writer/tasks.toml) (`Task: <id>`), and every file the change touches must be one that task may change. The reviewer checks this itself, before anything else, so an author can't widen a task by naming it. Otherwise it votes Verified −1 and stops.
1. **Security check.** Before anything else, the AI security check reads the commit message, the list of changed files and the diff, as text, with no tools. The diff and file list run from where the change leaves `main`, so they include any unmerged changes it's stacked on. The change's text can't open or close the sections the AI's instructions are written in. None of the change's code runs. If the check blocks the change, or can't give a verdict, the review stops there: the change is never built. The check's reasoning is kept in the reviewer's logs and never posted.
2. **Dependencies.** The change's `lean-toolchain`, `lakefile.toml` and `lake-manifest.json` must only name sources allowed in `reviewer.toml`, the toolchain must be a released Lean version (like `v4.36.0`, not a `pr-release` or nightly build), every package in `lake-manifest.json` must be pinned to a commit already merged to its repository's default branch (checked with GitHub before any download, so unreviewed branches and fork commits are refused), and `lakefile.lean` isn't allowed, since it can run code. The toolchain and packages are then downloaded in a sandbox with network access. Only those three files are present there, never the change's Lean code. A download is reused by every change with the same three files.
3. **CI**, the first time any of the change's code runs. The build runs in the sandbox with no network, and fails on any warning, including `sorry`. If it passes, every script in [`CI-scripts`](CI-scripts) runs in name order, each on only the files the change adds or modifies: the copyright header, then Physlib's style, module documentation and root import checks, a ban on `theorem`, then Physlib's Lean linter and TODO tag checks. All the scripts run even if one fails, and the end of each failing script's output is posted. Each step gets a fresh container, so nothing a step starts can outlive it.
   Then, only once CI passes, the **code review** checks the change against each page of the contribution handbook separately, with one AI reviewer per page, and fails if any page fails. The pages are Physlib's handbook with PhyslibFrontier's own pages laid over it; see [`Code-Review/README.md`](Code-Review/README.md). Each reviewer also gets the change's task. A change names its task with a `Task: <id>` line in its commit message, where `<id>` is a task in [`Writer/tasks.toml`](../Writer/tasks.toml), such as `Task: clean-up`.
4. **Votes**, in one review message:

   | Label | Pass | Fail |
   | --- | --- | --- |
   | Verified | +1, CI passed | −1, with the failing output |
   | Code-Review | +1, every handbook page passed | −1, with what each failing page needs changed, and line comments |
   | Security-Check | +1, passed | −1, no reason given, and the review stops |

   Any −1, from any reviewer server, blocks the change until a new patch set is uploaded. The vote values are set in `reviewer.toml`. If the AI declines to review, or the change is too large for it, that label gets no vote, and the message says a person needs to look.
5. **Submit.** If the votes now allow the change to merge, the reviewer submits it.

**Goals and directions.** A change for the `goal` task must name its goal with a `Goal: <id>` line, and a change for the `direction` task its direction with a `Direction: <id>` line; otherwise it gets Verified −1. The reviewer reads that goal or direction from `Goals/<id>/Goal.md` or `Directions/<id>.md` in the repository, as it is on `main` where the change starts, never from the change itself, so a change can't rewrite what it is judged against. The code review checks the change against it, with the handbook pages [`Statement.md`](Code-Review/handbook/Statement.md) for goals and [`Direction.md`](Code-Review/handbook/Direction.md) for directions. The reviewer never contacts PhyslibArena.

**Changes from PhyslibArena.** When a maintainer approves a question or a direction on PhyslibArena, the Arena opens a change adding `Goals/<id>/Goal.md` or `Directions/<id>.md`, for the task `add-goal` or `add-direction`. The reviewer accepts those tasks only from the Arena's Gerrit account (`[arena] account` in `reviewer.toml`), only when they add exactly one Markdown file that starts with a `# Title` line, and only when the commit names the approving maintainer (`Approved-by:`). It runs the security check, then votes Verified +1 and Code-Review +1 without a build or code review: the maintainer's approval is the human review.

If a review crashes, for example because the network fails, the reviewer tries again on the next pass. After `max_attempts` it gives up and says so on the change. It also stops starting AI reviews once it reaches `max_reviews_per_day`, so a flood of changes can't use up the API key.

Everything the reviewer remembers is in the `physlib-reviewer_data` Docker volume: what it has reviewed, the full CI logs of each review in `logs/`, and the security review's reasons for blocking.

## Writing CI scripts

See [`CI-scripts/README.md`](CI-scripts/README.md) for what each script checks and how to write a new one.

## Set up a reviewer server

You need a Linux host with Docker (including `docker compose`), [gVisor](https://gvisor.dev/docs/user_guide/install/) registered as the Docker runtime `runsc`, git and curl.

1. **Get the reviewer's Gerrit account.** Ask a Core administrator to run `./Core/server/setup --create-reviewer-account <name>` on the Core's server. It creates the account, adds it to `Certified Reviewers`, and prints its HTTP password once. Its password can vote and merge, so keep it private.
2. **Get an Anthropic API key** for the AI reviews. Put it in a workspace with a spend limit.
3. **Clone this repository** on the host and run the script. It asks for the account's username, its HTTP password and the API key, and checks that each one works. Then it builds the sandbox and starts the reviewer:
   ```sh
   git clone https://github.com/physlib-community/PhyslibFrontier-meta.git
   cd PhyslibFrontier-meta
   ./Reviewer/initial-setup
   ```
4. **Check the account is certified.** The script reports whether the account is in `Certified Reviewers`. Until it is, its votes are refused.

The reviewer won't start until both prompts (`Code-Review/Prompt.md` and `Security-Checks/Prompt.md`) have instructions in them. Watch it with `docker compose -p physlib-reviewer logs -f reviewer`.

Re-run the script at any time to check the setup again, or to restart the reviewer after editing `reviewer.toml` or the prompts. To change a secret, run `./Reviewer/initial-setup --replace gerrit-http-password` or `--replace anthropic-api-key`.

To try it against a local Core server (`./Core/initial-setup --local`), run `./Reviewer/initial-setup --local`. It keeps its settings and secrets separate from production. It works without gVisor, but then the sandbox is an ordinary container.

## How the secrets are kept

- **One file per secret** in `Reviewer/secrets/`. The folder can only be opened by the user who ran the script, and each file can only be read by that user. Settings that aren't secret, such as the Gerrit username, go in `Reviewer/.env`.
- **Never committed.** Both are gitignored, and the script refuses to store anything if that ever stops being true.
- **Never typed where they're kept.** The script reads each secret without showing it, so it isn't left in the shell history or on screen.
- **Never on a command line or in an environment variable.** The script hands secrets to curl on its standard input, so they don't show up in `ps`. The reviewer gets them as files in `/run/secrets`, mounted into its container only.
- **Never in the sandbox.** The sandbox gets no secrets, no network and only the change's code. The AI reviewers get the change as text and no tools, so a change that tries to talk the AI into revealing a key has nothing to reach.
- **Never read through the change's files.** The reviewer reads the change only through git, never from the unpacked files, so a change can't use a symlink to make the reviewer read a secret. It refuses to unpack a change with a link that points outside the project.

The reviewer container can start containers, which makes it as powerful as root on the host. That's why it never runs a change's code itself.
