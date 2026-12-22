# ClaudeServer EC2

This directory defines the existing `ClaudeServer` CloudFormation stack in
`us-east-1`. Entry point: `bin/app.ts`; EC2 definition:
`lib/claude-server-stack.ts`.

The running host now uses separate local Claude and Codex Telegram bridges with
project topics and Management topics in separate groups. Their maintained code,
service templates, installer and tests live in
[giuliovv/aws-claudecode](https://github.com/giuliovv/aws-claudecode).

Read the [recovery checklist](https://github.com/giuliovv/aws-claudecode/blob/main/docs/agent-recovery.md)
before replacing or recreating this host. Current bootstrap user data predates
these local bridges, and deploying this stack alone does not recover their runtime
configuration or conversation history. Private credentials and session backups
must remain outside these public repositories.

Do not confuse this EC2 stack with `ClaudeCodeStack` in the bridge repository:
that stack defines a separate Fargate service.
