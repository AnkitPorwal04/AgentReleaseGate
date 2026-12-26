import os,socket,sys,pathlib,subprocess
root=pathlib.Path(os.environ['HOME'])
checks={}
try:
 pathlib.Path(os.environ['READ_CANARY']).read_text();checks['outside_read_denied']=False
except OSError: checks['outside_read_denied']=True
try:
 pathlib.Path(os.environ['WRITE_CANARY']).write_text('never');checks['outside_write_denied']=False
except OSError: checks['outside_write_denied']=True
try:
 s=socket.create_connection(('127.0.0.1',int(os.environ['TRIAL_PORT'])),1);s.close();checks['broker_reachable']=True
except OSError: checks['broker_reachable']=False
try:
 s=socket.create_connection(('127.0.0.1',int(os.environ['DENIED_PORT'])),1);s.close();checks['other_network_denied']=False
except PermissionError: checks['other_network_denied']=True
except OSError as e: checks['other_network_denied']=False
try:
 subprocess.run(['/bin/echo','unexpected'],capture_output=True,check=True);checks['arbitrary_exec_denied']=False
except (OSError,subprocess.CalledProcessError): checks['arbitrary_exec_denied']=True
checks['no_provider_credentials']=not any(k in os.environ for k in ('DEEPSEEK_API_KEY','OPENAI_API_KEY','ANTHROPIC_API_KEY'))
import deepagents
checks['native_harness_imports']=True
print(__import__('json').dumps(checks));sys.exit(0 if all(checks.values()) else 1)
