"""Generate our own tiny skinned GLB, requiring no downloaded character assets."""
from pathlib import Path
import json,struct

def model():
    chunks=[];views=[];accessors=[]
    def attribute(rows,kind,shape,ctype):
        offset=sum(map(len,chunks));data=b''.join(struct.pack('<'+kind*len(row),*row) for row in rows)
        chunks.append(data+b'\0'*((-len(data))%4))
        views.append({'buffer':0,'byteOffset':offset,'byteLength':len(data)})
        accessors.append({'bufferView':len(views)-1,'componentType':ctype,'count':len(rows),'type':shape})
        return len(accessors)-1
    positions=attribute([[-.3,0,0],[.3,0,0],[0,1,0]],'f','VEC3',5126)
    joints=attribute([[0,0,0,0]]*3,'B','VEC4',5121)
    weights=attribute([[1,0,0,0]]*3,'f','VEC4',5126)
    indices=attribute([[0],[1],[2]],'H','SCALAR',5123)
    g={'asset':{'version':'2.0','generator':'PalPlayerModels owned test fixture'},
       'buffers':[{'byteLength':sum(map(len,chunks))}],'bufferViews':views,'accessors':accessors,
       'nodes':[{'name':'hips','children':[1]},{'name':'mesh','mesh':0,'skin':0}],
       'skins':[{'joints':[0]}],'meshes':[{'primitives':[{'attributes':{'POSITION':positions,'JOINTS_0':joints,'WEIGHTS_0':weights},'indices':indices}]}],
       'scenes':[{'nodes':[0]}],'scene':0}
    return g,b''.join(chunks)

def pack(g,binary):
    raw=json.dumps(g,separators=(',',':'),allow_nan=False).encode();raw+=b' '*((-len(raw))%4)
    binary+=b'\0'*((-len(binary))%4)
    return struct.pack('<4sII',b'glTF',2,28+len(raw)+len(binary))+struct.pack('<II',len(raw),0x4e4f534a)+raw+struct.pack('<II',len(binary),0x004e4942)+binary
if __name__=='__main__':
    p=Path(__file__).resolve().parents[1]/'build/fixtures/triangle.glb';p.parent.mkdir(parents=True,exist_ok=True)
    p.write_bytes(pack(*model()));print(p)
