"""Rebuild textured GLBs from local UModel exports. Does not redistribute game assets.
UModel emits placeholder glTF colors; resolve real diffuse textures from material
property exports, retain original rigs, and attach our explicit humanoid mapping.
"""
from pathlib import Path
import json,re,struct,sys,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from palmodels.importer import convert,image_dimensions
R=Path(__file__).resolve().parents[1];RAW=R/'work/raw'
MAPPING={'hips':'pelvis','spine':'belly','chest':'chest','neck':'neck','head':'head',
 'leftUpperArm':'upperarm_L','leftLowerArm':'forearm_L','leftHand':'hand_L','rightUpperArm':'upperarm_R','rightLowerArm':'forearm_R','rightHand':'hand_R',
 'leftUpperLeg':'thigh_L','leftLowerLeg':'lowerLeg_L','leftFoot':'foot_L','rightUpperLeg':'thigh_R','rightLowerLeg':'lowerLeg_R','rightFoot':'foot_R'}
for side,suffix in [('left','L'),('right','R')]:
    for source,finger in [(1,'Thumb'),(2,'Index'),(3,'Middle'),(4,'Ring')]:
        parts=['Metacarpal','Proximal','Distal'] if finger=='Thumb' else ['Proximal','Intermediate','Distal']
        for segment,part in enumerate(parts,1):MAPPING[side+finger+part]=f'finger_{source}_{segment}_{suffix}'

def resolve_diffuse(props,materials,raw=RAW,seen=None):
    """Resolve exported UE material overrides and inherited/default diffuse resources."""
    if not props or not props.is_file():return None
    seen=set() if seen is None else seen
    if props in seen:return None
    seen.add(props);text=props.read_text()
    def resource(path):
        if not path.startswith('/Game/'):return None
        candidate=raw/'Game'/(path.removeprefix('/Game/')+'.png')
        return candidate if candidate.is_file() else None
    parameters=dict(re.findall(r'ParameterInfo = \{ Name=([^ }]+) \}\s*ParameterValue = Texture2D\x27([^\x27.]+)\.',text))
    for name in ('tex','diffuse','basecolor','base_color','albedo'):
        candidate=resource(parameters.get(name,''))
        if candidate:return candidate
    # Some face art is entirely emissive over a black diffuse; retain its authored colour artwork.
    if parameters.get('tex','').startswith('/Engine/') and 'ag' in parameters:
        candidate=resource(parameters['ag'])
        if candidate:return candidate
    parent=re.search(r"Parent = \w+'(/Game/[^.]+)\.",text)
    if parent:
        candidate=resolve_diffuse(materials.get(parent.group(1).split('/')[-1]),materials,raw,seen)
        if candidate:return candidate
    mat=props.with_name(props.name.removesuffix('.props.txt')+'.mat')
    if mat.is_file():
        diffuse=re.search(r'^Diffuse=(.+)$',mat.read_text(),re.M)
        if diffuse:
            candidates=list(raw.rglob(diffuse.group(1).strip()+'.png'))
            if len(candidates)==1:return candidates[0]
    # Root material defaults are often exported as TextureValues rather than instance overrides.
    candidates=[]
    for path in re.findall(r"Texture2D'(/Game/[^.]+)\.",text):
        candidate=resource(path)
        if candidate and not any(word in candidate.stem.lower() for word in ('normal','rough','metal','noise','mask','glow','specular')):candidates.append(candidate)
    return candidates[0] if candidates else None

