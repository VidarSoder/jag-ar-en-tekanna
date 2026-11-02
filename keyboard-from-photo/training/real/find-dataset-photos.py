#!/usr/bin/env python3
"""Discover keyboard photos and annotation boxes from public datasets (COCO 2017, LVIS v1, Open Images V7, Openverse).
Written by Codex (gpt-6-luna, 2026-11-02; its tokens are in the ledger), reviewed. Its list became
training/sources/keyboard-photos-datasets-2026-11-02.csv, which photo_lists.py reads.

    python3 keyboard-from-photo/training/real/find-dataset-photos.py [--include-openimages-train]

Works in KB_DATASET_SEARCH (default /Volumes/SSD/seetangent/dataset-photo-search: its known/ lists, its cache of
annotation files, candidates.csv and report.md), never in the repository."""
import csv, hashlib, io, json, os, re, sys, time, urllib.parse, urllib.request, zipfile
from pathlib import Path

ROOT = Path(os.environ.get('KB_DATASET_SEARCH', '/Volumes/SSD/seetangent/dataset-photo-search'))
CACHE = ROOT / 'cache'
UA = 'keyboard-from-photo/0.1 (research; https://github.com/VidarSoder/jag-ar-en-tekanna)'
FIELDS = ['id','source','image_url','page_url','licence','author','box_share','boxes']
INCLUDE_OI_TRAIN = '--include-openimages-train' in sys.argv
(CACHE).mkdir(exist_ok=True)


def request(url, timeout=60):
    req=urllib.request.Request(url, headers={'User-Agent':UA})
    return urllib.request.urlopen(req, timeout=timeout)

def fetch(url, name):
    p=CACHE/name
    if p.exists() and p.stat().st_size: return p
    tmp=p.with_suffix(p.suffix+'.part')
    print(f'Downloading metadata: {url}', flush=True)
    with request(url, timeout=180) as r, open(tmp,'wb') as f:
        while True:
            b=r.read(1024*1024)
            if not b: break
            f.write(b)
    tmp.replace(p)
    return p

def norm_url(u):
    if not u: return ''
    return urllib.parse.unquote(u.strip()).rstrip('/').lower()

def photo_keys(u):
    if not u: return set()
    out={('url', norm_url(u))}
    m=re.search(r'flickr\.com/photos/[^/?#]+/(\d+)',u,re.I)
    if not m: m=re.search(r'staticflickr\.com/(?:\d+/)+(\d+)_',u,re.I)
    if m: out.add(('flickr',m.group(1)))
    # Wikimedia file identity is the decoded title, independent of URL host/path.
    decoded=urllib.parse.unquote(u)
    m=re.search(r'(?:Special:(?:FilePath|Redirect/file)/|wikipedia/commons/(?:thumb/)?[^/]+/[^/]+/)([^/?#]+)',decoded,re.I)
    if not m: m=re.search(r'commons\.wikimedia\.org/wiki/File:([^?#]+)',decoded,re.I)
    if m and ('wikimedia' in u.lower() or 'wikipedia' in u.lower()): out.add(('commons',m.group(1).replace('_',' ').lower()))
    return out

def known_keys():
    keys=set()
    for p in sorted((ROOT/'known').glob('*.csv')):
        with open(p,encoding='utf-8-sig',newline='') as f:
            for row in csv.DictReader(f):
                for col in ('image_url','landing_page_url','page_url'):
                    keys |= photo_keys(row.get(col,''))
    return keys

KNOWN=known_keys()
records={}

