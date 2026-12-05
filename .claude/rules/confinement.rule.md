---
paths:
  - "selinux/policy/*.te"
  - "selinux/policy/*.fc"
  - "selinux/policy/*.if"
  - "selinux/policy/Makefile"
  - "selinux/policy/shipped-modules.sh"
  - "selinux/install-selinux.sh"
  - "selinux/avc/*.sh"
  - "packaging/ai-tools.spec"
  - "selinux/README.md"
  - "src/opt/ai-tools/bin/ai-tools-run.sh"
  - "src/usr/local/lib/ai-tools/confinement.lib.sh"
  - "src/usr/local/lib/ai-tools/selinux-groups.lib.sh"
  - "src/usr/local/libexec/ai-tools/ai-tools-admin.sh"
---

# Session confinement (namespaces, SELinux, `/tmp`)

The kernel-level isolation `ai-tools-run` applies to each session unit, the SELinux domain transition that confines it,
and the `/tmp` model. Launch mechanics (env, WorkingDirectory, sudoers) are in [launch](launch.rule.md).

## `RestrictNamespaces=yes` — the namespace filter

`RestrictNamespaces=yes` installs a seccomp filter blocking creation and joining of every namespace type for the entire
session process tree. This is the minimal allow-list, and the set the agent needs is empty: an unprivileged process (the
agent holds an empty capability set) can only ever create a *user* namespace by itself, since every other type
(`cgroup`/`ipc`/`mnt`/`net`/`pid`/`uts`) requires `CAP_SYS_ADMIN`, reachable only *through* a user namespace. Blocking
`user` blocks all the rest transitively; `=yes` makes that explicit and, unlike a `~user` denylist, fail-closes
against any namespace type a future kernel adds.

The load-bearing effect is closing `clone(CLONE_NEWUSER)`: an agent-accessible user namespace lets a process appear
as uid 0 inside it — the precondition for exploiting kernel bugs that require root-in-userns and for overlay mounts
that confuse application-layer access checks. seccomp runs at syscall entry, before the SELinux LSM hook, so this is
also the only *enforcing* layer for user-ns creation: SELinux cannot block it on this policy (the `process2` class
carries no `create_user_ns` permission; see ESC-001 in `ai_tools.te`). SELinux type enforcement survives into any
namespace, so the residual risk is kernel-CVE surface, not file-access bypass.

System-wide user namespaces stay enabled (Firefox and rootless Podman need them); the filter is per-session and leaves
every sysctl alone, so other workloads are unaffected. One trade-off: `=yes` is incompatible with running unprivileged
`bubblewrap` *inside* the session (bwrap must create user+mnt namespaces), which the deferred bwrap phase must resolve.

## `NoNewPrivileges` — explicit and always in effect

The unit sets `NoNewPrivileges=yes` for clarity, and the session runs under `PR_SET_NO_NEW_PRIVS` regardless:
`RestrictNamespaces=yes` installs its seccomp filter via that flag, and NNP is a precondition for seccomp, not a setting
the unit can opt out of. The `ai_tools_t` transition completes under NNP because the policy grants
`process2:nnp_transition` to the authorised source domains (`ai_tools.te`); without that grant, setting NNP (explicitly
or via the filter) sends the session unconfined.

Under NNP the kernel runs `check_nnp_nosuid()` on the computed transition: it tries `process2:nnp_transition`
where the **`nnp_nosuid_transition` policy capability** is enabled, falls back to `security_bounded_transition()` —
a `typebounds` rule, which this module does not declare — and returns `-EPERM` when both fail.
`selinux_bprm_creds_for_exec()` propagates that, so a missing grant **fails the `execve`** and the unit does not start.

**That failure direction is what makes the preflight's shape correct.** A denied transition costs the launch, not
the confinement, so it does not need a probe. The dangerous case is the opposite one: a **mislabelled** entrypoint does
not compute any transition, `new_sid == old_sid` returns 0 on `check_nnp_nosuid()`'s "no change in credentials" path,
and the exec succeeds in the manager's domain. Silent, and unconfined — which is the state the label probe refuses
on, and why the preflight probes the label rather than the transition.

The capability is turned on by an explicit `policycap nnp_nosuid_transition;` statement, which stock EL policy carries.
It was introduced to repair systemd-hardening breakage without lowering security: applying `NoNewPrivileges` to a unit
left only the `typebounds` path, which is impractical to define per service domain and which reference policy does not
define at all, so services failed to reach their domains. A `0` therefore indicates an old or custom-built base policy
rather than a stricter one. Read it with `cat /sys/fs/selinux/policy_capabilities/nnp_nosuid_transition` (expect `1`).

NNP drops `sudo`'s SUID bit, so the hooks reach root operations through the handback socket bridge rather than `sudo`
(see [handback-bridge](handback-bridge.rule.md)).

## SELinux domain transition

In `--pty` service mode the user manager performs the `exec`, so the SELinux transition is keyed on the manager's domain
— `init_t` on RHEL/Rocky 9 targeted — via `domtrans_pattern(init_t, ai_tools_exec_t, ai_tools_t)` in `ai_tools.te` (an
`unconfined_t` rule is retained for a direct exec). The live manager domain and its role are verifiable on the box
(`ps -eZ | grep 'systemd --user'`); the policy authorises both `unconfined_r` and `system_r` for `ai_tools_t`,
so the transition fires regardless of which role the manager holds. The manager's domain also needs `search`
on `ai_tools_project_t` for the `WorkingDirectory` chdir.

The operator's access to the project types is granted to the `ai_tools_operator_domain` attribute in `ai_tools.te`,
whose shipped member is `unconfined_t`, EL's default login mapping; the account's home and systemd-data types stay
granted to `unconfined_t` itself, so a member domain is not handed a write to the subtree the account's user manager
loads units from. A host that confines its logins — `staff_t`, `user_t`, a site domain — adds the domain
to the attribute, through the `ipp_ai_tools_add_operator_domain` interface — `ai_tools.if`, which the policy package
and `install-selinux.sh build` both install on the policy devel include path, since a compiled module does not carry
an interface — or a CIL `typeattributeset` statement, and the member gains that file access alone:
the `domtrans_pattern` and `nnp_transition` grants stay on `unconfined_t` and `init_t`, so membership does not let
a domain enter `ai_tools_t` by executing the entrypoint. The pre-transition launch path (the sudo drop,
`systemd-run --user`, the `/proc` read of the manager, the selinuxfs reads) is measured under `unconfined_t` only,
so a launch from a confined login is unvalidated: a read denied there refuses the launch rather than running the session
unconfined. **Deferred:** `atr admin selinux operator-domains`, which loads the CIL statement for a declared domain,
and the measurement of that path for a confined member.

### The operator config subtree is mode-gated, not policy-gated

