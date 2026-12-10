"""爬指定若干子树（含 search 快捷与 rf_path 重定向）。"""
import json, os, sys, time, urllib.parse, urllib.request
BASE="https://deepsid.chordian.net/"; UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
OUT=sys.argv[1]; ROOTS=sys.argv[2].split("|")
tree=json.load(open(OUT,encoding="utf-8")) if os.path.exists(OUT) else {}

def call(params, tries=14):
    q=urllib.parse.urlencode(params); last=None
    for a in range(tries):
        try:
            r=urllib.request.Request(BASE+"php/music.php?"+q,
                headers={"User-Agent":UA,"X-Requested-With":"XMLHttpRequest","Referer":BASE})
            return json.load(urllib.request.urlopen(r,timeout=120))
        except Exception as e:
            last=e; time.sleep(min(2*(a+1),20))
    print("FAIL",params.get("folder"),last,file=sys.stderr,flush=True); return None

def listing(f): return call({"folder":f,"searchType":"#all#","searchQuery":"","searchHere":0,"page":1})
def search(kind,q):
    out=[];p=1
    while True:
        d=call({"folder":"","searchType":kind,"searchQuery":q,"searchHere":0,"page":p})
        if not d: return out
        out+= [f["filename"] for f in d.get("files",[])]
        if p>=(d.get("pages") or 1): break
        p+=1; time.sleep(0.15)
    return out

queue=[r for r in ROOTS if r not in tree]; seen=set(tree)
while queue:
    folder=queue.pop(0)
    if folder in tree: continue
    d=listing(folder)
    if d is None:
        queue.append(folder); time.sleep(2); continue
    node={"folders":[], "files":[f["filename"] for f in d.get("files",[])]}
    for s in d.get("folders",[]):
        name=s["foldername"]; p=folder+"/"+name
        node["folders"].append(name)
        if p in tree or p in seen: continue
        if s.get("ss_type"):
            tree[p]={"folders":[],"files":search(s["ss_type"],s["ss_query"]),"search":True}; seen.add(p)
        elif s.get("rf_path"):
            rp="/"+s["rf_path"]
            rd=listing(rp)
            tree[p]={"folders":[], "files":[f["filename"] for f in rd["files"]] if rd else [],
                     "redirect":s["rf_path"], "filescount":s.get("filescount",0)}
            seen.add(p)
        else:
            seen.add(p); queue.append(p)
    tree[folder]=node
    if len(tree)%20==0:
        json.dump(tree,open(OUT,"w",encoding="utf-8"),ensure_ascii=False)
        print(f"nodes={len(tree)} queue={len(queue)}",file=sys.stderr,flush=True)
    time.sleep(0.1)
json.dump(tree,open(OUT,"w",encoding="utf-8"),ensure_ascii=False)
print("DONE nodes",len(tree))
