"""Bounded GLB/VRM ingestion to the experimental, engine-neutral PPM v1 format.
No Unreal code, external resource fetching, archive extraction or native loaders.
"""
from __future__ import annotations
import hashlib, json, math, struct, zipfile
from pathlib import Path

MAX_SOURCE = 64 * 1024 * 1024
MAX_JSON = 8 * 1024 * 1024
MAX_GEOMETRY = 64 * 1024 * 1024
MAX_TRIANGLES = 100_000
MAX_VERTICES = 300_000
MAX_NODES = 4096
MAX_BONES = 256
MAX_MORPHS = 64
MAX_IMAGE_BYTES = 32 * 1024 * 1024
MAX_DECODED_TEXTURES = 128 * 1024 * 1024
COMPONENTS = {5120: ('b',1), 5121: ('B',1), 5122: ('h',2), 5123: ('H',2), 5125: ('I',4), 5126: ('f',4)}
WIDTHS = {'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4,'MAT4':16}
class ImportFailure(ValueError): pass

def require(condition, message):
    if not condition: raise ImportFailure(message)

def integer(value, low, high, name):
    require(type(value) is int and low <= value <= high, f'Invalid {name}')
    return value

def index(items, value, name): return items[integer(value,0,len(items)-1,name)]

def finite_vector(value, size, name):
    require(isinstance(value,list) and len(value)==size, f'Invalid {name}')
    require(all(type(x) in (int,float) and math.isfinite(x) and abs(x) < 1e15 for x in value), f'Nonfinite or extreme {name}')
    return value

def canonical(value): return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')

def strict_json(raw):
    def pairs(values):
        result={}
        for k,v in values:
            require(k not in result, 'Duplicate JSON key')
            result[k]=v
        return result
    try:
        value=json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda x: (_ for _ in ()).throw(ImportFailure('Nonfinite JSON')))
    except (ValueError,UnicodeError,RecursionError) as e: raise ImportFailure(f'Invalid GLB JSON: {e}') from e
    stack=[(value,0)]; count=0
    while stack:
        item,depth=stack.pop();count+=1
        require(depth<=64 and count<=500_000,'JSON complexity limit exceeded')
        if isinstance(item,dict): stack.extend((v,depth+1) for v in item.values())
        elif isinstance(item,list): stack.extend((v,depth+1) for v in item)
        elif isinstance(item,float):require(math.isfinite(item),'Nonfinite JSON number')
    require(isinstance(value,dict),'GLB JSON root must be an object')
    return value

