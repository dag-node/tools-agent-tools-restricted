---
paths:
  - "src/opt/ai-tools/agents/**"
  - "src/usr/local/libexec/ai-tools/ai-tools-chown.sh"
  - "src/usr/local/libexec/ai-tools/ai-tools-setgid.sh"
  - "src/usr/local/lib/ai-tools/skip-dirs.lib.sh"
  - "src/usr/local/lib/ai-tools/session-sweep.lib.sh"
  - "src/usr/local/lib/ai-tools/owner-only.lib.sh"
  - "src/usr/local/lib/ai-tools/control-plane.lib.sh"
  - "src/usr/local/lib/ai-tools/operator.lib.sh"
---

# Ownership handback, hooks, and sweeps

Files the agent writes are born `SANDBOX_USER`-owned. The hooks restore `<you>:SANDBOX_GROUP` ownership
through `ai-tools-chown` (via the [handback bridge](handback-bridge.rule.md)) so the operator and agent stay co-writers.

The hooks this rule states are **Claude Code's** driver for that handback, declared by its manifest as `handback=hooks`.
An agent that declares otherwise gets `ai-tools-run`'s sweep of the project at session end — same `ai-tools-chown`
boundary, per session instead of per turn (see [providers](providers.rule.md)) — and may still ship hooks of its own
beside it as the per-turn cadence, which is what codex does: its session hook runs the same sweep, and its post-tool
hook is an adapter of claude's ([agent-codex](agent-codex.rule.md)). `<you>` is the operator that **owns** the path —
the one whose allowlist covers it, which `ai-tools-chown` resolves per path via `operator.lib.sh`
(`ai_tools_operator__resolve_owner`), so on a host with several operators each project's files return to that project's
operator. Secret-named files take a different path (see [secrets](secret-handling.rule.md)).

Every hook an agent package ships parses its event JSON with `jq`, so the package `Requires: jq`. Where `jq` is absent,
a hook takes its no-op path without an error: the handback stops returning ownership, the sweeps stop running,
and the filters stop filtering. The dependency stays on the agent packages that ship hooks; base does not assume `jq`:
`session-sweep.lib.sh` calls it only under an agent's stub, and `npm-verify.lib.sh` parses the audit JSON with `node`.

Each agent's `session-hook.sh` is a stub over one base library, `/usr/local/lib/ai-tools/session-sweep.lib.sh`: it
sources the library at its installed path and calls `ai_tools_session_sweep__run` with its mode and its own directory,
so the `Stop`, `SessionStart` and `SessionEnd` passes this rule states run the same code for every agent. A library
that does not load is reported under `MSG-N6U2` and the hook exits 0 without handing any path to anyone; the tree keeps
the owners it has until the library is restored (or, for an agent declaring `handback` other than `hooks`, until
`ai-tools-run`'s session-end sweep).

## `ai-tools-chown` acts only on agent-written paths

`ai-tools-chown` acts on a path **only when it is currently `SANDBOX_USER`-owned**. Write/Edit create files and parent
dirs via atomic rename, which stamps them `SANDBOX_USER`-owned — the signal that the agent itself just wrote the path.
Any path not owned by `SANDBOX_USER` is a pre-existing user file or directory the agent could not have written; it is
left completely untouched (no re-chown, no bit-stripping, and for a secret-named path no false `breached` NOTICE
about a secret the agent never accessed).

It acts only on a regular file or directory — a symlink or a hardlinked file is refused — and applies
the `chown`/`chmod` through a pinned descriptor it re-verifies, whose kernel-reported path must equal the canonical path
it resolved (`ai_tools_safe_paths__is_pinned_fd_at_path`, [safe-paths](safe-paths.rule.md)), so a `SANDBOX_USER` swap
of the path or of one of its ancestors between validation and mutation cannot redirect root's `chown` onto a file
outside the tree. The owner check holds for the same reason: the reads made through the path string are separate lookups
a rename exchange can answer from different inodes, so the apply re-reads the owner and mode from the pinned descriptor
and refuses unless they still match. The full sequence is in `ai-tools-chown.sh`'s apply block. An open of the path
the kernel refuses root — on an enforcing host, a type the handback domain does not hold — exits 4 without writing
a line, which the daemon answers as `ERR` and every sweep counts as not handed back; the comment at that exit states
why it is silent.

## `PostToolUse` — the immediate path

`post-tool-hook.sh` serves two events, dispatched on its argument the way `session-hook.sh` dispatches its session
phases. **Both record the tool call** in the operator-readable trail — the grammar, the content bound, and why the trail
is evidence rather than proof are in [logging](logging.rule.md). The argument-less form (`Write|Edit`) additionally
performs the handback; the `record` form (`Bash`) records and stops, since a Bash-created file carries no `file_path`
and is caught by the `Stop` sweep instead. The two are declared as separate matcher groups rather than one widened
matcher for a reason that belongs to the upgrade path; see [claude-settings](claude-settings.rule.md).

A `PostToolUse` hook (`post-tool-hook.sh`, declared in `settings.json`) calls `ai-tools-handback-client CHOWN <file>`
to restore `<you>:SANDBOX_GROUP` and strip world bits, inside allowlisted paths only (never on `!`-excluded paths). It
also walks the written file's parent directories and hands each back (world bits stripped, group `rwx` kept so the agent
keeps writing into a dir it made) — but **only** for directories the agent created (currently `SANDBOX_USER`-owned):
the walk stops at the first pre-existing user-owned dir, and `ai-tools-chown` independently refuses any
non-`SANDBOX_USER` directory, so it never grants the agent group access to a dir it did not already own.

