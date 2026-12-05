#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# selinux/install-selinux.sh -- load and label the ai_tools SELinux confinement. Separate from the main install.sh
# on purpose: this is an extra MAC layer, brought up independently and refined via the audit2allow loop in README.md.
#
# Every module this script loads is COMPILED from the .te/.fc/.if under policy/ on this host: git does not track any
# compiled module (the RPM compiles its own at build time, per distribution). A .pp an earlier build left in policy/,
# or a copy of the checkout brought from another host, is loaded only when its module version is one this host's
# libsepol reads (ensure_pp/build_pp); one built elsewhere is recompiled, or refused with the toolchain named. The core
# loads ENFORCING; to go permissive instead (to observe before blocking), uncomment `permissive ai_tools_t;`
# in ai_tools.te and rebuild; the installer detects the mode from the source and reports it.
#
# Usage:
#   sudo ./install-selinux.sh install              compile + load core, stage the shipped set, prompt for groups
#   sudo ./install-selinux.sh build                compile + stage the shipped set (what install.sh runs)
#   sudo ./install-selinux.sh rebuild              recompile core from source (.te/.fc) + reload + relabel
#   sudo ./install-selinux.sh relabel              re-apply labels (after Node upgrade)
#   sudo ./install-selinux.sh remove               drop every local rule naming an ai_tools type, unload all
#                                                  ai_tools* modules, revert labels; refuses before its first
#                                                  policy-store write while a process of the sandbox account is live,
#                                                  and exits 1 while a module stays loaded
#   sudo ./install-selinux.sh enable-group <name>  compile + load one optional policy group
#   sudo ./install-selinux.sh disable-group <name> unload one policy group
#   sudo ./install-selinux.sh list-groups          show group availability and state
#
# selinux-policy-devel is required by every action that compiles -- install, build, rebuild,
# enable-group -- and by nothing else here:
#   sudo dnf install selinux-policy-devel
#
# The "shipped set" is the core, each STABLE group, and each integration's layout module, derived by shipped-modules.sh
# from the group registry and the integration manifests -- the same list the RPM build compiles. `build` and `install`
# stage it compiled under /usr/share/selinux/packages/ai-tools, where the installed ai-tools-admin loads a group
# from with no checkout and no toolchain, as it does on an RPM host.
#
# The optional policy groups are all DISABLED by default (the core alone covers repo-only work) and are declared once,
# in selinux-groups.lib.sh -- name, description, why it is off, and the stability that decides whether it is
# on the shipped set. This script reads that registry, as ai-tools-admin does, so the two cannot disagree
# on which groups exist.

set -euo pipefail
IFS=$'\n\t'

readonly ACTION="${1:-install}"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly DIR
# Policy source, the script naming the shipped set, and the modules compiled from the source live under policy/;
# the build (`make -C`) and every .te/.fc/.pp reference resolve there. install-selinux.sh, README.md, and ../src stay
# at DIR.
readonly POLICY_DIR="${DIR}/policy"
readonly MODULE="ai_tools"

# refuse_early <code> <line>... -- the refusals that answer before the styled emitters are defined: a library that will
# not load, and the root guard. Renders what plain mode renders -- the code on its own leading line, then each caller
# line whole -- and exits 1. The matcher is the library's own anchored form (tests/unit/msg.sh holds every inline copy
# to it).
refuse_early() {
    local code=""
    if [[ "${1-}" =~ ^MSG-[A-Z][0-9][A-Z][0-9]$ ]]; then code="$1"; shift; printf '%s\n' "${code}" >&2; fi
    printf '%s\n' "$@" >&2
    exit 1
}
# refuse_unsourced <lib> -- one situation for every library this script requires, whichever of the two locations it was
# looked for in.
refuse_unsourced() { refuse_early MSG-H5V4 "selinux: cannot source required library ${1}"; }

# Shared message formatter (source tree first, installed copy second): frames the interactive confirmations in the '#'
# box and carries the yes/no prompts (ai_tools_msg__confirm). REQUIRED -- the prompts gate decisions, so a missing lib
# fails the run instead of degrading; one of the two locations exists on any host this script runs on (the repo checkout
# or an installed system).
MSG_LIB="${DIR}/../src/usr/local/lib/ai-tools/msg.lib.sh"
[[ -r "${MSG_LIB}" ]] || MSG_LIB="/usr/local/lib/ai-tools/msg.lib.sh"
# shellcheck source=/dev/null
source "${MSG_LIB}" || refuse_unsourced "${MSG_LIB}"
# One fixed 80-column frame for the whole install flow's boxes, so consecutive prompts align.
export AI_TOOLS_MSG_FULLWIDTH=1

# Optional policy-group registry (names/descriptions/reasons + predicates), single-sourced so this authoring tool
# and the installed ai-tools-admin never disagree on the group set. REQUIRED -- the enable/disable/list actions
# and the install prompt all read it; a missing lib fails the run. Same source-tree-first, installed-second resolution
# as MSG_LIB. The project registry's grammar and resolver (conf.lib.sh), so the project loop reads the file
# and the lines every other reader does. REQUIRED, as the loop labels what it reads; the same resolution as MSG_LIB.
CONF_LIB="${DIR}/../src/usr/local/lib/ai-tools/conf.lib.sh"
[[ -r "${CONF_LIB}" ]] || CONF_LIB="/usr/local/lib/ai-tools/conf.lib.sh"
# shellcheck source=/dev/null
source "${CONF_LIB}" || refuse_unsourced "${CONF_LIB}"

GROUPS_LIB="${DIR}/../src/usr/local/lib/ai-tools/selinux-groups.lib.sh"
[[ -r "${GROUPS_LIB}" ]] || GROUPS_LIB="/usr/local/lib/ai-tools/selinux-groups.lib.sh"
# shellcheck source=/dev/null
source "${GROUPS_LIB}" || refuse_unsourced "${GROUPS_LIB}"
readonly NVM_DIR="/opt/ai-tools/.nvm"
HOME_STATE=(.npm .cache .local .config .gitconfig)
# The control plane's shared asset directories, which ai_tools.fc types ai_tools_home_t. Root owns each one,
# and the sandbox group writes inside integrations/, so each takes the walk.
SHARED_TREES=(skills subagents orientation integrations)

# A deliberate twin of install.sh's non-root refusal (messaging.rule.md): the code is defined there and printed here,
# so an operator meets one token whichever installer refused.
[[ "${EUID}" -eq 0 ]] || { printf 'MSG-K4W7\n%s\n' "selinux: run with sudo" >&2; exit 1; }
PROJECTS_USER="${SUDO_USER:?selinux: invoke via sudo, not as root directly}"
PROJECTS_HOME="$(getent passwd "${PROJECTS_USER}" | cut -d: -f6)"
# The registry ai_tools_conf__resolve_registry picks: `~/.config/ai-tools/allowed-projects` until `system post-upgrade`
# migrates it, `~/.config/ai-tools/project-registry` after.
IFS=$'\t' read -r _ ALLOWLIST < <(ai_tools_conf__resolve_registry "${PROJECTS_HOME}/.config/ai-tools")
readonly ALLOWLIST
# Sandbox clones live here and are labelled ai_tools_project_t by the STATIC rule in ai_tools.fc, so the per-project
# semanage loop skips them (a duplicate local rule would be redundant). A plain restorecon of this tree applies
# the static label.
readonly SANDBOX_PROJECTS="/var/opt/ai-tools/sandbox-projects"
# The user-owned ai-tools config dir (the project registry, secret-patterns). Labelled ai_tools_conf_t so the root
# helpers -- which run IN ai_tools_handback_t, inherited from the handback daemon -- can read the registry; without it
# their getattr is denied (config_home_t:file is dontaudit'd) and ownership handback silently no-ops. The narrow type is
# what keeps that grant off the rest of ~/.config. The confined session is granted the same type, which the 700/600
# modes then gate -- see the ai_tools_conf_t block in ai_tools.te. Applied via semanage (dynamic home path), not
# ai_tools.fc (fixed paths).
#
# The label belongs to an ACCOUNT, so the sweep covers every operator this host has (_operator_conf_dirs). It repairs
# an account enrolled while the policy was absent: `ai-tools-admin operators add` registers the rule for each account it
# enrols, and there is no type to assign until the module is loaded.
readonly CONF_TAIL=".config/ai-tools"
# Root-helper operation logs. Labelled ai_tools_log_t (static rule in ai_tools.fc) so the helpers that run
# IN ai_tools_handback_t (chown, setgid, launcher-symlink) may append under enforcing. A plain restorecon applies
# the label; created by install.sh.
readonly LOG_DIR="/var/log/ai-tools"
# The handback socket runtime dir. /run is tmpfs, so systemd recreates this via
# RuntimeDirectory=ai-tools at every ai-tools-handback.socket activation, labelling it
# from PID1's CACHED file_contexts DB. A policy update that adds/changes the /run/ai-tools fcontext (ai_tools_run_t)
# leaves that cache stale, so the dir -- and the handback.sock inside it -- are recreated var_run_t, which ai_tools_t
# may not write (ai_tools.te grants only ai_tools_run_t:sock_file write), breaking every hook handback.
# _relabel_runtime() repairs this; a fresh boot reads the current fcontext correctly.
readonly RUN_DIR="/run/ai-tools"

# Styled output mirroring install.sh so the two installers read the same. Colours only on a TTY. stdout carries status;
# warnings and the group prompt go to stderr (warn/logx/sayx) so they never contaminate stdout.
if [[ -t 1 ]]; then
    readonly C_BOLD=$'\033[1m' C_DIM=$'\033[2m' C_GRN=$'\033[32m' C_YEL=$'\033[33m' C_RED=$'\033[31m' C_RST=$'\033[0m'
else
    readonly C_BOLD='' C_DIM='' C_GRN='' C_YEL='' C_RED='' C_RST=''
fi

