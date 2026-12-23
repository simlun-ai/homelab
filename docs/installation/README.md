# Installation

Start at the first missing prerequisite. Each step uses the previous one.
If a system has been in use, start with the [operator runbooks](../../runbooks/README.md)
before touching keys, disks or state.

| Step | Continue when |
| --- | --- |
| [00 · Set up the YubiKeys offline](00-yubikey-setup.md) | All four tokens agree and an independent replica yields the saved entry. |
| [01 · Install the main coordinator](01-main-coordinator.md) | `ups-aux` serves trusted TLS with the Trust boot window locked. |
| [02 · Install Trust](02-trust.md) | OpenBao is unsealed, the Backup KMS adapter is ready and its Transit key is backed up. |
| [03 · Install Backup](03-backup.md) | Garage persists data, signed S3 transfers work and operators can sign in to Garage and Headlamp. |

Complete [workstation setup](../../README.md#workstation-setup) once between
00 and 01. Run workstation commands from the repository root. Use separate
terminals for Trust and Backup. Exit an expired admin session before starting
another.

<a name="main-todo-list"></a>

The clusters were built incrementally. A clean installation with one
reviewed OpenTofu apply per root [still needs a hardware trial](../../.worklog/todo/3-deferred/verify-first-install.md).
See the [work queue](../../.worklog/todo/) for planned installations.
