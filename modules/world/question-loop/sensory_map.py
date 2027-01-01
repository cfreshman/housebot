"""A map is a labeled projection of the registered reconstruction, never a camera frame."""
from pathlib import Path
import io,math
from PIL import Image,ImageDraw,ImageFont
from question_evidence import canonical,digest,stamp


def map_view(state,items):
    from sensory_workspace import config
    from landmark_projection import _verified_landmarks
    from spatial_query import map_transform
    from sensory_geometry import resolve_geometry
    state=Path(state);cfg=config()
    tr,_,th=map_transform(state)
    scene,structure=_verified_landmarks(state,cfg['scanMesh'],th)
    shapes=[];coords=[]
    def xp(p):
        if not isinstance(p,(list,tuple)) or len(p)!=3 or not all(type(x)in(float,int) and math.isfinite(x)for x in p):
            raise ValueError('nonspatial map input')
        coords.append((p[0],p[2]))
        return (p[0],p[2])
    floor=[xp(x)for x in scene.get('floorPolygon',[])]
    walls=[(xp(x['floorA']),xp(x['floorB']),x['status']) for x in scene.get('walls',[])]
    portals=[(xp(p['corners'][0]),xp(p['corners'][1]))for p in scene.get('portals',[])if len(p.get('corners',[]))>=2]
    for item in items:
        if item.get('mapTransformSha256') and th!=item['mapTransformSha256']:
            raise ValueError('reference map revision changed')
        subtype=item.get('geometryType')
        center=item.get('center')
        segment=None;radius=None
        if subtype in ('point3d','sphere3d','camera3d','bounds3d') and center:
            xy=xp(center)
            radius=item.get('radius')
            if type(radius)not in (int,float)or not math.isfinite(radius)or radius<0:radius=0
        elif subtype in ('ray3d','cone3d','mask2d','box2d'):
            ray=item['payload'].get('ray')
            if not ray:
                ray=resolve_geometry(state,item['artifactId'],set(item['sources']),[cfg['evidenceDb']])['ray']
            if ray.get('mapTransformSha256')!=th:raise ValueError('reference map revision changed')
            xy=xp(ray['originXYZ']);d=ray['centerDirectionXYZ'];segment=[d[0],d[2]]
        elif subtype in ('mesh3d','polygon3d'):
            continue
        else:continue
        shapes.append((xy,segment,radius,item))
    if not shapes and not any(v.get('geometryType') in ('mesh3d','polygon3d') for v in items):
        raise ValueError('no registered spatial input')
    if not floor or not coords:raise ValueError('map footprint unavailable')
    xmin,zmin=map(min,zip(*coords));xmax,zmax=map(max,zip(*coords))
    W=880;H=880
    scale=min((W-140)/max(xmax-xmin,1e-6),(H-170)/max(zmax-zmin,1e-6))
    def pixel(p):
        return (round(W/2+(p[0]-(xmin+xmax)/2)*scale),round(H/2+16+(p[1]-(zmin+zmax)/2)*scale))
    image=Image.new('RGB',(W,H),'#faf9f4')
    draw=ImageDraw.Draw(image)
    def font(n):
        for f in ('C:/Windows/Fonts/segoeuib.ttf','DejaVuSans.ttf'):
            try:return ImageFont.truetype(f,n)
            except OSError:pass
        return ImageFont.load_default()
    draw.text((28,18),'Top view   /   X right, Z down',fill='#142938',font=font(23))
    draw.polygon(list(map(pixel,floor)),fill='#e9efed')
    for a,b,status in walls:
        draw.line([pixel(a),pixel(b)],fill='#344957' if status=='supported' else '#99afac',width=5)
    for a,b in portals:
        draw.line([pixel(a),pixel(b)],fill='#297882',width=8)
    notes=[];numbered=[]
    for i,(xy,d,radius,item) in enumerate(shapes,1):
        x,y=pixel(xy)
        if d is not None:
            dx,dy=d;length=math.hypot(dx,dy)
            if length>1e-12:
                steps=[(border-u)/v for border,u,v in ((W-20 if dx>0 else 20,x,dx),(H-45 if dy>0 else 68,y,dy)) if v!=0]
                factor=max(0,min(steps))
                draw.line([(x,y),(round(x+dx*factor),round(y+dy*factor))],fill='#bc630e',width=3)
        elif radius:
            s=radius*scale
            draw.ellipse([x-s,y-s,x+s,y+s],outline='#227889',width=2)
        draw.ellipse([x-4,y-4,x+4,y+4],fill='#782436')
        # Separate overlapping number badges without moving the anchors.
        offsets=[(0,0)]+[(dist*math.cos(a*math.pi/4),dist*math.sin(a*math.pi/4))for dist in range(34,280,34)for a in range(8)]
        for dx,dy in offsets:
            xx,yy=round(x+dx),round(y+dy)
            if 17<=xx<W-17 and 58<=yy<H-54 and all((u-xx)**2+(v-yy)**2>=32**2 for u,v in numbered):break
        numbered.append((xx,yy))
        draw.line([(x,y),(xx,yy)],fill='#782436',width=2)
        draw.ellipse([xx-15,yy-15,xx+15,yy+15],fill='#962e47')
        draw.text((xx,yy),str(i),fill='white',font=font(16),anchor='mm')
        notes.append(dict(number=i,kind=item['kind'],label=item.get('label'),coordinateXZ=list(xy),
                          geometry='camera and projected ray only' if d is not None else item.get('geometryType'),
                          basis=item.get('basis'),source=item.get('source'),observedAt=item['observedAt']))
    draw.text((28,H-34),'Historical scan    /    numbered estimates    /    orange rays have no assigned depth',font=font(15),fill='#344957')
    b=io.BytesIO();image.save(b,format='JPEG',quality=95,subsampling=0);raw=b.getvalue()
    latest=max((x['observedAt'] for x in items),key=stamp)
    refs=[x['artifactId']for x in items]
    out=dict(source='station-map',observedAt=latest,sha256=digest(raw),width=W,height=H,frameVersion='map:'+digest(raw),
        derivation=dict(format='map',structureSha256=structure,mapTransformSha256=th,artifactIds=refs),
        timeBasis='Latest input time. Historical map annotated from referenced measurements.',
        annotated=True,worldGeometryEligible=False)
    summary=dict(format='map',units=tr['units'],coordinateFrame='station-display, X right, Z down',
                 markers=notes,note='Reference schematic. A line is an unresolved bearing from the camera. Numbers label observations only.')
    if map_transform(state)[2]!=th:raise ValueError('reference map revision changed')
    return out,raw,summary