say()     { printf '%s\n' "$*"; }
section() { printf '\n%s── %s ──%s\n' "${C_BOLD}" "$*" "${C_RST}"; }
ok()      { printf '  %s✓%s %s\n' "${C_GRN}" "${C_RST}" "$*"; }
log()     { printf '  %s+%s %s\n' "${C_DIM}" "${C_RST}" "$*"; }
# A leading message code (msg.lib.sh states the form) is printed on its own line ahead of the message, the shape
# tests/lib/harness.sh's assert_msg reads. Matched inline, since these helpers report before the library is loaded.
warn() {
    local code=""
    if [[ "${1-}" =~ ^MSG-[A-Z][0-9][A-Z][0-9]$ ]]; then code="$1"; shift; printf '%s\n' "${code}" >&2; fi
    printf '  %s!%s %s\n' "${C_YEL}" "${C_RST}" "$*" >&2
}
die() {
    local code=""
    if [[ "${1-}" =~ ^MSG-[A-Z][0-9][A-Z][0-9]$ ]]; then code="$1"; shift; printf '%s\n' "${code}" >&2; fi
    printf '%sselinux: error:%s %s\n' "${C_RED}" "${C_RST}" "$*" >&2; exit 1
}
# indented: shift a subordinate command's own output one level in, so it reads as a block beneath the `log` line
# that announced it rather than breaking the transcript's left margin. Used on a pipeline, which `pipefail` (set
# at the top of this file) leaves carrying the command's exit status; the caller merges both streams into it,
# so a failure message is indented with the rest and still reaches the install transcript.
indented() { sed 's/^/    /'; }
# logx/sayx: stderr variants -- safe inside subshells, and used for the group prompt, which must not contaminate stdout.
logx()    { printf '  %s+%s %s\n' "${C_DIM}" "${C_RST}" "$*" >&2; }

# _list <item...>: render a set as [a, b] -- a name list reads as one value that way, where space-separated names blur
# into the prose around them and hide how many there are. Joined by hand rather than through IFS: "$*" uses only
# the FIRST character of IFS, so a ", " separator silently loses its space.
_list() {
    local joined="" item
    for item in "$@"; do joined+="${joined:+, }${item}"; done
    printf '[%s]' "${joined}"
}

# _group_cmd <enable|disable> [name]: the command an operator on THIS host should run to manage a policy group. atr
# admin is the shipped entry point and is on PATH once the package is installed, so prefer it; a source checkout with no
# install yet falls back to this script's own path. The two front doors spell the action differently -- the shipped one
# follows the command grammar (.claude/rules/cli-grammar.rule.md) while this developer-only script keeps its hyphenated
# verb -- so each branch renders its own spelling from the same action.
_group_cmd() {
    local verb="$1" name="${2:-<name>}"
    if command -v atr >/dev/null 2>&1; then
        printf 'atr admin selinux groups %s %s' "${verb}" "${name}"
    else
        printf 'sudo %s %s-group %s' "$0" "${verb}" "${name}"
    fi
}
sayx()    { printf '%s\n' "$*" >&2; }

[[ "$(getenforce 2>/dev/null)" != "Disabled" ]] \
    || { log "SELinux is disabled -- nothing to do"; exit 0; }

# The optional policy-group registry (AI_TOOLS_SELINUX_GROUPS__REGISTRY) and its accessors
# (ai_tools_selinux_groups__{get_name,get_description,get_reason,is_valid,is_loaded}) come from the shared
# selinux-groups.lib.sh this script sources -- the single source shared with ai-tools-admin.

########################################
# Build helpers
########################################

# devel_present: 0 when the refpolicy devel toolchain (make + /usr/share/selinux/devel/Makefile
# from selinux-policy-devel) is installed. The same pair install.sh checks before its build step.
devel_present() {
    command -v make >/dev/null && [[ -f /usr/share/selinux/devel/Makefile ]]
}

# require_devel <pp>: exit with install guidance unless the devel toolchain is present. Reached by every action
# that compiles: a checkout carries no compiled module, so the first install builds each one, and a rebuild
# after editing a .te/.fc builds it again.
require_devel() {
    devel_present && return 0
    warn MSG-Y7Q5 "building ${1:-this policy module} needs the selinux-policy-devel toolchain,"
    warn "  which is not installed. A checkout compiles every module it loads (the RPM"
    warn "  ships them compiled), so install it and re-run:"
    warn "      sudo dnf install selinux-policy-devel"
    warn "  See ${DIR}/README.md for the policy build/bring-up workflow"
    exit 1
}

# ensure_pp <module.pp>: guarantee ${POLICY_DIR}/<module.pp> exists, is one this host can load and, where it can be
# checked, matches its source. With the devel toolchain present it runs build_pp, which recompiles a module built
# for another host's module version range and otherwise lets make rebuild the module when a .te/.if/.fc is newer than it
# -- so an edited source takes effect on the next load without a prompt, and a fresh clone (no .pp, new mtimes) builds.
# Without the toolchain an earlier build is reused as found, once its module version reads within this host's range: one
# outside it is refused with the toolchain named, since semodule refuses it at load and the message there does not name
# the cause; a version that cannot be read (no checkmodule to print the range) is reused unverified, which is the state
# semodule then reports. A missing module fails through require_devel with the package named.
ensure_pp() {
    local pp="$1" reading="" verdict=0
    if devel_present; then
        build_pp "${pp}"
    elif [[ -f "${POLICY_DIR}/${pp}" ]]; then
        reading="$(ai_tools_selinux_groups__is_compiled_module_loadable "${POLICY_DIR}/${pp}")" || verdict=$?
        (( verdict != 1 )) || die MSG-J7J5 "compiled module ${pp} was built for policy module version ${reading%% *}, and this host reads ${reading#* }: semodule refuses it. Install the toolchain and recompile it here: sudo dnf install selinux-policy-devel && sudo $0 rebuild"
        log "using the compiled ${pp} from an earlier build (no toolchain to check it against its source)"
    else
        build_pp "${pp}"
    fi
}

# _shipped_modules: print the shipped set, one module name per line -- the derivation in shipped-modules.sh, read
# from this checkout's registry and manifests. A derivation that fails aborts the run: staging a guessed set would leave
# ai-tools-admin a package directory that does not match what the registry calls stable.
_shipped_modules() {
    bash "${POLICY_DIR}/shipped-modules.sh" || die MSG-E2A4 "could not derive the shipped module set (policy/shipped-modules.sh)"
}

# The interface file a site module calls (ipp_ai_tools_add_operator_domain, ai_tools.if). A compiled module carries
# the rules an interface expanded to and not the interface itself, so the file is staged on the policy devel include
# path, in the directory selinux-policy-devel reads third-party interfaces from; the RPM installs it at the same path.
readonly AI_TOOLS_INSTALL_SELINUX__INTERFACE_PATH="/usr/share/selinux/devel/include/distributed/ai_tools.if"

# stage_shipped_modules [reuse|build|force]: compile the shipped set -- every module with ensure_pp (`reuse`,
# the default), with build_pp (`build`), or with build_pp's forced compile (`force`) -- and install each compiled module
# 644 root:root under AI_TOOLS_SELINUX_GROUPS__PACKAGE_DIR, the directory the installed ai-tools-admin loads a group
# from, then the interface file at AI_TOOLS_INSTALL_SELINUX__INTERFACE_PATH. This is the from-source counterpart
# of the RPM's %install, so a checkout host and an RPM host hold the same package directory and the same interface;
# a group staged here still stays OFF until enabled.
stage_shipped_modules() {
    local how="${1:-reuse}" module
    local -a modules=()
    mapfile -t modules < <(_shipped_modules)
    (( ${#modules[@]} )) || die MSG-Q3Q6 "the shipped module set is empty -- is the group registry readable?"
    for module in "${modules[@]}"; do
        case "${how}" in
            reuse) ensure_pp "${module}.pp" ;;
            build) build_pp "${module}.pp" ;;
            force) build_pp "${module}.pp" force ;;
        esac
    done
    install -d -o root -g root -m 755 "${AI_TOOLS_SELINUX_GROUPS__PACKAGE_DIR}"
    for module in "${modules[@]}"; do
        install -o root -g root -m 644 "${POLICY_DIR}/${module}.pp" "${AI_TOOLS_SELINUX_GROUPS__PACKAGE_DIR}/${module}.pp"
    done
    ok "staged $(_list "${modules[@]}") under ${AI_TOOLS_SELINUX_GROUPS__PACKAGE_DIR}"
    install -D -o root -g root -m 644 "${POLICY_DIR}/ai_tools.if" "${AI_TOOLS_INSTALL_SELINUX__INTERFACE_PATH}"
    ok "staged the ai_tools.if interface at ${AI_TOOLS_INSTALL_SELINUX__INTERFACE_PATH}"
}

# _replace_former_group_modules: for every former module the registry records (AI_TOOLS_SELINUX_GROUPS__FORMER_MODULES)
# that is loaded, replace it with every current group whose rules it carried. The new .pp files are built FIRST
# and the swap is one semodule transaction (`-r old -i new...`), so a build or load failure leaves the old module
# in place and the workload it served running, and the message says what to do. Runs after the core module is loaded --
# a current group may require a type the old core did not declare -- and before a group is enabled or disabled, so every
# path that loads policy from this checkout migrates the
# host.
_replace_former_group_modules() {
    local entry former name queued=" "
    local -a formers=() loads
    for entry in "${AI_TOOLS_SELINUX_GROUPS__FORMER_MODULES[@]}"; do
        former="${entry#*|}"
        [[ "${queued}" == *" ${former} "* ]] && continue
        formers+=( "${former}" ); queued+="${former} "
    done
    for former in "${formers[@]}"; do
        ai_tools_selinux_groups__is_module_loaded "${former}" || continue
        section "Replacing the loaded '${former}' module with the group(s) its rules became"
        loads=()
        while IFS= read -r name; do
            [[ -n "${name}" ]] || continue
            ensure_pp "ai_tools_${name}.pp"
            loads+=( -i "${POLICY_DIR}/ai_tools_${name}.pp" )
        done < <(ai_tools_selinux_groups__list_groups_from_former_module "${former}")
        if _locked semodule -r "${former}" "${loads[@]}"; then
            ok "'${former}' unloaded; $(ai_tools_selinux_groups__list_groups_from_former_module "${former}" | tr '\n' ' ')loaded in its place"
        else
            warn MSG-R9B9 "could not replace '${former}' -- it stays loaded with its former rule set;"
            warn "    fix the cause above and re-run: sudo $0 rebuild"
        fi
    done
}

