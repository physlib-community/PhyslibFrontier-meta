"""Configure the Core server's Gerrit. Run by ../initial-setup.

    configure.py setup               bootstrap or update the server
    configure.py install-plugins     only install the pinned OAuth plugin (before a Gerrit upgrade)
    configure.py grant-admin NAME    add a signed-in user to Administrators
    configure.py create-account NAME           a service account (e.g. the Arena's), with an HTTP password
    configure.py create-reviewer-account NAME  the same, in Certified Reviewers (a reviewer server's)

`setup` exits with code 3 instead of 0 when it changed files Gerrit only
reads at startup, so the caller knows to restart Gerrit.

`setup` is safe to re-run. It:

1. Gets an admin login. On a fresh site (still in Gerrit's development
   sign-in mode) it gives the built-in `admin` account an HTTP password
   and keeps it in the setup-state volume, so later runs can use the
   REST API after GitHub sign-in is switched on.
2. Creates any group that Core/project.config names.
3. On first run, creates the project and imports all branches and tags
   from the chosen source: the GitHub mirror, or the existing Gerrit
   server. Open changes and review history are not copied.
4. Writes Core/project.config, plus the `groups` file Gerrit needs to
   resolve group names, to the project's refs/meta/config.
5. In production: merges Core/gerrit.config into the site config, puts
   the OAuth client secret in secure.config, installs the pinned GitHub
   OAuth plugin, and, when a token is given, sets up replication of
   every merge back to the GitHub mirror.
"""

from __future__ import annotations

import base64
import hashlib
import http.cookiejar
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

GERRIT = os.environ.get("GERRIT_URL", "http://gerrit:8080").rstrip("/")
MODE = os.environ.get("MODE", "local")
PROJECT = os.environ["PROJECT_NAME"]
MIRROR_URL = os.environ["MIRROR_URL"]
SOURCE_URL = os.environ.get("SOURCE_URL") or MIRROR_URL
SOURCE_USER = os.environ.get("SOURCE_GERRIT_USER", "")
SOURCE_PASSWORD = os.environ.get("SOURCE_GERRIT_HTTP_PASSWORD", "")
MIRROR_PUSH_TOKEN = os.environ.get("MIRROR_PUSH_TOKEN", "")
OAUTH_SECRET = os.environ.get("GITHUB_OAUTH_CLIENT_SECRET", "")

SITE_ETC = Path("/site/etc")
SITE_PLUGINS = Path("/site/plugins")
SITE_STATIC = Path("/site/static")
THEME = Path(__file__).resolve().parent / "theme"
STATE = Path("/state")
REPO_GERRIT_CONFIG = Path("/config/gerrit.config")
REPO_PROJECT_CONFIG = Path("/config/project.config")

OAUTH_PLUGIN_URL = "https://github.com/davido/gerrit-oauth-provider/releases/download/v3.15.0/oauth-github.jar"
OAUTH_PLUGIN_SHA256 = "b4c901803e3ce9a1e71645af421e129829d550226928301135a5befb846e4c82"
# The slim GitHub-only build registers as this plugin name, which is what
# the [plugin "gerrit-oauth-provider-github-oauth"] section refers to.
OAUTH_PLUGIN_FILE = "gerrit-oauth-provider.jar"
OAUTH_SECTION = "plugin.gerrit-oauth-provider-github-oauth"

# Groups every Gerrit site has, with fixed UUIDs.
SYSTEM_GROUPS = {
    "Anonymous Users": "global:Anonymous-Users",
    "Registered Users": "global:Registered-Users",
    "Project Owners": "global:Project-Owners",
    "Change Owner": "global:Change-Owner",
}


def log(message: str) -> None:
    print(f"[core-setup] {message}", flush=True)


def fail(message: str) -> None:
    print(f"[core-setup] ERROR: {message}", file=sys.stderr, flush=True)
    sys.exit(1)


# --- Gerrit REST ----------------------------------------------------------------

