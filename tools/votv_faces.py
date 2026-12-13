"""Generate local, deterministic expression variants for the exported Kerfur screen.
These are derived test assets; the original exported neutral texture is untouched.
"""
from pathlib import Path
from PIL import Image,ImageDraw
R=Path(__file__).resolve().parents[1]
def build():
    source=R/'work/raw/Game/meshes/kerfus/kerfusFaceTest.png'
    original=Image.open(source).convert('RGB');assert original.size==(512,512)
    output=R/'work/derived/faces';output.mkdir(parents=True,exist_ok=True);paths={}
    for expression in ['blink','happy','angry','sad','sleep','pain','talk']:
        image=original.copy();draw=ImageDraw.Draw(image)
        if expression in ('blink','happy','sleep','pain'):
            for box in [(70,185,220,310),(295,185,445,310)]:draw.rectangle(box,fill='black')
            for cx in [148,365]:
                if expression=='pain':
                    draw.line([(cx-34,218),(cx+34,280)],fill='white',width=9);draw.line([(cx-34,280),(cx+34,218)],fill='white',width=9)
                elif expression=='happy':draw.arc((cx-40,224,cx+40,290),180,360,fill='white',width=9)
                else:draw.line([(cx-40,250),(cx+40,250)],fill='white',width=8)
        if expression in ('angry','sad'):
            draw.rectangle((145,140,230,184),fill='black');draw.rectangle((280,140,370,184),fill='black')
            if expression=='angry':
                draw.line([(155,151),(222,176)],fill='white',width=9);draw.line([(289,176),(355,151)],fill='white',width=9)
            else:
                draw.line([(155,177),(222,151)],fill='white',width=9);draw.line([(289,151),(355,177)],fill='white',width=9)
        if expression in ('talk','pain'):
            draw.rectangle((218,270,294,334),fill='black');draw.ellipse((235,284,274,326),outline='white',width=7)
        path=output/(expression+'.png');image.save(path);paths[expression]=path
    return paths
if __name__=='__main__':
    for key,path in build().items():print(key,path)
