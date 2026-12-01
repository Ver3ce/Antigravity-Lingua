from html.parser import HTMLParser
import html
import re

class DisplayHTML(HTMLParser):
    def __init__(self,source,words):
        super().__init__(convert_charrefs=False)
        self.source=source
        self.lines=[0]+[m.end() for m in re.finditer("\n",source)]
        self.block=[]
        self.entries=[]
        self.edits=[]
        self.words=words
        self.feed(source)
        self.close()

    def source_offset(self):
        line,col=self.getpos()
        return self.lines[line-1]+col

    def offer(self,start,raw,attr=False):
        en=html.unescape(raw)
        if not re.search(r"[A-Za-z]",en) or "{#" in en or len(en)>1800:
            return
        self.entries.append(en)
        if en in self.words:
            self.edits.append((start,start+len(raw),html.escape(self.words[en],quote=attr)))

    def handle_starttag(self,tag,attrs):
        if tag in {"script","style","textarea","pre","code","kbd","samp","svg"}: self.block.append(tag)
        if self.block: return
        raw=self.get_starttag_text()
        # HTMLParser already recognized this as a single start tag. Tokenize *all*
        # attribute values so quoted markup inside other attributes is never visited.
        for m in re.finditer(r'''([:\w-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))''',raw):
            if m[1].lower() not in {"title","aria-label","placeholder","alt"}:continue
            idx=next(i for i in (2,3,4) if m[i] is not None)
            self.offer(self.source_offset()+m.start(idx),m[idx],True)

    def handle_endtag(self,tag):
        if self.block and tag==self.block[-1]:self.block.pop()

    def handle_data(self,data):
        if self.block:return
        t=data.strip()
        if t:self.offer(self.source_offset()+len(data)-len(data.lstrip()),t)

    def render(self):
        s=self.source
        for a,b,v in reversed(self.edits):s=s[:a]+v+s[b:]
        return s
