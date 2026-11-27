"""Let an agent (Claude Code, Codex, 豆包, WorkBuddy, DeepSeek-based agents, ...) drive the plugin.

The agent is the planner: it reads the operation reference once, then sends batches of operations, which run in
ArcGIS Pro with visible steps, checkpoints and saving.

Usage (ArcGIS Pro's python.exe):
    python agent_call.py guide                       # operation reference (read once per task)
    python agent_call.py --client "Claude Code" ping # is Pro reachable? also lists the connected AIs
    python agent_call.py --client "Claude Code" bye  # your name leaves the plugin's 连接状态
    python agent_call.py run --new --request "画江西省研究区图" --calls calls.json
    python agent_call.py run --request "继续" --calls calls.json        # next batch, same task
    python agent_call.py local population_estimate --args-json args.json  # file workflows without Pro UI
    python agent_call.py selftest                    # acceptance test of the file workflows
calls.json: [{"op": "builtin_plan", "args": {"region": "江西省", "year": 2023}}, ...] (at most 5 per batch).
Prints the actual result of every operation as JSON; read it before sending the next batch.
Always pass --client "<your product name>": the plugin's 连接状态 window shows the connected AIs by that name.
"""
import argparse
import json
import os
import re
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chat_service  # noqa: E402
import transport  # noqa: E402

HOME = Path(os.environ['LOCALAPPDATA']) / 'AutomaticArcGISPro'


def marker():
    """The conversation a follow-up batch continues; one per AI, so several connected AIs never continue each other's task."""
    name = re.sub(r'[^\w-]+', '_', transport.client_name())
    return HOME / ('agent-conversation-%s.txt' % name if name else 'agent-conversation.txt')


def settings():
    path = HOME / 'settings.json'
    return json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else {}


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8')
        except AttributeError:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--client', default='', help='your name as an AI, shown in the plugin 连接状态 (e.g. "Claude Code")')
    sub = ap.add_subparsers(dest='cmd', required=True)
    local = sub.add_parser('local', help='Run a vector workflow with ArcGIS Pro Python')
    local.add_argument('operation', choices=['batch_ingest', 'zonal_measure', 'coverage_analysis', 'population_estimate'])
    local.add_argument('--args-json', required=True, help='UTF-8 JSON file or - for stdin')
    st = sub.add_parser('selftest', help='Acceptance test of the local workflows on synthetic data')
    st.add_argument('--output', default='', help='new folder for the test data and results (default: %%TEMP%%)')
    sub.add_parser('guide')
    for name in ('ping', 'bye'):
        sub.add_parser(name).add_argument('--client', default=argparse.SUPPRESS)
    r = sub.add_parser('run')
    r.add_argument('--client', default=argparse.SUPPRESS)
    r.add_argument('--request', required=True, help="the user's request (or a short note for this batch)")
    r.add_argument('--calls', required=True, help='JSON file with the list of operations')
    r.add_argument('--reply', default='', help='optional note shown in the plugin history')
    r.add_argument('--new', action='store_true', help='start a new task/conversation')
    r.add_argument('--pid', type=int)
    a = ap.parse_args()
    if a.client.strip():
        os.environ['AUTOMATIC_ARCGIS_CLIENT'] = a.client.strip()

    if a.cmd == 'local':
        from vector_workflows import run
        try:
            raw = sys.stdin.buffer.read() if a.args_json == '-' else Path(a.args_json).read_bytes()
            result = run(a.operation, json.loads(raw.decode('utf-8-sig')))
        except Exception as exc:
            print(json.dumps({'status':'failed','error':str(exc)},ensure_ascii=False))
            return 1
        print(json.dumps(result, ensure_ascii=False, default=str))
        return 0
    if a.cmd == 'selftest':
        from selftest import main as selftest
        try:
            report = selftest(a.output or None)
        except Exception as exc:
            print(json.dumps({'ok': False, 'error': str(exc)}, ensure_ascii=False))
            return 1
        print(json.dumps(report, ensure_ascii=False, indent=1, default=str))
        return 0 if report['ok'] else 1
    if a.cmd == 'guide':
        print("Local file workflows (no Pro window needed): agent_call.py local batch_ingest|zonal_measure|coverage_analysis|population_estimate "
              "--args-json FILE; agent_call.py selftest checks them on synthetic data. Arguments: references/vector-workflows.md.")
        text = chat_service.prompt(settings())
        print(text.replace('Produce only JSON matching this schema', 'Each batch you send is the "calls" part of this schema'))
        print('\nAGENT USE: you are the planner. Send calls with agent_call.py --client "<your name>" run; "args" may be an object instead of args_json. '
              'An empty batch is not needed to finish: just stop and report to the user.')
        return 0

    if a.cmd in ('ping', 'bye'):
        try:
            value = transport.request('bye' if a.cmd == 'bye' else 'clients')
        except transport.BridgeError as exc:
            print(json.dumps({'ok': False, 'error': str(exc)}, ensure_ascii=False))
            return 2
        print(json.dumps({'ok': True, 'result': value}, ensure_ascii=False, indent=1))
        return 0

    sessions = transport.discover()
    if a.pid:
        sessions = [s for s in sessions if s['pid'] == a.pid]
    if len(sessions) != 1:
        print(json.dumps({'ok': False, 'error': '未找到正在运行的 ArcGIS Pro（或插件未加载）' if not sessions else
                          '打开了多个 ArcGIS Pro：%s，请用 --pid 指定' % [s['pid'] for s in sessions]}, ensure_ascii=False))
        return 2
    text = Path(a.calls).read_text(encoding='utf-8-sig')
    try:
        calls = json.loads(text)
    except json.JSONDecodeError:  # Windows paths written with single backslashes
        calls = json.loads(re.sub(r'\\(?![\\"/bfnrtu])', r'\\\\', text))
    if isinstance(calls, dict):
        calls = calls.get('calls', [])
    plan = chat_service.parse_plan(json.dumps({'reply': a.reply, 'calls': calls}, ensure_ascii=False))

    current = marker()
    conversation = current.read_text(encoding='utf-8').strip() if current.exists() and not a.new else ''
    conversation = conversation or uuid.uuid4().hex
    current.parent.mkdir(parents=True, exist_ok=True)
    current.write_text(conversation, encoding='utf-8')
    job = HOME / 'jobs' / uuid.uuid4().hex
    job.mkdir(parents=True)
    chat_service.write(job / 'request.json', {'pid': sessions[0]['pid'], 'message': a.request, 'config': settings(),
                                              'conversation': conversation, 'history': []})
    seen = {'n': 0, 'results': None}

    def provider(config, messages, job, session):
        seen['n'] += 1
        if seen['n'] == 1:
            return plan
        seen['results'] = messages[-1]['content']  # actual results of this batch; end the run here
        return {'reply': '', 'calls': []}

    try:
        chat_service.run(job, provider=provider)
        ok = True
    except Exception as exc:
        ok, seen['error'] = False, str(exc)
    out = {'ok': ok, 'conversation': conversation, 'job': str(job)}
    if seen['results']:
        text = seen['results']
        out['results'] = json.loads(text[text.index('['):]) if '[' in text else text
        out['failed'] = 'FAILED' in text.split(':')[0]
    if seen.get('error'):
        out['error'] = seen['error']
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

