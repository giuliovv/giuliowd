#!/usr/bin/env python3
"""Interactive EC2 agent deployment. Secrets never enter CDK context or argv."""
import argparse
import getpass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
REVISION = '0d772fc6bf05ce7848ba1af851c822ed68d667b9'


def ask(label, default='', secret=False):
    if secret and not sys.stdin.isatty():
        raise ValueError('Use an interactive terminal for hidden secret prompts')
    suffix = f' [{default}]' if default and not secret else ''
    value = (getpass.getpass if secret else input)(label + suffix + ': ').strip()
    return value or default


def validate(config):
    for key in ('claude_token', 'codex_token'):
        if not re.fullmatch(r'\d+:[A-Za-z0-9_-]{20,}', config[key]):
            raise ValueError(f'{key}: expected a Telegram bot token from BotFather')
    if config['claude_token'] == config['codex_token']:
        raise ValueError('Use two different Telegram bots')
    if not re.fullmatch(r'[1-9]\d*', config['owner_id']):
        raise ValueError('Owner ID must be your positive numeric Telegram user ID')
    for key in ('claude_group_id', 'codex_group_id'):
        if config[key] and not re.fullmatch(r'-[1-9]\d*', config[key]):
            raise ValueError(f'{key}: use a negative numeric Telegram group ID, or leave blank')
    if config['claude_group_id'] and config['claude_group_id'] == config['codex_group_id']:
        raise ValueError('Claude and Codex must use separate groups')
    for key in ('claude_model', 'codex_model'):
        if not re.fullmatch(r'[A-Za-z0-9_.:-]+', config[key]):
            raise ValueError(f'{key}: invalid model identifier')
    if len(json.dumps(config).encode()) > 4096:
        raise ValueError('Configuration exceeds Parameter Store Standard limit')
    return config


def aws(args, region, payload=None):
    command = ['aws', '--region', region, *args]
    if payload is not None:
        command += ['--cli-input-json', 'file:///dev/stdin']
    result = subprocess.run(command, input=json.dumps(payload) if payload is not None else None,
                            text=True, capture_output=True)
    if result.returncode:
        # Never include payloads, credentials, or raw command output in exceptions.
        raise RuntimeError('AWS command failed: ' + ' '.join(args[:2]) + '. Check your AWS profile and permissions.')
    return json.loads(result.stdout or '{}')