def embed(gltf,output,*,omega=False,generic=False):
    (R/'work/reports').mkdir(parents=True,exist_ok=True)
    g=json.loads(gltf.read_text());assert len(g['buffers'])==1
    uri=g['buffers'][0]['uri'];assert '://' not in uri
    bufpath=(gltf.parent/uri).resolve();bufpath.relative_to(gltf.parent.resolve())
    binary=bytearray(bufpath.read_bytes());binary.extend(b'\0'*((-len(binary))%4))
    image_table={};g['images']=[];g['textures']=[];sources=[]
    def texture(path):
        path=path.resolve();path.relative_to((R/'work').resolve())
        if path in image_table:return image_table[path]
        blob=path.read_bytes();image_dimensions(blob,'image/png')
        offset=len(binary);binary.extend(blob);binary.extend(b'\0'*((-len(binary))%4))
        g['bufferViews'].append({'buffer':0,'byteOffset':offset,'byteLength':len(blob)})
        g['images'].append({'bufferView':len(g['bufferViews'])-1,'mimeType':'image/png'})
        g['textures'].append({'source':len(g['images'])-1})
        index=len(g['textures'])-1;image_table[path]=index;sources.append({'path':path.relative_to(R).as_posix(),'sha256':hashlib.sha256(blob).hexdigest()});return index
    materials={p.stem:p for p in RAW.rglob('*.props.txt')}
    # Path.stem includes '.props'; normalize explicitly.
    materials={p.name.removesuffix('.props.txt'):p for p in RAW.rglob('*.props.txt')}
    for material in g['materials']:
        name=material['name'];props=materials.get(name);image=None;color=[1,1,1,1]
        if props:
            image=resolve_diffuse(props,materials)
        if (omega and name=='Inst_kerfusFace_blue') or (generic and name=='dummy_material_1'):
            image=RAW/'Game/meshes/kerfus/kerfusFaceTest.png';color=[.14,.75,1,1]
        pbr=material.setdefault('pbrMetallicRoughness',{});pbr.update(baseColorFactor=color,metallicFactor=0,roughnessFactor=.8)
        if image:pbr['baseColorTexture']={'index':texture(image)}
        material['doubleSided']=False
        if generic and props:
            settings=props.read_text()
            if 'BlendMode = BLEND_Masked' in settings:
                material['alphaMode']='MASK';material['alphaCutoff']=.3333
                material['doubleSided']='TwoSided = true' in settings
        material['extensions']={'KHR_materials_unlit':{}}
    face_profile=None
    if omega:
        from votv_faces import build
        variants={"neutral":g['textures'][g['materials'][1]['pbrMetallicRoughness']['baseColorTexture']['index']]['source']}
        for expression,path in build().items():variants[expression]=g['textures'][texture(path)]['source']
        face_profile={"material":1,"variants":variants}
    if generic:
        for mesh in g['meshes']:
            mesh['primitives']=[p for p in mesh['primitives'] if g['materials'][p.get('material',0)].get('name','').lower()!='invisible']
            for primitive in mesh['primitives']:
                primitive['attributes']={k:v for k,v in primitive['attributes'].items() if k in ('POSITION','NORMAL','TEXCOORD_0','JOINTS_0','WEIGHTS_0','TANGENT','COLOR_0')}
    g['extensionsUsed']=sorted(set(g.get('extensionsUsed',[])+['KHR_materials_unlit']))
    nodes={n.get('name'):i for i,n in enumerate(g['nodes'])}
    g.setdefault('extras',{})['palPlayerModels']={'humanoid':{label:nodes[name] for label,name in MAPPING.items() if name in nodes},'sourceGame':'Voices of the Void','sourceAsset':gltf.relative_to(RAW).as_posix(),'hipsOrigin':'upperLegMidpoint','rigidBones':{'hips':0.85},'boneThickness':({key:1.18 for key in MAPPING if any(finger in key for finger in ('Thumb','Index','Middle','Ring'))} if not omega and not generic else {})}
    if generic and gltf.stem.lower()=='kerfuromega_maxwellskin':
        g['extras']['palPlayerModels']['influenceRemap']={k:'hips' for k in g['extras']['palPlayerModels']['humanoid']}
        g['extras']['palPlayerModels']['poseProfile']='carton';g['extras']['palPlayerModels']['rigidBones']={'hips':1}
    if generic and gltf.stem.lower() in ('kerfuromega_erieskin','kerfuromega_krampusskin'):
        material,anchor,top=('inst_erieClothes_sk','hips',1.16) if gltf.stem.lower()=='kerfuromega_erieskin' else ('inst_gKrampus1','chest',100)
        g['extras']['palPlayerModels']['rigidRegions']=[{'material':material,'anchor':anchor,'min':[-100,-100,-100],'max':[100,top,100]}]
    if face_profile:g['extras']['palPlayerModels']['faceOverlays']=face_profile
    if not omega and not generic:
        from votv_kel import prepare
        report=prepare(g,binary,RAW)
        (R/'work/reports/kel-preparation.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    if generic and gltf.stem in ('kerfurOmega_argplushSkin','kerfurOmega_keljoySkin'):
        from alpha_cutout import bake
        report=bake(g,binary)
        (R/'work/reports'/('alpha-'+gltf.stem+'.json')).write_text(json.dumps(report,indent=2)+'\n')
    g['buffers']=[{'byteLength':len(binary)}]
    text=json.dumps(g,separators=(',',':'),ensure_ascii=False).encode();text+=b' '*((-len(text))%4)
    glb=struct.pack('<4sII',b'glTF',2,28+len(text)+len(binary))+struct.pack('<II',len(text),0x4e4f534a)+text+struct.pack('<II',len(binary),0x004e4942)+binary
    _,avatar=convert(glb)
    output.parent.mkdir(parents=True,exist_ok=True);output.write_bytes(glb)
    return {'file':str(output),'sha256':hashlib.sha256(glb).hexdigest(),'counts':avatar['counts'],'source':gltf.relative_to(RAW).as_posix(),'textures':sources,'humanoid':g['extras']['palPlayerModels']['humanoid']}
