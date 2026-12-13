import tempfile,unittest
from pathlib import Path
from tools.votv_pack import resolve_diffuse
R=Path(__file__).resolve().parents[1]
class MaterialTests(unittest.TestCase):
 def test_diffuse_override_and_inherited_default(self):
  parent=R/'build/tests';parent.mkdir(parents=True,exist_ok=True)
  with tempfile.TemporaryDirectory(dir=parent) as temp:
   raw=Path(temp);image=raw/'Game/example/color.png';image.parent.mkdir(parents=True);image.write_bytes(b'fixture')
   base=raw/'base.props.txt';base.write_text("TextureValues[0] = Texture2D'/Game/example/color.color'")
   child=raw/'child.props.txt';child.write_text("Parent = Material3'/Game/base.base'")
   self.assertEqual(resolve_diffuse(child,{'base':base},raw),image)
   child.write_text("ParameterInfo = { Name=diffuse }\nParameterValue = Texture2D'/Game/example/color.color'")
   self.assertEqual(resolve_diffuse(child,{},raw),image)
 def test_parent_cycle_is_bounded(self):
  parent=R/'build/tests';parent.mkdir(parents=True,exist_ok=True)
  with tempfile.TemporaryDirectory(dir=parent) as temp:
   raw=Path(temp);one=raw/'one.props.txt';two=raw/'two.props.txt';one.write_text("Parent = Material3'/Game/two.two'");two.write_text("Parent = Material3'/Game/one.one'")
   self.assertIsNone(resolve_diffuse(one,{'one':one,'two':two},raw))
if __name__=='__main__':unittest.main()
