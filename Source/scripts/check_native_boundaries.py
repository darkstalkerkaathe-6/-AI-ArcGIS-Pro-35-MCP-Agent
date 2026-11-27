"""Read-only live boundary checks, including an expired mutation that must not run."""
import json
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from transport import BridgeError, discover, exchange, request

before = request('status')
manifest=ET.parse(Path(__file__).resolve().parent.parent/'native/Config.daml')
expected=manifest.getroot().find('{http://schemas.esri.com/DADF/Registry}AddInInfo').get('version')
assert before['bridge_version'] == expected
pipe = discover()[0]['pipe']
checks = []
for index in range(25):
    state = request('status')
    assert state['pid'] == before['pid']
checks.append({'check': '25 consecutive discovery/status calls', 'passed': True})
try:
    request('visibility', layer_uri='CIMPATH=missing-native-test.json', visible=False)
except BridgeError as error:
    assert 'Layer URI not found' in str(error)
    checks.append({'check': 'invalid layer URI rejected', 'passed': True})
else:
    raise AssertionError('Invalid URI was accepted')
target = next(l for l in before['layers'] if l['name'].startswith('Codex_Test_'))
try:
    exchange(pipe, {'op': 'visibility', 'layer_uri': target['uri'], 'visible': not target['visible'],
                    'expires_utc_ms': int(time.time() * 1000) - 1000})
except BridgeError as error:
    assert 'expired' in str(error)
    checks.append({'check': 'expired mutation rejected', 'passed': True})
else:
    raise AssertionError('Expired mutation was accepted')
after = request('status')
assert [(l['uri'], l['visible']) for l in before['layers']] == [(l['uri'], l['visible']) for l in after['layers']]
checks.append({'check': 'layer visibility unchanged after rejections', 'passed': True})
report = {'bridge_version': after['bridge_version'], 'pro_version': after['pro_version'], 'pid': after['pid'],
          'checks': checks, 'completed_requests': after['completed_requests']}
path = Path(__file__).resolve().parent.parent / 'artifacts/validation/native-boundaries.json'
path.write_text(json.dumps(report, indent=2), encoding='utf-8')
print(json.dumps(report, indent=2))