Claude Code does not pass a hook's stderr to the model at exit 0, so the hook keeps what the client relays
from the helper and, when a relayed line is a message code, replies with those lines as `additionalContext` beside
the tool result and the first of them as `systemMessage`; that reply is the route the secret-file NOTICE takes
into the session. Codex's adapter keeps the stderr relay alone until a reply shape is measured on a codex release.

`PostToolUse` is the only path that quarantines a secret the instant it is written. It fires only for `Write`/`Edit`,
so files the agent creates via the `Bash` tool (build output, codegen, `mv`, redirects) carry no `file_path` and are
caught by the `Stop` and `SessionStart` sweeps instead.

## `Stop` — the per-turn catch-all sweep

A `Stop` hook (`session-hook.sh`) closes the `Bash`-tool gap: at each turn's end it reads `.cwd`, finds
the `SANDBOX_USER`-owned paths under it (heavy trees like `.git`/`node_modules` skipped) and hands each
to `ai-tools-chown`. The walk is bounded by a timestamp marker on status-change time (`find -cnewer`): a rename
and an `mv` from another filesystem keep a file's mtime and set its ctime, so a file the agent moved into the tree is
selected though its contents are older than the marker. A directory moved in takes a new ctime and its descendants keep
theirs, so each directory a bounded pass selects is walked once more without the bound, under the same skip expression,
and each path is offered once. Running at turn end rather than per-Bash-call means handing a file back (world stripped)
cannot break an in-progress in-place Bash edit.

On an ordinary file `ai-tools-chown` strips the world bits and, keyed on the *owner*-execute bit (the only exec bit git
records), a stray group/mask **execute** that Claude Code's Write tool leaves on a data file — a data file drops
to group `rw` (`-rw-rw----+`), a genuine script (owner `rwx`) keeps group `r-x` (`750`). It removes execute only, not
read or write, so on an ACL'd file the mask stays `rw` and the agent can still edit the file the next turn. Left
unstripped, that mask-execute becomes a real group-execute bit when the tree is archived (`tar`/`zip` store `st_mode`,
whose group bits are the mask) and extracted without ACLs — which is why unclaim strips it the same way (see
[cli](cli.rule.md)).

### Listing the agent's session footprint

