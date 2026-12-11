# PhyslibArena

PhyslibArena is where people suggest what PhyslibFrontier should work on. It does three things:

1. **Submit.** Anyone signed in with GitHub can submit a **question** (a physics result to establish) or a **direction** (general guidance for all the work).
2. **Holding area.** Submissions wait there until a maintainer approves or rejects them.
3. **Add to the repository.** Approving opens a change on the Core server, from the Arena's own Gerrit account:
   - a question becomes `Goals/<id>/Goal.md`,
   - a direction becomes `Directions/<id>.md`.

   The reviewer servers check the change and merge it, and the Arena then lists it.

The writer and reviewer agents never talk to the Arena. They read `Goals/` and `Directions/` from the repository, so what the Arena shows is exactly what they work from. Writers add their evidence for a goal in `Goals/<id>/Evidence/`, which the Arena shows on the goal's page:

| File | Holds |
| --- | --- |
| `Basic.md` | The evidence for a physicist, and the work's status |
| `Challenge.lean` | The question stated in Lean |
| `Solution.lean` | Its proof |

| Folder | What it is | Edit it to |
| --- | --- | --- |
| [`public/`](public) | The website: one page, styles and script. See the [design guide](DESIGN.md). | change how the Arena looks |
| [`backend/`](backend) | The web server, the holding area, sign-in, and the link to the Core. See [`backend/README.md`](backend/README.md). | change what the Arena does |
| [`server/`](server) | Runs the Arena on a server and keeps it updated. See [`server/README.md`](server/README.md). | change how it is installed |

## Run it on your own machine

With Python 3.10 or later, from the `Arena/` folder:

```sh
python3 backend/server.py --dev-login <your-github-login> --maintainers <your-github-login> \
  --core-url http://localhost:8090/
```

Open http://127.0.0.1:8876/.
- **`--dev-login`** signs you in as that GitHub user without GitHub. It only works on your own machine.
- **`--core-url`** points at a local Core trial (`./Core/initial-setup --local`). Approving also needs the Arena's Gerrit account: add `--gerrit-user physlib-arena --gerrit-password-file <file>`, using the password printed by `./Core/initial-setup --local --create-account physlib-arena`.

Local data goes in `backend/.local/`, which git ignores.

## Attribution

The header, footer and theme are adapted from the Physlib website. See [`vendor-navbar/UPSTREAM.md`](vendor-navbar/UPSTREAM.md) and the [Physlib website license](LICENSE.physlib-website). Fonts: [Geist, under the OFL](public/fonts/OFL.txt).