`~/.config/ai-tools` carries its own type, `ai_tools_conf_t`, applied with `semanage fcontext` because the operator's
home path is dynamic. The narrow type is what lets a grant name that one subtree instead of the whole
of `config_home_t`; every other file in `~/.config` stays refused, and a `dontaudit` keeps the git and Node probes
that follow quiet.

Two domains hold the grant. `ai_tools_handback_t` is the load-bearing one — the root helpers read
`~/.config/ai-tools/project-registry` and `secret-patterns` there on the operator's behalf, and without it ownership
handback silently no-ops. The confined session domain `ai_tools_t` holds it as well, which sounds like a widening and is
not: DAC and type enforcement must both allow, and at the shipped `700` directory with `600` files DAC refuses
the session before the type is reached.

**The rule is per operator, so it is registered where an operator is made.** A home path belongs to one account, so each
operator has a rule of its own and a pattern in `ai_tools.fc` cannot stand in for it. `atr admin operators add`
registers it for the account it enrols — the same command that writes the two facts making an operator —
and `selinux/install-selinux.sh` sweeps the enrolled set, both through `ai_tools_relabel__label_operator_conf`
in `relabel.lib.sh`. That function refuses a path outside one account's `~/.config/ai-tools`, so a home carrying a regex
metacharacter yields a refusal rather than a rule matching homes nobody enrolled, and it reads the live type back rather
than `restorecon`'s exit status.

A subtree the rule does not cover keeps `config_home_t`, and the cost falls on the operator who owns it: the handback
helpers are denied `getattr` on that account's `~/.config/ai-tools/project-registry`, resolve no owner, and leave every
path under its projects sandbox-owned. The confined session is refused the same read, which is the posture the mode gate
already describes — so a missing rule takes access away and grants none. `dontaudit ai_tools_t config_home_t:file`
suppresses the session's denial, which leaves an `ai_tools_handback_t` AVC as what an enforcing host reports.

Both file grants are refpolicy's `read_file_perms` (`getattr open read lock ioctl`). Bash probes a descriptor it reads
with a terminal `ioctl`, and these files are read once per operator per path resolved, so a narrower set leaves each
of those probes denied — the read succeeds, and every denial is an audit record. Neither `ioctl` nor `lock` carries
information out of a file the domain may already read.

What the session grant buys is that the **file mode stays the operator's knob**. An operator who decides to open either
file gets the read they intended rather than an AVC denial they could clear only by editing policy. Opening
`~/.config/ai-tools/project-registry` lets a session read where it may work instead of being told or probing
for refusals; opening `secret-patterns` tells it which basenames are quarantined, which it can already infer
from the NOTICE each quarantine emits (see [secret-handling](secret-handling.rule.md)). Removing the session grant was
considered and rejected, because it moves that decision from a mode the operator manages into policy they would have
to rebuild.

### Fail-closed confinement preflight

A session that fails to transition into `ai_tools_t` runs *unconfined*, and because `ai-tools` maps to `unconfined_u`
the module cannot forbid that (the ESC-001 base-policy floor; `user_u` was rejected because it breaks
the `ai-tools`→root sudo). A wrapper cannot observe its successor's post-`exec` domain, so `ai-tools-run` probes
the transition's inputs *before* launch and logs them on every launch (journald, `ai-tools-run` tag): the entrypoint's
label (`matchpathcon` vs `stat -c %C`), the `systemd --user manager`'s domain (`/proc/<pid>/attr/current`), and whether
the core module's **file-contexts are live**.

That last one is probed with `matchpathcon` on a core-owned path (`/opt/ai-tools/.config` resolves to `ai_tools_home_t`
only when the module is loaded) rather than read from the module store with `semodule -l`, and the reason is
the account: `ai-tools-run` runs as the sandbox account, which cannot read the root-only store, so that read returns
a systematic false "no" — which on the unresolved-label branch would fail *open*, launching DAC-only where the module is
loaded. The `matchpathcon` probe does not need any privilege — it reads the world-readable file-contexts — and the agent
cannot influence it, file-contexts and the shim both being root-owned. A lookup that fails is an unread input:
under the requirement it refuses as unattested, and is not read as the absent module, whose refusal names the policy
install.

`ai-tools-run` performs that probing and I/O; the launch-vs-refuse decision is the pure `ai_tools_confinement__evaluate`
(`confinement.lib.sh`), which carries its inputs and the verdict token for each combination as its contract, and is
unit-tested apart from the probing (`tests/unit/confinement.sh` drives the truth table with no SELinux host).

**Only a listed state launches.** The verdict checks each launch state whole before it classifies a refusal,
so a combination the table does not list — an input outside its documented values among them — refuses
as `unclassified`. `ai-tools-run` launches on the `ok` token alone and refuses every other token, one a newer library
adds included (`MSG-A3K3`).

The policy that table implements is **fail-closed once confinement is expected**. Where SELinux is enforcing
and `matchpathcon` resolves the entrypoint to `ai_tools_exec_t`, a live label that is anything else refuses (`mislabel`,
→ `relabel`), as does a manager domain no `domtrans_pattern` in `ai_tools.te` covers (`manager-domain`, a policy change
the shipped module does not carry, so the refusal asks for a report and names the source-checkout edit; an unreadable
domain does not block without `AI_TOOLS_REQUIRE_SELINUX`). Where the label does **not** resolve, the verdict splits
on module presence: **present** means confinement is installed yet the transition is unverifiable, so it refuses
(`unverifiable`, → `atr admin system entrypoints relabel`, or the policy package reinstalled) rather than launch
DAC-only and silently drop confinement; **absent** means the SELinux layer was never installed here, which launches
while `AI_TOOLS_REQUIRE_SELINUX` is `no`, the operator's declaration that the host is DAC-only, and refuses
under the requirement (`require-policy-absent`). A module state that could not be read launches the same way under `no`,
and refuses under the requirement (`require-unattested`). Under `no` the check is a no-op where SELinux is not
enforcing, so DAC-only and permissive hosts launch.

One residual the `matchpathcon` probe cannot see: a module **staged in the store but with its file-contexts never
loaded** into the running policy reads as "absent" (the core-owned path resolves to its default type), so that narrow
half-installed state launches DAC-only rather than refusing. Detecting it requires reading the store, which the sandbox
account cannot do — no unprivileged probe can — and a normal `semodule -i` loads store and policy together, so it is
reached only by a half-completed install. `AI_TOOLS_REQUIRE_SELINUX` closes it: the compiled module is on disk
in that state, which the shim reads, so the launch refuses as `require-inactive`.

#### The toolchain is read-only to the confined domain <a id="ref-section-w4z6"></a>