A useful side effect falls out of the born-`SANDBOX_USER`-owned + handback model: the `SessionStart` pass restores every
non-skipped project file to the operator, and thereafter each file the agent writes is born `SANDBOX_USER`-owned until
a sweep hands it back. So among the non-skipped files, *owned by `SANDBOX_USER`* means *touched since the last handback*
— the agent's current, not-yet-reconciled footprint. Reusing the same skip set keeps the heavy trees (agent-owned
from before) out of the result:

```
find <project> <skip-expr> -prune -o -user SANDBOX_USER -print
```

This one `find` shows the operator (or the agent) what the agent changed this session, distinct from `git status`
in that it also surfaces untracked and `.gitignore`d writes.

## `SessionStart` — the unbounded recovery pass

The `Stop` sweep is bounded by a global (not per-project) timestamp marker, so it can miss paths left by a session
that exited before its `Stop` hook ran (`kill -9`, crash, closed terminal), and miss older paths when the working
project changes. A `SessionStart` hook runs `session-hook.sh` with the `session-start` argument to close that gap:
on `source` `startup`/`resume` (a freshly started process, the only case that can follow an interrupted session) it does
one **unbounded** pass — every `SANDBOX_USER`-owned path under `.cwd`, ignoring the marker — then resets the marker
so this session's `Stop` sweeps bound from session start. `clear`/`compact` stay within a live process whose `Stop`
sweeps already cover the tree, so they are a no-op.

Like every sweep, it acts only on `SANDBOX_USER`-owned paths, and `ai-tools-chown` re-validates each
against the allowlist, so it reclaims agent files to `<you>:SANDBOX_GROUP` and never claims a user-owned file.

### `.git` reclaim

Every sweep skips the project's own `.git` directory, by its path whatever the skip list holds, so `SANDBOX_USER`-owned
objects the agent writes there via `git commit` (a `Bash`-tool action with no `file_path`, so no `PostToolUse` handback)
stay agent-owned; a worktree's or a submodule's `.git` pointer file is swept like any other file. **Access** to those
objects is carried by the `user:<operator>` ACL (`ai-tools-setfacl --with-git`): a `<you>` out of `SANDBOX_GROUP` reads
and repacks those objects through the named entry regardless of who owns them, timing-independently. The reclaim is
the **ownership** companion to that ACL: it descends the otherwise-skipped `.git` of `.cwd` and hands each
`SANDBOX_USER`-owned path to `ai-tools-chown` (same allowlist + exclusion + secret re-validation as any sweep),
so `.git` ownership converges to `<you>:SANDBOX_GROUP` — consistent with the work tree, and so the operator's access
survives an ACL-unaware copy (an `rsync`/`tar` that drops ACLs preserves owner). It runs on the once-per-session
`session-start` pass (which also covers a killed prior session's leftovers) and the `session-end` pass (graceful-exit
convergence), never the per-turn `Stop` sweep, so it never flips ownership mid-turn under a live `git` command.
The other skipped trees (`node_modules`, `.venv`, …) stay agent-owned, which is safe as an ownership outcome — the files
are world-readable, so the owner field does not decide access to them, and the tree is regenerable. That is a claim
about ownership alone: no sweep inspects what a tree holds. The operator's on-demand counterpart is
`atr projects handback [--full]` (the `ai-tools-reclaim` helper, which walks a project and delegates to the same
`ai-tools-chown`; see [cli](cli.rule.md)) — e.g. before a backup, with `--full` to include the skipped heavy trees.

### Clean-exit marker