# _load_layout_modules: load the layout module of every installed integration that declares one (selinux_layout_module
# in its manifest, read through providers.lib.sh with its trust rules). A layout module types an integration's
# build-output directories and does not add any permission, so it is not a group an operator enables: it loads whenever
# the policy is (re)installed here, and `ai-tools-admin <integration> bootstrap` loads it too. Compiled from source like
# a group.
_load_layout_modules() {
    declare -F ai_tools_providers__list_integrations_declaring >/dev/null 2>&1 || return 0
    local integration module found=0
    while IFS=$'\t' read -r integration module; do
        [[ -n "${module}" ]] || continue
        found=1
        [[ "${module}" =~ ^ai_tools_[a-z][a-z0-9_]*$ ]] \
            || { warn MSG-N8Q3 "integration ${integration} declares a layout module name that is not ai_tools_<name>: ${module}"; continue; }
        [[ -f "${POLICY_DIR}/${module}.te" ]] \
            || { warn MSG-F9G3 "integration ${integration} declares layout module ${module}, which has no source under ${POLICY_DIR}"; continue; }
        ensure_pp "${module}.pp"
        log "loading layout module: ${module} (integration ${integration})"
        if _locked semodule -i "${POLICY_DIR}/${module}.pp"; then
            ok "layout module ${module} loaded"
        else
            warn MSG-D3G7 "could not load layout module ${module}; build output is typed at relabel time only"
        fi
    done < <(ai_tools_providers__list_integrations_declaring selinux_layout_module 2>/dev/null)
    # Said out loud, because the usual cause is ordering: the INSTALLED manifests are read, so a checkout
    # whose install.sh has not run yet declares none and the output would otherwise be silent on why a bin/ directory
    # still types ai_tools_project_t.
    (( found )) || log "no installed integration manifest declares a layout module (run install.sh first if one should)"
}

# _layout_modules_loaded: print the loaded layout modules the installed manifests declare, one per line, for the closing
# summary.
_layout_modules_loaded() {
    declare -F ai_tools_providers__list_integrations_declaring >/dev/null 2>&1 || return 0
    local integration module
    while IFS=$'\t' read -r integration module; do
        [[ "${module}" =~ ^ai_tools_[a-z][a-z0-9_]*$ ]] || continue
        ai_tools_selinux_groups__is_module_loaded "${module}" && printf '%s\n' "${module}"
    done < <(ai_tools_providers__list_integrations_declaring selinux_layout_module 2>/dev/null)
    return 0
}

# _groups_needed_by <group>: print the installed integrations whose manifests list <group> in selinux_groups,
# space-separated, so the prompt can say what a group is for on this host.
_groups_needed_by() {
    declare -F ai_tools_providers__list_integrations_declaring >/dev/null 2>&1 || return 0
    local integration declared name out=""
    local -a names
    while IFS=$'\t' read -r integration declared; do
        names=(); ai_tools_conf__split names "${declared}"
        for name in "${names[@]}"; do
            [[ "${name}" == "$1" ]] && { out+="${out:+ }${integration}"; break; }
        done
    done < <(ai_tools_providers__list_integrations_declaring selinux_groups 2>/dev/null)
    printf '%s' "${out}"
}

# build_pp <module.pp> [force]: compile the named policy module from its .te/.fc source via the refpolicy Makefile, then
# restore the .fc stub's ownership to the repo owner (the Makefile creates it as root). make reads mtimes alone,
# so a .pp already in policy/ is read first: one built for a module version outside this host's range -- a copy
# of the checkout from another distribution, where the .pp is newer than every source -- is compiled unconditionally
# (`make -B`, since the intermediate under tmp/ carries the same version), with a warning naming both versions;
# a version that cannot be read is left to make. `force` compiles unconditionally regardless, for the actions
# that promise a recompile from source.
build_pp() {
    local pp="$1" how="${2:-}" reading="" verdict=0
    local -a flags=()
    require_devel "${pp}"
    if [[ "${how}" == force ]]; then
        flags=( -B )
        log "make -B ${pp} (recompiled from source)"
    else
        if [[ -f "${POLICY_DIR}/${pp}" ]]; then
            reading="$(ai_tools_selinux_groups__is_compiled_module_loadable "${POLICY_DIR}/${pp}")" || verdict=$?
        fi
        if (( verdict == 1 )); then
            warn MSG-F2V5 "compiled module ${pp} was built for policy module version ${reading%% *}, and this host reads ${reading#* }: recompiling it from source"
            flags=( -B )
        else
            log "make ${pp} (rebuilt when a .te/.if/.fc is newer than the build)"
        fi
    fi
    make -C "${POLICY_DIR}" -f /usr/share/selinux/devel/Makefile "${flags[@]}" "${pp}" 2>&1 | indented
    # The refpolicy Makefile creates *.fc stubs as root. Fix ownership so the source file remains readable/commitable
    # by the repo owner.
    local base="${POLICY_DIR}/${pp%.pp}"
    if [[ -f "${base}.fc" ]] && chown "${PROJECTS_USER}:ai-tools" "${base}.fc" 2>/dev/null; then
        chmod 664 "${base}.fc" 2>/dev/null || true
    fi
}

# Group validity/loaded predicates (ai_tools_selinux_groups__is_valid / _loaded) come from selinux-groups.lib.sh, shared
# with ai-tools-admin.

# _mode_label: read ai_tools.te and return a human-readable enforcement label. If every permissive line is commented
# out -> "ENFORCING". Otherwise -> "PERMISSIVE (<dom> ...)" listing the still-permissive domains.
_mode_label() {
    local doms
    doms=$(grep -E '^[[:space:]]*permissive[[:space:]]+ai_tools_[^[:space:]]+[[:space:]]*;' \
               "${POLICY_DIR}/${MODULE}.te" 2>/dev/null \
           | awk '{gsub(/;/,""); print $2}' | paste -sd ' ')
    if [[ -n "${doms}" ]]; then
        printf 'PERMISSIVE (%s)' "${doms}"
    else
        printf 'ENFORCING'
    fi
}