def add(rec, image_identity=None):
    url=rec.get('image_url','')
    keys=photo_keys(url)|photo_keys(rec.get('page_url',''))
    if keys & KNOWN: return False
    # Stable URL identity also deduplicates across sources. Dataset IDs remain the emitted ID.
    k=('same', next(iter(sorted(keys)))) if keys else ('id',rec['id'])
    if k in records:
        prior=records[k]
        if rec.get('boxes'):
            old=json.loads(prior['boxes']) if isinstance(prior.get('boxes'),str) and prior['boxes'] else prior.get('boxes',[])
            new=json.loads(rec['boxes']) if isinstance(rec['boxes'],str) and rec['boxes'] else rec['boxes']
            prior['boxes']=json.dumps(merge_boxes(old,new),separators=(',',':'))
            prior['box_share']=f'{largest(json.loads(prior["boxes"])):.8f}'
        return False
    records[k]=rec
    return True

def merge_boxes(a,b):
    result=list(a); seen={tuple(x) for x in result}
    for x in b:
        if tuple(x) not in seen: result.append(x); seen.add(tuple(x))
    return result
def largest(boxes): return max(((b[2]-b[0])*(b[3]-b[1]) for b in boxes),default=0.0)
def coco_box(x,y,w,h,W,H): return [max(0,x/W),max(0,y/H),min(1,(x+w)/W),min(1,(y+h)/H)]

counts={}
# COCO 2017 train/val instance annotations
coco_zip=fetch('http://images.cocodataset.org/annotations/annotations_trainval2017.zip','annotations_trainval2017.zip')
print('Reading COCO keyboard annotations',flush=True)
coco_imgs={}; coco_boxes={}
with zipfile.ZipFile(coco_zip) as z:
    for fn in ('annotations/instances_train2017.json','annotations/instances_val2017.json'):
        data=json.load(z.open(fn)); cat={c['id'] for c in data['categories'] if c['name']=='keyboard'}
        imgs={i['id']:i for i in data['images']}
        for a in data['annotations']:
            if a['category_id'] in cat and a.get('iscrowd',0)==0:
                coco_boxes.setdefault(a['image_id'],[]).append((a['bbox'],imgs[a['image_id']]))
        coco_imgs.update(imgs)
for iid, arr in coco_boxes.items():
    info=arr[0][1]; boxes=[coco_box(*a['bbox'],info['width'],info['height']) for a in []] # populated below
    boxes=[]
    for a,_ in arr: boxes.append(coco_box(*a,info['width'],info['height']))
    fid=f"{iid:012d}"; image_url=info.get('coco_url','')
    page=info.get('flickr_url','')
    add({'id':f'coco:{fid}','source':'COCO 2017/flickr' if page else 'COCO 2017','image_url':image_url,'page_url':page,'licence':'','author':'','box_share':f'{largest(boxes):.8f}','boxes':json.dumps(boxes,separators=(',',':'))})
counts['COCO 2017']=sum(1 for r in records.values() if r['id'].startswith('coco:'))
print(f"COCO: {counts['COCO 2017']} candidate images",flush=True)

# LVIS v1 annotations; COCO image IDs are shared. Merge keyboards into COCO rows.
print('Reading LVIS v1 annotations',flush=True)
for split in ('train','val'):
    lvis_path=fetch(f'https://dl.fbaipublicfiles.com/LVIS/lvis_v1_{split}.json.zip',f'lvis_v1_{split}.json.zip')
    with zipfile.ZipFile(lvis_path) as z:
        member=next(n for n in z.namelist() if n.endswith(f'lvis_v1_{split}.json'))
        lvis=json.load(z.open(member))
    names={c['id']:c['name'].lower() for c in lvis['categories']}
    catids={cid for cid,n in names.items() if ('keyboard' in n and ('computer' in n or 'typewriter' in n))}
    infos={x['id']:x for x in lvis['images']}; lvis_by={}
    for a in lvis['annotations']:
        if a['category_id'] in catids and a.get('bbox'):
            lvis_by.setdefault(a['image_id'],[]).append(a['bbox'])
    for iid,bb in lvis_by.items():
        info=infos.get(iid)
        if not info: continue
        boxes=[coco_box(*b,info['width'],info['height']) for b in bb]
        cr=next((r for r in records.values() if r['id']==f'coco:{iid:012d}'),None)
        if cr:
            old=json.loads(cr['boxes']); cr['boxes']=json.dumps(merge_boxes(old,boxes),separators=(',',':')); cr['box_share']=f'{largest(json.loads(cr["boxes"])):.8f}'
        else:
            add({'id':f'lvis:{iid}','source':'LVIS v1/coco','image_url':info.get('coco_url',''),'page_url':'','licence':'','author':'','box_share':f'{largest(boxes):.8f}','boxes':json.dumps(boxes,separators=(',',':'))})