Whether a session was interrupted is read from a clean-exit marker (`.session-active`, beside the hook in that agent's
config directory): the `session-start` pass writes it (recording `.cwd`), and a `SessionEnd` hook (`session-hook.sh`
with the `session-end` argument) removes it on graceful exit and runs the [`.git` reclaim](#git-reclaim) for `.cwd`.
A marker that survives into the next `session-start` means the previous session was killed before its `SessionEnd` ran.
That signal **widens** the `.git` reclaim to also cover the killed session's recorded `.cwd` — which may be a different
project than the new session's — and selects the interrupted-session NOTICE wording.

**The line in that marker is agent-written, and it is read through one predicate.** The file sits in the agent's
group-writable config directory, so its contents are the session's to choose; `_ai_tools_session_sweep__read_prior_cwd`
accepts the line only as an existing directory named by an absolute path, and a line failing that is logged and costs
the cross-project reclaim rather than aiming a walk at something that is not a project (`ai-tools-chown` re-validates
every path it is offered regardless). What the NOTICE relays is narrower still: it names *a prior session's project*
without printing that path, since under one shared config directory the project may be another operator's, and the path
an operator needs is in journald already. The path it does carry — this session's own project, from the hook payload —
goes through `ai_tools_log__sanitize`, so a crafted directory name cannot put an escape sequence into the model's
context or onto the terminal. A gracefully-exited session clears its marker and reclaims its `.git` at `session-end`;
the cross-project pointer is needed only for a kill. Every reclaim is logged to journald (the audit trail), but only
the **interrupted** case is also surfaced as a `SessionStart` `additionalContext` NOTICE — the only actionable one,
since a killed prior session can leave cross-project mixed ownership the agent should relay,
with `atr projects handback <project>` as the manual reconcile ([cli](cli.rule.md)), which resolves the owner per path.
The command sits on its own line, outside the frame, with the path in bash's `%q` encoding, so it pastes as the same
path. The encoding runs under the C locale, so the line is printable ASCII whatever locale the session inherited,
and a Unicode control in the name reaches the model as its escape. The routine post-git-activity reclaim runs on nearly
every `session-start` and has already repaired ownership, so it stays journald-only: injecting it would force a TUI
re-render that clobbers claude's startup banner with a line the user cannot act on. The surfaced NOTICE is framed
through `msg.lib.sh` (see [messaging](messaging.rule.md)).

Every pass checks the handback socket before acting, since a socket that is down fails every `CHOWN` and a count
of attempts would then report work that did not happen. So the sweeps and the reclaim count **confirmed** handbacks
(client exit 0), not attempts; `ai-tools-run`'s session-end sweep counts one step further in, by **owner change**,
because `ai-tools-chown` exits 0 both for a path it handed back and for one it deliberately left alone (an excluded
path, a hardlinked file, a secret-named one it quarantined elsewhere) — the walk selected `SANDBOX_USER`-owned paths,
so a path no longer owned by that account is one the call changed, and the paths left as they were are reported beside
the handbacks rather than folded into them. A down socket makes each pass skip its walk and log that the paths stay
`SANDBOX_USER`-owned, naming the reclaim command; the work-tree pass leaves the sweep marker where it was,
and the `session-start` pass also counts the stranded `.git` paths. A call that fails on a walk that ran is logged
and does not hold the marker, since a path the helper refuses for good would pin it; the path stays `SANDBOX_USER`-owned
for the next `session-start` pass. The `session-start` pass — the one the operator reads — surfaces a distinct
`SessionStart` NOTICE naming the fix (`systemctl enable --now ai-tools-handback.socket`, then
`atr projects handback <project>`) whenever agent-owned `.git` paths are stranded, instead of the "reclaimed N" wording.
`ai-tools-run`'s launch-time preflight is the front-line detector for the same condition (see [launch](launch.rule.md),
[handback-bridge](handback-bridge.rule.md)).

## Setgid normalization <a id="ref-section-y9z4"></a>

The same `SessionStart` pass normalizes the project's setgid bit via the root helper `ai-tools-setgid`
(allowlist-validated, idempotent): every project directory is set group `SANDBOX_GROUP` with `g+s`, so a file
the operator creates there is born in group `SANDBOX_GROUP` and the agent can read/write it — **without the operator
being a member of `SANDBOX_GROUP`**. That keeps the operator out of `SANDBOX_GROUP` entirely (defense in depth: home-dir
configs stay unreachable from `SANDBOX_GROUP`) while project-file collaboration works. Like the claim-side ACL
and unclaim helpers, it resolves the project's owning operator (`ai_tools_operator__resolve_owner`) and acts **only**
on dirs that operator or the sandbox account holds — a dir held by any third party (root, another developer) is left
untouched, so normalization never pulls a foreign-held dir into the agent's group.

