# SPDX-FileCopyrightText: 2026 Ondřej Nedomlel <tools@dagnodes.org>
# SPDX-License-Identifier: MIT
Name:           ai-tools
# Single source of truth for the version: packaging/VERSION (the Makefile reads the same
# file), so a release bump touches one place. Parsing this spec requires _sourcedir to
# point at packaging/ -- the Makefile's rpm/srpm targets pass `--define "_sourcedir ..."`
# for that reason; a bare parse (rpmlint, IDE tooling) without it yields an empty Version.
Version:        %(cat %{_sourcedir}/VERSION)
# Plain "1" for a final vX.Y.Z release; the Makefile's RPM_RELEASE overrides it to a
# dev/snapshot string (e.g. "0.42.gitabcdef1") or an rc prerelease ("0.rc1"). The leading
# "0." on a dev Release is the Fedora pre-release convention: rpm's version comparison
# then always ranks a real release (Release starts at plain "1") over any dev snapshot
# that preceded it, and ranks newer dev snapshots over older ones as the counter climbs.
Release:        %{!?rpm_release:1}%{?rpm_release}%{?dist}
Summary:        Run Claude Code as a sandboxed system user (metapackage)

License:        AGPL-3.0-only
URL:            https://github.com/dagnodes/tools-agent-tools-restricted
Source0:        %{name}-%{version}.tar.gz
Source1:        %{name}.sysusers
Source2:        VERSION

BuildArch:      noarch
BuildRequires:  systemd-rpm-macros
# The SELinux policy modules are compiled in %%build, from the .te/.if/.fc in the tarball, against
# the BUILDING distribution's policy headers: a module compiled on one release's headers is not
# known to load on another, and a .pp is a binary no review can read, so none is committed or
# carried in the source. The %%{?dist} tag on the Release keeps each distribution's build on its
# own hosts. make drives the refpolicy Makefile; policycoreutils supplies semodule_package.
BuildRequires:  selinux-policy-devel
BuildRequires:  policycoreutils
BuildRequires:  make
# %%build rewrites the installed documentation's links into the source tree (packaging/rewrite-doc-links.py).
BuildRequires:  python3

# Shell/Python scripts only: no ELF, so suppress the debuginfo subpackage and the
# binary build-root policy steps (ldconfig/strip) that do not apply to a noarch package.
%global debug_package %{nil}
%global __brp_ldconfig %{nil}
%global __brp_strip %{nil}
%global __brp_strip_static_archive %{nil}
%global __brp_strip_comment_note %{nil}

# Install paths are LITERAL /usr/local/* (not %%{_sbindir}/%%{_bindir}/%%{_libdir}): the
# sandbox hardcodes these exact paths in the SELinux file-contexts, the CLI's helper lookups,
# the hooks' handback-client path, and sudoers, so the package must place files there.
%global ai_libexecdir /usr/local/libexec/ai-tools
%global ai_bindir  /usr/local/bin
%global ai_mandir  /usr/local/share/man
%global ai_libdir  /usr/local/lib/ai-tools
%global ai_bashcompdir /usr/local/share/bash-completion/completions

# Every scriptlet body, comments included, passes through RPM's macro expansion before the shell
# reads it: a doubled percent reaches the shell as one, and a percent directly ahead of an opening
# parenthesis runs what the parentheses hold as a command while the spec is parsed. A shell
# parameter expansion in a scriptlet therefore writes each of its percents twice: four for the
# shell's longest-suffix removal, two for the shortest. tests/unit/spec-scriptlets.sh reads
# the parsed spec.

# Metapackage: pulls the whole stack. ai-tools-base is the mandatory foundation; the
# ai-tools-agents and ai-tools-integration umbrellas are weak (Recommends), so a default
# dnf install pulls them while `--setopt=install_weak_deps=0` yields base alone. The real
# content is in the subpackages.
Requires:       ai-tools-base = %{version}-%{release}
Recommends:     ai-tools-agents = %{version}-%{release}
Recommends:     ai-tools-integration = %{version}-%{release}

%description
Run Anthropic's Claude Code (and other npm-packaged AI tools) as a dedicated,
locked-down system user instead of your own login account. This metapackage
installs the full stack: the ai-tools-base sandbox account and ownership
machinery, the ai-tools-integration toolchain layer (nvm-managed Node and other
host-toolchain integrations), and the ai-tools-agents provider layer (Claude
Code). Both umbrellas are weakly pulled, so an install can drop either.

# ─────────────────────────────────────────────────────────────────────────────
%package -n ai-tools-base
Summary:        Sandboxed-user umbrella for AI coding tools (account, CLI, ownership bridge)
Requires(pre):  shadow-utils
Requires(pre):  systemd
# The %%pre reads the names atr takes through zcat, sed and readlink before this package's files are placed, and
# Requires(pre) orders the packages carrying them ahead of it in one transaction.
Requires(pre):  coreutils
Requires(pre):  gzip
Requires(pre):  sed
Requires:       systemd
Requires:       sudo
Requires:       acl
Requires:       python3
Requires:       coreutils
Requires:       policycoreutils
# gnupg2 provides gpgv, the verify-only half assets-verify.lib.sh checks a set's SHA256SUMS.asc with; without it every
# set is unverified and none links, the fail-closed direction, so the dependency is base's and not an agent package's.
Requires:       gnupg2
# Weak, not hard: without the policy the sandbox runs in a documented DAC-only mode rather than
# failing. ai_tools_confinement__evaluate returns "ok" when the module is ABSENT (an intentional
# DAC-only deployment) and fails closed only when it is present-but-inactive, so dropping this
# subpackage degrades confinement without bricking a launch. Also a licence boundary: the policy
# is the one GPL payload in the stack (see its %%description), and a weak dep keeps it separable.
Recommends:     ai-tools-selinux = %{version}-%{release}
# The writing standard, the engineering and governance skills and the reference-docs subagent are the asset set
# core's: a fresh install pulls the set, and an upgrade, which does not add a weak dependency, is told to install and
# enable it by %%post and by `atr admin status`.
Recommends:     ai-tools-assets-sets-core

%description -n ai-tools-base
The provider-agnostic base layer: the ai-tools system account, the ai-ops
operators group, the ai-tools project-lifecycle CLI, the ai-tools-admin
operator-administration command, the ownership and secret-handling root helpers,
and the handback privilege-bridge socket. The SELinux confinement domain itself
ships in ai-tools-selinux, which this package weakly recommends. Other AI-tool
packages build on this layer.

# ─────────────────────────────────────────────────────────────────────────────
# The SELinux confinement policy, split out because it is the one payload in the stack the
# maintainer does not own: a compiled .pp embeds macro expansions from the SELinux reference
# policy (GPL-2.0-or-later), so it is conveyed under the GPL as its own package rather than
# relicensing the AGPL base around it. The scriptlets that load and unload the modules live
# here WITH the payload, which also removes any cross-subpackage ordering question.
#
# Scriptlet tools are named explicitly rather than via %%{?selinux_requires}: that macro bakes
# the BUILD host's selinux-policy version into a Requires (uninstallable on the older EL of a
# noarch build) and pulls policycoreutils-python-utils, which no scriptlet here uses. semodule and
# restorecon come from policycoreutils; getenforce from libselinux-utils.
%package -n ai-tools-selinux
Summary:        SELinux confinement policy for the ai-tools sandbox
License:        GPL-2.0-or-later
Requires:       ai-tools-base = %{version}-%{release}
Requires(post): policycoreutils
# The tree relabel ai-tools-base ships loads libselinux.so.1 through ctypes, which rpm's dependency generator does not
# read. Base runs DAC-only without it, and the walker exits 3 there only when a label is asked for, which the helper
# reports.
Requires:       libselinux
Requires(post): libselinux-utils
Requires(postun): policycoreutils

%description -n ai-tools-selinux
The SELinux targeted-policy module that confines a sandbox session in the
ai_tools_t domain, plus the stable optional policy groups and each
integration's layout module, every one compiled at package build against this
distribution's policy headers. Built against the SELinux reference policy and
therefore licensed GPL-2.0-or-later, unlike the rest of the stack.

Without this package the sandbox runs in a documented DAC-only mode: ownership,
group ACLs, and the no-new-privileges launch confinement all still apply, but
the kernel-enforced type transition does not.

# ─────────────────────────────────────────────────────────────────────────────
# ai-tools-integration umbrella: the host-toolchain integration layers the sandboxed agent
# builds against (nvm-managed Node today; language/runtime integrations as
# ai-tools-integration-* siblings). A thin metapackage that weakly pulls its members, so an
# integration a host cannot use, or an operator does not want, drops without breaking the stack.
%package -n ai-tools-integration
Summary:        Umbrella for the ai-tools sandbox toolchain/runtime integrations (metapackage)
Recommends:     ai-tools-integration-nodejs = %{version}-%{release}
Recommends:     ai-tools-integration-dotnet = %{version}-%{release}
Recommends:     ai-tools-integration-typesafe = %{version}-%{release}

%description -n ai-tools-integration
Metapackage grouping the ai-tools-integration-* toolchain layers the sandboxed agent builds
against. Members are weakly pulled, so a host without a given toolchain, or an operator who
does not want it, installs the umbrella without that member.

# ─────────────────────────────────────────────────────────────────────────────
%package -n ai-tools-integration-nodejs
Summary:        nvm-managed Node toolchain and updater for the ai-tools sandbox
Requires:       ai-tools-base = %{version}-%{release}
Requires:       curl
Requires:       tar
Requires:       gzip
# This package carries what ai-tools-nodejs used to. The Provides/Obsoletes pair is what makes
# dnf treat that as a RENAME and hand the shared files over in one transaction. Without it a host
# on the old name cannot resolve `dnf update` at all: the installed ai-tools-nodejs pins
# `ai-tools-base = <its own version>`, the only upgrade candidate for the base is the new version,
# and no package obsoletes the old name to break the deadlock -- so the whole transaction fails and
# the operator is pushed into a manual erase that drops their operator.conf. The bound is the
# version the rename landed in, so a future package reusing the old name is never obsoleted.
Provides:       ai-tools-nodejs = %{version}-%{release}
Obsoletes:      ai-tools-nodejs < 0.7.0-1

%description -n ai-tools-integration-nodejs
Manages the sandbox account's private nvm-managed Node toolchain: the bootstrap
command that installs nvm/Node/the agent package, the scheduled version updater,
and the symlink-repoint and post-upgrade entrypoint-relabel helpers. Node itself
is nvm-managed under /opt/ai-tools, not an RPM dependency, so the agent can
self-update it within the SELinux policy.

# ─────────────────────────────────────────────────────────────────────────────
%package -n ai-tools-integration-dotnet
Summary:        .NET (dotnet) toolchain integration for the ai-tools sandbox
Requires:       ai-tools-base = %{version}-%{release}
# No dotnet RPM dependency: this integrates a HOST-managed dotnet, detected at runtime, and is
# inert on a host without one (the session-env fragment self-gates on /usr/bin/dotnet). It is
# weakly pulled by the ai-tools-integration umbrella, so a default install carries it harmlessly.

%description -n ai-tools-integration-dotnet
Integrates a host-managed .NET toolchain into a sandbox session: a session-env fragment that
exports DOTNET_ROOT and a sandbox-writable NuGet cache when the dotnet integration is enabled
(integration-dotnet in operator.conf AI_TOOLS_INTEGRATIONS), and the `dotnet` domain of ai-tools-admin to provision that
cache and shared global tools. The .NET SDK/runtime itself is the host's RPM-managed dotnet; this
package adds no runtime and is inert until enabled on a host that has dotnet installed.

# ─────────────────────────────────────────────────────────────────────────────
%package -n ai-tools-integration-typesafe
Summary:        TypeSafe decision integration for the ai-tools sandbox
# The decide command is vendored unmodified from a signed release of dagnodes/typesafe-client-js,
# which is MIT; the fragment, manifest, credential template, man page and skill are this project's.
License:        AGPL-3.0-only AND MIT
Requires:       ai-tools-base = %{version}-%{release}
# The decide command is JavaScript the sandbox's own Node runs (the session PATH carries it), so
# the nodejs integration is a hard dependency; it imports its own modules alone, so no npm package
# is installed and the toolchain is not touched.
Requires:       ai-tools-integration-nodejs = %{version}-%{release}
# Weakly pulled by the ai-tools-integration umbrella and shipped default_enable=no: a call sends
# listing lines off the host, so a session gets it only where an operator names it.