The preflight checks that the entrypoint carries `ai_tools_exec_t`; the type layout is what stops the confined agent
changing it afterwards. `ai_tools.fc` deliberately leaves the whole nvm tree at its default `usr_t`/`bin_t`/`lib_t`,
and `ai_tools.te` grants `manage_*_pattern` only for the types it declares for the agent's own trees —
`ai_tools_project_t`, `ai_tools_project_build_t` (the build output inside a project, see [dotnet](dotnet.rule.md)),
`ai_tools_home_t`, `ai_tools_tmp_t`. None of them appears in the exec chain: the versioned launcher symlink is `bin_t`,
the agent's package directory `lib_t`, and the entrypoint `ai_tools_exec_t`, on which the module grants `ai_tools_t`
`execute_no_trans` plus what `application_domain` gives (`entrypoint`, and `getattr open read map execute ioctl lock`),
and no write permission. The `execute_no_trans` grant is the one access the module also audits (`auditallow`, beside
the grant in `ai_tools.te`): an exec through it is an entrypoint started from inside a session, the kernel writes an AVC
`granted` record for each, and `atr audit` reads those back ([launch](launch.rule.md), [cli](cli.rule.md)).

A vendored helper a package ships beside its entrypoint keeps `lib_t`, which the domain may **execute** — codex's `rg`,
`zsh` and `bwrap` all start inside a session, as does every `bin_t` file under `corecmd_exec_bin` — so what the entry
type decides is domain **entry**, not executability. It sits on the names a package's manifest declares and on no other
file of the package (`tests/integration/selinux.sh`), and the pin checksums the one the launcher resolves to. An agent
whose platform-specific dependency is hardlinked into the declared path answers to two names on one inode, and its
manifest declares each, so a relabel that walks by path leaves the one label. Where that package's install copied
the file, the second name is a second inode of the entry type: no launcher is linked at it, and an exec of it
from inside a session is recorded like one of the entrypoint. The hardlink itself, and what else rests on it, are
in [agent-claude-code](agent-claude-code.rule.md).

Executability reaches past `bin_t`. `corecmd_exec_bin` also calls `files_exec_all_base_ro_files` (selinux-policy 42.1.18
on EL10.2), which grants `execute`, `execute_no_trans` and `map` on every `base_ro_file_type`, `usr_t` among them,
so a session runs a file anywhere under `/usr` directly; the compiled module shows it as an `allow`
on `[base_ro_file_type]` (`sedismod` over `ai_tools.pp`). The grant does not widen the boundary, which rests on write
and transition rather than on which files execute: the exec stays in `ai_tools_t` (`execute_no_trans`),
`NoNewPrivileges` drops a setuid bit, the domain already reads those files and runs any of them through an interpreter
it may execute, and it already executes what it writes under `ai_tools_home_t`; `ai_tools_t` does not hold write
on `usr_t`.