class Document:
    def __init__(self, raw):
        require(20 <= len(raw) <= MAX_SOURCE,'GLB size outside policy')
        magic,version,total=struct.unpack_from('<4sII',raw)
        require(magic==b'glTF' and version==2 and total==len(raw),'Invalid GLB header/version/length')
        offset=12;chunks=[]
        while offset<len(raw):
            require(offset+8<=len(raw),'Truncated GLB chunk header')
            size,kind=struct.unpack_from('<II',raw,offset);offset+=8
            require(size%4==0 and size<=len(raw)-offset,'Truncated or unaligned GLB chunk')
            chunks.append((kind,raw[offset:offset+size]));offset+=size
        require(len(chunks)==2 and chunks[0][0]==0x4e4f534a and chunks[1][0]==0x004e4942,'Expected exactly JSON and BIN chunks')
        require(len(chunks[0][1])<=MAX_JSON,'JSON chunk too large')
        self.data=strict_json(chunks[0][1]);self.binary=chunks[1][1]
        require(self.data.get('asset',{}).get('version')=='2.0','Expected glTF 2.0')
        allowed={'VRM','VRMC_vrm','VRMC_materials_mtoon','VRMC_springBone','KHR_materials_unlit'}
        require(set(self.data.get('extensionsRequired',[]))<=allowed,'Unsupported required glTF extension')
        buffers=self.data.get('buffers',[])
        require(len(buffers)==1 and 'uri' not in buffers[0],'Only embedded single-buffer GLB is supported')
        self.length=integer(buffers[0].get('byteLength'),0,len(self.binary),'buffer length')
        require(len(self.binary)-self.length<=3,'Unexpected BIN padding')
        for view in self.data.get('bufferViews',[]): self.view_data(view)
        for image in self.data.get('images',[]):require('uri' not in image,'External/data URI images are unsupported')
        self.nodes=self.data.get('nodes',[])
        require(len(self.nodes)<=MAX_NODES,'Too many nodes')
        parents={}
        for i,node in enumerate(self.nodes):
            require(not ('matrix' in node and any(k in node for k in ('translation','rotation','scale'))),'Node mixes matrix and TRS')
            for key,size in [('matrix',16),('translation',3),('rotation',4),('scale',3)]:
                if key in node:finite_vector(node[key],size,'node '+key)
            for child in node.get('children',[]):
                index(self.nodes,child,'child node');require(child not in parents,'Node has multiple parents')
                parents[child]=i
        # Iterative parent walk bounds cycles without Python recursion.
        for i in range(len(self.nodes)):
            seen=set();current=i
            while current in parents:
                require(current not in seen,'Cyclic node hierarchy');seen.add(current);current=parents[current]
        self.parents=parents
    def view_data(self,view):
        require(view.get('buffer',0)==0 and 'extensions' not in view,'Unsupported buffer view')
        start=integer(view.get('byteOffset',0),0,self.length,'buffer view offset')
        length=integer(view.get('byteLength'),0,self.length-start,'buffer view length')
        return self.binary[start:start+length]
    def accessor(self, number, shape=None):
        a=index(self.data.get('accessors',[]),number,'accessor')
        require('sparse' not in a and 'bufferView' in a,'Sparse/implicit accessors are not supported')
        require(a.get('componentType') in COMPONENTS and a.get('type') in WIDTHS,'Unsupported accessor encoding')
        if shape:require(a['type']==shape,'Unexpected accessor shape')
        count=integer(a.get('count'),1,MAX_VERTICES,'accessor count')
        width=WIDTHS[a['type']];fmt,size=COMPONENTS[a['componentType']];packed=width*size
        view=index(self.data.get('bufferViews',[]),a['bufferView'],'buffer view')
        data=self.view_data(view);start=integer(a.get('byteOffset',0),0,len(data),'accessor offset')
        stride=integer(view.get('byteStride',packed),packed,252,'accessor stride')
        require(stride%size==0 and start%size==0 and (view.get('byteOffset',0)+start)%size==0,'Unaligned accessor')
        require(start+(count-1)*stride+packed<=len(data),'Accessor exceeds buffer view')
        require(count*packed<=MAX_GEOMETRY,'Accessor exceeds memory policy')
        normalized=a.get('normalized',False)
        require(type(normalized) is bool,'Invalid normalization flag')
        require(not normalized or a['componentType'] in (5120,5121,5122,5123),'Invalid normalized component type')
        values=[]
        for i in range(count):
            row=list(struct.unpack_from('<'+fmt*width,data,start+i*stride))
            if normalized:
                maximum={5120:127,5121:255,5122:32767,5123:65535}[a['componentType']]
                row=[max(-1,x/maximum) for x in row]
            require(all(math.isfinite(x) and abs(x)<1e15 for x in row),'Nonfinite or extreme accessor value')
            values.append(row)
        return values,a

def image_dimensions(blob,mime):
    if mime=='image/png':
        require(len(blob)>=33 and blob[:8]==b'\x89PNG\r\n\x1a\n' and blob[8:16]==b'\0\0\0\rIHDR','Invalid PNG header')
        width,height=struct.unpack_from('>II',blob,16)
    elif mime=='image/jpeg':
        require(blob[:2]==b'\xff\xd8','Invalid JPEG header');offset=2;width=height=0
        while offset<len(blob):
            require(blob[offset]==255,'Invalid JPEG marker');offset+=1
            while offset<len(blob) and blob[offset]==255:offset+=1
            require(offset<len(blob),'Truncated JPEG marker');marker=blob[offset];offset+=1
            if marker in (0xda,0xd9):break
            if marker in (0x01,*range(0xd0,0xd8)):continue
            require(offset+2<=len(blob),'Truncated JPEG segment')
            size=struct.unpack_from('>H',blob,offset)[0]
            require(size>=2 and offset+size<=len(blob),'Invalid JPEG segment length')
            if marker in (0xc0,0xc1,0xc2):
                require(size>=8,'Invalid JPEG frame');height,width=struct.unpack_from('>HH',blob,offset+3);break
            offset+=size
    else:raise ImportFailure('Only embedded PNG/JPEG textures are supported')
    require(0<width<=2048 and 0<height<=2048,'Texture dimensions exceed policy')
    return width,height

