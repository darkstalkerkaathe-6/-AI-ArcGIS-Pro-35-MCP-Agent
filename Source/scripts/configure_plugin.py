"""Configure the Automatic ArcGISPro plugin after installation: resources and output folder. Agents need nothing else.

    python configure_plugin.py [--resources <folder>] [--output-root <folder>]
"""
import argparse
import json
import os
import sys
from pathlib import Path

SETTINGS = Path(os.environ['LOCALAPPDATA']) / 'AutomaticArcGISPro' / 'settings.json'
KEYS = ('LibraryRoot', 'OutputRoot')


def resources_kind(path):
    p = Path(path) if path else None
    if not p or not p.is_dir():
        return 'missing'
    if (p / '全国分省dem').is_dir() and (p / '行政区划').is_dir():
        return 'full'
    return 'base' if (p / '底图').is_dir() and (p / '行政区划').is_dir() else 'unknown'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--output-root', default='')
    ap.add_argument('--resources', default='')
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # agents read this output through a pipe
    except AttributeError:
        pass

    config = {key: '' for key in KEYS}
    if SETTINGS.exists():
        old = json.loads(SETTINGS.read_text(encoding='utf-8-sig'))
        config.update({key: old.get(key, '') for key in KEYS})
    if a.resources:
        config['LibraryRoot'] = str(Path(a.resources).resolve())
    if a.output_root:
        config['OutputRoot'] = str(Path(a.output_root).resolve())
    if not config.get('OutputRoot'):
        config['OutputRoot'] = str(Path.home() / 'Documents' / 'Automatic_arcgispro_projects')
    Path(config['OutputRoot']).mkdir(parents=True, exist_ok=True)
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding='utf-8')

    problems = []
    report = {'settings': str(SETTINGS), 'resources': config.get('LibraryRoot'), 'resources_kind': resources_kind(config.get('LibraryRoot')),
              'output_root': config['OutputRoot'], 'problems': problems}
    if report['resources_kind'] == 'base':
        report['note'] = '只装了插件自带的基础资源：自己的数据出图和分析可用；研究区图需要另外下载资源包。'
    elif report['resources_kind'] in ('missing', 'unknown'):
        problems.append('资源文件夹无效：%s。请重新运行 手动安装\\install.ps1 或用 --resources 指定。' % config.get('LibraryRoot'))
    report['ok'] = not problems
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if report['ok'] else 1)


if __name__ == '__main__':
    main()