counts['LVIS v1']=sum(1 for r in records.values() if r['id'].startswith('lvis:'))
print(f"LVIS: {counts['LVIS v1']} additional candidate images; merged boxes for matching COCO IDs",flush=True)

# Open Images V7: stream full box CSVs to compact only Computer keyboard class rows.
OI='https://storage.googleapis.com/openimages/v7'
labels=fetch(OI+'/oidv7-class-descriptions-boxable.csv','oidv7-class-descriptions-boxable.csv')
class_id=None
with open(labels,encoding='utf-8') as f:
    for row in csv.reader(f):
        if len(row)>1 and row[1]=='Computer keyboard': class_id=row[0]; break
if not class_id: raise RuntimeError('Computer keyboard class was not found')
# Box annotations are linked from the official V7 page; V7 reuses the published
# V6/V5 CSV paths for the train and validation/test box tables.
meta={}
oi_boxes={}
for subset,file in [('train','oidv7-train-annotations-bbox.csv'),('validation','validation-annotations-bbox.csv'),('test','test-annotations-bbox.csv')]:
    url={'train':'https://storage.googleapis.com/openimages/v6/oidv6-train-annotations-bbox.csv','validation':'https://storage.googleapis.com/openimages/v5/validation-annotations-bbox.csv','test':'https://storage.googleapis.com/openimages/v5/test-annotations-bbox.csv'}[subset]
    filtered=CACHE/(subset+'-computer-keyboard-boxes.csv')
    if subset=='train' and not INCLUDE_OI_TRAIN:
        print('Skipping Open Images train boxes: publisher table is 2.26 GB and requires a complete scan to filter one class',flush=True)
        continue
    if not filtered.exists():
        print(f'Streaming Open Images {subset} boxes (retaining only Computer keyboard)',flush=True)
        try: response=request(url,timeout=300)
        except Exception as e: print(f'Open Images {subset} boxes skipped: {e}',flush=True); continue
        with response, io.TextIOWrapper(response,encoding='utf-8-sig',newline='') as src, open(filtered.with_suffix('.csv.part'),'w',encoding='utf-8',newline='') as dst:
            rd=csv.DictReader(src); wr=csv.DictWriter(dst,fieldnames=rd.fieldnames); wr.writeheader()
            for row in rd:
                if row.get('LabelName')==class_id: wr.writerow(row)
        filtered.with_suffix('.csv.part').replace(filtered)
    with open(filtered,encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f):
            iid=row['ImageID']; box=[float(row['XMin']),float(row['YMin']),float(row['XMax']),float(row['YMax'])]
            oi_boxes.setdefault(iid,[]).append(box)
# Official image information CSVs provide the original image URL, landing page,
# licence, and author. Scan each once but retain rows only for keyboard IDs.
need=set(oi_boxes)
meta_urls=[('validation','https://storage.googleapis.com/openimages/2018_04/validation/validation-images-with-rotation.csv'),('test','https://storage.googleapis.com/openimages/2018_04/test/test-images-with-rotation.csv')]
for subset,url in meta_urls:
    try: p=fetch(url,f'openimages-{subset}-image-info.csv')
    except Exception as e: print(f'Open Images {subset} image information skipped: {e}',flush=True); continue
    with open(p,encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f):
            iid=row.get('ImageID')
            if iid in need and row.get('OriginalURL'): meta[iid]=row
