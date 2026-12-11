# The writer

The writer runs an AI agent on your own computer to make one change to PhyslibFrontier, for one of the tasks in [`tasks.toml`](tasks.toml). It checks the change the same way the reviewer servers will, then uploads it to the Core server for review with your own account. It uses your own Anthropic API key.

```sh
./Writer/setup              # once
./Writer/write list         # the tasks
./Writer/write clean-up     # make a change, check it, and upload it after you agree
```

| File | What it is |
| --- | --- |
| [`tasks.toml`](tasks.toml) | The tasks, and the files each may change. |
| [`writer.toml`](writer.toml) | Settings: the Core server, the model, sandbox limits. |
| [`setup`](setup) | Asks for your account and secrets, checks them, and builds the sandbox. |
| [`write`](write) | Runs the writer. |
| [`writer/`](writer) | The writer's code. |

## What a run does

1. **Fetches the latest code** from the Core server into `Writer/.data/workspace`, replacing whatever the last run left there.
2. **Downloads the toolchain and dependencies**, and builds Physlib, once for each version. This step has network access, so it only ever sees `lean-toolchain`, `lakefile.toml` and `lake-manifest.json`, and only when they name sources the reviewers allow.
3. **Runs the agent.** It gets the task, the contribution handbook pages the code review will check it against, the project's general directions from `Directions/`, and, for a goal, the goal from `Goals/<id>/Goal.md`. It reads and edits files, runs commands such as `lake build`, and runs the reviewers' CI with its `check` tool until everything passes. Then it submits a title and description.
4. **Keeps only the files the task may change.** Anything else the agent changed is left out, and the writer tells you.
5. **Runs the reviewers' CI one last time**: the build, with no warnings allowed, and every script in [`Reviewer/CI-scripts`](../Reviewer/CI-scripts). If anything fails, nothing is uploaded.
6. **Shows you the commit and asks before uploading.** The commit message ends with `Task: <id>` (and `Goal: <id>` for a goal), which the reviewers use to find the task, and a `Change-Id` for Gerrit. It's uploaded to `refs/for/main`, and the writer prints the link to the change.

Options: `--note "..."` gives the agent extra directions, `--no-upload` stops before uploading, and `--yes` uploads without asking.

To work on a goal or apply a direction, name one by its ID, or leave it out to have one chosen at random:

```sh
./Writer/write goals                     # list the goals; open ones first
./Writer/write goal                      # an open goal, chosen at random
./Writer/write goal --goal energy-levels-of-the-quantum-harmonic-oscillator

./Writer/write directions                # list the directions
./Writer/write direction                 # a direction, chosen at random
./Writer/write direction --direction prefer-si-units
```

A goal is open until it has `Evidence/Solution.lean`. The commit names what was worked on (`Goal: <id>` or `Direction: <id>`), and the reviewers check the change against it.

Goals and directions come only from the repository on the Core server: `Goals/<id>/Goal.md` and `Directions/*.md`, added there when a maintainer approves them on PhyslibArena. The writer never contacts the Arena. For a goal, the agent may only change the library and the goal's evidence: `Goals/<id>/Evidence/Basic.md`, `Challenge.lean` and `Solution.lean`. It can never change the goal's `Goal.md`.

## How your computer is protected

The agent writes Lean code, and building Lean code runs it, so everything the agent runs is sandboxed:

- **Commands run in a container**, using the same image as the reviewers' sandbox: no network, a read-only system, all privileges dropped, and limits on CPU, memory and processes. Only the project folder is mounted. Your files, your secrets and the rest of your computer aren't there.
- **gVisor** is used when Docker has it (Linux). On macOS and Windows, Docker runs every container inside a virtual machine, which is a wall of its own.
- **The agent's loop runs outside the sandbox** and holds your API key; nothing in the sandbox can read it. The tools that read and edit files run outside too, but only inside the project folder: they refuse any path that leads out of it, including through a symlink, and edits to files the task may not change.
- **git never trusts the project folder.** Code in the sandbox can write to the project folder, so git's own folder is kept outside it (`Writer/.data/git`), hooks are turned off, and any `.git` planted in the project folder is deleted at the next run.
- **Your Gerrit password** reaches git through a helper script that reads the file, never on a command line. Nothing is uploaded until you agree.

Your settings are in `Writer/.env`, and your secrets in `Writer/secrets/`, readable only by you. Both are gitignored.

## Setting up

You need Docker (Docker Desktop on macOS and Windows), git, curl and Python 3.11 or later. On Windows, run the writer inside WSL.

1. **Sign in** to the Core server with GitHub, and generate an HTTP password under Settings → HTTP Credentials.
2. **Get an Anthropic API key.** The agent's usage is billed to it, so set a spend limit.
3. **Run `./Writer/setup`.** It asks for your Gerrit username, the name and email for your commits, the HTTP password and the API key, and checks that they work. Use an email registered on your Gerrit account, or Gerrit will refuse the upload. Then it installs the writer's Python packages in `Writer/.venv` and builds the sandbox.

Run it again at any time to check your setup. To change a secret, run `./Writer/setup --replace anthropic-api-key` or `--replace gerrit-http-password`.
