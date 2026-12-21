import json,glob,sys
from collections import Counter,defaultdict
from PIL import Image
s16=lambda v:v-65536 if v&0x8000 else v
learn={};scenes=[]
def s11(v):v&=0x7ff;return v-2048 if v&0x400 else v
for f in sorted(glob.glob('measurements/gpudump-*.json')):
    d=json.load(open(f))['dumps']
    for k,c in d.items():
        try:png=Image.open(f[:-5]+f'-f{k}.png').convert('RGB')
        except Exception:continue
        tp=0;cells=defaultdict(list);ppl=[]
        runs=[];last=None
        for e in c:
            w=[int(z,16) for z in e['w']];o=w[0]>>24
            if o==0xE1:tp=w[0]&0x9ff
            elif o&0xfc==0x7c:
                x,y=s11(w[1]),s11(w[1]>>16);cells[(x,y)].append((w[2],tp))
                if last!='t':runs.append(Counter())
                last='t'
            elif o&0xfc==0x2c and len(w)>=9:
                xs=[s11(w[i]) for i in(1,3,5,7)];ys=[s11(w[i]>>16) for i in(1,3,5,7)];ppl.append((min(xs),min(ys),max(xs),max(ys)));last='p'
        if len(cells)<200:continue
        scenes.append((f,k,png,cells,ppl))
        for (x,y),v in cells.items():
            if x<8 or y<8 or x+16>248 or y+16>232:continue
            if any(a<x+16 and b>x-0 and q<y+16 and r>y for a,q,b,r in ppl):continue
            learn.setdefault(tuple(v),png.crop((x,y,x+16,y+16)))
print('known cells',len(learn))
out=[]
for f,k,png,cells,ppl in scenes:
    xs=[p[0] for p in cells];ys=[p[1] for p in cells]
    need=[(p,v) for p,v in cells.items() if (p[0]<8 or p[0]+16>248) and -43<p[0]+16 and p[0]<299 and 8<=p[1]+15 and p[1]<232]
    ok=sum(tuple(v) in learn for p,v in need)
    off=[q for q in ppl if q[2]<=8 or q[0]>=248]
    print(f[21:36],k,'cells',len(cells),'x',min(xs),max(xs)+16,'y',min(ys),max(ys)+16,'layers',Counter(len(v) for v in cells.values()).most_common(4),'side cells',len(need),'known',ok,'people pieces',len(ppl),'outside',off[:4],len(off))
    out.append((ok/max(1,len(need)),f,k,png,cells,need))
import pickle
pickle.dump([(o,f,k,[ (p,tuple(v)) for p,v in cells.items()]) for o,f,k,png,cells,n in out],open('/tmp/x.pkl','wb')) if 0 else None
done=set();n=0
for o,f,k,png,cells,need in out:
    if f in done:continue
    done.add(f);im=Image.new('RGB',(342,240),(255,0,255))
    for (x,y),v in cells.items():
        t=learn.get(tuple(v));
        if t:im.paste(t,(x+43,y))
    im.paste(png.crop((8,8,248,232)),(51,8))
    from PIL import ImageDraw
    dr=ImageDraw.Draw(im);dr.rectangle((0,0,341,7),fill=0);dr.rectangle((0,232,341,239),fill=0)
    n+=1;im.resize((1368,960*9//10),0).save(f'measurements/wide-idea-{n}.png');print(n,f)
