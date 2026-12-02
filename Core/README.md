# Code for the core server

The Core server is a [Gerrit](https://www.gerritcodereview.com/) server. It hosts the `PhyslibFrontier` project and its pending changes, but never runs any submitted code.

| File | What it is |
| --- | --- |
| [`gerrit.config`](gerrit.config) | Server settings: address, GitHub sign-in, ports. |
| [`project.config`](project.config) | Who may upload, vote and merge, and the votes a change needs. |
| [`initial-setup`](initial-setup) | Sets up or updates the server from the two files above. |
| [`status/`](status) | The public status page. |

## How it works

Steps A and B happen when `initial-setup` runs. Steps 1–7 happen for every change.

```mermaid
flowchart TB
  source(["Import source<br/>GitHub mirror or existing Gerrit"])
  setup["./Core/initial-setup<br/>reads gerrit.config and project.config"]
  github(["GitHub<br/>sign-in"])
  authors(["Authors<br/>anyone signed in with GitHub"])
  reviewers(["Trusted reviewer servers<br/>members of Certified Reviewers"])
  readers(["Anyone<br/>no sign-in needed"])
  mirror(["GitHub mirror<br/>read-only copy"])

  subgraph core["Core server: Gerrit behind HTTPS, runs no submitted code"]
    access["Access rules from project.config<br/>no direct pushes to main"]
    changes["Pending changes<br/>refs/changes"]
    votes["Votes<br/>Verified · Security-Check · Code-Review"]
    rules{"All three at max<br/>and none at min?"}
    main["main branch"]
  end

  source -- "A. full history, first run only" --> setup
  setup -- "A. import branches and tags" --> main
  setup -- "B. apply settings" --> access

  github -. "1. confirms who people are" .-> core
  authors -- "2. upload a change,<br/>or update or build on someone else's" --> changes
  changes -- "3. fetch the change" --> reviewers
  reviewers -- "4. vote<br/>Certified Reviewers only" --> votes
  votes --> rules
  rules -- "no: stays pending,<br/>a new upload resets the votes" --> changes
  rules -- "5. yes: the reviewer that cast<br/>the final vote submits" --> main
  main -- "6. push every merge" --> mirror
  main -- "7. read and clone" --> readers

  classDef untrusted fill:#FAECE7,stroke:#993C1D,color:#712B13
  classDef trusted fill:#E1F5EE,stroke:#0F6E56,color:#085041
  classDef neutral fill:#F1EFE8,stroke:#5F5E5A,color:#444441
  class authors,changes untrusted
  class reviewers,votes,access trusted
  class source,setup,github,readers,mirror,rules,main neutral
  style core fill:none,stroke:#0F6E56
```

Any signed-in user can upload a change, upload a new version of someone else's change, or build a new change on top of one. A new version resets the votes and is reviewed again from scratch, so unresolved comments don't block merging.

## Set up the server

You need a Linux host with Docker (including `docker compose`) and git, with ports 80, 443 and 29418 open, and DNS for the address in `gerrit.config` pointing at it.

1. **Create a GitHub OAuth app** for "Sign in with GitHub", under the physlib-community organisation or at https://github.com/settings/developers:
   - Homepage URL: `https://gerrit.physlib-arena.com/`
   - Authorization callback URL: `https://gerrit.physlib-arena.com/oauth`

   Put its client ID in `gerrit.config` (`client-id`). The ID is public; the secret is not.
2. **Clone this repository** on the host and run the script once. It creates `Core/.env` and stops:
   ```sh
   git clone https://github.com/physlib-community/PhyslibFrontier-meta.git
   cd PhyslibFrontier-meta
   ./Core/initial-setup
   ```
3. **Fill in `Core/.env`**: the OAuth app's secret, and optionally a GitHub token that lets Gerrit push to the mirror (see below). The file is gitignored.
4. **Run the script again**, choosing where the project's history comes from:
   ```sh
   ./Core/initial-setup --from github   # the GitHub mirror (the default)
   ./Core/initial-setup --from gerrit   # the existing server at gerrit.physlib-arena.com
   ```
   Both import every branch and tag. Neither copies open changes or review history. With `--from gerrit`, set `SOURCE_GERRIT_URL` in `Core/.env` if the existing server lives somewhere else, and add a username and HTTP password if it doesn't allow anonymous reading.
5. **Sign in** at the server's address with GitHub, then make yourself an administrator:
   ```sh
   ./Core/initial-setup --grant-admin <your-gerrit-username>
   ```
6. **Add the reviewer servers' accounts** to the `Certified Reviewers` group in Gerrit (Browse → Groups). It starts empty. Anyone who signs in can upload changes; there's no group for that.
7. **Point an uptime monitor at the status page** (see below), so you hear about it if the whole server goes down.

The script imports the project only on its first run. Re-run it at any time after editing `gerrit.config` or `project.config` to apply the changes.

## Try it on your own machine

```sh
./Core/initial-setup --local
```

This runs the same setup at http://localhost:8090. It uses Gerrit's development sign-in, where anyone can sign in as any account, and never pushes to GitHub. `--local --from gerrit` works too. To stop it, run `docker compose -p physlib-core-local down`. Add `-v` to also delete its data.

## Status page

`https://gerrit.physlib-arena.com/status` shows whether the server is healthy. It refreshes every minute.

| Check | Needs attention when |
| --- | --- |
| Gerrit | it doesn't answer |
| Disk | less than 10% of the disk is free |
| HTTPS certificate | it expires within 14 days (Caddy normally renews it 30 days before) |
| GitHub mirror | the mirror's `main` has differed from Gerrit's for over 15 minutes |
| Review queue | a change has waited over an hour for a reviewer server's vote |

The page also lists when each reviewer server last voted and the most recent merges. It shows nothing that isn't already public in Gerrit.

A page on the server can't tell you the server is down. For that, point a free uptime monitor (such as UptimeRobot) at `https://gerrit.physlib-arena.com/status/health`. That address returns 200 when every check passes and 503 otherwise. `/status/json` gives the same data as JSON.

In a local trial the page is at http://localhost:8091/status.

## What the setup does

- **Runs** Gerrit 3.15.0 from the official image, with [Caddy](https://caddyserver.com/) in front to provide HTTPS. Caddy gets and renews a Let's Encrypt certificate itself. Git over SSH is on port 29418.
- **Signs in with GitHub** using the [OAuth plugin](https://github.com/davido/gerrit-oauth-provider) v3.15.0. The plugin download is checked against a fixed checksum.
- **Creates the groups** that `project.config` names, and writes `project.config` to the project exactly as it is in this repository.
- **Mirrors to GitHub** (when `MIRROR_PUSH_TOKEN` is set): every change merged in Gerrit is pushed to [PhyslibFrontier_mirror](https://github.com/physlib-community/PhyslibFrontier_mirror), so GitHub becomes a read-only copy. Only branches and tags are pushed. Use a fine-grained token with "Contents: read and write" on that one repository.
- **Lets `project.config` switch off Gerrit's default rule** that unresolved comments block merging. Gerrit marks that rule as not changeable by projects, so the setup lifts that mark, for this one rule only.
- **Turns off** installing plugins through the web interface, since the Core server shouldn't take code from anyone.
- **Keeps an admin login for automation.** The built-in `admin` account gets a random HTTP password, stored only in the `physlib-core_setup-state` Docker volume. The script uses it for later runs and for `--grant-admin`.

All server data lives in Docker volumes whose names start with `physlib-core_` (see `docker volume ls`). Back up at least `physlib-core_git`: Gerrit stores the code, every change, vote and comment, the accounts and the groups as git repositories there.
