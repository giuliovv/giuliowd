#!/bin/bash
set -euo pipefail
exec > /var/log/agent-bootstrap.log 2>&1
# Settings contain only the SSM path, region, source revision and public SSH key.
export AGENT_BOOTSTRAP_SETTINGS='__SETTINGS_BASE64__'
export DEBIAN_FRONTEND=noninteractive
if [[ ! -f /swapfile ]]; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  printf '%s\n' '/swapfile none swap sw 0 0' >> /etc/fstab
fi
apt-get update -y
apt-get install -y curl git unzip python3 util-linux
curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
apt-get install -y nodejs
curl -fsSL https://awscli.amazonaws.com/awscli-exe-linux-aarch64.zip -o /tmp/awscli.zip
unzip -q /tmp/awscli.zip -d /tmp/agent-awscli
/tmp/agent-awscli/aws/install
npm install -g @openai/codex
sudo -u ubuntu env HOME=/home/ubuntu bash -c 'curl -fsSL https://claude.ai/install.sh | bash'
mkdir -p /home/ubuntu/giuliowd /home/ubuntu/.ssh
chmod 700 /home/ubuntu/.ssh
python3 - <<'PY'
import os,base64,json,pathlib,subprocess
settings=json.loads(base64.b64decode(os.environ['AGENT_BOOTSTRAP_SETTINGS']))
result=subprocess.run(['/usr/local/bin/aws','ssm','get-parameter','--name',settings['parameter'],'--with-decryption','--region',settings['region'],'--output','json'],check=True,capture_output=True,text=True)
config=json.loads(json.loads(result.stdout)['Parameter']['Value'])
# Never print the configuration or pass secrets as command arguments.
def write_env(path,values):
    def quote(value):
        value=str(value)
        if '\n' in value or '\r' in value: raise ValueError('Invalid environment value')
        return '"'+value.replace('\\','\\\\').replace('"','\\"')+'"'
    p=pathlib.Path(path);p.touch(mode=0o600);p.chmod(0o600)
    p.write_text(''.join(k+'='+quote(v)+'\n' for k,v in values.items()))
write_env('/etc/ai-bots.env',{
 'CLAUDE_TELEGRAM_BOT_TOKEN':config['claude_token'],
 'CODEX_TELEGRAM_BOT_TOKEN':config['codex_token'],
 'CLAUDE_ALLOWED_CHAT_ID':config['owner_id'],'CODEX_ALLOWED_CHAT_ID':config['owner_id'],
 'CLAUDE_MODEL':config['claude_model'],'CODEX_MODEL':config['codex_model'],
 'CODEX_EXCLUDED_GROUP_IDS':config.get('claude_group_id',''),
 'AWS_DEFAULT_REGION':settings['region'],
})
ssh=pathlib.Path('/home/ubuntu/.ssh/authorized_keys');ssh.write_text(settings['ssh_key']+'\n');ssh.chmod(0o600)
git_env = dict(os.environ)
if config.get('github_token'):
    auth = base64.b64encode(('x-access-token:'+config['github_token']).encode()).decode()
    git_env.update(GIT_CONFIG_COUNT='1',GIT_CONFIG_KEY_0='http.https://github.com/.extraheader',GIT_CONFIG_VALUE_0='AUTHORIZATION: basic '+auth)
# Keep credentials out of clone URLs, Git config files and process arguments.
clone=subprocess.run(['git','clone','https://github.com/giuliovv/aws-claudecode.git','/home/ubuntu/aws-claudecode'],env=git_env,capture_output=True,text=True)
if clone.returncode: raise RuntimeError('Cannot clone bridge repository. Check GitHub read access and network connectivity.')
subprocess.run(['git','-C','/home/ubuntu/aws-claudecode','checkout','--detach',settings['revision']],check=True)
pathlib.Path('/home/ubuntu/AGENT-SETUP.txt').write_text('Bridge files are installed but bots are stopped. Log in to Claude and Codex, restore private sessions/project checkouts if available, then run: sudo systemctl start claude-channels codex-telegram\nConfigure each Telegram topic with /project robots, houseswipe, murder or management.\n')
PY
chown -R ubuntu:ubuntu /home/ubuntu/aws-claudecode /home/ubuntu/.ssh /home/ubuntu/giuliowd /home/ubuntu/AGENT-SETUP.txt
bash /home/ubuntu/aws-claudecode/scripts/install-local-bridges.sh
# Authentication and old/new host cutover require the operator: do not start polling.
systemctl disable claude-channels codex-telegram
printf '%s\n' 'Bootstrap complete. Read /home/ubuntu/AGENT-SETUP.txt.'