%description -n ai-tools-integration-typesafe
Lets a sandboxed session hand a long listing (a grep, a git log, a checker's findings) to
TypeSafe's bounded classifier and get back the lines that bear on the task it states: the decide
command under /usr/local/lib/ai-tools/typesafe, its session-env fragment and manifest, the
root-owned credential file /etc/ai-tools/endpoints/typesafe.conf (shipped with the key commented),
and the ai-tools-typesafe-filter skill every enabled agent lists. Off until `integration-typesafe` is
named in operator.conf AI_TOOLS_INTEGRATIONS and the key is set.

# ─────────────────────────────────────────────────────────────────────────────
# ai-tools-agents umbrella: the AI coding agents that run confined in the sandbox. A thin
# metapackage that weakly pulls its members (Claude Code today; other providers as
# ai-tools-agents-* siblings on the same base and integration layers).
%package -n ai-tools-agents
Summary:        Umbrella for the sandboxed AI coding agents (metapackage)
Recommends:     ai-tools-agents-claude-code-restricted = %{version}-%{release}
# Weakly pulled like every other member, and every agent ships default_enable=no: installation and
# enablement are separate axes, and enablement is the gate. Installed and unnamed in
# AI_TOOLS_AGENTS, an agent is provisioned by no toolchain run and launched by no wrapper; what the
# package puts on the host is its own control plane, and `ai-tools-admin system bootstrap` asks
# which one to enable. ai-tools-integration-dotnet is pulled the same way for the same reason.
Recommends:     ai-tools-agents-codex-restricted = %{version}-%{release}

%description -n ai-tools-agents
Metapackage grouping the ai-tools-agents-* provider layers -- the AI coding agents that run
confined in the sandbox. Members are weakly pulled, so an operator installs the umbrella and
drops any agent they do not use.

# ─────────────────────────────────────────────────────────────────────────────
%package -n ai-tools-agents-claude-code-restricted
Summary:        Claude Code launch wrapper, confinement shim, and hooks for the ai-tools sandbox
Requires:       ai-tools-integration-nodejs = %{version}-%{release}
# jq is a HARD runtime dependency of all three hooks this package ships, not a convenience: each
# parses its event JSON with it. Absent, every one of them takes its `|| exit 0` path silently --
# post-tool-hook stops handing agent-written files back (they stay sandbox-owned), session-hook
# stops reclaiming .git and stops the session-end sweep, and filter-hook stops filtering. The
# first two are ownership guarantees, so this is Requires rather than Recommends.
Requires:       jq
# gnupg2 provides gpgv, the verify-only half this uses to check the vendor's signed release
# manifest before trusting the checksum it publishes for this agent's entrypoint
# (entrypoint-verify.lib.sh). Absent it, the verification degrades to "unable to verify" and the
# entrypoint is never pinned -- so like jq this is Requires, not Recommends: the declaration in
# this package's manifest is what makes the check meaningful, and shipping the declaration without
# the verifier would leave every host silently unverified.
Requires:       gnupg2
# Renamed from claude-code-restricted; see the note on ai-tools-integration-nodejs for why the
# pair is required rather than cosmetic. This one also owns the launch wrapper and the hooks, so
# without the Obsoletes an install alongside the old name is a file conflict.
Provides:       claude-code-restricted = %{version}-%{release}
Obsoletes:      claude-code-restricted < 0.7.0-1

%description -n ai-tools-agents-claude-code-restricted
The Claude Code provider layer: the `claude` launch wrapper, the agent manifest
that tells the toolchain which npm package to provision and ai-tools-run which
executable may launch, its session pins and session-env fragment, and the Claude
Code hooks that drive ownership handback and secret quarantine. Confinement
itself is the base-owned ai-tools-run shim, so a sibling ai-tools-agents-*
provider sits beside this one on the same base and integration layers.

# ─────────────────────────────────────────────────────────────────────────────
%package -n ai-tools-agents-codex-restricted
Summary:        Codex launch wrapper, managed configuration, and hooks for the ai-tools sandbox
Requires:       ai-tools-integration-nodejs = %{version}-%{release}
# jq is a HARD runtime dependency of both hooks this package ships: each parses its event JSON
# with it. Absent, both take their `|| exit 0` path silently -- the per-call handback and the
# turn-end sweep stop -- and only the shim's session-end sweep is left to converge the tree.
Requires:       jq

%description -n ai-tools-agents-codex-restricted
The Codex provider layer: the `codex` launch wrapper, the agent manifest that
tells the toolchain which npm package to provision, which executable inside it
the launcher is re-linked at, and which one ai-tools-run may launch; its
session pins; codex's two managed files under /etc/codex, which pin the
session to the host's confinement (codex adds no sandbox of its own) and declare
the ownership-handback hooks as the only hooks; and those hooks. Ships disabled
like every agent: `ai-tools-admin system bootstrap` enables the agent an
operator chooses. Confinement itself is the base-owned ai-tools-run shim, shared
with every other ai-tools-agents-* provider.

%prep
%autosetup

%build
# Substitute the constant sandbox-account tokens. The per-operator @PROJECTS_*@ tokens are
# intentionally left literal: they are resolved at runtime from /etc/ai-tools/operator.conf
# (written by ai-tools-admin), so every host ships identical files.
grep -rlZ -e '@SANDBOX_USER@' -e '@SANDBOX_GROUP@' src \
    | xargs -0 -r sed -i -e 's/@SANDBOX_USER@/ai-tools/g' -e 's/@SANDBOX_GROUP@/ai-tools/g'
# Stamp the package version into the CLI (`atr --version`).
grep -rlZ '@AI_TOOLS_VERSION@' src \
    | xargs -0 -r sed -i 's/@AI_TOOLS_VERSION@/%{version}-%{release}/g'
# Compile every shipped SELinux policy module against this distribution's policy headers (see
# the BuildRequires note). The list is derived, never spelled: selinux/policy/shipped-modules.sh prints
# the core, each STABLE group in selinux-groups.lib.sh, and the layout module each integration
# manifest under src/ declares. %%install stages and %%files ships the same list, so promoting a
# group or adding a layout module touches the registry or a manifest and no line of this spec.
make -C selinux/policy \
    $(bash selinux/policy/shipped-modules.sh src/usr/local/lib/ai-tools/integrations.d | sed 's/$/.pp/')
# The package installs docs/ and README.md alone, so each link they make into a rule, CLAUDE.md or a source file
# is rewritten to the same path at this release's tag, and an installed link reaches the version installed.
python3 -I packaging/rewrite-doc-links.py --base %{url} --version %{version} --release '%{?rpm_release}' .

%install
# The /opt control plane and the /var trees ship root:ai-tools and stay that way: root (not the
# agent) owns the locked control files while the agent reaches its state through group ai-tools.
# No step re-owns them to a person -- the operators drive the shared ai-tools account and reach
# the launcher through an o+x search bit, so the agent is never the owner of a locked dir.

# ── base: root helpers ───────────────────────────────────────────────────────
install -d -m 0750 %{buildroot}%{ai_libexecdir}
for h in ai-tools-chown ai-tools-setgid ai-tools-setfacl ai-tools-unclaim \
         ai-tools-lockdown ai-tools-relabel ai-tools-safedir ai-tools-reclaim \
         ai-tools-allowlist ai-tools-audit ai-tools-stop ai-tools-admin; do
    install -m 0750 src%{ai_libexecdir}/${h}.sh %{buildroot}%{ai_libexecdir}/${h}
done
install -m 0750 src%{ai_libexecdir}/ai-tools-handback.py %{buildroot}%{ai_libexecdir}/ai-tools-handback
install -m 0750 src%{ai_libexecdir}/ai-tools-relabel-tree.py %{buildroot}%{ai_libexecdir}/ai-tools-relabel-tree

# ai-tools-admin is typed by an administrator (documented as a bare command) and is the one
# base helper that is not daemon- or sudoers-invoked by fixed path, so it gets a symlink in
# %{_sbindir}: sudo resolves a bare command against the sudoers secure_path, which on stock
# EL is /sbin:/bin:/usr/sbin:/usr/bin and does NOT include /usr/local/sbin. The target keeps
# its canonical %{ai_libexecdir} path. Provisioning is a verb on it (`system bootstrap`) rather
# than a name of its own. Both %{_sbindir} links are relative (`ln -sr`): rpmbuild's file
# classifier resolves a link on the build host, and an absolute target there is the installed
# helper inside a root-only directory, which fails the build where ai-tools is installed.
install -d -m 0755 %{buildroot}%{_sbindir}
ln -sr %{buildroot}%{ai_libexecdir}/ai-tools-admin %{buildroot}%{_sbindir}/ai-tools-admin

# ── base: CLI + handback client ──────────────────────────────────────────────
install -d -m 0755 %{buildroot}%{ai_bindir}
install -m 0755 src%{ai_bindir}/ai-tools.sh                 %{buildroot}%{ai_bindir}/ai-tools
# atr: the short command, `atr <command>` running ai-tools and `atr admin <command>` ai-tools-admin.
install -m 0755 src%{ai_bindir}/atr.sh                      %{buildroot}%{ai_bindir}/atr
install -m 0750 src%{ai_bindir}/ai-tools-handback-client.py %{buildroot}%{ai_bindir}/ai-tools-handback-client
# The one launch wrapper every agent's command runs: each agent package ships its launcher name as
# a symlink to it, and the wrapper takes the agent from the name it was invoked as.
install -m 0755 src%{ai_bindir}/ai-tools-launch.sh          %{buildroot}%{ai_bindir}/ai-tools-launch
# ai-tools(1) man page; the man1 dir is owned by the filesystem package, so only the page
# ships. brp-compress may gzip it (hence the %%files glob).
install -d -m 0755 %{buildroot}%{ai_mandir}/man1
install -m 0644 src%{ai_mandir}/man1/ai-tools.1             %{buildroot}%{ai_mandir}/man1/ai-tools.1
# atr(1) and atr(8) are `.so` stubs for the two command pages, so `man atr` resolves without an index refresh.
install -m 0644 src%{ai_mandir}/man1/atr.1                  %{buildroot}%{ai_mandir}/man1/atr.1
# ai-tools-admin(8): section 8 because every command it documents refuses a non-root caller.
install -d -m 0755 %{buildroot}%{ai_mandir}/man8
install -m 0644 src%{ai_mandir}/man8/ai-tools-admin.8       %{buildroot}%{ai_mandir}/man8/ai-tools-admin.8
install -m 0644 src%{ai_mandir}/man8/atr.8                  %{buildroot}%{ai_mandir}/man8/atr.8
# ai-tools-operator.conf(5): the host options and the shared KEY=value grammar they are written in.
# ai-tools-providers(5): the provider manifests (agents.d, integrations.d) and their keys.
# ai-tools-project-registry(5), ai-tools-secret-patterns(5): the two files an operator's enrolment seeds, whose
# headers are written once and point here for the reference.
# ai-tools-custom-claude-endpoint.conf(5): the endpoint file's options, so its %%config(noreplace)
# template stays a pointer.
# ai-tools-records(5): the record stream a report writes for a machine consumer -- the columns, the
# byte escape, the identity recipe and the exit contract a cron job branches on.
# ai-tools-assets(5): the asset sets an agent loads -- the roots, the identifier, AI_TOOLS_ASSETS,
# each reason an enabled asset is not linked, and the binding file.
install -d -m 0755 %{buildroot}%{ai_mandir}/man5
install -m 0644 src%{ai_mandir}/man5/ai-tools-operator.conf.5               %{buildroot}%{ai_mandir}/man5/ai-tools-operator.conf.5
install -m 0644 src%{ai_mandir}/man5/ai-tools-providers.5                   %{buildroot}%{ai_mandir}/man5/ai-tools-providers.5
install -m 0644 src%{ai_mandir}/man5/ai-tools-project-registry.5            %{buildroot}%{ai_mandir}/man5/ai-tools-project-registry.5
install -m 0644 src%{ai_mandir}/man5/ai-tools-secret-patterns.5             %{buildroot}%{ai_mandir}/man5/ai-tools-secret-patterns.5
install -m 0644 src%{ai_mandir}/man5/ai-tools-custom-claude-endpoint.conf.5 %{buildroot}%{ai_mandir}/man5/ai-tools-custom-claude-endpoint.conf.5
install -m 0644 src%{ai_mandir}/man5/ai-tools-records.5                     %{buildroot}%{ai_mandir}/man5/ai-tools-records.5
install -m 0644 src%{ai_mandir}/man5/ai-tools-assets.5                      %{buildroot}%{ai_mandir}/man5/ai-tools-assets.5
# ai-tools-messages(7): every message code the tree emits, generated from the cross-reference
# index. Section 7 documents a convention rather than a command, and no EL package owns man7
# under %%{_prefix}/local, so the directory ships here.
install -d -m 0755 %{buildroot}%{ai_mandir}/man7
install -m 0644 src%{ai_mandir}/man7/ai-tools-messages.7        %{buildroot}%{ai_mandir}/man7/ai-tools-messages.7
# The CLI gets a %%{_sbindir} symlink for the OPPOSITE reason ai-tools-admin does: its
# mutating verbs must never run under sudo, and without the symlink `sudo ai-tools` dies with
# sudo's "command not found" (%%{ai_bindir} is not in secure_path) before the CLI's own
# refusal -- run as the projects user, drop the sudo -- can explain the right invocation.
# That only holds for a caller sudo will exec at all: an operator whose only grant is the
# %%ai-ops drop-in is refused by sudo first, and meets sudo's message rather than the CLI's.
# The symlink also carries the read-only reports, which the CLI now accepts as root.
ln -sr %{buildroot}%{ai_bindir}/ai-tools %{buildroot}%{_sbindir}/ai-tools
# atr takes a link so `sudo atr admin …` resolves through secure_path for a caller whose grant covers the wrapper.
ln -sr %{buildroot}%{ai_bindir}/atr %{buildroot}%{_sbindir}/atr
# The bash completion for atr, ai-tools and ai-tools-admin: bash-completion loads a file by the name of the command
# completed, so the two other names are links to the one file, which registers all three.
install -d -m 0755 %{buildroot}%{ai_bashcompdir}
install -m 0644 src%{ai_bashcompdir}/atr.sh %{buildroot}%{ai_bashcompdir}/atr
ln -s atr %{buildroot}%{ai_bashcompdir}/ai-tools
ln -s atr %{buildroot}%{ai_bashcompdir}/ai-tools-admin

# ── base: shared libraries ───────────────────────────────────────────────────
# 0751: group SANDBOX_GROUP r-x for the agent; world-execute so an operator (not a
# SANDBOX_GROUP member under multi-operator) can traverse in to source the 644
# world-readable libs by path without listing the dir. The 640 files self-protect.
install -d -m 0751 %{buildroot}%{ai_libdir}
for l in log msg conf settings-merge skip-dirs session-sweep owner-only project-permissions relabel secret-patterns operator control-plane safe-paths launch-wrapper confinement npm-verify openpgp entrypoint-verify assets-verify assets managed-assets providers ancestor-config sandbox-exec sessions toolchain cache-cleanup selinux-groups filters services path-order agent-installs records-base records-tsv layout help; do
    install -m 0644 src%{ai_libdir}/${l}.lib.sh %{buildroot}%{ai_libdir}/${l}.lib.sh
done
# Provider manifest + fragment directories (base owns the dirs; each member package ships its own
# files here): agents.d/<name>.conf and integrations.d/<name>.conf manifests, and
# session-env.d/<name>.env.sh fragments beside the per-agent <name>.pins.env.sh. providers.lib.sh
# reads the manifests to keep the toolchain and launch layers provider-agnostic; ai-tools-run
# sources the fragment of each enabled provider, agent and integration alike, and the pins of
# every enabled agent into every session.
install -d -m 0755 %{buildroot}%{ai_libdir}/agents.d
install -d -m 0755 %{buildroot}%{ai_libdir}/integrations.d
install -d -m 0755 %{buildroot}%{ai_libdir}/session-env.d
# Agent launch hooks, keyed by name the same way: launch.d/<name>.sh, which ai-tools-launch sources
# for an agent whose manifest declares launch_hook=yes, once it and this directory are root-owned.
install -d -m 0755 %{buildroot}%{ai_libdir}/launch.d
# Contributed ai-tools-admin command domains, keyed by name the same way: admin-commands.d/<name>,
# an executable ai-tools-admin execs after checking that it and this directory are root-owned and
# not group- or other-writable. Base owns the directory and does not put a file in it; each
# provider package ships the domain named for itself.
install -d -m 0755 %{buildroot}%{ai_libdir}/admin-commands.d
# Token-saving command-filter rule sets, keyed by name the same way: filters.d/<name>.rules. Base
# owns the directory and ships base.rules, the set every host gets; a package with commands of its
# own ships one beside it. An agent's filter hook reads them through filters.lib.sh.
install -d -m 0755 %{buildroot}%{ai_libdir}/filters.d
install -m 0644 src%{ai_libdir}/filters.d/base.rules %{buildroot}%{ai_libdir}/filters.d/base.rules
# Pinned release-signing keys. Base owns the directory; an agent's key, keys/<agent>.asc, belongs to
# that agent's package, the same split as agents.d, and entrypoint-verify.lib.sh verifies a release
# manifest against the key its manifest names, so the key is SHIPPED rather than fetched (a fetched
# key proves only that whoever served the manifest served the key). Base ships one key of its own:
# the dagnodes package-signing key, the key pkgs.dagnodes.org serves, as published, and beside it the
# binary keyring ai_tools_openpgp__write_binary_keyring writes from it here (its doc says why gpgv needs
# one). assets-verify.lib.sh verifies a set's SHA256SUMS.asc against the keyring a root-owned
# binding names and asserts the signer's primary against that binding, so this file alone does not
# decide what may sign a set.
install -d -m 0755 %{buildroot}%{ai_libdir}/keys
install -m 0644 src%{ai_libdir}/keys/dagnodes-package-signing.asc %{buildroot}%{ai_libdir}/keys/dagnodes-package-signing.asc
bash -c '. "$1" && ai_tools_openpgp__write_binary_keyring "$2" "$3"' _ \
    src%{ai_libdir}/openpgp.lib.sh \
    src%{ai_libdir}/keys/dagnodes-package-signing.asc \
    %{buildroot}%{ai_libdir}/keys/dagnodes-package-signing.gpg
chmod 0644 %{buildroot}%{ai_libdir}/keys/dagnodes-package-signing.gpg
# One binding per set name base ships, read by the assets resolver as KEY=value data: the set, the
# primaries that may sign it, and the keyring. Plain rpm-owned data, NOT %%config, like the keys:
# what may sign a set changes only when a signed package installs a new binding.
install -d -m 0755 %{buildroot}%{ai_libdir}/assets-bindings.d
install -m 0644 src%{ai_libdir}/assets-bindings.d/core.conf     %{buildroot}%{ai_libdir}/assets-bindings.d/core.conf
install -m 0644 src%{ai_libdir}/assets-bindings.d/ai-tools.conf %{buildroot}%{ai_libdir}/assets-bindings.d/ai-tools.conf
# The operator's bindings, for sets of other publishers; shipped empty so the directory is root's before a file lands.
install -d -m 0755 %{buildroot}%{_sysconfdir}/ai-tools/assets-bindings.d
# The shared confinement shim. Base-owned and agent-agnostic: it resolves which agent may launch
# from the manifests, so an ai-tools-agents-* package ships only its wrapper, manifest, and
# session-env fragment, and one sudoers grant serves every agent.
install -d -m 0755 %{buildroot}/opt/ai-tools/bin
install -m 0550 src/opt/ai-tools/bin/ai-tools-run.sh %{buildroot}/opt/ai-tools/bin/ai-tools-run
# PATH ordering fragment for operator shells; ai-tools-admin wires the source line into
# operator dotfiles, so no /etc/profile.d entry ships.
install -m 0644 src%{ai_libdir}/path-order.sh %{buildroot}%{ai_libdir}/path-order.sh

# ── base: handback systemd units ─────────────────────────────────────────────
install -d -m 0755 %{buildroot}%{_unitdir}
install -m 0644 src%{_unitdir}/ai-tools-handback.socket    %{buildroot}%{_unitdir}/
install -m 0644 src%{_unitdir}/ai-tools-handback@.service  %{buildroot}%{_unitdir}/
# Preset that enables the socket on install; without it the distro default leaves it disabled.
install -d -m 0755 %{buildroot}%{_presetdir}
install -m 0644 src%{_presetdir}/85-ai-tools.preset %{buildroot}%{_presetdir}/

# ── base: sysusers ───────────────────────────────────────────────────────────
install -d -m 0755 %{buildroot}%{_sysusersdir}
install -m 0644 %{SOURCE1} %{buildroot}%{_sysusersdir}/ai-tools.conf

# ── base: static %ai-ops sudoers drop-in (the @SANDBOX_*@ tokens are substituted in %build;
#    %ai-ops is literal, so the file is host-identical and ships unchanged). Packaged %config
#    (replace, not noreplace) so an upgrade always installs the shipped rule -- see %files. ──
install -d -m 0750 %{buildroot}%{_sysconfdir}/sudoers.d
install -m 0440 src%{_sysconfdir}/sudoers.d/ai-tools %{buildroot}%{_sysconfdir}/sudoers.d/ai-tools

# ── base: host-config template. The @PROJECTS_USER@ token stays literal at build (the
#    operator is a runtime identity), so stage the template with OPERATORS emptied;
#    `atr admin operators add` fills it in place. %config(noreplace) keeps the
#    operator's OPERATORS/SKIP_* edits across upgrades. ──
install -d -m 0755 %{buildroot}%{_sysconfdir}/ai-tools
sed 's/^OPERATORS=.*/OPERATORS=[]/' src%{_sysconfdir}/ai-tools/operator.conf \
    > %{buildroot}%{_sysconfdir}/ai-tools/operator.conf
chmod 0644 %{buildroot}%{_sysconfdir}/ai-tools/operator.conf

# ── ai-tools-selinux: the SELinux policy modules %%build compiled ────────────
# Staged here, shipped in the ai-tools-selinux subpackage (which also carries the load/unload
# scriptlets and the GPL licence text -- see its %%package block). The set is the one %%build
# derived -- the core, each STABLE optional group, each integration's layout module -- read again
# here and written to the file list %%files takes, so the three cannot disagree. The core loads on
# install; a group stays OFF until an operator runs `atr admin selinux groups enable <name>`,
# which semodule-loads it from this directory with no source tree and no selinux-policy-devel.
# EXPERIMENTAL groups are not on the list: they are compiled and verified from a source checkout
# (install-selinux.sh enable-group + the avc loop), and ai-tools-admin refuses to load one.
install -d -m 0755 %{buildroot}%{_datadir}/selinux/packages/ai-tools
: > selinux-files.list
for pp in $(bash selinux/policy/shipped-modules.sh src/usr/local/lib/ai-tools/integrations.d); do
    install -m 0644 selinux/policy/${pp}.pp \
        %{buildroot}%{_datadir}/selinux/packages/ai-tools/${pp}.pp
    echo "%{_datadir}/selinux/packages/ai-tools/${pp}.pp" >> selinux-files.list
done
# The interface a site module calls to make a confined login domain an operator domain
# (ipp_ai_tools_add_operator_domain). A compiled module carries the rules an interface expanded to and
# not the interface, so the .if ships on the policy devel include path, in the directory
# selinux-policy-devel reads third-party interfaces from; install-selinux.sh stages the same file.
install -D -m 0644 selinux/policy/ai_tools.if \
    %{buildroot}%{_datadir}/selinux/devel/include/distributed/ai_tools.if
echo "%{_datadir}/selinux/devel/include/distributed/ai_tools.if" >> selinux-files.list

# ── base: sandbox project workflow tree + operation-log dir ──────────────────
install -d -m 2750 %{buildroot}/var/opt/ai-tools
install -d -m 2770 %{buildroot}/var/opt/ai-tools/sandbox-projects
install -d -m 0750 %{buildroot}/var/opt/ai-tools/state
# Verified entrypoint pins, one file per agent, written by ai-tools-relabel-agent as root and read
# by the launch shim as the sandbox account. Root-owned and NOT group-writable, like its parent:
# the whole value of a pin is that the account it constrains cannot write it.
install -d -m 0755 %{buildroot}/var/opt/ai-tools/state/entrypoint-pin.d
# What the last reconciliation could do about each agent's SELinux labels -- the labelling half's
# counterpart to the pin, written by the same helper and read by `atr status`. Same
# ownership for the same reason: it reports on the sandbox account, which must not be able to
# rewrite it.
install -d -m 0755 %{buildroot}/var/opt/ai-tools/state/entrypoint-label.d
# The mark a reconciliation leaves when it REFUSED to re-record a pin: the pin beside it is then
# stale by design, and both status reports read this to say so instead of rendering that pin green.
install -d -m 0755 %{buildroot}/var/opt/ai-tools/state/entrypoint-stale.d
install -m 0640 src/var/opt/ai-tools/README.md %{buildroot}/var/opt/ai-tools/README.md
install -d -m 0700 %{buildroot}/var/log/ai-tools

# ── base: control-plane home root + bin (files added by nodejs/claude; the agent's own config
#    directory is staged in its own section). Staging modes are writable so files can be placed
#    here; the installed modes come from the file lists. ──
install -d -m 0755 %{buildroot}/opt/ai-tools
install -d -m 0755 %{buildroot}/opt/ai-tools/bin
# The shared asset roots: agent-agnostic content the base owns, symlinked into each agent's own
# directories rather than copied per agent.
install -d -m 0750 %{buildroot}/opt/ai-tools/skills
install -d -m 0750 %{buildroot}/opt/ai-tools/subagents
install -d -m 0750 %{buildroot}/opt/ai-tools/orientation
# The integration state root: each ai-tools-integration-* package creates its own directory
# under it (integrations/<name>), and one static file-context rule covers them all.
install -d -m 0750 %{buildroot}/opt/ai-tools/integrations
# Default-deny git guard for the control-plane home: ai-tools-bootstrap captures the control
# plane in a root-private git repo, and this gitignore keeps secrets and churn out of it. The
# LIVE /opt/ai-tools/.gitignore is NOT rpm-owned -- neither it nor the host-derived .gitconfig
# is listed in %files, so an erase preserves both (operator state, like .nvm and the clones).
# The canonical guard ships read-only under %{_datadir} as the reseed source; %post copies it to
# /opt/ai-tools/.gitignore, and generates .gitconfig, only when the live file is absent.
install -d -m 0755 %{buildroot}%{_datadir}/ai-tools
install -m 0644 src%{_datadir}/ai-tools/gitignore %{buildroot}%{_datadir}/ai-tools/gitignore
# The example tool-call audit rule: reference material, copied into /etc/audit/rules.d by an
# operator who wants that trail; this package does not enable it.
install -d -m 0755 %{buildroot}%{_datadir}/ai-tools/audit
install -m 0644 src%{_datadir}/ai-tools/audit/ai-tools-cmd.rules.example \
    %{buildroot}%{_datadir}/ai-tools/audit/ai-tools-cmd.rules.example
# Shipped assets: pristine copies under %{_datadir} are the reseed source (rpm-owned). The LIVE copies under
# /opt/ai-tools/<kind> are NOT rpm-owned (like .gitignore); %post seeds them when absent, so an erase or an upgrade
# preserves an operator-updated copy. The interactive version update is offered by install.sh and ai-tools-bootstrap
# (managed-assets.lib.sh, the shared seeder).
cp -rT src%{_datadir}/ai-tools/subagents %{buildroot}%{_datadir}/ai-tools/subagents
cp -rT src%{_datadir}/ai-tools/skills %{buildroot}%{_datadir}/ai-tools/skills
cp -rT src%{_datadir}/ai-tools/orientation %{buildroot}%{_datadir}/ai-tools/orientation
find %{buildroot}%{_datadir}/ai-tools/subagents %{buildroot}%{_datadir}/ai-tools/skills %{buildroot}%{_datadir}/ai-tools/orientation -type d -exec chmod 0755 {} +
find %{buildroot}%{_datadir}/ai-tools/subagents %{buildroot}%{_datadir}/ai-tools/skills %{buildroot}%{_datadir}/ai-tools/orientation -type f -exec chmod 0644 {} +

# ── integration-nodejs: toolchain helpers + updater ──────────────────────────
for h in ai-tools-launcher-symlink ai-tools-relabel-agent ai-tools-bootstrap; do
    install -m 0750 src%{ai_libexecdir}/${h}.sh %{buildroot}%{ai_libexecdir}/${h}
done
# All three are reached at their %{ai_libexecdir} paths and do not get a %{_sbindir} symlink,
# because an administrator does not type any of them: provisioning is
# `atr admin system bootstrap`, which execs the helper there.
install -m 0550 src/opt/ai-tools/bin/nvm-update.sh %{buildroot}/opt/ai-tools/bin/nvm-update.sh

# ── integration-nodejs: toolchain update units + post-upgrade relabel watcher ─
# The update service+timer run in the sandbox account's own `systemd --user instance`
# (%{_userunitdir}); the relabel .path watches the bin/claude symlink and triggers the
# root-side .service (restorecon to ai_tools_exec_t) after a Node bump.
install -d -m 0755 %{buildroot}%{_userunitdir}
install -m 0644 src%{_userunitdir}/nvm-update.service   %{buildroot}%{_userunitdir}/nvm-update.service
install -m 0644 src%{_userunitdir}/nvm-update.timer     %{buildroot}%{_userunitdir}/nvm-update.timer
install -m 0644 src%{_unitdir}/ai-tools-relabel.path    %{buildroot}%{_unitdir}/ai-tools-relabel.path
install -m 0644 src%{_unitdir}/ai-tools-relabel.service %{buildroot}%{_unitdir}/ai-tools-relabel.service

# ── integration-dotnet: session-env fragment + manifest + admin command ──────
# The .NET SDK/runtime is the host's; this ships only the sandbox-side glue. Every file drops into
# a base-owned directory: the env fragment (session-env.d), the manifest (integrations.d), and the
# command fragment carrying this package's `dotnet` domain of ai-tools-admin (admin-commands.d),
# whose basename is the domain token an administrator types.
install -m 0644 src%{ai_libdir}/session-env.d/dotnet.env.sh %{buildroot}%{ai_libdir}/session-env.d/dotnet.env.sh
install -m 0644 src%{ai_libdir}/integrations.d/dotnet.conf  %{buildroot}%{ai_libdir}/integrations.d/dotnet.conf
# Its command-filter rules (SDK verbosity), which are .NET knowledge and so ship with the .NET
# package rather than in the base's base.rules.
install -m 0644 src%{ai_libdir}/filters.d/dotnet.rules      %{buildroot}%{ai_libdir}/filters.d/dotnet.rules
install -m 0750 src%{ai_libdir}/admin-commands.d/dotnet.sh  %{buildroot}%{ai_libdir}/admin-commands.d/dotnet
# Ghost this helper's operation log alongside the base helpers' (the /var/log/ai-tools dir itself
# is base-owned), so it carries the package's context and is removed with the package.
touch %{buildroot}/var/log/ai-tools/dotnet.log

# ── integration-typesafe: the decide command + fragment + manifest + credential file ─────────
# The command is JavaScript committed under src/ with no runtime dependency, so this build copies
# files and does not run a compiler or npm. Its TypeScript source is dagnodes/typesafe-client-js,
# whose LICENSE and CHANGELOG.md are vendored beside the modules and installed with them.
# Every file under the lib directory is 0644 root:root: node reads it and does not execute it.
cp -rT src%{ai_libdir}/typesafe %{buildroot}%{ai_libdir}/typesafe
find %{buildroot}%{ai_libdir}/typesafe -type d -exec chmod 0755 {} +
find %{buildroot}%{ai_libdir}/typesafe -type f -exec chmod 0644 {} +
install -m 0644 src%{ai_libdir}/session-env.d/typesafe.env.sh %{buildroot}%{ai_libdir}/session-env.d/typesafe.env.sh
install -m 0644 src%{ai_libdir}/integrations.d/typesafe.conf  %{buildroot}%{ai_libdir}/integrations.d/typesafe.conf
# The credential file, in the endpoints directory the claude-code package also uses: 0640
# root:ai-tools like the endpoint file there, %%config(noreplace) so the operator's key survives
# an upgrade. Its reference page ships with it. The directory is created here as well, since this
# section runs before the claude-code one and a host may install this package without that agent.
install -d -m 0755 %{buildroot}%{_sysconfdir}/ai-tools/endpoints
install -m 0640 src%{_sysconfdir}/ai-tools/endpoints/typesafe.conf \
    %{buildroot}%{_sysconfdir}/ai-tools/endpoints/typesafe.conf
install -m 0644 src%{ai_mandir}/man5/ai-tools-typesafe.conf.5 %{buildroot}%{ai_mandir}/man5/ai-tools-typesafe.conf.5
# The state root the usage log lands in: agent-writable, setgid so the log is group-owned.
install -d -m 2770 %{buildroot}/opt/ai-tools/integrations/typesafe

# ── agents-claude: launch wrapper + hooks + settings ─────────────────────────
# This agent's payload lives at src/opt/ai-tools/agents/claude-code/ -- named for its MANIFEST,
# not for the .claude directory it installs into, because that destination is manifest data
# (config_dir). A second agent adds a sibling directory named for its own manifest.
# The launcher is a symlink to the base's ai-tools-launch in /usr/local/bin (Tier 1 in
# path-order.sh, wired into operator dotfiles by ai-tools-admin, so it shadows the nvm-managed
# claude on every operator's PATH); it runs as the invoking operator, gates on ai-ops membership,
# then drops to the sandbox account via sudo. The launch hook adds the custom system prompt.
ln -s %{ai_bindir}/ai-tools-launch %{buildroot}%{ai_bindir}/claude
install -m 0644 src%{ai_libdir}/launch.d/claude-code.sh %{buildroot}%{ai_libdir}/launch.d/claude-code.sh
# This agent's config directory, the one its manifest declares (config_dir=.claude).
install -d -m 0770 %{buildroot}/opt/ai-tools/.claude
install -m 0750 src/opt/ai-tools/agents/claude-code/post-tool-hook.sh %{buildroot}/opt/ai-tools/.claude/post-tool-hook.sh
install -m 0750 src/opt/ai-tools/agents/claude-code/session-hook.sh   %{buildroot}/opt/ai-tools/.claude/session-hook.sh
install -m 0750 src/opt/ai-tools/agents/claude-code/filter-hook.sh    %{buildroot}/opt/ai-tools/.claude/filter-hook.sh
install -m 0640 src/opt/ai-tools/agents/claude-code/settings.json     %{buildroot}/opt/ai-tools/.claude/settings.json
# The claude-code agent manifest: providers.lib.sh reads it so the toolchain layer installs the
# Claude npm package and symlinks the claude launcher without hardcoding either (the agents.d
# directory itself is owned by ai-tools-base).
install -m 0644 src%{ai_libdir}/agents.d/claude-code.conf  %{buildroot}%{ai_libdir}/agents.d/claude-code.conf
# The pinned Anthropic release-signing key (published at downloads.claude.ai/keys/claude-code.asc).
# Plain rpm-owned data, NOT %%config: the pin must change only when a signed package installs a new
# one, never by an edit on the host. Its fingerprint is declared in the manifest and asserted
# against gpgv's output, so this file alone does not decide what may sign a release.
install -m 0644 src%{ai_libdir}/keys/claude-code.asc %{buildroot}%{ai_libdir}/keys/claude-code.asc
# Its session pins (config dir, compile cache, in-session updater), sourced by ai-tools-run into
# every session of the account after the integrations, and its own fragment (the custom endpoint
# and prompt), sourced last and into claude-code sessions alone.
install -m 0644 src%{ai_libdir}/session-env.d/claude-code.pins.env.sh %{buildroot}%{ai_libdir}/session-env.d/claude-code.pins.env.sh
install -m 0644 src%{ai_libdir}/session-env.d/claude-code.env.sh %{buildroot}%{ai_libdir}/session-env.d/claude-code.env.sh
# Claude Code-specific resolvers (the base owns the lib directory; the agent ships these into it):
# the custom system prompt (the launch hook, operator-side) and the custom API endpoint (its own
# session-env fragment, sandbox-side). Both split their pure logic out for unit testing.
install -m 0644 src%{ai_libdir}/claude-prompt.lib.sh   %{buildroot}%{ai_libdir}/claude-prompt.lib.sh
install -m 0644 src%{ai_libdir}/claude-endpoint.lib.sh %{buildroot}%{ai_libdir}/claude-endpoint.lib.sh
# The empty default custom system prompt and the endpoints directory with its inert endpoint
# template; the operator edits each in place, both %config(noreplace) so those edits survive an
# upgrade. Both files are 0640 root:ai-tools: the sandbox account reads them (the fragment reads the
# endpoint, and the launch hook hands the prompt path to the confined binary) while neither is
# world-readable -- the endpoint holds a bearer token, and a custom prompt may be proprietary. The
# dirs stay 0755 so the launch hook can stat the prompt file as the operator.
install -d -m 0755 %{buildroot}%{_sysconfdir}/ai-tools/prompts
install -m 0640 src%{_sysconfdir}/ai-tools/prompts/claude-system-prompt.md \
    %{buildroot}%{_sysconfdir}/ai-tools/prompts/claude-system-prompt.md
install -d -m 0755 %{buildroot}%{_sysconfdir}/ai-tools/endpoints
install -m 0640 src%{_sysconfdir}/ai-tools/endpoints/custom-claude-endpoint.conf \
    %{buildroot}%{_sysconfdir}/ai-tools/endpoints/custom-claude-endpoint.conf

# ── agents-codex: launch wrapper + managed files + hooks ────────────────────
# The sibling of the claude-code layer, laid out the same way: the payload lives at
# src/opt/ai-tools/agents/codex/ (named for its manifest) and installs into the directory that
# manifest declares (config_dir=.codex). The launcher is a symlink to ai-tools-launch, and codex
# declares no launch hook.
ln -s %{ai_bindir}/ai-tools-launch %{buildroot}%{ai_bindir}/codex
install -d -m 0770 %{buildroot}/opt/ai-tools/.codex
install -m 0750 src/opt/ai-tools/agents/codex/post-tool-hook.sh %{buildroot}/opt/ai-tools/.codex/post-tool-hook.sh
install -m 0750 src/opt/ai-tools/agents/codex/session-hook.sh   %{buildroot}/opt/ai-tools/.codex/session-hook.sh
install -m 0644 src%{ai_libdir}/agents.d/codex.conf        %{buildroot}%{ai_libdir}/agents.d/codex.conf
install -m 0644 src%{ai_libdir}/session-env.d/codex.pins.env.sh %{buildroot}%{ai_libdir}/session-env.d/codex.pins.env.sh
# Codex's two managed files. Codex reads them itself from this fixed path: requirements.toml is
# what a session cannot override (the sandbox-mode pin, the approval policy, managed hooks only),
# managed_config.toml the defaults applied ahead of any user config. Both 0644 root:root -- the
# sandbox account reads them, an operator holding sudo edits them -- and %config(noreplace), so
# an edit survives an upgrade and a newer copy lands as .rpmnew (the %post says so).
install -d -m 0755 %{buildroot}%{_sysconfdir}/codex
install -m 0644 src%{_sysconfdir}/codex/requirements.toml   %{buildroot}%{_sysconfdir}/codex/requirements.toml
install -m 0644 src%{_sysconfdir}/codex/managed_config.toml %{buildroot}%{_sysconfdir}/codex/managed_config.toml
# A pristine copy of each managed file, the reference the two status reports compare the live
# %config(noreplace) file against (the manifest's managed_files key, ai-tools-providers(5)).
install -d -m 0755 %{buildroot}%{_datadir}/ai-tools/codex
install -m 0644 src%{_sysconfdir}/codex/requirements.toml   %{buildroot}%{_datadir}/ai-tools/codex/requirements.toml
install -m 0644 src%{_sysconfdir}/codex/managed_config.toml %{buildroot}%{_datadir}/ai-tools/codex/managed_config.toml

# ── base: ghost the operation logs so the package owns them with the right context ──
for f in chown setgid setfacl symlink lockdown relabel handback install; do
    touch %{buildroot}/var/log/ai-tools/${f}.log
done

# ─────────────────────────────────────────────────────────────────────────────
# Scriptlets
# ─────────────────────────────────────────────────────────────────────────────
# A scriptlet body that calls a library function first checks, with `declare -F`, that the installed library
# defines every function it calls; where one is missing it prints one line to stderr and exits 0. rpm runs a scriptlet
# from the package it belongs to, over the files on disk at that moment: in an upgrade the libraries are the new
# release's, and the old release's %%triggerin and its erase-guarded %%preun/%%postun run against them. A function
# the new release renamed is therefore a step the installed version's own scriptlet performs, named as a skip, and
# not a `command not found` followed by a fallback that blames something else. %%prep is not held to this: it calls
# this tree's own library, and a missing function there fails the build.
%pretrans -n ai-tools-base -p <lua>
-- Stop the relabel watcher, and any run it already started, for the transaction. Base's files under
-- /opt/ai-tools/bin trigger ai-tools-relabel.service (ai-tools-relabel.path watches that directory),
-- and a run inside the transaction executes the helper of one release against the libraries of
-- another. Stopping the .path does not end a run in progress, and a run still active at posttrans
-- would absorb its start, so the service is stopped with it; base's posttrans starts the watcher
-- again and runs the service once every package is placed, which completes a run cut short here.
-- Lua, since pretrans runs before any file of a fresh install exists; there the units are unknown
-- and the stop is ignored.
if posix.access("/usr/bin/systemctl", "x") then
    pcall(rpm.execute, "/usr/bin/systemctl", "stop", "ai-tools-relabel.path", "ai-tools-relabel.service")
end

%pre -n ai-tools-base
# The names the short command atr takes: rpm refuses a path another installed package owns as a transaction conflict
# before any scriptlet runs, and overwrites an unowned file at a %%files path without a word. This reads each name
# in the forms install.sh's ATR_NAMES states and exits 1 at the first entry that is in none of them, which stops rpm
# unpacking this package's files and no more: %%pretrans has already stopped ai-tools-relabel.path for the transaction,
# a package rpm ordered ahead of this one has placed its files, and %%posttrans, which starts the watcher again, does not
# run after a failed %%pre. The refusal does not start the watcher: a start here would let a run fire while rpm places
# the packages ordered after this one, the state %%pretrans stops it for. It names the check to run once the transaction
# ends, and the start of the watcher together with the relabel run %%pretrans may have cut short, which %%posttrans
# starts on a transaction that completes; ai-tools-integration-nodejs's %%posttrans starts the watcher where that
# package is in the transaction. A path another package owns has conflicted before this runs, so there is no rpm query
# here.
_atr_recovery='this refusal does not start the relabel watcher or the relabel run the transaction stopped -- once the transaction ends, check the watcher with systemctl is-active ai-tools-relabel.path, and where it should run, start both: systemctl start ai-tools-relabel.path ai-tools-relabel.service'
for _atr_path in /usr/local/bin/atr /usr/sbin/atr /usr/local/share/bash-completion/completions/atr \
          /usr/local/share/man/man1/atr.1 /usr/local/share/man/man1/atr.1.gz \
          /usr/local/share/man/man1/atr.1.bz2 /usr/local/share/man/man1/atr.1.xz /usr/local/share/man/man1/atr.1.zst \
          /usr/local/share/man/man8/atr.8 /usr/local/share/man/man8/atr.8.gz \
          /usr/local/share/man/man8/atr.8.bz2 /usr/local/share/man/man8/atr.8.xz /usr/local/share/man/man8/atr.8.zst; do
    [ -e "${_atr_path}" ] || [ -L "${_atr_path}" ] || continue
    _atr_is_ours=no _atr_tool="" _atr_text=""
    case "${_atr_path}" in
        /usr/local/bin/atr)
            if [ -f "${_atr_path}" ] && [ ! -L "${_atr_path}" ]; then
                case "$(sed -n '3{p;q}' "${_atr_path}" 2>/dev/null)" in '# /usr/local/bin/atr --'*) _atr_is_ours=yes ;; esac
            fi ;;
        /usr/local/share/bash-completion/completions/atr)
            if [ -f "${_atr_path}" ] && [ ! -L "${_atr_path}" ]; then
                case "$(sed -n '2{p;q}' "${_atr_path}" 2>/dev/null)" in '# /usr/local/share/bash-completion/completions/atr --'*) _atr_is_ours=yes ;; esac
            fi ;;
        /usr/sbin/atr)
            if [ -L "${_atr_path}" ]; then
                case "$(readlink "${_atr_path}")" in ../local/bin/atr|/usr/local/bin/atr) _atr_is_ours=yes ;; esac
            fi ;;
        */man1/atr.1*|*/man8/atr.8*)
            case "${_atr_path}" in */man1/*) _atr_so_request='.so man1/ai-tools.1' ;; *) _atr_so_request='.so man8/ai-tools-admin.8' ;; esac
            # A stub is its .so line and roff comments alone, in plain text or in one of the four compressions man
            # reads, which the magic bytes name. A page past install.sh's ATR_STUB_MAX_BYTES is not one, on disk or
            # as the text it decompresses to, and a compressed page is tested whole first, since a stream that fails
            # its check or ends early still decompresses to its prefix. A page whose tool is not on PATH is not read.
            if [ -f "${_atr_path}" ] && [ ! -L "${_atr_path}" ] && [ "$(wc -c < "${_atr_path}")" -le 4096 ]; then
                case "$(head -c 6 -- "${_atr_path}" | od -An -tx1 | tr -d ' \n')" in
                    1f8b*) _atr_tool=gzip ;; 425a68*) _atr_tool=bzip2 ;; fd377a585a00) _atr_tool=xz ;;
                    28b52ffd*) _atr_tool=zstd ;; *) _atr_tool="" ;;
                esac
                if [ -z "${_atr_tool}" ]; then
                    _atr_text="$(sed '/^\.\\"/d' "${_atr_path}")"
                elif ! command -v "${_atr_tool}" >/dev/null 2>&1; then
                    _atr_is_ours=unreadable
                elif "${_atr_tool}" -t -- "${_atr_path}" >/dev/null 2>&1 \
                     && [ "$("${_atr_tool}" -dc -- "${_atr_path}" 2>/dev/null | head -c 4097 | wc -c)" -le 4096 ]; then
                    _atr_text="$("${_atr_tool}" -dc -- "${_atr_path}" 2>/dev/null | sed '/^\.\\"/d')"
                fi
                [ "${_atr_text}" = "${_atr_so_request}" ] && _atr_is_ours=yes
            fi ;;
    esac
    if [ "${_atr_is_ours}" = unreadable ]; then
        printf 'MSG-V2H5\nai-tools-base: the name %s is a page in %s compression and %s is not on PATH, so the install does not decide it -- install %s, or move the page aside, and re-run the transaction\nai-tools-base: %s\n' "${_atr_path}" "${_atr_tool}" "${_atr_tool}" "${_atr_tool}" "${_atr_recovery}" >&2
        exit 1
    fi
    if [ "${_atr_is_ours}" = no ]; then
        printf 'MSG-W5Z8\nai-tools-base: the name %s holds an entry that is not this project'"'"'s, so the install does not replace it -- move the entry aside and re-run the transaction\nai-tools-base: %s\n' "${_atr_path}" "${_atr_recovery}" >&2
        exit 1
    fi
done
# Another program named atr in a directory of the default login PATH or sudo's secure_path answers to the same command
# name as the wrapper, with PATH order deciding which one runs, so the install refuses while one is there; install.sh's
# ATR_COMMAND_DIRS holds the same directories. One that resolves to /usr/local/bin/atr is this project's: the link
# at /usr/sbin/atr, or the wrapper reached through a merged directory.
_atr_command_dirs='/usr/local/sbin /usr/bin /usr/sbin /bin /sbin'
for _atr_dir in ${_atr_command_dirs}; do
    _atr_other="${_atr_dir}/atr"
    [ -x "${_atr_other}" ] && [ ! -d "${_atr_other}" ] || continue
    if [ -e /usr/local/bin/atr ] \
       && [ "$(readlink -f -- "${_atr_other}")" = "$(readlink -f -- /usr/local/bin/atr)" ]; then
        continue
    fi
    printf 'MSG-E7B3\nai-tools-base: another program answers to atr at %s, and installing this project'"'"'s atr would leave PATH order to decide which one runs -- move it aside or remove the package that owns it, and re-run the transaction\nai-tools-base: %s\n' "${_atr_other}" "${_atr_recovery}" >&2
    exit 1
done
# Create the ai-tools system account before any file owned by it is unpacked.
%sysusers_create_compat %{SOURCE1}

%post -n ai-tools-base
# Enables the socket on first install per 85-ai-tools.preset (no-op on upgrade, so a later
# operator disable survives). Only enables; posttrans starts it.
%systemd_post ai-tools-handback.socket
# Grant the ai-ops operators group access to the shared sandbox area through a group ACL, so
# operators create and work in clones (`atr projects clone`) without joining the ai-tools
# group: traverse on the outer dir, rwX on sandbox-projects (a default ACL so clones inherit the
# operator access), and read on the doc. One grant covers every operator and outlives a leave of
# the ai-tools group. This is the shared-area counterpart to ai-tools-setfacl's per-project
# user:<operator> grant; %files cannot express an ACL, so it is applied here. ai-ops exists from
# %pre (sysusers); the directories exist from this package's %files.
if command -v setfacl >/dev/null 2>&1; then
    setfacl -m g:ai-ops:r-x /var/opt/ai-tools || :
    setfacl -m g:ai-ops:rwx /var/opt/ai-tools/sandbox-projects || :
    setfacl -d -m g:ai-ops:rwX /var/opt/ai-tools/sandbox-projects || :
    setfacl -m g:ai-ops:r-- /var/opt/ai-tools/README.md || :
    # Traverse only on the state dir: operators read the stamps inside (whose own group is
    # ai-ops), never write there. What the mode buys is scope, not integrity -- a stamp's CONTENT
    # is written by the sandbox account and trusted accordingly (see services.lib.sh).
    setfacl -m g:ai-ops:r-x /var/opt/ai-tools/state || :
fi
# Create the cache cleanup state (%ghost). The state directory is root-owned and not group-writable,
# so its writers -- ai-tools-run and nvm-update, as the sandbox account -- can only rewrite this
# inode. Idempotent: an existing file keeps its content.
if [ -d /var/opt/ai-tools/state ]; then
    [ -e /var/opt/ai-tools/state/cache-cleanup.status ] \
        || : > /var/opt/ai-tools/state/cache-cleanup.status
    chown ai-tools:ai-ops /var/opt/ai-tools/state/cache-cleanup.status 2>/dev/null || :
    chmod 0640 /var/opt/ai-tools/state/cache-cleanup.status 2>/dev/null || :
fi
# Create the cache admission lock (%ghost): root-owned and readable by the sandbox group, so a launch
# opens it to lock it and no process of the account rewrites or replaces it. Empty by design.
if [ -d /var/opt/ai-tools/state ]; then
    [ -e /var/opt/ai-tools/state/cache-cleanup.lock ] \
        || : > /var/opt/ai-tools/state/cache-cleanup.lock
    chown root:ai-tools /var/opt/ai-tools/state/cache-cleanup.lock 2>/dev/null || :
    chmod 0440 /var/opt/ai-tools/state/cache-cleanup.lock 2>/dev/null || :
fi
# Re-assert the setgid bit on the sandbox tree -- rpm 4.19+ drops it from these %attr(2xxx) %dir
# entries on install. The layout reconcile the transaction file trigger runs converges the same
# rows once every package is placed; this pair and this scriptlet's setfacl lines are the first state,
# before any library loads, and a later release removes them. Idempotent no-ops on a host that
# kept the bit. NB the container-image (OCI) layer preserves these writes inconsistently across
# distros, so the rpm-selftest RE-ASSERTS setgid at runtime (container-selftest.sh) -- this pair
# is for real hosts, which have no image layer. A setgid %%dir added to any package takes the same
# re-assertion in its own %%post, or it installs without the bit on EL10 (the typesafe state root
# is one).
chmod 2750 /var/opt/ai-tools 2>/dev/null || :
chmod 2770 /var/opt/ai-tools/sandbox-projects 2>/dev/null || :
# Control-plane git guard + identity for the repo ai-tools-bootstrap captures (the RPM
# counterpart of install.sh's do_install .gitignore/.gitconfig steps). Neither file is
# rpm-owned, so an erase preserves them; %post reseeds each ONLY when absent (install.sh's
# keep_existing semantics), so a fresh install or upgrade self-heals a missing guard while an
# existing -- possibly operator-customised -- file is never clobbered. This runs on every
# transition, not fresh-install only, so a file lost to an earlier package's config handling is
# restored. No operator is bound yet at %post time (that is `atr admin operators add`, run
# after this), so the .gitconfig email uses the `hostname -f` fallback.
if [ ! -f /opt/ai-tools/.gitignore ]; then
    install -m 0640 -o root -g ai-tools \
        %{_datadir}/ai-tools/gitignore /opt/ai-tools/.gitignore
fi
if [ ! -f /opt/ai-tools/.gitconfig ]; then
    domain="$(hostname -f 2>/dev/null || hostname)"
    printf '[user]\n\tname = ai-tools\n\temail = ai-tools@%s\n\n[core]\n\tfileMode = true\n\tautocrlf = input\n\n[init]\n\tdefaultBranch = main\n\n[pull]\n\trebase = false\n' \
        "${domain}" > /opt/ai-tools/.gitconfig
    chown root:ai-tools /opt/ai-tools/.gitconfig
    chmod 0644 /opt/ai-tools/.gitconfig
fi
# Relabel the reseeded files: the `restorecon -R` ran before this block created them, so
# label them explicitly (no-op when SELinux is off or they already carry the right context).
if command -v restorecon >/dev/null 2>&1; then
    restorecon /opt/ai-tools/.gitignore /opt/ai-tools/.gitconfig >/dev/null 2>&1 || :
fi
# Seed each ai-tools-managed SHARED kind into its own root, reusing the seeder under an explicit
# bash (the lib is bash; a %post scriptlet runs under /bin/sh). Skills and subagent definitions
# are agent-agnostic, so they are seeded once here and each agent package symlinks them into the
# directories it reads. A newer shipped version replaces the live copy, then withdrawn assets are
# moved to /opt/ai-tools/retired: the live roots are not rpm-owned, so an upgrade leaves an asset
# this package no longer ships in place until this runs.
# AI_TOOLS_ASSUME_YES answers the update confirm here rather than letting it fall through to its
# default. The outcome is the same either way -- the default IS yes, and a scriptlet has no tty to
# answer with -- but the prompt is written to /dev/tty, which succeeds when dnf runs on a terminal,
# so without this the operator is shown a question that no one can answer and that is then decided
# without them. Pre-answering skips drawing it, and the decision audits as `assume-yes` rather than
# `default`, which is what actually happened. It cannot widen anything: the variable fast-tracks a
# question whose default is already yes and never flips a default-NO one (see msg.lib.sh).
# conf.lib.sh comes first -- it owns the dated-sidecar stamp both of those steps preserve through.
# Output is kept, stderr included, so `dnf upgrade` reports what changed and names a refusal; a
# host that never sees these lines cannot tell that a shipped asset moved. The kinds come from the
# library's own AI_TOOLS_MANAGED_ASSETS__KINDS rather than being spelled here, so this scriptlet cannot fall
# behind the set the library seeds.
# The asset view follows the seeder and the retired-list pass: one link per asset AI_TOOLS_ASSETS enables under
# /opt/ai-tools/<kind>, and each enabled agent's links into that root (assets.lib.sh). The order is the invariant
# an upgrade that withdraws an asset an enabled set succeeds relies on: the seeder skips a withdrawn name, the pass
# moves its live copy aside, and the reconcile then finds the name free and links the set's copy. The three run
# in the one bash under the assets lock (ai_tools_managed_assets__lock), which the reconcile adopts,
# so an `atr admin assets` verb run during the transaction does not interleave its writes with theirs; a lock
# that cannot be taken skips the three with MSG-M8T9.
# The reconcile's record stream goes to the assets log, since this scriptlet's stdout is the transaction's;
# a reconcile that does not complete here runs again from the next trigger or `atr admin assets reconcile`.
if command -v bash >/dev/null 2>&1; then
    AI_TOOLS_ASSUME_YES=1 bash -c '. /usr/local/lib/ai-tools/msg.lib.sh; . /usr/local/lib/ai-tools/conf.lib.sh; . /usr/local/lib/ai-tools/managed-assets.lib.sh; declare -F ai_tools_managed_assets__lock ai_tools_managed_assets__seed_assets_locked ai_tools_managed_assets__remove_retired_assets_locked ai_tools_managed_assets__link_asset_readme_locked ai_tools_managed_assets__unlock >/dev/null 2>&1 || { echo "ai-tools: skipped: the installed ai-tools-base library does not define a function this package version calls, so the installed version runs the step from its own scriptlet" >&2; exit 0; }; ai_tools_managed_assets__lock || exit 0; for kind in "${AI_TOOLS_MANAGED_ASSETS__KINDS[@]}"; do [ -d "$1/${kind}" ] || continue; ai_tools_managed_assets__seed_assets_locked "$1" /opt/ai-tools ai-tools "${kind}"; ai_tools_managed_assets__remove_retired_assets_locked /opt/ai-tools "${kind}"; ai_tools_managed_assets__link_asset_readme_locked "$1/${kind}/README.md" "/opt/ai-tools/${kind}" ai-tools; done; "$2" assets reconcile >/dev/null || :; ai_tools_managed_assets__unlock' _ %{_datadir}/ai-tools %{ai_libexecdir}/ai-tools-admin || :
fi
# Direct the operator to the per-operator / network steps a scriptlet must not take itself.
# Each is gated on the state it would create rather than on install-vs-upgrade, so an upgrade
# names only what this host still owes, a step undone since an earlier run included. An operator
# is two facts -- ai-ops membership and a name in OPERATORS (cli.rule.md) -- so either one
# missing asks for `operators add`, which writes both. OPERATORS ships holding the literal
# @PROJECTS_USER@ token, which the name-character class excludes. A gate that cannot read its
# input prints its hint.
_at_toolchain=1
_at_operator=1
_at_merge=0
_at_path=""
_at_repointed=""
if [ -d /opt/ai-tools/.nvm ]; then
    _at_toolchain=0
fi
if [ -n "$(getent group ai-ops 2>/dev/null | cut -d: -f4)" ] \
   && grep -Eq '^[[:space:]]*OPERATORS[[:space:]]*=[[:space:]]*["[]?[[:space:],]*[A-Za-z0-9_]' \
        /etc/ai-tools/operator.conf 2>/dev/null; then
    _at_operator=0
fi
# operator.conf is config(noreplace), so an edited file is kept and this version's copy parked as
# .rpmnew. Ignoring it costs silently: an option this version adds never reaches the host.
if [ -f /etc/ai-tools/operator.conf.rpmnew ]; then
    _at_merge=1
fi
# A provider list an earlier release wrote with bare names makes every session start refuse until
# `system post-upgrade` rewrites it. A scriptlet does not edit a config file, so this names the
# command; the predicate is the one the reader refuses by (conf.lib.sh).
_at_unmigrated=0
# An enrolled operator's ~/.config/ai-tools/allowed-projects from an earlier release stays the
# registry every reader takes until `system post-upgrade` migrates it to ~/.config/ai-tools/project-registry,
# and every `projects` verb refuses until then; the predicate is the one the migration reads its set from (operator.lib.sh).
_at_registries=""
if command -v bash >/dev/null 2>&1; then
    _at_registries="$(bash -c '. /usr/local/lib/ai-tools/conf.lib.sh; . /usr/local/lib/ai-tools/operator.lib.sh; declare -F ai_tools_operator__list_unmigrated_registries >/dev/null 2>&1 || { echo "ai-tools: skipped: the installed ai-tools-base library does not define a function this package version calls, so the installed version runs the step from its own scriptlet" >&2; exit 0; }; ai_tools_operator__list_unmigrated_registries' 2>/dev/null || :)"
fi
if command -v bash >/dev/null 2>&1 \
   && [ -n "$(bash -c '. /usr/local/lib/ai-tools/conf.lib.sh; declare -F ai_tools_conf__find_unmigrated_items >/dev/null 2>&1 || { echo "ai-tools: skipped: the installed ai-tools-base library does not define a function this package version calls, so the installed version runs the step from its own scriptlet" >&2; exit 0; }; ai_tools_conf__find_unmigrated_items /etc/ai-tools/operator.conf' 2>/dev/null || :)" ]; then
    _at_unmigrated=1
fi
# Repoint each enrolled operator's guard line where it still names the fragment's former path, then
# name the operators whose init this scriptlet could not write. The bound on that edit, and what a
# reading of their shell needs instead, are ai_tools_path_order__repoint's header.
if command -v bash >/dev/null 2>&1; then
    _at_repointed="$(bash -c '. /usr/local/lib/ai-tools/conf.lib.sh; . /usr/local/lib/ai-tools/path-order.lib.sh; . /usr/local/lib/ai-tools/operator.lib.sh; declare -F ai_tools_operator__load_operators ai_tools_path_order__repoint_user >/dev/null 2>&1 || { echo "ai-tools: skipped: the installed ai-tools-base library does not define a function this package version calls, so the installed version runs the step from its own scriptlet" >&2; exit 0; }; ai_tools_operator__load_operators; for op in "${AI_TOOLS_OPERATOR__OPERATORS[@]}"; do ai_tools_path_order__repoint_user "${op}"; done' 2>/dev/null || :)"
    # Read AFTER the repoint, so the report covers what this host still owes once the scriptlet has
    # done what it can.
    _at_path="$(bash -c '. /usr/local/lib/ai-tools/conf.lib.sh; . /usr/local/lib/ai-tools/path-order.lib.sh; . /usr/local/lib/ai-tools/operator.lib.sh; declare -F ai_tools_operator__load_operators ai_tools_path_order__find_stale_operators >/dev/null 2>&1 || { echo "ai-tools: skipped: the installed ai-tools-base library does not define a function this package version calls, so the installed version runs the step from its own scriptlet" >&2; exit 0; }; ai_tools_operator__load_operators; ai_tools_path_order__find_stale_operators "${AI_TOOLS_OPERATOR__OPERATORS[@]}"' 2>/dev/null || :)"
fi
if [ -n "${_at_repointed}" ]; then
    echo "ai-tools-base: the PATH ordering line now sources /usr/local/lib/ai-tools/path-order.sh in:"
    echo "${_at_repointed}" | while read -r _at_f; do
        echo "  ${_at_f}"
    done
fi
# Name an agent of an enabled launcher's name installed outside /usr/local/bin, which runs
# unconfined when a shell resolves that name to it. Nothing is removed here: which agent a host
# keeps is the operator's decision.
_at_agents=""
if command -v bash >/dev/null 2>&1; then
    _at_agents="$(bash -c '
. /usr/local/lib/ai-tools/conf.lib.sh
. /usr/local/lib/ai-tools/providers.lib.sh
. /usr/local/lib/ai-tools/path-order.lib.sh
. /usr/local/lib/ai-tools/agent-installs.lib.sh
while IFS= read -r launcher; do
    [ -n "${launcher}" ] || continue
    while IFS=$'"'"'\t'"'"' read -r path alias; do
        [ -n "${path}" ] || continue
        owner="$(ai_tools_agent_installs__read_owner "${path}")"
        if [ -n "${owner}" ]; then
            printf "  %s%s -- sudo dnf remove %s\n" "${path}" "${alias:+ (the same file as ${alias})}" "${owner}"
        else
            printf "  %s%s -- remove it with the tool that installed it\n" "${path}" "${alias:+ (the same file as ${alias})}"
        fi
    done < <(ai_tools_agent_installs__find_executables "${launcher}")
done < <(ai_tools_path_order__list_launchers)' 2>/dev/null || :)"
fi
if [ "${_at_toolchain}${_at_operator}${_at_merge}${_at_unmigrated}" != "0000" ] || [ -n "${_at_path}" ] \
        || [ -n "${_at_registries}" ]; then
    echo "ai-tools-base: steps this host still needs:"
    if [ "${_at_toolchain}" = 1 ]; then
        echo "  atr admin system bootstrap          # install nvm + Node + the agent you choose (network)"
    fi
    if [ "${_at_operator}" = 1 ]; then
        echo "  atr admin operators add <your-user> # bind an operator (ai-ops, OPERATORS, linger)"
    fi
    if [ "${_at_unmigrated}" = 1 ]; then
        echo "  atr admin system post-upgrade       # rewrites operator.conf's provider names; no session starts until then"
    elif [ -n "${_at_registries}" ]; then
        echo "  atr admin system post-upgrade       # migrates ~/.config/ai-tools/allowed-projects to ~/.config/ai-tools/project-registry; the projects verbs refuse until then"
    elif [ "${_at_merge}" = 1 ]; then
        echo "  atr admin system post-upgrade       # operator.conf.rpmnew is waiting"
    fi
    if [ -n "${_at_path}" ]; then
        echo "${_at_path}" | while read -r _at_u; do
            echo "  atr admin operators add ${_at_u} # its PATH ordering line still names the previous fragment"
        done
    fi
fi

if [ -n "${_at_agents}" ]; then
    echo "ai-tools-base: this host carries an agent outside the sandbox:"
    echo "${_at_agents}"
    echo "  or keep it: the \$PATH ordering ranks /usr/local/bin first, so the launcher name"
    echo "  reaches the sandbox wrapper -- 'which claude' reports what your shell runs today"
fi

%preun -n ai-tools-base
%systemd_preun ai-tools-handback.socket

%postun -n ai-tools-base
%systemd_postun_with_restart ai-tools-handback.socket
# Intentionally preserved on erase (not rpm-owned): the ai-tools account, /opt/ai-tools/.nvm, the
# control-plane .gitignore/.gitconfig, /var/opt/ai-tools clones, and each operator's
# ~/.config/ai-tools. The SELinux module unload lives with the policy payload, in
# `%postun -n ai-tools-selinux`.

# A set package placed, upgraded or erased: re-resolve the view. A transaction trigger runs once, after every package
# of the transaction is placed or removed -- base included, whose own %%post ran before a set installed beside it --
# and receives the whole matching file list on stdin rather than this transaction's, so the body drains that list
# and re-runs the full resolve. The local root is the operator's and the base root base's own %%post, so the trigger
# names the packaged root alone.
%transfiletriggerin -n ai-tools-base -- /usr/share/ai-tools-assets
cat >/dev/null 2>&1 || :
%{ai_libexecdir}/ai-tools-admin assets reconcile >/dev/null 2>&1 || :

%transfiletriggerpostun -n ai-tools-base -- /usr/share/ai-tools-assets
cat >/dev/null 2>&1 || :
%{ai_libexecdir}/ai-tools-admin assets reconcile >/dev/null 2>&1 || :

# The installed layout (layout.lib.sh): one reconcile per transaction, whichever packages placed
# files under the prefixes, so a subpackage-only install, upgrade or erase converges too. Without
# the content comparison, since the transaction holds the rpm database; the relabel service
# %posttrans starts runs the full pass. Output is kept, so the transaction log names each change;
# an upgrade runs both scriptlets, so each prefixes its lines with whether files were placed
# or removed. The status is ignored, since a layout finding does not fail an upgrade.
%transfiletriggerin -n ai-tools-base -- /usr/local/lib/ai-tools /usr/local/libexec/ai-tools /opt/ai-tools /etc/ai-tools /etc/codex /var/opt/ai-tools /var/log/ai-tools /usr/share/ai-tools
cat >/dev/null 2>&1 || :
%{ai_libexecdir}/ai-tools-admin system layout reconcile --without-rpm 2>&1 | sed 's/^/ai-tools layout (files placed): /' || :

%transfiletriggerpostun -n ai-tools-base -- /usr/local/lib/ai-tools /usr/local/libexec/ai-tools /opt/ai-tools /etc/ai-tools /etc/codex /var/opt/ai-tools /var/log/ai-tools /usr/share/ai-tools
cat >/dev/null 2>&1 || :
%{ai_libexecdir}/ai-tools-admin system layout reconcile --without-rpm 2>&1 | sed 's/^/ai-tools layout (files removed): /' || :

%posttrans -n ai-tools-base
# Start the socket so the handback is live without a reboot (posttrans runs after the systemd
# daemon-reload file trigger). Idempotent; guarded so a systemd-less build/image fails soft.
systemctl start ai-tools-handback.socket 2>/dev/null || :
# Start the relabel watcher pretrans stopped, and run the relabel once now that every package is
# placed, so the unit's recorded result is this release's run and not one from inside the
# transaction; `--no-block`, since the run may verify the entrypoint against its release manifest.
# Idempotent; a host without the nodejs integration has no such unit and fails soft.
systemctl start ai-tools-relabel.path 2>/dev/null || :
systemctl start --no-block ai-tools-relabel.service 2>/dev/null || :
# The setgid bits, the sandbox account's unit search path and every other row of the installed
# layout are converged by this package's transaction file trigger, and again with the content comparison
# by the relabel service this scriptlet starts.

# Helper-layout migration (0.10.0): the root helper tree moved
# /usr/local/sbin/ai-tools -> /usr/local/libexec/ai-tools so ONE layout serves EL and the
# Fedora bin/sbin merge. rpm's own file handling completes the move (old helpers leave %files
# and are deleted; the sudoers drop-in is now plain %config, replaced on an unmodified host).
# This scriptlet is the fail-safe for a host that reaches 0.10.0 while STILL on the old
# noreplace sudoers file (its new-path copy parked inert as .rpmnew), plus a guarded sweep of an
# empty old helper dir. Every step fails closed: it only ever rewrites a validated file or
# removes an already-empty rpm-orphaned dir, and never touches operator config.
_su=/etc/sudoers.d/ai-tools
_old=/usr/local/sbin/ai-tools
_new=/usr/local/libexec/ai-tools
# Rewrite a lingering old-path relabel-agent rule to the new path, but only through a
# visudo-validated temp file swapped in atomically; on any validation failure leave the working
# file untouched and report, so a malformed rewrite can never disable or widen the guardrail.
if command -v visudo >/dev/null 2>&1 && [ -f "${_su}" ] && grep -q "${_old}/" "${_su}" 2>/dev/null; then
    if visudo -cf "${_su}" >/dev/null 2>&1; then
        _tmp="${_su}.rpmmig.$$"    # dotted suffix: sudo ignores it even if a failure strands it
        if sed "s#${_old}/#${_new}/#g" "${_su}" > "${_tmp}" 2>/dev/null \
           && visudo -cf "${_tmp}" >/dev/null 2>&1; then
            chmod 0440 "${_tmp}" 2>/dev/null || :
            chown root:root "${_tmp}" 2>/dev/null || :
            mv -f "${_tmp}" "${_su}"    # atomic same-dir rename
            command -v restorecon >/dev/null 2>&1 && restorecon "${_su}" >/dev/null 2>&1 || :
            echo "ai-tools: migrated the sudoers relabel-agent rule to ${_new} (helper layout moved)."
        else
            rm -f "${_tmp}" 2>/dev/null || :
            echo "ai-tools: WARNING could not migrate ${_su} to the new helper path; edit it with visudo and point the relabel-agent rule at ${_new}." >&2
        fi
    else
        echo "ai-tools: WARNING ${_su} does not validate; not migrating the helper path automatically. Run visudo -cf ${_su}." >&2
    fi
fi
# Remove the old helper directory only if it is a real, empty directory (rpm deletes the old
# helper files as they leave %files, but the %dir may linger on a partial state). Never a symlink
# (a Fedora host where /usr/local/sbin -> /usr/local/bin) and never recursive/forced.
if [ -d "${_old}" ] && [ ! -L "${_old}" ]; then
    rmdir "${_old}" 2>/dev/null || :
fi

%post -n ai-tools-selinux
# Load the core module into the RUNNING policy and apply contexts. Core only -- the stable
# optional groups ship compiled alongside it but stay OFF, toggled per host with
# `atr admin selinux groups enable <name>` (experimental groups are not shipped).
#
# `semodule -i` loads into the RUNNING policy, not just the module store: an entrypoint takes
# ai_tools_exec_t from its agent's rule only once the module's types exist in the kernel, and
# ai-tools-run's preflight refuses to launch (`mislabel`) while it is unlabelled. The default
# module priority puts this in the same slot selinux/install-selinux.sh and `ai-tools-admin
# selinux groups enable` address, so one host holds one copy of each module and a package upgrade
# always supersedes what it replaces.
#
# After relabelling the daemon binary, refresh an already-active handback socket (an upgrade): the
# listener bound on tmpfs /run/ai-tools keeps its stale context and its handler runs
# unconfined_service_t, so ai_tools_t's connectto is denied and every hook handback silently no-ops.
# daemon-reexec + socket restart re-derive the listener context from the now-correct binary label.
# Guarded on is-active, so a fresh install (base %posttrans starts it later, already correct) no-ops.
# Same sequence as install-selinux.sh _relabel_runtime; rationale in confinement.rule.md.
#
# A failed load is REPORTED rather than swallowed: every type the entrypoint and the project
# labels name comes from this module, so a load that did not happen surfaces later as a relabel
# that cannot register its rules and a launch that fail-closes, with no message naming this as the
# cause. The transaction still completes -- the remedy is a re-run, not a rollback.
if [ "$(getenforce 2>/dev/null)" != "Disabled" ] && command -v semodule >/dev/null 2>&1; then
    # The lock every other writer of the policy store takes (ai_tools_relabel__lock in
    # relabel.lib.sh -- the same path, which tests/unit/relabel.sh pins against this literal):
    # the base package's rewrite of /opt/ai-tools/bin in this transaction fires
    # ai-tools-relabel.path, and semodule and semanage report an error to whichever process finds
    # the store held. Open-coded because a scriptlet runs under /bin/sh and does not source the
    # library. Best-effort as the library is: no /run/lock, or a wait that runs out, proceeds
    # unserialized and says so. The file is created by a simple command first, because a failed
    # redirection on a bare `exec` ends the scriptlet.
    _store_lock=/run/lock/ai-tools-relabel.lock
    _lock_note=""
    if : 2>/dev/null >"${_store_lock}"; then exec 9>"${_store_lock}"; flock -w 120 9 || _lock_note="the wait for ${_store_lock} ran out"; else _lock_note="${_store_lock} cannot be opened"; fi
    [ -z "${_lock_note}" ] || echo "ai-tools-selinux: NOTE proceeding without the relabel lock -- ${_lock_note}" >&2
    _semodule_error=$(semodule -i %{_datadir}/selinux/packages/ai-tools/ai_tools.pp 2>&1) || {
        echo "ai-tools-selinux: WARNING could not load the ai_tools policy module: ${_semodule_error}" >&2
        echo "ai-tools-selinux: sessions run unconfined until it loads; re-run: sudo semodule -i %{_datadir}/selinux/packages/ai-tools/ai_tools.pp" >&2
    }
    # The root-owned trees take restorecon. /opt/ai-tools and the clone area hold trees the sandbox account writes,
    # so each goes through ai-tools-relabel-tree, base's descriptor-pinned walker, which labels the entry it holds open
    # and so walks while a session of that account runs (cli.rule.md, ref-section-e6c6), at the canonical path realpath
    # resolves: the walker reads its root back through /proc/self/fd and refuses one whose path differs, which /opt
    # as a symlink makes of the fixed path. A path realpath cannot resolve is named and not walked. The walker's stderr
    # is kept and its status read, so the call does not carry `|| :`: a walk that left hardlinked paths at their type
    # (exit 4) is one NOTE per path, since the walker does not write a hardlinked file whose label differs, and an agent
    # entrypoint among them takes its type from the agent relabel this scriptlet runs after its walks; every other
    # non-zero exit is one WARNING
    # carrying the walker's lines and the walk to re-run. A scriptlet must succeed, so neither is an error.
    _walk_account_tree() {
        _walk_rc=0; _walk_lines=""
        [ -d "$1" ] || return 0
        if ! _canonical=$(realpath -e -- "$1" 2>/dev/null); then
            echo "ai-tools-selinux: WARNING could not resolve $1 to a canonical path, so it was not walked" >&2
            return 0
        fi
        _walk_lines=$(%{ai_libexecdir}/ai-tools-relabel-tree -- "${_canonical}" 2>&1 >/dev/null) || _walk_rc=$?
        _walk_lines=$(printf '%s\n' "${_walk_lines}" | grep -v '^summary ' || :)
        case "${_walk_rc}" in
            0) ;;
            4) printf '%s\n' "${_walk_lines}" | while IFS= read -r _line; do
                   [ -z "${_line}" ] || echo "ai-tools-selinux: NOTE ${_canonical}: ${_line}" >&2
               done
               echo "ai-tools-selinux: NOTE an agent entrypoint among the paths listed takes its type from the agent relabel that follows" >&2 ;;
            *) echo "ai-tools-selinux: WARNING the walk over ${_canonical} did not label every entry, or the walker could not run (exit ${_walk_rc}): $(printf '%s' "${_walk_lines}" | tr '\n' ';'); re-run: sudo %{ai_libexecdir}/ai-tools-relabel-tree -- ${_canonical}" >&2 ;;
        esac
        return 0
    }
    if command -v restorecon >/dev/null 2>&1; then
        restorecon -R %{ai_libexecdir} %{ai_libdir} /var/log/ai-tools >/dev/null 2>&1 || :
    fi
    _walk_account_tree /opt/ai-tools
    # A renamed or split optional group: the registry (selinux-groups.lib.sh) records the former
    # module name per current group, and a host that enabled the old module keeps it loaded
    # across this upgrade. Replace it with every current group whose rules it carried, in a
    # single transaction, so a failed load leaves the old module and the workload it serves. The
    # same swap install-selinux.sh makes on any run; the pairs here are the registry's rows, written out because
    # a scriptlet runs under /bin/sh. Each row is "<former module> <current group>...", and a row's groups must be on
    # the shipped set for the .pp to exist here -- an experimental group has none, so its row waits until it graduates.
    for _row in "ai_tools_netcore localipc buildexec" "ai_tools_apphost memfdexec"; do
        _old_group_mod=${_row%%%% *}; _new_groups=${_row#* }
        semodule -l 2>/dev/null | grep -qx "${_old_group_mod}" || continue
        _swap_args=""
        for _g in ${_new_groups}; do
            _swap_args="${_swap_args} -i %{_datadir}/selinux/packages/ai-tools/ai_tools_${_g}.pp"
        done
        semodule -r "${_old_group_mod}" ${_swap_args} >/dev/null 2>&1 \
            || echo "ai-tools-selinux: WARNING could not replace the ${_old_group_mod} module with the ${_new_groups} groups; it stays loaded. Re-run: atr admin selinux groups enable ${_new_groups}" >&2
    done
    # Each installed integration's LAYOUT module (selinux_layout_module in its manifest): it types
    # the integration's build-output directories and does not add any permission, so it loads with
    # the policy and is not an operator's choice. Loaded here as well as by the integration's own
    # bootstrap because the two packages may land in either order in one transaction, and the
    # module requires a type only the core declares. The manifest is root-owned
    # package data; the token is still checked to one module name before it becomes a path.
    for _manifest in /usr/local/lib/ai-tools/integrations.d/*.conf; do
        [ -f "${_manifest}" ] || continue
        _layout=$(sed -n 's/^[[:space:]]*selinux_layout_module[[:space:]]*=[[:space:]]*\([A-Za-z0-9_]*\).*/\1/p' "${_manifest}" | tail -1)
        case "${_layout}" in
            ai_tools_*)
                _layout_pp=%{_datadir}/selinux/packages/ai-tools/${_layout}.pp
                [ -f "${_layout_pp}" ] && semodule -i "${_layout_pp}" >/dev/null 2>&1 \
                    || echo "ai-tools-selinux: WARNING could not load the layout module ${_layout} declared by ${_manifest}; build output is typed at relabel time only. Re-run: sudo semodule -i ${_layout_pp}" >&2 ;;
        esac
    done
    # The sandbox clones take their labels from the static clone rules and the layout modules'
    # rules, so they are relabelled after both have loaded. /var/opt is outside the walk
    # of /opt/ai-tools that follows the core load, and on a host whose file_contexts.subs_dist does
    # not alias /var/opt to /opt (EL9) a clone created before this module version carries var_t
    # until it is relabelled.
    _walk_account_tree /var/opt/ai-tools/sandbox-projects
    exec 9>&-
    # The walks label the trees; an agent's entrypoint takes ai_tools_exec_t from the rule its own manifest declares,
    # which ai-tools-relabel-agent registers and applies per path, since the walk does not write the hardlinked
    # entrypoint. It runs here as each agent's %%post runs it, once the lock is released, since the helper takes
    # the same lock. A run that did not complete is a WARNING naming the on-demand reconcile, and the scriptlet's status
    # is untouched: a launch refuses on a mislabelled entrypoint on its own. Absent on a host without ai-tools-base.
    if [ -x %{ai_libexecdir}/ai-tools-relabel-agent ]; then
        AI_TOOLS_ENTRYPOINT_PIN_REUSE=1 %{ai_libexecdir}/ai-tools-relabel-agent >/dev/null 2>&1 \
            || echo "ai-tools-selinux: WARNING the entrypoint relabel did not complete; see 'journalctl -t ai-tools-relabel-agent', then re-run: atr admin system entrypoints relabel" >&2
    fi
    if command -v systemctl >/dev/null 2>&1 \
       && systemctl is-active --quiet ai-tools-handback.socket 2>/dev/null; then
        systemctl daemon-reexec >/dev/null 2>&1 || :
        systemctl restart ai-tools-handback.socket >/dev/null 2>&1 || :
        command -v restorecon >/dev/null 2>&1 && restorecon -R /run/ai-tools >/dev/null 2>&1 || :
    fi
