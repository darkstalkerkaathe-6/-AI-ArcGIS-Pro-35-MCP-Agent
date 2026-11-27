"""Build a portable installer archive without user data, credentials or chat logs."""
import hashlib,json,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
out=ROOT/'artifacts/Automatic-ArcGIS-Pro-0.4.0-preview.zip'
files=[ROOT/'Install.cmd',ROOT/'USER_GUIDE.md',ROOT/'SKILL.md',ROOT/'artifacts/ProLiveBridge-3.6.esriAddinX']
for folder in ('scripts','assets','references','agents'):
    files += [p for p in (ROOT/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc']
with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
    for p in files:z.write(p,p.relative_to(ROOT))
report={'file':str(out),'sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'files':len(files),'bytes':out.stat().st_size,'profile':'Pro 3.6 / .NET 8','release':'preview','source_data_included':False,'credentials_included':False}
(ROOT/'artifacts/package-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report))
