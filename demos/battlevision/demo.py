"""BattleVision: image-only proof of concept. Uses existing token and geometry code."""
from pathlib import Path
import argparse, json, sys, math
from collections import Counter
import cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from src.battlevision.detector import HoughTokenDetector
from src.battlevision.terrain import segments_intersect

PALETTE=[(201,126,222),(234,166,104),(113,209,190)]
def controlled_map(wall_x=321):
    image=np.full((470,640,3),(42,52,64),np.uint8)
    for x in range(32,640,48): cv2.line(image,(x,0),(x,469),(51,62,74),1)
    for y in range(30,470,48): cv2.line(image,(0,y),(639,y),(51,62,74),1)
    if wall_x is not None: cv2.rectangle(image,(wall_x-6,68),(wall_x+6,336),(209,186,143),-1)
    for x in range(500,580,10): cv2.line(image,(x,305),(x,339),(124,107,89),2)
    for (x,y),col in zip([(132,173),(504,173),(205,399)],PALETTE):
        cv2.circle(image,(x,y),26,(234,237,229),-1,cv2.LINE_AA)
        cv2.circle(image,(x,y),21,col,-1,cv2.LINE_AA)
        cv2.circle(image,(x,y),9,(22,31,42),-1,cv2.LINE_AA)
    return image

