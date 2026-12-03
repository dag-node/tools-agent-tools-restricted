# RPM packaging

[All docs](index.md)

This note specifies the RPM packaging of the project: the package set,
the boundary each subpackage owns, the runtime operator-identity contract
that lets the helpers ship operator-agnostic, and the scriptlet behaviour. It
is the contract the spec file and the `src/` reorganization satisfy.

## Package set

One source package (`ai-tools`) builds the whole set: the metapackage, the base
foundation, two umbrella metapackages (`ai-tools-agents`,
`ai-tools-integration`), and their members, layered by dependency:

```
ai-tools.spec  (one source RPM, BuildArch: noarch)
 ├─ ai-tools                    Requires: ai-tools-base; Recommends: both umbrellas
 ├─ ai-tools-base               the provider-agnostic foundation
 ├─ ai-tools-selinux            the confinement policy  (GPL-2.0-or-later; base Recommends it)
 ├─ ai-tools-integration        Recommends: ai-tools-integration-{nodejs,dotnet,typesafe}
 │   ├─ ai-tools-integration-nodejs               Requires: ai-tools-base
 │   ├─ ai-tools-integration-dotnet               Requires: ai-tools-base  (host dotnet; no dotnet RPM dep)
 │   └─ ai-tools-integration-typesafe             Requires: ai-tools-integration-nodejs
 └─ ai-tools-agents             Recommends: ai-tools-agents-{claude-code,codex}-restricted
     ├─ ai-tools-agents-claude-code-restricted    Requires: ai-tools-integration-nodejs
     └─ ai-tools-agents-codex-restricted          Requires: ai-tools-integration-nodejs
```