# _check_permissive_alignment: after semodule -i, verify that no stale semanage-managed permissive_<domain> module is
# keeping a domain permissive despite the compiled .te expecting it to be enforcing.  Warns and offers to remove
# the stale module interactively; prints the fix command otherwise.
_check_permissive_alignment() {
    # Domains the compiled .te expects permissive (non-commented permissive lines). A no-match grep exits 1,
    # which pipefail propagates to the assignment and `set -e` would abort on -- the normal ENFORCING case has zero
    # permissive lines here, so tolerate an empty result (the `-z` checks are the intended empty-path).
    local expected_permissive
    expected_permissive=$(grep -E '^[[:space:]]*permissive[[:space:]]+ai_tools_[^[:space:]]+[[:space:]]*;' \
                          "${POLICY_DIR}/${MODULE}.te" 2>/dev/null \
                          | awk '{gsub(/;/,""); print $2}') || true

    # All ai_tools_* domains currently permissive in the running kernel.
    local active_permissive
    active_permissive=$(seinfo --permissive 2>/dev/null | grep -E '^\s+ai_tools_' | tr -d ' ') || true

    [[ -z "${active_permissive}" ]] && return 0

    local dom stale_mod misaligned=()
    while IFS= read -r dom; do
        [[ -z "${dom}" ]] && continue
        grep -qx "${dom}" <<<"${expected_permissive}" && continue   # expected
        misaligned+=("${dom}")
    done <<< "${active_permissive}"

    [[ ${#misaligned[@]} -eq 0 ]] && return 0

    warn MSG-N5V4 "ENFORCING MISMATCH -- domain(s) are permissive but .te expects enforcing:"
    for dom in "${misaligned[@]}"; do
        stale_mod="permissive_${dom}"
        if ai_tools_selinux_groups__is_module_loaded "${stale_mod}"; then
            warn "  ${dom}: stale semodule '${stale_mod}' overrides compiled policy"
            if [[ -t 0 ]]; then
                if ai_tools_msg__confirm "Remove stale semodule '${stale_mod}'?" y; then
                    _locked semodule -r "${stale_mod}"
                    ok "removed '${stale_mod}' -- ${dom} is now ENFORCING"
                else
                    warn "  leaving '${stale_mod}' -- ${dom} will remain PERMISSIVE"
                fi
            else
                warn "  fix: sudo semodule -r ${stale_mod}"
            fi
        else
            warn "  ${dom}: no permissive_${dom} module found -- check: sudo semanage permissive -l"
            warn "  fix:  sudo semanage permissive -d ${dom}"
        fi
    done
}

########################################
# Interactive group prompt
#
# Prints everything to stderr so it doesn't contaminate stdout. Populates SELECTED_GROUPS (not-loaded groups to enable)
# and RECOMPILE_GROUPS (loaded groups to rebuild + reload).
########################################
SELECTED_GROUPS=()
RECOMPILE_GROUPS=()

prompt_groups() {
    local entry name desc stability
    local -a loaded_groups=()

    # State what is already loaded BEFORE the skip gate, because the default answer skips this section without listing
    # anything: this step only ever ADDS modules, so a group enabled by an earlier install survives the skip,
    # and silence here reads as if it might not.
    for entry in "${AI_TOOLS_SELINUX_GROUPS__REGISTRY[@]}"; do
        name="$(ai_tools_selinux_groups__get_name "${entry}")"
        ai_tools_selinux_groups__is_loaded "${name}" && loaded_groups+=("${name}")
    done
    # Header and explanation FIRST, so the skip gate is a prompt that FOLLOWS what it decides about rather than
    # preceding it. The groups are a mix of stability -- some stable, some experimental -- so the caveat names
    # the experimental subset instead of the whole set.
    section "Optional policy groups (all default: disabled)" >&2
    sayx "  Core alone covers project/home/tmp files, git, coreutils, HTTPS to the"
    sayx "  Anthropic API, and the handback socket. Enable a group only when a task"
    sayx "  must reach into system context. Each is tagged stable or experimental below;"
    sayx "  an experimental group is an unaudited draft -- audit it under permissive (the"
    sayx "  avc-denials harness) before relying on it."
    # State what is already loaded before the gate: the skip path only ADDS or REBUILDS modules, so a group an earlier
    # install enabled survives a skip -- silence would read as if it might
    # not.
    if (( ${#loaded_groups[@]} )); then
        sayx ""
        logx "already loaded and kept: ${C_BOLD}$(_list "${loaded_groups[@]}")${C_RST}"
        # Two calls, not one with a line-continuation: sayx joins its args through "$*", which under this script's
        # IFS=$'\n\t' glues them with a NEWLINE -- so the command would land unindented on its own line. Keep the note
        # and its (indented) command as separate lines.
        sayx "    ${C_DIM}this step only adds or rebuilds modules; remove one with:${C_RST}"
        sayx "      ${C_DIM}$(_group_cmd disable)${C_RST}"
    fi
    sayx ""

    # The gate FOLLOWS the explanation. Default skips (core module alone); a non-interactive run takes that default
    # through the confirm's no-tty behaviour.
    ai_tools_msg__confirm "Skip the optional (non-core) policy modules?" y && return 0

    sayx ""

    # Stable groups are offered first, experimental ones after: the stable set is what an operator enables without
    # an audit, so it is what the prompt leads with, and the registry's own order (which groups an integration's
    # declaration) is kept within each half. A group an installed integration declares (selinux_groups in its manifest)
    # says so on its row, so the reason to enable it is on the line where it is answered.
    local -a ordered=() needed
    for stability in stable experimental; do
        for entry in "${AI_TOOLS_SELINUX_GROUPS__REGISTRY[@]}"; do
            [[ "$(ai_tools_selinux_groups__get_stability "${entry}")" == "${stability}" ]] && ordered+=("${entry}")
        done
    done
    for entry in "${ordered[@]}"; do
        name="$(ai_tools_selinux_groups__get_name "${entry}")"
        desc="$(ai_tools_selinux_groups__get_description "${entry}")"
        stability="$(ai_tools_selinux_groups__get_stability "${entry}")"
        needed="$(_groups_needed_by "${name}")"
        [[ -z "${needed}" ]] || desc+=" ${C_DIM}[needed by: ${needed}]${C_RST}"
        # A group loaded by an earlier install stays loaded whatever is answered here: this step only ADDS modules. Show
        # that state in the same vocabulary list-groups uses, and name the verb that actually removes one -- an unmarked
        # "Enable? [n]" beside a loaded group reads as "off, and staying off", which is the opposite of what the answer
        # does. The (stability) tag matches list-groups so the stable/experimental split is visible per row.
        if ai_tools_selinux_groups__is_loaded "${name}"; then
            printf '    %s[LOADED]%s %s %s(%s)%s -- %s\n' "${C_GRN}" "${C_RST}" "${name}" "${C_DIM}" "${stability}" "${C_RST}" "${desc}" >&2
            sayx "        already enabled; to remove it: $(_group_cmd disable "${name}")"
            # A loaded group is still offered, because from a source checkout the operator may be iterating on its
            # .te/.fc and want to rebuild + reload it in place. A yes recompiles FROM SOURCE (build_pp), never reusing
            # an earlier build -- that is the point of offering a loaded group -- and needs the selinux-policy-devel
            # toolchain.
            ai_tools_msg__confirm "    Recompile from source and reload?" n && RECOMPILE_GROUPS+=("${name}")
            continue
        fi
        printf '    %s[%s]%s %s(%s)%s %s\n' "${C_DIM}" "${name}" "${C_RST}" "${C_DIM}" "${stability}" "${C_RST}" "${desc}" >&2
        ai_tools_msg__confirm "    Enable?" n && SELECTED_GROUPS+=("${name}")
    done
    sayx ""
}

########################################
# Label helpers
########################################

# The per-project label primitive (semanage fcontext + restorecon) lives in the shared relabel.lib.sh -- the SAME body
# the ai-tools-relabel root helper runs, so `projects create`/`projects claim` and this sweep cannot drift. Prefer
# the repo copy alongside this script; fall back to the deployed lib.
#
# The installed sandbox-exec.lib.sh is sourced first where it is readable: it carries the account name the installer
# substituted, where the checkout's copy holds the token no account resolves, and its include guard makes the checkout
# copy sessions.lib.sh sources a no-op, so the live-session reading `remove` takes resolves the sandbox account. A host
# with no base install has no installed copy, its reading is `unreadable`, and `remove` refuses.
SANDBOX_EXEC_LIB="/usr/local/lib/ai-tools/sandbox-exec.lib.sh"
if [[ -r "${SANDBOX_EXEC_LIB}" ]]; then
    # shellcheck source=/dev/null
    source "${SANDBOX_EXEC_LIB}" || refuse_unsourced "${SANDBOX_EXEC_LIB}"
fi
RELABEL_LIB="${DIR}/../src/usr/local/lib/ai-tools/relabel.lib.sh"
[[ -r "${RELABEL_LIB}" ]] || RELABEL_LIB="/usr/local/lib/ai-tools/relabel.lib.sh"
# shellcheck source=/dev/null
source "${RELABEL_LIB}" || refuse_unsourced "${RELABEL_LIB}"
SESSIONS_LIB="${RELABEL_LIB%/*}/sessions.lib.sh"
# shellcheck source=/dev/null
source "${SESSIONS_LIB}" || refuse_unsourced "${SESSIONS_LIB}"
SAFE_PATHS_LIB="${RELABEL_LIB%/*}/safe-paths.lib.sh"
# shellcheck source=/dev/null
source "${SAFE_PATHS_LIB}" || refuse_unsourced "${SAFE_PATHS_LIB}"

# The trees the sandbox account can write -- the toolchain, the home state, the clones, a claimed project -- are
# restored through the descriptor-pinned walker, which labels the entry it holds open, so they are walked while
# a process of that account runs (cli.rule.md, ref-section-e6c6). The root-owned trees (the log and runtime directories,
# the helpers) and the operators' config directories keep restorecon.
#
# Each walk is over the canonical path realpath resolves: the walker reads its root back through /proc/self/fd
# and refuses a root whose path is not the one it was given, which a symlinked ancestor (/opt a link) makes of every
# fixed path here. _resolve_walk_root <path>: print that path where <path> exists; return 1 with no output where it
# does not exist, and where realpath cannot resolve it, warned under MSG-X5F9 and not walked.
_resolve_walk_root() {
    [[ -e "$1" || -L "$1" ]] || return 1
    realpath -e -- "$1" 2>/dev/null && return 0
    warn MSG-X5F9 "could not resolve $1 to a canonical path, so it was not walked"
    return 1
}

# _restore_account_tree_labels <dir> [agent-relabel]: the label direction. Walk <dir> where it exists through
# ai_tools_relabel__relabel_tree (relabel.lib.sh) and report a walk that did not label every entry: hardlinked paths
# left at their type as a note -- with `agent-relabel`, the toolchain's walk, which adds that an entrypoint among them
# takes its type from the agent relabel that follows -- a walker that could not run under MSG-G6X4, and any other
# failure as a warning carrying the walker's line. None of them stops the run.
_restore_account_tree_labels() {
    local dir rc=0
    dir="$(_resolve_walk_root "$1")" || return 0
    ai_tools_relabel__relabel_tree "${dir}" || rc=$?
    case "${rc}" in
        0) ;;
        4) _report_skipped_walk_entries "${dir}" "${2:-}" ;;
        6) _warn_walker_unavailable "${dir}" ;;
        *) _warn_walk_incomplete "${dir}" ;;
    esac
}
# _warn_walk_incomplete <dir>: the walk over <dir> could not label an entry, or the walker refused its root;
# the walker's line says which.
_warn_walk_incomplete() {
    warn MSG-D6B7 "could not restore every label under $1 -- ${AI_TOOLS_RELABEL__TREE_DIAGNOSTICS}; re-run this command once the entry it names is fixed"
}

# _revert_account_tree_labels <dir>: the removal direction, the remove action's walk over a tree whose types the
# unloaded policy no longer defines. A walk that left hardlinked paths at their type is a warning under MSG-Q6V5, since
# a path left on a type the agent reads and writes is more access, with the find that lists an inode's names from
# the tree's mount; a walker that could not run and any other failure keep their warnings. Each sets REMOVE_LEFT_PATHS,
# which the action's close reads to exit non-zero.
REMOVE_LEFT_PATHS=0
_revert_account_tree_labels() {
    local dir rc=0 mount
    dir="$(_resolve_walk_root "$1")" || return 0
    ai_tools_relabel__relabel_tree "${dir}" || rc=$?
    case "${rc}" in
        0) return 0 ;;
        4) mount="$(stat -c '%m' -- "${dir}" 2>/dev/null || true)"
           warn MSG-Q6V5 "these paths under ${dir} keep a type the policy no longer defines: ${AI_TOOLS_RELABEL__TREE_DIAGNOSTICS:-the walker printed no detail}; list an inode's names with: sudo find $(printf '%q' "${mount:-/}") -xdev -inum <inode> -ls" ;;
        6) _warn_walker_unavailable "${dir}" ;;
        *) _warn_walk_incomplete "${dir}" ;;
    esac
    REMOVE_LEFT_PATHS=1
}

# _locked <command...>: run one store-writing command under ai_tools_relabel__lock, released when it returns. semanage
# and semodule report an error to whichever process finds the policy store held, and ai-tools-relabel.path fires
# ai-tools-relabel.service into this script's run (the install that runs it rewrites /opt/ai-tools/bin), so every
# semodule load and every fcontext section here takes the lock the root helpers take. Per command rather than
# for the whole run: the install action prompts between its loads, and a lock held across a prompt makes the watcher's
# run wait out AI_TOOLS_RELABEL_LOCK_WAIT and then proceed unserialized. An untaken lock is reported once
# and the command runs anyway, the library's own fail-soft.
_locked_note_shown=0
_locked() {
    local rc=0
    ai_tools_relabel__lock
    if [[ -n "${AI_TOOLS_RELABEL__LOCK_NOTE}" && "${_locked_note_shown}" -eq 0 ]]; then
        warn MSG-V8U7 "policy-store writes are not serialized on this host -- ${AI_TOOLS_RELABEL__LOCK_NOTE}"
        _locked_note_shown=1
    fi
    "$@" || rc=$?
    ai_tools_relabel__unlock
    return "${rc}"
}

