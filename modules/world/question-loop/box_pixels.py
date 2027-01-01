"""Measure pixels of an existing native Box answer on its exact submitted JPEG."""
import base64
import hashlib
import io
import math


def bounds(view,box):
    """Include intersected pixels. Right and bottom are exclusive integer bounds."""
    w,h=view['width'],view['height']
    l,t,r,b=(box[x] for x in ('left','top','right','bottom'))
    if not (0<=l<r<=1 and 0<=t<b<=1):return None
    rect=[math.floor(w*l),math.floor(h*t),math.ceil(w*r),math.ceil(h*b)]
    crop=view.get('region') or {}
    offset=crop.get('pixelBounds') if crop else [0,0,w,h]
    if not offset or [offset[2]-offset[0],offset[3]-offset[1]]!=[w,h]:return None
    return rect,[n+offset[j%2] for j,n in enumerate(rect)]


def box_pixels(answers, frame, presented):
    """An exact area of the submitted image, not an object mask or verification."""
    views=frame.get('views') or [frame]
    result={};resolved={}
    for key,answer in answers.items():
        if answer.get('type')!='box':continue
        index=answer.get('imageIndex')
        if type(index) is not int or not 0<=index<len(views):continue
        window=views[index]
        try:
            from PIL import Image
            from crop_appearance import appearance
            coords=bounds(window,answer['box'])
            if coords is None:continue
            rect,parent=coords
            if index not in resolved:
                data=presented[index]
                if isinstance(data,str):
                    prefix='data:image/jpeg;base64,'
                    if not data.startswith(prefix):continue
                    data=base64.b64decode(data[len(prefix):],validate=True)
                if hashlib.sha256(data).hexdigest()!=window['sha256']:continue
                image=Image.open(io.BytesIO(data))
                if image.size!=(window['width'],window['height']):continue
                resolved[index]=image.convert('RGB')
            metrics=appearance(resolved[index].crop(tuple(rect)))
            metrics['basis']='Pixels inside the predicted rectangle on the supplied JPEG, including background. Opponent hue in degrees. Weak chroma or concentration makes hue unreliable. Not an object mask, identity, power or physical light measurement.'
            result[key]=dict(source=window['source'],observedAt=window['observedAt'],
                             imageIndex=index,submittedSha256=window['sha256'],
                             parentSha256=window.get('parentSha256') or window['sha256'],
                             inputPixelBounds=rect,parentPixelBounds=parent,appearance=metrics)
        except (ImportError,OSError,AttributeError,TypeError,KeyError,ValueError,IndexError,ArithmeticError,MemoryError):
            # An optional measurement failure must not discard the provider answer.
            continue
    return result