The same repository serves two packages built elsewhere: the asset set
`ai-tools-assets-sets-core`,
from [ai-tools-assets](https://github.com/dagnodes/ai-tools-assets),
which `ai-tools-base` recommends, and `ai-tools-assets-tools`, the tools
that check, build and sign a set,
from [ai-tools-assets-tools](https://github.com/dagnodes/ai-tools-assets-tools),
which no package here depends on.

`ai-tools-base` carries the sandbox account, the project-management workflow,
and the ownership/secret machinery — everything independent of which AI tool
runs in the sandbox. `ai-tools-selinux` carries the confinement policy
and the scriptlets that load and unload it. It is separate for two reasons
that coincide: a compiled policy module embeds macro expansions
from the SELinux reference policy, so it is `GPL-2.0-or-later` while the rest
of the stack is `AGPL-3.0-only`; and confinement is a second boundary rather
than the only one, so base only *recommends* it — dropping it leaves
the documented DAC-only posture rather than a broken install.
The `ai-tools-integration` umbrella groups the host-toolchain layers the agent
builds against: `ai-tools-integration-nodejs` adds nvm-managed Node
and the auto-update timer, `ai-tools-integration-dotnet` adds the session-env
glue for a host-managed .NET toolchain (inert without one),
`ai-tools-integration-typesafe` adds a command a session hands a long listing
to and a credential file that is inert until an operator sets the key
([Decide](sessions/decide.md)), and further integrations join
as `ai-tools-integration-*` siblings. The `ai-tools-agents` umbrella groups
the sandboxed coding agents: `ai-tools-agents-claude-code-restricted` is
the Claude Code provider layer, `ai-tools-agents-codex-restricted` the Codex
one, and further providers join as `ai-tools-agents-*` siblings on the same
base and integration layers, so the base is shared rather than duplicated.

The `ai-tools` metapackage `Requires` the base (the mandatory foundation)
and weakly `Recommends` both umbrellas, each of which weakly `Recommends` its
members — so a default `dnf install ai-tools` pulls the whole stack while
`--setopt=install_weak_deps=0` yields base alone, and an operator can drop
an umbrella or a single member. The umbrellas own no files. The member→base
and member→integration `Requires` pin the exact `%{version}-%{release}`,
so a member and the layers it hard-depends on move as a unit and a partial
upgrade cannot mix layers.

### Renaming a subpackage

A subpackage that takes over another's name and files carries both halves
of the rpm rename contract, so dnf performs the rename as part of an ordinary
upgrade:

```
Provides:       <old-name> = %{version}-%{release}
Obsoletes:      <old-name> < <version the rename landed in>
```

Both are required, and the cost of omitting them is a **failed transaction**,
not a cosmetic gap. The old subpackage pins
`Requires: ai-tools-base = <its own version>`; the only upgrade candidate
for the base is the new version; and with no package obsoleting the old name,
dnf can neither keep nor replace it, so `dnf update` fails outright
and the operator is pushed into a manual erase that drops their
`operator.conf`. Where the two packages also share a file path (the `claude`
wrapper, the hooks), the `Obsoletes` is additionally what lets rpm hand
the file over instead of reporting a conflict between the installed
and the incoming package.

The `Obsoletes` bound is the version the rename landed in, never `%{version}`,
so a future package legitimately reusing the old name is not obsoleted by every
later release. `ai-tools-integration-nodejs` (from `ai-tools-nodejs`)
and `ai-tools-agents-claude-code-restricted` (from `claude-code-restricted`)
both carry the pair.

## Installing and upgrading <a id="ref-section-f5q2"></a>

The recommended install is the two commands in the README:
the `dagnodes-org-release` package brings the signed repository definition
and the org signing key, then `dnf install ai-tools` pulls the stack. This
section covers the cases that do not fit on the front page. `pkgs.dagnodes.org`
serves 0.31.0 and later. Releases 0.30.x and earlier stay at `rpm.dagnode.com`,
as published and under that repository's key.

**Offline / air-gapped, from a release archive.** The zip bundles every RPM
of the release — the `ai-tools` metapackage, `ai-tools-base`,
and the `ai-tools-agents` / `ai-tools-integration` umbrellas with their members
— plus the public key. They extract flat and dnf orders them itself:

```bash
unzip ai-tools-el10-vX.Y.Z.zip                 # el9, el10, or fc44 to match your platform
sudo rpm --import RPM-GPG-KEY-dagnodes-org         # every release is signed; import once
rpm --checksig ./*.rpm                         # each line should end in: digests signatures OK
sudo dnf install ./*.rpm
```

**Upgrade in place, without a `dnf remove` first.** From the repository,
`sudo dnf upgrade --refresh 'ai-tools*'`; from a downloaded archive,
`sudo dnf install ./*.rpm` (a higher version upgrades each subpackage).
A subpackage that has been renamed carries `Obsoletes` for its old name, so dnf
performs the rename inside the same transaction, with no package to remove
by hand.

Removing the packages moves an edited `/etc/ai-tools/operator.conf`
to `operator.conf.rpmsave` and a fresh install writes an empty one, dropping
the operator list (re-add with `atr admin operators add`); an in-place upgrade
keeps it via `%config(noreplace)`. What else survives an erase is
in [Preservation on erase](#preservation-on-erase). `dnf reinstall` requires
the *same* version already installed and is not the way to move
between versions.

## Boundaries

| Subpackage | Owns |
|---|---|
| `ai-tools-base` | the `ai-tools` user and the `ai-ops` operators group; `/opt/ai-tools` home ROOT and `bin` (plus its default-deny `.gitignore` git guard and `.gitconfig` identity, both `%post`-seeded-if-missing and not rpm-owned, so an erase preserves them); the mode and label contract every agent's config directory carries, but no such directory itself; the shared skills root `/opt/ai-tools/skills` and the pristine skill copies (skills are agent-agnostic, so every agent symlinks into this one place) and `/var/opt/ai-tools` sandbox tree; the static `%ai-ops` sudoers drop-in; the `ai-tools` CLI (project lifecycle); `ai-tools-admin` (operator administration); `atr`, the short command over the two, with its bash completion (`completions/atr` and the links named for the two programs); `ai-tools-launch`, the launch wrapper every agent's command runs; ownership/secret helpers (`ai-tools-chown`, `-setgid`, `-setfacl`, `-unclaim`, `-lockdown`, `-relabel`); the handback socket, daemon, and client; `log.lib.sh`, `msg.lib.sh`, `help.lib.sh`, `relabel.lib.sh`, `skip-dirs.lib.sh`, `safe-paths.lib.sh`, `secret-patterns.lib.sh`, `operator.lib.sh`, `control-plane.lib.sh`, `conf.lib.sh`, `providers.lib.sh`, `ancestor-config.lib.sh`; the asset-set verifier (`assets-verify.lib.sh`, which needs `gpgv` from `gnupg2`) with the dagnodes package-signing key and a root-owned signing binding per shipped set name under `assets-bindings.d`; the assets resolver (`assets.lib.sh`) behind `atr admin assets`, and the two transaction file triggers on `/usr/share/ai-tools-assets` that re-resolve the asset view when a set package is installed, upgraded or erased; the agent-agnostic confinement shim `/opt/ai-tools/bin/ai-tools-run` and the `%ai-ops` sudoers grant that reaches it; the `agents.d`, `integrations.d`, `session-env.d` and `launch.d` provider directories (base owns the dirs at `0755 root:root`; each member package drops only its own manifest or fragment into them) |
| `ai-tools-selinux` | the compiled SELinux policy modules in `/usr/share/selinux/packages/ai-tools/` — the core `ai_tools.pp` (the `ai_tools_t` domain and the handback/helper types), each STABLE optional group, and each integration's layout module, every one compiled at package build against the building distribution's policy headers, and the `ai_tools.if` interface file under `/usr/share/selinux/devel/include/distributed/`; the `%post`/`%postun` scriptlets that load the core and unload every loaded `ai_tools*` module on erase; the GPL licence text |
| `ai-tools-integration-nodejs` | nvm under `/opt/ai-tools/.nvm`; the per-sandbox-user Node-version auto-update service and timer; `ai-tools-bootstrap`; the symlink-repoint helper (`ai-tools-launcher-symlink`) and the post-upgrade entrypoint relabel (`ai-tools-relabel-agent`) |
| `ai-tools-integration-dotnet` | the dotnet session-env fragment (`session-env.d/dotnet.env.sh`), manifest (`integrations.d/dotnet.conf`) and the `dotnet` domain of `ai-tools-admin` (`admin-commands.d/dotnet`), which provisions a writable NuGet cache + read-only shared tools under its own `/opt/ai-tools/integrations/dotnet` state root, covered by the base's single fcontext rule for that tree. No .NET runtime — the host's dotnet is used |
| `ai-tools-integration-typesafe` | the decide command (`/usr/local/lib/ai-tools/typesafe`, JavaScript the sandbox's Node runs, with no runtime dependency), its session-env fragment (`session-env.d/typesafe.env.sh`) and manifest (`integrations.d/typesafe.conf`), the credential file `/etc/ai-tools/endpoints/typesafe.conf` (`%config(noreplace)`, shipped with the key commented) and its `ai-tools-typesafe.conf(5)` page, the `/opt/ai-tools/integrations/typesafe` state root the usage log lands in, and the pristine copy of the `ai-tools-typesafe-filter` skill, which its `%post` seeds and links and its `%postun` withdraws |
| `ai-tools-agents-claude-code-restricted` | the `claude` command, a symlink to `ai-tools-launch`, and its launch hook (`launch.d/claude-code.sh`, the custom system prompt); `/opt/ai-tools/bin/claude`; the Claude Code hooks (`post-tool-hook.sh`, `session-hook.sh`) and `settings.json`; its agent manifest (`agents.d/claude-code.conf`, naming the npm package, launcher, display name, handback capability, config directory, and the SELinux entrypoint file-context for `claude.exe`); its own config directory `/opt/ai-tools/.claude`, the shipped Claude-format agents seeded into it, its session pins and session-env fragment (`session-env.d/claude-code.pins.env.sh`, `session-env.d/claude-code.env.sh`); the scriptlets that register that file-context on install and drop it on erase. Confinement itself is base-owned, so this package does not ship a shim and does not need a sudoers rule of its own |
| `ai-tools-agents-codex-restricted` | the `codex` command, a symlink to `ai-tools-launch`; its agent manifest (`agents.d/codex.conf`, naming the npm package, the vendor binary the launcher is re-linked at, and its SELinux entrypoint file-context) and session pins (`session-env.d/codex.pins.env.sh`); its own config directory `/opt/ai-tools/.codex` with the two handback hooks; codex's managed files `/etc/codex/requirements.toml` and `/etc/codex/managed_config.toml` (`%config(noreplace)`), which pin the session to the host's confinement and declare those hooks as the only hooks, with pristine copies under `/usr/share/ai-tools/codex` for the status reports; the scriptlets that register the file-context, link the shared skills into `/etc/codex/skills` and the orientation text into `.codex`, and on final erase drop the file-context, the skills link, codex's npm package and its launcher link. Like Claude Code, it ships disabled and does not need a shim or a sudoers rule of its own |

The handback daemon is a verb dispatcher over a helper table; the generic verbs
(`CHOWN`, `SETGID`, `SETFACL`) and the daemon live in the base, while
the node/provider-specific verb path (`SYMLINK`, repointing the provider
binary) lives in `ai-tools-integration-nodejs`. The SELinux core domain
confines whichever entrypoint the sandbox user execs; the base ships the domain
and helper types (including `ai_tools_exec_t`) but no entrypoint rule,
and the provider package declares the file-context for its own entrypoint
in its manifest, which `ai-tools-relabel-agent` registers as a local rule
on install and drops on erase. A second provider therefore labels its binary
into the same domain without changing the base policy.

## Operator-identity contract

The sandbox account (`ai-tools`) is fixed and baked into paths, SELinux types,
and helper names. The **operators** — the login users (a human plus rootless
service accounts) whose projects the sandbox works on — are per-host
and resolved at runtime, not substituted into file contents at build time.

`/etc/ai-tools/operator.conf` is not a packaged file: `ai-tools-admin` creates
`/etc/ai-tools/` and writes it at runtime, holding the operators list:

```sh
# /etc/ai-tools/operator.conf — managed by `ai-tools-admin`.
OPERATORS="alice bob svc-ci"
```

Because rpm does not own the file, an upgrade or reinstall never rewrites
or removes it, so the operators persist untouched across the package lifecycle.

The root helpers and the agent hooks parse this list (each operator's home
and primary group are derived from the name via `getent`/`id`), so the package
files carry no per-operator value. When the list is empty, a helper
that restores ownership has no target and is a no-op, so an unenrolled install
is inert rather than misbehaving. This replaces the install-time
`@PROJECTS_USER@`/`@PROJECTS_HOME@`/`@PROJECTS_GROUP@` substitution;
the `@SANDBOX_USER@`/`@SANDBOX_GROUP@` tokens are constant and are substituted
once at build time in `%install`.

A single config read is the only operator-dependent input to the helpers,
so the package files are identical on every host and `rpm -V` does not report
a helper as modified after an operator is added.

## Operator administration

`atr admin operators add|remove|list`
(`/usr/local/libexec/ai-tools/ai-tools-admin`, root, run via `sudo`) manages
the operators -- the login users (a human or a rootless service account)
that drive the sandbox through the shared `ai-tools` account. It is a root
helper rather than an `ai-tools` CLI verb, because it edits host config (the
`OPERATORS` list, the `ai-ops` group, the sandbox account's linger) while
the CLI is unprivileged and refuses to run as root.

`add [user]` (default `$SUDO_USER`) is accumulating and idempotent:

- appends the name to `OPERATORS` in `/etc/ai-tools/operator.conf`;
- adds the user to the `ai-ops` group, which the static `sudoers.d/ai-tools`
  drop-in and the launch wrapper gate on;
- seeds the user's `~/.config/ai-tools/project-registry` (the format marker
  alone) when absent, leaving an existing registry untouched;
  an `~/.config/ai-tools/allowed-projects` an earlier release wrote stays
  the registry, and the command names `atr admin system post-upgrade`,
  which migrates it;
- ensures the `ai-tools` account's linger (its `--user instance` runs
  the toolchain timer and each `ai-tools-run` session); an operator runs
  `claude` from its own login and needs none;
- offers, interactively, to wire the host-wide PATH ordering line
  into the user's `~/.bashrc` and `~/.bash_profile` after their nvm init;
  a non-interactive run prints the line to add.

`remove <user>` drops the name from `OPERATORS` and the `ai-ops` group, leaving
the user's own project registry and config in place. `list` prints the current
operators. `add` refuses to make the sandbox account or root an operator,
and `ai-tools-run` refuses to launch if the sandbox account is ever
in `ai-ops`.

The static `sudoers.d/ai-tools` drop-in (a `%ai-ops` group rule)
and the `ai-ops` group ship with the package, so adding an operator is
a membership change, not a sudoers edit.

The `%post` of `ai-tools-base` does **not** bind an operator: it is
per-operator, which a non-interactive scriptlet cannot do. `%post` installs
cleanly and unenrolled and prints the ordered `atr admin system bootstrap` then
`atr admin operators add <user>` directives.

## Bootstrap

`atr admin system bootstrap` (which execs
`/usr/local/libexec/ai-tools/ai-tools-bootstrap`, shipped
by `ai-tools-integration-nodejs`) creates the `ai-tools` system account and its
`/opt/ai-tools` home when absent, then installs nvm, Node, and each **enabled**
agent's npm package under `/opt/ai-tools` as the sandbox account, and points
`/opt/ai-tools/bin/<launcher>` at each versioned binary. It does not take
arguments, and is agent-agnostic: the enabled set, each agent's npm package,
and its launcher come from the manifests
under `/usr/local/lib/ai-tools/agents.d` gated by `operator.conf`
`AI_TOOLS_AGENTS` (see the [providers](../.claude/rules/providers.rule.md)
rule). With no manifests deployed it provisions Node alone, and a re-run picks
up agents installed since.

The home root stays `root:ai-tools 2751`, which the agent (group `ai-tools`)
cannot write, so bootstrap pre-creates the agent-owned subtrees it must
populate — `.nvm`, `.cache`, `.npm`, each `ai-tools:ai-tools 0750` — as root,
then runs nvm/Node/npm as the sandbox account, writing only within them
(`PROFILE=/dev/null` keeps nvm's installer off the root-owned home profile). It
creates the launcher symlink under the locked `bin` as root; agent runtime
state does not need seeding — `ai-tools-run` pins `CLAUDE_CONFIG_DIR`
to the group-writable `.claude`, where claude creates its own state files
(`.claude.json` included). A re-run reuses an existing toolchain; Node updates
land inside the agent-owned `.nvm` subtree.

The nvm release is resolved at run time — its latest GitHub release by default,
so the command does not carry a version that rots — overridable
with `AI_TOOLS_NVM_VERSION` and falling back to a pinned default
when the GitHub API is unreachable. The resolved tag is constrained
to `vMAJOR.MINOR.PATCH` before it reaches the download URL.

Bootstrap fetches from the network (`nvm` from GitHub, packages from npm),
so it is a command run once after install, never an RPM scriptlet: scriptlets
are non-interactive, must succeed offline and inside build chroots, and must be
reproducible. `%post` prints the `atr admin system bootstrap` directive;
the nvm-update timer maintains the tree from then on.

## Scriptlets

`ai-tools-base`:

- `%pre` creates the `ai-tools` sandbox user (system account, home
  `/opt/ai-tools`, shell `/sbin/nologin`, locked password) and the `ai-ops`
  operators group via `systemd-sysusers` from a shipped `sysusers.d` snippet,
  so both exist before any file owned by them is unpacked.
  `Requires(pre): shadow-utils`. The `ai-ops` group ships empty; operators are
  added to it per host.
- `%post` runs `%systemd_post ai-tools-handback.socket`, applies
  the shared-area ACLs, and prints the ordered `atr admin system bootstrap`
  then `atr admin operators add` directives. Loading the SELinux policy is NOT
  base's job — that scriptlet lives with the payload in `ai-tools-selinux`. It
  does not bind an operator or provision the toolchain and its update timer —
  those belong to `atr admin operators add` and `atr admin system bootstrap`.
- `%preun` runs `%systemd_preun ai-tools-handback.socket`.
- `%postun` runs `%systemd_postun_with_restart ai-tools-handback.socket`.

`ai-tools-selinux`: `%post` loads the core module into the running policy
with plain `semodule -i` and relabels the install paths. `%postun`, on final
erase (`$1 == 0`), unloads every loaded `ai_tools*` module — enumerated, not
named, so a stable group enabled with `ai-tools-admin` and an experimental
group compiled from a source checkout are both caught. An erase with a session
of the sandbox account open leaves the policy loaded and prints the stop
and the re-run, as the `%post` leaves the sandbox trees unwalked. Neither
scriptlet passes `--noreload`: the store and the running kernel policy must not
diverge, or an install leaves the entrypoint unlabelled and an erase leaves
the domain live.

`ai-tools-integration-nodejs`: `%post`/`%preun`/`%postun` manage the system
`ai-tools-relabel.path` watcher with the systemd macros. `ai-tools-base`'s
`%pretrans` stops that watcher for the transaction and its `%posttrans` starts
it again and runs the relabel once, so an upgrade does not run one release's
relabel helper against another release's libraries. The `nvm-update` service
and timer ship in `%{_userunitdir}` (`/usr/lib/systemd/user/`);
`system bootstrap` enables the timer in `ai-tools`'s own `--user instance` once
it has provisioned the toolchain, and the nodejs `%posttrans` reloads
that instance, so a changed unit is in force after an upgrade without a reboot.

`ai-tools-agents-claude-code-restricted`: `%post` applies the entrypoint
file-context and, when SELinux is enabled, relabels `/opt/ai-tools/bin`; no
service of its own.

`ai-tools-agents-codex-restricted`: `%post` applies its entrypoint file-context
the same way, links the shared skills into `/etc/codex/skills` where that path
is free, and names a waiting `.rpmnew` of either managed file, since codex
reads the live file alone; `%preun` on final erase drops the file-context,
the skills link, codex's npm package and its launcher link. No service of its
own.

The `nvm-update` user units ship in `%{_userunitdir}`, so RPM owns them and one
shipped copy serves the `ai-tools` instance that runs the timer.

A scriptlet that calls a library function checks that the installed library
defines it before the call. In an upgrade the older release's trigger
scriptlets run against the new release's libraries, so a function the new
release renamed makes the older scriptlet print one `ai-tools: skipped` line
and exit, and the new release's own scriptlet performs the step.

## SELinux

The core policy module, the **stable** optional groups, and each integration's
**layout module** ship compiled (`ai_tools.pp`, `ai_tools_<group>.pp`,
and the layout module's `.pp`) under `%{_datadir}/selinux/packages/ai-tools/`,
so an RPM install and enabling a stable group both need no policy toolchain.
The `ai_tools.if` interface file ships beside them
under `%{_datadir}/selinux/devel/include/distributed/`, where a site module
that declares an operator domain finds `ipp_ai_tools_add_operator_domain`. Each
distribution's RPM carries modules compiled against that distribution's policy
headers during its own build (the mechanism is the confinement rule's *How
the policy ships*, in `.claude/rules/confinement.rule.md`). `ai-tools-selinux`
`%post` loads the **core module only** and applies file contexts
when `getenforce` is not `Disabled`, and is a no-op otherwise. The stable
groups are shipped but stay **off**, toggled per host by an operator who hits
a boundary:

```bash
atr admin selinux groups
atr admin selinux groups enable tmpmap localipc buildexec
```

That helper `semodule`-loads the compiled `.pp` from the package directory.
A layout module (`ai_tools_dotnet.pp`) is not enabled that way: it does not add
any permission, so the `ai-tools-selinux` `%post` loads it for every installed
integration whose manifest declares one, the integration's own `bootstrap`
loads it too, and the integration's `%postun` unloads it on final erase.
The **experimental** groups are unaudited drafts and are **not** packaged:
`ai-tools-admin` refuses them and directs the operator to compile and verify
one from a source checkout first (`install-selinux.sh enable-group` +
the `avc/` loop). Which groups are stable is read from the host,
with `atr admin selinux groups`; the packaged set follows the registry
in `selinux-groups.lib.sh` and the integration manifests, derived
by `selinux/policy/shipped-modules.sh` at build time. `%postun` on final erase
unloads the core **and** any group a host left loaded (the `.pp` is erased
with the package, but the compiled module persists in the store otherwise).
Per-project `semanage fcontext` rules are created by project registration, not
by the package; the erase drops them with the types they name, since the unload
refuses while one stands, and prints for each project tree the `restorecon -R`
that returns it to its default type. A later claim writes the rule again.

## Preservation on erase

Erasing the packages keeps everything that is operator state or runtime data
rather than packaged files:

- the `ai-tools` user and group, so a reinstall or upgrade never orphans
  `ai-tools`-owned files;
- `/opt/ai-tools/.nvm` (nvm and Node) and `/var/opt/ai-tools` (sandbox clones),
  which are unpackaged runtime data;
- each operator's `~/.config/ai-tools/{project-registry,secret-patterns}`,
  which the package never owns — `atr admin operators add` seeds the operator's
  config files and they survive erase untouched.

`operator.conf` ships as `%config(noreplace)` with an empty `OPERATORS=""`
baseline and is edited in place by `atr admin operators add|remove`.
`%config(noreplace)` keeps the edited copy across an **upgrade**
(`dnf upgrade`, or `dnf install ./*.rpm` of a higher version), so the host's
operators persist. An **erase** is different: rpm saves the modified config
as `operator.conf.rpmsave` and removes the tracked file,
so a remove-then-install cycle drops the operator list — the fresh install lays
down the empty baseline. Upgrade in place rather than `dnf remove` + install;
if a `.rpmsave` was left behind, re-add operators
with `atr admin operators add` ([Upgrade](install/upgrade.md)).

## Tests

The test suite is not run by any scriptlet: integration and boundary tests need
a deployed system with at least one operator and a live user session,
and scriptlets must stay fast, non-interactive, and free of runtime-state
dependencies. The hermetic unit subset MAY run in the spec `%check` at build
time; the full suite (`tests/run.sh`) and `sudo ./install.sh check-perms`
remain available on demand after install.

## Platform scope

The package targets Enterprise Linux (RHEL/Rocky/Alma and UEK R8)
with the **targeted** SELinux policy — where the `ai_tools_t` domain is written
and compiled. The `rpm-selftest` container runs on Rocky with SELinux absent,
so a green run validates the RPM, the DAC layer, and the admin→operator→agent
workflow, but **not** the SELinux confinement (`integration/selinux.sh` skips
when the module is not loaded); enforcement is verified only on a real
enforcing EL host. Non-EL SELinux is not a target: an SELinux-enabled Ubuntu
host defaults to AppArmor and, when SELinux is used at all, runs a different
base policy the shipped modules will not load against, so the confinement would
silently not apply; installation is RPM/`dnf`-native regardless.

## Build

`make dist` produces the `%{name}-%{version}.tar.gz` source tarball consumed
by `Source0`; `%prep` is `%autosetup`. `%build` substitutes the constant
`@SANDBOX_*@` tokens and compiles the SELinux policy modules
from `selinux/policy/` against the build host's policy headers, so the build
needs `selinux-policy-devel`, `policycoreutils`, and `make` (the containers
under `packaging/` install them); the package stays `noarch`. `%install` lays
out the `src/` tree into the buildroot. The tarball carries the policy sources
and no compiled module.

`packaging/VERSION` is the single source of truth for `Version:` — the spec
reads it directly (`%(cat %{_sourcedir}/VERSION)`, also shipped as `Source2`
so a rebuild from the SRPM alone still resolves it) and the Makefile reads
the same file, so a release bump touches one place. `Release:` defaults
to plain `1` (a final `vX.Y.Z` release); `make rpm`, `rpmtest-<distro>`,
and `rpmbase-<tag>` accept `RPM_RELEASE=<override>` — CI passes
`0.<run>.git<sha>` for dev builds and `0.rcN` for `vX.Y.Z-rc.N` prerelease
tags. The leading `0.` is the Fedora pre-release convention, so rpm's version
comparison ranks any snapshot or RC under the final release that follows it,
and a host that installed an RC upgrades cleanly to the final via ordinary
`dnf`.

Runtime dependencies: `ai-tools-base` requires `systemd`, `sudo`, `acl`,
`python3`, `coreutils`, and `policycoreutils`, and weakly recommends
`ai-tools-selinux` (which itself pulls `policycoreutils`
for `semodule`/`restorecon` and `libselinux-utils` for `getenforce`
at scriptlet time); `ai-tools-integration-nodejs` adds `curl`, `tar`,
and `gzip` for bootstrap. Node is not an RPM dependency — it is nvm-managed
under `/opt/ai-tools` so the agent can self-update it within the policy
the SELinux module enforces.

## Signing and distribution <a id="ref-section-a6s8"></a>

The `release` job signs each built RPM with the dagnodes org GPG key
and publishes it to the signed DNF repository at `https://pkgs.dagnodes.org/`
(the "served from a signed repo" install path the README leads with). Two
properties shape the design:

- **Each project signs its own RPMs, in the distribution's own build
  container.** `packaging/sign-rpms.sh` runs inside `ai-tools-rpmbase:<tag>`
  (`el9`, `el10`, `fc44`; not on the Ubuntu runner), so the `rpm`/`gnupg`
  toolchain that signs matches the one that built — no header-signature
  or macro mismatch. It imports the key from a step-scoped secret
  into a throwaway `GNUPGHOME`, signs with a fully specified non-interactive
  `%__gpg_sign_cmd` (loopback pinentry, passphrase from a 0600 file, never
  argv), then verifies every signature against a throwaway rpmdb. Verification
  requires `rpmkeys -Kv` to print a cryptographic signature line that validates
  — not merely a zero exit, which `--checksig` also returns for an *unsigned*
  package, so a silent `rpmsign` no-op cannot ship. Build provenance stays
  with the project; the packages are immutable once signed. **Signing is
  mandatory.** The release job requires `GPG_SIGNING_KEY`,
  `GPG_SIGNING_PASSPHRASE`, and `RPM_REPO_DISPATCH_TOKEN`, and before building
  or publishing anything it runs `sign-rpms.sh --selftest` in each
  distribution's container — signing and verifying a throwaway RPM — so a wrong
  passphrase or a no-op signing toolchain fails the job while the release is
  still private. A release never publishes an unsigned package.
- **A central repo owns metadata and hosting.** The signed RPMs and the public
  key attach to the GitHub Release (loose + one zip per distribution), then
  the job notifies the dedicated `dagnodes/pkgs` repository
  via `repository_dispatch`. That repo — not this project — runs the single
  publish pipeline (`createrepo_c`, `repomd.xml` signing, GitHub Pages deploy
  at `pkgs.dagnodes.org`), serialized so concurrent project releases never race
  the metadata.

Prerelease tags (`vX.Y.Z-rc.N`) run the same sign-and-verify path but publish
only a GitHub **prerelease** and skip the `dagnodes/pkgs` notify — the central
repo serves final tags only. The release job runs on those tags alone,
under the `release` environment that holds its secrets. The process,
the environment's deployment policy and the secrets it holds are in [Branching
and release](development/release.md).

The signing key itself and the central repository's hosting are administered
outside this project, which keeps these docs scoped to the package build.