fi

%postun -n ai-tools-selinux
# On final erase only, unload every loaded ai_tools module -- the core, any stable optional group
# enabled with `atr admin selinux groups enable`, and any EXPERIMENTAL group compiled from a
# source checkout. Enumerated rather than named: a .pp is erased with the package, but the
# compiled module persists in the policy store until removed, and a module built from source was
# never in the rpm database at all. Leaving one loaded would keep a domain alive for files the
# package no longer owns.
#
# The erase -- the local rules naming a type of this policy dropped ahead of the unload, the unload
# read back from the store, the trees restored once that read-back shows every module gone, and
# each step's fail direction -- is stated in confinement.rule.md ("How the policy ships"). Local to
# this scriptlet: both store writes wait on a reading of the sandbox account's sessions
# (sessions.lib.sh), taken once the relabel lock is held (%%post states the lock), since a session can start
# during the wait; a scriptlet must succeed, so a reading that is not `none` and a lock not taken
# are each reported and are not errors. A dropped project-shaped rule is named with its restorecon
# and not walked, since this scriptlet holds neither the protected-paths backstop nor the literal
# check install-selinux.sh's `remove` walks a tree under: the command is printed single-quoted,
# and only where the decoded tree re-escapes to the literal the rule carried (the encoding
# ai_tools_relabel__get_fcontext_literal writes); a rule an earlier release wrote raw matched paths
# the decoding does not derive, so it is named for review instead. A rule semanage will not delete
# is named with the delete to run; MSG-N5W8 is the installer's code for it, printed here as the
# citation a twin carries. Before the read-back the policy's own file contexts still apply, so the
# restore waits for it.
if [ "$1" -eq 0 ] && command -v semodule >/dev/null 2>&1; then
    _store_lock=/run/lock/ai-tools-relabel.lock
    _lock_note=""
    if : 2>/dev/null >"${_store_lock}"; then exec 9>"${_store_lock}"; flock -w 120 9 || _lock_note="the wait for ${_store_lock} ran out"; else _lock_note="${_store_lock} cannot be opened"; fi
    [ -z "${_lock_note}" ] || echo "ai-tools-selinux: NOTE proceeding without the relabel lock -- ${_lock_note}; a relabel running now can leave a rule the unload refuses on, which is reported below" >&2
    _sandbox_session_state=$(bash -c '. /usr/local/lib/ai-tools/sessions.lib.sh; declare -F ai_tools_sessions__read_live_session_state >/dev/null 2>&1 || { echo unreadable; exit 0; }; ai_tools_sessions__read_live_session_state' 2>/dev/null || :)
    if [ "${_sandbox_session_state}" != none ]; then
        loaded_modules=$(semodule -l 2>/dev/null | grep -E '^ai_tools(_|$)' | tr '\n' ' ' || :)
        echo "ai-tools-selinux: WARNING left the policy loaded and every local file-context rule in place: an agent session, the toolchain update, or a step run as the sandbox account is live, or this host's sessions could not be read. Let each session end (/exit inside it) and the toolchain update finish, or end them all with atr stop, then re-run this step:" >&2
        echo "ai-tools-selinux:   sudo dnf install ai-tools-selinux && sudo dnf remove ai-tools-selinux" >&2
        echo "ai-tools-selinux:   or by hand: drop each rule 'sudo semanage fcontext -l -C | grep ai_tools' lists (sudo semanage fcontext -d -f <letter> -- <pattern>), unload with: sudo semodule -r ${loaded_modules:-<module>...}, then restore the labels: sudo restorecon -R %{ai_libexecdir} %{ai_libdir} /var/log/ai-tools /run/ai-tools /opt/ai-tools /var/opt/ai-tools/sandbox-projects, and each project tree a dropped rule named" >&2
        exec 9>&-
    else
    # Each installed agent's declared paths are reverted first, while the policy still defines their types, as
    # install-selinux.sh's `remove` reverts them: ai_tools_relabel__unlabel_agent_paths (relabel.lib.sh) drops
    # the agent's rules and returns each entrypoint path to its default type through a per-path `restorecon -F`.
    # The walk over /opt/ai-tools after the unload does not write a hardlinked file whose label differs, so
    # an entrypoint with a second name would be listed there and keep ai_tools_exec_t; reverted here, the inode is
    # at its default type when that walk meets it. The function does not take the relabel lock, which this
    # scriptlet holds; `ai-tools-relabel-agent --remove` takes it, so that helper is not the call. A launch started
    # while this erase runs may start without the transition, as every launch after it does (cli.rule.md,
    # ref-section-e6c6). An erase that leaves the policy loaded does not reach this branch. Each agent's config directory is walked twice on this path: here, under the loaded
    # policy, and by the walk over /opt/ai-tools after the unload.
    bash -c '
        set -- /usr/local/lib/ai-tools/agents.d/*.conf
        [ -e "$1" ] || exit 0
        . /usr/local/lib/ai-tools/relabel.lib.sh 2>/dev/null
        declare -F ai_tools_relabel__unlabel_agent_paths >/dev/null 2>&1 || { echo "ai-tools-selinux: relabel.lib.sh did not load, so the paths each agent declares keep their types until the walk after the unload"; exit 0; }
        for manifest in "$@"; do
            agent=${manifest##*/}; agent=${agent%%.conf}
            rc=0; ai_tools_relabel__unlabel_agent_paths "${agent}" || rc=$?
            case "${rc}" in
                0) ;;
                2) echo "ai-tools-selinux: ${agent}: the SELinux layer is inactive here, so no file-context rule was dropped" ;;
                4) echo "ai-tools-selinux: ${agent}: the walk over its config directory left these entries at their type: ${AI_TOOLS_RELABEL__TREE_DIAGNOSTICS:-the walker printed no detail}" ;;
                5) echo "ai-tools-selinux: ${agent}: dropped its file-context rules; a path they covered keeps its type -- ${AI_TOOLS_RELABEL__TREE_DIAGNOSTICS}" ;;
                6) echo "ai-tools-selinux: ${agent}: dropped its file-context rules; the tree walker could not run over its config directory -- ${AI_TOOLS_RELABEL__TREE_DIAGNOSTICS:-no detail}" ;;
                *) echo "ai-tools-selinux: ${agent}: no file-context rules to drop" ;;
            esac
        done
    ' >&2 || :
    if command -v semanage >/dev/null 2>&1; then
        semanage fcontext -l -C -n 2>/dev/null | awk '
            {
                split($NF, context, ":")
                if (context[3] !~ /^ai_tools_/) next
                if (!match($0, /[[:space:]]+(all files|regular file|directory|character device|block device|socket|symbolic link|named pipe)[[:space:]]+[^[:space:]]+[[:space:]]*$/)) next
                pattern = substr($0, 1, RSTART - 1); words = substr($0, RSTART)
                sub(/^[[:space:]]+/, "", words); sub(/[[:space:]]+[^[:space:]]+[[:space:]]*$/, "", words)
                letter = "p"
                if (words == "all files") letter = "a"; else if (words == "regular file") letter = "f"
                else if (words == "directory") letter = "d"; else if (words == "character device") letter = "c"
                else if (words == "block device") letter = "b"; else if (words == "socket") letter = "s"
                else if (words == "symbolic link") letter = "l"
                printf "%s\t%s\t%s\n", letter, context[3], pattern
            }' | while IFS="$(printf '\t')" read -r letter type pattern; do
            [ -n "${pattern}" ] || continue
            if semanage fcontext -d -f "${letter}" -- "${pattern}" >/dev/null 2>&1; then
                case "${pattern}" in
                    *'(/.*)?')
                        literal="${pattern%%(/.*)?}"
                        tree=$(printf '%s' "${literal}" | sed -E 's/\\(.)/\1/g')
                        escaped=$(printf '%s' "${tree}" | sed 's/[][\\.(){}*+?^$|]/\\&/g')
                        if [ "${escaped}" != "${literal}" ]; then
                            printf 'ai-tools-selinux: dropped the rule %s (%s), whose pattern is not a literal path this release writes; the trees it matched keep that type -- review them and restore each with: sudo restorecon -R <tree>\n' \
                                "${pattern}" "${type}" >&2
                        elif [ -d "${tree}" ]; then
                            quoted=$(printf '%s' "${tree}" | sed "s/'/'\\\\''/g")
                            printf "ai-tools-selinux: %s keeps labels of a type the policy no longer defines (%s); restore its default types with: sudo restorecon -R '%s'\n" \
                                "${tree}" "${type}" "${quoted}" >&2
                        fi ;;
                esac
            else
                printf 'MSG-N5W8\nai-tools-selinux: could not drop the local file-context rule %s (%s) -- the module unload refuses while it stands; remove it with: sudo semanage fcontext -d -f %s -- %s\n' \
                    "${pattern}" "${type}" "${letter}" "${pattern}" >&2
            fi
        done
    fi
    unloaded=0
    if listing=$(semodule -l 2>&1); then
        loaded_modules=$(printf '%s\n' "${listing}" | grep -E '^ai_tools(_|$)' | tr '\n' ' ' || :)
        if [ -n "${loaded_modules}" ]; then
            # libsemanage reports progress on stdout and a refusal on stderr; only the refusal is kept.
            reason=$(semodule $(printf ' -r %s' ${loaded_modules}) 2>&1 >/dev/null) || :
            if listing=$(semodule -l 2>&1); then
                remaining_modules=$(printf '%s\n' "${listing}" | grep -E '^ai_tools(_|$)' | tr '\n' ' ' || :)
                if [ -n "${remaining_modules}" ]; then
                    printf 'ai-tools-selinux: left loaded: %s-- %s -- remove each rule named above, then run: sudo semodule -r %s\n' \
                        "${remaining_modules}" "$(printf '%s' "${reason}" | tr '\n' ' ')" "${remaining_modules}" >&2
                else
                    unloaded=1
                fi
            else
                printf 'ai-tools-selinux: could not read the module store back after the unload -- %s -- what is loaded is not known; run: sudo semodule -l\n' \
                    "$(printf '%s' "${listing}" | tr '\n' ' ')" >&2
            fi
        else
            unloaded=1
        fi
    else
        printf 'ai-tools-selinux: could not read the module store -- %s -- the ai_tools modules were not unloaded; run: sudo semodule -l, then: sudo semodule -r <module>... for each ai_tools module it lists\n' \
            "$(printf '%s' "${listing}" | tr '\n' ' ')" >&2
    fi
    exec 9>&-
    # The trees the sandbox account writes go through ai-tools-relabel-tree, the walker %%post runs, while it is still
    # executable: an erase that removes ai-tools-base in the same transaction may have removed it, and the tree then
    # takes restorecon. The walk is over the canonical path, as the %%post's is, and a path realpath cannot resolve is
    # named and not walked. A walk that left hardlinked paths at their type (exit 4) is a WARNING, since each keeps
    # a type the policy no longer defines and the walker does not write it: the walker's line per path, and the find
    # that lists the inode's names from the tree's mount. No restorecon of a path inside the toolchain is printed:
    # a root write by a path the account owns. The root-owned trees take restorecon.
    if [ "${unloaded}" = 1 ]; then
        for tree in %{ai_libexecdir} %{ai_libdir} /var/log/ai-tools /run/ai-tools /opt/ai-tools /var/opt/ai-tools/sandbox-projects; do
            [ -e "${tree}" ] || continue
            case "${tree}" in
                /opt/ai-tools|/var/opt/ai-tools/sandbox-projects) account_tree=1 ;;
                *) account_tree=0 ;;
            esac
            if [ "${account_tree}" = 1 ] && [ -x %{ai_libexecdir}/ai-tools-relabel-tree ]; then
                if ! canonical=$(realpath -e -- "${tree}" 2>/dev/null); then
                    echo "ai-tools-selinux: WARNING could not resolve ${tree} to a canonical path, so its default types were not restored" >&2
                    continue
                fi
                walk_rc=0
                walk_lines=$(%{ai_libexecdir}/ai-tools-relabel-tree -- "${canonical}" 2>&1 >/dev/null) || walk_rc=$?
                case "${walk_rc}" in
                    0) ;;
                    4) mount=$(stat -c '%%m' -- "${canonical}" 2>/dev/null || echo /)
                       echo "ai-tools-selinux: WARNING these paths under ${canonical} keep a type the policy no longer defines; each is followed by the find that lists its inode's names:" >&2
                       printf '%s\n' "${walk_lines}" | grep -v '^summary ' | while IFS= read -r line; do
                           [ -n "${line}" ] || continue
                           echo "ai-tools-selinux:   ${line}" >&2
                           inode=$(printf '%s' "${line}" | sed -n 's/.*inode \([0-9][0-9]*\))$/\1/p')
                           [ -z "${inode}" ] || echo "ai-tools-selinux:     sudo find ${mount} -xdev -inum ${inode} -ls" >&2
                       done ;;
                    *) echo "ai-tools-selinux: could not restore the default types under ${canonical}; run: sudo %{ai_libexecdir}/ai-tools-relabel-tree -- ${canonical}" >&2 ;;
                esac
            elif command -v restorecon >/dev/null 2>&1; then
                restorecon -R "${tree}" >/dev/null 2>&1 \
                    || echo "ai-tools-selinux: could not restore the default types under ${tree}; run: sudo restorecon -R ${tree}" >&2
            fi
        done
    fi
    fi