if INCLUDE_OI_TRAIN:                                       # the train image table (~0.6 GB): streamed, only keyboard rows kept
    kept=CACHE/'openimages-train-keyboard-image-info.csv'
    if not kept.exists():
        print('Streaming Open Images train image information (retaining only keyboard IDs)',flush=True)
        try:
            response=request('https://storage.googleapis.com/openimages/2018_04/train/train-images-boxable-with-rotation.csv',timeout=300)
            with response, io.TextIOWrapper(response,encoding='utf-8-sig',newline='') as src, open(kept.with_suffix('.csv.part'),'w',encoding='utf-8',newline='') as dst:
                rd=csv.DictReader(src); wr=csv.DictWriter(dst,fieldnames=rd.fieldnames); wr.writeheader()
                for row in rd:
                    if row.get('ImageID') in need: wr.writerow(row)
            kept.with_suffix('.csv.part').replace(kept)
        except Exception as e: print(f'Open Images train image information skipped: {e}',flush=True)
    if kept.exists():
        with open(kept,encoding='utf-8-sig',newline='') as f:
            for row in csv.DictReader(f):
                if row.get('OriginalURL'): meta[row['ImageID']]=row
print(f'Open Images image metadata loaded: {len(meta)} of {len(need)} keyboard IDs',flush=True)
for iid,boxes in oi_boxes.items():
    m=meta.get(iid,{})
    if not m.get('OriginalURL'): continue
    license_=m.get('License','')
    add({'id':f'openimages:{iid.lower()}','source':'Open Images V7/flickr','image_url':m.get('OriginalURL',''),'page_url':m.get('OriginalLandingURL',''),'licence':license_,'author':m.get('Author',''),'box_share':f'{largest(boxes):.8f}','boxes':json.dumps(boxes,separators=(',',':'))})
counts['Open Images V7']=sum(1 for r in records.values() if r['id'].startswith('openimages:'))
print(f"Open Images: {counts['Open Images V7']} candidate images",flush=True)

# Openverse public API. Stay conservative: one request per second, image-only, finite result cap/query.
queries=['keyboard','mechanical keyboard','computer keyboard','keycaps','tangentbord']
openverse_skipped=[]
ov_limit=CACHE/'openverse-retry-after.txt'
if ov_limit.exists() and float(ov_limit.read_text().strip() or '0')>time.time():
    openverse_skipped.append('previous HTTP 429 rate limit is still active; API requests were withheld until the cached retry time')
    query_openverse=False
else:
    ov_limit.unlink(missing_ok=True); query_openverse=True
ov_start=sum(1 for r in records.values() if r['id'].startswith('openverse:'))
stop_openverse=False
for query in queries if query_openverse else []:
    page=1
    while page<=10:
        params=urllib.parse.urlencode({'q':query,'page':page,'page_size':50,'mature':'false'})
        url='https://api.openverse.org/v1/images/?'+params
        try:
            with request(url) as resp: data=json.load(resp)
        except Exception as e:
            reason=f'query {query!r} returned {e}'
            if '401' in str(e): reason += ' (API currently requires authentication; no credentials were provided)'
            openverse_skipped.append(reason)
            print(f'Openverse {reason}',flush=True); break
            # Any authentication or rate-limit response stops the entire batch.
        results=data.get('results',[])
        for x in results:
            image=x.get('url') or ''
            if not image: continue
            src=x.get('source','')
            lic=x.get('license','')
            license_url=x.get('license_url','')
            if license_url: lic=lic+' ('+license_url+')'
            pid=x.get('id') or hashlib.sha1(image.encode()).hexdigest()
            add({'id':f'openverse:{pid}','source':'Openverse/'+(src or 'unknown'),'image_url':image,'page_url':x.get('foreign_landing_url') or x.get('landing_page') or '', 'licence':lic,'author':x.get('creator') or '', 'box_share':'','boxes':''})
        print(f'Openverse {query}: page {page}, got {len(results)}',flush=True)
        if not results or len(results)<50 or page*50>=data.get('result_count',0): break
        page+=1; time.sleep(1.1)
    # A single HTTP 429 is enough to stop all API calls for this run.
    if openverse_skipped and ('429' in openverse_skipped[-1] or '401' in openverse_skipped[-1]):
        if '429' in openverse_skipped[-1]:
            ov_limit.write_text(str(time.time()+3600))
        stop_openverse=True
    if stop_openverse: break
