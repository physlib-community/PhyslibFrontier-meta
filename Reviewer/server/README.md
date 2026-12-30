# Running a reviewer server

This folder runs a reviewer server: the reviewer program in [`../app`](../app) and its sandbox, with automatic updates from this repository's `main` branch. How a review works is described in [`Reviewer/README.md`](../README.md).

| File | What it is | Edit it to |
| --- | --- | --- |
| [`setup`](setup) | Sets up the reviewer, checks its account, starts it, and installs the update timer. | change how a reviewer is installed |
| [`caddy/Caddyfile`](caddy/Caddyfile) | The web server that shares `main`'s build with writers, if turned on. | change what it serves |
| [`update`](update), [`lib/common.sh`](lib/common.sh) | Applies new commits; run by the timer. Identical copies live in [`Core/server`](../../Core/server) and [`Arena/server`](../../Arena/server); a GitHub check fails if they differ. | change every copy together |

## Set it up

You need a Linux host with Docker (including `docker compose`), [gVisor](https://gvisor.dev/docs/user_guide/install/) registered as the Docker runtime `runsc`, git and curl.

**gVisor on KVM.** On a physical machine with `/dev/kvm` (not itself a virtual machine), `setup` also registers gVisor's [KVM platform](https://gvisor.dev/docs/architecture_guide/platforms/) as a second runtime, `runsc-kvm` (it runs `sudo runsc install --runtime=runsc-kvm -- --platform=kvm` and reloads Docker, which leaves running containers alone), and the sandbox uses it from then on. It is the same sandbox, with system calls and memory faults handled by the processor's virtualization hardware instead of in software. Lean's loading of Mathlib is full of both: on the reviewer server, `lake build` with nothing to rebuild went from 96 s to 47 s, and loading the whole library from 118 s to 26 s. Without KVM the sandbox uses `runsc`, gVisor's default platform. The reviewer's log says which at startup (`Sandbox: gVisor on KVM (runsc-kvm).`). The update timer never registers it, since that needs sudo: on a server set up before this, run `./Reviewer/server/setup` once by hand.

1. **Get the reviewer's Gerrit account.** Ask a Core administrator to run `./Core/server/setup --create-reviewer-account <name>` on the Core's server. It creates the account, adds it to `Certified Reviewers`, and prints its HTTP password once. Its password can vote and merge, so keep it private.
2. **Clone this repository** on the host and run the script. It asks for the account's username and its HTTP password, and checks they work. Then it builds the sandbox and starts the reviewer:
   ```sh
   git clone https://github.com/physlib-community/PhyslibFrontier-meta.git
   cd PhyslibFrontier-meta
   ./Reviewer/server/setup
   ```
3. **Check the account is certified.** The script reports whether the account is in `Certified Reviewers`. Until it is, its votes are refused.
4. **List the server for reviewer keys.** The reviewer has no API key of its own: it reviews only with the keys people add on PhyslibArena. When it first starts, its log (`docker compose -p physlib-reviewer logs reviewer`) prints an entry for [`../reviewer-keys/servers.json`](../reviewer-keys/servers.json). Add it there by pull request; once it's merged, the Arena encrypts keys for this server too, and the reviewer starts using them.

The script finishes by installing the `physlib-reviewer-update` timer, and asks for your password (sudo) to do that.

The reviewer won't start until both prompts (`prompts/code-review.md` and `prompts/security-check.md`) have instructions in them. Watch it with `docker compose -p physlib-reviewer logs -f reviewer`.

Re-run the script at any time to check the setup again, or to restart the reviewer after editing `reviewer.toml` or the prompts. To change the Gerrit password, run `./Reviewer/server/setup --replace gerrit-http-password`.

To try it against a local Core server (`./Core/initial-setup --local`), run `./Reviewer/server/setup --local`. It keeps its settings and secrets separate from production, and doesn't install the update timer. It works without gVisor, but then the sandbox is an ordinary container.

## Sharing main's build with writers

The reviewer already keeps the build output of `main`. It can share it over HTTPS, so writers compile only what differs from it instead of the whole library. This is off until you turn it on:

1. Point a DNS name, such as `builds.example.org`, at this server.
2. Open ports 80 and 443 in its firewall. Port 80 is only for getting the certificate and redirecting to HTTPS.
3. Add `BUILDS_HOST=builds.example.org` to `Reviewer/server/.env` and run `./Reviewer/server/setup`.
4. Check that `https://builds.example.org/main-build.json` answers. The reviewer packs the build when its build queue is next empty.
5. Set `url` under `[main_build]` in [`Writer/writer.toml`](../../Writer/writer.toml) by pull request.

After each build of `main`, the reviewer packs the output and describes it in `main-build.json`: the commit, the dependency versions, the size and a SHA-256. It keeps the newest two. Only merged code is ever in it, never a change's build.

The web server is a separate container (`builds` in [`../compose.yaml`](../compose.yaml)). It sees only the packed builds, read-only: not the Docker socket, the secrets, the reviewer's data or its network. If it can't start, reviewing carries on.

To turn it off, remove `BUILDS_HOST`, run `setup` again and close the ports. Writers go back to building for themselves.

## Automatic updates

Every 5 minutes, `update` looks for new commits on `main` (`UPDATE_BRANCH` in `.env`), the same way the Core and the Arena do:

1. **Fast-forward only.** If `main` was rewritten (force-pushed) or someone edited files on the server, it stops and changes nothing. Fix the cause, then run `./Reviewer/server/update` or wait for the next run.
2. **Restarts only when needed.** It rebuilds and restarts the reviewer only when the new commit changed something the reviewer uses: anything in `Reviewer/` (its code, settings, prompts, handbook pages and CI scripts) or `Writer/tasks.toml`. Other commits don't interrupt a review in progress.
3. **Picks up where it stopped.** A restart can interrupt a review. That patch set isn't marked as reviewed, so the new version reviews it again from the start, after stopping any sandbox step the old version left running.
4. **Keeps what it knows.** What it has reviewed, its logs and its downloads live in Docker volumes named `physlib-reviewer_*`, which nothing here removes.

Things to know:

- **Updates run with full control of this server**, including its private encryption key for reviewer keys. Anyone who can merge to `main` on GitHub can change what runs here. Protect `main`: require pull requests and reviews, and block force pushes.
- **Updates never ask for anything.** If a commit needs a new setting or secret, the update fails, says why in the logs, and the old version keeps running until you run `./Reviewer/server/setup` by hand.
- **Logs:** `journalctl -u physlib-reviewer-update`.
- **Pause updates:** `sudo systemctl stop physlib-reviewer-update.timer`. Use `start` to resume.

## How the secrets are kept

- **One file per secret** in `Reviewer/server/.secrets/`. The folder can only be opened by the user who ran the script, and each file can only be read by that user. Settings that aren't secret, such as the Gerrit username, go in `Reviewer/server/.env`.
- **Never committed.** Both are gitignored, and the script refuses to store anything if that ever stops being true.
- **Never typed where they're kept.** The script reads each secret without showing it, so it isn't left in the shell history or on screen.
- **Never on a command line or in an environment variable.** The script hands secrets to curl on its standard input, so they don't show up in `ps`. The reviewer gets them as files in `/run/secrets`, mounted into its container only.
- **Never in the sandbox.** The sandbox gets no secrets, no network and only the change's code. The AI reviewers get the change as text and no tools, so a change that tries to talk the AI into revealing a key has nothing to reach.
- **Never read through the change's files.** The reviewer reads the change only through git, never from the unpacked files, so a change can't use a symlink to make the reviewer read a secret. It refuses to unpack a change with a link that points outside the project.

The reviewer container can start containers, which makes it as powerful as root on the host. That's why it never runs a change's code itself.