fi

%post -n ai-tools-integration-nodejs
# Enable the root-side relabel watcher (system unit). The nvm-update.timer is a `--user unit`
# enabled in the sandbox account's own instance by ai-tools-bootstrap, which is where that
# instance is brought up with linger -- a scriptlet cannot reliably reach it.
%systemd_post ai-tools-relabel.path
# Create the updater's last-run stamp (%ghost, so rpm owns the path without shipping content). The
# state directory is root-owned and not group-writable on purpose, so nvm-update.sh can only
# REWRITE this inode, never create it -- which is exactly what keeps the surface to one file. Owned
# by the sandbox account (the writer) with group ai-ops (the readers). Idempotent; an existing
# stamp keeps its content, and a %ghost path is not removed on upgrade.
if [ -d /var/opt/ai-tools/state ]; then
    [ -e /var/opt/ai-tools/state/nvm-update.status ] \
        || : > /var/opt/ai-tools/state/nvm-update.status
    chown ai-tools:ai-ops /var/opt/ai-tools/state/nvm-update.status 2>/dev/null || :
    chmod 0640 /var/opt/ai-tools/state/nvm-update.status 2>/dev/null || :
fi

%preun -n ai-tools-integration-nodejs
%systemd_preun ai-tools-relabel.path

%postun -n ai-tools-integration-nodejs
%systemd_postun_with_restart ai-tools-relabel.path

%posttrans -n ai-tools-integration-nodejs
# Start the relabel watcher so it is live without a reboot -- the twin of ai-tools-base's
# posttrans starting the handback socket. The nodejs post scriptlet only ENABLES the unit
# (applies the preset); a .path unit must be started to begin watching, and until it does a Node
# auto-upgrade that repoints the launcher goes unwatched and the next launch fail-closes on a
# bin_t entrypoint. posttrans runs after the systemd daemon-reload file trigger, so the unit is
# known. Idempotent; guarded so a systemd-less build/image fails soft.
# (No macro names in this comment: rpm expands macros inside scriptlet comments too.)
systemctl start ai-tools-relabel.path 2>/dev/null || :
# The nvm-update units are `--user` units of the sandbox account, and the systemd file triggers reload
# the system manager alone: a running user manager keeps the unit text it loaded until it is told.
# Reached over the machine transport while that manager runs; where it does not run, no loaded unit
# is stale and nothing is said. A reload that fails while it runs leaves the units this transaction
# replaced unloaded until the next reload, and is reported with the command that repeats it, under
# the code install.sh defines for its own reload; the transaction completes either way.
_nvm_uid="$(id -u ai-tools 2>/dev/null)" || _nvm_uid=""
if [ -n "${_nvm_uid}" ] && systemctl is-active --quiet "user@${_nvm_uid}.service" 2>/dev/null; then
    systemctl --user -M ai-tools@.host daemon-reload 2>/dev/null \
        || printf 'MSG-M2U5\nai-tools-integration-nodejs: could not reload the systemd --user manager of ai-tools, which keeps running the nvm-update units it loaded before this transaction -- run: sudo systemctl --user -M ai-tools@.host daemon-reload\n' >&2
fi
:

%post -n ai-tools-integration-dotnet
# Bring the sandbox-side dotnet state tree (writable NuGet cache, read-only shared tools) the
# session-env fragment relies on to its layout rows, then SELinux-label it. Offline + idempotent;
# the command recognizes a host with no enforcing ai-tools policy and skips labelling there rather
# than failing. Not the network tool install -- that stays the operator's
# `atr admin dotnet tools install`.
#
# The command fragment is exec'd at its own path rather than through ai-tools-admin: this package
# ships it, so its presence is what the guard tests, and the dispatch would add a discovery step
# to reach a file already known here.
#
# The failure is NOT swallowed: a half-provisioned integration that looks installed surfaces later
# as an opaque denial inside a confined session. The command prints the cause on stderr, which
# the scriptlet keeps, and logs it
# (journald + /var/log/ai-tools/dotnet.log); the scriptlet reports the remedy and exits non-zero,
# so rpm records a scriptlet failure against this package alone -- the transaction still
# completes, which is what a weakly-pulled optional integration should do to the rest of the stack.
if [ -x %{ai_libdir}/admin-commands.d/dotnet ]; then
    %{ai_libdir}/admin-commands.d/dotnet bootstrap >/dev/null || {
        echo "ai-tools-integration-dotnet: provisioning failed -- the line above names the cause; see also 'journalctl -t ai-tools-dotnet'" >&2
        echo "ai-tools-integration-dotnet: fix the cause and re-run: atr admin dotnet bootstrap" >&2
        exit 1
    }
fi

%postun -n ai-tools-integration-dotnet
# On final erase, unload this integration's SELinux layout module: it only types the .NET
# build-output directories, for a toolchain the host no longer integrates. The type it maps to
# belongs to the core, so labels already applied stay valid
# and no relabel is needed. Guarded so a host without the policy tooling no-ops.
if [ "$1" -eq 0 ] && command -v semodule >/dev/null 2>&1; then
    semodule -l 2>/dev/null | grep -qx ai_tools_dotnet && semodule -r ai_tools_dotnet >/dev/null 2>&1 || :
fi

%post -n ai-tools-integration-typesafe
# rpm on EL10 drops the setgid bit %%attr declares on a directory, so the state root's mode is
# re-asserted here (the usage log inside it is then group-owned by the sandbox group).
chmod 2770 /opt/ai-tools/integrations/typesafe 2>/dev/null || :
# Seed the ai-tools-typesafe-filter skill this package ships into the shared skills root, then
# reconcile, which links it into every enabled agent's skills directory. Base's %%post seeds the same
# datadir, but on a first install it runs before this package's files are on disk -- so this package
# places its own asset, with the same lib under an explicit bash and the same pre-answered confirm
# (base's %%post says why). Every other skill in the datadir is already at its live version, so
# the pass leaves it alone. The seed and the reconcile run under the assets lock, as in base's %%post.
if command -v bash >/dev/null 2>&1; then
    AI_TOOLS_ASSUME_YES=1 bash -c '. /usr/local/lib/ai-tools/msg.lib.sh; . /usr/local/lib/ai-tools/conf.lib.sh; . /usr/local/lib/ai-tools/managed-assets.lib.sh; declare -F ai_tools_managed_assets__lock ai_tools_managed_assets__seed_assets_locked ai_tools_managed_assets__unlock >/dev/null 2>&1 || { echo "ai-tools: skipped: the installed ai-tools-base library does not define a function this package version calls, so the installed version runs the step from its own scriptlet" >&2; exit 0; }; ai_tools_managed_assets__lock || exit 0; ai_tools_managed_assets__seed_assets_locked "$1" /opt/ai-tools ai-tools skills; "$2" assets reconcile >/dev/null 2>&1 || :; ai_tools_managed_assets__unlock' _ %{_datadir}/ai-tools %{ai_libexecdir}/ai-tools-admin || :
fi

%postun -n ai-tools-integration-typesafe
# On final erase, withdraw the skill this package seeded: the live copy is not rpm-owned, so it
# is moved to /opt/ai-tools/retired the way base withdraws a dropped asset, and each agent's link
# to it goes in the reconcile's pass over links whose target is gone. An operator's own
# ai-tools-typesafe-filter (no managed marker) is kept. The credential file and the state root
# stay, as every integration's state does.
if [ "$1" -eq 0 ] && [ -r /usr/local/lib/ai-tools/managed-assets.lib.sh ] && command -v bash >/dev/null 2>&1; then
    bash -c '. /usr/local/lib/ai-tools/msg.lib.sh; . /usr/local/lib/ai-tools/conf.lib.sh; . /usr/local/lib/ai-tools/managed-assets.lib.sh; declare -F ai_tools_managed_assets__lock ai_tools_managed_assets__withdraw_asset_locked ai_tools_managed_assets__unlock >/dev/null 2>&1 || { echo "ai-tools: skipped: the installed ai-tools-base library does not define a function this package version calls, so the installed version runs the step from its own scriptlet" >&2; exit 0; }; ai_tools_managed_assets__lock || exit 0; ai_tools_managed_assets__withdraw_asset_locked /opt/ai-tools skills ai-tools-typesafe-filter "package removed"; "$1" assets reconcile >/dev/null 2>&1 || :; ai_tools_managed_assets__unlock' _ %{ai_libexecdir}/ai-tools-admin || :
fi

%post -n ai-tools-agents-claude-code-restricted
# Register this agent's SELinux entrypoint file-context and label whatever it matches. The base
# policy is agent-agnostic (see selinux/policy/ai_tools.fc): the pattern comes from this package's
# own manifest, and the helper maps it to the base's ai_tools_exec_t as a local rule, so a
# session's domain transition fires. Offline and idempotent; it no-ops when SELinux or the
# ai_tools module is inactive, and when the toolchain is not provisioned yet (a fresh install --
# ai-tools-bootstrap relabels the entrypoint it installs).
#
# Not swallowed: an entrypoint that stays mislabelled means ai-tools-run refuses every launch, so
# the scriptlet reports the remedy and exits non-zero rather than leaving that to be discovered
# at the first `claude`.
# PIN_REUSE: this scriptlet must finish quickly and must succeed offline, and a package upgrade
# usually leaves the npm-installed entrypoint untouched. It therefore answers from the existing pin
# when the version, the declared verification inputs (this package ships the signing key, so a key
# change invalidates them) and the entrypoint's bytes are all unchanged; anything else re-fetches
# and re-verifies.
# The helper's status is the scriptlet's, taken at the END: the steps after it (the asset links,
# the orientation link, the .rpmnew notice) are this package's whatever the relabel did, and a
# session open at upgrade time makes the helper exit non-zero for a config directory it left.
relabel_rc=0
if [ -x %{ai_libexecdir}/ai-tools-relabel-agent ]; then
    AI_TOOLS_ENTRYPOINT_PIN_REUSE=1 %{ai_libexecdir}/ai-tools-relabel-agent >/dev/null || {
        relabel_rc=$?
        echo "ai-tools-agents-claude-code-restricted: entrypoint labelling failed; see 'journalctl -t ai-tools-relabel-agent'" >&2
        echo "ai-tools-agents-claude-code-restricted: fix the cause and re-run: atr admin system entrypoints relabel" >&2
    }
fi
# Link the shared assets into the directories each enabled agent reads them from: skills into
# skills/, subagent definitions into agents/ -- the name Claude Code uses for what this project
# calls a subagent. The assets reconcile owns every agent's links, and this scriptlet runs it; an
# agent not enabled yet gets its links from the reconcile the toolchain bootstrap runs once it is. Best-effort and idempotent; a real entry already there is kept.
%{ai_libexecdir}/ai-tools-admin assets reconcile >/dev/null 2>&1 || :
# The shared orientation text is one file, linked under the name THIS agent reads as user-scope
# instructions (its manifest's memory_file), so a session in any project starts knowing which
# commands are refused and which paths it cannot reach. A real file already at that path wins.
if [ -f /opt/ai-tools/orientation/AGENTS.md ] && command -v bash >/dev/null 2>&1; then
    bash -c ". /usr/local/lib/ai-tools/msg.lib.sh; . /usr/local/lib/ai-tools/managed-assets.lib.sh; declare -F ai_tools_managed_assets__link_agent_memory >/dev/null 2>&1 || { echo 'ai-tools: skipped: the installed ai-tools-base library does not define a function this package version calls, so the installed version runs the step from its own scriptlet' >&2; exit 0; }; ai_tools_managed_assets__link_agent_memory /opt/ai-tools/orientation/AGENTS.md /opt/ai-tools/.claude CLAUDE.md ai-tools" >/dev/null 2>&1 || :
fi
# settings.json is %config(noreplace), so a host that tuned its permission rules keeps them and rpm
# parks this version's copy as .rpmnew. Choosing between the two is the operator's call, made
# through `atr admin system post-upgrade` -- a scriptlet does not edit a config file. Say so here,
# because leaving it costs silently: a hook this version ships installs its body and its data, and
# no event invokes it until its DECLARATION reaches settings.json.
if [ -f /opt/ai-tools/.claude/settings.json.rpmnew ]; then
    echo "ai-tools: settings.json.rpmnew is waiting -- this version's hook declarations are not in"
    echo "  your settings.json yet, so the hooks they declare never run. Merge them with:"
    echo "    atr admin system post-upgrade"
fi
exit "${relabel_rc}"

%preun -n ai-tools-agents-claude-code-restricted
# On final erase, drop the entrypoint file-context rule this package registered and restore
# default labels on what it matched -- the type it names belongs to ai-tools-base, which the host
# may erase next, and a local rule naming an undefined type breaks later relabels. Runs in %preun,
# not %postun, because the pattern is read from this package's manifest, which is still on disk
# here. The npm package this agent installed into the sandbox toolchain goes the same way, with its
# launcher link: once the manifest is gone no reader knows the package name, and a package left
# behind keeps an entrypoint a session can exec (toolchain.lib.sh). Run AS the sandbox account, the
# tree's owner, through ai_tools_sandbox_exec__run_as_sandbox (sandbox-exec.lib.sh: no terminal, no inherited
# descriptor, a clean environment), offline (npm uninstall does not reach a registry), and best-effort (`|| :`), so
# the erase completes whatever it prints; a removal deferred under a live session is left for
# the next update run. The relabel helper's stderr reaches the transaction output: a session open
# at erase time leaves its config directory labelled, and the restorecon the operator then owes is
# printed on that stream alone.
if [ "$1" -eq 0 ]; then
    [ -x %{ai_libexecdir}/ai-tools-relabel-agent ] \
        && %{ai_libexecdir}/ai-tools-relabel-agent --remove claude-code >/dev/null || :
    if [ -r /usr/local/lib/ai-tools/sandbox-exec.lib.sh ] && [ -r /usr/local/lib/ai-tools/toolchain.lib.sh ] && id ai-tools >/dev/null 2>&1; then
        bash -c '. /usr/local/lib/ai-tools/sandbox-exec.lib.sh; declare -F ai_tools_sandbox_exec__run_as_sandbox >/dev/null 2>&1 || { echo "skipped: the installed ai-tools-base library does not define a function this package version calls, so the installed version runs the step from its own scriptlet" >&2; exit 0; }; ai_tools_sandbox_exec__run_as_sandbox ai-tools bash -c ". /usr/local/lib/ai-tools/toolchain.lib.sh; declare -F ai_tools_toolchain__erase_agent_package >/dev/null 2>&1 || exit 0; ai_tools_toolchain__erase_agent_package /opt/ai-tools/.nvm claude-code"' 2>&1 | sed 's/^/ai-tools: /' || :
    fi
    rm -f /opt/ai-tools/bin/claude
fi

%triggerin -n ai-tools-agents-claude-code-restricted -- ai-tools-integration-typesafe
# A typesafe decide call sends listing lines off the host, so settings.json asks before each
# one. A kept settings.json does not gain that entry on upgrade: `atr admin system
# post-upgrade` merges hook declarations alone, and a scriptlet does not edit a config file. So
# name the line to add. rpm runs this when either package is installed or upgraded while
# the other is installed, with the files of both on disk. Read-only, and a warning only.
if [ -r /usr/local/lib/ai-tools/settings-merge.lib.sh ] && command -v bash >/dev/null 2>&1; then
    bash -c '. /usr/local/lib/ai-tools/settings-merge.lib.sh 2>/dev/null || exit 0
        declare -F ai_tools_settings_merge__find_ask_gaps ai_tools_settings_merge__format_ask_fix >/dev/null 2>&1 || { echo "ai-tools: skipped: the installed ai-tools-base library does not define a function this package version calls, so the installed version runs the step from its own scriptlet" >&2; exit 0; }
        settings=/opt/ai-tools/.claude/settings.json
        [ -f "${settings}" ] || exit 0
        gaps="$(ai_tools_settings_merge__find_ask_gaps "${settings}")" || { echo "ai-tools: the ask entries in ${settings} were not checked -- jq is missing or the file is not valid JSON"; exit 0; }
        [ -n "${gaps}" ] || exit 0
        mapfile -t entries <<< "${gaps}"
        echo "ai-tools: ${settings} runs these commands without asking, and each one sends data off the host:"
        for entry in "${entries[@]}"; do echo "    ${entry}"; done
        ai_tools_settings_merge__format_ask_fix "${settings}" "${entries[@]}" | { IFS= read -r where && echo "  to have it ask, ${where}"; while IFS= read -r line; do echo "      ${line}"; done; }
        echo "  then check it with: atr admin system post-upgrade"' || :
fi

%post -n ai-tools-agents-codex-restricted
# Register this agent's SELinux entrypoint file-context and label whatever it matches, as the
# claude-code scriptlet does: the pattern comes from this package's manifest and names the vendor
# binary the launcher is re-linked at. Offline and idempotent; no-ops while the toolchain is not
# provisioned. Not swallowed: a mislabelled entrypoint refuses every launch, so the remedy is
# reported and the scriptlet exits non-zero -- at its END, so the steps after it still run: a
# session open at upgrade time makes the helper exit non-zero for a config directory it left. No
# release-signing key ships for codex, so the pin reuse the claude scriptlet asks for has no pin
# to reuse and is not requested.
relabel_rc=0
if [ -x %{ai_libexecdir}/ai-tools-relabel-agent ]; then
    %{ai_libexecdir}/ai-tools-relabel-agent >/dev/null || {
        relabel_rc=$?
        echo "ai-tools-agents-codex-restricted: entrypoint labelling failed; see 'journalctl -t ai-tools-relabel-agent'" >&2
        echo "ai-tools-agents-codex-restricted: fix the cause and re-run: atr admin system entrypoints relabel" >&2
    }
fi
# The base pins the 3770 setgid+sticky mode of an ENABLED agent's config directory only, and this
# agent ships disabled, so its own package holds the mode: rpm on EL10 drops setgid from a %%attr
# directory mode, hence the chmod here and again in %%posttrans (which one survives is rpm-dependent).
chmod 3770 /opt/ai-tools/.codex 2>/dev/null || :
# The shared skills reach codex through its admin scope, /etc/codex/skills, rather than through a
# directory inside .codex: a symlink to the live shared root when the path is free. A host that
# already holds something there keeps it -- a directory of its own gets the shared assets linked
# into it one per free name, a link elsewhere and a file are left alone -- and each outcome is
# reported. Reuses the base's seeder lib under an explicit bash (a %%post scriptlet runs under
# /bin/sh). The install never fails on it.
if [ -d /opt/ai-tools/skills ] && command -v bash >/dev/null 2>&1; then
    bash -c ". /usr/local/lib/ai-tools/msg.lib.sh; . /usr/local/lib/ai-tools/managed-assets.lib.sh; declare -F ai_tools_managed_assets__link_shared_root >/dev/null 2>&1 || { echo 'ai-tools: skipped: the installed ai-tools-base library does not define a function this package version calls, so the installed version runs the step from its own scriptlet' >&2; exit 0; }; ai_tools_managed_assets__link_shared_root /opt/ai-tools/skills %{_sysconfdir}/codex/skills ai-tools %{_datadir}/ai-tools/skills/README.md" 2>/dev/null || :
fi
# The shared orientation text, linked under the name THIS agent reads as its global instructions
# (its manifest's memory_file, AGENTS.md at the root of CODEX_HOME). A real file already there wins.
if [ -f /opt/ai-tools/orientation/AGENTS.md ] && command -v bash >/dev/null 2>&1; then
    bash -c ". /usr/local/lib/ai-tools/msg.lib.sh; . /usr/local/lib/ai-tools/managed-assets.lib.sh; declare -F ai_tools_managed_assets__link_agent_memory >/dev/null 2>&1 || { echo 'ai-tools: skipped: the installed ai-tools-base library does not define a function this package version calls, so the installed version runs the step from its own scriptlet' >&2; exit 0; }; ai_tools_managed_assets__link_agent_memory /opt/ai-tools/orientation/AGENTS.md /opt/ai-tools/.codex AGENTS.md ai-tools" >/dev/null 2>&1 || :
fi
# The two managed files are %config(noreplace): a host that edited one keeps it, and rpm parks this
# version's copy as .rpmnew. Say so, because a key this version adds is not in the live file until
# the operator merges it, and codex reads only the live file.
for f in requirements.toml managed_config.toml; do
    if [ -f "%{_sysconfdir}/codex/${f}.rpmnew" ]; then
        echo "ai-tools: %{_sysconfdir}/codex/${f}.rpmnew is waiting -- this version's keys are not in the live"
        echo "  ${f} yet; compare the two and carry the keys over (codex reads the live file alone)"
    fi
done
exit "${relabel_rc}"

%posttrans -n ai-tools-agents-codex-restricted
# The fail-safe for the 3770 mode of this agent's config directory (see %%post).
chmod 3770 /opt/ai-tools/.codex 2>/dev/null || :

%preun -n ai-tools-agents-codex-restricted
# On final erase, drop the entrypoint file-context rule this package registered (the pattern is
# read from this package's manifest, still on disk in %%preun), and remove the skills link the
# %%post created -- the link to the shared root, or our links inside a host-owned /etc/codex/skills.
# Anything the host placed there is left as it is; the shared root belongs to the base. The relabel
# helper's stderr reaches the transaction output, as in the claude-code %%preun.
if [ "$1" -eq 0 ]; then
    [ -x %{ai_libexecdir}/ai-tools-relabel-agent ] \
        && %{ai_libexecdir}/ai-tools-relabel-agent --remove codex >/dev/null || :
    if [ -r /usr/local/lib/ai-tools/managed-assets.lib.sh ] && command -v bash >/dev/null 2>&1; then
        bash -c ". /usr/local/lib/ai-tools/msg.lib.sh; . /usr/local/lib/ai-tools/managed-assets.lib.sh; declare -F ai_tools_managed_assets__unlink_shared_root >/dev/null 2>&1 || { echo 'ai-tools: skipped: the installed ai-tools-base library does not define a function this package version calls, so the installed version runs the step from its own scriptlet' >&2; exit 0; }; ai_tools_managed_assets__unlink_shared_root /opt/ai-tools/skills %{_sysconfdir}/codex/skills %{_datadir}/ai-tools/skills/README.md" >/dev/null 2>&1 || :
    fi
    # The npm package and its launcher link, as the claude-code %%preun removes its own (the
    # reasoning is there): as the sandbox account, offline, best-effort.
    if [ -r /usr/local/lib/ai-tools/sandbox-exec.lib.sh ] && [ -r /usr/local/lib/ai-tools/toolchain.lib.sh ] && id ai-tools >/dev/null 2>&1; then
        bash -c '. /usr/local/lib/ai-tools/sandbox-exec.lib.sh; declare -F ai_tools_sandbox_exec__run_as_sandbox >/dev/null 2>&1 || { echo "skipped: the installed ai-tools-base library does not define a function this package version calls, so the installed version runs the step from its own scriptlet" >&2; exit 0; }; ai_tools_sandbox_exec__run_as_sandbox ai-tools bash -c ". /usr/local/lib/ai-tools/toolchain.lib.sh; declare -F ai_tools_toolchain__erase_agent_package >/dev/null 2>&1 || exit 0; ai_tools_toolchain__erase_agent_package /opt/ai-tools/.nvm codex"' 2>&1 | sed 's/^/ai-tools: /' || :
    fi
    rm -f /opt/ai-tools/bin/codex
fi

# ─────────────────────────────────────────────────────────────────────────────
# File lists
# ─────────────────────────────────────────────────────────────────────────────
%files
%doc docs README.md

# The module files come from the list %%install wrote (`-f`): one line per module the build derived.
%files -n ai-tools-selinux -f selinux-files.list
%license LICENSES/GPL-2.0-or-later.txt
%dir %{_datadir}/selinux/packages/ai-tools

%files -n ai-tools-base
%license LICENSE
%dir %attr(0750, root, root) %{ai_libexecdir}
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-chown
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-setgid
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-setfacl
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-unclaim
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-lockdown
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-relabel
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-relabel-tree
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-safedir
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-reclaim
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-allowlist
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-audit
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-stop
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-admin
%{_sbindir}/ai-tools-admin
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-handback
%attr(0755, root, root) %{ai_bindir}/ai-tools
%attr(0755, root, root) %{ai_bindir}/ai-tools-launch
%{_sbindir}/ai-tools
%attr(0755, root, root) %{ai_bindir}/atr
%{_sbindir}/atr
%dir %attr(0755, root, root) /usr/local/share/bash-completion
%dir %attr(0755, root, root) %{ai_bashcompdir}
%attr(0644, root, root) %{ai_bashcompdir}/atr
%{ai_bashcompdir}/ai-tools
%{ai_bashcompdir}/ai-tools-admin
%attr(0644, root, root) %{ai_mandir}/man1/ai-tools.1*
%attr(0644, root, root) %{ai_mandir}/man1/atr.1*
%attr(0644, root, root) %{ai_mandir}/man5/ai-tools-operator.conf.5*
%attr(0644, root, root) %{ai_mandir}/man5/ai-tools-providers.5*
%attr(0644, root, root) %{ai_mandir}/man5/ai-tools-project-registry.5*
%attr(0644, root, root) %{ai_mandir}/man5/ai-tools-secret-patterns.5*
%attr(0644, root, root) %{ai_mandir}/man5/ai-tools-custom-claude-endpoint.conf.5*
%attr(0644, root, root) %{ai_mandir}/man5/ai-tools-records.5*
%attr(0644, root, root) %{ai_mandir}/man5/ai-tools-assets.5*
%attr(0644, root, root) %{ai_mandir}/man7/ai-tools-messages.7*
%attr(0644, root, root) %{ai_mandir}/man8/ai-tools-admin.8*
%attr(0644, root, root) %{ai_mandir}/man8/atr.8*
%attr(0750, root, ai-tools) %{ai_bindir}/ai-tools-handback-client
%dir %attr(0751, root, ai-tools) %{ai_libdir}
%attr(0644, root, root) %{ai_libdir}/log.lib.sh
%attr(0644, root, root) %{ai_libdir}/msg.lib.sh
%attr(0644, root, root) %{ai_libdir}/skip-dirs.lib.sh
%attr(0644, root, root) %{ai_libdir}/session-sweep.lib.sh
%attr(0644, root, root) %{ai_libdir}/owner-only.lib.sh
%attr(0644, root, root) %{ai_libdir}/project-permissions.lib.sh
%attr(0644, root, root) %{ai_libdir}/relabel.lib.sh
%attr(0644, root, root) %{ai_libdir}/secret-patterns.lib.sh
%attr(0644, root, root) %{ai_libdir}/operator.lib.sh
%attr(0644, root, root) %{ai_libdir}/control-plane.lib.sh
%attr(0644, root, root) %{ai_libdir}/managed-assets.lib.sh
%attr(0644, root, root) %{ai_libdir}/safe-paths.lib.sh
%attr(0644, root, root) %{ai_libdir}/launch-wrapper.lib.sh
%attr(0644, root, root) %{ai_libdir}/confinement.lib.sh
%attr(0644, root, root) %{ai_libdir}/npm-verify.lib.sh
%attr(0644, root, root) %{ai_libdir}/openpgp.lib.sh
%attr(0644, root, root) %{ai_libdir}/entrypoint-verify.lib.sh
%attr(0644, root, root) %{ai_libdir}/assets-verify.lib.sh
%attr(0644, root, root) %{ai_libdir}/assets.lib.sh
%attr(0644, root, root) %{ai_libdir}/conf.lib.sh
%attr(0644, root, root) %{ai_libdir}/settings-merge.lib.sh
%attr(0644, root, root) %{ai_libdir}/providers.lib.sh
%attr(0644, root, root) %{ai_libdir}/ancestor-config.lib.sh
%attr(0644, root, root) %{ai_libdir}/sandbox-exec.lib.sh
%attr(0644, root, root) %{ai_libdir}/sessions.lib.sh
%attr(0644, root, root) %{ai_libdir}/toolchain.lib.sh
%attr(0644, root, root) %{ai_libdir}/cache-cleanup.lib.sh
%attr(0644, root, root) %{ai_libdir}/selinux-groups.lib.sh
%attr(0644, root, root) %{ai_libdir}/filters.lib.sh
%attr(0644, root, root) %{ai_libdir}/services.lib.sh
%attr(0644, root, root) %{ai_libdir}/path-order.lib.sh
%attr(0644, root, root) %{ai_libdir}/agent-installs.lib.sh
%attr(0644, root, root) %{ai_libdir}/records-base.lib.sh
%attr(0644, root, root) %{ai_libdir}/records-tsv.lib.sh
%attr(0644, root, root) %{ai_libdir}/help.lib.sh
%attr(0644, root, root) %{ai_libdir}/layout.lib.sh
%dir %attr(0755, root, root) %{ai_libdir}/keys
%attr(0644, root, root) %{ai_libdir}/keys/dagnodes-package-signing.asc
%attr(0644, root, root) %{ai_libdir}/keys/dagnodes-package-signing.gpg
%dir %attr(0755, root, root) %{ai_libdir}/assets-bindings.d
%attr(0644, root, root) %{ai_libdir}/assets-bindings.d/core.conf
%attr(0644, root, root) %{ai_libdir}/assets-bindings.d/ai-tools.conf
%dir %attr(0755, root, root) %{ai_libdir}/agents.d
%dir %attr(0755, root, root) %{ai_libdir}/integrations.d
%dir %attr(0755, root, root) %{ai_libdir}/session-env.d
%dir %attr(0755, root, root) %{ai_libdir}/launch.d
%dir %attr(0755, root, root) %{ai_libdir}/admin-commands.d
%dir %attr(0755, root, root) %{ai_libdir}/filters.d
%attr(0644, root, root) %{ai_libdir}/filters.d/base.rules
%attr(0550, root, ai-tools) /opt/ai-tools/bin/ai-tools-run
%attr(0644, root, root) %{ai_libdir}/path-order.sh
%{_unitdir}/ai-tools-handback.socket
%{_unitdir}/ai-tools-handback@.service
%{_presetdir}/85-ai-tools.preset
# Plain %config (replace on upgrade), NOT noreplace: the file is host-identical by
# construction (@SANDBOX_*@ substituted to the constant ai-tools at %build, %ai-ops literal),
# so it does not hold operator config to preserve. Replace guarantees the guardrail -- including
# the sudoers path of the root relabel-agent rule -- always matches the shipped version instead
# of drifting under noreplace: on the unmodified host rpm sees on-disk == prior-packaged and
# replaces silently; on a hand-edited host it parks the old file as .rpmsave (ignored by sudo,
# which skips dotted names), so no stale-path rule ever stays active. %posttrans is the fail-safe
# for a host that upgraded while still on the old noreplace file.
%config %attr(0440, root, root) %{_sysconfdir}/sudoers.d/ai-tools
%dir %attr(0755, root, root) %{_sysconfdir}/ai-tools
%config(noreplace) %attr(0644, root, root) %{_sysconfdir}/ai-tools/operator.conf
%dir %attr(0755, root, root) %{_sysconfdir}/ai-tools/assets-bindings.d
%{_sysusersdir}/ai-tools.conf
%dir %attr(2750, root, ai-tools) /var/opt/ai-tools
%dir %attr(2770, root, ai-tools) /var/opt/ai-tools/sandbox-projects
%attr(0640, root, ai-tools) /var/opt/ai-tools/README.md
# Operator-readable state written BY the sandbox account: the last-run stamps of the units that
# live in that account's own `systemd --user manager`, which `atr status` cannot query from
# the operator's session (services.lib.sh reads them). root owns the directory and it is NOT
# group-writable -- the account gets traverse only, so it cannot add, unlink, rename, or
# symlink-swap anything here. Each stamp is created by the owning package's %post and rewritten in
# place by its writer, which confines the added surface to that one file's contents. Readers reach
# it through the g:ai-ops:r-x ACL %post applies (%files cannot express an ACL).
%dir %attr(0750, root, ai-tools) /var/opt/ai-tools/state
%dir %attr(0755, root, root) /var/opt/ai-tools/state/entrypoint-pin.d
%dir %attr(0755, root, root) /var/opt/ai-tools/state/entrypoint-label.d
%dir %attr(0755, root, root) /var/opt/ai-tools/state/entrypoint-stale.d
# The cache cleanup state and its admission lock (updater.rule.md); %post creates both.
%ghost %attr(0640, ai-tools, ai-ops) /var/opt/ai-tools/state/cache-cleanup.status
%ghost %attr(0440, root, ai-tools) /var/opt/ai-tools/state/cache-cleanup.lock
%dir %attr(0700, root, root) /var/log/ai-tools
%ghost %attr(0600, root, root) /var/log/ai-tools/chown.log
%ghost %attr(0600, root, root) /var/log/ai-tools/setgid.log
%ghost %attr(0600, root, root) /var/log/ai-tools/setfacl.log
%ghost %attr(0600, root, root) /var/log/ai-tools/symlink.log
%ghost %attr(0600, root, root) /var/log/ai-tools/lockdown.log
%ghost %attr(0600, root, root) /var/log/ai-tools/relabel.log
%ghost %attr(0600, root, root) /var/log/ai-tools/handback.log
%ghost %attr(0600, root, root) /var/log/ai-tools/install.log
%ghost %attr(0600, root, root) /var/log/ai-tools/layout.log
# Control-plane root and dirs are owned root:ai-tools: root owns the locked control files, the
# agent reaches its state through group ai-tools, and the o+x search bits on the home and bin let
# an operator readlink the launcher without reading anything deeper. ai-tools-bootstrap populates
# the agent's own subtrees (.nvm/.cache/...) under the home as the sandbox account.
%dir %attr(2751, root, ai-tools) /opt/ai-tools
%dir %attr(0551, root, ai-tools) /opt/ai-tools/bin
# Shared asset roots: one place for each kind of agent-agnostic content; every agent's config
# directory carries symlinks into them (control-plane.lib.sh CP_SHARED_SKILLS /
# CP_SHARED_SUBAGENTS). The seeded assets inside are NOT rpm-owned, like the other control-plane
# content, so an erase preserves operator updates.
%dir %attr(0750, root, ai-tools) /opt/ai-tools/skills
%dir %attr(0750, root, ai-tools) /opt/ai-tools/subagents
%dir %attr(0750, root, ai-tools) /opt/ai-tools/orientation
# The integration state root (see the .fc rule): base owns it, each integration package owns its
# own directory inside it, and the state within is runtime data -- not rpm-owned, so an erase
# leaves a restore cache alone.
%dir %attr(0750, root, ai-tools) /opt/ai-tools/integrations
# Pristine reseed sources (rpm-owned) for every shared kind. A skill an integration package ships
# sits in the same datadir, since the seeder reads one pristine root; that package owns its
# directory and base excludes it here.
%{_datadir}/ai-tools/skills
%exclude %{_datadir}/ai-tools/skills/ai-tools-typesafe-filter
%{_datadir}/ai-tools/subagents
%{_datadir}/ai-tools/orientation
# /opt/ai-tools/.gitignore and .gitconfig are deliberately NOT listed here: rpm-owning them
# would delete them on erase. They are scriptlet-managed (%post reseed-if-missing) so an erase
# preserves the operator's copies. The canonical .gitignore reseed source ships read-only here.
%dir %{_datadir}/ai-tools
%{_datadir}/ai-tools/gitignore
%dir %attr(0755, root, root) %{_datadir}/ai-tools/audit
%attr(0644, root, root) %{_datadir}/ai-tools/audit/ai-tools-cmd.rules.example

