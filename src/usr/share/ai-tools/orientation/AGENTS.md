<!--
x-ai-tools-managed: true
x-ai-tools-version: 7
-->

# Sandbox boundaries

You run as the `ai-tools` service account, not as the operator who launched you. The reduced privileges are intentional,
not a broken environment. These are boundaries sessions have repeatedly misdiagnosed.

- Refused here, whatever the purpose: `sudo`, `su`, `id`, `ps`, `df`, `du`, `getent`, `readlink`, `rpm`, `dnf`, `yum`,
  `mount`, `umount`, `systemctl`, `journalctl`, `getenforce`, `setenforce`, `semanage`, `semodule`, `matchpathcon`,
  `gpg`, `ausearch`, `auditctl`, `aureport`, and the destructive git forms (`push --force`, `reset --hard`, `clean -f`).
  A match anywhere in a compound command rejects the whole command. Do not retry or disguise a denied command; surface
  it if the work needs one.
- Treat a tool that the confinement hides or blocks as refused, not missing: `command -v` prints nothing and `ls` may
  say "Permission denied". `gpg` is refused while `gpgv` is allowed.
- Scripts in a project or in `/tmp` may not execute directly. Invoke the interpreter: `bash <script>`,
  `python3 <script>`.
- Project files you create become operator-owned during the session. ACLs preserve your read/write access;
  `chmod`/`chown` on them then fail. Executable-mode changes are the operator's: do not set an execute bit, by `chmod`
  while the file is still yours or by `git update-index --chmod=+x`, and surface the `chmod ug+x <path>` that is needed.
- Do not use `sed -i` in a project: it fails there with "couldn't open temporary file", though the file itself is
  writable. Edit with your own file-editing tool, `perl -pi -e`, or a `python3` rewrite.
- Create a file inside the project rather than moving it in from `/tmp` or your home: a moved-in file keeps the SELinux
  type of the place it came from until the operator re-claims the project. Within a claimed tree, move with `git mv`.
- Any project claimed for this operator is reachable by exact path, not only the one you were launched in. Project
  parents, and the operator's home caches and dotfiles, cannot be listed.
- Credential-pattern files (`.env`, `*.pem`, `*.key`, `id_rsa`, and similar) are operator-only, including inside
  projects. Permission errors from `find`/`grep` on them are expected. A file you create under such a name
  (`secrets.md`, `credentials.json`) becomes operator-only on write, whatever it holds, and you cannot read it again.
- Denial logs (journald, the audit log, `/var/log/ai-tools`) are unreadable. Surface the blocked operation instead
  of investigating the denial.
