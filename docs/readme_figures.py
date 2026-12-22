"""Draws the figures of README.md into docs/images/ (python3 docs/readme_figures.py), with the formulas the port uses."""
import os
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images")
import math
BG,INK,MUT,GRID='#191919','#f2f2f0','#a8a7a2','#303030'
C1,C2,C3='#338ced','#00a888','#d28e05'
F='font-family="Inter,-apple-system,Segoe UI,Helvetica,Arial,sans-serif"'
class S:
    def __init__(s,w,h,title,sub,alt):
        s.w,s.h=w,h; s.o=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" role="img" aria-label="{alt}" {F}><title>{alt}</title><rect width="{w}" height="{h}" rx="12" fill="{BG}"/>']
        s.t(28,38,title,20,INK,w=600); s.t(28,62,sub,14,MUT)
    def t(s,x,y,t,z=14,c=MUT,a='start',w=400): s.o.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{z}" fill="{c}" text-anchor="{a}" font-weight="{w}">{t}</text>')
    def l(s,x0,y0,x1,y1,c=GRID,w=1,d=''): s.o.append(f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="{c}" stroke-width="{w}"'+(f' stroke-dasharray="{d}"' if d else '')+'/>')
    def p(s,pts,c,w=2.5,step=False):
        if step: q=[pts[0]]; [q.extend([(b[0],a[1]),b]) for a,b in zip(pts,pts[1:])]; pts=q
        s.o.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x,y in pts)}" fill="none" stroke="{c}" stroke-width="{w}" stroke-linejoin="round" stroke-linecap="round"/>')
    def r(s,x,y,w,h,c,rx=0,o=1,st='',sw=1): s.o.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{c}" fill-opacity="{o}"'+(f' stroke="{st}" stroke-width="{sw}"' if st else '')+'/>')
    def key(s,x,y,items):
        for c,t in items: s.l(x,y-5,x+22,y-5,c,3); s.t(x+30,y,t,14,INK); x+=46+len(t)*7.6
    def save(s,n): open(os.path.join(OUT,n),'w').write('\n'.join(s.o)+'\n</svg>\n')
def axes(s,x,y,w,h,xt,yt,xl,yl,xm,ym):
    for v,t in yt: Y=y+h-h*v/ym; s.l(x,Y,x+w,Y); s.t(x-10,Y+5,t,13,a='end')
    for v,t in xt: s.t(x+w*v/xm,y+h+22,t,13,a='middle')
    s.t(x+w/2,y+h+46,xl,13,a='middle'); s.t(x,y-12,yl,13)
# camera, port of ff1_camera_step (one direction)
def cam(moves,cap=3.,dash=9.):
    e=v=0.;m=1.;out=[]
    for mv in moves:
        if e==0 and v==0: m=1.
        C=dash if mv>1 or m>1 else cap
        if mv>m: m=min(C,mv)
        a=m*m/(2*C-m); E=e+mv; br=(-a+math.sqrt(a*a+8*a*E))*.5
        n=min(max(v,0)+a,br)
        if E-n>C+.5: n=E-C-.5
        if n>E or E<.02: n=E
        v=n;e=E-n; out.append((n,e))
    return out
def air(moves,a=1.25):
    e=v=0.;out=[]
    for mv in moves:
        E=e+mv; br=(-a+math.sqrt(a*a+8*a*E))*.5; n=min(v+a,br); n=max(n,v-2*a)
        if E-n>48:n=E-48
        if n>E or E<.02:n=E
        v=n;e=E-n;out.append((n,e))
    return out
s=S(920,400,'Gentle Camera: the map starts and stops softly','Speed of the map on screen, in game pixels per step (60 steps a second). Calculated with the port’s own camera formulas.','Line charts: the game camera jumps to full speed in one step; the gentle camera ramps up and down over 7 to 8 steps for dashing and for the airship')
for k,(nm,full,fn) in enumerate((('Dashing',2,cam),('Airship',8,air))):
    x=78+k*440;w=370;y=136;h=190; N=46; mv=[0]*4+[full]*22+[0]*20
    axes(s,x,y,w,h,[(i,str(i)) for i in(0,10,20,30,40)],[(v,str(v)) for v in((0,1,2) if full==2 else(0,2,4,6,8))],'game steps','px per step',N,full*1.08)
    out=fn(mv); print(nm,[round(o[0],2) for o in out[4:14]],'lag',max(o[1] for o in out))
    X=lambda i:x+w*i/N; Y=lambda v:y+h-h*v/(full*1.08)
    s.p([(X(i),Y(v)) for i,v in enumerate(mv)],C3,2.5,True); s.p([(X(i),Y(o[0])) for i,o in enumerate(out)],C1,3)
    s.t(x+w,y-12,nm,15,INK,'end',600)
