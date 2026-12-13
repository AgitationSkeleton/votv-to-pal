"""Kel-specific preparation: rigid face, coat occlusion, and separate glasses frame.
Coordinates refer to the recorded a09b_0004 exports; original raw exports are untouched.
"""
from pathlib import Path
import copy,json,struct
from palmodels.importer import Document,canonical
from palmodels.transforms import globals_for,point

def glb(g,binary):
    text=canonical(g);text+=b' '*((-len(text))%4);binary=bytes(binary);binary+=b'\0'*((-len(binary))%4)
    return struct.pack('<4sII',b'glTF',2,28+len(text)+len(binary))+struct.pack('<II',len(text),0x4e4f534a)+text+struct.pack('<II',len(binary),0x004e4942)+binary

def read_export(path):
    g=json.loads(path.read_text());binary=(path.parent/g['buffers'][0]['uri']).read_bytes()
    g['buffers']=[{'byteLength':len(binary)}];return Document(glb(g,binary))

def hip_width(point,normal):
    """Smooth Kel-only lateral shape correction; inverse-Jacobian normal transform."""
    x,y,z=point
    if y<=.65 or y>=1.30:return list(point),list(normal)
    if y<.90:
        t=(y-.65)/.25;blend=t*t*(3-2*t);slope=6*t*(1-t)/.25
    elif y<=1.10:blend=1;slope=0
    else:
        t=(1.30-y)/.20;blend=t*t*(3-2*t);slope=-6*t*(1-t)/.20
    scale=1-.25*blend;derivative=-.25*slope
    nx,ny,nz=normal;adjusted=[nx/scale,ny-x*derivative*nx/scale,nz]
    length=sum(v*v for v in adjusted)**.5
    return [x*scale,y,z],[v/length for v in adjusted] if length else [0,1,0]