def contexts(stack, parameter, revision, ssh_key):
    values = {'agentStackName': stack, 'agentConfigParameter': parameter,
              'bridgeRevision': revision, 'sshPublicKey': ssh_key}
    return [item for key, value in values.items() for item in ('--context', f'{key}={value}')]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true', help='Prompt and validate only; no AWS calls, writes, installs or deployment')
    args = parser.parse_args()
    if not args.dry_run:
        for tool in ('aws', 'npm', 'npx'):
            if not shutil.which(tool):
                raise RuntimeError(f'Install {tool} before running this script. See infra/README.md.')
    print('AWS: install AWS CLI and run aws configure sso + aws sso login, or select an existing AWS_PROFILE.')
    print('Your deployment identity needs CDK deployment and SSM DescribeParameters/GetParameter/PutParameter permissions.')
    region = ask('AWS region', os.environ.get('AWS_DEFAULT_REGION', 'us-east-1'))
    if not re.fullmatch(r'[a-z]{2}(?:-[a-z]+)+-\d+', region):
        raise ValueError('Invalid AWS region')
    stack = ask('CloudFormation stack name (new name avoids updating the existing host)', 'AgentsServer')
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9-]{0,127}', stack):
        raise ValueError('Invalid stack name')
    parameter = ask('Persistent SecureString parameter path', '/giuliowd/agents/config')
    if not re.fullmatch(r'/[A-Za-z0-9_./-]+', parameter) or '..' in parameter:
        raise ValueError('Invalid Parameter Store path')
    if not args.dry_run:
        identity = aws(['sts', 'get-caller-identity'], region)
        print('AWS account:', identity['Account'])
        os.environ['CDK_DEFAULT_ACCOUNT'] = identity['Account']
    os.environ['CDK_DEFAULT_REGION'] = region
    existing = None
    if not args.dry_run:
        # Determine existence without decryption first. AccessDenied is an error, not a missing parameter.
        listed = aws(['ssm', 'describe-parameters', '--parameter-filters', f'Key=Name,Option=Equals,Values={parameter}'], region)
        if listed.get('Parameters'):
            existing = json.loads(aws(['ssm', 'get-parameter', '--name', parameter, '--with-decryption'], region)['Parameter']['Value'])
    reuse = existing is not None and ask('Reuse saved configuration without displaying secrets? (yes/no)', 'yes').lower() == 'yes'
    if reuse:
        config = validate(existing)
    else:
        print('\nTelegram: open verified @BotFather, use /newbot twice (Claude and Codex), then copy each API token.')
        print('Tokens below are hidden. Never paste them into source code or a CDK command.')
        claude_token = ask('Claude bot token', secret=True)
        codex_token = ask('Codex bot token', secret=True)
        print('Owner ID: obtain your numeric ID via Telegram Bot API getUpdates for your bot before starting the bridge; use message.from.id, not a username.')
        print('Create separate groups, enable Topics, add only the matching bot as admin. Group IDs are message.chat.id in getUpdates; they are negative.')
        print('Group IDs are optional now; /project commands can configure topics after startup.')
        config = validate(dict(claude_token=claude_token, codex_token=codex_token,
            owner_id=ask('Your Telegram user ID'), claude_group_id=ask('Claude group ID (optional)'),
            codex_group_id=ask('Codex group ID (optional)'),
            claude_model=ask('Claude CLI model', 'claude-sonnet-5-5'),
            codex_model=ask('Codex CLI model', 'gpt-6.1-sol')))
        print('Optional GitHub access: Settings > Developer settings > Personal access tokens. Use a read-only token with Contents access to aws-claudecode if that repository is private.')
        config['github_token'] = ask('GitHub read token (blank for public repository)', secret=True)
        validate(config)
    print('\nSSH: run ssh-keygen -t ed25519 if needed. Supply the .pub file; never a private key.')
    keyfile = Path(ask('SSH PUBLIC key file', str(Path.home()/'.ssh/id_ed25519.pub'))).expanduser()
    ssh_key = keyfile.read_text().strip()
    if not re.fullmatch(r'(?:ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp256) [A-Za-z0-9+/=]+(?: [^\r\n]*)?', ssh_key):
        raise ValueError('File must contain one supported public SSH key')
    revision = ask('Pinned aws-claudecode Git commit (40 characters)', REVISION)
    if not re.fullmatch(r'[a-f0-9]{40}', revision):
        raise ValueError('Expected full Git commit SHA')
    context = contexts(stack, parameter, revision, ssh_key)
    print(f'\nPlan: stack {stack} in {region}; configuration at {parameter}.')
    print('Creates billed EC2, EBS and public IPv4 resources. Bots remain stopped pending CLI login and restoration.')
    print('This does not restore conversation history or private project checkouts. Keep the old host stopped before starting the replacement bots.')
    if args.dry_run:
        print('DRY RUN passed. No AWS calls or changes were made.')
        return 0
    if not reuse:
        if ask('Store/replace the configuration as SecureString? Type STORE') != 'STORE':
            print('Cancelled. No configuration was written.'); return 0
        aws(['ssm', 'put-parameter'], region, {'Name':parameter, 'Type':'SecureString', 'Value':json.dumps(config), 'Overwrite':True, 'Tier':'Standard'})
        print('Saved configuration. It persists independently of the EC2 and CDK stack.')
    subprocess.run(['npm','ci'],cwd=ROOT/'infra',check=True)
    print('For a new AWS account/region, CDK bootstrap creates its deployment IAM roles and asset bucket.')
    if ask('Run CDK bootstrap first? Type BOOTSTRAP, or press Enter to skip') == 'BOOTSTRAP':
        subprocess.run(['npx','cdk','bootstrap',f"aws://{os.environ['CDK_DEFAULT_ACCOUNT']}/{region}"],cwd=ROOT/'infra',check=True)
    print('Existing instances do not rerun user data. Use a fresh stack/instance for this bootstrap.')
    subprocess.run(['npx','cdk','diff',stack,*context],cwd=ROOT/'infra',check=True)
    print('Review IAM, SSH exposure, instance changes and replacements in the diff above.')
    if ask('Deploy these changes? Type DEPLOY') != 'DEPLOY':
        print('Deployment cancelled. Saved Parameter Store configuration is retained.'); return 0
    subprocess.run(['npx','cdk','deploy',stack,*context,'--require-approval','never'],cwd=ROOT/'infra',check=True)
    print('Deployment complete. Wait for cloud-init, then read /home/ubuntu/AGENT-SETUP.txt over SSH.')
    print('Updating user data on an existing instance does not rerun bootstrap; this setup is for a fresh instance.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, OSError) as error:
        print(f'Error: {error}',file=sys.stderr);sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        print('\nCancelled.',file=sys.stderr);sys.exit(130)
    except subprocess.CalledProcessError:
        print('Command failed; deployment was not confirmed successful.',file=sys.stderr);sys.exit(1)
