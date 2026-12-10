import json, os, sys, time, urllib.parse, urllib.request
BASE="https://deepsid.chordian.net/"; UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
OUT=sys.argv[1]
tree = json.load(open(OUT,encoding='utf-8')) if os.path.exists(OUT) else {}

def api(folder, tries=10):
    q=urllib.parse.urlencode({"folder":folder,"searchType":"#all#","searchQuery":"",
                              "searchHere":0,"page":1})
    last=None
    for a in range(tries):
        try:
            r=urllib.request.Request(BASE+"php/music.php?"+q, headers={
                "User-Agent":UA,"X-Requested-With":"XMLHttpRequest","Referer":BASE})
            return json.load(urllib.request.urlopen(r,timeout=120))
        except Exception as e:
            last=e; time.sleep(2.0*(a+1))
    print("FAIL",folder,last,file=sys.stderr,flush=True); return None

def children(folder, names):
    return [ (folder+"/"+s) if folder else "/"+s for s in names ]

queue=[]
for f,v in tree.items():
    for p in children(f, v["folders"]):
        if p not in tree: queue.append(p)
if not tree: queue=[""]

while queue:
    folder=queue.pop(0)
    if folder in tree: continue
    d=api(folder)
    if d is None: continue
    tree[folder]={"folders":[s["foldername"] for s in d.get("folders",[])],
                  "files":[f["filename"] for f in d.get("files",[])]}
    for p in children(folder, tree[folder]["folders"]):
        if p not in tree: queue.append(p)
    if len(tree)%20==0:
        json.dump(tree,open(OUT,"w",encoding='utf-8'),ensure_ascii=False)
        print(f"folders={len(tree)} queue={len(queue)} files={sum(len(v['files']) for v in tree.values())}",file=sys.stderr,flush=True)
    time.sleep(0.2)
json.dump(tree,open(OUT,"w",encoding='utf-8'),ensure_ascii=False)
print("DONE folders",len(tree),"files",sum(len(v['files']) for v in tree.values()))