**That skip is counted and reported, never silent.** It is the one skip that can leave a claim granting the agent *no
access at all* while every other step succeeds, so each walk (`ai-tools-setgid`, `ai-tools-setfacl`) counts the paths
its owner guard declined and closes with the count on stderr, the **project root** called out on its own — every
directory under an unreachable root inherits neither the group nor the ACL, so that case is the whole outcome
of the claim rather than one skipped path. The CLI's front line for the same condition is `require_claimable_owner`,
which refuses such a claim before its first registry write (see [cli](cli.rule.md)).

An **owner-only** directory (`0600`/`0700`) is left out of the normalization too, and its subtree with it: that mode is
the operator's standing seal, and this pass honours it exactly as `ai-tools-setfacl` does. It *strips* the sandbox
residue such a directory carries rather than normalizing it, since the mode masks that residue instead of removing it.
`owner-only.lib.sh` defines what counts as residue and carries the strip; the seal itself is
[secrets](secret-handling.rule.md). Heavy/transient trees (`.git`, `node_modules`, `.venv`, `__pycache__`, `packages`)
are skipped, and the project's own `.git` directory is pruned by name besides, whatever the list holds, since sharing it
is `ai-tools-setfacl --with-git`'s alone, while a worktree's or a submodule's `.git` pointer file takes the project ACL
like any other file; that skip list is shared with the sweep (`ai-tools-lockdown` does not read it, since it covers
what a claim exposes, [secrets](secret-handling.rule.md)), via `/usr/local/lib/ai-tools/skip-dirs.lib.sh` (the
authoritative reference), which groups the names into categories (VCS, package, artifact, cache) an operator can
override per category in `operator.conf` — read through the shared `KEY=value` grammar in `conf.lib.sh`, so a category
list separates on commas or whitespace with optional quotes, and a **present** key replaces that category's default
while an absent one leaves it standing (see [providers](providers.rule.md)) — and combines per consumer. The artifact
category ships empty — `bin`/`obj`-style build-output names double as source dirs in many codebases, so skipping them is
a per-host perf opt-in (`SKIP_ARTIFACT_DIRS="bin obj"`), with root-relative exemptions for same-named source dirs
(`SKIP_ARTIFACT_DIRS_EXCLUDED_PATHS_RELATIVE`; every walk passes its root to the selector). "Skip" means omitted
from the walk, not hidden from the agent — a skipped tree's files stay agent-owned. A Stop sweep that hands back
an unusually large batch logs a journald hint naming the artifact opt-in.

Setgid handles group *ownership* inheritance; a POSIX ACL handles *permission* inheritance in both directions. The root
helper `ai-tools-setfacl` (run at project claim, see [cli](cli.rule.md)) applies a **default** ACL
`user:<operator>:rwx,g:SANDBOX_GROUP:rwx,o::-` to every project directory, plus the matching **access** ACL on existing
entries. The group grant is the AGENT's access: a file the operator's `git checkout`/`merge` writes under a restrictive
umask is born group-accessible, others-denied independent of that umask. The `user:<operator>` grant is the mirror —
the OPERATOR's umask-independent access to AGENT-written files — so the operator co-writes the tree, and reads
agent-written `.git` objects, **without joining `SANDBOX_GROUP` and without waiting on the ownership handback**; it is
the access counterpart to setgid's `operator→agent` group grant. The named entry governs agent-owned files and yields
to the owner entry on operator-owned ones. The helper shares the allowlist/exclusion/secret-skip/skip-list rules
with the setgid pass, so secret-named and `!`-excluded paths receive neither grant. The mask decides what each grant
gives in effect, the way it does on a path created later under the default ACL: `ai-tools-setfacl` writes it explicitly
under `setfacl -n`, copying the owner's permissions on the path (`ai_tools_project_permissions__get_owner_permissions`),
so the agent gets what the owner has and a read-only file stays read-only to it. A recalculation would take the union
of the group-class entries, and a file created under a default ACL inherits those with `x` (the clone area's
`group:ai-ops` among them), so a recalculated mask would make a text file executable and a read-only one writable.
The owner's bits are the ones read, because git records the owner's execute bit and on a path carrying an ACL the group
bits of the mode are the mask. A directory's default set stays `rwx`. After the claim the group column `ls -l` shows is
what the agent's entry gives, so the owner's `chmod g+x` and `g-x` change it, and the next walk sets it from the owner's
permissions again. `other::---` is pinned explicitly rather than cloned from each directory's mode,
which on a permissive-umask directory would otherwise seed `default:other::r-x` and leak read access to every future
file.