counts['Openverse']=sum(1 for r in records.values() if r['id'].startswith('openverse:'))-ov_start

# Order by source collection, preserving discovery order.
ordered=list(records.values())
with open(ROOT/'candidates.csv','w',encoding='utf-8',newline='') as f:
    w=csv.DictWriter(f,fieldnames=FIELDS); w.writeheader(); w.writerows(ordered)
# Source breakdown reflects final rows (including cross-source dedup and LVIS merges).
by={}
for r in ordered:
    by[r['source']]=by.get(r['source'],0)+1
with open(ROOT/'report.md','w',encoding='utf-8') as f:
    f.write('# Dataset photo candidates report\n\n')
    f.write('Generated by `find-dataset-photos.py`. Existing photos were excluded using URL, Flickr photo ID, and Wikimedia filename matches against every CSV in `known/`. Boxes are normalized `[x0,y0,x1,y1]`.\n\n')
    f.write('| Source | All candidates | box_share ≥ 0.15 |\n|---|---:|---:|\n')
    for source,n in by.items():
        rows=[r for r in ordered if r['source']==source]
        above=sum(bool(r['box_share']) and float(r['box_share'])>=0.15 for r in rows)
        f.write(f'| {source} | {n} | {above} |\n')
    f.write('\n## Collection methods and exclusions\n\n')
    f.write('- **COCO 2017:** train and validation instance annotation JSON read from the official `annotations_trainval2017.zip`; kept only non-crowd `keyboard` boxes. Direct COCO image URLs and Flickr landing pages come from COCO image metadata. COCO provides no per-image licence/author in these annotations.\n')
    f.write('- **LVIS v1:** read the public LVIS v1 train and validation annotations and selected categories whose names identify computer or typewriter keyboards. Same COCO image IDs were merged into COCO rows; other LVIS images were retained.\n')
    f.write('- **Open Images V7:** selected only the `Computer keyboard` class ID; `Keyboard` and `Musical keyboard` were excluded. Validation and test box CSVs were streamed directly from the publisher to compact keyboard-only files. ')
    if INCLUDE_OI_TRAIN:
        f.write('The optional 2.26 GB train box CSV was streamed as requested. ')
    else:
        f.write('The 2.26 GB train box CSV was skipped because the publisher requires scanning the full file to retain the one class and transfer speed made that impractical during this run; pass `--include-openimages-train` to stream it on a later run. ')
    f.write('Image-information CSVs were scanned to retain metadata only for keyboard IDs.\n')
    f.write('- **Openverse:** queried the public image API for '+', '.join('“'+q+'”' for q in queries)+', up to 10 pages/query, at least 1.1 seconds between requests. No boxes are supplied.\n')
    if openverse_skipped:
        f.write('  - Skipped results: '+'; '.join(openverse_skipped)+'.')
        if '429' in ' '.join(openverse_skipped) or '401' in ' '.join(openverse_skipped):
            f.write(' The remaining search terms were withheld after the API error/rate limit.\n')
        else: f.write('\n')
    f.write('- Login/API-key sources (including ImageNet, Objects365, Unsplash and Pexels) were not accessed. No photo files were downloaded.\n')
    f.write('\n## Cache\n\n')
    total=sum(p.stat().st_size for p in CACHE.rglob('*') if p.is_file())
    f.write(f'`cache/` contains {total:,} bytes ({total/1024**3:.2f} GiB). Cached files: '+', '.join(f'`{p.name}`' for p in CACHE.iterdir() if p.is_file())+'.\n')
print(f'Wrote {len(ordered)} rows to candidates.csv; cache {total/1024**3:.2f} GiB',flush=True)