%files -n ai-tools-integration
# Umbrella metapackage: no files of its own; weakly pulls the ai-tools-integration-* members.

%files -n ai-tools-integration-nodejs
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-launcher-symlink
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-relabel-agent
%attr(0750, root, root) %{ai_libexecdir}/ai-tools-bootstrap
%attr(0550, root, ai-tools) /opt/ai-tools/bin/nvm-update.sh
# The updater's last-run stamp: rewritten by nvm-update.sh on every exit, read by
# `atr status` (the base's state directory owns the placement). Owned by the sandbox
# account so it may rewrite the contents, group ai-ops so operators read it without joining the
# sandbox group, and no world bits. %ghost with %post creating it: the content is runtime evidence,
# but the inode must exist for the account to write it -- the directory is not group-writable.
%ghost %attr(0640, ai-tools, ai-ops) /var/opt/ai-tools/state/nvm-update.status
%{_userunitdir}/nvm-update.service
%{_userunitdir}/nvm-update.timer
%{_unitdir}/ai-tools-relabel.path
%{_unitdir}/ai-tools-relabel.service

%files -n ai-tools-integration-dotnet
%attr(0644, root, root) %{ai_libdir}/session-env.d/dotnet.env.sh
%attr(0644, root, root) %{ai_libdir}/integrations.d/dotnet.conf
%attr(0644, root, root) %{ai_libdir}/filters.d/dotnet.rules
%attr(0750, root, root) %{ai_libdir}/admin-commands.d/dotnet
%ghost %attr(0600, root, root) /var/log/ai-tools/dotnet.log

%files -n ai-tools-integration-typesafe
%license src%{ai_libdir}/typesafe/LICENSE
# The command, the whole tree: read by node as the sandbox account, written by root alone
# (directories 0755 and files 0644, set in %%install).
%attr(-, root, root) %{ai_libdir}/typesafe
%attr(0644, root, root) %{ai_libdir}/session-env.d/typesafe.env.sh
%attr(0644, root, root) %{ai_libdir}/integrations.d/typesafe.conf
# The credential file: 0640 root:ai-tools because it holds the API key. The endpoints directory is
# owned with the claude-code package, on the same attributes, so it stays owned on a host that
# installs one of the two.
%dir %attr(0755, root, root) %{_sysconfdir}/ai-tools/endpoints
%config(noreplace) %attr(0640, root, ai-tools) %{_sysconfdir}/ai-tools/endpoints/typesafe.conf
%attr(0644, root, root) %{ai_mandir}/man5/ai-tools-typesafe.conf.5*
# The state root: base owns /opt/ai-tools/integrations, this package its own directory inside
# it; the usage log within is runtime data, not rpm-owned.
%dir %attr(2770, root, ai-tools) /opt/ai-tools/integrations/typesafe
# The pristine copy of the skill this package ships, under the shared skills datadir base owns
# (base %%excludes this one directory). Seeded live and linked by this package's %%post.
%{_datadir}/ai-tools/skills/ai-tools-typesafe-filter

%files -n ai-tools-agents
# Umbrella metapackage: no files of its own; weakly pulls the ai-tools-agents-* members.

%files -n ai-tools-agents-claude-code-restricted
# This agent owns its own control-plane directory -- the base owns the home root and bin, and
# pins the mode every agent's config dir carries (control-plane.lib.sh CP_AGENT_CONFIG_MODE), so
# a second agent ships its own directory instead of sharing this one. Setgid+sticky: the agent is
# a group-writer for its session state but cannot unlink the root-owned files in it.
%dir %attr(3770, root, ai-tools) /opt/ai-tools/.claude
%attr(0644, root, root) %{ai_libdir}/agents.d/claude-code.conf
%attr(0644, root, root) %{ai_libdir}/keys/claude-code.asc
%attr(0644, root, root) %{ai_libdir}/session-env.d/claude-code.pins.env.sh
%attr(0644, root, root) %{ai_libdir}/session-env.d/claude-code.env.sh
%attr(0644, root, root) %{ai_libdir}/claude-prompt.lib.sh
%attr(0644, root, root) %{ai_libdir}/claude-endpoint.lib.sh
%{ai_bindir}/claude
%attr(0644, root, root) %{ai_libdir}/launch.d/claude-code.sh
# Custom system prompt: an inert, editable default under a dedicated /etc/ai-tools/prompts. The
# custom API endpoint: a dedicated /etc/ai-tools/endpoints holding the endpoint file, which is
# 0640 root:ai-tools because it may carry a bearer token (not world-readable, unlike operator.conf).
%dir %attr(0755, root, root) %{_sysconfdir}/ai-tools/prompts
%config(noreplace) %attr(0640, root, ai-tools) %{_sysconfdir}/ai-tools/prompts/claude-system-prompt.md
%dir %attr(0755, root, root) %{_sysconfdir}/ai-tools/endpoints
%config(noreplace) %attr(0640, root, ai-tools) %{_sysconfdir}/ai-tools/endpoints/custom-claude-endpoint.conf
%attr(0750, root, ai-tools) /opt/ai-tools/.claude/post-tool-hook.sh
%attr(0750, root, ai-tools) /opt/ai-tools/.claude/session-hook.sh
%attr(0750, root, ai-tools) /opt/ai-tools/.claude/filter-hook.sh
%config(noreplace) %attr(0640, root, ai-tools) /opt/ai-tools/.claude/settings.json

%files -n ai-tools-agents-codex-restricted
# This agent's own control-plane directory, the same shape as .claude: setgid+sticky, so the agent
# writes its state (its login, its logs, its shell snapshots) but cannot unlink the root-owned hooks.
%dir %attr(3770, root, ai-tools) /opt/ai-tools/.codex
%attr(0750, root, ai-tools) /opt/ai-tools/.codex/post-tool-hook.sh
%attr(0750, root, ai-tools) /opt/ai-tools/.codex/session-hook.sh
%attr(0644, root, root) %{ai_libdir}/agents.d/codex.conf
%attr(0644, root, root) %{ai_libdir}/session-env.d/codex.pins.env.sh
%{ai_bindir}/codex
# Codex's managed files, at the fixed path codex reads them from. World-readable data, not secrets:
# they hold the pin and the hook declarations, and no file under /etc/codex carries a guarantee. The
# skills link the %post places is deliberately NOT listed: a listed path would be written over
# whatever a host holds there, and it is removed by %preun only when it is ours.
%dir %attr(0755, root, root) %{_sysconfdir}/codex
%config(noreplace) %attr(0644, root, root) %{_sysconfdir}/codex/requirements.toml
%config(noreplace) %attr(0644, root, root) %{_sysconfdir}/codex/managed_config.toml
# The pristine copies the status reports compare those two against.
%dir %attr(0755, root, root) %{_datadir}/ai-tools/codex
%attr(0644, root, root) %{_datadir}/ai-tools/codex/requirements.toml
%attr(0644, root, root) %{_datadir}/ai-tools/codex/managed_config.toml

# A released entry cites the message codes live at its release, so the reftags check reads what follows as history.
# ref-index: history
%changelog
* Thu Dec 03 2026 dagnodes <tools@dagnodes.org> - 0.31.0-1
- CHANGE: Releases from 0.31.0 are served at pkgs.dagnodes.org and signed by the DagNodes
  package-signing key, primary DA96EBDF01A6A635B1B4C28E4979D56134061DC2. Releases 0.30.x
  and earlier stay at rpm.dagnode.com and keep working as installed.
- CHANGE: To move a host to the new repository, run 'sudo rpm --import
  https://pkgs.dagnodes.org/RPM-GPG-KEY-dagnodes-org', then 'sudo dnf install
  https://pkgs.dagnodes.org/dagnodes-org-release-latest.noarch.rpm' (the fedora/ path on Fedora)
  and 'sudo dnf upgrade --refresh', which brings base and ai-tools-assets-sets-core 0.4.0
  together. 'sudo dnf remove dagnode-release' then drops the previous repository; it is optional.
- CHANGE: The project's home is github.com/dagnodes, its site tools.dagnodes.org and its contact
  tools@dagnodes.org.
- CHANGE: Auto mode is selectable in a Claude Code session, with Shift+Tab; a session still
  starts in manual mode. Edit, NotebookEdit and Write stay confirmed after a switch to auto
  or accept-edits mode. Before, disableAutoMode switched auto mode off. An upgrade keeps your
  /opt/ai-tools/.claude/settings.json and the key with it: remove the key to make auto mode
  selectable.
- CHANGE: A Codex session starts on gpt-6.1-terra at xhigh reasoning effort, and '/model', '-m'
  or '-c' picks another. Before, a session took Codex's own default for the model, low effort.
- CHANGE: The typesafe decide command is typesafe-client-js 0.2.0, a release the DagNodes key
  signed. It behaves as 0.1.2 did and prints the new version.
- DOCS: The Claude Code page holds the permission-mode table, the edit ask entries and the
  host-wide locks in one section.

* Mon Nov 16 2026 dagnode <tools@dagnode.com> - 0.30.0-1
- CHANGE: With AI_TOOLS_REQUIRE_SELINUX=yes, ai-tools-run refuses a launch (MSG-W2G6) on a host
  where SELinux is disabled or the ai_tools policy is not installed. Before, such a host started
  the session with file permissions alone and printed MSG-K6W6, which is removed. The shipped
  operator.conf sets yes, a file without the key reads the same, and an upgrade keeps your file.
  On such a host, enable SELinux in enforcing mode and install ai-tools-selinux. In a container,
  where SELinux reads Disabled, set AI_TOOLS_REQUIRE_SELINUX=no in /etc/ai-tools/operator.conf
  before the upgrade. Update a monitor that matches MSG-K6W6 to watch MSG-W2G6.
- CHANGE: 'atr admin system entrypoints relabel' exits 1, where it exited 0, when it cannot confirm
  the agent's next launch: the file-context database maps the launcher's path to another type, the
  lookup fails, or the scan of the toolchain does not complete. It prints a warning naming the
  path, then ends with MSG-N9B9. MSG-A3B5 is removed: update a monitor that matches it to watch
  MSG-N9B9 and the per-path codes.
- CHANGE: Root helpers search only /usr/sbin, /usr/bin, /sbin and /bin, whatever PATH the caller
  holds, and do not find a tool installed solely under /usr/local. 'atr admin system post-upgrade'
  uses vimdiff when meld is installed only there, and 'atr admin dotnet tools install' stops with
  MSG-N2C6 when dotnet is.
- CHANGE: The label record reads stale when the launcher resolves to a hard link of the entrypoint
  that the agent's manifest does not declare. Before, it read copied.
- CHANGE: 'atr projects remove' of a project in the sandbox area asks for the confirmation and then
  for the project's name, typed in full. '-y' answers both. An in-place removal already asked the
  two questions.
- CHANGE: 'atr stop' lists each project by its full path in the session table, so two checkouts of
  one repository are told apart.
- CHANGE: The orientation text each session reads tells the agent not to set an execute bit, with
  'chmod' or 'git update-index --chmod=+x', and to report the 'chmod ug+x <path>' command for the
  operator to run.
- SECURITY: Every root helper, ai-tools-run and the updater name their interpreter by its path and
  set PATH themselves. Each shell program starts bash with -p, which ignores BASH_ENV and exported
  functions. Before, the caller's PATH chose the commands that ran as root or as ai-tools, on a
  host whose sudoers keeps it or does not set secure_path, and when root ran a helper by hand.
- SECURITY: 'atr admin operators add' and 'install.sh install' refuse to enrol an account that is a
  member of the ai-tools group, or whose primary group holds the ai-tools account. In either case
  the agent can read every file the operator's group permission bits open, a private .git
  included. Each refusal prints the usermod or gpasswd command that corrects the membership. A
  re-run of 'install.sh install' checks operators already enrolled and refuses before its first
  write; a package upgrade does not run the check.
- SECURITY: With AI_TOOLS_REQUIRE_SELINUX=yes on an enforcing host, ai-tools-run refuses a launch
  (MSG-A7E7) when matchpathcon fails or prints no context. Before, it read that failure as a host
  without the compiled policy module and launched with the DAC-only warning. Both status reports
  show the failed lookup as a '?' row and name the refusal.
- SECURITY: The claude-code entrypoint keeps the type ai_tools_exec_t through a relabel of the
  whole host (an autorelabel boot, 'fixfiles'). The package installs the binary under two names,
  and only one had a file-context rule, so such a relabel could change its type and ai-tools-run
  then refused to launch the agent. Each name now has a rule.
- SECURITY: A stale-pin record, such as a signature that did not verify, stays until a run
  verifies the release or records a pin. Before, an unattended relabel that reused the pin cleared
  it without checking anything. A run that cannot verify the release while the binary still
  matches its pin names the record under MSG-E9Y2.
- NEW: 'atr admin system bootstrap' and 'install.sh install' print MSG-F2X6 with the remedies on a
  host where AI_TOOLS_REQUIRE_SELINUX refuses every launch, before the first launch meets it.
- NEW: An agent manifest can declare a second name of its entrypoint with the key
  entrypoint_link_fcontext, held to the rules of entrypoint_fcontext (ai-tools-providers(5)). The
  claude-code manifest declares the name its platform package installs.
- NEW: 'atr status' and 'atr admin status' report an entrypoint name that the file-context
  database maps to a type other than ai_tools_exec_t, and exit 4. 'atr admin system entrypoints
  relabel' prints each such name.
- NEW: ai-tools-run adds pin_dir=override to the 'entrypoint:' audit line of a launch whose caller
  set AI_TOOLS_ENTRYPOINT_PIN_DIR, the variable that moves the directory the pin is read from.
- FIX: After an update the entrypoint reconcile could not verify, the launch refusal (MSG-P9G4)
  names the pinned and the installed release and says to check that the host reaches the vendor's
  release manifest, then run 'atr admin system entrypoints relabel'. Before, it said the binary
  was tampered and named a reinstall, which fetched the same release. Sessions still do not start.
- FIX: A reconcile that cannot verify a release prints a line saying what the next launch does,
  under MSG-E9R7, MSG-Y9F4 or MSG-U6H8 where it refuses. Both status reports describe a stale pin
  by what the record holds, without claiming a refusal the launch does not make.
- FIX: 'atr admin status' reports an entrypoint it cannot hash as UNREADABLE (exit 5), and one
  that does not resolve as not compared. Before, both showed VERIFIED from the pin.
- FIX: On a busy host, a search that found its match could read as a miss. Three effects are fixed:
  'atr projects unclaim' could leave the ai-tools group's ACL entry, the launch wrapper could tell
  an enrolled operator to enrol when only a new login was needed, and 'atr projects push' could
  choose a remote other than origin.
- FIX: 'atr admin system layout', 'atr admin system post-upgrade --check', 'atr audit' and 'atr
  projects claim' retry a read, three times at most, when bash loses the tool's exit status.
  Before, each reported a spurious failed read, and a claim could stop before its first write.
- FIX: The first bootstrap on a fresh host no longer fails intermittently. ai-tools-bootstrap
  refreshes the update timer's stamp, so nvm-update does not start during the run, and enables
  linger for the ai-tools account before any step that runs as that account.
- FIX: The toolchain update (nvm-update) runs under MemoryHigh=2G and MemoryMax=3G. Before,
  MemoryHigh=1G throttled ordinary Node and agent updates.
- FIX: 'install.sh install' compiles the SELinux policy modules on a host without ai-tools-base
  installed. An install that stops partway prints MSG-H4U5: the step that failed, that the host
  holds a partial install, and the command to re-run.
- FIX: A package transaction and 'install.sh' report a failed reload of the ai-tools user manager
  under MSG-M2U5, with the command to run it again. Before, the failure ended 'install.sh'.
- FIX: 'atr projects clone' and 'ai-tools-relabel' label a path when matchpathcon fails. Before,
  both read the failure as a host without the compiled policy module and skipped the label.
- FIX: 'install-selinux.sh list-groups' reports the core module as loaded when it is; before, it
  printed NOT loaded on every host. The installer's permissive-domain check offers 'semodule -r'
  for a stale permissive_<domain> module, and 'install-selinux.sh remove' unloads only this
  project's modules.
- FIX: 'atr status' shows '?' for the pin and the label record when the calling account cannot
  enter the pin directory. Before, with AI_TOOLS_REQUIRE_ENTRYPOINT_VERIFY set, it reported
  launches as blocked when they were not.
- FIX: For a failed unit of the ai-tools user manager, both status reports print the reset-failed
  command before the restart command, since a unit past its start limit refuses a restart until it
  is reset. 'atr admin status' also prints the daemon-reload command when the unit's file changed
  after the manager loaded it.
- FIX: In a package transaction's output, each layout-reconcile line states whether it ran after
  files were placed or removed. The dotnet %%post failure line points at the MSG-N6G6 line that
  names the cause.
- DOCS: docs/sessions/decide.md now says to remove the TypeSafe key to turn the integration off. A
  commented key stays readable to every session, and removing integration-typesafe from
  AI_TOOLS_INTEGRATIONS only stops handing sessions the credential file's path.
- DOCS: docs/install/from-source.md provisions the toolchain with 'atr admin system bootstrap'
  alone. The manual npm steps, which ran install scripts ahead of the signature check, are gone.
- DOCS: docs/projects/remove.md advises committing and pushing the work to keep, and copying work
  out of a sandbox-area project that 'atr projects create' made, which has no remote.

* Sun Nov 08 2026 dagnode <tools@dagnode.com> - 0.29.0-1
- CHANGE: Updates and claims are not blocked by running sessions. A claim, an unclaim, a removal,
  an agent config directory's relabel after a toolchain update and the label walks of an install
  or a 'dnf update' run beside a live session: the walker holds each entry by a descriptor, so a
  session renaming a directory or planting a symlink cannot redirect a label. Only removing the
  policy ('install-selinux.sh remove', erasing ai-tools-selinux) still waits for sessions to end.
- CHANGE: A label walk leaves a hardlinked file at its type and names it, since through its other
  name it may belong to another tree. A claim names up to 20 (MSG-R5F8); an unclaim or a removal
  reports its label step failed over them with the 'find' that lists them, and a removal prints a
  'sudo find ... -inum' for each once the tree is gone. An upgrade prints a NOTE per hardlinked
  file its walks left; an agent's binary among them is labelled by the agent relabel after it.
- CHANGE: 'ai-tools-relabel --remove' exits 4 for a revert that left hardlinked files and 6 where
  the tree walker could not run, 'ai-tools-relabel' exits 5 where the host has no label to apply,
  and 'install-selinux.sh remove' exits 1 when it names a path left on a removed type.
  ai-tools-selinux requires libselinux, and no longer python3-libselinux.
- CHANGE: A claim refuses a project root whose own mode is owner-only (700, 600, 500) before its
  first write (MSG-H6J3; MSG-B5D2 for a listed project, its line kept), and no session starts in
  such a directory (MSG-H2E2). Before, the claim reported success over a root that no grant
  reached. 'atr projects create' without a path exits 2, where it exited 1.
- CHANGE: 'atr status' exits 4 on a host that sets AI_TOOLS_REQUIRE_ENTRYPOINT_VERIFY and enables
  an agent with no release manifest and no pin; that agent's launches were already refused.
- CHANGE: A sandbox clone 0.28.x created holds its files in your group rather than ai-tools, so
  the agent cannot read them; 0.29.0 creates a clone in that group. Re-run 'atr projects clone
  <clone>' on one: it reports the clone not ready and prints the two commands that finish it,
  'sudo /usr/local/libexec/ai-tools/ai-tools-setgid <clone>' and
  'sudo /usr/local/libexec/ai-tools/ai-tools-setfacl --with-git <clone>'.
- CHANGE: A project claimed on 0.22 or earlier whose path holds a '.', and not re-claimed since,
  keeps a raw file-context rule this release does not retire. List it with
  'sudo semanage fcontext -l -C | grep ai_tools_project', and drop it with
  'sudo semanage fcontext -d '<pattern>''.
- SECURITY: A command a session runs cannot type into the agent's prompt: the core policy module
  0.11.0 refuses the TIOCSTI and TIOCLINUX ioctls on every terminal a session uses, with EACCES.
  A session reaches its login terminal only through the descriptors it inherits, so it cannot
  open your other login terminals by their /dev/pts name. Claude Code's start-up reopen of its own
  terminal is refused that way and kept out of the audit log.
- SECURITY: ai-tools unsets git's repository-selection variables (GIT_DIR, GIT_WORK_TREE and the
  rest) and GIT_CONFIG before its first git call. Under GIT_DIR, a claim wrote core.filemode into
  the repository the variable named and a create's 'git init' initialised it. GIT_CONFIG_GLOBAL,
  GIT_CONFIG_COUNT and their kin pass through, so a clone and a push keep your credential helper.
- SECURITY: The launch refuses a working directory whose path holds a control character
  (MSG-P5X5), and a claim refuses such a path (MSG-V8Z5), so a directory name a session creates
  cannot put a terminal escape on a screen the launch prints.
- NEW: Claude Code background sessions ('/fork', '/background', 'claude --bg') run under SELinux
  enforcing once 'atr admin selinux groups enable localipc' has loaded that group; without it a
  background request prints its EACCES error and the session keeps running in the foreground.
  Disable the group with no background session running, 'atr stop' first: a background session
  started while it was loaded ends at the next background request made without it.
- NEW: 'atr stop' shows who started each session, read from the kernel, and its PID, lists each
  session's launch under it and the sessions by project, and asks about the agent sessions and
  every process in the account's slice, which is what it stops. The default stays yes.
- FIX: Removing the policy returns every path it typed to a default type -- the agent
  entrypoints, /opt/ai-tools, the clone area, the logs, the root helpers and the handback runtime
  directory -- or names the path with the 'find' that lists its other names.
- FIX: 'install.sh' restarts the relabel watcher wherever it is enabled, and the remedy for a
  stale unit file leads with 'sudo systemctl daemon-reload'. A symlinked /opt or /var/opt works.
- FIX: A fresh bootstrap updates npm before installing the agents, as the nightly updater does.
  An invalid npm registry signature is audited once more before it fails the run, and each
  invalid entry names npm's code, key id, integrity and message.
- FIX: 'atr status' reports the readings it skipped: run as root, its PATH ordering lines read
  n/a with no remedy; a library it needs that did not load is named and exits 5, where a section
  was left out or read as SELinux inactive; and an agent with no pin has its label record shown.
- FIX: 'atr --for <operator>' with an unknown command is refused as one (MSG-S2H5, exit 2). 'atr
  projects list' prints the safe.directory removal for a stale disabled line and reconciles
  safe.directory without a registry file. 'atr projects remove' names 'cd' when the shell stood
  in the removed tree, and a claim of a repository with no commits asks the .git question as a
  create does.
- FIX: When a session ends within five seconds on an enforcing host, the warning names a refused
  access and its possible causes: the path's mode, its ACL and SELinux.
- DOCS: Links in the installed documentation under /usr/share/doc/ai-tools point at the release's
  tag, and ai-tools-messages(7) names a page by its installed path. docs/about/scope.md states a
  session's terminal and network reach, and docs/agents/claude-code.md what background sessions
  need.

* Tue Nov 03 2026 dagnode <tools@dagnode.com> - 0.28.1-1
- SECURITY: A source install ('selinux/install-selinux.sh') no longer gives a '!' path in your
  project registry the project's SELinux type; 0.28.0 registered one for each that exists. Where it
  ran, list them with 'sudo semanage fcontext -l -C | grep ai_tools_project', delete each naming an
  excluded path with 'sudo semanage fcontext -d <pattern>', then run 'sudo restorecon -RF <path>'.
  A host installed from packages alone was not affected.

* Tue Nov 03 2026 dagnode <tools@dagnode.com> - 0.28.0-1
- CHANGE: Your project registry moves to ~/.config/ai-tools/project-registry. After the upgrade
  run 'atr admin system post-upgrade': it migrates every enrolled operator's allowed-projects
  unattended, keeps the old file as a dated .bak, and names each top-level '!' line with the '%'
  line that disables it. Until it runs, sessions start from the old file and every 'atr projects'
  command but the listing refuses (MSG-J6S8).
- CHANGE: The registry opens with '# ai-tools-project-registry-format: 1.0', and each entry is its
  sign, a space and the path: '@' a project, '%' a disabled project, '!' an excluded path wherever
  it sits. A line the grammar does not read refuses the file for every reader (MSG-B8U2), and every
  'atr projects' write rewrites it sorted, a nested entry under the one that encloses it. A '!'
  line 0.27.0 wrote for a disabled project stays an excluded path until you rewrite it.
- CHANGE: 'atr projects claim', 'clone', 'unclaim', 'remove', 'enable' and 'disable' require their
  path, and '.' names the current directory; a run without one is refused at exit 2 (MSG-K7D9).
  'handback', 'lockdown' and 'push' without a path act on the project the current directory is in.
  'projects unclaim --keep-entry' is gone: an unclaim whose hand-back did not run disables the entry.
- SECURITY: A recursive relabel of a tree the sandbox account can write -- a claim's label, an
  unclaim's or a removal's revert, an agent config directory, the install-time restores -- runs only
  while no process of that account is live, since a live one could redirect a walk by path. While
  one is, the step is refused before any write and names 'atr stop' and the re-run: a claim applies
  its other steps and exits 1, a removal stops with the tree as it was (MSG-H8V6, MSG-S3B9).
- SECURITY: A claimed file gives the agent what its owner has: a read-only file stays read-only and
  a text file is not executable to it. Before, a file created in the clone area claimed as
  executable, and a read-only one as writable. A re-claim lists the files an earlier claim granted
  otherwise and walks them on your confirm; a sandbox clone an earlier release opened keeps them
  until 'sudo /usr/local/libexec/ai-tools/ai-tools-setfacl <clone>' runs.
- SECURITY: The project's own .git stays out of the claim's walks and the per-turn sweep whatever
  SKIP_VCS_DIRS holds, so 'SKIP_VCS_DIRS=[]' no longer shares it with the agent; the claim's .git
  question is the way to. A group repair you decline stays declined through that share.
- SECURITY: An excluded path written as a glob covers every directory under the one it matches, so
  a session no longer starts below it. A configuration library that cannot make the match refuses
  the launch (MSG-T6U6) where it read the path as not excluded.
- SECURITY: A sandbox clone is created private under the clone area's default ACL, so a checked-in
  credential stays unreadable to the agent until the secret gate has run; a clone root that does
  not take its label stops the create. Before, a new clone was group-readable from the start.
- NEW: 'atr' is the short command over the two programs: 'atr <command>' runs ai-tools, and
  'atr admin <command>' runs ai-tools-admin, as root directly and through sudo otherwise. The install
  refuses to replace another program answering to atr (MSG-W5Z8).
- NEW: Every command answers its own help: '--help' anywhere ahead of '--', or 'help' where a
  command goes, prints it and runs nothing, and 'atr admin help' asks no password. An unknown command
  names the help to run, at exit 2. Bash completion covers atr, ai-tools and ai-tools-admin.
- NEW: 'atr projects claim --for' and 'projects create --for' read the tree as the target operator,
  so a tree only its owner can read is claimed in full. A location the invoker cannot enter is
  refused by name (MSG-D4Z6) with the traverse grant that opens it, and a target outside ai-ops or
  without a registry is refused before the first write.
- NEW: 'atr projects create' asks whether the agent may read .git (default yes, and yes without
  a terminal), and a create that stops names the directory and the claim that finishes it.
- FIX: 'atr projects remove' drops the registry entry ahead of the trust entry, reads a clone's .git
  as data without running git over it, and prints its label revert; a removal that leaves paths
  behind names what it left and the entry that still covers them. 'projects push' refuses when git
  cannot count the commits ahead (MSG-H6R3), where it reported the clone up to date.
- FIX: 'atr projects list' offers a safe.directory removal only for a tree you hold, names a trust
  rule or an expanded path by its form, tells an entry it cannot read from a stale one, and each
  removal it prints removes what it names.
- FIX: A claim or an unclaim leaves /opt/ai-tools/.gitconfig at its owner, mode and SELinux type.
  Before, every safe.directory edit left it reported as label drift until the next reconcile.
- FIX: The selinux package's erase drops the local file-context rules the unload refuses on, waits
  for no live process of the sandbox account, and names a module it left loaded; an upgrade replaces
  a former module that was split into several groups.
- FIX: A printed command quotes its path, so one holding a space pastes as one word. A source
  install requires the ACL tools, creates /opt/ai-tools/bin, and places the sysusers fragment.
- DOCS: ai-tools-project-registry(5) replaces ai-tools-allowed-projects(5), and
  docs/projects/permissions.md walks through what a claim gives each file and what a later claim,
  a git rewrite and an unclaim leave.

* Sun Oct 25 2026 dagnode <tools@dagnode.com> - 0.27.0-1
- CHANGE: The toolchain updater and 'sudo ai-tools-admin system bootstrap' run a package's install
  scripts only after the npm registry signature over the installed tree has verified, so a tampered
  package is refused with none of its code run. Before, the claude-code package's postinstall ran at
  install, ahead of the check. A script that does not complete ends the run (MSG-T3P5 in the
  bootstrap) and names 'sudo ai-tools-admin system bootstrap' as the remedy.
- CHANGE: 'sudo ai-tools-admin system layout' lists every path this stack installs or creates with its
  owner, mode, ACL and SELinux type and names each that drifted; 'system layout reconcile' restores a
  drifted entry, logs each change, and leaves as it is a package file whose content differs from its
  package, and a file another account owned or could write, naming the remedy each needs. An upgrade,
  a source install, the bootstrap and the entrypoint relabel each run it. Before, a changed mode on
  operator.conf stayed until an operator read a refusal.
- CHANGE: 'sudo ./install.sh install' on a host running the ai-tools packages warns (MSG-Q8T8) that each
  file it replaces reads as content drift to rpm, and docs/install/from-source.md carries the
  build-and-upgrade sequence to use instead.
- SECURITY: Root does not write through a path the sandbox account can replace. The update timer's
  stamp is written by that account (a failure is a warning, MSG-G3P2); an existing
  /opt/ai-tools/.claude/settings.json is kept only at the owner, mode and ACL it is installed with,
  any other is saved as a dated .bak (MSG-Y3Z9) and the shipped file installed in its place, refusing
  an entry in the way (MSG-T3Q7); the source install sets the toolchain's top directory alone.
- SECURITY: 'sudo ai-tools-admin dotnet bootstrap' creates its state tree through the layout reconcile
  and labels each directory by its layout row, so a name the sandbox account plants under the NuGet
  cache does not redirect root's owner, mode or label writes on an upgrade; such a link fails the
  bootstrap (MSG-N6G6) naming the directory.
- SECURITY: A file the session moves into a project from its /tmp keeps the type it was born with, and
  the handback domain now manages that type (policy module 0.10.0), so the file is handed back;
  the type stays until a re-claim relabels it. Before, the handback could not open such a file, it
  stayed sandbox-owned, and the helper exited as for a deliberate skip.
- FIX: An operator.conf the sandbox account cannot read is reported as unreadable (MSG-V2R5) by
  'ai-tools status', 'sudo ai-tools-admin status', the launch wrapper (MSG-V4U4, naming the input)
  and the toolchain updater, whose run then fails and leaves the toolchain as it is. Before, the file
  read as absent: the launch was refused naming AI_TOOLS_AGENTS, and the nightly updater removed
  every installed agent's package as residue.
- FIX: The toolchain updater decides whether its agent set is usable before it changes the toolchain,
  so a run that ends on that fault leaves Node and the packages as they were.
- FIX: 'sudo ai-tools-admin system layout reconcile' stops a run still going after ten minutes and
  reports it (MSG-H8U2) at exit 1, so a blocked run does not hold the layout lock for every later
  caller.
- FIX: The per-turn ownership sweep selects a file by status-change time, so a file renamed or moved
  into the project from another filesystem is handed back in the same turn, and it hands back the
  files inside a moved directory, not the directory alone. Before, a moved file kept its modification
  time and waited for the next session start.
- FIX: The per-turn sweep does not leave a .sweep.?????? file in the agent's config directory when a
  turn's hook is stopped mid-walk, and the first session start after the upgrade removes the ones
  earlier releases left; a sweep whose handback socket is down keeps its marker, so the next sweep
  covers the same span, and a refused handback is counted in the journal. Each agent's session hook
  runs one shared library; a hook that cannot load it reports MSG-N6U2 and exits 0.
- FIX: The notice after an interrupted session names 'ai-tools projects handback <project>' as the
  reconcile, which returns each path to the project's own operator and applies the secret and
  exclusion rules. Before, the line read 'sudo chown -R' with the first operator in operator.conf.
- FIX: The secret-file NOTICE a handback prints, with its rotate-the-secret instruction, reaches the
  Claude Code session as context beside the tool result. Before, it went to the hook's debug log
  alone. Codex keeps the stderr relay until a reply shape is measured on a codex release.
- DOCS: The about page names the out-of-scope set it points at instead of counting it, the agent
  settings pages state what disableAutoMode removes, and docs/install/from-source.md points at
  'sudo ai-tools-admin system layout' for the installed paths in place of a partial table.
- DOCS: The orientation every session loads tells the agent not to use 'sed -i' in a project, where it
  fails on a file the claim labelled, and names the edits that work.

* Mon Oct 19 2026 dagnode <tools@dagnode.com> - 0.26.0-1
- SECURITY: An asset set whose signature is by a key the binding's keyring holds as expired or revoked,
  or has itself expired, is refused as set-tampered, and a signature file holding more than one
  signature as set-unverified. Each of them verified before. A release manifest signed by a key the
  agent package's keyring holds as expired or revoked reads as unable to verify, so the previous pin
  stands and AI_TOOLS_REQUIRE_ENTRYPOINT_VERIFY=yes refuses it; before, its checksum was pinned.
- FIX: An asset set carrying an attestations/ entry is refused under the reason set.entry.reserved,
  the token a record consumer reads ('man ai-tools-records'). Before, the row read set.entry.unknown.
- DOCS: The about pages, the naming conventions and the permissions page carry diagrams of the
  system, its two gates, its identities, and a file's lifecycle and grants, and docs/index.md lists
  every page under its category.
- DOCS: The push page states that 'ai-tools projects push' runs git over the clone's .git, which a
  session co-writes, so a push URL, an SSH command or a pre-push hook set there runs under your
  credentials; read .git/config and .git/hooks before confirming.
- DOCS: The README's package install puts the sandbox, Node.js, each coding agent, the integrations,
  the asset set core and its tooling on lines of their own, with 'ai-tools-*' for the full stack,
  and enables the core set in its setup steps. It names Fedora 44 beside EL 9 and EL 10, and
  docs/rpm-packaging.md names the Codex agent package.
- LICENSE: The licence texts under LICENSES/ and the root LICENSE are the SPDX License List's copies,
  and LICENSES/MIT.txt keeps the published placeholder holder line. Earlier releases carried the FSF's
  copies of the GNU licences and a filled MIT holder line.
- LICENSE: The documentation diagrams under docs/static/diagrams/ are released under CC-BY-4.0.

