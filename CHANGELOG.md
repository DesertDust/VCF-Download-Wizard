# Changelog

## 1.1.0 — 2026-12-31
- New UI: a simple 7-step wizard (stepper, one main action per step, Back/Continue, resume where you left off,
  mobile layout). Expert screens moved into one *Expert tools* menu.
- Wizard memory on the server (PersistentVolume): VM, user, host key, folders, proxy, CEIP, UI choices.
  Returning users only type the VM password. Optional encrypted activation code (Fernet, key in a K8s Secret).
- Fixed: real tool 9.1.2 stopped at `Do you want to enable CEIP(Y/N)?` (`NoSuchElementException`). The
  CEIP choice is now always stored in the tool before any run.
- Fixed: the Software Depot ID is read with `configuration get --software-depot-id`; the wizard never answers
  the 9.1.2 "regenerate ID" prompt (which would invalidate the activation code). Direct registration link.
- Fixed: picking the tool `.tar.gz` extracts it next to the archive; upload goes to the tool folder;
  the file dialog no longer greys out `.tar.gz`.
- Plain-language hints for common tool errors (CEIP, bad activation code, no internet, disk full, permissions).
- Tool logs found in the 9.1.2 layout (`log/vdt.log`).

## 1.0.0 — 2026-12-31
- First release of VCF Download Wizzard (ICTBIT).
- Guided wizard: connect, tool, authentication (software depot ID and activation code), depot and proxy,
  available downloads, jobs, offline depot web server.
- Forms for every vcf-download-tool 9.1.x command and option, plus live `--help` forms.
- Cloud-native packaging for MicroK8s (Dockerfile, kustomize manifests, install/deploy scripts).