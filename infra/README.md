# ClaudeServer EC2

This directory defines the existing `ClaudeServer` CloudFormation stack in
`us-east-1`. Entry point: `bin/app.ts`; EC2 definition:
`lib/claude-server-stack.ts`.

The running host now uses separate local Claude and Codex Telegram bridges with
project topics and Management topics in separate groups. Their maintained code,
service templates, installer and tests live in
[giuliovv/aws-claudecode](https://github.com/giuliovv/aws-claudecode).

Read the [recovery checklist](https://github.com/giuliovv/aws-claudecode/blob/main/docs/agent-recovery.md)
before replacing or recreating this host. The guided deployment below installs the local bridges using Parameter Store.
Conversation history still requires a separate private backup. Private credentials and session backups
must remain outside these public repositories.

Do not confuse this EC2 stack with `ClaudeCodeStack` in the bridge repository:
that stack defines a separate Fargate service.

## Guided deployment

From the repository root:

```bash
python3 scripts/deploy-agents.py
```

For a prompt/validation preview with no AWS calls or changes:

```bash
python3 scripts/deploy-agents.py --dry-run
```

Prerequisites: Python 3, AWS CLI authenticated to the target account (`aws configure
sso`, `aws sso login`), Node/npm/npx, and an SSH public key. If this repository
becomes private, clone it with your existing GitHub credentials first.

The wizard explains how to obtain the two BotFather tokens, numeric Telegram user
and separate group IDs, CLI models, optional GitHub read token, and SSH public
key. It reuses configuration already stored at the selected Parameter Store path,
or asks before saving/replacing a Standard SecureString. Secret values are sent
to AWS over stdin, never CDK context, command arguments, source files or user data.
The parameter is independent of stack deletion. The default AWS-managed SSM KMS
key is used; a customer-managed key would need additional configuration.

The default stack name is `AgentsServer`, separate from the existing `ClaudeServer`.
The default configuration path is `/giuliowd/agents/config`; a second independent
installation should use a different path to avoid replacing the first one's
configuration. Choose the existing path to recover the same bots.

After `npm ci`, optional CDK bootstrap requires typing `BOOTSTRAP`. The script
shows the CDK diff, including IAM and networking changes, and requires `DEPLOY`
before deployment. This creates billed EC2/EBS/public IPv4 resources. Existing
SSH exposure and deployment-role policies remain visible in the diff for review.
No deployment is performed while developing or testing the script.

Modern bootstrap is opt-in via `agentConfigParameter`, `bridgeRevision` and
`sshPublicKey` contexts. Without these, the legacy stack definition is preserved.
It installs Node 22, AWS CLI, Claude, Codex and a pinned bridge revision; retrieves
configuration from Parameter Store using a narrowly scoped `ssm:GetParameter`
grant; and writes a root-only `/etc/ai-bots.env`. A GitHub read token, if supplied,
is used in process environment only to clone private bridge source.

Bots stay stopped and disabled pending account login, project checkout/session
restoration and cutover. Read `/home/ubuntu/AGENT-SETUP.txt` and
`/var/log/agent-bootstrap.log` on the new host. CDK finishing does not mean
cloud-init has finished; check `sudo cloud-init status --wait`. The initial CLI
account login cannot be automated by copying Telegram tokens. After restoration,
stop polling on the old host before starting/enabling the new services.

Editing EC2 user data does not rerun it on an existing instance. This bootstrap is
for a fresh instance; it does not recreate a manually terminated instance merely
because a stack with that name already exists. Review replacement/recovery steps
before deploying against an existing stack.

Checks:

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
npm ci --prefix infra
NODE_OPTIONS=--max-old-space-size=768 npm run build --prefix infra
cd infra
NODE_OPTIONS=--max-old-space-size=768 node -r ts-node/register ../tests/cdk-recovery.cjs
```