def find_vertical_wall_edges(image):
    # Baseline for this controlled, axis-aligned demo. Do not call it semantic wall detection.
    gray=cv2.cvtColor(image,cv2.COLOR_RGB2GRAY)
    edge=cv2.Canny(cv2.GaussianBlur(gray,(5,5),1.0),45,120)
    raw=cv2.HoughLinesP(edge,1,np.pi/180,threshold=65,minLineLength=95,maxLineGap=9)
    found=[]
    if raw is not None:
        for x1,y1,x2,y2 in raw.reshape(-1,4).tolist():
            if abs(x2-x1)<=6 and abs(y2-y1)>=95:
                found.append((int(round((x1+x2)/2)),min(y1,y2),max(y1,y2)))
    # Merge repeated detections of one edge, then pair opposite edges of a narrow wall.
    groups=[]
    for x,lo,hi in sorted(found):
        if groups and x-groups[-1][0]<=4:
            gx,gl,gh=groups[-1];groups[-1]=((x+gx)//2,min(lo,gl),max(hi,gh))
        else:groups.append((x,lo,hi))
    candidates=[]
    for a,b in zip(groups,groups[1:]):
        if 5<=b[0]-a[0]<=22 and min(a[2],b[2])-max(a[1],b[1])>=95:
            x=(a[0]+b[0])/2;candidates.append(((x,max(a[1],b[1])),(x,min(a[2],b[2]))))
    return edge,candidates

def analyze(im):
    det=HoughTokenDetector(min_distance=55,min_radius=18,max_radius=32,accumulator_threshold=24)
    circles=sorted(det.detect(im),key=lambda t:(round(t.center_y/20),t.center_x))
    edge,walls=find_vertical_wall_edges(im)
    paths=[]
    if len(circles)>=2:
        a=circles[0].center_x,circles[0].center_y
        for i,b in enumerate(circles[1:],1):
            end=b.center_x,b.center_y
            paths.append((i,a,end,any(segments_intersect(a,end,*w) for w in walls)))
    return circles,edge,walls,paths

def capture(base,detected,dest):
    circles,edge,walls,paths=detected
    screen=Image.new('RGB',(1248,688),'#101721');d=ImageDraw.Draw(screen)
    fp=Path(r'C:\Windows\Fonts')
    def tx(x,y,text,sz=18,fill='#d6dfeb',bold=False):
        try:font=ImageFont.truetype(str(fp/('segoeuib.ttf' if bold else 'segoeui.ttf')),sz)
        except OSError:font=ImageFont.load_default()
        d.text((x,y),text,font=font,fill=fill)
    tx(46,31,'BattleVision: from pixels to line of sight',38,'#f7f1e6',True)
    tx(48,88,'Controlled CVAI demo  /  no Owlbear token or wall metadata used',21,'#9eb1c4')
    for x in (46,636):d.rounded_rectangle((x,144,x+565,579),radius=15,fill='#172333',outline='#385067',width=1)
    tx(68,158,'01   Input image',24,'#eef3f9',True);tx(660,158,'02   Detected tokens, wall and sightlines',24,'#eef3f9',True)
    x0,y0=660,207; scale=.81
    screen.paste(Image.fromarray(base).resize((518,350)),(70,y0))
    screen.paste(Image.fromarray(base).resize((518,350)),(x0,y0))
    sy=350/470
    pos=lambda x,y:(round(x0+x*scale),round(y0+y*sy))
    for _,a,b,blocked in paths:
        aa,bb=pos(*a),pos(*b); col='#ff8481' if blocked else '#7ae3b6'
        d.line((aa,bb),fill=col,width=4)
        xx=(aa[0]*2+bb[0])//3;yy=(aa[1]*2+bb[1])//3
        d.rounded_rectangle((xx-24,yy+7,xx+46,yy+29),radius=4,fill='#162337')
        tx(xx-18,yy+8,'BLOCKED' if blocked else 'CLEAR',13,col,True)
    for (ax,ay),(bx,by) in walls:d.line((pos(ax,ay),pos(bx,by)),fill='#fabd68',width=4)
    for i,v in enumerate(circles):
        x,y=pos(v.center_x,v.center_y); rr=v.radius*scale
        d.ellipse((x-rr-4,y-rr-4,x+rr+4,y+rr+4),outline='#75d9f0',width=3)
        tx(x-5,y-11,chr(65+i),17,'white',True)
    tx(48,601,'Course methods:',21,'#f7f1e6',True)
    tx(226,602,'Gaussian smoothing  >  Hough circles  |  Canny edges  >  Hough line segments',20)
    tx(48,641,'Scope: circular tokens and a simple vertical wall. This is not an accuracy result on real Owlbear maps.',18,'#9eb1c4')
    screen.save(dest)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--image',type=Path,help='Optional comparable screenshot; scaled to 640 px wide.')
    p.add_argument('--out',type=Path,default=HERE)
    a=p.parse_args(); a.out.mkdir(parents=True,exist_ok=True)
    if a.image:
        im=Image.open(a.image).convert('RGB')
        ratio=min(640/im.width,470/im.height)
        w,h=round(im.width*ratio),round(im.height*ratio)
        canvas=Image.new('RGB',(640,470),(30,37,47)); canvas.paste(im.resize((w,h)),((640-w)//2,(470-h)//2)); im=np.array(canvas)
    else: im=controlled_map()
    results=analyze(im); circles,edge,walls,paths=results
    if not a.image:
        # Ground truth is used only for verification, never passed to the detector.
        assert len(circles)==3 and len(walls)==1
        assert [x[-1] for x in paths]==[True,False]
        expected=[(132,173),(504,173),(205,399)]
        assert all(math.hypot(v.center_x-x,v.center_y-y)<=5 for v,(x,y) in zip(circles,expected))
        assert abs(walls[0][0][0]-321)<=5
        moved=analyze(controlled_map(380))
        assert len(moved[2])==1 and abs(moved[2][0][0][0]-380)<=5
        no_wall=analyze(controlled_map(None))
        assert no_wall[2]==[] and [x[-1] for x in no_wall[3]]==[False,False]
        print('Verified: 3 token centres, 1 wall, one blocked and one clear. Moved-wall and no-wall checks passed.')
    Image.fromarray(im).save(a.out/'01 - Input.png')
    Image.fromarray(edge).save(a.out/'02 - Canny Edges.png')
    capture(im,results,a.out/'03 - BattleVision Pixel Demo.png')
    (a.out/'results.json').write_text(json.dumps({
        'input':'Controlled synthetic image' if not a.image else a.image.name,
        'circles':[(v.center_x,v.center_y,v.radius) for v in circles],
        'wall_candidates':walls,'sightlines':paths
    },indent=2),encoding='utf-8')
if __name__=='__main__':main()