# _labels_apply / _labels_drop: the fcontext sections, one _locked call each. Apply registers and verifies every enabled
# agent's rules, the enrolled operators' config rules, and each registered project's rule; drop removes them
# in the reverse order, while the module still declares their
# types.
_labels_apply() { verify_agent_labels; _label_conf; for_each_project _label_project; }
_labels_drop() {
    local manifest agent rc
    for_each_project _unlabel_project
    _unlabel_conf
    # The agents' path rules are local fcontexts naming types the module unload removes. Dropped for EVERY installed
    # agent manifest, not just the enabled ones: a disabled agent may still hold a rule from when it was on.
    log "dropping the agents' fcontext rules"
    for manifest in /usr/local/lib/ai-tools/agents.d/*.conf; do
        [[ -e "${manifest}" ]] || continue
        agent="${manifest##*/}"; agent="${agent%.conf}"
        rc=0; ai_tools_relabel__unlabel_agent_paths "${agent}" || rc=$?
        # Statuses 4, 5 and 6 leave a path on a type the unload removes. The walk over /opt/ai-tools after the unload
        # does not write a hardlinked entry either, and its outcome is not read per path, so each status sets
        # REMOVE_LEFT_PATHS for the action's close.
        case "${rc}" in
            0) ;;
            4) _report_skipped_walk_entries "${CP_HOME}/$(ai_tools_providers__read_agent_manifest_field "${agent}" config_dir 2>/dev/null || true)"
               REMOVE_LEFT_PATHS=1 ;;
            6) _warn_walker_unavailable "${agent}'s config directory"
               REMOVE_LEFT_PATHS=1 ;;
            # The rules are dropped and a path they covered keeps its type: an entrypoint after its per-path revert,
            # or an entry the walk over the config directory could not label; the diagnostic names which.
            5) warn MSG-B8Q9 "dropped the file-context rules for ${agent}; a path they covered keeps its type -- ${AI_TOOLS_RELABEL__TREE_DIAGNOSTICS}"
               REMOVE_LEFT_PATHS=1 ;;
            *) log "  ${agent}: no file-context rules to drop" ;;
        esac
    done
}

# _resolve_pattern_tree <pattern>: print the directory a project-shaped rule `<literal>(/.*)?` was written
# for, unescaped, where it exists, is its own canonical path, and the protected-paths backstop allows it as a target;
# fail without output for any other pattern, and for every pattern where the backstop did not load. The tree is walked
# as root by the tree walker, so the literal must name it directly: one carrying a `..`, a symlinked component or a link
# leaf resolves somewhere the rule did not name, and the backstop reads the string it is given, not what the kernel
# resolves. The paths a raw rule's regex also matched are not its.
_resolve_pattern_tree() {
    local literal="${1%(/.*)?}"
    [[ "${literal}" != "$1" && "${literal}" != *'(/.*)?'* ]] || return 1
    literal="$(sed -E 's/\\(.)/\1/g' <<<"${literal}")"
    [[ "${literal}" == /?* && -d "${literal}" ]] || return 1
    [[ "$(realpath -e -- "${literal}" 2>/dev/null)" == "${literal}" ]] || return 1
    declare -F ai_tools_safe_paths__match_protected_path >/dev/null 2>&1 || return 1
    ai_tools_safe_paths__match_protected_path "${literal}" >/dev/null && return 1
    printf '%s\n' "${literal}"
}

# _drop_remaining_policy_type_rules: delete the local rules the registry walks did not derive and the unload would still
# refuse on (ai_tools_relabel__list_local_rules_naming_policy_types), naming each; a project tree one covers takes
# the same walk as a registered project. Called under _locked.
_drop_remaining_policy_type_rules() {
    local pattern letter type tree
    while IFS=$'\t' read -r pattern letter type; do
        [[ -n "${pattern}" ]] || continue
        if semanage fcontext -d -f "${letter}" -- "${pattern}" >/dev/null 2>&1; then
            log "  dropped ${pattern} (${type}): a rule outside this host's registries"
            if tree="$(_resolve_pattern_tree "${pattern}")"; then
                _revert_account_tree_labels "${tree}"
            fi
        else
            warn MSG-N5W8 "could not drop the local file-context rule ${pattern} (${type}) -- the module unload refuses while it stands; remove it with: sudo semanage fcontext -d -f ${letter} -- $(printf '%q' "${pattern}")"
        fi
    done < <(ai_tools_relabel__list_local_rules_naming_policy_types)
}

# _list_loaded_ai_tools_modules <consequence>: print the loaded ai_tools* module names, one per line. A listing semodule
# refuses is a die carrying its reason and <consequence>, what the caller's step did not do: an empty store and a store
# that cannot be read are told apart by semodule's status, since reading the second as the first would report `removed`
# over whatever is loaded.
_list_loaded_ai_tools_modules() {
    local listing
    listing="$(semodule -l 2>&1)" \
        || die MSG-A3V5 "could not read the module store -- ${listing//$'\n'/; }; $1; re-run once semodule answers: sudo $0 remove"
    awk '/^ai_tools(_|$)/' <<<"${listing}"
}

# _unload_modules: unload every loaded ai_tools* module in one transaction, then read the store back: libsemanage prints
# progress on stdout and a refusal on stderr, and only the store says what is left. A module still loaded is a die,
# and so is a store that cannot be listed, before the unload and after it.
_unload_modules() {
    local -a loaded_modules=() remaining_modules=()
    local names reason
    names="$(_list_loaded_ai_tools_modules "nothing was unloaded")" || exit 1
    [[ -z "${names}" ]] || mapfile -t loaded_modules <<<"${names}"
    if [[ ${#loaded_modules[@]} -eq 0 ]]; then
        log "no ai_tools module is loaded"
        return 0
    fi
    log "unloading all ai_tools* modules: $(_list "${loaded_modules[@]}")"
    reason="$(_locked semodule -r "${loaded_modules[@]}" 2>&1 >/dev/null)" || true
    names="$(_list_loaded_ai_tools_modules "the unload ran, and what is loaded is not known")" || exit 1
    [[ -z "${names}" ]] || mapfile -t remaining_modules <<<"${names}"
    [[ ${#remaining_modules[@]} -eq 0 ]] \
        || die MSG-R6M2 "left loaded: $(_list "${remaining_modules[@]}") -- ${reason//$'\n'/; }; review the local rules with 'sudo semanage fcontext -l -C | grep ai_tools', then re-run: sudo $0 remove"
}

# The OPERATORS list, parsed through the shared grammar so this sweep reads operator.conf exactly as every other
# consumer does. Best-effort and only the plural loader is called: an unenrolled host (or a missing lib) leaves the set
# empty, which _operator_conf_dirs answers with the invoking user alone -- the set this script covered before.
# `ai_tools_operator__load_operator`, the SINGULAR one, is deliberately not used: it writes PROJECTS_USER/PROJECTS_HOME,
# which are this script's own.
OPERATOR_LIB="${DIR}/../src/usr/local/lib/ai-tools/operator.lib.sh"
[[ -r "${OPERATOR_LIB}" ]] || OPERATOR_LIB="/usr/local/lib/ai-tools/operator.lib.sh"
# shellcheck source=/dev/null
source "${OPERATOR_LIB}" 2>/dev/null \
    || warn MSG-J9B3 "could not read the operator list (${OPERATOR_LIB}); labelling ${PROJECTS_USER}'s config only"

# verify_agent_labels: apply each enabled agent's declared file-context rules -- its entrypoint (-> ai_tools_exec_t,
# without which the domain transition never fires and the agent would run UNCONFINED) and its config directory (->
# ai_tools_home_t, without which the confined session cannot write its own state) -- and confirm what they match took
# the type. The work is ai_tools_relabel__label_agent_paths (relabel.lib.sh), the same body the always-installed
# ai-tools-relabel-agent helper runs, so this sweep and the post-upgrade relabel cannot drift; this wrapper only renders
# the report in the installer's voice. It is agent-agnostic: the paths come from the manifests
# under /usr/local/lib/ai-tools/agents.d.
verify_agent_labels() {
    local report="" status=0 verdict subject detail wanted bad=0 labelled=0 agent_config_dir
    report="$(ai_tools_relabel__label_agent_paths)" || status=$?
    if [[ "${status}" -eq 2 ]]; then
        warn MSG-Y9V3 "SELinux or the ai_tools module is not active -- no agent paths to label"
        return 0
    fi
    if [[ -n "${report}" ]]; then
        # Pin IFS for this read: the script runs under the strict-mode IFS=$'\n\t', and the report's fields are
        # SPACE-separated, so an inherited IFS puts the whole line in ${verdict} and every case arm misses -- including
        # `bad`, which is what sets the flag that aborts the install when an entrypoint did not take ai_tools_exec_t.
        # The guard against launching unconfined depends on this splitting correctly.
        while IFS=$' \t\n' read -r verdict subject detail wanted; do
            case "${verdict}" in
                ok)   labelled=$(( labelled + 1 ))
                      ok "labelled: ${subject}" ;;
                bad)  bad=1
                      warn MSG-Y5N5 "mislabelled: ${subject}"
                      warn "    is '${detail}', NOT ${wanted} -- the session would run unconfined"
                      warn "    or fail to write its own state. matchpathcon expects:"
                      warn "      $(matchpathcon "${subject}" 2>/dev/null | awk '{print $2}')"
                      warn "    chase with: sudo restorecon -nv '${subject}'" 
                      warn "            and: sudo semanage fcontext -C -l" ;;
                # The declared rule does not cover the entrypoint the agent's launcher actually resolves to, so no rule
                # this sweep applies can label it and the session would be refused. Counted as `bad`: the install must
                # not report a confined host.
                stale) bad=1
                      warn MSG-R2N4 "stale manifest for ${subject}: its installed entrypoint is"
                      warn "    ${detail}"
                      warn "    -- not covered by the file-context rule its manifest declares,"
                      warn "    so no relabel can label it and every launch will fail closed"
                      warn "    Update the agent package; its manifest is stale" ;;
                # The launcher resolves to a copy of the declared entrypoint, so the manifest is right
                # and the toolchain's links are not: the run that provisions the toolchain restores them.
                copied) bad=1
                      warn MSG-P8W5 "copied toolchain link for ${subject}: its launcher resolves to"
                      warn "    ${detail}"
                      warn "    -- a copy of the entrypoint its manifest declares, where the toolchain keeps a symlink,"
                      warn "    so no relabel can label it and every launch will fail closed"
                      warn "    Restore the links: atr admin system bootstrap" ;;
                # The declared entrypoint is not installed at all: the package is incomplete, and the toolchain run
                # reinstalls it.
                incomplete) bad=1
                      warn MSG-G9M3 "incomplete package for ${subject}: its launcher resolves to"
                      warn "    ${detail}"
                      warn "    -- and no installed file matches the entrypoint its manifest declares"
                      warn "    Reinstall it: atr admin system bootstrap" ;;
                none) warn MSG-S4K9 "no path to label for ${subject}: ${detail} is not installed" ;;
                # The config directory's walk completed and left hardlinked paths at their type. Not `bad`: every other
                # entry took the type, and the paths are listed for review.
                partial) agent_config_dir="${CP_HOME}/$(ai_tools_providers__read_agent_manifest_field "${subject}" config_dir 2>/dev/null || true)"
                      warn MSG-A5V5 "the walk over the config directory of ${subject} left ${detail} hardlinked path(s) at their current type; list them with: sudo find ${agent_config_dir} -not -type d -links +1" ;;
                # A name of a labelled entrypoint inode that the file-context database maps to another type, or names
                # that could not be read. Not `bad`: the entrypoint carries its type. ai-tools-relabel-agent names
                # the remedy per finding. The database maps the path the launcher resolves to to another type,
                # so the launch preflight refuses.
                mismapped) bad=1
                      warn MSG-H4U3 "wrong mapping for ${subject}: the file-context database maps its entrypoint ${detail} to another type -- every launch will fail closed; a local rule that maps the path is listed by: sudo semanage fcontext -C -l" ;;
                unmapped|unchecked|outside|unread)
                      warn MSG-J5F3 "entrypoint names of ${subject}: ${verdict} ${detail} ${wanted} -- the file-context database maps a name of its entrypoint to another type, or a name could not be read or checked; atr admin system entrypoints relabel names each" ;;
                skip) warn MSG-S9J3 "labelling skipped for ${subject} -- ${detail} ${wanted}" ;;
                # The per-agent verdict closing that agent's lines: `ok` and `none` restate the per-path arms,
                # so `failed` prints, naming the agent those lines omit.
                agent)
                    if [[ "${detail}" == failed ]]; then
                        bad=1
                        warn MSG-E6C4 "labelling did not complete for ${subject} -- see its lines above"
                    fi ;;
                # A verdict this renderer does not know is REPORTED, not dropped. Silently ignoring one turns
                # a labelling result into no output at all, which reads as "no change" for the one path whose label
                # decides whether a session is confined -- and leaves the operator no detail to diagnose from.
                *)    warn MSG-K2W4 "unrecognized labelling result: ${verdict} ${subject} ${detail} ${wanted}"
                      warn "    the entrypoint label is unconfirmed; check: atr admin system entrypoints relabel" ;;
            esac
        done <<< "${report}"
    fi
    # A path that restorecon left mislabelled is an unrecoverable gap (the module is loaded but the transition would not
    # fire, or the agent cannot write its state), so fail the install here rather than proceed to the optional groups
    # with a broken core. A missing path (toolchain not provisioned yet) stays a warning -- there is no entrypoint
    # to label.
    [[ "${bad}" -eq 0 ]] \
        || die MSG-U3S8 "an agent path is not correctly labelled (see above) -- the session would be refused, or run UNCONFINED"
    # Nothing labelled has two very different causes, and the bare message named neither. An EMPTY report means no
    # enabled agent was iterated at all -- the manifests resolved to no file -- which is a configuration problem:
    # the entrypoint keeps whatever type it has, and a launch fail-closes at ai-tools-run's transition preflight.
    # A non-empty report that labelled no file has already printed its own per-path none/skip reason.
    if [[ "${labelled}" -eq 0 ]]; then
        if [[ -z "${report}" ]]; then
            warn MSG-Q8W8 "no agent resolved from the manifests, so no entrypoint was labelled"
            warn "  Nothing here grants ai_tools_exec_t, so a session refuses to launch until it is"
            warn "  Check which agents are enabled:  atr providers"
            warn "  and that a manifest is installed: ls -l /usr/local/lib/ai-tools/agents.d/"
            warn "  Re-apply once one resolves:      atr admin system entrypoints relabel"
        else
            warn MSG-K3A8 "no agent path took a label this run -- see the per-path reason above"
        fi
    fi
    # Printed while the install is still running, so it states WHEN it applies: an operator who reads "exit
    # and relaunch" mid-install has no session to relaunch yet.
    log "once this install finishes: a session already running keeps its OLD context, so exit"
    log "  and relaunch it, then confirm with:  ps -eo label,cmd | grep '[c]laude'  (expect ai_tools_t)"
}