The group grant and the mask leave a path's mode at the owner's digit repeated in the group's and `0` for other,
and an unclaim normalizes them, since the pre-claim mode is not recorded, which is why the claim's page says to back
up first. A walk is a claim that runs `ai-tools-setfacl`. The table reads left to right: the mode a path holds while
the project is claimed, what the agent may do with it, what a later walk makes of it, and what an unclaim
after that walk leaves; where an unclaim with no walk in between leaves something else, the cell says so.
An after-unclaim `750` is for a path whose own `group::` entry holds `r-x` — one created after the claim, or one
the claim found at `750` or wider — and a file the claim found as a data file does not get group execute back: `740`
there, and `745` for a `755`. The cases that do not follow from the group column are in bold.

<a id="ref-table-b5v7"></a>**A path's mode before, during and after a claim**

| The path | Mode | The agent | After a walk | After unclaim |
|---|---|---|---|---|
| found at `600`, `700`, `400` | as found: the owner-only seal ([ref-definition-e3h3](secret-handling.rule.md#ref-definition-e3h3)) | no access | as found | as found |
| found at `640`, `644`, `660`, `664`, `666`, `670` | `660` | read, write | `660` | `640` |
| found at `750`, `755`, `775`, `777` | `770` | read, write, run | `770` | `750` |
| found at `711`, `731` / `701` | `770` | read, write, run | `770` | `710` / `700` |
| found at `620`, `604` | `660` | read, write | `660` | `600` |
| found at `444` / `555` | `440` / `550` | read / read, run | `440` / `550` | `440` / `550` |
| created later in an editor, or checked out by git as `100644` | `660` | read, write | `660` | `640` |
| **created `0644` by a program** (`install -m 644`), the agent's included | `640` | **read only, its own output included** | **`660`, read, write** | `640` |
| checked out by git as `100755` | `770` | read, write, run | `770` | `750` |
| **created `0755` by a program**, a build's output, the agent's included | `750` | **read, run, no write** | `770` | `750` |
| **a script the agent makes executable in the same command** | `770` | read, write, run; **the owner can run it too** | `770` | `750` |
| the owner's `chmod ug+x` | `770` | read, write, run | `770` | `750` |
| **the owner's `chmod g-x`** on a `770` file | `760` | read, write | **`770`, the agent runs it again** | `750`; **`740` with no walk** |
| the owner's `chmod ug-x` | `660` | read, write | `660` | `640` |
| **the owner's `chmod g+x`** on a file the owner cannot run | `670` | **read, write, run: the one way the agent runs a file the owner cannot** | **`660`, no run: a walk follows the owner's execute bit** | `640` |
| the owner's `chmod a-w` | `440` | read; **it can still replace the file while it can write the directory** | `440` | `440` |
| **the owner's `chmod g-w`** | `640` | read | **`660`, the agent writes again** | `640` |
| **the owner's `chmod a-w` on the files and `chmod +t` on their directory** | `440` files, `3770` directory | reads them and adds files of its own; **cannot write, rename or delete the owner's, nor rename or delete its own once they are handed back**, and still writes a file whose group column holds `w` | kept | `440` files, `1750` directory: group write and setgid go, the sticky bit stays |
| the owner's `chmod 600`, or `chmod 700` on a directory | `600` / `700` | no access | `600` / `700` | `600` / `700` |
| the owner's `chmod 770` / `chmod 660` | as set | read, write (and run) | as set | `750` / `640` |
| **the owner's `chmod 750`** | `750` | **read, run, no write** | `770` | `750` |
| **the owner's `chmod 755`** | `755` | **read, run, no write** | `770` | `750`; **`755` with no walk: the file keeps its other bits, and the project's directories, at `other::---`, keep other accounts from reaching it** |
| **the owner's `chmod 644`** | `644` | **read only** | `660` | `640`; **`644` with no walk** |

An unclaim gives the group the read and execute of the path's own `group::` entry that the mask leaves it, since
`setfacl -b` keeps the entry under the mask, without write, and without execute where the owner has none: for a path
that existed before the claim that entry holds its group bits from then, and for a path created later the default its
directory held, `r-x` under a `750` project directory. The mask hides the entry from `ls -l` while the project is
claimed. The handback does not change this table for a file the operator owns. On an agent-written file it removes
the group's `x` when the owner has none, and the other bits, then gives the file to the operator, so the file keeps
the mode it was created with otherwise.

World access goes at claim time and does not come back: the claim pins `other::---`, so `644` becomes `660` at once
and the unclaim drops group write and leaves `640`. `ls -l` shows the ACL **mask** in the group column, so effective
access is read with `getfacl -e`.

`.git` is the one skipped tree both parties commit into. The per-session passes leave it alone for cost, so the agent's
own `.git` writes are reclaimed by the [`.git` reclaim](#git-reclaim); the operator's `.git` writes — born
in the operator's primary group (e.g. `<you>:<you>`) and unreadable to the agent once `<you>` is not a `SANDBOX_GROUP`
member — are handled at claim instead. `ai-tools-setfacl --with-git` normalizes `.git` once: group `SANDBOX_GROUP` +
setgid on its dirs and the same default+access group ACL, so later operator commits are born agent- accessible.
The claim CLI asks before applying (default yes; see [cli](cli.rule.md)) and points to the sandbox-clone model when git
history should stay out of the agent's reach. The two mechanisms together keep `.git` uniformly `<you>:SANDBOX_GROUP`,
and the same secret-name and `!`-exclusion skips apply, so a credential committed into `.git` is never ACL'd. Unclaim
reverses this symmetrically: `ai-tools-unclaim` reverts `.git` in its own pass (regroup to the target group, clear
the agent + default ACL, drop group write, drop a stray group execute on a data file, clear dir setgid), so the agent
loses history access along with the rest of the tree (see [cli](cli.rule.md)).

## Control-plane file integrity (the agent config dirs, `bin/`)

The files that drive the sandbox's own enforcement — `settings.json` (declares the hooks), `post-tool-hook.sh`,
`session-hook.sh` and `filter-hook.sh` (the hook bodies), `bin/nvm-update.sh` (the updater), and `bin/ai-tools-run` (the
service shim) — are not writable by the agent, so it cannot disable its own handback, secret-quarantine, or confinement
guardrails. They are owned `root:SANDBOX_GROUP` (group read/exec, no group write), **not** `SANDBOX_USER:SANDBOX_GROUP`
— and not any operator, so no single operator can rewrite a guardrail either; only root owns the control plane.

Ownership alone is insufficient: an agent's config directory is group-writable by `SANDBOX_GROUP` (claude writes
`sessions/`, `history.jsonl`, etc. there), and a group-writer can `unlink`+recreate any file in a dir it can write,
regardless of the file's owner. So every agent config directory is owned `root:SANDBOX_GROUP` with **setgid + sticky**
(`CP_AGENT_CONFIG_MODE`): the agent stays a group-writer for its own state, but the sticky bit forbids
deleting/replacing files it does not own, and since it is not the dir owner it cannot bypass that. setgid keeps new
entries in group `SANDBOX_GROUP`. Sticky is wanted here precisely because the agent never legitimately re-edits these
files — the inverse of the project-dir reasoning in [secrets](secret-handling.rule.md).

`/opt/ai-tools/bin` is locked harder: owned `root:SANDBOX_GROUP` at `CP_DIR_MODES[bin]`, not group-writable.
`SANDBOX_USER` gets group `r-x` — enough to execute `nvm-update.sh` and resolve the `claude` symlink — but no write,
and it is not the dir owner, so it cannot edit `nvm-update.sh` in place, `unlink`/replace it, or swap the symlink.
The `o+x` search bit is the one concession: it lets an operator `readlink` a known `bin/<launcher>` path without listing
or writing the directory. No sticky bit is needed because no path here is group-writable; only root can change it.
Repointing a launcher symlink at a new toolchain version is delegated to the `ai-tools-launcher-symlink` root helper
(see [updater](updater.rule.md)).

### The sandbox account's systemd unit search path

`$XDG_DATA_HOME/systemd/user` is a unit search path of the account's own `systemd --user` manager, which runs
unconfined, so a unit a session placed there would run without any property `ai-tools-run` sets on a session unit. Root
owns every directory on the way to it (`CP_UNIT_SEARCH_PATH_CHAIN`, `CP_UNIT_SEARCH_PATH_MODES`
in `control-plane.lib.sh`), the parents included: a same-directory rename needs write on the parent alone,
so a root-owned leaf under an account-owned parent could be renamed aside and replaced. `.local` and `.local/share` take
the setgid+sticky shape of an agent config directory, so the account keeps its own XDG entries there. The timer-stamp
directory at the end stays the account's, because its manager writes the `Persistent=` stamps; DAC cannot close it,
and the SELinux type on the path does ([confinement](confinement.rule.md)).

Each directory of the chain is a row of the installed layout, so the layout reconcile brings it to its mode wherever
the reconcile runs, and a symlink on the chain is refused with the rows under it unread ([layout](layout.rule.md) states
the callers and the pinned apply). An unexpected entry under `.local/share/systemd` is not a row:
`ai-tools-admin status` names it and leaves it in place for the operator ([cli](cli.rule.md)).

A root writer that replaces a control-plane file by rename — `git config --file` writes `<path>.lock` and renames it
over the path — leaves a new inode born with root's group and umask and the type of its parent directory rather than
the one the policy's file context gives the path, which the installed layout reports as label drift until the next
reconcile. `ai_tools_control_plane__restore_file_attributes` restores the owner, mode and label after such a write,
by path, which is sound only while no component of the path is the sandbox account's to rename: a file directly
under `/opt/ai-tools`, whose mode does not carry group write. A file under a directory the account can write takes
the layout reconcile's pinned apply instead ([layout](layout.rule.md)).

The control-plane modes are single-sourced as constants in `/usr/local/lib/ai-tools/control-plane.lib.sh`
(`CP_HOME_MODE`, `CP_DIR_MODES` for the base-owned `bin`, and `CP_AGENT_CONFIG_MODE` for every agent's config
directory), which `install.sh`, the RPM `%files` and the layout table's rows all apply; cite the constants rather than
re-stating the octal so the modes stay defined in one place. The layout reconcile restores a control-plane file to its
row ([layout](layout.rule.md)).

**Which directory that is belongs to the agent, not the base.** Its name comes from the agent manifest's `config_dir`,
its files (`settings.json`, the hooks) are shipped by that agent's package, and its SELinux label is applied
from the same manifest — so a second agent brings its own control-plane directory instead of sharing this one,
and the base names none of them (see [providers](providers.rule.md)). For the same reason each agent's `session-hook.sh`
passes its own directory to the session sweep library, which keeps the state files (`.sweep-marker`, `.session-active`)
there.