class Gerrit:
    def __init__(self, user: str, password: str):
        self.user = user
        self.password = password
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        self.auth = f"Basic {token}"

    def call(self, method: str, path: str, body: object | None = None, missing_ok: bool = False):
        headers = {"Authorization": self.auth}
        if body is not None:
            headers["Content-Type"] = "application/json"   # Gerrit refuses it on a request with no body
        request = urllib.request.Request(
            f"{GERRIT}/a{path}",
            data=None if body is None else json.dumps(body).encode(),
            method=method,
            headers=headers,
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                text = response.read().decode()
        except urllib.error.HTTPError as error:
            if missing_ok and error.code == 404:
                return None
            fail(f"{method} {path} returned {error.code}: {error.read().decode(errors='replace').strip()}")
        text = text[4:] if text.startswith(")]}'") else text
        return json.loads(text) if text.strip() else None

    def git_url(self) -> str:
        host = urllib.parse.urlsplit(GERRIT)
        user = urllib.parse.quote(self.user, safe="")
        password = urllib.parse.quote(self.password, safe="")
        return f"{host.scheme}://{user}:{password}@{host.netloc}/a/{PROJECT}"


def wait_for_gerrit() -> None:
    for _ in range(180):
        try:
            with urllib.request.urlopen(f"{GERRIT}/config/server/version", timeout=5):
                return
        except (urllib.error.URLError, OSError):
            time.sleep(2)
    fail("Gerrit did not come up")


def admin_login() -> Gerrit:
    """Use the stored admin password, or create one on a fresh dev-mode site."""
    state_file = STATE / "admin.json"
    if state_file.exists():
        saved = json.loads(state_file.read_text())
        return Gerrit(saved["user"], saved["password"])
    # Talk to Gerrit directly inside the compose network. In production it
    # already thinks it is behind HTTPS: it marks cookies Secure and
    # redirects to the public address, which isn't serving yet. So don't
    # follow redirects, and send the cookies back over plain HTTP anyway.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar), NoRedirect)

    def visit(path: str) -> None:
        try:
            opener.open(f"{GERRIT}{path}", timeout=30)
        except urllib.error.HTTPError as error:
            if error.code not in (301, 302, 303, 307):
                raise
        for cookie in jar:
            cookie.secure = False

    try:
        visit("/login/?account_id=1000000")
        visit("/")
        xsrf = next(cookie.value for cookie in jar if cookie.name == "XSRF_TOKEN")
    except (urllib.error.URLError, StopIteration):
        fail("no stored admin password and the site is not in development sign-in mode. "
             "Was the setup-state volume deleted?")
    password = secrets.token_urlsafe(32)
    request = urllib.request.Request(
        f"{GERRIT}/accounts/self/password.http",
        data=json.dumps({"http_password": password}).encode(),
        method="PUT",
        headers={"Content-Type": "application/json", "X-Gerrit-Auth": xsrf},
    )
    opener.open(request, timeout=30)
    STATE.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps({"user": "admin", "password": password}))
    state_file.chmod(0o600)
    log("created the admin HTTP password (kept in the setup-state volume)")
    return Gerrit("admin", password)


# --- Groups and project --------------------------------------------------------

def referenced_groups(project_config: str) -> list[str]:
    names = re.findall(r"\bgroup\s+(.+?)\s*$", project_config, flags=re.MULTILINE)
    return sorted(set(names))


def group_uuids(api: Gerrit, names: list[str]) -> dict[str, str]:
    uuids: dict[str, str] = {}
    for name in names:
        if name in SYSTEM_GROUPS:
            uuids[name] = SYSTEM_GROUPS[name]
            continue
        quoted = urllib.parse.quote(name, safe="")
        group = api.call("GET", f"/groups/{quoted}", missing_ok=True)
        if group is None:
            group = api.call("PUT", f"/groups/{quoted}", {
                "description": "Created by Core/initial-setup from Core/project.config",
                "owner": "Administrators",
                "visible_to_all": True,
            })
            log(f"created group '{name}'")
        uuids[name] = urllib.parse.unquote(group["id"])
        keep_admin_out(api, name)
    return uuids


def keep_admin_out(api: Gerrit, group: str) -> None:
    """Take the built-in admin out of a group that project.config grants rights to.

    Gerrit makes whoever creates a group its first member (even when asked
    for no members), so setup's admin would end up in Certified Reviewers,
    able to vote and merge. Only reviewer servers should. Runs on every
    setup, so it also fixes sites set up before this check existed.
    """
    if group == "Administrators":
        return
    quoted = urllib.parse.quote(group, safe="")
    admin = api.call("GET", "/accounts/self")["_account_id"]
    if any(member["_account_id"] == admin for member in api.call("GET", f"/groups/{quoted}/members/")):
        api.call("DELETE", f"/groups/{quoted}/members/{admin}")
        log(f"removed the built-in admin from '{group}'")


