"""Bake binary texture alpha into mesh geometry for the opaque runtime backend."""
import io,math,struct
from PIL import Image
from palmodels.importer import Document,require
from votv_kel import glb

def rectangles(alpha,cutoff):
    width,height=alpha.size;pixels=alpha.load();active={};output=[]
    for y in range(height):
        runs=[];x=0
        while x<width:
            if pixels[x,y]<cutoff:x+=1;continue
            start=x
            while x<width and pixels[x,y]>=cutoff:x+=1
            runs.append((start,x))
        next_active={}
        for run in runs:next_active[run]=active.pop(run,(run[0],y,run[1],y+1))[:3]+(y+1,)
        output.extend(active.values());active=next_active
    output.extend(active.values());return [(a/width,b/height,c/width,d/height)for a,b,c,d in output]

def clip(poly,axis,bound,greater):
    result=[]
    for a,b in zip(poly,poly[1:]+poly[:1]):
        inside_a=a[axis]>=bound-1e-10 if greater else a[axis]<=bound+1e-10
        inside_b=b[axis]>=bound-1e-10 if greater else b[axis]<=bound+1e-10
        if inside_a:result.append(a)
        if inside_a!=inside_b:
            t=(bound-a[axis])/(b[axis]-a[axis]);result.append(tuple(a[k]+t*(b[k]-a[k])for k in range(5)))
    return result

def bake(g,binary):
    g['buffers']=[{'byteLength':len(binary)}];doc=Document(glb(g,binary));report=[]
    def emit(rows,component,kind,shape):
        blob=b''.join(struct.pack('<'+kind*len(row),*row)for row in rows);offset=len(binary);binary.extend(blob);binary.extend(b'\0'*((-len(binary))%4));g['bufferViews'].append({'buffer':0,'byteOffset':offset,'byteLength':len(blob)});g['accessors'].append({'bufferView':len(g['bufferViews'])-1,'componentType':component,'count':len(rows),'type':shape});return len(g['accessors'])-1
    masks={}
    for mi,material in enumerate(g['materials']):
        if material.get('alphaMode')!='MASK':continue
        texture=material.get('pbrMetallicRoughness',{}).get('baseColorTexture')
        if not texture:continue
        image=g['images'][g['textures'][texture['index']]['source']];view=g['bufferViews'][image['bufferView']];start=view.get('byteOffset',0)
        with Image.open(io.BytesIO(bytes(binary[start:start+view['byteLength']])))as im:
            alpha=im.convert('RGBA').getchannel('A');cutoff=math.ceil(material.get('alphaCutoff',.3333)*255)
            if alpha.getextrema()==(255,255):continue
            masks[mi]=rectangles(alpha,cutoff)
    for mesh in g['meshes']:
        for prim in mesh['primitives']:
            mi=prim.get('material',0)
            if mi not in masks:continue
            attrs={key:doc.accessor(value)[0] for key,value in prim['attributes'].items()};uv=attrs['TEXCOORD_0'];triangles=[x[0]for x in doc.accessor(prim['indices'])[0]];output={key:[]for key in attrs};indices=[];lookup={}
            def vertex(face,bary):
                values={}
                for key,rows in attrs.items():
                    if key=='JOINTS_0' or key=='WEIGHTS_0':continue
                    values[key]=[sum(rows[face[j]][k]*bary[j]for j in range(3))for k in range(len(rows[0]))]
                    if key=='NORMAL':
                        length=sum(v*v for v in values[key])**.5
                        if length:values[key]=[v/length for v in values[key]]
                influence={}
                for j,index in enumerate(face):
                    for bone,weight in zip(attrs['JOINTS_0'][index],attrs['WEIGHTS_0'][index]):influence[bone]=influence.get(bone,0)+weight*bary[j]
                chosen=sorted(influence.items(),key=lambda pair:-pair[1])[:4];total=sum(v for k,v in chosen);chosen += [(0,0)]*(4-len(chosen));values['JOINTS_0']=[int(k)for k,v in chosen];values['WEIGHTS_0']=[v/total for k,v in chosen]
                key=tuple((k,tuple(round(v,8)for v in values[k]))for k in sorted(values))
                if key not in lookup:
                    lookup[key]=len(output['POSITION'])
                    for k in output:output[k].append(values[k])
                return lookup[key]
            for i in range(0,len(triangles),3):
                face=triangles[i:i+3];points=[uv[index]for index in face];lo=[min(p[k]for p in points)for k in (0,1)];hi=[max(p[k]for p in points)for k in (0,1)]
                area=(points[1][0]-points[0][0])*(points[2][1]-points[0][1])-(points[1][1]-points[0][1])*(points[2][0]-points[0][0])
                if abs(area)<1e-12:
                    u=(sum(p[0]for p in points)/3)%1;v=(sum(p[1]for p in points)/3)%1
                    if any(x0<=u<x1 and y0<=v<y1 for x0,y0,x1,y1 in masks[mi]):
                        indices.extend(vertex(face,tuple(1 if j==k else 0 for j in range(3)))for k in range(3))
                    continue
                require(hi[0]-lo[0]<=4 and hi[1]-lo[1]<=4,'Alpha UV tile span exceeds bake budget')
                for tile_y in range(math.floor(lo[1]),math.floor(hi[1])+1):
                    for tile_x in range(math.floor(lo[0]),math.floor(hi[0])+1):
                        for x0,y0,x1,y1 in masks[mi]:
                            x0+=tile_x;x1+=tile_x;y0+=tile_y;y1+=tile_y
                            if x1<lo[0]or x0>hi[0]or y1<lo[1]or y0>hi[1]:continue
                            poly=[(points[j][0],points[j][1],1 if j==0 else 0,1 if j==1 else 0,1 if j==2 else 0)for j in range(3)]
                            for axis,bound,greater in [(0,x0,True),(0,x1,False),(1,y0,True),(1,y1,False)]:
                                if poly:poly=clip(poly,axis,bound,greater)
                            for j in range(1,len(poly)-1):
                                a,b,c=poly[0],poly[j],poly[j+1]
                                if abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))<1e-12:continue
                                indices.extend(vertex(face,p[2:])for p in (a,b,c))
                require(len(output['POSITION'])<=18000,'Alpha cutout geometry exceeds preview budget')
            require(indices,'Alpha bake removed all material geometry')
            prim['attributes']={key:emit(rows,5123 if key=='JOINTS_0' else 5126,'H'if key=='JOINTS_0'else'f','VEC'+str(len(rows[0])))for key,rows in output.items()};prim['indices']=emit([[i]for i in indices],5125,'I','SCALAR');report.append({'material':g['materials'][mi].get('name'),'vertices':len(output['POSITION']),'triangles':len(indices)//3})
    g['buffers'][0]['byteLength']=len(binary);return report
