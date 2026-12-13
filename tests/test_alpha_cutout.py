import io,struct,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from PIL import Image
from alpha_cutout import bake,rectangles
from tools.fixture import model
from tools.votv_kel import glb
from palmodels.importer import Document,convert
class AlphaCutoutTests(unittest.TestCase):
 def test_rectangle_merge(self):
  alpha=Image.new('L',(3,3),255);self.assertEqual(rectangles(alpha,85),[(0,0,1,1)])
 def test_clipped_geometry_keeps_only_opaque_half(self):
  g,b=model();b=bytearray(b);uv=struct.pack('<6f',0,0,1,0,0,1);offset=len(b);b.extend(uv);g['bufferViews'].append({'buffer':0,'byteOffset':offset,'byteLength':len(uv)});g['accessors'].append({'bufferView':len(g['bufferViews'])-1,'componentType':5126,'count':3,'type':'VEC2'});g['meshes'][0]['primitives'][0]['attributes']['TEXCOORD_0']=len(g['accessors'])-1
  image=Image.new('RGBA',(2,1),(255,255,255,0));image.putpixel((0,0),(255,255,255,255));stream=io.BytesIO();image.save(stream,format='PNG');blob=stream.getvalue();offset=len(b);b.extend(blob);b.extend(b'\0'*((-len(b))%4));g['bufferViews'].append({'buffer':0,'byteOffset':offset,'byteLength':len(blob)});g['images']=[{'bufferView':len(g['bufferViews'])-1,'mimeType':'image/png'}];g['textures']=[{'source':0}];g['materials']=[{'name':'test mask','alphaMode':'MASK','alphaCutoff':.3333,'pbrMetallicRoughness':{'baseColorTexture':{'index':0}}}];g['meshes'][0]['primitives'][0]['material']=0
  report=bake(g,b);raw=glb(g,b);_,avatar=convert(raw);self.assertEqual(avatar['counts']['triangles'],2)
  doc=Document(raw);points,_=doc.accessor(g['meshes'][0]['primitives'][0]['attributes']['TEXCOORD_0']);self.assertTrue(all(p[0]<=.500001 for p in points));self.assertEqual(report[0]['vertices'],4)
if __name__=='__main__':unittest.main()