def grant_temporary_admin_push(api: Gerrit) -> None:
    """Let Administrators write history and config directly, for this run only.

    Writing Core/project.config afterwards replaces the whole access
    section, which removes this grant again.
    """
    admins = urllib.parse.unquote(api.call("GET", "/groups/Administrators")["id"])
    allow = {"rules": {admins: {"action": "ALLOW"}}}
    force = {"rules": {admins: {"action": "ALLOW", "force": True}}}
    api.call("POST", f"/projects/{PROJECT}/access", {"add": {
        "refs/*": {"permissions": {
            "push": force, "create": allow, "pushMerge": allow,
            "forgeAuthor": allow, "forgeCommitter": allow, "forgeServerAsCommitter": allow,
        }},
        "refs/meta/config": {"permissions": {"push": allow, "read": allow}},
    }})


def git(cwd: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if result.returncode:
        # Never echo URLs with credentials in them.
        fail(f"git {args[0]} failed: {re.sub(r'//[^@/]+@', '//***@', result.stderr.strip())}")
    return result.stdout


def source_fetch_url() -> str:
    """The URL to clone from, logged in when credentials are given.

    Gerrit serves anonymous git at /<project> and logged-in git at
    /a/<project>.
    """
    if not (SOURCE_USER and SOURCE_PASSWORD):
        return SOURCE_URL
    parts = urllib.parse.urlsplit(SOURCE_URL)
    user = urllib.parse.quote(SOURCE_USER, safe="")
    password = urllib.parse.quote(SOURCE_PASSWORD, safe="")
    return f"{parts.scheme}://{user}:{password}@{parts.netloc}/a{parts.path}"


def import_project(api: Gerrit) -> None:
    """Create the project and push the source's branches and tags into it."""
    api.call("PUT", f"/projects/{PROJECT}", {
        "description": f"Imported from {SOURCE_URL}",
        "create_empty_commit": False,
        "submit_type": "MERGE_IF_NECESSARY",
    })
    log(f"created project {PROJECT}")
    grant_temporary_admin_push(api)
    work = Path(tempfile.mkdtemp())
    try:
        git(work, "clone", "-q", "--bare", source_fetch_url(), "source.git")
        repo = work / "source.git"
        branches = git(repo, "for-each-ref", "--format=%(refname)", "refs/heads/").split()
        git(repo, "push", "-q", "-o", "skip-validation", api.git_url(),
            "+refs/heads/*:refs/heads/*", "+refs/tags/*:refs/tags/*")
        head = git(repo, "symbolic-ref", "HEAD").strip()
        api.call("PUT", f"/projects/{PROJECT}/HEAD", {"ref": head})
        tags = git(repo, "for-each-ref", "--format=%(refname)", "refs/tags/").split()
        log(f"imported {len(branches)} branch(es) and {len(tags)} tag(s) from {SOURCE_URL}; HEAD is {head}")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def allow_overrides(api: Gerrit, project_config: str) -> None:
    """Let project.config replace Gerrit's site-wide default requirements.

    Some defaults in All-Projects (such as No-Unresolved-Comments) are
    marked as not overridable. For each requirement that
    Core/project.config redefines, lift that mark, and nothing else.
    """
    for name in re.findall(r'^\[submit-requirement "(.+)"\]', project_config, flags=re.MULTILINE):
        quoted = urllib.parse.quote(name, safe="")
        default = api.call("GET", f"/projects/All-Projects/submit_requirements/{quoted}", missing_ok=True)
        if default is None or default.get("allow_override_in_child_projects"):
            continue
        api.call("PUT", f"/projects/All-Projects/submit_requirements/{quoted}", {
            "name": default["name"],
            "description": default.get("description", ""),
            "applicability_expression": default.get("applicability_expression"),
            "submittability_expression": default["submittability_expression"],
            "override_expression": default.get("override_expression"),
            "allow_override_in_child_projects": True,
            "commit_message": f"Let projects override {name} (Core/initial-setup)",
        })
        log(f"let {PROJECT} override Gerrit's default '{name}' requirement")


def apply_project_config(api: Gerrit) -> None:
    """Write Core/project.config and its groups file to refs/meta/config."""
    wanted = REPO_PROJECT_CONFIG.read_text()
    allow_overrides(api, wanted)
    uuids = group_uuids(api, referenced_groups(wanted))
    groups_file = "# UUID\tGroup Name\n#\n" + "".join(
        f"{uuid}\t{name}\n" for name, uuid in sorted(uuids.items(), key=lambda item: item[1])
    )
    work = Path(tempfile.mkdtemp())
    try:
        git(work, "init", "-q")
        git(work, "config", "user.name", "Core initial-setup")
        git(work, "config", "user.email", "admin@example.com")
        git(work, "fetch", "-q", api.git_url(), "refs/meta/config")
        git(work, "checkout", "-q", "FETCH_HEAD")
        current = (work / "project.config").read_text() if (work / "project.config").exists() else ""
        current_groups = (work / "groups").read_text() if (work / "groups").exists() else ""
        if current == wanted and current_groups == groups_file:
            log("project.config is already up to date")
            return
        grant_temporary_admin_push(api)
        git(work, "fetch", "-q", api.git_url(), "refs/meta/config")
        git(work, "checkout", "-q", "FETCH_HEAD")
        (work / "project.config").write_text(wanted)
        (work / "groups").write_text(groups_file)
        git(work, "add", "project.config", "groups")
        git(work, "commit", "-q", "-m", "Apply Core/project.config from PhyslibFrontier-meta")
        git(work, "push", "-q", api.git_url(), "HEAD:refs/meta/config")
        log("applied Core/project.config")
    finally:
        shutil.rmtree(work, ignore_errors=True)


# --- Site config files (production) ---------------------------------------------

def site_owner() -> tuple[int, int]:
    info = SITE_ETC.stat()
    return info.st_uid, info.st_gid


def git_config(path: Path, *args: str) -> None:
    subprocess.run(["git", "config", "-f", str(path), *args], check=True)
    uid, gid = site_owner()
    os.chown(path, uid, gid)


def merge_gerrit_config() -> None:
    """Copy every key from Core/gerrit.config into the site's gerrit.config."""
    site = SITE_ETC / "gerrit.config"
    listing = subprocess.run(["git", "config", "-f", str(REPO_GERRIT_CONFIG), "--list", "-z"],
                             capture_output=True, text=True, check=True).stdout
    values: dict[str, list[str]] = {}
    for entry in filter(None, listing.split("\0")):
        key, _, value = entry.partition("\n")
        values.setdefault(key, []).append(value)
    for key, items in values.items():
        if key in ("gerrit.canonicalweburl", "httpd.listenurl"):
            continue  # the container sets these from its environment on every start
        if key == "container.javaoptions":
            existing = subprocess.run(["git", "config", "-f", str(site), "--get-all", key],
                                      capture_output=True, text=True).stdout.splitlines()
            for item in items:
                if item not in existing:
                    git_config(site, "--add", key, item)
            continue
        git_config(site, "--replace-all", key, items[0])
        for item in items[1:]:
            git_config(site, "--add", key, item)
    # Defaults the repo config leaves out.
    if not values.get(f"{OAUTH_SECTION}.root-url"):
        git_config(site, f"{OAUTH_SECTION}.root-url", "https://github.com/")
    # Core never runs code it is sent: no installing plugins over the web.
    git_config(site, "plugins.allowRemoteAdmin", "false")
    log("merged Core/gerrit.config into the site config")


def set_secure(key: str, value: str) -> None:
    secure = SITE_ETC / "secure.config"
    if not secure.exists():
        secure.touch()
    git_config(secure, key, value)
    secure.chmod(0o600)


def install_oauth_plugin() -> None:
    target = SITE_PLUGINS / OAUTH_PLUGIN_FILE
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == OAUTH_PLUGIN_SHA256:
        return
    with urllib.request.urlopen(OAUTH_PLUGIN_URL, timeout=120) as response:
        data = response.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != OAUTH_PLUGIN_SHA256:
        fail(f"OAuth plugin checksum mismatch: got {digest}")
    target.write_bytes(data)
    uid, gid = site_owner()
    os.chown(target, uid, gid)
    log("installed the GitHub OAuth plugin (v3.15.0, checksum verified)")


def install_theme() -> None:
    """PhyslibFrontier's look (Core/setup/theme): the plugin into plugins/, its fonts into static/physlib/."""
    uid, gid = site_owner()
    changed = False
    files = [(THEME / "physlib-frontier.js", SITE_PLUGINS / "physlib-frontier.js")]
    files += [(font, SITE_STATIC / "physlib" / font.name) for font in sorted((THEME / "fonts").iterdir())]
    for source, target in files:
        if target.exists() and target.read_bytes() == source.read_bytes():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        os.chown(target.parent, uid, gid)
        target.write_bytes(source.read_bytes())
        os.chown(target, uid, gid)
        changed = True
    # The earlier plugin, now part of physlib-frontier.js.
    old = SITE_PLUGINS / "experimental-banner.js"
    if old.exists():
        old.unlink()
        changed = True
    if changed:
        log("installed the PhyslibFrontier theme")


def configure_replication() -> None:
    """Push every update of branches and tags to the GitHub mirror."""
    config = SITE_ETC / "replication.config"
    remote = 'remote.github'
    git_config(config, "gerrit.autoReload", "true")
    git_config(config, "gerrit.replicateOnStartup", "true")
    git_config(config, f"{remote}.url", MIRROR_URL)
    git_config(config, f"{remote}.projects", PROJECT)
    git_config(config, "--replace-all", f"{remote}.push", "+refs/heads/*:refs/heads/*")
    git_config(config, "--add", f"{remote}.push", "+refs/tags/*:refs/tags/*")
    git_config(config, f"{remote}.replicatePermissions", "false")
    git_config(config, f"{remote}.timeout", "60")
    git_config(config, f"{remote}.replicationDelay", "5")
    set_secure(f"{remote}.username", "x-access-token")
    set_secure(f"{remote}.password", MIRROR_PUSH_TOKEN)
    log(f"configured replication of {PROJECT} to {MIRROR_URL}")


def remove_replication() -> None:
    config = SITE_ETC / "replication.config"
    if config.exists():
        subprocess.run(["git", "config", "-f", str(config), "--remove-section", "remote.github"],
                       capture_output=True)
        log("no MIRROR_PUSH_TOKEN: replication to GitHub is off")


# --- Commands --------------------------------------------------------------------

RESTART_EXIT = 3


def site_fingerprint() -> str:
    """Hash of every file Gerrit reads only at startup."""
    digest = hashlib.sha256()
    for path in sorted([*SITE_ETC.glob("*.config"), *SITE_PLUGINS.glob("*.jar"), *SITE_PLUGINS.glob("*.js")]):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def setup() -> None:
    before = site_fingerprint()
    wait_for_gerrit()
    api = admin_login()
    if api.call("GET", f"/projects/{PROJECT}", missing_ok=True) is None:
        import_project(api)
    else:
        log(f"project {PROJECT} already exists; not importing again")
    apply_project_config(api)
    install_theme()
    if MODE == "production":
        merge_gerrit_config()
        set_secure(f"{OAUTH_SECTION}.client-secret", OAUTH_SECRET)
        install_oauth_plugin()
        if MIRROR_PUSH_TOKEN:
            configure_replication()
        else:
            remove_replication()
    if site_fingerprint() != before:
        log("done; Gerrit needs a restart to load the new settings")
        sys.exit(RESTART_EXIT)
    log("done")


def grant_admin(username: str) -> None:
    wait_for_gerrit()
    api = admin_login()
    account = api.call("GET", f"/accounts/{urllib.parse.quote(username, safe='')}", missing_ok=True)
    if account is None:
        fail(f"no account '{username}'. They need to sign in to Gerrit once first.")
    api.call("PUT", f"/groups/Administrators/members/{account['_account_id']}", {})
    log(f"added {account.get('name', username)} (account {account['_account_id']}) to Administrators")


def create_account(username: str, groups: list[str]) -> None:
    """A service account for a program (the Arena, a reviewer server), with a new HTTP password.

    The password is printed once. Running this again for the same account
    replaces the password, so the old one stops working.
    """
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,39}", username):
        fail("an account name is 3-40 lowercase letters, digits or hyphens, starting with a letter")
    wait_for_gerrit()
    api = admin_login()
    quoted = urllib.parse.quote(username, safe="")
    password = secrets.token_urlsafe(32)
    account = api.call("GET", f"/accounts/{quoted}", missing_ok=True)
    if account is None:
        account = api.call("PUT", f"/accounts/{quoted}", {"name": username, "http_password": password,
                                                           "groups": ["Service Users"]})
        log(f"created the service account {username}")
    else:
        api.call("PUT", f"/accounts/{quoted}/password.http", {"http_password": password})
        log(f"gave {username} a new HTTP password; the old one no longer works")
    for group in groups:
        api.call("PUT", f"/groups/{urllib.parse.quote(group, safe='')}/members/{account['_account_id']}", {})
        log(f"added {username} to {group}")
    print(f"\nHTTP password for {username} (shown only once; keep it private):\n\n    {password}\n", flush=True)


def main() -> None:
    command = sys.argv[1:] or ["setup"]
    if command == ["setup"]:
        setup()
    elif command == ["install-plugins"]:
        if MODE == "production":
            install_oauth_plugin()
    elif len(command) == 2 and command[0] == "grant-admin":
        grant_admin(command[1])
    elif len(command) == 2 and command[0] == "create-account":
        create_account(command[1], [])
    elif len(command) == 2 and command[0] == "create-reviewer-account":
        create_account(command[1], ["Certified Reviewers"])
    else:
        fail(f"unknown command: {' '.join(command)}")


if __name__ == "__main__":
    main()
