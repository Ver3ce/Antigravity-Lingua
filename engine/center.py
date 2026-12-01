import json
import os
from pathlib import Path
from tkinter import ttk, messagebox, simpledialog, filedialog
from .user_data import user_call, parse_import


class Center(ttk.Frame):
    def __init__(self, book):
        super().__init__(book,padding=14)
        self.book=book
        self.signature=None
        self.rows={}
        views=ttk.Notebook(self)
        views.pack(fill='both',expand=True)
        self.views=views
        self.tables=[]
        for label in ('待补译','已补译'):
            frame=ttk.Frame(views)
            views.add(frame,text=label)
            tree=ttk.Treeview(frame,columns=('text','field','zh'),show='headings',selectmode='browse')
            for col,title,width in [('text','英文原文',300),('field','来源',130),('zh','中文译文',200)]:
                tree.heading(col,text=title);tree.column(col,width=width,minwidth=60)
            scroll=ttk.Scrollbar(frame,orient='vertical',command=tree.yview)
            tree.configure(yscrollcommand=scroll.set)
            scroll.pack(side='right',fill='y');tree.pack(fill='both',expand=True)
            tree.bind('<Double-1>',lambda _:self.act(self.edit))
            self.tables.append(tree)
        self.status=ttk.Label(self,text='从客户端顶部或托盘的「汉化工具」开启拾取模式，收录英文，再到这里补译。')
        self.status.pack(anchor='w',pady=6)
        for actions in [
            [('一键复制给 AI 补译',self.copy),('一键粘贴导入并生效',self.paste),('手填译文',self.edit)],
            [('删除选中项',self.remove),('导出补译包',self.export),('重置本地补译',self.reset)]]:
            bar=ttk.Frame(self);bar.pack(fill='x')
            for title,fn in actions:
                ttk.Button(bar,text=title,command=lambda f=fn:self.act(f)).pack(side='left',padx=2,pady=2)
        book.bind('<<NotebookTabChanged>>',lambda _:self.poll(False),add='+')
        self.after(1200,self.poll)

    def poll(self,reschedule=True):
        if self.book.select()==str(self):
            base=Path(os.environ['LOCALAPPDATA'])/'Antigravity-Lingua'
            try:
                sig=tuple(p.stat().st_mtime_ns if p.exists() else None for p in
                          [base/'user-overrides.json',base/'user-inbox.json'])
                if sig!=self.signature:self.refresh();self.signature=sig
            except (ValueError,OSError) as e:self.status.configure(text=str(e)[:100])
        if reschedule:self.after(1200,self.poll)

    def act(self,fn):
        try:fn();self.refresh()
        except Exception as e:messagebox.showerror('补译未完成',str(e),parent=self)

    def refresh(self):
        state=user_call('read')
        for tree in self.tables:tree.delete(*tree.get_children())
        self.rows={}
        def add(i,r,zh):
            tree=self.tables[i]
            key=tree.insert('', 'end',values=(r['text'],r.get('field') or '界面',zh))
            self.rows[i,key]=(r,zh)
        for r in state['inbox']:
            if r['status']=='pending':add(0,r,'')
        o=state['overrides']
        for f,m in [('',o['ui']),*o['dynamic'].items()]:
            for text,zh in m.items():add(1,dict(text=text,field=f),zh)

    def chosen(self):
        i=self.views.index('current');sel=self.tables[i].selection()
        if not sel:raise ValueError('请先选择一个词条')
        return i,*self.rows[i,sel[0]]

    def edit(self):
        _,r,zh=self.chosen()
        value=simpledialog.askstring('手填补译',r['text'],initialvalue=zh,parent=self)
        if value is None:return
        pack={'ui':{},'dynamic':{}}
        (pack['dynamic'].setdefault(r['field'],{}) if r['field'] else pack['ui'])[r['text']]=value
        user_call('import',pack);self.status.configure(text='译文已保存。')

    def remove(self):
        i,r,_=self.chosen()
        if messagebox.askyesno('删除选中项','删除「'+r['text']+'」？',parent=self):
            user_call('delete',r) if i else user_call('drop',r['id'])

    def reset(self):
        if messagebox.askyesno('重置本地补译','清空全部个人译文？已收录的英文将重新待译。',parent=self):
            user_call('reset')

    def copy(self):
        self.clipboard_clear();self.clipboard_append(user_call('prompt'))
        self.status.configure(text='已复制指令和待译项，可直接粘贴给 AI。')

    def paste(self):
        user_call('import',parse_import(self.clipboard_get()))
        self.status.configure(text='译文已校验并导入。')

    def export(self):
        path=filedialog.asksaveasfilename(parent=self,initialfile='我的补译包.json',defaultextension='.json')
        if path:Path(path).write_text(json.dumps(user_call('read')['overrides'],ensure_ascii=False,indent=2),'utf8')

