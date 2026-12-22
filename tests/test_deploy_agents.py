import importlib.util,json,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('deploy',Path(__file__).parents[1]/'scripts/deploy-agents.py')
d=importlib.util.module_from_spec(spec);spec.loader.exec_module(d)
def config():
 return dict(claude_token='123:'+'a'*30,codex_token='456:'+'b'*30,owner_id='123',claude_group_id='-1001',codex_group_id='-1002',claude_model='sonnet',codex_model='gpt-6.1-sol')
class Tests(unittest.TestCase):
 def test_valid(self): self.assertEqual(d.validate(config())['owner_id'],'123')
 def test_rejects_invalid_configuration(self):
  for k,v in [('codex_token',config()['claude_token']),('codex_group_id','-1001'),('owner_id','@owner'),('claude_token','bad'),('codex_model','bad\nmodel')]:
   c=config();c[k]=v
   with self.assertRaises(ValueError): d.validate(c)
 def test_secrets_use_stdin_only(self):
  c=config()
  with patch.object(d.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'{}','')) as run: d.aws(['ssm','put-parameter'],'us-east-1',{'Value':json.dumps(c)})
  args,kw=run.call_args
  self.assertNotIn(c['claude_token'],str(args));self.assertIn(c['claude_token'],kw['input'])
 def test_errors_hide_output(self):
  with patch.object(d.subprocess,'run',return_value=subprocess.CompletedProcess([],1,'','SECRET')):
   with self.assertRaises(RuntimeError) as e:d.aws(['ssm','put-parameter'],'us-east-1')
  self.assertNotIn('SECRET',str(e.exception))
 def test_context(self):
  args=d.contexts('Agents','/agents/config','a'*40,'ssh-ed25519 AAAA')
  self.assertIn('agentConfigParameter=/agents/config',args);self.assertNotIn(config()['claude_token'],str(args))
 def test_dry_run_no_external_calls(self):
  with tempfile.TemporaryDirectory() as tmp:
   key=Path(tmp)/'id.pub';key.write_text('ssh-ed25519 AAAA test')
   answers=['us-east-1','AgentsServer','/agents/config',config()['claude_token'],config()['codex_token'],'123','-1001','-1002','sonnet','gpt-6.1-sol','',str(key),'a'*40]
   with patch('sys.argv',['deploy-agents.py','--dry-run']),patch.object(d,'ask',side_effect=answers),patch.object(d.subprocess,'run') as run:
    self.assertEqual(d.main(),0);run.assert_not_called()

class DeploymentGateTests(unittest.TestCase):
 def test_deploy_requires_explicit_confirmation_even_with_saved_config(self):
  for decision,deploys in [('no',False),('DEPLOY',True)]:
   with self.subTest(decision=decision),tempfile.TemporaryDirectory() as tmp:
    key=Path(tmp)/'id.pub';key.write_text('ssh-ed25519 AAAA test')
    answers=['us-east-1','AgentsServer','/agents/config','yes',str(key),'a'*40,'',decision]
    results=[{'Account':'111111111111'},{'Parameters':[{'Name':'/agents/config'}]},{'Parameter':{'Value':json.dumps(config())}}]
    with patch('sys.argv',['deploy-agents.py']),patch.object(d,'ask',side_effect=answers),patch.object(d,'aws',side_effect=results),patch.object(d.shutil,'which',return_value='/bin/mock'),patch.object(d.subprocess,'run') as run:
     self.assertEqual(d.main(),0)
     commands=[call.args[0] for call in run.call_args_list]
     self.assertEqual(any(cmd[:3]==['npx','cdk','deploy'] for cmd in commands),deploys)
     self.assertTrue(any(cmd[:3]==['npx','cdk','diff'] for cmd in commands))