def convert(raw):
    d=Document(raw);g=d.data;geometry=bytearray();triangles=vertices=0
    def emit(rows,kind):
        width=len(rows[0]) if rows else 1;offset=len(geometry)
        size=struct.calcsize('<'+kind*width)*len(rows)
        require(len(geometry)+size<=MAX_GEOMETRY,'Geometry budget exceeded')
        for row in rows:geometry.extend(struct.pack('<'+kind*width,*row))
        return {'offset':offset,'count':len(rows),'width':width,'component':{'f':'float32','I':'uint32','H':'uint16'}[kind]}
    skins=[]
    for skin in g.get('skins',[]):
        joints=skin.get('joints',[])
        require(0<len(joints)<=MAX_BONES and len(set(joints))==len(joints),'Invalid skin joint list')
        for j in joints:index(d.nodes,j,'skin joint')
        record={'joints':joints}
        if 'skeleton' in skin:index(d.nodes,skin['skeleton'],'skin skeleton');record['skeleton']=skin['skeleton']
        if 'inverseBindMatrices' in skin:
            rows,a=d.accessor(skin['inverseBindMatrices'],'MAT4')
            require(a['componentType']==5126 and not a.get('normalized',False) and len(rows)==len(joints),'Invalid inverse bind matrices')
            record['inverseBindMatrices']=emit(rows,'f')
        skins.append(record)
    require(skins,'A skinned character is required')
    primitives=[];mesh_primitive_indices={}
    for mi,mesh in enumerate(g.get('meshes',[])):
        mesh_primitive_indices[mi]=[]
        for p in mesh.get('primitives',[]):
            require(p.get('mode',4)==4,'Only triangle primitives are supported')
            require(not p.get('extensions'),'Compressed/extended mesh primitives are unsupported')
            attrs=p.get('attributes',{})
            require({'POSITION','JOINTS_0','WEIGHTS_0'}<=set(attrs),'Missing position or skin attributes')
            require(set(attrs)<= {'POSITION','NORMAL','TEXCOORD_0','JOINTS_0','WEIGHTS_0','TANGENT','COLOR_0'},'Unsupported vertex attribute')
            positions,a=d.accessor(attrs['POSITION'],'VEC3')
            require(a['componentType']==5126 and not a.get('normalized',False),'Positions must be float32')
            n=len(positions);vertices+=n;require(vertices<=MAX_VERTICES,'Vertex budget exceeded')
            record={'mesh':mi,'attributes':{'POSITION':emit(positions,'f')}}
            joint_rows=[]
            for name,shape in [('NORMAL','VEC3'),('TEXCOORD_0','VEC2'),('JOINTS_0','VEC4'),('WEIGHTS_0','VEC4'),('TANGENT','VEC4'),('COLOR_0',None)]:
                if name not in attrs:continue
                rows,a=d.accessor(attrs[name],shape);require(len(rows)==n,'Attribute counts disagree')
                if name=='JOINTS_0':
                    require(a['componentType'] in (5121,5123) and not a.get('normalized',False),'Invalid joint encoding')
                    joint_rows=rows
                elif name=='WEIGHTS_0':
                    require(a['componentType']==5126 or (a['componentType'] in (5121,5123) and a.get('normalized',False)),'Invalid weight encoding')
                    for row in rows:
                        require(all(x>=0 for x in row) and sum(row)>1e-8,'Invalid skin weights')
                        total=sum(row);row[:]=[x/total for x in row]
                elif name in ('NORMAL','TANGENT'):require(a['componentType']==5126 and not a.get('normalized',False),'Normals/tangents must be float32')
                elif name=='COLOR_0':require(a['type'] in ('VEC3','VEC4') and (a['componentType']==5126 or (a['componentType'] in (5121,5123) and a.get('normalized',False))),'Invalid vertex color encoding')
                record['attributes'][name]=emit(rows,'H' if name=='JOINTS_0' else 'f')
            if 'indices' in p:
                indices,a=d.accessor(p['indices'],'SCALAR')
                require(a['componentType'] in (5121,5123,5125) and not a.get('normalized',False),'Invalid indices')
            else:indices=[[i] for i in range(n)]
            require(len(indices)%3==0 and all(0<=row[0]<n for row in indices),'Invalid triangle indices')
            triangles+=len(indices)//3;require(triangles<=MAX_TRIANGLES,'Triangle budget exceeded')
            record['indices']=emit(indices,'I')
            targets=p.get('targets',[]);require(len(targets)<=MAX_MORPHS,'Morph target count exceeds policy')
            record['morphTargets']=[]
            for morph in targets:
                require(bool(morph) and set(morph)<= {'POSITION','NORMAL','TANGENT'},'Unsupported morph target')
                delta={}
                for name,number in morph.items():
                    rows,a=d.accessor(number,'VEC3')
                    require(a['componentType']==5126 and not a.get('normalized',False) and len(rows)==n,'Invalid morph target data')
                    delta[name]=emit(rows,'f')
                record['morphTargets'].append(delta)
            if 'weights' in mesh:
                finite_vector(mesh['weights'],len(targets),'mesh morph weights')
                record['morphWeights']=mesh['weights']
            record['maxJointIndex']=max(max(row) for row in joint_rows)
            if 'material' in p:
                index(g.get('materials',[]),p['material'],'material');record['material']=p['material']
            mesh_primitive_indices[mi].append(len(primitives));primitives.append(record)
    require(primitives,'No renderable primitives')
    instances=[]
    for ni,node in enumerate(d.nodes):
        if 'mesh' not in node:continue
        index(g.get('meshes',[]),node['mesh'],'node mesh')
        skin=index(skins,node.get('skin'),'node skin')
        if 'weights' in node:
            for pi in mesh_primitive_indices[node['mesh']]:finite_vector(node['weights'],len(primitives[pi]['morphTargets']),'node morph weights')
        for pi in mesh_primitive_indices[node['mesh']]:
            require(primitives[pi]['maxJointIndex']<len(skin['joints']),'Joint index exceeds skin')
            instances.append({'node':ni,'skin':node['skin'],'primitive':pi})
    require(instances,'No skinned mesh instances')
    materials=g.get('materials',[]);require(len(materials)<=32,'Too many materials')
    for m in materials:
        pbr=m.get('pbrMetallicRoughness',{})
        finite_vector(pbr.get('baseColorFactor',[1,1,1,1]),4,'base color')
        for key in ('baseColorTexture','metallicRoughnessTexture'):
            if key in pbr:index(g.get('textures',[]),pbr[key].get('index'),'material texture')
        for key in ('normalTexture','occlusionTexture','emissiveTexture'):
            if key in m:index(g.get('textures',[]),m[key].get('index'),'material texture')
    images=[];assets={};decoded=0;encoded=0
    for i,image in enumerate(g.get('images',[])):
        blob=d.view_data(index(g.get('bufferViews',[]),image.get('bufferView'),'image buffer view'))
        mime=image.get('mimeType');width,height=image_dimensions(blob,mime)
        decoded+=width*height*4;encoded+=len(blob)
        require(decoded<=MAX_DECODED_TEXTURES and encoded<=MAX_IMAGE_BYTES,'Texture memory budget exceeded')
        name=f'images/{i}.'+('png' if mime=='image/png' else 'jpg');assets[name]=blob
        images.append({'path':name,'mimeType':mime,'width':width,'height':height})
    for texture in g.get('textures',[]):
        index(images,texture.get('source'),'texture image')
        if 'sampler' in texture:index(g.get('samplers',[]),texture['sampler'],'texture sampler')
    extensions=g.get('extensions',{});humanoid={};version='gltf2'
    if 'VRMC_vrm' in extensions:
        version='vrm1';vrm=extensions['VRMC_vrm']
        require(vrm.get('specVersion')=='1.0','Unsupported VRM 1 spec version')
        humanoid={k:v.get('node') for k,v in vrm.get('humanoid',{}).get('humanBones',{}).items()}
    elif 'VRM' in extensions:
        version='vrm0';vrm=extensions['VRM']
        for bone in vrm.get('humanoid',{}).get('humanBones',[]):
            require(bone.get('bone') not in humanoid,'Duplicate humanoid bone');humanoid[bone.get('bone')]=bone.get('node')
    if not humanoid:
        humanoid=g.get('extras',{}).get('palPlayerModels',{}).get('humanoid',{})
    for bone,node in humanoid.items():
        require(isinstance(bone,str) and len(bone)<=80,'Invalid humanoid bone name');index(d.nodes,node,'humanoid node')
    nodes=[{k:v for k,v in node.items() if k in ('name','children','translation','rotation','scale','matrix','weights')} for node in d.nodes]
    face=g.get('extras',{}).get('palPlayerModels',{}).get('faceOverlays')
    if face is not None:
        profiles=face if isinstance(face,list) else [face]
        require(0<len(profiles)<=4,'Too many face overlay profiles')
        seen_materials=set()
        for profile in profiles:
            require(isinstance(profile,dict),'Invalid face overlay profile')
            index(materials,profile.get('material'),'face material')
            require(profile['material'] not in seen_materials,'Duplicate face material');seen_materials.add(profile['material'])
            variants=profile.get('variants',{})
            require(isinstance(variants,dict) and 0<len(variants)<=24 and 'neutral'in variants,'Invalid face expression variants')
            for name,image in variants.items():
                require(name in ('neutral','blink','happy','angry','sad','sleep','pain','talk','talk2','blink_happy','blink_angry','blink_sad','blink_pain','blink_talk','talk_happy','talk_angry','talk_sad','talk_pain','blink_talk_happy','blink_talk_angry','blink_talk_sad','blink_talk_pain','halfclose','talk_halfclose','blink_talk_halfclose'),'Unsupported face expression')
                index(images,image,'face expression image')
    avatar={'schemaVersion':1,'coordinates':'gltf-right-handed-y-up-meters','sourceType':version,
            'nodes':nodes,'skins':skins,'primitives':primitives,'instances':instances,'humanoid':humanoid,
            'materials':materials,'images':images,'textures':g.get('textures',[]),'samplers':g.get('samplers',[]),
            'vrmMetadata':{k:v for k,v in extensions.items() if k in ('VRM','VRMC_vrm','VRMC_springBone')},
            'sourceProfile':{'rigidRegions':g.get('extras',{}).get('palPlayerModels',{}).get('rigidRegions',[]),'influenceRemap':g.get('extras',{}).get('palPlayerModels',{}).get('influenceRemap',{}),'poseProfile':g.get('extras',{}).get('palPlayerModels',{}).get('poseProfile','humanoid'),'boneOrigins':g.get('extras',{}).get('palPlayerModels',{}).get('boneOrigins',{}),'hipsOrigin':g.get('extras',{}).get('palPlayerModels',{}).get('hipsOrigin'),'faceOverlays':face,'rigidBones':g.get('extras',{}).get('palPlayerModels',{}).get('rigidBones',{}),'boneThickness':g.get('extras',{}).get('palPlayerModels',{}).get('boneThickness',{})},
            'features':{'morphTargets':any(p['morphTargets'] for p in primitives),'springSimulation':False,'retargeted':False},
            'counts':{'vertices':vertices,'triangles':triangles,'bones':sum(len(s['joints']) for s in skins)}}
    assets['avatar.json']=canonical(avatar);assets['geometry.bin']=bytes(geometry)
    return assets,avatar