s.key(28,92,[(C3,'the game'),(C1,'with Gentle Camera')]); s.save('gentle-camera.svg')
# still softening
s=S(920,372,'Still Softening: no snap when the picture stops','Walking for half a second, then standing still. Calculated with the port’s own formulas.','Line chart: softening fades from 40 percent to zero while walking and back to 40 percent over about seven steps after stopping')
mv=[0]*10+[1]*30+[0]*34; o=cam(mv); amt=.4;A=[]
for n,_ in o: want=.4*(1-min(1,n)); d=want-amt; amt+=max(-.06,min(.06,d)); A.append(amt*100)
x,y,w,h=78,122,800,180;N=73
axes(s,x,y,w,h,[(i*12,'%.1f s'%(i*.2)) for i in range(7)],[(v,'%d %%'%v) for v in(0,20,40)],'time','how much the picture is softened',N,46)
X=lambda i:x+w*i/N
s.r(X(10),y,X(40)-X(10),h,'#ffffff',0,.05); s.t((X(10)+X(40))/2,y+24,'party walking',14,INK,'middle')
s.t(X(5),y+h-14,'still',14,INK,'middle'); s.t(X(60),y+h-14,'still',14,INK,'middle')
s.p([(X(i),y+h-h*v/46) for i,v in enumerate(A)],C1,3); s.save('still-softening.svg'); print([round(a) for a in A[8:20]],[round(a) for a in A[38:56]])
# battles
c=(12,14,16,19,22,26,31,37,44,52,62,74,88,105,126,151)
s=S(920,400,'Fewer Random Battles: the same rhythm, over a longer walk','Chance that a battle has started, by steps walked. Calculated from the game’s own table for one kind of ground.','Line chart: half of the walks meet a battle after 15 steps normally, 30 at half and 45 at a third')
x,y,w,h=78,136,800,190;N=100
axes(s,x,y,w,h,[(i,str(i)) for i in range(0,101,20)],[(v,'%d %%'%v) for v in(0,50,100)],'steps since the last battle','chance so far',N,104)
for k,col,nm in((1,C3,'Normal'),(2,C1,'Half'),(3,C2,'A third')):
    S_=1;i=0;P=[0];e=0
    for n in range(1,1200):
        if n%k==0: q=c[min(i,15)]/1024;i+=1;e+=S_*q*n;S_*=1-q
        P.append(100-100*S_)
    med=next(j for j,v in enumerate(P) if v>=50); print(nm,'avg',round(e,1),'median',med)
    s.p([(x+w*j/N,y+h-h*P[j]/104) for j in range(N+1)],col,3)
    s.o.append(f'<circle cx="{x+w*med/N:.1f}" cy="{y+h-h*P[med]/104:.1f}" r="5" fill="{col}" stroke="{BG}" stroke-width="2"/>')
    s.t(x+w*med/N+11,y+h-h*P[med]/104+17,'%d steps'%med,14,INK,w=600)
s.key(28,92,[(C3,'Normal'),(C1,'Half'),(C2,'A third')]); s.save('random-battles.svg')
# airship plane, the game's projection
s=S(920,480,'The airship’s ground: a real plane, with more of it','Every line is computed with the game’s own perspective formula. One cell is one 16 × 16 map tile.','Perspective grid: the original 27 columns of ground do not fill the top corners of a 16:9 picture; 38 columns do')
t4=4096*math.sin(math.radians(45)); Z=1.62; ox=460; oy=88
def pt(cx,t2):
    z=-t2*(t4-t2*t4/384)/4096+319
    k=0x100000/z; return 120+cx*k/4096,112+t2*k/4096
P=lambda a:(ox+(a[0]-128)*Z*1.25*1.03, oy+(a[1]-34)*Z*1.03+8)
L=P((-43,0))[0];R=P((299,0))[0]; T=P((0,34))[1]; B=P((0,232))[1]
s.o.append(f'<clipPath id="c"><rect x="{L:.1f}" y="{T:.1f}" width="{R-L:.1f}" height="{B-T:.1f}"/></clipPath><g clip-path="url(#c)">')
for col in range(38):
    for row in range(-8,9):
        q=[P(pt(16*(col-18)+dx,16*row+dy)) for dx,dy in((0,0),(16,0),(16,16),(0,16))]
        orig=6<=col<33
        s.o.append(f'<polygon points="{" ".join(f"{a:.1f},{b:.1f}" for a,b in q)}" fill="{C1 if not orig else "#56554f"}" fill-opacity="{.75 if (col+row)%2 else .55}" stroke="{BG}" stroke-width="1"/>')