`ai_tools_home_t` is the one type the domain both writes and executes. `ai_tools.te` grants `execute execute_no_trans`
on it for the hook scripts under the agent's config directory, interpreted shell the session runs without a transition,
and the grant reaches every path the type covers — the config directories and the caches. A file a session writes there
runs in a later session at the same uid and in the same domain, another operator's session included, which is
the shared-account boundary of [ref-section-x6a9](../../CLAUDE.md#ref-section-x6a9) and not an escalation. The project
tree (`ai_tools_project_t`) and `/tmp` (`ai_tools_tmp_t`) are written and not executed; the `buildexec` group is the one
exception, for build output alone. That holds per type, not per path: the domain holds `setfscreate`, so a file
a session creates in the project tree under an explicit `ai_tools_home_t` label is executable there, in `ai_tools_t`,
as the grant's comment in `ai_tools.te` states.

So on an enforcing host with the module loaded, `ai_tools_t` can neither write the entrypoint, nor unlink or rename
over it (no `add_name`/`remove_name` on a `lib_t` directory), nor repoint the `bin_t` symlink — even though DAC alone
would allow all three, since the account owns that tree. This is the layer that makes the exec root read-only
to the agent, and it is why the launch-time entrypoint re-check in [launch](launch.rule.md) is a **DAC-only** concern.
The residual is the unconfined `--user manager`: anything the agent persuades that manager to run executes outside
`ai_tools_t`, which is why both of that manager's unit search paths under the home must stay root-owned.

#### The manager's unit search paths carry their own type

`ai_tools.fc` gives `.local/share/systemd(/.*)?` the type `ai_tools_systemd_data_t`, which the domain reads and searches
and does not write, create in, rename, or unlink; the manager keeps full access as an unconfined domain. Without it
the subtree is `ai_tools_home_t`, which the domain manages. The type covers the timer stamp, which DAC cannot keep
from the account. It does not stop a rename of `.local` or `.local/share`, which stay `ai_tools_home_t`: the root-owned
modes on those parents do ([ownership-and-hooks](ownership-and-hooks.rule.md)). A write attempt stays audited.

#### `AI_TOOLS_REQUIRE_SELINUX` — operator-declared fail-closed

The unprivileged wrapper cannot tell an *intentional* DAC-only host from a *degraded* one — permissive drift, module
removed or staged-not-active, mislabelled entrypoint — so by default it launches on that state rather than break
the DAC-only hosts the project supports. The gap that leaves is a false sense of security: an operator who believes
confinement is enforcing can have sessions silently run `unconfined_t`. DAC, the seccomp `RestrictNamespaces` filter,
`NoNewPrivileges` and the env allowlist all still hold, so what is lost is the `ai_tools_t` type layer —
a defence-in-depth layer, not a DAC bypass.

`AI_TOOLS_REQUIRE_SELINUX=yes` in `operator.conf` is the operator's **declaration** of the requirement, and the shipped
file carries it set. `ai-tools-run` reads it first, ahead of finding any SELinux tool, and passes it to the verdict,
which then refuses every launch that does not show the session will run confined:

- `require-policy-absent` (`MSG-W2G6`) — SELinux is `Enforcing` or `Permissive` and the core module is neither live
  nor on disk: the policy was never installed.
- `require-not-enforcing` — SELinux is not `Enforcing`; `Disabled` refuses under `MSG-W2G6`, whose remedy is
  `SELINUX=enforcing` and a reboot, and any other value names `setenforce 1`.
- `require-inactive` — enforcing, the compiled core module is on the host, and its file-contexts are not live: installed
  and not loaded.
- `require-permissive` (`MSG-Z5M5`) — `ai_tools_t` is a permissive domain, which a global `Enforcing` does not reveal.
- `require-boolean` (`MSG-P3P8`) — a Boolean is not at the value a launch requires, so `ai_tools_t` would run
  under rules the host has not declared ([What the domain holds beyond the module's own
  rules](#what-the-domain-holds-beyond-the-modules-own-rules)).
- `require-unattested` (`MSG-A7E7`) — an input could not be read: `getenforce` or `matchpathcon` missing or failing,
  the manager's domain unreadable, the module's file-contexts not live with its file unread, or the per-domain mode
  or a gating Boolean unread. The refusal names each input it lacked.

A definite fault outranks an unread input, so a refusal names what to change where one is known,
and `require-unattested` prints one remedy per kind of input it lacked: a tool to install, the selinuxfs read, a Boolean
the loaded policy does not declare, or the line to fix. The operator's declaration is what closes the "thinks-enforcing"
family without a store read, and the module file's presence is what closes the staged-but-not-active residual:
the package and a source install both stage `ai_tools.pp` in the shipped policy directory, so a host holding the file
with the file-contexts not live refuses as `require-inactive` (`ai_tools_confinement__read_policy_shipped`).
The per-domain mode and the Booleans are read from selinuxfs by `ai_tools_confinement__read_attestation_records`,
which does not run an interpreter or a library in the shim's unconfined window before the transition; the shim and both
status reports take every attestation input through `ai_tools_confinement__read_attestation_inputs`, so they cannot read
a different set, and module presence through `ai_tools_confinement__read_module_present`.

**A host without SELinux confinement by its own configuration refuses under the requirement** (`MSG-W2G6`): SELinux
`Disabled`, and a host whose core module is neither live nor on disk (`ai_tools_confinement__evaluate_dac_only_state`,
the one predicate the verdict, both status reports and the provisioning notice read it by). The refusal names the step
that confines the host, and then the line that declares it DAC-only, `AI_TOOLS_REQUIRE_SELINUX=no`, which a container
sets, since `getenforce` reads `Disabled` there; a host runs SELinux enforcing with the policy.
`atr admin system bootstrap` and `install.sh install` name the state with the same remedies before a launch meets it
(`MSG-F2X6`), through `ai_tools_confinement__read_required_dac_only_state`, and leave their exit status alone. No
package scriptlet prints it, since rpm output goes unread on most hosts and both status reports count the state
([cli](cli.rule.md)).

The requirement is in force unless `operator.conf` sets the key to a no value (`ai_tools_conf__is_no`): an absent key,
a yes value, and a value in neither set — reported under `MSG-H7N5` and read as yes — each leave it standing, so a host
runs DAC-only by its operator writing `no`, and the per-domain mode and the Booleans are read under every other value.
`require` turns launches into refusals and does not turn any refusal into a launch: `mislabel` and `unverifiable` refuse
at either setting, and `manager-domain` refuses a domain no `domtrans_pattern` covers at either setting, while
an unreadable manager domain launches without `require` and refuses with it. The `no` is read only while
`ai_tools_conf__is_trusted` holds for `operator.conf` (root-owned, non-group/other-writable, not a symlink),
so the agent cannot clear the requirement; the Boolean files under selinuxfs and the policy store are root's to write
(`tests/boundary/access.sh`).

**The check is a launch-time observation.** A Boolean switched on, a domain made permissive, or a module reloaded
after a session started reaches that session without any refusal; the next launch reads the new state. Revalidating
a running session is `atr stop` and a relaunch.

Every failed read of `require` resolves toward *less* access, as the other launch predicates do: an untrusted or absent
`operator.conf`, a `conf.lib.sh` that did not load, and an absent key each read as the requirement
(`ai_tools_confinement__is_selinux_required`), so a host whose file an operator's `no` cannot be read from refuses
as a host that never declared one. The package installs `operator.conf` as `0644 root:root`
and `tests/integration/perms.sh` asserts that ownership and mode, so a file failing `ai_tools_conf__is_trusted` is
a misconfigured host rather than a state this model covers. The posture rides in the per-launch audit line
(`require=yes|no`), with the per-domain mode and the Booleans read under it.

## `/tmp` model

`PrivateTmp` is not used; the session shares the host `/tmp`. systemd `PrivateTmp` is a no-op for an unprivileged
`--user manager`: it cannot pivot a private `/tmp` for the payload (the unit starts, but the payload still sees
the shared `/tmp` — claude's runtime dir stays visible and no private bind mount appears in the payload's `mountinfo`).
claude keeps its runtime at a fixed `/tmp/claude-<uid>`, does not honour `TMPDIR`, and reuses the dir across sessions.
`ai-tools-run` does not touch that directory: removing it would race claude's exists-then-`mkdir` check against another
live same-uid session, failing startup with `EEXIST mkdir /tmp/claude-<uid>`.

The enforced `/tmp` isolation is ordinary Unix permissions plus the `ai_tools_tmp_t` type: a dir claude creates is born
`ai_tools_tmp_t` via the `tmp_t:dir` → `ai_tools_tmp_t` `type_transition`, which `ai_tools_t` fully manages
but which keeps it off other domains' `tmp_t`/`user_tmp_t` files. Per-session `/tmp` isolation would require
a privileged (`--system`) manager that mounts and pivots `PrivateTmp` for the payload during unit setup.

`mv` keeps the type a file was born with, so a file the session made in `/tmp` and moved into a project is
`ai_tools_tmp_t` inside `ai_tools_project_t`. The handback domain manages that type as it manages the agent's home,
so the file is handed back like any other, and it does not hold a relabel right on it: the type stays until a re-claim,
whose drift scan lists the path and whose relabel resets it ([cli](cli.rule.md)).

Node's V8 compile cache is the one piece of session scratch kept OUT of `/tmp` — pinned to `ai_tools_home_t`
via `NODE_COMPILE_CACHE` (see [launch](launch.rule.md)) — because its default `/tmp/node-compile-cache` otherwise
collides with `user_tmp_t` leftovers and other uids, and an entry carrying `user_tmp_t` denies node's own `open()`
under enforcing, killing the session at startup.

### Optional `pam_namespace` polyinstantiation (host dependency)

Some hardened hosts additionally run `pam_namespace` polyinstantiation of `/tmp` and `/var/tmp`
(`/etc/security/namespace.conf`, e.g. `method=level`) — an optional, non-default measure. The sandbox neither requires
nor configures it, does not assume it is present, and works correctly with or without it. When present, each SELinux
level gets its own `/tmp` instance bind-mounted into the session's mount namespace, adding per-level isolation.
Operational notes for that case:

- The instance is slave-propagated and invisible from the host init namespace; root reaches it only
  via `/proc/<pid>/root/tmp` of a live session (the `/tmp/tmp-inst/<context>_<user>` path does not resolve outside
  the namespace).
- It is keyed by level, not session, so same-level sessions still share one `/tmp` and serialise on `/tmp/claude-<uid>`.
- It lives in tmpfs and is cleared on reboot.
- A stale `user_tmp_t` dir left in the instance by an earlier unconfined run blocks startup under enforcing
  (`ai_tools_t` has no `user_tmp_t:dir` access → `EEXIST`); clear it via `/proc/<pid>/root/tmp` or a reboot.

## Optional SELinux groups and the namespace filter

The optional groups (`systemd`/`pkgmgmt`/`netadmin`/`podman`/`tmpmap`/`memfdexec`/`localipc`/`buildexec`) are all
off by default and each carries a **stability** field in the registry (`experimental`/`stable`) that decides how it is
shipped and enabled. Both front doors draw the group set, descriptions, and stability from one place —
`selinux-groups.lib.sh`, so they cannot disagree. The same registry records a renamed group's **former module name**,
and every path that loads policy — either front door, and the selinux subpackage's `%post` where the current module is
on the shipped set — replaces a loaded former module with the group's current one in a single `semodule` transaction,
so a host that enabled a group under its old name keeps the workload running across the rename and does not hold both
rule sets:

- **Stable** groups (`tmpmap`, `memfdexec`, `localipc`, `buildexec`: a rule set exercised against its workload
  on an enforcing host) are on the **shipped set**: compiled as `ai_tools_<group>.pp` beside the core
  in `/usr/share/selinux/packages/ai-tools/` (how, and by what, is in [How the policy ships](#how-the-policy-ships)),
  where `atr admin selinux groups enable <name>` `semodule`-loads one on an installed host without a source tree
  or `selinux-policy-devel`, then restores the sandbox-clone area, the tree a group that ships file contexts would type;
  no shipped group has file contexts of its own, and the layout module is what types that area. A bare `selinux groups`
  lists them and `selinux groups disable <name>` rounds it out, working for any loaded group. The spelling these
  commands take is set by [cli-grammar](cli-grammar.rule.md).
- **Experimental** groups are unaudited drafts and are **off the shipped set**; `atr admin selinux groups enable`
  refuses one and points at the source workflow rather than loading an unaudited module. They are compiled and verified
  from a source checkout — `sudo selinux/install-selinux.sh enable-group <name>` (which compiles from `.te`/`.fc`, then
  loads, then re-runs the project and clone label sweeps, a provision for a group that ships file contexts of its own,
  which no shipped group does; `disable-group` sweeps the same way after the unload) plus the `avc/` bring-up loop.
  Promoting one to stable means marking it `stable` in the registry: the shipped set is derived from that field, so no
  packaging file lists the shipped groups; the selinux `%post` writes the former-module rows out, since a scriptlet runs
  under `/bin/sh` and does not source the registry.

A group is named for the capability it grants, never for a toolchain, so an administrator reads each as the class
of access it is. What a toolchain needs is its integration manifest's to say (`selinux_groups`, read by the status
reports to name the groups not loaded) — and where a toolchain's output layout must be typed at creation, its manifest
names a **layout module** (`selinux_layout_module`, `ai_tools_dotnet` for .NET), a policy module that carries file
transitions and file contexts and does not add any effective permission. A layout module is not a group and not
a consent point: it loads with its integration (the integration's `bootstrap`, the policy package's `%post` for every
installed integration declaring one, and `install-selinux.sh install`/`rebuild` from source), is unloaded
by the integration's erase, and is on the shipped set like a stable group, derived from the manifest that declares it.
The keys are in `ai-tools-providers(5)`; the one layout module and the groups it serves are in [dotnet](dotnet.rule.md).

Enabling an optional policy group widens what SELinux permits but does not lift the seccomp filter. Of the optional
groups only `podman` creates namespaces (rootless containers need user+mnt+pid+ipc+net+uts), so `RestrictNamespaces=yes`
blocks it even with the podman group loaded — the SELinux grant is necessary but not sufficient. Supporting rootless
podman means re-allowing the user namespace, which *is* ESC-001, so it is not a clean partial relaxation. `ai-tools-run`
emits an actionable NOTICE at launch when the podman group is loaded while the filter is active.

After editing policy source, rebuild and reload the loaded module with `sudo selinux/install-selinux.sh rebuild`.

## What the domain holds beyond the module's own rules

`ai_tools_t` carries base-policy attributes, and the rules on those attributes apply whatever the optional groups are.
`auth_use_nsswitch` makes it an `nsswitch_domain`, which holds `connectto` on the system bus, `init_t`, `sssd_t`,
`systemd_userdbd_t` and `systemd_machined_t`, and D-Bus `send_msg` to `system_dbusd_t` and `init_t`; so a session
reaches the system bus with the `systemd` and `netadmin` groups off, and what it may call there is decided per method
by the D-Bus policy and polkit, not by this module. `syslog_client_type` and the module's own logging interface let it
write to the journal, where journald stamps the trusted fields from the sender's credentials.

The module's own HTTPS grant reaches past its purpose the same way. `corenet_tcp_connect_http_port`, which the module
calls for the agent's API endpoint, is keyed on the port type and not on the address, so a session connects to every
`http_port_t` port on any address the network allows — 443 and 8443 among them, a service the operator runs on loopback
included (`semanage port -l` lists the set).

Some of those rules are conditional on a Boolean the host sets: `nis_enabled` (`name_bind` and `name_connect` on most
port types), `domain_can_mmap_files` (`map` on every file type), `authlogin_nsswitch_use_ldap` and `kerberos_enabled`
(directory-service ports and sockets). A Boolean switched on widens the domain without any module change, and disabling
a group does not take back what a Boolean grants — `domain_can_mmap_files` grants the `map` the `tmpmap` group exists
to add.

`AI_TOOLS_CONFINEMENT__BOOLEANS` in `confinement.lib.sh` is the registry: one row per Boolean, its class, and the value
that opens its rules — `on` for a true branch, `off` for a false one, as `deny_ptrace` is. A **gating** row is one
the stock policy ships closed, so opening it is a change on the host; an **advisory** row is open by default
or supported by this project, and the status reports show it. The registry is written from one reading of the supported
policy, so a Boolean a later policy or an optional group adds is neither required nor reported until a row
or a declaration names it.

Under `AI_TOOLS_REQUIRE_SELINUX` a launch requires each gating row at its closed value. `AI_TOOLS_SELINUX_BOOLEANS`
in `operator.conf` replaces that requirement with exactly the pairs it lists, `<boolean>=on|off` as `setsebool` takes
them, as every list in that file replaces its default, so `[]` requires none. A launch refuses while a required Boolean
is at the other value, so drift either way is caught; no component of this project changes a Boolean. The shipped file
writes the list with the built-in pairs, and the file is `%config(noreplace)`, so a release that adds a gating row
leaves an upgraded host's requirement as its list states it: the new pair reaches that host as a line
in `operator.conf.rpmnew`, which `system post-upgrade` shows and does not apply ([providers](providers.rule.md)).

A declaration the reader cannot take whole — a malformed entry, a repeated Boolean, a list that does not parse — keeps
the built-in pairs, adds the entries it read, and adds a marker no reading satisfies, so the launch refuses
as unattested until the line is fixed (`ai_tools_confinement__resolve_required_boolean_values`); a Boolean the loaded
policy does not have reads as unread and refuses the same way. `sesearch -A -s ai_tools_t` prints a conditional rule
with its expression, `[ nis_enabled ]:True` for the true branch, which is not the Boolean's current value; `getsebool`
reads that.

## Terminals

A session reaches two kinds of terminal, and the policy types them apart. **Its own terminal** is the pty
`systemd-run --pty` allocates on the launch side, a `user_devpts_t` node the sandbox account owns, which the user
manager opens for the unit's standard streams. `ai_tools_t` holds it through `userdom_use_inherited_user_terminals`:
read, write and ioctl on `user_devpts_t` and `user_tty_device_t`, without `open`, so the domain uses the descriptors it
inherits and cannot open a login terminal by its `/dev/pts` path whatever the terminal's mode. Claude Code reopens its
terminal by path on an interactive start (`O_RDONLY|O_NOCTTY|O_NONBLOCK` on the session's own `/dev/pts/N`), is refused,
and runs on the inherited descriptors. The open stays refused: every session's terminal is the account's own `0620`
node, so DAC lets one session open another's and read its input or write its output. A `dontaudit` on that `open` keeps
the start-up refusal out of the audit log, a `semodule -DB` window shows it, and `avc-analyze.sh` files Claude Code's
with the terminal boundary; another agent's open by path stays under NEW.

**The ptys it allocates** — a Claude Code background session's terminal, codex's `script` — take `ai_tools_devpts_t`.
`term_create_pty` grants read and write on `/dev/ptmx` (`ptmx_t`), the listing of `/dev/pts`, and the `type_transition`
that types the new slave, and the domain holds `rw_term_perms` on that type and on no other pty type: no
`term_use_all_ptys` and no further user-terminal interface. The grant does not include `setattr`, since glibc's
`grantpt` on devpts does not change the slave's owner or mode. `term_pty` puts the type in `ptynode`, so a domain
that uses every pty, `unconfined_t` among them, reaches these as well. A background session's daemon and its pty hosts
talk over unix sockets under `/tmp`, which the `localipc` group grants, so the pty grant alone does not start one:
without the group the daemon's bind of its `control.sock` is refused, `/fork` and `claude --bg` print that `EACCES`,
and a foreground session runs as before.

**TIOCSTI** pushes a byte into a terminal's input queue as though typed. The kernel allows it on the caller's
controlling terminal while `dev.tty.legacy_tiocsti` is `1`, the EL10 build default, so a process holding the agent's
terminal could type into its prompt. An `allowxperm` complement excludes TIOCSTI (`0x5412`) and TIOCLINUX (`0x541c`,
whose console subcommands paste a selection) on each terminal type the domain ioctls — `ai_tools_devpts_t`, `ptmx_t`,
`user_devpts_t`, `user_tty_device_t`, and `devtty_t`, the label of `/dev/tty`, which is what the kernel checks an ioctl
made through that node against — and permits every other command. The LSM check runs ahead of the tty driver,
so a refused attempt returns `EACCES` whatever the kernel would have answered, and that errno is what tells the policy's
refusal from the kernel's `EPERM` or `EIO`. A Claude Code tool command runs without a controlling terminal,
which the kernel refuses TIOCSTI from in any case.

**The ptys of one domain are not isolated from one another.** Every session runs as the one account in the one domain,
and a pty is `<owner>:tty 0620`, so one session can open a pty another session allocated: the shared-account boundary
of [ref-section-x6a9](../../CLAUDE.md#ref-section-x6a9).

`tests/integration/selinux.sh` holds the `chr_file` types an allow rule gives the domain to a reviewed table and reads
the `open`, `dontaudit` and `allowxperm` properties back from the loaded policy; `avc-testsuite.sh` section 10 drives
a pty the session allocates through its lifecycle and makes the TIOCSTI attempts from a child whose controlling terminal
it is, and `avc-denials.sh` section TTY opens a `user_devpts_t` pty the root half allocates at `0666`, so DAC permits
the open and its refusal is the policy's.

## Bring-up and enforce-verification (`selinux/avc/`)

The rule set is arrived at by observation: load permissive (`permissive ai_tools_t;` in `ai_tools.te`), exercise
the surface, fold the logged denials in, then remove that line. Two harnesses drive it, each **split into an agent half
and a root half**, because the agent exercises the surface but cannot read `/var/log/audit`, and root reads the log
but does not run in `ai_tools_t`.

`avc-testsuite.sh` (agent) exercises what the agent needs and writes a start marker; `avc-analyze.sh` (root) reads
that marker so `ausearch -ts` starts at the right instant, and sorts each denial into **NEW**, **EXPECTED BOUNDARY** (an
access the policy refuses on purpose — `dontaudit`'d by section (4), or left visible by section (6) as a breach
attempt), **EXPECTED GROUP-DISABLED** (one only an optional group would allow), or **BENIGN PROBE**. Only NEW is
a candidate to fold in.

A benign probe is an access whose refusal does not change what the caller does next, and it is classified and **left
audited** rather than `dontaudit`'d. The classified probes are the login shell's `hostname_exec_t` lookup,
which `/etc/profile` answers from `uname -n` and which every agent raises; `install`(1)'s relabel of the file it just
created, which the `type_transition` has already given the type it asks for, so the copy exits 0; codex's inotify
`watch` on the account's home root (`usr_t`); Claude Code's inotify `watch` on `/etc/claude-code` and its
`managed-settings.json` (`etc_t`), which leaves an edit to managed settings to the next session start; and `emacs`(1)'s
two startup existence probes — one for `ssh` (`access(X_OK)`, which the kernel checks as `ssh_exec_t:file execute`
without the binary being run) and a read of the mail-spool symlink (`mail_spool_t:lnk_file`) — which this repository's
own comment filler raises once per file it formats. All but the emacs pair are measured at two to four records
per session start and none per command afterwards, which is what decides the treatment: section (4) silences
a **flood**, and a `dontaudit` would equally hide a later agent release making the same call in a loop. The emacs pair
scales with files formatted rather than with sessions, and neither probe is reachable from this repository's side —
`tramp` is not loaded during a fill run and `$MAIL` is unset, and both fire regardless — so there is no invocation
to change and the classification is the remedy.

**Neither is `dontaudit`'d, and the ssh one must not be.** A `dontaudit` names a type and a permission and cannot be
scoped to a command, so silencing this probe would silence *every* `ssh_exec_t:file execute` the domain ever makes —
the same lateral-movement signal `sudo_exec_t` and `semanage_exec_t` are deliberately left visible for. It would also
ship that silence to every host to quiet a condition only a development host can reach: `emacs` is a dependency
of the formatter, not of the product, and a host that only runs sessions does not have it installed. All but the first
are matched on the permission, `install`'s and `emacs`'s on the command as well, and Claude Code's on the path. **NEW is
the default bucket** — it holds every denial no classifier claims — so how narrowly a probe is matched is the whole
of what keeps a real signal out of it: a `chcon` of a project file, a `usr_t` denial of anything but `watch`, a `watch`
on `etc_t` outside `/etc/claude-code`, and, `ssh_exec_t` being a type no other classifier names, an `execute` of it
by any command other than emacs.

**The window is the analyst's to state, because the marker is the exerciser's start** — one turn into the session,
after the agent's own startup probes. Sweeping a whole session means passing `-ts` from before the launch and `-te`
after it: every agent session under the account inherits the user manager's audit session id, so `ses=` does not
separate two agents and only the window does. `ausearch` takes each end as two argv words and exits non-zero both
for a window it could not parse and for one that did not match any record, so `avc-analyze.sh` keeps its stderr
and distinguishes the two — a search that never ran would otherwise report as a policy covering everything the suite
exercised.

`avc-denials.sh` proves the inverse — that what the agent must not do is refused. Its root half brackets the probe
with `semodule -DB` … `semodule -B`, since a `dontaudit` suppresses the audit record and an empty `ausearch` result
would otherwise be indistinguishable from a probe that never ran; a trap restores dontaudit on any exit, Ctrl-C
included. The probe reads each attempt's errno rather than its exit status: only `EACCES`/`EPERM` counts as a denial,
and an attempt that failed for another reason is reported as not exercised and makes the probe exit non-zero, since
a missing tool or a refused connection says nothing about the policy. A call to a D-Bus service is the exception the bus
decides: the bus broker enforces the domain's `send_msg` and logs a refusal as `USER_AVC`, which `avc-analyze.sh` does
not search, and the tool reports it in its own words (`nmcli` prints that NetworkManager is not running), so a failed
call reads as a refusal while the service's name has an owner on the bus (`NameHasOwner`) and as an absent service while
it has none. That reading does not tell the policy's refusal from the D-Bus policy's or polkit's. A socket check makes
a real `connect(2)`, and the write checks open an existing file for append without writing or ask `access(2)`
of a directory, so a probe run against a broken boundary does not change the host. The loaded groups and the enforcement
state come from the root half, which prints them into the probe command, because the session can read neither; a failed
module-store read stops the run, and enforcement is confirmed only from a `seinfo --permissive` query that succeeded
and printed the listing it documents. The root half also prints a run id, which the probe writes into its trail with its
start time and exit status, and the run passes only on the one trail carrying that id: the audit log cannot show a probe
that never ran, or an access that succeeded.

Both agent halves **abort unless the calling process is in `ai_tools_t`**: run unconfined they log no `ai_tools_t`
denial at all, and that empty result reads as success. The procedure for running either is in `selinux/README.md` §2
and §4.

An agent half does not gate a section on whether an optional group is loaded. That fact lives in the root-only module
store, and `semodule -l` is refused in a session, so a `semodule -l` gate takes its skip branch every time the half runs
as the agent, and the section it guards never executes. Each group section exercises its path and reports the outcome:
a stable group asserts it, an experimental one reports it. bash's PATH search does not find a tool whose exec type
the policy refuses `getattr` on, a type a disabled group gates or `kmod_exec_t`: the search `stat`s each candidate,
and bash reports the refusal as `command not found`, as it does a tool that is not installed. `avc-testsuite.sh` names
both readings. `avc-denials.sh` reads a `stat` of the name in each `PATH` directory through `python3`: `EACCES` on one
is the refusal, `ENOENT` on every one an absent tool, and any other result leaves the check not exercised.

## References

- [SELinux Notebook — AV rules](https://github.com/SELinuxProject/selinux-notebook/blob/main/src/avc_rules.md) —
  `allow`, `dontaudit`, `auditallow`, `neverallow`. `dontaudit` "stops the auditing of denial messages"; it is
  the absent `allow` that denies.
- [SELinux Notebook — reference
  policy](https://github.com/SELinuxProject/selinux-notebook/blob/main/src/reference_policy.md) — the `.te`/`.if`/`.fc`
  source layout and building a module against installed policy headers.
- [Smalley, "Generalize support for NNP/nosuid SELinux domain
  transitions"](https://patchwork.kernel.org/project/selinux/patch/20170714164647.6183-1-sds@tycho.nsa.gov/) — the patch
  adding the `process2` class and its `nnp_transition`/`nosuid_transition` permissions, gated
  on the `nnp_nosuid_transition` policy capability, and the rationale: packagers were turning systemd hardening options
  off to preserve SELinux transitions, because `typebounds` for every service domain is impractical. The branch is
  `check_nnp_nosuid()` in `security/selinux/hooks.c`.
- [Moore, "Linux v4.14 Released"](https://www.paul-moore.com/blog/d/2017/11/linux_v414.html) — the kernel release
  the capability landed in.
- [Red Hat bug 1480518](https://bugzilla.redhat.com/show_bug.cgi?id=1480518) — the distro-side record: units carrying
  `NoNewPrivileges` lost their domain transitions, which is the breakage the capability was added to repair.
- [refpolicy list, "Re: nnp_transition"](https://www.spinics.net/lists/selinux-refpolicy/msg00215.html) — reference
  policy defines no `typebounds`, so the fallback path is unavailable to a refpolicy-derived base policy: enabling
  the capability is what makes NNP transitions work.
- [Walsh, "Teaching an old dog new tricks"](https://danwalsh.livejournal.com/78312.html) — `nnp_transition` in practice:
  the transition is allowed under NNP with no `typebounds` rule in place.
- [`systemd.exec(5)`](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html) — `RestrictNamespaces=`
  limits `unshare(2)`, `clone(2)` and `setns(2)`; `NoNewPrivileges=` and `PR_SET_NO_NEW_PRIVS`.
- [RHEL 9, *Using SELinux*](https://docs.redhat.com/en-us/documentation/red_hat_enterprise_linux/9/html/using_selinux/)
  — `semanage fcontext` writes the persistent rule, `restorecon` applies it; `-F` resets a customizable type a plain run
  preserves.

## How the policy ships

The policy is its own subpackage, `ai-tools-selinux`, and `ai-tools-base` **recommends** it. Three independent
properties meet at that boundary:

- **Build.** The shipped set — the core, each `stable` group, each layout module — is compiled in the spec's `%build`
  from the `.te`/`.if`/`.fc` in the source tarball, against the policy headers of the distribution the RPM is built
  on (`BuildRequires: selinux-policy-devel`), and the `%{?dist}` tag on the Release keeps each build on its own
  distribution. `selinux/policy/shipped-modules.sh` derives the set from the registry's `stability` field
  and the `selinux_layout_module` key of each integration manifest under `src/`; `%build`, `%install`, and `%files`
  (through a file list `%install` writes) read that one derivation, so promoting a group or adding a layout module edits
  the registry or a manifest and no packaging file, unless the group carries a former module, whose row the selinux
  `%post` writes out. No compiled module is tracked: `.gitignore` covers `*.pp`, `make dist` refuses a tarball carrying
  one, and `tests/unit/selinux-groups.sh` fails on a tracked one, since a tracked binary was built on some other host's
  headers and no review can read it. A source install compiles the same set from the checkout —
  `install-selinux.sh build`, which `install.sh` runs — and stages it in that same package directory. A `.pp` already
  in the checkout is read before `make` decides by mtime: `selinux-groups.lib.sh` reads the module version from its
  header and the range this host's `checkmodule -V` prints, and one outside the range (a checkout copied from a host
  on another distribution) is compiled unconditionally where the toolchain is present and refused with the toolchain
  named where it is not, so `semodule` is not handed a module it refuses; a version or a range that cannot be read
  leaves the module to `make`. Where SELinux is active and `selinux-policy-devel` is absent, `install.sh` refuses
  the SELinux step and names the package, so the absent modules are reported at install rather than met later
  as a launch the preflight refuses. The container self-tests compile in each image and assert the packaged set
  against the derivation (`rpm -qlp`), so an interface that does not resolve on a distribution fails that distribution's
  build; they do not load a module (`getenforce` is `Disabled` in a container), so a rule that fails to load is caught
  on an enforcing host only.
- **Licence.** A compiled `.pp` embeds macro expansions from the SELinux reference policy, so it is `GPL-2.0-or-later`
  while the rest of the stack is `AGPL-3.0-only`. Everything under `selinux/policy/` carries that identifier:
  the `.te`/`.if`/`.fc` sources (they call refpolicy interfaces that expand on compile) and the scripts controlling
  their compilation — the `Makefile` and `shipped-modules.sh` — which GPLv2 s.3 counts as part of the corresponding
  source. The surrounding tooling — `install-selinux.sh`, `selinux/avc/*.sh`, `selinux-groups.lib.sh` — is
  `AGPL-3.0-only`, holding no refpolicy content and loading or reading a module rather than compiling it. The subpackage
  conveys the GPL text via `%license`, and the source tarball carries `selinux/policy/` whole, which is
  the corresponding source of every `.pp` the RPM built from it conveys; `make dist` refuses a tarball without
  the policy sources.
- **Degradation.** The weak dependency is what `ai_tools_confinement__evaluate` already expects: a host without
  the subpackage has no module in the store, which is the DAC-only state and not the half-installed one: it launches
  under `AI_TOOLS_REQUIRE_SELINUX=no`, and under the requirement it refuses naming the package install. Dropping
  the policy costs confinement, and under the shipped requirement every launch.

The load and unload scriptlets live in the subpackage, with the payload, so no cross-subpackage ordering question
arises. `%post` runs `semodule -i` — into the running kernel policy, not only the module store, since the entrypoint
cannot be labelled until the module's types exist in the kernel — at the default module priority, the same slot
`install-selinux.sh` and `ai-tools-admin` address, so a host holds one copy of each module. A load that fails is
**reported with `semodule`'s own message** and the command that repeats it, rather than swallowed: every type
the entrypoint and project labels name comes from this module, so a load that did not happen surfaces later as a relabel
that cannot register its rules and a launch that fail-closes, with no message naming this as the cause. The transaction
still completes — the remedy is a re-run, not a rollback. After the module load, `%post` also labels the trees
that carry `ai_tools*` types — `restorecon` for the root-owned ones (the handback daemon among them), and the tree
walker for `/opt/ai-tools` and the clone area, whatever process of the sandbox account runs
([ref-section-e6c6](cli.rule.md#ref-section-e6c6)) — then runs `ai-tools-relabel-agent` once it has released the lock
that helper takes, since the walk does not write the hardlinked entrypoint; and, when the handback socket is already
active — an upgrade — it refreshes the live listener: `restorecon` fixes the daemon binary's on-disk label,
but the socket bound on tmpfs `/run/ai-tools` keeps its stale context and its per-connection handler keeps running
`unconfined_service_t`, so `daemon-reexec` + a socket restart re-derive the listener context from the now-correct binary
label (the same sequence `install-selinux.sh` `_relabel_runtime` runs; see [handback-bridge](handback-bridge.rule.md)).
Without it a session's `connectto` to the handback socket is denied under enforcing and every hook handback silently
no-ops. On a fresh install the socket is not up yet — `ai-tools-base` `%posttrans` starts it later, already correctly
labelled — so the refresh no-ops there. `%postun` on final erase unloads every loaded `ai_tools*` module, enumerated
rather than named: a group's `.pp` is erased with the package while the compiled module persists in the store,
and a group compiled from a source checkout was never in the rpm database at all. Ahead of the unload it drops **every
local file-context rule naming an `ai_tools` type**, by type rather than by registry, since `semodule -r` refuses while
one stands and a claimed project's rule is one; a later claim writes the rule again. Both store writes wait on a reading
of the sandbox account's sessions ([ref-section-e6c6](cli.rule.md#ref-section-e6c6)), taken under the policy-store lock
([updater](updater.rule.md)) so a session started during the wait is read: a process of the account live at the unload
would run on in a domain the policy no longer defines, so while the reading is anything but `none` the erase leaves
the policy loaded and every rule in place and prints the stop and the re-run, the direction `install-selinux.sh remove`
refuses in. On a `none` reading it first reverts each installed agent's declared paths while the policy still defines
their types (`ai_tools_relabel__unlabel_agent_paths`, as the installer's `remove` does), since the walk after the unload
does not write a hardlinked file and an entrypoint can have a second name. A dropped rule shaped like a project's is
named with the `restorecon -R` that returns its tree to the default type and not walked, since a scriptlet holds neither
the protected-paths backstop nor the literal check the installer's `remove` walks a tree under; one an earlier release
wrote raw is named for review instead. The unload is read back from the store rather than from `semodule`'s exit status,
and a store that cannot be listed is reported as that and never read as an empty one, since an empty store is
what `removed` rests on; once the read-back shows every `ai_tools` module gone, the trees the `%post` labels return
to their default types — the root-owned ones through `restorecon`, the account's through the walker while it is still
executable and through `restorecon` where the same transaction erased `ai-tools-base`. A walk that left hardlinked paths
names each with the `find` that lists its inode's names. A module left loaded, a rule semanage will not delete
and a tree the walk could not restore are each named with the command that completes the step.
`install-selinux.sh remove` takes the same steps from a checkout, refuses at either read, and exits 1 over a module left
loaded or a path the revert left on a type the policy no longer defines, an agent's config directory included.

The `%selinux_*` rpm macros are not used. `%selinux_requires` records the build host's `selinux-policy` version
as a `Requires`, which a `noarch` package cannot satisfy across both EL targets; `%selinux_modules_install`/`_uninstall`
operate at priority 200, splitting the module slot against the two source-tree tools, and the uninstall half removes
only the modules it names, which would strand any group enabled on the host.