def write_package(source:Path,destination:Path,*,allow_sharing=False):
    require(source.suffix.lower() in ('.vrm','.glb'),'Use a self-contained VRM or GLB file')
    require(source.stat().st_size<=MAX_SOURCE,'Source exceeds size policy')
    raw=source.read_bytes()
    try:assets,avatar=convert(raw)
    except (KeyError,TypeError,IndexError,struct.error,OverflowError) as e:raise ImportFailure(f'Malformed model: {e}') from e
    manifest={'schemaVersion':1,'generator':'palmodels/0.1.0','sourceSha256':hashlib.sha256(raw).hexdigest(),
              'allowSharing':bool(allow_sharing),'files':{name:{'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()} for name,data in sorted(assets.items())}}
    assets['manifest.json']=canonical(manifest)
    destination.parent.mkdir(parents=True,exist_ok=True)
    # Exclusive creation prevents accidental replacement of an existing model.
    with destination.open('xb') as output:
        try:
            with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_STORED) as archive:
                for name,data in sorted(assets.items()):
                    info=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0));info.compress_type=zipfile.ZIP_STORED
                    archive.writestr(info,data)
        except BaseException:
            output.close();destination.unlink(missing_ok=True);raise
    return {'path':str(destination),'sha256':hashlib.sha256(destination.read_bytes()).hexdigest(),'sourceType':avatar['sourceType'],**avatar['counts']}