# for_each_project <fn>: call <fn> once with each registered project directory -- an `@` or a `%` line, read
# through the shared grammar (ai_tools_conf__parse_path_entry), since a disabled project keeps its label -- skipping
# `!` lines and sandbox clones (labelled statically by ai_tools.fc). No-op when the registry is absent,
# and when no reader accepts it (the library's line on stderr): a label is what a session works under, so a file read
# as something other than the operator's intent does not decide one.
for_each_project() {
    local fn="$1" entry dir
    [[ -f "${ALLOWLIST}" ]] || return 0
    if ! ai_tools_conf__validate_registry "${ALLOWLIST}" "$(ai_tools_conf__read_registry_grammar "${ALLOWLIST}")"; then
        warn "${ALLOWLIST} holds the line named above that no reader accepts -- its projects were not walked"
        return 0
    fi
    # shellcheck disable=SC2154  # ai_tools_conf__kind and __value are set by ai_tools_conf__parse_path_entry (conf.lib.sh)
    while IFS= read -r entry || [[ -n "${entry}" ]]; do
        ai_tools_conf__parse_path_entry "${entry}" || continue
        # The kind is named rather than the sign skipped, so a kind the grammar adds later is not labelled.
        case "${ai_tools_conf__kind}" in project|disabled) ;; *) continue ;; esac
        dir="$(realpath -e -- "${ai_tools_conf__value}" 2>/dev/null)" || continue
        # Sandbox clones are labelled statically (ai_tools.fc); skip the dynamic loop.
        [[ "${dir}/" == "${SANDBOX_PROJECTS}/"* ]] && continue
        "${fn}" "${dir}"
    done < "${ALLOWLIST}"
}

# _restore_home_state_labels: restore the labels on each of the account's own state entries (HOME_STATE). A directory
# takes the walk _restore_account_tree_labels runs, since the account can write the entries inside it. A file,
# .gitconfig, takes one `restorecon -F`: its parent is the home, root-owned and not writable by the account (its layout
# row), so the account cannot put another inode at its name, and the walker refuses a root that is not a directory.
_restore_home_state_labels() {
    local p path
    for p in "${HOME_STATE[@]}"; do
        path="/opt/ai-tools/${p}"
        if [[ -d "${path}" && ! -L "${path}" ]]; then
            _restore_account_tree_labels "${path}"
        elif [[ -e "${path}" || -L "${path}" ]]; then
            restorecon -F "${path}" 2>/dev/null || true
        fi
    done
}

# _restore_shared_tree_labels: run _restore_account_tree_labels over each shared asset directory (SHARED_TREES) that is
# a directory and not a symlink. A source install creates them in the layout reconcile, ahead of the policy load,
# so each holds the base policy's type until this walk.
_restore_shared_tree_labels() {
    local name path
    for name in "${SHARED_TREES[@]}"; do
        path="/opt/ai-tools/${name}"
        if [[ -d "${path}" && ! -L "${path}" ]]; then
            _restore_account_tree_labels "${path}"
        fi
    done
}

# _revert_root_tree_labels: the remove action's revert of the root-owned trees ai_tools.fc types -- the operation logs,
# the root helpers with the handback daemon, the handback runtime directory -- one `restorecon -FR` each, run
# after the unload so each takes the base policy's type. A restorecon that fails is warned under MSG-A3F7 and sets
# REMOVE_LEFT_PATHS.
_revert_root_tree_labels() {
    if [[ -d "${LOG_DIR}" ]] && ! restorecon -FR "${LOG_DIR}" 2>/dev/null; then
        _warn_root_tree_left "${LOG_DIR}"
    fi
    if [[ -d /usr/local/libexec/ai-tools ]] && ! restorecon -FR /usr/local/libexec/ai-tools 2>/dev/null; then
        _warn_root_tree_left /usr/local/libexec/ai-tools
    fi
    if [[ -d "${RUN_DIR}" ]] && ! restorecon -FR "${RUN_DIR}" 2>/dev/null; then
        _warn_root_tree_left "${RUN_DIR}"
    fi
}
_warn_root_tree_left() {
    warn MSG-A3F7 "could not restore the default types under $1, which keeps a type the policy no longer defines; run: sudo restorecon -FR $1"
    REMOVE_LEFT_PATHS=1
}

