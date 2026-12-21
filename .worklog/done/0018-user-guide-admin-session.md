# Command-line access in the user guide

Follow up on the [user guide](../done/0017-user-guide.md) in
[PR #98](https://github.com/simlun-ai/homelab/pull/98).

- [x] Update the user guide with both admin sessions, example commands,
      the cluster prompt, session expiry and how to exit.
- [x] Verify the commands and access instructions against both runbooks,
      check links, run local CI and stage for review.

The [command-line section](../../docs/user-guide.md#command-line-access)
distinguishes eight-hour admin sessions from one-hour browser tokens.
Both Make dry runs selected the intended cluster. The examples passed
Bash and Zsh syntax checks and matched the pinned clients' help.
Links and `CI_MOCK_SWAP=1 make ci` passed (499 tests). No live admin
sessions were opened.