* Thu Oct 15 2026 dagnode <tools@dagnode.com> - 0.25.0-1
- CHANGE: The asset set core's package is ai-tools-assets-sets-core, the name base recommends and
  'sudo ai-tools-admin status' prints when the set is missing; the plugin keeps the name ai-tools-assets-core.
  A host that installed the set as ai-tools-assets-core moves to the new name on 'sudo dnf upgrade', with no
  other step.
- CHANGE: 'sudo ai-tools-admin assets reconcile', 'enable' and 'disable' write each row about a link they
  placed, removed, failed on or found under MSG-K6J2, with the tokens 'placed' and 'removed' and subject-type
  'link'. Before, those rows shared MSG-Z3P6 with the entry rows, read 'linked' and 'unlinked', and were
  'file' for the view's links and 'agent' for an agent's. An entry's row under MSG-Z3P6 is 'link' where it was
  'file'. Update a consumer that selects those rows by code, token or subject-type ('man ai-tools-records').
- CHANGE: A 'sudo ai-tools-admin system post-upgrade --check' row about a link in an agent's directory is
  subject-type 'link' (was the asset kind's 'directory' or 'file'), and a row about a real entry there reads
  the entry's own type. A consumer that stores records keyed on subject-type rereads these rows after
  the upgrade.
- CHANGE: An assets or 'system post-upgrade --check' row whose subject is of a type the token set does not
  name, or whose type could not be read, keeps the type the report expects there and is followed by an
  'unreadable' error row, so the run exits 5. Before, the assets rows read 'file' there.
- CHANGE: 'assets enable' writes one 'enabled' row per identifier it adds (MSG-N3M8), and the 'assets disable'
  row (MSG-Q2C6) reads 'disabled' where it read 'unlinked'. A disable that names one identifier twice writes
  one row.
- NEW: 'sudo ai-tools-admin assets', and 'assets list', print the state of every enabled asset and each link
  a reconcile would place, repoint or remove, without the lock and without a write. A pending change is
  a 'link-pending' or 'unlink-pending' row naming 'assets reconcile', and the command exits 4; a host whose
  links match its list exits 0. 'man ai-tools-assets' has the rows.
- NEW: The assets reports and the Assets section of 'sudo ai-tools-admin status' list their rows by kind, set
  and name, each asset's list edit, entry, view link and agent links together, and AI_TOOLS_ASSETS
  in operator.conf is written in that order. Where the order cannot be computed, every row is written in the
  order it was recorded, with an 'unreadable' row under MSG-Q7F7, and the run exits 5.
- FIX: 'sudo ai-tools status' and 'sudo ai-tools-admin status' read a toolchain updater run that exited 3
  with a stamp recording 'skipped' as SKIPPED, as 'ai-tools status' does. Before, the root vantage read
  the unit's 'failed' and printed FAILED with a restart remedy.
- FIX: A unit whose type, start time or last result 'systemctl show' did not read prints as '?' in both
  status reports, and a system unit's '?' line says why: systemctl is missing, the unit is a oneshot with no
  run since its manager started, or the state could not be read. Before, a failed read printed DOWN or FAILED
  with a remedy, and every system unit's '?' said systemctl was unavailable.
- FIX: An AI_TOOLS_SERVICE_LIVE_TIMEOUT that is not a positive whole number of seconds leaves the root status
  to read each unit from its stamp. Before, '0' ran the probe without a bound, and a value timeout(1) rejects
  read every unit as down.
- FIX: 'assets enable' and 'assets disable' refuse, with operator.conf unchanged, where the file could not be
  read whole (MSG-C7N4) or the list to write does not hold exactly the entries read plus the change
  (MSG-S4M7); before, a partial read could drop every entry the file held. A write the verb could not confirm
  says the file holds the old list or the new one, and names the backup and 'sudo ai-tools-admin assets
  reconcile'.
- FIX: The rows about a link no entry justifies name the identifier that placed it, '<set>/<kind>/<name>',
  where they named '<kind>/<name>', so the rows of a link a disable removed carry the identifier you
  disabled.

* Sun Oct 11 2026 dagnode <tools@dagnode.com> - 0.24.1-1
- NEW: A set from another publisher installs and links the way core does. Write a binding
  at /etc/ai-tools/assets-bindings.d/<set>.conf that names the key's primary fingerprint and points at
  its binary keyring, install the set's package, then run 'sudo ai-tools-admin assets enable --set <set>'.
  A set name that has a shipped binding is decided by that binding alone, so a binding you add cannot
  add a signer to core. 'man ai-tools-assets' has the commands under BINDINGS; a publisher builds and
  signs a set with the ai-tools-assets-tools workflows from the repository template
  dag-node/ai-tools-assets-template.
- FIX: A package scriptlet that calls a library function checks that the installed library defines it
  first, and where it does not prints one 'ai-tools: skipped' line and exits 0. An upgrade from 0.23.x
  still prints the old 'command not found' line and the line blaming jq once, because those packages
  predate the check; they are harmless.

* Sun Oct 11 2026 dagnode <tools@dagnode.com> - 0.24.0-1
- CHANGE: The writing standard, the reftags, engineering and governance skills and the reference
  subagent ship as the asset set 'core' (package ai-tools-assets-core), not in ai-tools-base.
  Install it once, 'sudo dnf install ai-tools-assets-core', upgrade, then enable it,
  'sudo ai-tools-admin assets enable --set core'; every session loads them from then on. Until the
  enable those skills stay unloaded, and both the upgrade's output and 'sudo ai-tools-admin status'
  say so. The copies base shipped are under /opt/ai-tools/retired/, an edit of yours included, to
  carry into an agent's own directory. A fresh install pulls the set and leaves the enable to you.
  The new names are ai-tools-technical-writing, ai-tools-agent-governance and
  ai-tools-reference-docs-maintainer; the engineering and reftags skills keep theirs. On an
  operator.conf written before 0.24.0 the enable appends the AI_TOOLS_ASSETS line and says so; run
  'sudo ai-tools-admin system post-upgrade' first to have it placed under its header. The full
  sequence is in docs/install/upgrade.md.
- CHANGE: The typesafe skill is ai-tools-typesafe-filter (was ai-tools-decide), present only while
  ai-tools-integration-typesafe is installed, and invoked as /ai-tools-typesafe-filter.
- CHANGE: The Assets section of 'sudo ai-tools-admin status' ends with one 'Summary:' line naming its
  findings and the exit status it sets, printed only when it holds a finding. A script that parses
  the section reads that line; a monitor keeps reading the exit status.
- CHANGE: When a launch refuses an agent binary that changed after it was pinned, the commands it
  prints to replace the binary begin by suggesting you end every running session -- let each finish,
  or 'ai-tools stop' -- before the package directory is removed; 'sudo ai-tools-admin system
  entrypoints relabel' prints the same steps.
- SECURITY: The toolchain updater runs under RestrictNamespaces=yes, so a package install script
  cannot create a user namespace in which the sandbox account's own files read as root-owned.
- SECURITY: A skill or agent entry the sandbox account can rewrite -- not root-owned, or writable by
  group, other or an ACL entry -- is reported as agent-entry-untrusted at any name, since every later
  session loads it; make it root:ai-tools, directories 750 and files 640, or move it out. Each
  reconcile creates the agents' skills and agents directories root-owned, so the account cannot take
  the name. A from-source install replaces a symbolic link planted at an agent hook's name instead
  of writing the hook through it.
- NEW: Asset sets. 'sudo ai-tools-admin assets enable|disable|reconcile' and AI_TOOLS_ASSETS in
  /etc/ai-tools/operator.conf decide which assets of an installed set every session loads. An asset
  links only after its set's signed inventory verifies against the package-signing key. A root-owned
  entry in an agent's own directory wins over the set's, and a set under
  /usr/local/share/ai-tools-assets/ is read ahead of the packaged one. 'sudo ai-tools-admin status'
  names an enabled asset that is not linked, and why; 'man ai-tools-assets' has each reason.
- NEW: 'sudo ai-tools-admin status' reports a codex host whose /etc/codex/skills is not the link to
  the shared skills view (agent-root-foreign), and its More section lists the commands that read
  and run the relabel watcher and the toolchain updater.
- NEW: A session launch empties the packages npx installed and node's compile cache, at most once a
  week and only while no other session runs, and prints what it removed. A launch that cannot read
  the sandbox account's session list, because that account's user bus does not answer it, leaves
  both in place, and the Caches section shows it. 'ai-tools status' and
  'sudo ai-tools-admin status' show each cache's last cleanup in a Caches section and count a cleanup
  that failed and a cache holding links its producer does not write; a cache no launch has cleaned
  for two weeks reads OVERDUE without changing the exit status. The root report adds the size each
  cache holds now.
- FIX: The relabel watcher is stopped for a package transaction and started again after it, with one
  relabel run, so an upgrade no longer leaves ai-tools-relabel.service FAILED; 'install.sh' and the
  bootstrap run the service once at their end as well, and a start of the service brings its watcher
  up with it.
- FIX: The toolchain updater and 'sudo ai-tools-admin system bootstrap' end as a failure, quoting
  npm's own line, when an agent's declared executable is not installed -- npm leaves out an optional
  dependency it could not unpack and exits 0. The updater empties npm's content cache after each
  run and the bootstrap before its installs, so a full volume or an install cut short does not leave
  the cache inconsistent. No session of that agent starts until the executable is installed.
- FIX: An upgrade reloads the sandbox account's systemd user manager, so a changed nvm-update unit
  is in force without a reboot.
- FIX: 'sudo ai-tools-admin status' reports an operator.conf it could not read whole as an
  unavailable reading (exit 5), not as a file without AI_TOOLS_ASSETS.
- DOCS: docs/install/upgrade.md, the 0.24.0 move and what status shows after it;
  docs/development/shipped-assets.md, how a skill a package of this repository ships is added,
  changed and withdrawn; the skills and subagents READMEs under /usr/share/ai-tools, the shared view
  and where a skill of your own goes.

* Sun Oct 04 2026 dagnode <tools@dagnode.com> - 0.23.2-1
- CHANGE: The SELinux section of 'ai-tools status' and 'ai-tools-admin status' is headed "SELinux
  status" and says, per Boolean, the value a launch requires, whether a difference blocks the launch
  or is not enforced, and what an open Boolean allows. Values are no longer dimmed. Update a script
  that matches the old wording.
- FIX: 'ai-tools-admin system post-upgrade' opens operator.conf beside the new version's copy with
  your own values carried in, so the comparison shows only what the version changed. A copy that
  differs only in your values is offered for removal without a merge.
- FIX: When a session ends within seconds of starting, the warning now names the agent's re-login
  beside the reprovisioning step. A Codex login revoked by "Log out of all sessions" on chatgpt.com
  ends every session with 'workspace routing discovery unauthorized (401)'; run
  'codex login --device-auth' from a claimed project.
- DOCS: The operator.conf comments for AI_TOOLS_REQUIRE_SELINUX and AI_TOOLS_SELINUX_BOOLEANS state
  which states each setting refuses or launches. The file is kept on upgrade, so the new comments
  arrive as operator.conf.rpmnew; 'sudo ai-tools-admin system post-upgrade' shows them.

* Sat Oct 03 2026 dagnode <tools@dagnode.com> - 0.23.1-1
- SECURITY: The root helpers that change a project's files (the handback, the setgid and ACL passes,
  lockdown, unclaim) refuse a path whose ancestor was swapped for a symbolic link while they ran.
  Before, the swap could persuade them to land a group change or an ACL on a directory you own
  outside the project. No configuration change is needed.
- SECURITY: 'ai-tools projects remove' no longer runs git in the tree at all. The agent co-writes
  .git, and git run as you executes what .git/config names: 'git status' runs core.fsmonitor, and in
  a partial clone a missing object is fetched through core.sshCommand. The deletion warning now
  tells you to check unpushed commits and uncommitted work yourself before you confirm; the clone
  kind no longer counts unpushed commits either.
- SECURITY: A '!' exclusion in allowed-projects spelled through a symbolic link now covers the
  directory it names, at the launch gate and in every helper, where before only the registry
  reported it disabled. The link must be one the agent cannot remove, replace or move: the link and
  every directory above it yours or root's, and none of those directories group- or world-writable
  (a sticky /tmp aside), so never inside a claimed project. Any other link on the way stops the whole
  file -- no session starts and no helper acts on any of its entries -- until you write the entry as
  the real path (MSG-Y5N6 names the link and the path to write).

* Sat Oct 03 2026 dagnode <tools@dagnode.com> - 0.23.0-1
- CHANGE: A launch requires SELinux unless operator.conf sets AI_TOOLS_REQUIRE_SELINUX=no, and under
  it refuses a permissive ai_tools_t domain, a widening Boolean that is on (nis_enabled,
  domain_can_mmap_files, domain_can_write_kmsg) and a confinement input it cannot read. A host with
  SELinux disabled, or without the policy, launches with a warning. Clear the fault the refusal
  names, or write AI_TOOLS_REQUIRE_SELINUX=no, before the first session after the upgrade.
- CHANGE: operator.conf ships with AI_TOOLS_REQUIRE_SELINUX=yes and the required Boolean values set
  as AI_TOOLS_SELINUX_BOOLEANS=[name=on|off], one block per option. A kept operator.conf is left as
  it is; 'system post-upgrade' names the keys it lacks. A Boolean list an operator writes replaces
  the built-in set, and a malformed entry refuses the launch until it is fixed.
- SECURITY: The sandbox account's systemd unit search path (.local/share/systemd under its home) is
  root-owned and typed read-only to the session, so a unit a session leaves there does not start
  under its unconfined user manager. The RPM and install.sh close it on every upgrade; 'sudo
  ai-tools-admin status' reports the path and any unexpected entry on it.
- SECURITY: ai-tools-chown reads the owner and mode it checks from the pinned inode it then changes.
  It read them through a second path lookup, so a rename exchange between the two lookups handed
  root's group write to an operator-owned directory.
- SECURITY: ai-tools-setgid loads the operator's own secret-patterns file; it read only the built-in
  baseline, so a directory named by an operator pattern could be regrouped to the sandbox group.
- SECURITY: Claim, handback, unclaim and lockdown refuse to change a tree while the operator's
  secret-patterns file is present and unreadable, where the claim-side walks ran with no matcher.
  An absent or empty file keeps the shipped baseline.
- SECURITY: The per-project SELinux file-context rules escape the project path: a '.' in app.v1 also
  matched appXv1, so a sibling path took the project's type. The next claim or relabel of each
  project retires the unescaped rule an earlier release wrote and relabels what it matched.
- NEW: Fedora 44 packages (.fc44) are built, signed and published with the EL 9 and EL 10 ones, and
  rpm.dagnode.com serves them under fedora/44.
- NEW: Each session runs under a resource profile (MemoryHigh 6G, MemoryMax 8G, no swap, 1024 tasks)
  and the toolchain update under its own (1G, 2G, 256 tasks), so a runaway process is stopped in
  its cgroup. A drop-in in /etc/systemd/user/ai-tools-claude-code-.service.d/ changes the session
  values; docs/sessions/index.md shows one.
- NEW: 'ai-tools status' and 'sudo ai-tools-admin status' report the SELinux attestation a launch
  makes: whether ai_tools_t is permissive, each required Boolean's value and origin, and the
  command that changes it. A finding counts toward the exit status only while SELinux is required.
- FIX: install.sh refused a checkout of the installed version as a downgrade on an RPM host, since
  it compared 0.22.0 with 0.22.0-1.el10; the same version is a reinstall.
- FIX: The SELinux denial drill (selinux/avc) judges each probe by its errno, so a missing tool or a
  refused connect no longer reads as a denial, renders the ausearch window in the format ausearch
  parses, confirms enforcement only from a readable seinfo listing, and passes a run only on a probe
  that ran inside the window and exited 0. The probe no longer writes to the host.
- DOCS: The 'ai-tools-admin selinux groups' text and the SELinux page state that the localipc
  group's TCP grant reaches any address on the port, and name the tmpmap group, not the
  domain_can_mmap_files Boolean, as the fix for a .NET restore.

* Tue Sep 29 2026 dagnode <tools@dagnode.com> - 0.22.0-1
- CHANGE: 'ai-tools status', 'sudo ai-tools-admin status' and 'ai-tools audit' exit 4 when they
  find something that needs attention and 5 when a reading could not be made, where they exited 1.
  'system post-upgrade' exits 4 while a file needs attention. Update any script or monitor that
  tests for exit 1.
- CHANGE: 'sudo ai-tools-admin system post-upgrade --check' writes the record stream
  ai-tools-records(5) describes, a header row and one row per finding, in place of the four-column
  lines. Update a cron job that parses its output.
- CHANGE: 'ai-tools projects claim' exits 4 when it leaves a drifted file as it was and 5 when it
  could not verify a repair, where it exited 0. Without a terminal it relabels the tree only with
  --yes, and the relabel question defaults to no.
- CHANGE: A declined confirmation exits 6: 'ai-tools stop' exited 4 and 'projects lockdown'
  exited 0.
- CHANGE: A rejected command line exits 2 in every command, where most verbs exited 1.
  'projects push', 'projects list' and 'status' refuse an argument they ignored, so
  'projects push <dir> --dry-run' is refused; it pushed.
- CHANGE: A session is refused, and the nightly update skips its run, while the system clock is
  behind a file this host wrote, as after a boot without a battery-backed clock. The refusal names
  the file and the command that sets the clock.
- CHANGE: install.sh refuses a checkout older than the installed version and names the removal to
  run first; --allow-downgrade installs over it.
- SECURITY: The secret lockdown that 'projects lockdown', claim and clone run walks dependency trees
  (node_modules, .venv, packages, caches) and .git except its objects, refs and logs, which it
  skipped, and makes a secret-named file there owner-only. The SKIP_* keys in operator.conf no
  longer narrow it.
- SECURITY: ai-tools-lockdown fails whenever it leaves a secret-named path unlocked. A scan that
  failed, a hardlinked secret and a failed chown each exited 0, and the claim then shared the tree.
- SECURITY: The claim's traverse grant on a parent directory runs the secret scan first, and adds
  execute alone to the directory's ACL mask: a masked 'group:devs:rwx' entry gained full access.
  The prompt lists each entry that gains traverse beside the sandbox account.
- SECURITY: 'projects clone' leaves alone a file outside the clone that a tracked symlink points
  to, and keeps locked a secret whose name holds a bracket, a wildcard, a backslash or a trailing
  newline. A project path holding a control character is refused; 'project<LF>' named 'project'.
- SECURITY: Root and the operator run the sandbox's toolchain -- nvm, npm, Node and install scripts
  -- only as the sandbox account, without a terminal, in a time-bounded systemd scope, and print
  its output sanitized. Root shared its terminal with those processes.
- SECURITY: 'system post-upgrade' prints the target of a skill or orientation link the sandbox
  account planted with its control bytes replaced; an escape sequence in it reached root's terminal.
- NEW: A re-claim relabels files moved into the project with a foreign SELinux type, asks about
  type and group drift under separate lists, marks secret-named paths [secret], and reports each
  path as fixed or not. 'projects claim --format tsv' writes that report as a record stream.
- NEW: 'sudo ai-tools-admin system bootstrap' reports a toolchain path the sandbox account does not
  own, with the chown that restores it, before it installs anything, and runs offline where no
  download host answers, reusing an installed toolchain.
- NEW: 'system post-upgrade' compares a kept file with the newer of its .rpmnew and install.sh's
  .shipped copy, which install.sh leaves beside a kept settings.json that lacks rules. An uninstall
  keeps an edited settings.json as a dated .retired copy.
- NEW: 'sudo ai-tools-admin status' names the installed version of each enabled agent.
- FIX: A toolchain copied without its symlinks, as a .zip archive leaves it, no longer stops npm:
  'system bootstrap' restores each link, and the entrypoint reconcile names bootstrap as the repair.
- FIX: install.sh recompiles a policy module built on EL10 and carried to EL9, or refuses naming the
  policy toolchain, where semodule refused it and kept the earlier module. On EL9, sandbox clones and .NET
  build output are labelled, where the session was denied them.
- FIX: The entrypoint relabel read an entrypoint outside its npm package as nvm's version and asked
  the vendor for that release; a recreated pin directory read as unpinned.
- FIX: install.sh brings an existing directory, and the asset seeding a kept skill or orientation
  file, to its declared owner and mode, and no longer leaves a copied checkout's .git/index
  root-owned.
- FIX: The claim offers the traverse grant for a 700 directory holding a 755 one, treats an ancestor
  whose ACL cannot be read as blocked, and does not report a project claimed when a grant failed.
- FIX: 'sudo ai-tools-admin status' read Provisioning as OK on every host, and 'ai-tools audit'
  did not list any launch refusals.
- DOCS: The projects documentation is one page per verb, each with its exit codes, and
  docs/system/record-streams.md shows a .NET reader for a record stream.

* Fri Sep 25 2026 dagnode <tools@dagnode.com> - 0.21.0-1
- CHANGE: The 'claude' and 'codex' commands are symlinks to /usr/local/bin/ai-tools-launch, one
  launch wrapper that takes the agent from the name it was invoked as. A provider manifest may
  declare launch_hook=yes to add its agent's own launch arguments; see ai-tools-providers(5).
- NEW: 'sudo ai-tools-admin system post-upgrade' names every key a kept managed file lacks, such as
  a setting a release adds to /etc/codex/requirements.toml, whether or not an .rpmnew is waiting;
  --check reports each one as key-missing.
- NEW: The same report compares settings.json as data: it names a permission rule the release adds
  and the file lacks (--check: rule-missing), lists the host's own rules as its own, and does not
  report order or grouping.
- NEW: Every merge the report leaves to the operator prints
  'SUDO_EDITOR=meld sudoedit <file> <file>.rpmnew' (vimdiff where meld is not installed), so the
  merge tool runs as the invoking user with the live file on the left.
- FIX: Codex 0.157 failed to start on a host without the localipc policy group, because it starts
  a background app-server first. /etc/codex/requirements.toml turns it off; a host that edited the
  file receives the setting as requirements.toml.rpmnew, and 'codex --no-daemon' starts a session
  until it is merged.
- FIX: install.sh replaces a codex managed file the host never edited with the release's copy, as
  rpm does, so a from-source host receives a key the release adds.
- FIX: On a host where /usr/local/sbin links to /usr/local/bin, as on Fedora 44 (the next
  supported platform), 'ai-tools status', 'operators add', and the bootstrap and install reports
  listed the sandbox wrapper as an unconfined agent. The report was wrong; sessions started
  through the wrapper ran confined.

* Fri Sep 25 2026 dagnode <tools@dagnode.com> - 0.20.0-1
- CHANGE: Each item in AI_TOOLS_AGENTS, AI_TOOLS_INTEGRATIONS and AI_TOOLS_FILTERS names its kind:
  'agent-claude-code', 'integration-dotnet', 'filter-dotnet'. A list written with bare names, as
  every earlier release wrote it, refuses every launch: after upgrading, run
  'sudo ai-tools-admin system post-upgrade', which rewrites the lines after a dated .bak and
  relabels the agents' entrypoints.
- CHANGE: The command-filter set every host gets is renamed from 'core' to 'base'. The same
  post-upgrade run rewrites 'core' in AI_TOOLS_FILTERS to 'filter-base'.
- CHANGE: Every manual page this project installs is named ai-tools-<topic>, so 'man operator.conf'
  is 'man ai-tools-operator.conf', and no page shadows another package's page of the same name.
- SECURITY: Claude Code asks before every TypeSafe decide call, in every permission mode, since each
  call sends listing lines off the host. A settings.json kept on upgrade does not gain the entry:
  dnf, install.sh and 'system post-upgrade' say so and print the JSON to paste.
- SECURITY: Claiming and unclaiming a project read the operator's own secret patterns
  (~/.config/ai-tools/secret-patterns). Both read the built-in patterns alone, so a file matching
  only an operator-added pattern was given the sandbox's access at claim.
- SECURITY: 'sudo ai-tools-admin system bootstrap' offers to set AI_TOOLS_REQUIRE_SELINUX and
  AI_TOOLS_REQUIRE_ENTRYPOINT_VERIFY where SELinux is enforcing with the module loaded; the offer
  defaults to yes, a run without a terminal takes it, and a key already set is left alone. Every
  operator.conf switch accepts yes/true/1/on and no/false/0/off; another value reads as no and is
  reported.
- NEW: ai-tools-integration-typesafe lets a session hand a long listing -- a grep, a 'git log',
  a build log -- to TypeSafe's classifier with its task in one sentence, and keep only the lines
  that bear on it. It is off until AI_TOOLS_INTEGRATIONS names 'integration-typesafe' and a key is
  set in /etc/ai-tools/endpoints/typesafe.conf.
- NEW: 'sudo ai-tools-admin system post-upgrade --check' prints one line per finding and nothing on
  a clean host, and the command exits 1 while anything needs attention, so a cron job mails only
  the hosts that do.
- NEW: 'system post-upgrade' reports the kept config copies of every package, and a shipped skill
  or orientation text that was not seeded. It names the options a KEY=value file lacks instead of
  printing a diff that could hold a credential, and offers to remove a copy once the file lacks
  none of its options.
- NEW: A list value in operator.conf or a provider manifest may be written KEY=[a, b]. A malformed
  list reads as empty and is reported, so a typo enables less rather than the default set.
- NEW: An enabled agent or integration whose package is not installed is reported with the
  'dnf install' command that installs it.
- FIX: An AI_TOOLS_AGENTS line that did not parse made 'system bootstrap' remove every agent's
  package; the bootstrap now stops before installing or removing a package and names the cause.
- FIX: Merging a kept settings.json declared a shipped hook twice, so a host that kept one from
  before 0.12.0 ran the output filter twice per Bash call. The next install or post-upgrade repairs
  the file.
- FIX: 'system bootstrap' seeds the shared skills, subagents and orientation text on a host
  already provisioned, where it skipped them, and into an empty directory left at a skill's name.
  It also starts the update timer, which its earlier call was refused.
- FIX: 'ai-tools status' and 'sudo ai-tools-admin status' name the Node version the launcher links,
  where after a bootstrap they named the one the last nightly update recorded.
- FIX: A missing SELinux policy names the ai-tools-selinux package as its remedy, ahead of the
  source-checkout installer a packaged host does not have.
- DOCS: /etc/ai-tools/operator.conf and ai-tools-operator.conf(5) state each option's default, so an
  edited operator.conf gets an .rpmnew beside it, which 'system post-upgrade' reports.

* Tue Sep 22 2026 dagnode <tools@dagnode.com> - 0.19.1-1
- FIX: An agent package installed without its platform-specific binary is repaired rather than
  carried forward. The nightly update reinstalls a package that does not hold the executable its
  manifest declares, where it used to update such a package and leave the hole -- so an agent whose
  vendored binary never arrived stayed unlaunchable through every run. A host in that state
  recovers on the next update, or at once with 'sudo ai-tools-admin system bootstrap'.
- FIX: 'sudo ai-tools-admin system entrypoints relabel' tells an incomplete package from a stale
  manifest and names the remedy that works for each. The first reported both as a stale manifest
  and asked for 'dnf update ai-tools-agents-*', which cannot install an npm package's missing
  dependency, so the status report sent the operator back to the same relabel; it now names the
  toolchain reinstall, and ai-tools-relabel.service stops failing once that has run.
- FIX: An install that left an agent's entrypoint missing is reported by the command that ran it.
  'sudo ai-tools-admin system bootstrap' and the nightly update both reported success in that
  state, leaving the relabel to mention it and send the operator back to the same command; each
  now names the agent and where the reason is. 'ai-tools status' names the package reinstall for
  this state rather than a relabel retry that cannot clear it.

* Sun Sep 20 2026 dagnode <tools@dagnode.com> - 0.19.0-1
- CHANGE: No agent is enabled by default; 'sudo ai-tools-admin system bootstrap' asks which one
  installed agent to enable and writes AI_TOOLS_AGENTS for it ('--agents NAME' is the unattended
  form). A host whose /etc/ai-tools/operator.conf has no AI_TOOLS_AGENTS line stops enabling Claude
  Code on this upgrade: set the line, or re-run the bootstrap, which asks. A second agent is a
  manual edit of that line plus a further bootstrap; every agent named shares one sandbox account.
