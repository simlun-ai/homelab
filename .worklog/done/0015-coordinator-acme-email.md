# Default the coordinator ACME contact

Simplify the [startup commands](../../runbooks/startup.md) and related
procedures on [PR #98](https://github.com/simlun-ai/homelab/pull/98).

- [x] Default `ACME_EMAIL` in the UPS Makefile and keep overrides available.
- [x] Remove repeated contact arguments from installation, startup and
      recovery commands. Keep explicit host, environment and mode choices.
- [x] Check both Make targets offline, verify the documentation, run local
      CI and stage the changes for review.

The [UPS Makefile](../../support/ups/Makefile) supplies the contact for
all ten examples. A stand-in for the ACME helper verified the default,
environment and command-line overrides, and host checks for both
`kms-acme-state` and `kms-tls-authorize`. No live ACME requests ran.

Documentation checks and `CI_MOCK_SWAP=1 make ci` passed (499 tests).
The existing TLS and cluster smoke checks still cover the same services.
