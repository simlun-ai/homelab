# Disk unlock diagrams

Follow up on the [installation guides](../done/0010-installation-guides.md)
in [PR #98](https://github.com/simlun-ai/homelab/pull/98).

- [x] Show the boot dependencies for [Trust](../../docs/installation/02-trust.md)
      and [Backup](../../docs/installation/03-backup.md) in matching ASCII
      diagrams, including the separate ZFS key on each node.
- [x] Check the diagrams against the KMS services and Talos configuration,
      verify formatting and links, run local CI and stage for review.

Both diagrams match the configured unlock paths. GitHub Flavored Markdown
preserved the indentation at 68 columns. Local links passed, shell examples
were unchanged and `CI_MOCK_SWAP=1 make ci` passed all 497 tests.
No live operations ran.
