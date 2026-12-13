"""Reproducible local VotV extraction. All output stays in this project."""
from pathlib import Path
import argparse,hashlib,json,shutil,subprocess
R=Path(__file__).resolve().parents[1]
PACKAGES=[
 'meshes/kel/kel_lmao',
 'meshes/kerfurAnthro/sk/kerfurOmegaV1',
 'meshes/kerfurAnthro/sk/kerfurOmega_KelSkin',
 'meshes/kel/4/kel3Pose_stand',
 'meshes/kel/4/glasses',
]
def main():
    p=argparse.ArgumentParser(description='Export rigged Kel/Omega and reference Kel assets from your own VotV install')
    p.add_argument('--game',type=Path,required=True)
    p.add_argument('--umodel-source',type=Path,required=True)
    a=p.parse_args();cache=R/'.cache/umodel';cache.mkdir(parents=True,exist_ok=True)
    for name in ['umodel_64.exe','SDL2_64.dll','LICENSE.txt','readme.txt']:
        destination=cache/name
        if not destination.exists():shutil.copyfile(a.umodel_source/name,destination)
    executable=cache/'umodel_64.exe';pak=a.game/'VotV/Content/Paks/VotV-WindowsNoEditor.pak'
    if not pak.is_file():raise SystemExit('Expected VotV-WindowsNoEditor.pak was not found')
    raw=R/'work/raw';raw.mkdir(parents=True,exist_ok=True)
    evidence=R/'work/reports';evidence.mkdir(parents=True,exist_ok=True)
    records=[]
    for package in PACKAGES:
        command=[str(executable),'-path='+pak.parent.as_posix(),'-game=ue4.27','-export','-gltf','-png','-noanim','-nomorph','-out='+raw.as_posix(),package]
        completed=subprocess.run(command,cwd=R,capture_output=True,text=True)
        (evidence/('export-'+package.split('/')[-1]+'.log')).write_text(completed.stdout+completed.stderr,encoding='utf-8')
        gltf=raw/'Game'/(package+'.gltf')
        if completed.returncode or not gltf.is_file() or not gltf.with_suffix('.bin').is_file():raise SystemExit('Export failed: '+package)
        records.append({'package':'/Game/'+package,'gltf':gltf.relative_to(R).as_posix(),'sha256':hashlib.sha256(gltf.read_bytes()).hexdigest()})
    report={'sourcePak':str(pak),'sourcePakBytes':pak.stat().st_size,'engine':'4.27','umodelBuild':1590,
            'umodelSha256':hashlib.sha256(executable.read_bytes()).hexdigest(),'arguments':['-game=ue4.27','-export','-gltf','-png','-noanim','-nomorph'],'exports':records}
    (evidence/'export-manifest.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))
if __name__=='__main__':main()
