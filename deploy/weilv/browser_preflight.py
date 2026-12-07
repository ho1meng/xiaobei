#!/usr/bin/env python3
"""CI-only browser check before the expensive complete engine compilation."""
import base64
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
if os.environ.get('CI') != 'true':
    raise SystemExit('This early browser check runs only on the dedicated CI runner')
image = os.environ['WEILV_BROWSER_TEST_IMAGE']
if not image.startswith('xiaobei:weilv-browser-preflight-'):
    raise SystemExit('expected the locally built browser preflight image')
service = json.loads((ROOT/'compose.json').read_text())['services']['xiaobei']
assert service['cpus'] == 1.5 and service['mem_limit'] == '3072m'
assert service['read_only'] and service['cap_drop'] == ['ALL']
volume = 'xiaobei-weilv-preflight-browser'
subprocess.run(['docker','volume','create',volume],check=True)
program = r'''
import { mkdirSync } from 'node:fs';
import { launchBrowser } from './dist/driver/sdk.js';
for (const path of [process.env.MOZ_APP_DATA,process.env.MOZ_LOCAL_APP_DATA])
  mkdirSync(path,{recursive:true,mode:0o700});
const context = await launchBrowser({headless:true,persistent_context:true,
  user_data_dir:process.env.XIAOBEI_BROWSER_HOME+'/profiles/ci-early'});
try {
  const page=context.pages()[0] || await context.newPage();
  await page.goto('about:blank');
  if (await page.evaluate(()=>1+1)!==2) throw new Error('browser evaluation failed');
  console.log('Pinned browser and SDK probe passed with production resource and filesystem restrictions.');
} finally { await context.close(); }
'''
# Test sources remain excluded from the Docker build context. Pass the identical
# fixture as an isolated module through this CI-only Node invocation instead.
fixture = ROOT.parents[1] / 'test/weilv/browser-dom-smoke.mjs'
program += "\nawait import('data:text/javascript;base64," + base64.b64encode(fixture.read_bytes()).decode('ascii') + "');\n"
args=['docker','run','--name','xiaobei-weilv-browser-preflight','--init',
      '--cpus',str(service['cpus']),'--memory',service['mem_limit'],
      '--memory-swap',service['memswap_limit'],'--pids-limit',str(service['pids_limit']),
      '--cap-drop','ALL','--security-opt','no-new-privileges:true',
      '--read-only','--shm-size',service['shm_size'],
      '--mount','type=volume,source='+volume+',target=/root/.camoufox-cli/profiles']
for mount in service['tmpfs']:
    args.extend(['--tmpfs',mount])
args.extend([image,'node','--input-type=module','-e',program])
try:
    subprocess.run(args,check=True,timeout=180)
finally:
    # Retain the CI container/volume for inspection; do not leave a process alive.
    subprocess.run(['docker','stop','xiaobei-weilv-browser-preflight'],check=False,timeout=30)