# _label_project/_unlabel_project: thin wrappers over the shared lib so this sweep and the ai-tools-relabel helper share
# one implementation. Non-zero is swallowed (warn, don't die) so one bad project never aborts a whole relabel.
# _unlabel_project already restorecons via the lib; the remove action's later project pass is a harmless
# belt-and-suspenders. Re-asserts the label on every registered project each run. The relabel is idempotent (restorecon
# writes only a file whose context differs), so a clean tree costs a walk and no writes; a file that drifted
# in with a foreign context -- a customizable type a plain restorecon would preserve -- is forced back
# to ai_tools_project_t by the lib's `-F`, which is the whole point of the sweep. A status of 4 is a walk that completed
# and left hardlinked paths at their type, and 6 a walk that could not start; an unlabel's 3 is a registered path
# with no tree at it, whose rules are dropped.
_label_project() {
    local rc=0
    ai_tools_relabel__label_project "$1" || rc=$?
    case "${rc}" in
        0) ok "labelled project ai_tools_project_t: $1" ;;
        4) ok "labelled project ai_tools_project_t: $1"
           _report_skipped_walk_entries "$1" ;;
        6) _warn_walker_unavailable "$1" ;;
        *) warn MSG-S5E4 "could not label $1 -- ${AI_TOOLS_RELABEL__TREE_DIAGNOSTICS:-is the ai_tools module loaded?}" ;;
    esac
}
_unlabel_project() {
    local rc=0
    ai_tools_relabel__unlabel_project "$1" || rc=$?
    case "${rc}" in
        0) ;;
        # The registry names a project whose tree is gone: its rules are dropped, and there is no tree to walk.
        3) ;;
        4) _report_skipped_walk_entries "$1" ;;
        6) _warn_walker_unavailable "$1" ;;
        *) warn MSG-W8J4 "could not unlabel $1" ;;
    esac
}
# _report_skipped_walk_entries <dir>: the walk over <dir> completed and left the hardlinked paths the tree walker lists
# in AI_TOOLS_RELABEL__TREE_DIAGNOSTICS at the type they carry, since through another name a path may be another tree's.
_report_skipped_walk_entries() {
    log "  the walk over $1 left these entries at their type: ${AI_TOOLS_RELABEL__TREE_DIAGNOSTICS:-the walker printed no detail}"
    [[ "${2:-}" != agent-relabel ]] || log "  an agent entrypoint among them takes its type from the agent relabel that follows"
}
# _warn_walker_unavailable <dir>: the walk over <dir> did not start, because the tree walker is not installed
# or libselinux.so.1, which it loads, did not load.
_warn_walker_unavailable() {
    warn MSG-G6X4 "left the labels on $1 as they were: the tree walker /usr/local/libexec/ai-tools/ai-tools-relabel-tree could not run -- ${AI_TOOLS_RELABEL__TREE_DIAGNOSTICS:-no detail}; reinstall ai-tools-base, or install libselinux where the line names libselinux.so.1, then re-run this command"
}
# _label_sandbox_clones: apply the static ai_tools_project_t label (ai_tools.fc) to every existing sandbox clone, then
# REPORT and VERIFY each one. The per-project loop skips sandbox paths (they carry no dynamic semanage rule --
# the static rule covers them), so without this an operator is shown no evidence the clones were relabelled even though
# they are the trees the agent runs in. The label is verified, not assumed: the walk writes the type the file-context
# database maps, and exits 0 when that is the WRONG type -- e.g. a module loaded before the clone rule was carried
# under both /opt and /var/opt, on a host whose file_contexts.subs_dist does not alias one to the other -- so each
# clone's achieved label is checked and a mismatch warns rather than passing silently. Best-effort and SELinux-gated
# like the rest of the sweep: on a host without SELinux the verify/report is skipped.
_label_sandbox_clones() {
    [[ -d "${SANDBOX_PROJECTS}" ]] || return 0
    _restore_account_tree_labels "${SANDBOX_PROJECTS}"
    ai_tools_relabel__is_available || return 0
    local clone
    for clone in "${SANDBOX_PROJECTS}"/*/; do
        [[ -d "${clone}" ]] || continue           # no clones: the glob stays literal, -d fails
        clone="${clone%/}"
        if ai_tools_relabel__is_project_labelled "${clone}"; then
            ok "labelled sandbox clone ai_tools_project_t: ${clone}"
        else
            warn MSG-A5N2 "sandbox clone NOT labelled ai_tools_project_t: ${clone}"
            warn "    is the current ai_tools module loaded? Its clone rule is carried under"
            warn "    both /opt and /var/opt; reload it with: sudo $0 install"
        fi
    done
}
# _operator_conf_dirs: print the ai-tools config directory of every account this host treats as an operator, one
# per line, deduplicated in first-seen order. That set is the OPERATORS list in operator.conf plus the invoking user,
# who is an operator by having run this and who on a first install is absent from the list, operator.conf being written
# by `atr admin operators add`. So an unenrolled host still labels the config of the account installing the policy.
_operator_conf_dirs() {
    local name home
    {
        printf '%s\n' "${PROJECTS_USER}"
        if declare -F ai_tools_operator__load_operators >/dev/null 2>&1 && ai_tools_operator__load_operators; then
            printf '%s\n' "${AI_TOOLS_OPERATOR__OPERATORS[@]}"
        fi
    } | while IFS= read -r name; do
        [[ -n "${name}" ]] || continue
        home="$(getent passwd "${name}" 2>/dev/null | cut -d: -f6)" || continue
        [[ -n "${home}" ]] || continue
        printf '%s/%s\n' "${home}" "${CONF_TAIL}"
    done | awk '!seen[$0]++'
}

# Label / unlabel every operator's ~/.config/ai-tools as ai_tools_conf_t (see CONF_TAIL comment). The rule registration
# and the restorecon live in relabel.lib.sh, so this sweep and the per-account registration in ai-tools-admin apply one
# implementation.
_label_conf() {
    local dir status
    while IFS= read -r dir; do
        [[ -d "${dir}" ]] || { log "config dir absent, skip label: ${dir}"; continue; }
        status=0
        ai_tools_relabel__label_operator_conf "${dir}" || status=$?
        case "${status}" in
            0) ok "labelled config ai_tools_conf_t: ${dir}" ;;
            2) log "SELinux inactive, nothing to label: ${dir}" ;;
            # ai_tools_conf_t must already exist in the LOADED policy for semanage to accept it. 'relabel' never loads
            # the module, so on a first run (or after a version bump) the type may be undefined -- report honestly
            # instead of logging a false success. The reason semanage gave is what tells that apart from a store another
            # transaction held.
            *) warn MSG-W3Q4 "could not set ai_tools_conf_t on ${dir}${AI_TOOLS_RELABEL__FCONTEXT_ERROR:+ -- ${AI_TOOLS_RELABEL__FCONTEXT_ERROR}}"
               warn "    type undefined? the module must be LOADED first --"
               warn "    run 'install' (loads the module), not just 'relabel'" ;;
        esac
    done < <(_operator_conf_dirs)
}
_unlabel_conf() {
    local dir
    while IFS= read -r dir; do
        ai_tools_relabel__unlabel_operator_conf "${dir}" || true
    done < <(_operator_conf_dirs)
}
# _relabel_runtime: fix the live ai_tools_run_t label on /run/ai-tools (see RUN_DIR). A plain restorecon of the other
# trees is enough because they live on persistent filesystems, but the handback runtime dir is tmpfs and recreated
# by systemd from PID1's cached label DB, so three steps are needed: (1) daemon-reexec re-execs PID1 so it reloads
# the now-current file_contexts (the root cause of the stale var_run_t label); (2) restart the socket
# so RuntimeDirectory is recreated with the refreshed context; (3) restorecon the live path as a belt-and-suspenders
# for the already-running dir. Each step is best-effort: if the socket unit is absent (handback not installed) the whole
# thing no-ops. A hook firing during the brief socket restart simply no-ops via its `|| true` and is recovered
# by the next sweep. Callers run _relabel_helpers first: the restart makes systemd derive the listening socket's context
# from the daemon binary's on-disk label, so the daemon must already carry ai_tools_handback_exec_t when the socket
# rebinds.
_relabel_runtime() {
    if systemctl list-unit-files ai-tools-handback.socket &>/dev/null; then
        systemctl daemon-reexec 2>/dev/null || true
        if systemctl is-active --quiet ai-tools-handback.socket; then
            systemctl restart ai-tools-handback.socket 2>/dev/null || true
        fi
    fi
    if [[ -d "${RUN_DIR}" ]]; then restorecon -FRv "${RUN_DIR}" 2>/dev/null | indented || true; fi
}

# _relabel_helpers: apply ai_tools_handback_exec_t to the handback daemon entrypoint
# (/usr/local/libexec/ai-tools/ai-tools-handback, ai_tools.fc). Without this the daemon keeps a generic label,
# the init_t -> ai_tools_handback_t transition never fires, the per-connection handler runs in unconfined_service_t,
# and ai_tools_t's connectto (granted only to ai_tools_handback_t) is denied -- every hook handback fails with EACCES.
# The sibling root helpers and the /usr/local/bin client are bin_t (no special label). restorecon is idempotent
# and no-ops when handback is not installed. Runs before _relabel_runtime's socket restart, which reads this label (see
# there).
_relabel_helpers() { restorecon -FR /usr/local/libexec/ai-tools 2>/dev/null || true; }

########################################
# Actions
########################################

case "${ACTION}" in

  install)
    section "Core module"
    # ensure_pp compiles the core on a fresh checkout and, with the toolchain present, lets make decide whether
    # an earlier build still matches the source -- so an edited .te/.fc is loaded by a plain re-run, attended or not.
    ensure_pp "${MODULE}.pp"

    _mode="$(_mode_label)"
    log "loading core module (${_mode})"
    _locked semodule -i "${POLICY_DIR}/${MODULE}.pp"
    ok "core module loaded (${_mode})"
    _check_permissive_alignment
    _replace_former_group_modules
    _load_layout_modules
    # The shipped set, compiled and staged where the installed ai-tools-admin loads a stable group from; each module
    # goes through ensure_pp, so an edited source is rebuilt with the core.
    section "Shipped modules"
    stage_shipped_modules

    section "Labelling"
    _restore_account_tree_labels "${NVM_DIR}" agent-relabel
    # Apply and verify the static sandbox-clone label (ai_tools.fc) on any existing clones.
    _label_sandbox_clones
    # Apply ai_tools_log_t to the root-helper operation logs (ai_tools.fc).
    if [[ -d "${LOG_DIR}" ]]; then restorecon -FR "${LOG_DIR}" 2>/dev/null || true; fi
    # Label the handback daemon first: the socket restart in _relabel_runtime derives the listener's context
    # from the daemon binary's on-disk label at bind time.
    _relabel_helpers
    # Fix ai_tools_run_t on the tmpfs handback socket dir (see _relabel_runtime).
    _relabel_runtime
    _restore_home_state_labels
    _restore_shared_tree_labels
    _locked _labels_apply

    # Core is loaded and labelled -- a clear checkpoint before the optional groups. Reaching here means the preceding
    # steps succeeded (a hard failure aborts under `set -e`; a mislabelled path dies in verify_agent_labels),
    # so the optional section is purely additive.
    ok "SELinux core module installed"

    prompt_groups
    if (( ${#SELECTED_GROUPS[@]} || ${#RECOMPILE_GROUPS[@]} )); then
        section "Optional groups"
        for name in "${SELECTED_GROUPS[@]}"; do
            ensure_pp "ai_tools_${name}.pp"
            log "loading group: ai_tools_${name}"
            _locked semodule -i "${POLICY_DIR}/ai_tools_${name}.pp"
            ok "group '${name}' enabled"
        done
        # Reload a loaded group from its current source: build_pp requires the toolchain, so a reload asked
        # for on a host that cannot compile is refused with the package named rather than reusing the build it already
        # runs.
        for name in "${RECOMPILE_GROUPS[@]}"; do
            build_pp "ai_tools_${name}.pp" force
            log "reloading from source: ai_tools_${name}"
            _locked semodule -i "${POLICY_DIR}/ai_tools_${name}.pp"
            ok "group '${name}' recompiled and reloaded"
        done
    fi

    section "SELinux confinement ready"
    if [[ "${_mode}" == PERMISSIVE ]]; then
        ok "core module loaded PERMISSIVE -- nothing is blocked yet"
        log "next: follow README.md (audit2allow) before removing 'permissive ai_tools_t;'"
    else
        ok "core module loaded ENFORCING -- denials are now active"
    fi
    # Report what THIS run changed separately from the full loaded set: a group an earlier install enabled is kept
    # unless the operator re-selected it here, so naming only the changes would read as if a kept group had become
    # disabled. _list, not "${arr[*]}": this script runs IFS=$'\n\t', so [*] joins the names with a NEWLINE and each
    # lands on its own unindented line. _list renders them as [a, b].
    if [[ ${#SELECTED_GROUPS[@]} -gt 0 ]]; then
        log "newly enabled this run: $(_list "${SELECTED_GROUPS[@]}")"
    fi
    if [[ ${#RECOMPILE_GROUPS[@]} -gt 0 ]]; then
        log "recompiled + reloaded this run: $(_list "${RECOMPILE_GROUPS[@]}")"
    fi
    _loaded_groups=()
    for entry in "${AI_TOOLS_SELINUX_GROUPS__REGISTRY[@]}"; do
        gname="$(ai_tools_selinux_groups__get_name "${entry}")"
        ai_tools_selinux_groups__is_loaded "${gname}" && _loaded_groups+=("${gname}")
    done
    if (( ${#_loaded_groups[@]} )); then
        log "optional groups now loaded: $(_list "${_loaded_groups[@]}")"
    else
        log "no optional groups loaded (core only)"
    fi
    # Layout modules are reported apart from the groups: they load with an integration, not by an answer to this prompt,
    # and a missing one is why fresh build output types ai_tools_project_t.
    mapfile -t _layouts < <(_layout_modules_loaded)
    if (( ${#_layouts[@]} )); then
        log "layout modules loaded (with their integrations): $(_list "${_layouts[@]}")"
    fi
    if [[ "${_mode}" == PERMISSIVE ]] && (( ${#SELECTED_GROUPS[@]} || ${#RECOMPILE_GROUPS[@]} )); then
        log "re-run the bring-up loop (avc-testsuite.sh + avc-analyze.sh) to cover"
        log "the expanded surface before removing 'permissive ai_tools_t;'"
    fi
    log "verify:  semodule -l | grep ai_tools;  atr providers"
    log "after launching claude:  ps -eo label,cmd | grep -m1 claude  (expect ai_tools_t)"
    ;;

  relabel)
    section "Re-applying labels"
    _restore_account_tree_labels "${NVM_DIR}" agent-relabel
    # Apply and verify the static sandbox-clone label (ai_tools.fc) on any existing clones.
    _label_sandbox_clones
    # Apply ai_tools_log_t to the root-helper operation logs (ai_tools.fc).
    if [[ -d "${LOG_DIR}" ]]; then restorecon -FR "${LOG_DIR}" 2>/dev/null || true; fi
    # Label the handback daemon first: the socket restart in _relabel_runtime derives the listener's context
    # from the daemon binary's on-disk label at bind time.
    _relabel_helpers
    # Fix ai_tools_run_t on the tmpfs handback socket dir (see _relabel_runtime).
    _relabel_runtime
    _restore_home_state_labels
    _restore_shared_tree_labels
    _locked _labels_apply
    ok "relabel done"
    ;;

  build)
    # Compile the shipped set from source and stage it under the package directory, loading nothing: the step install.sh
    # runs so an installed ai-tools-admin can enable a stable group, and the from-source twin of the RPM's %build +
    # %install. Needs selinux-policy-devel.
    section "Compiling and staging the shipped modules"
    stage_shipped_modules build
    ;;

  rebuild)
    # Recompile the core module from source (.te/.fc) and reload it, then re-apply labels. This is the "rebuild core
    # module" path: use it after editing ai_tools.te or ai_tools.fc so the loaded policy matches the source, and it is
    # the recompile ensure_pp names where a build from another host is refused, so it compiles unconditionally rather
    # than by mtime. The shipped set is recompiled and re-staged with it, so the package directory matches the source
    # too. Needs the selinux-policy-devel toolchain (build_pp checks and guides if absent).
    section "Rebuilding core module"
    build_pp "${MODULE}.pp" force
    _mode="$(_mode_label)"
    log "reloading core module (${_mode})"
    _locked semodule -i "${POLICY_DIR}/${MODULE}.pp"
    ok "core module rebuilt and reloaded (${_mode})"
    _check_permissive_alignment
    _replace_former_group_modules
    _load_layout_modules
    section "Shipped modules"
    stage_shipped_modules force

    section "Re-applying labels"
    _restore_account_tree_labels "${NVM_DIR}" agent-relabel
    # Apply and verify the static sandbox-clone label (ai_tools.fc) on any existing clones.
    _label_sandbox_clones
    if [[ -d "${LOG_DIR}" ]]; then restorecon -FR "${LOG_DIR}" 2>/dev/null || true; fi
    # Label the handback daemon first: the socket restart in _relabel_runtime derives the listener's context
    # from the daemon binary's on-disk label at bind time.
    _relabel_helpers
    # Fix ai_tools_run_t on the tmpfs handback socket dir (see _relabel_runtime).
    _relabel_runtime
    _restore_home_state_labels
    _restore_shared_tree_labels
    _locked _labels_apply
    ok "rebuild done"
    ;;

  remove)
    section "Removing SELinux confinement"
    # Refused before the first store write while the reading is not `none`: a process of the account live at the unload
    # would run on in a domain the policy no longer defines. The unload refuses on any local rule naming a type it
    # removes, so the sweep after the registry walks drops the rules they do not derive.
    [[ "$(ai_tools_sessions__read_live_session_state)" == none ]] \
        || die MSG-H7Q2 "left the policy loaded: an agent session, the toolchain update, or a step run as the sandbox account is live, or this host's sessions could not be read; let each session end (/exit inside it) and the toolchain update finish, or end them all with 'atr stop', then re-run: sudo $0 remove"
    log "dropping project fcontext rules"
    _locked _labels_drop
    log "dropping the file-context rules outside this host's registries"
    _locked _drop_remaining_policy_type_rules
    _unload_modules
    log "reverting contexts to defaults"
    # The control plane is walked whole, as the selinux subpackage's %postun walks it: a path moved into it keeps
    # the type it had, which no .fc row under it names -- an asset retired out of skills/. The clone area is typed
    # by ai_tools.fc and listed in no registry.
    _revert_account_tree_labels "${CP_HOME}"
    _revert_account_tree_labels "${SANDBOX_PROJECTS}"
    _revert_root_tree_labels
    for_each_project _revert_account_tree_labels
    if (( REMOVE_LEFT_PATHS )); then
        sayx "  removed the policy; the paths named above keep a type it no longer defines"
        exit 1
    fi
    ok "removed"
    ;;

  enable-group)
    name="${2:?usage: sudo $0 enable-group <name>}"
    if ! ai_tools_selinux_groups__is_valid "${name}"; then
        warn MSG-X4S3 "unknown group '${name}'. Available groups:"
        for entry in "${AI_TOOLS_SELINUX_GROUPS__REGISTRY[@]}"; do
            printf '    %-10s %s\n' "$(ai_tools_selinux_groups__get_name "${entry}")" "$(ai_tools_selinux_groups__get_description "${entry}")" >&2
        done
        exit 1
    fi
    _replace_former_group_modules
    section "Enabling group: ${name}"
    ensure_pp "ai_tools_${name}.pp"
    log "loading group: ai_tools_${name}"
    _locked semodule -i "${POLICY_DIR}/ai_tools_${name}.pp"
    ok "group '${name}' enabled"
    # The labels are re-applied after the load as a provision for a group that ships file contexts of its own, which no
    # shipped group does (the layout module, ai_tools_dotnet, is what maps a clone's build output): the project sweep
    # re-asserts each project's rules, and the clone restorecon picks up any static rule the group added.
    log "re-applying labels for the expanded rule set"
    _locked for_each_project _label_project
    _label_sandbox_clones
    log "re-run the bring-up loop (avc-testsuite.sh + avc-analyze.sh) to catch any"
    log "new denials from the expanded surface before going enforcing"
    ;;

  disable-group)
    name="${2:?usage: sudo $0 disable-group <name>}"
    _replace_former_group_modules
    if ai_tools_selinux_groups__is_loaded "${name}"; then
        _locked semodule -r "ai_tools_${name}"
        ok "group '${name}' disabled"
        # The inverse of the enable sweep: a path a static rule of the group mapped falls back to the base's rule
        # for it. Every type the groups name is declared in the base, so a per-project rule outlives the group
        # unchanged.
        log "re-applying labels for the reduced rule set"
        _locked for_each_project _label_project
        _label_sandbox_clones
    else
        log "group 'ai_tools_${name}' is not currently loaded -- nothing to do"
    fi
    ;;

  list-groups)
    if ai_tools_selinux_groups__is_module_loaded "${MODULE}"; then
        if grep -qE '^[[:space:]]*permissive[[:space:]]+ai_tools_t[[:space:]]*;' "${POLICY_DIR}/${MODULE}.te"; then
            core_state="loaded (PERMISSIVE)"
        else
            core_state="loaded (ENFORCING)"
        fi
    else
        core_state="NOT loaded"
    fi
    section "SELinux policy state"
    log "core module (${MODULE}): ${core_state}"
    say ""
    say "  Optional policy groups:"
    for entry in "${AI_TOOLS_SELINUX_GROUPS__REGISTRY[@]}"; do
        gname="$(ai_tools_selinux_groups__get_name "${entry}")"
        gdesc="$(ai_tools_selinux_groups__get_description "${entry}")"
        if ai_tools_selinux_groups__is_loaded "${gname}"; then
            printf '    %s[LOADED]%s   %-10s -- %s\n' "${C_GRN}" "${C_RST}" "${gname}" "${gdesc}"
        else
            printf '    %s[disabled]%s %-10s -- %s\n' "${C_DIM}" "${C_RST}" "${gname}" "${gdesc}"
        fi
    done
    say ""
    log "toggle:  sudo $0 enable-group <name>  |  sudo $0 disable-group <name>"
    ;;

  *)
    cat >&2 <<EOF
selinux: usage: sudo $0 <action> [args]

  install              compile + load the core, stage the shipped set, prompt for optional groups
  build                compile + stage the shipped set under /usr/share/selinux/packages/ai-tools
  rebuild              recompile the core module from source (.te/.fc), reload, relabel
  relabel              re-apply labels (run after a Node upgrade)
  remove               unload all ai_tools* modules and revert labels
  enable-group <name>  load one optional policy group (compiles it)
  disable-group <name> unload one optional policy group
  list-groups          show which groups are available and their current state

  install, build, rebuild, and enable-group compile from source: sudo dnf install selinux-policy-devel

Optional groups (all disabled by default):
EOF
    for entry in "${AI_TOOLS_SELINUX_GROUPS__REGISTRY[@]}"; do
        printf '  %-10s %s\n' "$(ai_tools_selinux_groups__get_name "${entry}")" "$(ai_tools_selinux_groups__get_description "${entry}")" >&2
    done
    exit 1
    ;;
esac
