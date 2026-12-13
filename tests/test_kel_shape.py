import unittest
from tools.votv_kel import hip_width

class KelShapeTests(unittest.TestCase):
    def test_only_lateral_coordinate_changes(self):
        p,n=hip_width([.2,1,.1],[1,0,0])
        self.assertAlmostEqual(p[0],.15)
        self.assertEqual(p[1:],[1,.1])
        self.assertEqual(n,[1,0,0])
    def test_extremities_and_torso_unchanged(self):
        for y in (.3,.65,1.30,1.6):
            self.assertEqual(hip_width([.2,y,.1],[0,1,0]),([.2,y,.1],[0,1,0]))
    def test_normal_perpendicular_to_deformed_surface(self):
        p=[.2,1.2,.1];a,n=hip_width(p,[1,0,0]);epsilon=1e-6
        b,_=hip_width([p[0],p[1]+epsilon,p[2]],[1,0,0])
        self.assertAlmostEqual(sum(n[i]*(b[i]-a[i])/epsilon for i in range(3)),0,places=4)
if __name__=='__main__':unittest.main()
