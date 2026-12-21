# Workstation prerequisites and KMS checks

Run `make -C support/hsm system-dependencies` on Debian or Ubuntu for
system prerequisites. Select Python 3.13 or 3.14 before running the
[workstation setup](../../README.md#workstation-setup) from the root.
The standalone [YubiKey setup](../../docs/installation/00-yubikey-setup.md)
uses the HSM project's own offline installer.

## Trust KMS loopback rehearsal

Workstation setup installs the [pinned packages](kms-rehearsal-requirements.txt)
in a separate virtualenv. To update just that environment, run
`make -C support/hsm kms-rehearsal-tools` online. The installer uses the same
[wheel hash checks](../../docs/layout.md#workstation-python) as the root
environment. The Trust seal and unseal probes and the UPS
`kms-tls-check` target also use this interpreter. Override `KMS_VENV` for
a custom path. The default is `~/.local/share/homelab/venvs/kms-rehearsal`.

```sh
make -C support/hsm kms-tls-rehearse
```

The check runs the Transit adapter tests and both loopback rehearsals.
The rehearsal creates its certificate and disposable key material in memory,
binds an ephemeral port on loopback, and exercises the Talos KMS wire contract.
It also uses a temporary Unix socket to open and revoke disposable worker
windows and tests worker exit, idle expiry and late-response rejection.
It requires no token, wrapped records, coordinator, or internet access at run
time. See the [KMS contract](../../docs/security/trust-bootstrap-kms.md#disposable-loopback-transport).


The TLS rehearsal also runs `kms_tls_listener_rehearsal.py` with public disposable
identities. It covers native in-memory identity verification, locked RPCs,
expiry, peer-UID denial, snapshot extraction, daemon-instance binding and process
restart without restoring TLS authority. These require Linux Unix sockets and
loopback TCP; they do not contact the coordinator or a public CA.
