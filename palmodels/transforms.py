"""Column-major affine math for glTF preprocessing, independent of Unreal."""
import math
IDENTITY=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1]
def mul(a,b):return [sum(a[k*4+row]*b[col*4+k] for k in range(4)) for col in range(4) for row in range(4)]
def point(m,p):return [sum(m[k*4+row]*p[k] for k in range(3))+m[12+row] for row in range(3)]
def direction(m,p):
    # Inverse transpose handles nonuniform scales in bind matrices.
    a,b,c=m[0],m[4],m[8];d,e,f=m[1],m[5],m[9];g,h,i=m[2],m[6],m[10]
    determinant=a*(e*i-f*h)-b*(d*i-f*g)+c*(d*h-e*g)
    if abs(determinant)<1e-12:raise ValueError('Singular bind transform')
    cof=[(e*i-f*h),(f*g-d*i),(d*h-e*g),(c*h-b*i),(a*i-c*g),(b*g-a*h),(b*f-c*e),(c*d-a*f),(a*e-b*d)]
    out=[sum(cof[row*3+k]*p[k] for k in range(3))/determinant for row in range(3)]
    length=math.sqrt(sum(v*v for v in out))
    return [v/length for v in out] if length>1e-12 else [0,0,1]
def trs(node):
    if 'matrix' in node:return node['matrix'][:]
    x,y,z,w=node.get('rotation',[0,0,0,1]);norm=math.sqrt(x*x+y*y+z*z+w*w)
    if norm<1e-12:raise ValueError('Zero quaternion')
    x,y,z,w=[v/norm for v in (x,y,z,w)];sx,sy,sz=node.get('scale',[1,1,1]);tx,ty,tz=node.get('translation',[0,0,0])
    return [(1-2*(y*y+z*z))*sx,2*(x*y+z*w)*sx,2*(x*z-y*w)*sx,0,
            2*(x*y-z*w)*sy,(1-2*(x*x+z*z))*sy,2*(y*z+x*w)*sy,0,
            2*(x*z+y*w)*sz,2*(y*z-x*w)*sz,(1-2*(x*x+y*y))*sz,0,tx,ty,tz,1]
def globals_for(nodes):
    parents={c:i for i,n in enumerate(nodes) for c in n.get('children',[])};result={}
    for index in range(len(nodes)):
        stack=[];current=index
        while current not in result:
            stack.append(current)
            if current not in parents:break
            current=parents[current]
        for current in reversed(stack):result[current]=mul(result[parents[current]],trs(nodes[current])) if current in parents else trs(nodes[current])
    return result,parents

def unreal(p,vrm0=False,units=100):
    # Mirror handedness. VRM 0 avatars conventionally face the opposite Z direction.
    return [p[2]*units,-p[0]*units,p[1]*units] if vrm0 else [-p[2]*units,p[0]*units,p[1]*units]
