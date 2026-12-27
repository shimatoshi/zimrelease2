#!/usr/bin/env python3
"""HTML -> self-contained searchable ZIM.
Remote <img> are inlined as data URIs. Relative src/href that point to files next to the HTML
(e.g. content/<slug>/fig1.jpg, content/<slug>/paper.pdf) are packed as ZIM entries at the same path."""
import argparse, base64, mimetypes, os, re, time, urllib.parse, urllib.request
from datetime import date
from libzim.writer import Creator, Item, StringProvider, FileProvider, Hint
LANG_MAP={"ja":"jpn","en":"eng"}
UA="zimrelease2-ci/1.0 (https://github.com/shimatoshi/zimrelease2)"   # Wikimedia は説明つきの UA でないと 429/403 を返す
def extract_title(html):
    m=re.search(r"<title[^>]*>(.*?)</title>",html,re.S|re.I)
    return m.group(1).strip() if m else "Untitled"
def fetch(url,tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":UA}),timeout=60) as r:
                return r.read(),(r.headers.get_content_type() or "").lower()
        except urllib.error.HTTPError as e:
            if e.code not in (429,500,502,503,504) or i==tries-1: raise
            time.sleep(min(int(e.headers.get("Retry-After") or 0) or 5*2**i,60))
def inline_remote_images(html):
    pat=re.compile(r'(<img\b[^>]*?\bsrc\s*=\s*)(["\'])(https?://[^"\']+)\2',re.I); cache={}
    def repl(m):
        url=m.group(3)
        try:
            if url not in cache:
                raw,ctype=fetch(url)
                if not ctype.startswith("image/"): ctype=mimetypes.guess_type(url.split("?")[0])[0] or "application/octet-stream"
                if not ctype.startswith("image/"): raise ValueError("not image")
                cache[url]=f"data:{ctype};base64,"+base64.b64encode(raw).decode()
            return m.group(1)+m.group(2)+cache[url]+m.group(2)
        except Exception as e:
            print("WARNING",url,e); return m.group(0)
    return pat.sub(repl,html)
def autolink(html):
    """<a> の外で文字のまま書かれた URL をリンクにする(style・script・タグの属性には触れない)。"""
    out,depth,skip=[],0,False
    for part in re.split(r"(<[^>]+>)",html):
        if part.startswith("<"):
            m=re.match(r"<(/?[a-zA-Z0-9]+)",part); tag=m.group(1).lower() if m else ""
            if tag=="a": depth+=1
            elif tag=="/a": depth=max(0,depth-1)
            elif tag in ("style","script"): skip=True
            elif tag in ("/style","/script"): skip=False
            out.append(part)
        elif depth or skip: out.append(part)
        else: out.append(re.sub(r"https?://[^\s<>\"'）」、。]+",lambda m:f'<a href="{m.group(0)}">{m.group(0)}</a>',part))
    return "".join(out)
def local_assets(html,base):
    """HTML から相対参照されていて、base の下に実在するファイル {ZIM内のパス: ファイル}。"""
    base=os.path.abspath(base); out={}
    for m in re.finditer(r'\b(?:src|href)\s*=\s*(["\'])(.*?)\1',html,re.I|re.S):
        u=m.group(2).split("#")[0].split("?")[0]
        if not u or re.match(r"[a-z][a-z0-9+.-]*:|/",u,re.I): continue
        f=os.path.normpath(os.path.join(base,urllib.parse.unquote(u)))
        if f.startswith(base+os.sep) and os.path.isfile(f): out[os.path.relpath(f,base).replace(os.sep,"/")]=f
    return out
class HtmlItem(Item):
    def __init__(self,path,title,html): super().__init__(); self.p,self.t,self.h=path,title,html
    def get_path(self): return self.p
    def get_title(self): return self.t
    def get_mimetype(self): return "text/html"
    def get_contentprovider(self): return StringProvider(self.h)
    def get_hints(self): return {Hint.FRONT_ARTICLE:True}
class FileItem(Item):
    def __init__(self,path,file): super().__init__(); self.p,self.f=path,file
    def get_path(self): return self.p
    def get_title(self): return os.path.basename(self.p)
    def get_mimetype(self): return mimetypes.guess_type(self.f)[0] or "application/octet-stream"
    def get_contentprovider(self): return FileProvider(self.f)
    def get_hints(self): return {Hint.FRONT_ARTICLE:False}
def main():
    p=argparse.ArgumentParser(); p.add_argument("input"); p.add_argument("output"); p.add_argument("--title"); p.add_argument("--lang",default="ja"); a=p.parse_args()
    html=autolink(inline_remote_images(open(a.input,encoding="utf-8").read())); title=a.title or extract_title(html); lang=LANG_MAP.get(a.lang,a.lang)
    assets={k:v for k,v in local_assets(html,os.path.dirname(a.input)).items() if k!="index.html"}
    c=Creator(a.output).config_indexing(True,lang)
    with c:
        c.set_mainpath("index.html"); c.add_item(HtmlItem("index.html",title,html))
        for k,f in assets.items(): print("asset",k,os.path.getsize(f)); c.add_item(FileItem(k,f))
        for k,v in [("Title",title[:30]),("Name",os.path.splitext(os.path.basename(a.output))[0]),("Tags","_ftindex:yes"),("Language",lang),("Date",date.today().isoformat()),("Description",title[:80]),("Creator","zimrelease2-ci"),("Publisher","zimrelease2-ci")]: c.add_metadata(k,v)
if __name__=="__main__": main()
