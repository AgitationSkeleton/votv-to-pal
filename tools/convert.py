from pathlib import Path
import argparse,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]));sys.path.insert(0,str(Path(__file__).resolve().parent))
from votv_pack import embed,RAW
p=argparse.ArgumentParser(description='Convert a local VotV UModel export to a skinned importer GLB')
p.add_argument('source',type=Path);p.add_argument('output',type=Path);p.add_argument('--kind',choices=['kel','omega','generic'],default='generic');a=p.parse_args()
source=a.source.resolve();source.relative_to(RAW.resolve())
r=embed(source,a.output,omega=a.kind=='omega',generic=a.kind=='generic')
print('Converted',a.output.name,'vertices:',r['counts']['vertices'])