def prepare(g,binary,raw_root):
    g['buffers']=[{'byteLength':len(binary)}];doc=Document(glb(g,binary))
    profile=g['extras']['palPlayerModels'];world,_=globals_for(g['nodes'])
    semantic=profile['humanoid']
    left=point(world[semantic['leftUpperLeg']],[0,0,0]);right=point(world[semantic['rightUpperLeg']],[0,0,0])
    hip=[(a+b)/2 for a,b in zip(left,right)];chest=point(world[semantic['chest']],[0,0,0])
    # Recorded Pal reference heights: pelvis 95.03085, spine_01 99.32204, spine_02 112.55458 cm.
    fraction=(99.322040606429-95.030853271484)/(112.55458435593-95.030853271484)
    waist=[hip[k]+fraction*(chest[k]-hip[k]) for k in range(3)]
    profile['boneOrigins']={'spine':waist}
    original_waist=point(world[semantic['spine']],[0,0,0])
    head_node=g['extras']['palPlayerModels']['humanoid']['head'];head_joint=g['skins'][0]['joints'].index(head_node)
    head_joints={i for i,node in enumerate(g['skins'][0]['joints']) if g['nodes'][node].get('name') in ('head','neck')}
    def emit(rows,kind,shape,component):
        blob=b''.join(struct.pack('<'+kind*len(row),*row) for row in rows);offset=len(binary)
        binary.extend(blob);binary.extend(b'\0'*((-len(binary))%4))
        g['bufferViews'].append({'buffer':0,'byteOffset':offset,'byteLength':len(blob)})
        g['accessors'].append({'bufferView':len(g['bufferViews'])-1,'componentType':component,'count':len(rows),'type':shape})
        return len(g['accessors'])-1
    source_skin_positions=None;removed=0;rigid=0
    for primitive in g['meshes'][0]['primitives']:
        positions,_=doc.accessor(primitive['attributes']['POSITION'],'VEC3')
        joints,_=doc.accessor(primitive['attributes']['JOINTS_0'],'VEC4');weights,_=doc.accessor(primitive['attributes']['WEIGHTS_0'],'VEC4')
        material=primitive.get('material',0)
        normals,_=doc.accessor(primitive['attributes']['NORMAL'],'VEC3')
        corrected=[hip_width(p,n) for p,n in zip(positions,normals)]
        primitive['attributes']['POSITION']=emit([p for p,n in corrected],'f','VEC3',5126)
        primitive['attributes']['NORMAL']=emit([n for p,n in corrected],'f','VEC3',5126)
        for i,(x,y,z) in enumerate(positions):
            head_weight=sum(w for joint,w in zip(joints[i],weights[i]) if joint in head_joints)
            if material!=1 and head_weight>.5 and ((material==0 and abs(x)<.145 and y>1.48) or (material!=0 and abs(x)<.25 and y>1.60)):
                joints[i]=[head_joint,0,0,0];weights[i]=[1,0,0,0];rigid+=1
        primitive['attributes']['JOINTS_0']=emit(joints,'H','VEC4',5123)
        primitive['attributes']['WEIGHTS_0']=emit(weights,'f','VEC4',5126)
        if material==0:
            source_skin_positions=positions;indices,_=doc.accessor(primitive['indices'],'SCALAR');kept=[]
            for i in range(0,len(indices),3):
                triangle=[row[0] for row in indices[i:i+3]]
                center=[sum(positions[index][k] for index in triangle)/3 for k in range(3)]
                if .15<abs(center[0])<.35 and 1.43<center[1]<1.65:removed+=1
                else:kept.extend([[index] for index in triangle])
            primitive['indices']=emit(kept,'I','SCALAR',5125)
    reference=read_export(raw_root/'Game/meshes/kel/4/kel3Pose_stand.gltf')
    ref_skin,_=reference.accessor(reference.data['meshes'][0]['primitives'][0]['attributes']['POSITION'],'VEC3')
    glasses=read_export(raw_root/'Game/meshes/kel/4/glasses.gltf')
    lens=glasses.data['meshes'][0]['primitives'][1];local_lens,_=glasses.accessor(lens['attributes']['POSITION'],'VEC3')
    target_lens=reference.data['meshes'][0]['primitives'][2];stand_lens,_=reference.accessor(target_lens['attributes']['POSITION'],'VEC3')
    source_head=[p for p in source_skin_positions if abs(p[0])<.145 and p[1]>1.48]
    ref_head=[p for p in ref_skin if abs(p[0])<.145 and p[1]>1.4]
    delta=[0,max(p[1] for p in source_head)-max(p[1] for p in ref_head),max(p[2] for p in source_head)-max(p[2] for p in ref_head)]
    offset=[sum(p[k] for p in stand_lens)/len(stand_lens)-sum(p[k] for p in local_lens)/len(local_lens)+delta[k] for k in range(3)]
    frame=glasses.data['meshes'][0]['primitives'][0];p,_=glasses.accessor(frame['attributes']['POSITION'],'VEC3');n,_=glasses.accessor(frame['attributes']['NORMAL'],'VEC3');uv,_=glasses.accessor(frame['attributes']['TEXCOORD_0'],'VEC2');tri,_=glasses.accessor(frame['indices'],'SCALAR')
    positions=[[point[k]+offset[k] for k in range(3)] for point in p]
    attributes={'POSITION':emit(positions,'f','VEC3',5126),'NORMAL':emit(n,'f','VEC3',5126),'TEXCOORD_0':emit(uv,'f','VEC2',5126),
                'JOINTS_0':emit([[head_joint,0,0,0]]*len(p),'H','VEC4',5123),'WEIGHTS_0':emit([[1,0,0,0]]*len(p),'f','VEC4',5126)}
    g['meshes'][0]['primitives'].append({'attributes':attributes,'indices':emit(tri,'I','SCALAR',5125),'material':2})
    return {'hipWidthScale':.75,'hipWidthHeightBand':[.65,.90,1.10,1.30],'waistOriginOriginal':original_waist,'waistOriginCorrected':waist,'waistFraction':fraction,'rigidHeadVertices':rigid,'hiddenArmTrianglesRemoved':removed,'glassesFrameVertices':len(p),'glassesOffset':offset,'glassLenses':'raw reference retained; transparent lenses omitted by opaque preview renderer'}