- CHANGE: The sandbox toolchain holds the enabled agents' packages alone. An agent taken off
  AI_TOOLS_AGENTS kept its package, and with it an entrypoint a session could start at its real
  path; every provisioning run (the nightly update, the bootstrap, a package erase, 'install.sh
  uninstall') now removes it, and no session of any agent starts while it is there. A host holding
  such a package refuses every launch after this upgrade until the nightly update or
  'sudo ai-tools-admin system bootstrap' has run; the refusal names the agent and the command.
- CHANGE: AI_TOOLS_REQUIRE_ENTRYPOINT_VERIFY asks for a pin of either kind, which is what
  ai-tools-operator.conf(5) has always said it governs -- an entrypoint carrying no pin. A host that sets it
  now also launches an agent pinned as installed, and the status report is where the tier is named.
  The key's comment in /etc/ai-tools/operator.conf is reworded to match, so an edited file gets an
  .rpmnew beside it on upgrade.
- CHANGE: An agent package declares the executable its versioned launcher must resolve to
  ('launcher_target'), and the updater re-links it before the stable symlink is repointed. An agent
  whose npm package ships a launcher that spawns a vendored binary is therefore verified, labelled
  and executed as the one file that actually runs.
- CHANGE: A .NET session no longer receives ASPNETCORE_ENVIRONMENT or DOTNET_ENVIRONMENT, both of
  which were pinned to Development. A host that needs either sets it explicitly; the dotnet
  session-env fragment carries the spelling.
- CHANGE: The optional SELinux policy group 'apphost' is now 'memfdexec', and its grant is narrowed
  to the in-memory code a session generates itself. A host that enabled it is migrated
  automatically; a script naming 'apphost' is updated by hand. It now ships compiled, so enabling it
  no longer needs a source checkout.
- SECURITY: Codex is refused the same commands a Claude Code session is refused: 'git push --force',
  'git reset --hard' and 'git clean', each of which deletes work no commit holds and no reflog
  returns, and the host-survey commands (who has an account, what is installed, what every other
  account is running, how the host is mounted). A refused command is raised in the session for you
  to run where the consequence lands. An edited /etc/codex/requirements.toml takes the new rows by
  hand.
- SECURITY: An agent entrypoint started from inside a running session, at its real path in the
  toolchain, is now recorded by the kernel, and 'sudo ai-tools audit' reports each one as a third
  section. The child runs in its parent's unit, so the launch line and the handbacks carry the
  parent's identity; this record is the one trail that tells the two apart, and the sandbox account
  can neither write it nor suppress it. An agent dispatching a tool it bundles is counted, not
  listed.
- SECURITY: The clean-exit marker a session writes into its config directory was read unvalidated
  into the next session's SessionStart reply and into the cross-project .git reclaim; it is now
  accepted only as an existing directory named by an absolute path, and the reply names a prior
  session's project without printing the path.
- SECURITY: A pin recorded from the installed binary whose version field was longer than the reader
  returns was re-recorded on every reconcile, so a changed binary would have been recorded rather
  than refused; such a pin is now decided by its checksum alone. A reconciliation that refuses to
  re-record is shown by 'ai-tools status' in place of the agent's green line, and the refusal names
  the package directory to remove first -- a bootstrap at the installed version kept the changed
  binary.
- SECURITY: An agent whose vendor publishes no signed per-release checksum now gets an entrypoint
  pin too. Root records the checksum of the binary as installed, so a binary rewritten between
  sessions under the version it was recorded at -- the case a delivery-side signature cannot see,
  since it attests to what was delivered and not to what is on disk now -- refuses the next launch.
  'ai-tools status' names which of the two pins each agent holds, VERIFIED against UNCHANGED, and a
  reconcile that meets the same version hashing differently leaves the pin alone and says so
  rather than adopting the new value. A change that arrives with a new declared version reads as
  an update and is recorded again: the version is read from the toolchain, which the sandbox
  account writes, so on a host without SELinux this pin holds against the same-version rewrite
  alone. docs/system/entrypoint-verification.md states what each tier claims.
- NEW: Codex runs sandboxed, as the second supported agent. Install
  'ai-tools-agents-codex-restricted' (the umbrella pulls it), name it in AI_TOOLS_AGENTS in
  /etc/ai-tools/operator.conf and run 'sudo ai-tools-admin system bootstrap': typing 'codex' then
  starts a confined session with the same project allowlist, SELinux domain and ownership handback
  a Claude Code session gets, and with the skills and orientation text both agents share. Two files
  under /etc/codex are yours to edit with sudo -- what every session is held to, and the defaults
  applied ahead of any user config. Its denial set is swept on an enforcing host: a session raises
  one refusal of its own, a filesystem watch under the sandbox account's home, and the policy was
  not widened for it or for anything else. docs/agents/codex.md covers what it reaches, what the
  package turns off, and what a pinned sandbox mode costs a session, and docs/system/selinux.md
  lists the refusals a healthy session logs.
- NEW: An example audit rule that records every command a sandbox session runs ships as reference
  material at /usr/share/ai-tools/audit/ai-tools-cmd.rules.example, not enabled: the trail runs to
  thousands of events an hour, and the file's header states the auditd sizing to set before copying
  it into /etc/audit/rules.d.
- NEW: A claim and a session launch report the configuration files above a project that the sandbox
  account cannot read -- the ones a build collects by walking up from the project directory, so a
  build that reads one fails on a path outside it (.editorconfig, Directory.Build.props and the
  rest, for .NET). Both reports name the paths and change none of them.
- FIX: An agent started from inside another agent's session now finds its own state directory,
  cache and updater switch: every enabled agent's pins reach every session, so a Claude Code
  child under Codex reads the pinned configuration instead of running with none. What stays with
  the launching agent's sessions alone is its own fragment -- a custom Claude endpoint and its
  token are not in a Codex session's environment.
- FIX: On an enforcing host the handback daemon's journal records carry the session unit again
  (the read of the peer's cgroup was denied since the field was added), and a handback no longer
  leaves denials in the audit log for the cgroup read or for find's filesystem probe.
- FIX: The launcher symlink repoint works on an enforcing host: the helper read the entrypoint's
  execute bit through access(2), which the policy refuses, so every repoint the updater requested
  was refused as "not an executable file". A repoint or re-link is also held to the entrypoint the
  manifest declares before the link is written, where it used to fail one launch later at the
  label preflight.
- FIX: The session-end ownership sweep skips a working directory that is the sandbox home, so
  'codex --version' no longer walks the whole toolchain, and its journal line counts the paths whose
  owner changed rather than every call it made.
- FIX: 'install.sh uninstall' keeps an edited managed file under /etc/codex as
  '<file>.<YYYYMMDD>.retired' instead of deleting it, and removes one still byte-identical to the
  shipped copy -- the treatment rpm gives an edited %%config(noreplace) file.
- FIX: Linking the shared skills into a directory a host already holds (codex's admin-scope skills
  path) relabels the links placed and no longer runs restorecon over the host's own entries.
- FIX: 'ai-tools projects clone' refuses a missing or option-shaped value after --from, --branch
  and --dir under message codes of its own (MSG-J4P9, MSG-Z5V5).
- FIX: 'sudo ai-tools-admin system bootstrap' closes by naming the CLI rather than one agent's
  wrapper, so the next step it prints is right on a host running any agent.
- DOCS: The operator documentation is a tree of nine categories under docs/, each with its own
  index, and the front page is a map to it rather than the manual itself. Every page states what
  you can do and what happens when you do it; the mechanisms moved to the contributor rules, so a
  page stays accurate across a refactor.
- DOCS: docs/agents/ opens with the operator.conf lines that enable an agent, explains the settings
  whose names read as the opposite of what they do here (danger-full-access among them), keeps the
  codex page to what an operator does and sees, and states what an agent started from inside
  another agent's session gets.

* Tue Sep 15 2026 dagnode <tools@dagnode.com> - 0.18.0-1
- CHANGE: 'ai-tools' spells a command as a bare word -- a collection and its verb ('ai-tools
  projects claim DIRECTORY'), or one word for the host ('status', 'audit', 'stop') -- leaving
  '--' for options. The option spelling each command had is still accepted, rewritten ahead of
  every check and reported once with the preferred form, so your scripts run unchanged; update
  them at your convenience. docs/option-spellings.md maps every one onto its command.
- CHANGE: 'ai-tools --relabel' prints the root command to run and exits 2. The entrypoint
  reconcile is 'sudo ai-tools-admin system entrypoints relabel', which this CLI has never run.
- CHANGE: The shipped ai-tools-technical-docs skill sets 79 columns for a page a person reads
  and keeps 120 for the pages an agent retrieves, and its checker now reports the column a given
  file is measured at ('prose-check.py --print-width'), so a project can wrap prose to the
  standard without copying the widths into its own tooling.
- FIX: Resuming 'ai-tools projects clone' over a clone you had already opened no longer reopens
  a directory you had sealed inside it by hand. The clone is normalized while its root is still
  owner-only, and a later resume leaves the tree as it is.
- FIX: A clone whose tip commit holds a secret is no longer left with the agent refused at the
  clone root. The seal pass skips the clone's own directory, so the setgid bit and group it was
  given survive, and a clone reported ready is usable.
- FIX: The shipped writing standard and its checker do not name any path of this repository's,
  so every reference in them resolves on a host that installed the skill from the package. The
  checker also stops reporting a SELinux interface's XML documentation, a link reference
  definition, and a section-7 page's macros as prose it can measure.

* Sun Sep 13 2026 dagnode <tools@dagnode.com> - 0.17.1-1
- SECURITY: On a host that merges /usr/sbin into /usr/bin, a distribution-packaged agent in
  /usr/bin resolved ahead of the sandbox wrapper, so typing the launcher started a session outside
  the allowlist, the SELinux domain and the ownership handback. The PATH ordering fragment now
  ranks /usr/local/bin and /usr/local/sbin first, the order EL itself ships, and ai-tools-run's
  session PATH follows it.
- SECURITY: A second agent answering to an enabled launcher's name -- an operator's own 'npm i -g',
  or the vendor's distribution package at /usr/bin/claude -- is reported by the dnf transaction, by
  'install.sh', by 'sudo ai-tools-admin system bootstrap' and by 'ai-tools --status', each naming
  the binary found, the package owning it, and every enrolled operator whose login shell reaches it
  instead of the wrapper. Which of the two agents the host keeps stays the operator's decision.
- SECURITY: 'ai-tools --status' prints the wrapper's own path in its agent-version hint wherever
  this shell would resolve a bare 'claude' to another binary, so an operator following the report
  reaches the sandbox rather than starting a session outside it.
- NEW: 'ai-tools --status' says which binary each launcher runs in your shell, and
  'sudo ai-tools-admin operators add' says the same before it offers to wire the PATH ordering
  line.
- CHANGE: 'sudo ai-tools-admin system post-upgrade' keeps a '.rpmnew' after showing you the
  difference and names it as yours to delete, where it had offered to remove it before you had
  merged anything from it.
- CHANGE: The PATH ordering fragment is now 'path-order.sh'. The upgrade repoints the line in each
  enrolled operator's shell init and names any operator whose home it cannot read, whose line
  'sudo ai-tools-admin operators add USER' rewrites.
- CHANGE: The shipped ai-tools-technical-docs skill wraps Markdown at the column its reader takes
  -- 80 for a page a person reads, 120 for the pages an agent retrieves -- and stops reporting
  which word a line ends on.
- FIX: An account whose home has no '~/.config', as a service account that never logs in has, is
  enrolled with its 'allowed-projects' seeded, by 'operators add' and by 'install.sh' alike.
  Enrolment had been able to report success over a launch gate with no allowlist behind it.

* Sun Sep 13 2026 dagnode <tools@dagnode.com> - 0.17.0-1
- CHANGE: The optional SELinux group 'netcore' is replaced by two stable groups named for the access
  each grants: 'localipc', sockets and pipes between the session's own processes, and 'buildexec',
  execute on a claimed project's build output. A host with 'ai_tools_netcore' loaded is migrated in
  one semodule transaction by the ai-tools-selinux upgrade, by 'install-selinux.sh' and by an enable
  run; the old name is refused, so a script takes 'ai-tools-admin selinux groups enable localipc
  buildexec'.
- CHANGE: '-n' is gone as the short form of '--dry-run'. 'ai-tools --lockdown -n',
  '--project-unclaim --force -n' and '--stop -n' are refused as an unknown option, on the CLI and
  on the lockdown and stop helpers; type '--dry-run'.
- CHANGE: This release is the last one whose only CLI spelling is 'ai-tools --<verb>'. 0.18.0 adds
  the resource-grammar surface the admin CLI already uses ('ai-tools projects claim DIRECTORY') and
  keeps every current option working as an alias that warns, so a script written against 0.17.0
  keeps running.
- SECURITY: What an enabling host grants a session execute on narrows. 'netcore' granted execute on
  every file labelled ai_tools_project_t, so a git hook and any script in a claimed tree ran;
  'buildexec' grants it on the build-output directories an integration's manifest declares ('bin'
  and 'obj' for .NET), which a claim labels ai_tools_project_build_t. The type follows the directory
  name, so the scoping is a convenience rather than a boundary.
- SECURITY: An exclusion carrying an end-of-line comment ('!/path/to/keep  # note') was read under
  two grammars: the launch wrapper refused the carve-out while the claim's ACL walk granted the
  agent group its rwX ACL on it, and an allow entry carrying a comment or quotes resolved to no
  owner, which no-op'd every helper that hands ownership back. Every reader of allowed-projects
  takes one grammar now; check 'getfacl -R DIRECTORY' on a carve-out claimed before this release.
- NEW: Every refusal, warning and notice carries a message code ('MSG-' plus a letter, a digit, a
  letter and a digit), and 'ai-tools-messages(7)' lists every code with its severity and the
  component that emits it, so one lookup answers a code met on a terminal or selected in the
  journal. Each structured record carries the code as AI_TOOLS_MSG and the package version as
  AI_TOOLS_VERSION, so one situation is selected across releases:
  'journalctl AI_TOOLS_MSG=MSG-A6D8' lists every secret-named file a session wrote
  and the handback quarantined.
- NEW: The trail of a privileged operation names whose tree it was about, not only the root uid
  that wrote the line: every structured record a root helper writes carries AI_TOOLS_OPERATOR and
  AI_TOOLS_PROJECT, and the handback daemon records the session unit each root operation was served
  for. 'journalctl -t ai-tools-chown AI_TOOLS_PROJECT=DIRECTORY' answers what happened to one
  project, and on a host running two sessions the ownership record says which one asked.
- NEW: Each operator config file has a section 5 page the package replaces on every upgrade --
  'ai-tools-allowed-projects(5)', 'ai-tools-secret-patterns(5)', 'ai-tools-operator.conf(5)' and
  'ai-tools-custom-claude-endpoint.conf(5)' -- and 'ai-tools-providers(5)' documents every manifest key. Each
  template keeps a line per option beside its commented default and points at its page, so a
  corrected reference arrives with the package. operator.conf ships shrunk to that, as one .rpmnew.
- NEW: 'ai-tools --providers' names the SELinux policy groups each enabled integration declares and
  the host has not loaded, each with its description and the command that enables it.
- NEW: The shipped ai-tools-technical-docs skill gains a cross-reference system and four checks:
  ref-index.py mints and resolves reftags, so a reference into another file is rewritten when its
  target moves and reported when it is gone, and prose-check.py reports a positional reference ("the
  table below"), a command or option prose left unmarked, a comment line over 120 columns or ending
  on a tie word, and a config header over 72. '--new REV' reports what a rewrite introduced.
- CHANGE: 'install.sh' names the commit it deploys and refuses a checkout carrying uncommitted
  changes, listing each path with its git status code and marking the ones the sandbox account
  owns. '--allow-uncommitted' allows such a tree with a warning, and 'install.sh check-tree' runs
  the gate alone. The install leaves the checkout's own allowlist entry as it found it, where
  earlier releases removed it.
- FIX: A custom system prompt was refused as "not a text file" on every stock host. The wrapper
  read the file as the operator, and the shipped prompt is 0640 root:ai-tools with the operator
  outside that group by design; the content check now runs as the sandbox account, which can read
  it, and refuses the launch on a prompt that is not text.
- FIX: On an enforcing host, only the account that ran install-selinux.sh had its
  '~/.config/ai-tools' typed ai_tools_conf_t, so the root helpers were denied getattr on every other
  operator's allowlist, resolved no owner, and left that operator's projects sandbox-owned.
  'ai-tools-admin operators add' registers the rule for the account it enrols and install-selinux.sh
  sweeps the OPERATORS list; a re-run of either repairs an account whose rule is missing.
- FIX: A reinstall on an enforcing host could lose a file-context registration: install-selinux.sh
  and the ai-tools-selinux %post wrote the policy store without the lock the root helpers take, and
  the entrypoint relabel watcher fires into that window. Both take it now. A direct
  install-selinux.sh install also rebuilds ai_tools.pp through make wherever selinux-policy-devel
  is present, so a checkout whose policy sources moved on stops loading an earlier build.
- FIX: A refusal that was recorded and never printed now reaches the terminal: ai-tools-safedir's
  three declines to register a git safe.directory, ai-tools-unclaim's unknown target group and its
  five --unlisted identity checks, a claim whose ACL step found no setfacl, and the reclaim walk's
  two no-op outcomes. The CLI had reported such a step as failed without being able to say why.
- FIX: 'ai-tools --project-unclaim --force' on a registered project refuses and prints the unclaim
  to run, where it had accepted the flag with a notice and run the registered unclaim instead, and
  'ai-tools --status' reports a failed labelling record as what the last reconcile could not do,
  naming 'sudo ai-tools-admin status' for the entrypoint's live label.
- DOCS: Every man page takes one placeholder and font convention -- the uppercase vocabulary
  man-pages(7) uses (DIRECTORY, FILE, USER, GROUP, NAME, REF, WHEN), italic for what the reader
  substitutes and bold for what they type as shown -- so a literal reads apart from a slot on every
  page.
- DOCS: docs/multi-operator.md is an operator guide for a service account: what an enrolled account
  can do on its own, what every operator shares, and what stays private to each. It replaces a
  description of a proposed model that named a command the CLI does not carry.

* Wed Sep 09 2026 dagnode <tools@dagnode.com> - 0.16.0-1
- SECURITY: The built-in secret-name baseline changes what a host relying on it quarantines.
  '*.asc' and '*.crt' name public artifacts and are no longer secrets (the first had been
  quarantining this project's own shipped signing key), armored private keys still match as
  'secring.*' and 'privkey.*', about forty general credential names are added, and a few too
  specific for a default are dropped. An operator's own secret-patterns file is unaffected, since
  it replaces the baseline. The library carrying the baseline is readable by any account (644
  root:root), so the list can be read without sudo; root alone can write it.
- CHANGE: 'ai-tools --for <operator>' refuses a target account that has no config directory of its
  own and names 'sudo ai-tools-admin operators add <operator>' as the step to run first. In earlier
  releases it created the target's allowlist itself, which left that account a launch gate with no
  secret-patterns file beside it.
- NEW: Every session starts with a statement of the sandbox boundaries -- which commands are
  refused, that a script runs through its interpreter, that an exec bit is the operator's to set --
  linked into the agent's config directory under the filename its product reads as user-scope
  instructions (CLAUDE.md for Claude Code). A real file already at that path is kept, so an
  operator's own instructions are not displaced. The text is one shared asset under
  /usr/share/ai-tools/orientation.
- NEW: 'sudo ai-tools-admin operators add' writes an operator's config files, allowed-projects and
  secret-patterns, each 0600 inside a 0700 ~/.config/ai-tools. The seeded secret-patterns carries
  its header and no pattern, so the shipped baseline stays in force and keeps receiving each
  upgrade's additions, and the header says that writing a pattern replaces that baseline. A host
  installed from the RPM did not receive this file before.
- NEW: Each launch records in the journal how the operator's secret-patterns file differs from the
  shipped baseline -- what it adds, and which baseline names it drops, each of those a credential
  name that host no longer quarantines. A missing or empty file is the baseline itself, so the
  launch does not write a line for it. 'journalctl -t claude' shows the record.
- NEW: prose-check.py in the shipped ai-tools-technical-docs skill reports three more classes by
  default -- a person predicted where the system should be described, a domain mechanism written
  into a root CLAUDE.md, and an access verb dropped from a rewrite -- and its --kept mode reports a
  dropped RFC 2119 verb and a permission or ownership claim (a mode, an ACL entry, an owner:group)
  that a rewrite moved. --all adds the words that imply a count, such as 'both' and 'the two'.
- FIX: The daily toolchain update had stopped updating the agent while reporting success.
  nvm-update.service set PrivateTmp=, which in a systemd --user unit implies PrivateUsers=, so every
  host uid outside the sandbox account's read as 65534: the updater refused operator.conf and every
  agent manifest as not root-owned, installed npm alone and exited 0. The option is removed and the
  next scheduled run installs the current agent release. A run whose agent set is refused now
  fails, 'ai-tools --status' reports it, and the journal line names each refused path with the
  owner and mode that was read.
- FIX: A claim's setgid and lockdown walks read allowed-projects with the same grammar as the
  handback, so an entry carrying an end-of-line comment, or a quoted path holding a space, is
  covered by the claim-time walks as it already was by the hand-back.
- DOCS: The README states what the confinement does not cover -- a build script, git hook or test
  the operator later runs from the project runs as the operator, unconfined, with review as the
  control -- and addresses the agent directly with the conduct expected where a control leaves a
  choice. selinux/README.md no longer describes the sudo-to-helper path the handback socket
  replaced.
- DOCS: The permissions cheatsheet explains why a file created in a claimed tree is 0660 whatever
  the creator's umask (the directory's default ACL applies in its place), and the project lifecycle
  guide says what clearing that ACL at unclaim hands back.

* Sun Sep 06 2026 dagnode <tools@dagnode.com> - 0.15.0-1
- CHANGE: The ai-tools-admin commands are spelled as a resource grammar, so the names an
  administrator types are 'operators add <user>', 'operators remove <user>', 'operators'
  (which lists them), 'selinux groups', 'selinux groups enable <name>', 'selinux groups
  disable <name>', and 'system post-upgrade'. The old spellings -- operator add, selinux
  list-groups, selinux enable-group, selinux disable-group, postupgrade -- are gone and are
  not aliased. Update any script, cron job or runbook that calls them. What each command does
  is unchanged.
- CHANGE: The entrypoint reconcile is now 'sudo ai-tools-admin system entrypoints relabel'.
  'ai-tools --relabel' is gone and is not aliased; running it prints the new command and exits 2.
  Update any script, cron job or runbook that calls it. What the command does is unchanged: it
  verifies each agent binary against the checksum its vendor signed, pins the result, then
  restores the SELinux label. The command moved because it runs as root, and root commands live on
  ai-tools-admin.
- CHANGE: Provisioning is now 'sudo ai-tools-admin system bootstrap'. The standalone
  'ai-tools-bootstrap' command is gone and is not aliased, and its /usr/sbin symlink goes with it.
  Update any script, kickstart or runbook that calls it -- the %post banner and the install
  output already print the new spelling. What the command does is unchanged, including the
  AI_TOOLS_NVM_VERSION and AI_TOOLS_NODE_MAJOR settings it reads and its re-run after enabling
  another agent. A host installed from source keeps the old /usr/sbin/ai-tools-bootstrap symlink
  until it is removed by hand; an RPM upgrade removes it.
- CHANGE: The dotnet integration is administered through 'sudo ai-tools-admin dotnet <verb>':
  'dotnet bootstrap' (was 'ai-tools-dotnet setup'), 'dotnet tools install <pkg...>' (was
  'install-tools'), and 'dotnet status'. The standalone 'ai-tools-dotnet' command is gone and is
  not aliased, and its /usr/sbin symlink goes with it, so ai-tools and ai-tools-admin are the only
  two commands this stack puts on your PATH. Update any script or runbook that calls it. What each
  command does is unchanged, including the journal tag and log file it writes
  ('journalctl -t ai-tools-dotnet', /var/log/ai-tools/dotnet.log). A host installed from source
  keeps the old /usr/sbin/ai-tools-dotnet symlink and the helper it points at until both are
  removed by hand; an RPM upgrade removes them.
- NEW: An installed provider package can add its own command domain to ai-tools-admin, which is
  how 'dotnet' arrives above. 'ai-tools-admin --help' lists the domains this host has, each with a
  line describing it, and every domain answers its own --help. Installing a package is what makes
  its commands exist -- enabling the provider in operator.conf is a separate question, and still
  decides what a session gets.
- NEW: A contributed command is checked before it runs, and every check refuses rather than
  guesses. It and its directory must be root-owned and writable by neither group nor other, and one
  file failing that refuses every contributed command on the host: only root may write there, so a
  file that is not root's alone is one something else can rewrite between runs. A packaged command
  installs in the correct state, so the remedy is to reinstall the package owning it ('rpm -qf'
  names it) and find out how the file changed -- not to re-permission it in place. Each command
  must also declare the domain it is installed as, the least ai-tools-admin interface version it
  needs, and the verbs it answers; one claiming a name ai-tools-admin already uses is refused
  rather than merged. Writing an integration of your own: the declaration is three comment lines,
  documented in .claude/rules/providers.rule.md, and a floor of 1.0 stays valid for every
  ai-tools-admin that implements 1.x.
- NEW: 'sudo ai-tools-admin system bootstrap --scope full' provisions the toolchain and then runs
  the setup of every integration enabled in operator.conf, so a host that also runs .NET is
  provisioned in one command. A bare 'system bootstrap' is unchanged and still does the minimum
  that works: the toolchain and the enabled agents.
- CHANGE: The %ai-ops sudoers drop-in is down to two rules, the session lifecycle: launch a
  session, and stop every session. The passwordless rule for the relabel helper is removed, so an
  operator without a general sudo grant can launch and stop sessions, and cannot run the
  reconcile by hand. Nothing else changes for them: the post-upgrade relabel still runs on its own
  through the root-side watcher and the agent package's install scriptlet.
- NEW: 'ai-tools-admin --help' and '-h' print the command summary, and '--version' prints the
  installed version. The tool previously answered a wrong command with a one-line error and had
  no way to show its surface at all. Both answer any caller rather than only root, so any
  account can read what the tool does without sudo.
- NEW: ai-tools-admin(8) documents every command, its arguments, the exit codes and the files
  each one touches, with worked examples, 'system entrypoints relabel' among them.
  'man ai-tools-admin'.
- CHANGE: A rejected command line exits 2 rather than 1, so an unattended caller can tell a
  command nobody can type correctly from an operation that ran and failed. Exit 0 and exit 1
  keep their meanings.
- NEW: 'sudo ai-tools-admin status' reports the same host 'ai-tools --status' does, and completes
  the three readings an operator cannot make and sees as '?': the sandbox account's own systemd
  --user units, read live; each agent's entrypoint pin, which lives in a directory only root can
  enter; and the SELinux type each agent path carries. That last one is what no other command
  gives -- 'ai-tools --status' reports what the last relabel achieved, which may be hours old,
  while this reports the label on the file now, so a label that has drifted since is visible
  without running the reconcile. It reads the labels and does not relabel, it does not take an
  argument, and it exits non-zero when something needs attention, so it runs from a monitor or a
  cron job without parsing its output.
- CHANGE: 'sudo ai-tools --status' now resolves the sandbox account's systemd --user units live
  instead of reporting them from their last-run stamp, so root sees the same verdicts either way.
  Run as yourself the command is unchanged. A live reading only ever adds an answer: a unit that
  is stopped or failed is reported as such outright, while one that is running is still checked
  against its last-run stamp, so a timer that is loaded but has stopped firing still reports
  STALE rather than OK.
- NEW: The shipped ai-tools-technical-docs skill carries prose-check.py, which reads the files it is
  given and reports the writing rules a regex can see: quantifiers fronted onto the object,
  absolutes with no guard named in the sentence, mirrored clauses, history in reference prose, and
  filler. It reports and does not block:
  'python3 /opt/ai-tools/skills/ai-tools-technical-docs/prose-check.py <file>'.
- CHANGE: The installer's closing steps point at 'ai-tools --status' in place of a systemctl line
  for one timer. The status report covers that timer along with the handback socket, the relabel
  watcher and the service it triggers, and names the command to run for anything it reports broken.
- FIX: A claim writes its allowlist entry on a line of its own where the registry's last line ends
  without a newline. The two ran together into one entry naming neither path, which took the
  project already registered out of the launch gate, and the claim then reported the failure it had
  just produced. A host that hit this still holds the joined line in allowed-projects: delete it and
  re-claim both projects.
- FIX: 'ai-tools-admin operators add' creates a ~/.bash_profile that reads the account's ~/.bashrc.
  Bash reads that file alone at login, so an account provisioned without skel dotfiles -- a service
  account, usually -- was enrolled with a profile holding only the PATH line and lost its nvm init
  at login. A profile that already exists is left as it is; add '. ~/.bashrc' to one that lacks it.
  The enrolment also reports when the account's login shell reads neither file, since this wiring
  governs bash.
- FIX: An upgrade names only the setup steps the host still owes. The base post-install block
  printed unconditionally, so it told a provisioned host to run the bootstrap and enrol an operator
  it already had, under a headline announcing a fresh install. Each line is gated on the state it
  would create rather than on install-versus-upgrade, which also covers a host that lost half its
  setup.
- FIX: The installer keeps one operator.conf.<date>.shipped copy per baseline. Running it again
  against an unchanged source tree dated another copy on every pass, leaving /etc/ai-tools a
  directory of identical files to read past. The .bak side is unchanged: it records that a run
  replaced the file, so every rewrite still writes one.
- FIX: './install.sh install' reports the operator it is working for instead of asking a question
  with one usable answer. A re-install re-asserts an existing enrolment whichever way that prompt
  was answered, so an invoking account already in OPERATORS and in ai-ops was asked to confirm what
  the run would do either way. '--operator' still names a different account, which is the route to
  enrolling a second operator.
- FIX: An install closes a fully labelled agent's block with that agent's own verdict, in place of
  "unrecognized labelling result: agent claude-code ok" and a pointer to chase a label that was
  already correct. The labelling report ends with a per-agent line, which the installer's renderer
  now reads alongside the per-path ones; those per-path verdicts still decide the install's
  outcome.

* Mon Aug 31 2026 dagnode <tools@dagnode.com> - 0.14.0-1
- NEW: 'ai-tools --project-create <path>' creates a project: one directory, an empty git
  repository, a README.md naming it, then the ordinary claim on the result. It was an alias for
  --project-claim, which refuses a path that does not exist, so the one thing its name promised was
  the one thing it could not do. It does not ask what it can answer for itself -- no proceed
  confirmation, no secret scan and no git-history question over a tree it just created -- which
  leaves the traverse grant as the only prompt, and it does not take -y, since the prompts it
  would pre-answer are not asked. A path that already exists and a parent that does not are each
  refused, naming the command that applies.
- NEW: 'ai-tools --project-remove [path]' releases a project AND deletes its directory. It was an
  alias for --project-unclaim, so the verb named after removal left the directory in place;
  --project-unclaim stays the non-destructive reversal. An exact allowlist entry is the only thing
  that authorizes a deletion -- an ancestor, a path inside a project, an unregistered path, and an
  entry containing another claimed project are each refused -- and there is no --force. It
  confirms twice, a default-NO prompt and a typed project name with no default at all, so a
  deletion needs an operator at the prompt; only this verb's own -y pre-answers them, and -y
  requires an explicit path so an unattended run cannot delete the directory it started in.
- FIX: --project-create now produces a project the agent can actually read on a host whose umask is
  077. The directory, the README and .git were born owner-only, which the claim that follows
  honours as a deliberate seal and skips -- so the verb registered a project whose README the agent
  cannot read, having just reported that it was normalizing it. It sets group-readable modes
  instead of inheriting them, and says what it set rather than asking.
- FIX: --project-remove checks that it can unlink the project from its PARENT directory before it
  deletes anything. On a parent the operator cannot write, the deletion previously removed every
  file, failed on the top directory, and left an empty husk whose registry entries had already been
  dropped -- exactly the outcome the pre-flight exists to prevent.
- FIX: --project-remove refuses when the project's allowlist entry cannot be dropped, and names the
  line to delete by hand. That entry is the agent's launch gate, so deleting the tree past a failed
  de-registration stranded the one entry the teardown order exists to remove.
- NEW: 'ai-tools --project-disable [path]' parks a claimed project and '--project-enable [path]'
  brings it back. Parking takes a project out of service without unclaiming it: no session starts
  there and the ownership handback stops restoring files written under it, while group ownership,
  ACLs, setgid and the SELinux label are untouched -- so re-enabling leaves access exactly as it
  was. The line is edited in place, so an allowed-projects you keep as an ordered,
  commented document comes back byte-identical after a park and a restore. --project-disable
  refuses a project nested inside another, since that line would be indistinguishable from a
  carve-out withholding a subtree, and --project-enable refuses a carve-out for the same reason.
- NEW: 'ai-tools --project-unclaim --keep-entry' hands the files back with clean permissions and
  leaves the project's line parked in place. It serves the release cycle: seal a tree before a
  release, then claim it again for the next stage without its entry moving to the end of the file.
- CHANGE: The CLI reads the parked state. A '!'-prefixed line is a workflow that predates any verb
  for it and the CLI could not see one, so a parked project was indistinguishable from a project
  never claimed: a claim appended a duplicate under an exclusion that still won and reported
  success, while --project-unclaim, --project-remove, --lockdown and --reclaim refused it as "not a
  claimed project". Entry state is now reported apart from effective reachability, since a project
  whose own line is clean can still be parked by an ancestor or a glob.
- FIX: A launch refused in a parked project names --project-enable. Both a parked project and a
  subtree an operator withheld from an enclosing project were refused as "excluded by '!' rule",
  which left the operator to work out which of the two they had -- and the screen they reached next
  offered to claim a project that was already claimed. One is now one command, the other an edit.
- FIX: './install.sh install' asks before de-registering its own checkout when that allowlist entry
  carries a comment. It matched only a line spelled exactly as the install directory, so a
  commented entry read as absent, the operator was never asked, and the entry stayed.
- FIX: A claim no longer closes with a success mark over root steps that did not apply. With a
  mistyped password all four -- group, setgid, ACLs, label -- could fail, each printing its own
  warning, and the claim still reported "claimed" over a project the agent cannot enter. It now
  reports what is still pending and exits non-zero. The first failure also asks once, default NO,
  whether to attempt the remaining steps, instead of costing three password prompts per step on a
  host where sudo does not cache credentials.
- FIX: --project-unclaim reports when the filesystem hand-back did not run, and exits non-zero.
  That step is what revokes the agent's access to the FILES; everything else the verb does is
  registry work, so an unclaim that under-applied told the operator access was removed while the
  tree stayed group-owned by the sandbox account. --sandbox-create no longer reports "sandbox
  ready" when git safe.directory could not be added, and --project-remove keeps its check mark for
  the deleted tree but names the cleanup that did not run.
- FIX: A claim over a tree the resolved operator does not own is refused before its first registry
  write, naming the chown that makes it claimable. 'mkdir ~/proj && ai-tools --project-claim --for
  svc ~/proj' is the common way to reach that state: every inode failed the helpers' owner guard,
  so the claim applied its registries and its label, did not grant any access, and finished with
  a check mark over a project that account cannot enter.
- FIX: The setgid and ACL walks report how many paths they skipped because a third party owns them,
  with the project root stated in its own words -- every directory below an unreachable root
  inherits neither the group nor the ACL, so that case is the outcome of the whole claim rather
  than one skipped path.
- FIX: Claiming a project for a secondary operator, and every 'ai-tools --project-claim --for
  <operator>', now applies the SELinux label. The label step read a single operator's
  allowlist -- the primary's -- and refused a path absent from it, so on an enforcing host the
  claim finished registered, git-trusted and ACL'd but unlabelled, which is a project the agent
  cannot work in. It was reported ("1 step(s) that grant the agent access did not apply") rather
  than silent, but it could not succeed. The label's authorization now comes from whichever
  operator's registry holds the project.
- FIX: 'ai-tools --project-claim --for <operator>' sets git's core.filemode as that operator. It
  ran git as the invoking user, so the claim either reported the target's tree as "not a git work
  tree" or was refused the write into a .git/config that account owns.
- FIX: A project directly under your home -- /home/<you>/<project> -- is reachable again. Vetting
  an ancestor for the traverse grant reused the rule written for whole-tree targets, which refuses
  every home root, so such a project was reported permanently unreachable with a sandbox clone the
  only route in. Granting search permission on one directory is now its own rule: your own home
  root is allowed, while every system directory, /home itself and any other account's home root
  stay refused. Under --for the grant applies as the target operator, so a claim made for someone
  else can set it on ancestors that belong to them instead of warning on each one.
- FIX: The checks that ask whether an SELinux policy module is loaded could report a loaded module
  as ABSENT, at random, and more often the more modules a host has. That silently cost an entrypoint
  relabel its file-context registration and the dotnet integration its label step. Five probes
  carried the fault; all five are fixed, and the same shape was costing the container test suite
  red runs on a man-page check that was correct.
- CHANGE: An unattended entrypoint reconciliation answers from the pin already on disk when the
  installed version, the binary's bytes and every verification input are unchanged. A single dnf
  upgrade could otherwise re-fetch and re-verify the vendor's signed manifest several times, which
  on an air-gapped host meant two connection timeouts per agent per run to leave the pin exactly as
  it was. 'ai-tools --relabel' still re-verifies the signature every time, which is what an operator
  runs it for; a pin recording no digest is never reused.
- FIX: A package upgrade reports honestly what it did with the shipped skills and agents. The four
  withdrawn documentation skills were reported "up to date" and retired seconds later in the same
  transaction, "seeded (vN)" carried the previous asset's version rather than the new one, and the
  update question was drawn on dnf's terminal, where no one could answer it. No host ends an
  upgrade in a different state; what an operator is shown while it happens is now correct.
- CHANGE: The first-run screen an agent shows in a directory it cannot work in states each choice
  once, leads with the action rather than the refusal, and says which option does not start a
  session there. It has no default: an unattended or piped run cancels, and the cancel path prints
  both commands plainly below the frame where they can be copied.
- CHANGE: 'ai-tools --help' is orientation -- the verbs grouped by what they are for, one line
  each, the three flags that cross verbs, and a pointer to ai-tools(1). The man page is now the one
  reference for options and gains full entries and examples for --project-create and
  --project-remove, which it had documented as aliases, and the runas grant a --for create or
  remove needs.
- FIX: 'ai-tools --help' and 'ai-tools --version' run on a host whose install never finished. The
  provisioning gate refused them, so --help answered with a refusal naming ai-tools-bootstrap --
  the only place the command could still be found.
- CHANGE: The project lifecycle guide follows the lifecycle: choose a model, create or claim, work,
  clone, park, release, delete, act for another operator, then the permission reference. Each
  section opens with a runnable command, and the guide now covers --for, the parked state and
  --keep-entry. It also separates --reclaim from unclaiming -- bringing a project back after an
  unclaim is --project-claim run again, not --reclaim -- and states which routes into the tree a
  release actually closes, in the order that matters. The README leads with the --project-create
  one-liner and keeps --project-claim beside it.
- Upgrading from 0.13.x requires only dnf.

* Sat Aug 29 2026 dagnode <tools@dagnode.com> - 0.13.0-1
- CHANGE: "Operator" now names exactly two facts -- membership of ai-ops and a name in OPERATORS,
  both written by 'ai-tools-admin operator add'. A general sudo grant is a THIRD, independent axis
  this project never writes, records, or infers: the host's own sudoers decides it. An account
  holding only the two is a first-class operator -- it launches sessions and has projects claimed
  for it with --for -- rather than a half-configured one. The requirement that follows is now
  stated: a host needs at least one operator holding a general grant, or no project on it can be
  claimed by any principal, root included. Nothing changes on an existing host; what changes is
  that a refusal now says which of the three you are missing.
- NEW: A verb whose root helper you hold no sudo grant for is refused BEFORE sudo asks for a
  password. sudo authenticates before it decides whether a rule matches, so a restricted operator
  was made to authenticate and then turned away, for a decision that was knowable without asking.
  The refusal names the command that does work -- for most verbs the same command with
  '--for <you>', run by an operator who holds a grant. It reports rather than decides: an answer it
  cannot read falls through to sudo, so nobody loses a command they do hold the grant for.
- NEW: Root may run the commands that write no operator-owned state -- --audit, --status, --list,
  --providers and --stop. --audit needs root by construction (its trail is 700 root:root) and was
  unreachable from both sides on a host whose only operator does not hold a general grant. Every
  command that writes a registry still refuses root, since a registry owned by root names an
  operator whose own launch gate cannot read it.
- NEW: 'ai-tools --stop' runs with no password in its bare form, so a service that detects a session
  which must end immediately can escalate to a full stop with nobody present. A control unattended
  monitoring cannot exercise is unavailable during exactly the incidents it exists for. The grant is
  pinned to that bare form: --force (which drops the grace period, and the current turn's unsaved
  work with it) and --dry-run still prompt. It now also works on a host that is unprovisioned or
  that enables an agent other than Claude Code -- a stop must not depend on what it is stopping.
- FIX: 'sudo ai-tools --stop', the form 0.12.0 documented, was refused on every host: --stop sat in
  the set of verbs the CLI refuses root for, though it does not write any operator state. Run it
  as yourself -- 'ai-tools --stop' -- and root may now run it too.
- NEW: 'install.sh --operator <account>' names the account to enrol instead of silently adopting
  SUDO_USER, and an interactive install asks. Root, the sandbox account, an unknown name and a name
  with no home are each refused by one rule whichever route the name arrived by, so an unattended
  from-source install can enrol an account other than SUDO_USER.
- NEW: 'sudo ai-tools-admin operator add <name>' reports which of the two operator shapes it just
  created, by asking sudo about the enrolled account directly. Group membership cannot imply a
  sudoers rule, so asking is the only way to know -- and the administrator learns at the moment of
  the decision whether that account can claim projects or needs another operator to claim for it.
- CHANGE: A shipped skill or agent is now UPDATED by default on upgrade. It was only ever replaced
  when an operator answered yes at a prompt, and a package scriptlet has no terminal, so every dnf
  upgrade silently took the keep default with its output discarded -- a host stayed on whatever
  version it first seeded and was never told. Assets seeded before this need ONE interactive
  './install.sh install' or 'sudo ai-tools-bootstrap' to move; after that, upgrades deliver new
  versions on their own. A withdrawn asset is moved to /opt/ai-tools/retired rather than deleted.
- CHANGE: The four documentation skills (reference, usage, doc comments, changelogs) are replaced by
  one writing standard, ai-tools-technical-docs, which also covers commit messages, man pages, and
  error and log output. The four are removed from the live skills root on upgrade and kept under
  /opt/ai-tools/retired; a skill of your own under one of those names is left alone.
- NEW: 'ai-tools --status' reports the LABELLING half of the entrypoint reconciliation beside the
  verification half. An upgrade whose relabel failed previously reported a healthy host -- the
  watcher OK and a fresh green VERIFIED line, both true, with the failure between them writing no
  record at all. ai-tools-relabel.service is reported too, judged by its last run rather than by
  is-active, which a healthy oneshot service always fails.
- FIX: An upgrade could leave the entrypoint and config-directory SELinux rules unregistered. The
  agent package's %post and the relabel watcher the same transaction triggers ran at once, and
  semanage reports an error to whichever process finds the policy store held rather than waiting,
  so both runs failed on a store neither had broken. They now take a shared lock, and a refusal
  carries semanage's own reason instead of naming none -- a held store and a type the loaded policy
  does not define need different remedies.
- FIX: A policy module that failed to load during install left no trace at the point it happened,
  surfacing much later as a relabel that cannot register its rules and a launch that fail-closes.
  The scriptlet now prints semodule's message and the command that repeats it.
- FIX: A refusal that suggested a claim command could name a directory nobody typed. It scanned the
  arguments for one that exists and fell back to the current directory, so a mistyped project path
  produced a plausible-looking claim of whatever repository you were standing in -- observed live.
  A path you named now passes through as typed.
- FIX: 'ai-tools-admin operator add' read a sudo that failed for its own reasons -- an unreachable
  sudoers backend, a host that refuses -l -- as proof the account does not hold a grant, sending an
  administrator to a --for workflow they did not need. It now reports "undetermined" unless a
  second probe confirms sudo is answering at all.
- FIX: ai-tools(1) documents the exit codes it returns, including the three specific to --stop, and
  both man pages follow the shipped man-page guideline (ENVIRONMENT, EXAMPLES, and the lifecycle
  guide cited at the path the package installs it to).
- Upgrading from 0.12.x requires only dnf, with one exception: shipped skills and agents
  seeded before this release move on the next INTERACTIVE './install.sh install' or
  'sudo ai-tools-bootstrap', not on the dnf upgrade itself.

* Mon Aug 24 2026 dagnode <tools@dagnode.com> - 0.12.0-1
- NEW: 'sudo ai-tools --stop' ends every agent session running on this host, and everything it
  spawned. Until now every control changed only what the NEXT launch gets -- unclaiming a project,
  disabling a provider, revoking an operator -- and "stop what it is doing, now" meant hunting for
  units in an account you cannot reach. Sessions are found by their cgroup, so a child that
  double-forked or called setsid is still ended; each gets ten seconds to exit before it is killed.
  Preview with --dry-run, skip the confirmation with -y, skip the grace period with --force. It
  reports what it ended, and because a killed session cannot run its own hand-back it names the
  --reclaim for each project it interrupted. Use /exit inside a session you are simply finished
  with. Details in /usr/share/doc/ai-tools/session-stop.md.
- NEW: The agent binary is checked against the checksum its vendor SIGNED, and the verified value
  is pinned where the sandbox account cannot write it -- so a binary altered after installation
  refuses to launch. npm's integrity hash covers what was delivered, not what is on disk weeks
  later, and 'npm install -g' does not reinstall an unchanged version, so such a change would
  otherwise persist across every session and operator. The signing key ships in the package rather
  than being fetched, and the pin is written automatically by the watcher that already relabels
  entrypoints, so a release does not add any maintenance step. Requires gnupg2 (gpgv).
- NEW: 'ai-tools --status' shows that verification per agent: VERIFIED with the pinned version and
  how long ago, or unverified. It is the only window an operator has onto it, the entrypoint itself
  living in a toolchain they cannot read. Unverified counts against the exit status only where
  verification is required, so an air-gapped host does not alarm.
- NEW: AI_TOOLS_REQUIRE_ENTRYPOINT_VERIFY=yes in operator.conf refuses to launch an entrypoint
  carrying no verified checksum, and keeps the updater from activating a release it could not
  verify -- for hosts that should never run an unattested agent. A checksum MISMATCH always refuses
  regardless of this key. Off by default. See docs/entrypoint-verification.md.
- NEW: 'ai-tools --relabel' now reconciles the whole entrypoint -- verify, pin, then label -- so it
  is also how to pin one on a DAC-only host, or on a host the watcher was offline for. An
  unreachable vendor is not an error; only a mismatch fails the command.
- NEW: 'sudo ai-tools --audit [--since <when>]' reads back what has refused, been rejected, been
  stranded or been flagged. These detections were already being recorded; what they lacked was a
  reader, each landing in a root-only file or a journald tag someone had to think to query. It exits
  non-zero when anything is reported, so it runs from cron or a login banner without parsing its
  output. Launch refusals are reported separately, since those lines come from the sandbox account
  itself and are for reconciling against the root-only trail rather than relying on alone. Window
  defaults to 7 days; a --since date(1) cannot parse is refused rather than read as "everything".
- NEW: Every tool call a session makes is recorded where the agent can append but neither edit nor
  delete -- 'journalctl -t ai-tools-hook _UID="$(id -u ai-tools)"', or '-o json' for structured
  fields. The session's own transcript is agent-owned, so after an incident no independent record
  existed to reconcile it against; now there is a record of what ran and what was written. Each
  record is bounded on purpose: for a shell command, its first two words and word count, never the
  command line -- a here-doc body or a credential in an argument never reaches the journal.
- NEW: 'ai-tools --for <operator>' claims projects on behalf of another enrolled operator, so a
  passwordless service account that runs an agent can be given work. The entry lands in that
  account's registry, which is what makes the project theirs: files the agent writes are handed
  back to them, the per-project ACL grants them, and their next launch finds the project claimed
  instead of prompting for a password it cannot supply. You claim once, with your own password, and
  the account never meets a sudo prompt. Accepted on --project-claim/-create,
  --project-unclaim/-remove, --lockdown, --reclaim and --list; refused elsewhere rather than
  quietly ignored. Enrol the target first with 'sudo ai-tools-admin operator add <name>'.
- NEW: Sandboxed agents now carry a shared standard for building and operating systems that act
  with autonomy -- what constrains a system, what watches it, and what a human does when a
  threshold is crossed -- which also binds the agent's own conduct in the sandbox. Seeded with the
  other shipped skills; it is ready to use as seeded.
- FIX: On a DAC-only host, launch verified one path and started another: it checked the resolved
  entrypoint but handed systemd the launcher symlink, leaving the preflight as a window in which
  that link could be repointed. It now resolves once, uses that single path for both, and re-checks
  it immediately before starting. SELinux hosts were never exposed to this.
- FIX: 'ai-tools --relabel' could report success while every launch stayed refused, exiting 0 with
  "entrypoint is not installed" for an agent that was in fact installed elsewhere than its package
  declares. That case now exits non-zero and names the real cause, and "not installed" is reported
  only when the agent genuinely is not provisioned.
- FIX: A fresh install left the entrypoint relabel watcher enabled but not started, so
  'ai-tools --status' showed it DOWN until a reboot -- and a Node auto-upgrade in that window left
  the next launch refusing on an unlabelled entrypoint. It is started at install.
- FIX: A fresh toolchain bootstrap no longer emits "warning: adding embedded git repository: .nvm".

* Tue Aug 18 2026 dagnode <tools@dagnode.com> - 0.11.1-1
- FIX: A toolchain update that could not reach the npm registry failed with an empty journal and
  left ai-tools --status reporting FAILED until the next day's window. It now says what it could
  not reach, reads SKIPPED instead (the toolchain is unchanged; STALE after 48 hours if it
  persists), and retries every 30 minutes for up to 6 hours. The daily window moved to 07:55 local
  time, and it and the tracked Node LTS series are overridable with 'systemctl --user -M
  ai-tools@.host edit'.

* Tue Aug 18 2026 dagnode <tools@dagnode.com> - 0.11.0-1
- NEW: ai-tools --status is a single health report for the pieces a session depends on: the
  ownership-handback socket, the post-upgrade relabel watcher, and the sandbox account's toolchain
  updater and its timer. Each reads OK, STALE, DOWN, FAILED or not-installed, with what breaks
  while it is down and the exact command that fixes it. It also names the active Node version, and
  exits non-zero when anything is broken, so it can be run from cron or a monitor without parsing
  its output. A unit this host cannot query is not counted as a fault.
- NEW: The report covers the toolchain updater even though it runs in the sandbox account's own
  systemd user instance, which your session cannot query. Until now a repeatedly failing update was
  invisible and the toolchain simply stopped advancing; each run's time and exit code are now
  recorded where the report can read them, and a successful run older than 48 hours reads STALE
  rather than OK -- an update that stops being triggered leaves Node and the agent packages quietly
  falling behind while every recorded run stays green. Anything reported broken prints the commands
  to read its journal and restart it, which differ from the usual ones because the unit belongs to
  that account's user instance.
- NEW: Launching a session runs the same health check first and warns when a service it depends on
  is down, instead of letting the failure surface later as a confusing symptom.
- NEW: ai-tools --sandbox-create is scriptable: --from, --branch, --dir and -y give every input a
  flag and a default, with the prompts kept as the interactive fallback, and the confirm previews
  the exact git commands. The branch may be any valid git ref and now defaults to
  sandbox/<name-of-source> (previously ai-tools/sandbox-<owner>/<leaf>); the name is convention
  only -- no code parses it -- so no behaviour depends on the change.
- NEW: ai-tools --project-unclaim --force releases a copy of a claimed project -- one moved or
  copied elsewhere that still carries the ai-tools group and ACLs but that no allowlist names. It
  changes only paths that still carry ai-tools access; --dry-run, --full and --group support
  scripted use.
- NEW: ai-tools --lockdown also seals the paths you sealed by mode rather than by name, so a file
  or directory made owner-only after the claim is cleaned up without waiting for the next one.
  --dry-run previews that pass as well, naming each path and what would come off it.
- NEW: ai-tools --project-claim reports, in its Review block, a sealed directory whose setgid bit
  belongs to a third group -- the one piece of residue a claim leaves, since it cannot tell a
  deliberate choice from a leftover -- with the chmod g-s that clears it.
- NEW: ai-tools --list flags more kinds of inconsistent allowlist entry under Suggested cleanup,
  each with a copy-paste fix: a glob written in an allow line (globs work only in '!' exclusion
  lines, so a glob allow entry silently fails to match), a stale '!' exclusion whose path no
  longer exists, and a git safe.directory entry that no allowlist line lists. The report stays
  read-only.
- NEW: AI_TOOLS_REQUIRE_SELINUX=yes in operator.conf lets an operator require SELinux confinement:
  a session then refuses to launch on a host where the ai-tools policy is not enforcing, instead of
  falling back to DAC-only. Off by default, so intentional DAC-only hosts are unaffected.
- CHANGE: ai-tools --project-unclaim now leaves a hardlinked file alone, in both modes. Changing it
  would change every other name for the same inode, including names outside the project -- which is
  what a locally cloned repo has, since git hardlinks .git/objects to the repo it was cloned from.
  Those files keep the group they have, so the agent is not off them: the count is reported at the
  end of the run, with the find command that lists them, and you decide.
- FIX: Claiming a project no longer opens files and directories you had made owner-only (0600,
  0700) to the agent. The setgid pass regrouped every directory you owned -- at claim and again on
  every session start -- while the ACL pass skipped them; both now honour the seal, and the claim
  reports how many paths it skipped. Re-claim an existing project to repair directories already
  regrouped.
- FIX: Sealing a path now removes the sandbox residue behind the mode. A path created inside a
  claimed tree inherits the group, the setgid bit and the project ACL at create time, and a later
  chmod only masks them -- so widening the mode once re-activated the lot. The claim walk, the
  lockdown and the ownership handback all strip it now, removing only what the sandbox put there
  and leaving your mode bits, ownership and other ACL entries alone.
- FIX: A locked secret is owned <you>:<you>, not <you>:ai-tools. The proactive lockdown and the
  on-write quarantine gave the same secret two different owners, and the sandbox group would have
  re-exposed it the moment its mode was widened.
- FIX: A session could silently run unconfined on a host that did have the SELinux policy loaded.
  The pre-launch confinement probe read module presence from the root-only policy store, which the
  sandbox account cannot read, so it always saw "absent" and on one path launched DAC-only. It now
  derives module presence from the world-readable file contexts, so a loaded policy is detected and
  an installed-but-unverifiable confinement fails the launch closed rather than open.
- FIX: A sandbox clone gets the project SELinux label it needs. Clones under
  /var/opt/ai-tools/sandbox-projects were left unlabelled because EL and Fedora alias /var/opt to
  /opt before matching file contexts, so the clone-area rule was never reached -- and a launch
  refused with "SELinux label still missing" right after the claim had reported success. Labelling
  now also verifies the type it applied, so a mislabel surfaces at claim or relabel time instead of
  at the next launch.
- FIX: The project and sandbox verbs check their target before changing anything. --project-unclaim
  refuses a directory that is neither a claimed project nor an ancestor of claimed ones, refuses a
  protected system directory up front, and hands ownership back before dropping the allowlist entry
  -- previously it could drop the entry first and leave the tree in the agent's group, releasing
  the entry alone. --sandbox-remove and the per-project verbs likewise refuse a target that is not a
  recognized sandbox clone or claimed project, so a mistyped path cannot delete or re-permission
  the wrong tree.
- FIX: ai-tools --list is reliable on a hand-edited allowlist. An entry written with an end-of-line
  comment or quotes, or reached through a symlink, is now recognized everywhere the CLI reads the
  list -- such an entry was invisible to several checks, so claiming it appended a duplicate line,
  unclaiming it reported "not listed" and left the agent's access behind, and launching after an
  in-place claim could fail with "the claim did not complete." A stale or protected entry no longer
  aborts the listing either, which used to hide every entry after it along with the Suggested
  cleanup and Maintenance sections.
- FIX: The post-upgrade relabel watcher (ai-tools-relabel.path) is enabled on install, so the agent
  entrypoint is re-labelled automatically after a Node toolchain upgrade. Without it a launch after
  an upgrade could fail closed on a mislabelled binary until you ran ai-tools --relabel by hand.
- FIX: Upgrading the ai-tools-selinux policy refreshes the running handback socket's SELinux label,
  so ownership hand-back keeps working immediately after the upgrade instead of silently failing
  until the next reboot.
- FIX: The toolchain updater could abort silently, leaving nvm-update.service failed with an empty
  journal and Node and the agent packages frozen at their installed versions: its logging ran as a
  bare pipeline that killed the run it was reporting, before the line explaining why was written.
  Logging can no longer fail the run, and the message reaches the unit's journal first.
- FIX: Reports read as intended: sudo ai-tools-admin selinux list-groups prints a clean sectioned
  report of the optional policy groups and their load state; a short list of flagged paths is
  printed once, whole, rather than sampled, counted and offered for re-listing (four paths took
  seven lines and a question); and several --status and --providers hints now name commands that
  work as printed.
- DOCS: The README gives explicit install and upgrade commands, a working first-launch walkthrough,
  and a pre-1.0 stability notice, and the project-lifecycle documentation spells out what a claim
  and an unclaim each do to a project's permissions.
- Upgrading from 0.10.x requires only dnf. If you had sealed directories (0700) inside a
  project claimed by an earlier release, re-claim it once -- ai-tools --project-claim <project> --
  to return them to your own group.

* Thu Aug 13 2026 dagnode <tools@dagnode.com> - 0.10.1-1
- FIX: The package now enables the ownership-handback socket (ai-tools-handback.socket) on install,
  via a shipped systemd preset. Without it a package install left the socket at the distribution
  default (disabled): every ownership hand-back then failed silently, so files the agent wrote
  stayed owned by the sandbox account and git reported "dubious ownership" on the project. The
  preset applies on initial install only, so a later systemctl disable survives upgrades -- and, by
  the same rule, upgrading a host that never had the socket enabled does not turn it on. If a host
  is already affected, run once: sudo systemctl enable --now ai-tools-handback.socket, then
  ai-tools --reclaim <project>.
- FIX: A down handback socket is now reported instead of failing silently. The launch warns (naming
  the fix) and proceeds -- the socket restores ownership but is not a confinement boundary -- while
  the session sweeps and ai-tools --reclaim count only confirmed hand-backs and, when the socket is
  down, report the stranded work rather than a reassuring count of calls that left the tree as it
  was.
- DOCS: The claim, unclaim, and reclaim entries in ai-tools --help and the man page now spell out
  what each does and how they differ: claim grants the agent access to a project, unclaim releases
  it (revoking that access and returning the tree to your group), and reclaim takes ownership back
  while the project stays claimed.

* Mon Aug 10 2026 dagnode <tools@dagnode.com> - 0.10.0-1
- CHANGE: The root helper programs moved from /usr/local/sbin/ai-tools to
  /usr/local/libexec/ai-tools, so one install layout works on both EL and Fedora (Fedora merges
  /usr/local/sbin into /usr/local/bin, which collided the helper directory with the ai-tools CLI;
  /usr/local/libexec is untouched by that merge). The sudoers grant is re-pointed automatically on
  upgrade with no manual step and the old directory is removed; your operator configuration is
  untouched. If an upgrade prints a notice, run sudo ai-tools --relabel.
- NEW: The RPMs now install on Fedora (42+). The EL9/EL10 packages previously refused the
  transaction there because of the bin/sbin merge the layout change above resolves; a native Fedora
  build also compiles the SELinux policy against Fedora's own reference policy. EL9/EL10 remain the
  gated, released targets; Fedora is smoke-tested per commit.
- LICENSE: The project license identifier is now AGPL-3.0-only. Releases through 0.9.x were
  published as AGPL-3.0-or-later, and everyone who received them keeps the "or later" option on
  those versions; this narrowing applies from 0.10.0 forward. No change to what the license permits
  you to do with the code.
- NEW: The SELinux confinement policy now ships as its own subpackage, ai-tools-selinux, licensed
  GPL-2.0-or-later. A compiled policy module embeds macro expansions from the GPL SELinux reference
  policy, so it is conveyed under the GPL as its own package rather than inside the AGPL base. A
  default install still pulls it (base recommends it); installing without it leaves the sandbox in
  the documented DAC-only mode.
- NEW: Set a custom system prompt for sandboxed sessions by placing it at
  /etc/ai-tools/prompts/claude-system-prompt.md (root-owned). When the file is configured the
  launch fails closed rather than silently dropping it.
- NEW: Route sandboxed sessions at a custom, Anthropic-compatible API endpoint via
  /etc/ai-tools/endpoints/custom-claude-endpoint.conf (root-owned: a base URL plus the name of the
  auth-token variable). It fails closed when configured but unusable, so a session never falls back
  to the default endpoint unnoticed.
- NEW: Add CLAUDE_CODE_MAX_OUTPUT_TOKENS to the default session configuration.
- FIX: The SELinux module now reaches the running kernel policy on install and leaves it on erase.
  Both scriptlets passed semodule --noreload, which commits to the module store without loading, so
  a fresh install could leave the agent entrypoint unlabelled (the launch preflight then refuses
  with mislabel until a reload) and dnf remove could leave the ai_tools domain live after the files
  were gone.
- FIX: The source tarball and SRPM no longer pick up policy modules built locally from source; a
  filesystem wildcard was sweeping an experimental group compiled on the build host into the
  published source artifact.
- FIX: The source package now carries the SELinux policy sources alongside the compiled modules, so
  a GPL binary is conveyed with its corresponding source (GPLv2 s.3) on every channel, including the
  offline release archive.
- Upgrading from 0.9.x requires only dnf: the helper-path migration and the sudoers
  re-point are automatic. If a host prints a relabel notice, run sudo ai-tools --relabel.

* Wed Aug 05 2026 dagnode <tools@dagnode.com> - 0.9.1-1
- FIX: Strip the stray group-execute bit Claude Code's file writes leave on data files. The
  ownership handback and unclaim now clamp the group class off the owner-execute bit, so a data
  file hands back group rw (not rwx) while a real script keeps group r-x -- and the spurious bit no
  longer becomes a real group-execute when a project tree is archived (tar/zip) and extracted
  without ACLs.
- FIX: Refuse an operator command (--project-*/--sandbox-*/--lockdown/--reclaim/--relabel) up
  front when the invoking user is not in OPERATORS in operator.conf, pointing at sudo
  ai-tools-admin operator add <user>, instead of running through registry writes and confirm
  prompts only to fail in a root helper and roll back. --help/--version/--list/--providers stay
  open to any user.

* Sun Aug 02 2026 dagnode <tools@dagnode.com> - 0.9.0-1
- NEW: Save tokens by default -- command filters narrow what a tool prints, over the root-owned
  rule sets in filters.d and operator.conf AI_TOOLS_FILTERS (an empty value disables).
  Access-neutral: the permission rules are re-evaluated on the rewritten command.
- NEW: Apply the command filters on both Bash hook events
- NEW: Quiet the dotnet SDK through its own command-filter rule set
- NEW: Keep host-tuned permission rules across an upgrade -- settings.json ships
  %config(noreplace), so rpm keeps the file you edited and parks this version's copy as
  settings.json.rpmnew (earlier releases overwrote it and kept no copy)
- NEW: Reconcile the .rpmnew copies an upgrade leaves with sudo ai-tools-admin postupgrade. It
  merges shipped hook declarations into settings.json after listing exactly what it will add and
  confirming, writing a dated .bak first. operator.conf and the sudoers grant are reported, never
  written -- a file of commented option blocks has no merge worth learning to predict. The install
  output points here whenever a .rpmnew is waiting
- NEW: Merge shipped hook declarations into a kept settings.json, so a new version's hook arrives
  with the declaration that invokes it (inline on a from-source install, through postupgrade on RPM)
- NEW: Report the options a kept KEY=value config has not seen (inline on a from-source install,
  through postupgrade against operator.conf.rpmnew on RPM)
- NEW: Add the shared config backup and baseline-copy layer to the from-source installer --
  dated .bak and .shipped sidecars, never overwritten
- NEW: Read allowed-projects with the shared config grammar (conf.lib.sh): end-of-line comments
  and quoted paths, one parser for the wrapper, the CLI, and the handback helper
- NEW: Add ai-tools-operator.conf(5)
- NEW: Optional SELinux policy group apphost lets the sandbox build and run .NET executable and
  host projects -- console apps, ASP.NET Core and worker services, xunit.v3 tests, single-file
  publishes. A class library, or in-process MSTest (Microsoft.Testing.Platform), does not need it.
  It complements tmpmap (restore and build); enable both for a full build-and-run workflow. Off by
  default:  sudo selinux/install-selinux.sh enable-group apphost
- NEW: Optional SELinux policy group netcore covers the rest of a .NET workflow under enforcing --
  dotnet test (its diagnostic socket and, for an out-of-process xUnit/VSTest host, the loopback TCP
  connection to it), multi-node MSBuild (lets you drop the -m:1 workaround), and running a binary
  you built from the project tree. Off by default:  sudo selinux/install-selinux.sh enable-group
  netcore
- FIX: Parse the labelling report so the unconfined-entrypoint guard can fire -- an entrypoint
  that failed to take ai_tools_exec_t ran sessions UNCONFINED while the install reported success.
  Check an enforcing host after upgrading:  ps -eo label,cmd | grep '[c]laude'  (expect
  ai_tools_t)
- FIX: Require jq, which every Claude Code hook depends on -- without it the ownership handback
  and the .git reclaim silently stopped
- FIX: Drive the sandbox user manager over the machine transport -- the toolchain auto-update
  timer never started, failing with "Connection refused"
- FIX: Repair project labels on re-install instead of reconverting (relabel.lib.sh), so a
  re-install no longer rewrites every file of every registered project
- FIX: Group the install output by the work it reports
- FIX: Stop the "failed to set default file creation context" SELinux warnings that cluttered
  command output under enforcing -- most visibly through dotnet build and NuGet restore
- FIX: A second build of the same solution no longer fails on the previous project's locked
  output (dotnet/msbuild#6461)
- FIX: Re-apply SELinux labels once per install, and repair them even when the SELinux step is
  declined on a host that already has the module loaded (e.g. after a Node upgrade)
- FIX: Clearer optional-group install prompt -- each group is tagged stable or experimental, the
  explanation precedes the skip question, an already-loaded group is reported (and can be
  recompiled from source rather than offered for re-enable), and the summary lists every loaded
  group
- Upgrading from 0.8.1 requires only dnf. Command filtering arrives ON for a host whose
  operator.conf predates AI_TOOLS_FILTERS; set AI_TOOLS_FILTERS="" to opt out.
- For .NET workloads on an enforcing host, enable the optional groups they need: tmpmap
  (restore/build), apphost (build an executable or host project), and netcore (test and run); all
  stay off by default.

* Wed Jul 29 2026 dagnode <tools@dagnode.com> - 0.8.1-1
- Fixed the SELinux-enforcing limitation carried in 0.8.0: the sandbox domain held no map
  permission on its own /tmp files, so dotnet restore/build -- and git or SQLite run in a /tmp
  working tree -- failed with EACCES on the mmap. A new optional SELinux policy group, tmpmap,
  grants exactly that one permission (ai_tools_tmp_t:file map); it is mmap-at-all and NOT
  executable mapping (/tmp stays noexec), so it cannot run code from /tmp. With it enabled the SDK
  restores and builds normally. On an enforcing host: sudo ai-tools-admin selinux enable-group
  tmpmap.
- The STABLE optional SELinux policy groups now ship prebuilt (currently tmpmap) and are managed
  on any installed host with a new ai-tools-admin selinux subcommand -- list-groups, enable-group
  <name>, disable-group <name> -- which loads the shipped .pp via semodule, needing no source
  checkout or selinux-policy-devel. The group set is single-sourced, so this helper and the
  source-tree install-selinux.sh never disagree on which groups exist.
- The experimental groups (systemd, pkgmgmt, netadmin, podman) are unaudited drafts and are NOT
  shipped prebuilt; they must be compiled and verified from a source checkout first
  (install-selinux.sh enable-group + the avc bring-up loop). ai-tools-admin enable-group of an
  experimental group refuses and points at that workflow rather than loading an unaudited module.
- ai-tools --providers now reports the SELinux confinement layer where SELinux is active -- the
  core module and any loaded optional group -- and, when the dotnet integration is enabled under
  enforcing but tmpmap is not loaded, names the enable command instead of letting the build fail
  with an opaque EACCES.
- Upgrading from 0.8.0 requires only dnf. A DAC-only host is unchanged; on an enforcing
  host, dotnet builds now require enabling the tmpmap group once, as above.

* Tue Jul 28 2026 dagnode <tools@dagnode.com> - 0.8.0-1
- The stack is multi-agent: no file in ai-tools-base names an agent. Which agents exist, what
  each provisions, where it keeps its config directory, which binary the SELinux domain
  transition keys on, which side converges file ownership, and where it reads skills and
  subagents all come from per-package manifests under /usr/local/lib/ai-tools/agents.d. A second
  agent package ships a wrapper, a manifest, and a session-env fragment -- no sudoers rule, no
  policy change, no edit to the base.
- Confinement is one agent-agnostic shim, /opt/ai-tools/bin/ai-tools-run. It accepts an
  executable only at a semver version directory in the sandbox toolchain whose launcher an
  enabled manifest claims, then wraps the session in the same confined transient unit as before.
- operator.conf AI_TOOLS_AGENTS and AI_TOOLS_INTEGRATIONS choose what a host runs: a key present
  is an exact allowlist, absent means every installed provider its own package marked
  default_enable=yes. Every enabled provider contributes session environment and PATH through a
  root-owned session-env.d/<name>.env.sh fragment, integrations first and the agent last.
- The gating is fail-closed and tamper-refusing throughout: each input is honored only while it
  is root-owned and writable by neither group nor other, and every failure resolves to LESS
  access -- the default-enabled baseline, never "enable all" -- and is reported.
- Skills and subagent definitions live in one place each, /opt/ai-tools/skills and
  /opt/ai-tools/subagents, and every agent's directories hold a symlink per asset. An asset is
  authored and updated once however many agents read it, while an agent-specific one is a real
  file the linker never displaces. Adding one: /usr/share/ai-tools/skills/README.md.
- Each integration keeps its sandbox-side state under /opt/ai-tools/integrations/<name>, covered
  by a single base-owned SELinux rule, so an integration package does not carry file-context
  rules of its own and does not add a directory to the sandbox home.
- ai-tools-integration-dotnet integrates a host-managed .NET toolchain (no runtime packaged, no
  dotnet RPM dependency, inert without one): DOTNET_ROOT, a sandbox-writable NuGet cache, and the
  admin-provisioned shared tools on PATH. Provision with sudo ai-tools-dotnet setup /
  install-tools. Pulled as a dnf weak dependency, so it installs by default and removes cleanly.
  Known limitation on an SELinux-enforcing host: the SDK cannot restore or build, because NuGet
  mmaps a shared-memory file under /tmp and the sandbox domain does not hold map permission on
  its own tmp files. Running a prebuilt assembly works, as does a DAC-only host; the policy grant is
  planned for 0.8.1.
- New command: ai-tools --providers reports the installed agents and integrations, which of them
  a session gets, and why -- including any input refused as untrusted.
- Upgrading from 0.7.0 requires only dnf, but five things moved. dnf handles the first;
  the rest are stale copies worth deleting once:
    /etc/sudoers.d/ai-tools-claude   is now /etc/sudoers.d/ai-tools (removed on upgrade)
    ai-tools-claude-symlink          is now ai-tools-launcher-symlink
    ai-tools-relabel-entrypoint      is now ai-tools-relabel-agent
    /opt/ai-tools/.nuget, .dotnet    dotnet state now lives under integrations/dotnet
    .claude/{skills,agents}          shipped copies now live in the shared roots; an unchanged
                                     per-agent copy is converted to a symlink on the next
                                     install or bootstrap, one you edited is kept and reported
  A hand-written agent manifest must spell the npm key npm_package, not npm_pkg.

* Sun Jul 26 2026 dagnode <tools@dagnode.com> - 0.7.0-1
- Reorganized the package tree under two umbrellas: the Claude Code provider is now
  ai-tools-agents-claude-code-restricted (under the ai-tools-agents umbrella) and the
  nvm-managed Node toolchain is now ai-tools-integration-nodejs (under ai-tools-integration).
  The ai-tools metapackage weakly Recommends both umbrellas, so an install can drop either.
  No functional change to the sandbox, confinement, CLI, or bootstrap.
- The renamed packages carry Provides/Obsoletes for their old names, so dnf performs the rename
  as an ordinary upgrade and no package has to be removed by hand.

* Sun Jul 19 2026 dagnode <tools@dagnode.com> - 0.6.4-1
- Secret lockdown now precedes every access-widening step: a re-claim that only adds the
  group ACL, .git normalization, or the SELinux label scans first, and --sandbox-create
  clones privately (umask 077), locks tip-commit secrets, and only then opens and
  registers the clone -- declining leaves it private and unregistered, resumable by
  re-running on the clone path.
- Reworked the --project-claim / --sandbox-create dialogs into self-contained blocks:
  each decision shows its own headline, details, and result, warnings frame at 50
  columns vs 80 for section headlines, and the sudo-password notices are gone.
- Fixed the normalize-.git prompt re-asking on every re-claim of an already-normalized
  tree, and the drift listing's empty mode column (both an IFS parsing bug).
- Fixed first claims flagging the entire tree as "interior permission drift"; the
  report now appears only on re-claims, where it is actionable.
- Added an ai-tools(1) man page (man ai-tools), kept in sync with ai-tools --help by
  the test suite.
- New operator guide docs/project-lifecycle.md (claim vs sandbox decision, what each
  prompt grants, recovery paths); README slimmed to a front page that links out.

* Sat Jul 18 2026 dagnode <tools@dagnode.com> - 0.6.3-1
- Release RPMs are reliably GPG-signed: the signing step runs directly, past the build
  image's init entrypoint, and asserts a signed-package line, so every published package
  carries a verified signature. Install with gpgcheck after importing RPM-GPG-KEY-dag-node.
- Hardened the release pipeline: the GPG signing secret stays out of the build
  container's environment -- passed over stdin, forwarded through sudo to podman -- and
  the signing scratch tree is wiped on exit. No change to the installed packages.

* Fri Jul 17 2026 dagnode <tools@dagnode.com> - 0.6.2-1
- Fixed: release RPMs are correctly GPG-signed on EL10. The 0.6.0 and 0.6.1 el10
  packages shipped unsigned -- rpm's sign command ran gpg with a stray argument and
  produced an unsigned package. Reinstall with gpgcheck after importing RPM-GPG-KEY-dag-node.
- Signing is now mandatory: the release proves the whole key/passphrase/sign/verify
  chain on a throwaway package before building or publishing, so a broken signing
  toolchain fails the release instead of shipping unsigned packages.

* Fri Jul 17 2026 dagnode <tools@dagnode.com> - 0.6.1-1
- Maintenance re-release of 0.6.0 to complete the signed rpm.dagnode.com
  publish; no changes to the installed packages.

* Fri Jul 17 2026 dagnode <tools@dagnode.com> - 0.6.0-1
- Release RPMs are now GPG-signed and published to the signed DNF repo at
  rpm.dagnode.com; install with gpgcheck/repo_gpgcheck instead of --nogpgcheck
  (import the key: rpm --import https://rpm.dagnode.com/RPM-GPG-KEY-dag-node).
- Ship curated agents and skills into the sandboxed agent's global config, seeded
  and kept current on install and upgrade.
- Ship a reference host-wide managed-settings.json for the sandboxed agent.
- Provisioning no longer triggers an immediate catch-up toolchain update, so the
  first launch after install/bootstrap is not raced into a mislabel refusal.
- The launch banner surfaces the session unit name with a journalctl hint.
- Harden CI: GitHub Actions are pinned to commit SHAs.

* Wed Jul 15 2026 dagnode <tools@dagnode.com> - 0.5.0-1
- Ship a reference-architect agent and the documentation and engineering-principles
  skills into the sandbox account, provisioned into every project the agent works in.
  They are ai-tools- namespaced and versioned; installing or updating never overwrites
  an agent or skill you authored yourself.
- Surface the per-session systemd unit and a journalctl hint when a session launches.
- Add a reference host-wide managed-settings.json.
- Fixed: the Claude launcher symlink repoint is idempotent, so a no-op update no longer
  churns the SELinux relabel.
- Fixed: skipping the SELinux step during install keeps an already-installed module
  instead of removing it.

* Mon Jul 13 2026 dagnode <tools@dagnode.com> - 0.4.0-1
- Sessions now default to confirm-before-acting: the shipped settings.json sets
  "disableAutoMode": "disable", which removes "auto" from the Shift+Tab cycle and rejects
  --permission-mode auto. Auto mode (autonomous agentic actions, on by default since Claude
  Code 2.1.207) is therefore off for sandbox sessions. Operators who relied on it re-enable
  it per project via that project's .claude/settings.json.
  Note the option name is a double-negative trap: the key is disableAutoMode and its
  activating value is also "disable", so the guard is engaged by "disable"-ing a
  "disable"-named key. The two negatives do not cancel — they compound to auto mode being
  off — and the name gives the reader no cue to that; a positive spelling (autoMode: "off")
  would read plainly. We set the vendor key as-is because it is the only knob Claude Code
  exposes for this.
- Privacy default: settings.json sets CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1, opting
  sessions out of telemetry, error reporting, the /feedback upload, and the quality survey
  in one variable. Essential Anthropic API traffic is unaffected. New reference:
  docs/claude-options.md catalogs the Claude Code options an operator may layer per project.

* Thu Jun 25 2026 dagnode <tools@dagnode.com> - 0.1.0-1
- Initial RPM packaging: ai-tools-base / ai-tools-nodejs / claude-code-restricted
  subpackages from one source, sysusers account + ai-ops group creation, SELinux core
  module load, handback socket, and the bootstrap/admin commands.