s.o.append('</g>'); s.r(L,T,R-L,B-T,'none',0,1,MUT,1.5)
a=P((8,0))[0]; b=P((248,0))[0]; s.r(a,T,b-a,B-T,'none',0,1,INK,2.5)
s.t((a+b)/2,B-14,'what the 4:3 picture shows',14,INK,'middle',600)
s.r(28,B+20,14,14,'#8a8983',3); s.t(50,B+32,'the 27 columns the game draws',14,INK); s.r(330,B+20,14,14,C1,3); s.t(352,B+32,'11 columns added for 16:9',14,INK)
s.save('airship-plane.svg'); print(L,R,T,B, pt(16*-12,-128),pt(16*15,-128))
# battle start
s=S(920,470,'Calm Battle Start: the same 1.13 seconds, without the storm','What the screen does, step by step (68 steps in all).','Diagram: originally 239 strips slide apart under growing white, then white fades to black; now the map stands still, then fades evenly to black')
def scene(x,y,w,h,shift=0,white=0,black=0):
    s.o.append(f'<svg x="{x}" y="{y}" width="{w}" height="{h}" viewBox="0 0 {w} {h}">')
    n=24
    for i in range(n):
      d=(shift if i%2 else -shift)
      yy=h*i/n
      for d in ([d,d-w if d>0 else d+w] if d else [0]):
        s.o.append(f'<g transform="translate({d:.1f},0)">')
        s.r(0,yy,w,h/n+.4,'#2f6b3a')
        def seg(cx,rx,cy,ry,c):
            t=((yy+h/n/2)-cy)/ry
            if abs(t)<1: q=rx*math.sqrt(1-t*t); s.r(cx-q,yy,2*q,h/n+.4,c)
        seg(w*.18,w*.28,h*.8,h*.42,'#3a4fae'); seg(w*.72,w*.17,h*.3,h*.22,'#173f22'); seg(w*.5,w*.045,h*.52,h*.1,'#e8e4d8')
        s.o.append('</g>')
    if white: s.r(0,0,w,h,'#ffffff',0,white)
    if black: s.r(0,0,w,h,'#000000',0,black)
    s.o.append('</svg>'); s.r(x,y,w,h,'none',0,1,'#4a4a47',1)
W,Hh=156,100
s.t(28,98,'The game',15,INK,w=600); s.t(28,284,'With Calm Battle Start',15,INK,w=600)
for k,(st,sh,wh,bl) in enumerate(((0,0,0,0),(14,43,.27,0),(34,104,.67,0),(51,0,1,0),(60,0,1,.53))):
    scene(28+k*176,112,W,Hh,sh,wh,bl); s.t(28+k*176+W/2,232,'step %d'%st,13,a='middle')
for k,(st,bl) in enumerate(((0,0),(14,0),(34,.5),(51,.925),(60,1))):
    scene(28+k*176,298,W,Hh,0,0,bl); s.t(28+k*176+W/2,418,'step %d'%st,13,a='middle')
s.t(28,448,'Drawn as a sketch: 24 strips here stand for the game’s 239, and the map is not a screenshot.',13); s.save('battle-start.svg')
# widescreen columns
s=S(920,330,'Widescreen: six more columns of town','Tiles the game draws for a town, seen from above. The wide picture is 342 game pixels across instead of 256.','Diagram: 18 tile columns do not cover the 16:9 picture; 24 columns do')
z=2.2;x0=460-128*z
for r_,(nm,a0,n) in enumerate((('The game: 18 columns',-8,18),('Widescreen: 24 columns',-56,24))):
    y=112+r_*96; s.t(28,y-8,nm,14,INK,w=600)
    for c_ in range(n):
        xx=a0+16*c_; new=xx<-8 or xx>=280
        s.r(x0+xx*z+1,y+4,16*z-2,46,C1 if new else '#56554f',3,.85)
    s.r(x0-43*z,y,342*z,54,'none',0,1,INK,2)
s.t(x0-43*z,298,'White frame: the 16:9 picture.',13); s.r(330,287,14,14,C1,3); s.t(352,299,'added columns',14,INK); s.save('widescreen-columns.svg')
