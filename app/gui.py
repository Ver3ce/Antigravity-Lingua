import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
if not getattr(sys, "frozen", False):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine.catalog import ROOT
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import winreg
from engine.transaction import VERSION, occupied, operate, status

def detect():
    paths=[Path(os.environ.get("LOCALAPPDATA",Path.home()/"AppData/Local"))/"Programs"/"antigravity",Path.home()/"AppData/Local/Programs/antigravity"]
    paths.extend(Path(os.environ[k])/"Antigravity" for k in ("ProgramFiles","ProgramFiles(x86)") if k in os.environ)
    for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
        for key in (r"Software\Microsoft\Windows\CurrentVersion\Uninstall",r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"):
            try:
                with winreg.OpenKey(hive,key) as base:
                    for i in range(winreg.QueryInfoKey(base)[0]):
                        try:
                            with winreg.OpenKey(base,winreg.EnumKey(base,i)) as sub:
                                if "antigravity" not in winreg.QueryValueEx(sub,"DisplayName")[0].lower():continue
                                for field in ("InstallLocation","DisplayIcon"):
                                    try:
                                        p=Path(winreg.QueryValueEx(sub,field)[0].split(",")[0].strip('"'))
                                        paths.append(p.parent if p.suffix.lower()==".exe" else p)
                                    except OSError:pass
                        except OSError:continue
            except OSError:pass
    for p in paths:
        if (p/"Antigravity.exe").is_file() and (p/"resources/app.asar").is_file():return str(p)
    script="""$ws=New-Object -ComObject WScript.Shell
foreach ($d in 'Desktop','CommonDesktopDirectory','Programs','CommonPrograms') {
  $folder=[Environment]::GetFolderPath($d)
  if ($folder) {Get-ChildItem -LiteralPath $folder -Recurse -Filter '*Antigravity*.lnk' -ErrorAction SilentlyContinue | ForEach-Object {$ws.CreateShortcut($_.FullName).TargetPath}}
"""
    try:
        exe=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
        proc=subprocess.run([str(exe),"-NoProfile","-NonInteractive","-Command","[Console]::OutputEncoding=[Text.Encoding]::UTF8\n"+script],capture_output=True,timeout=12,creationflags=subprocess.CREATE_NO_WINDOW)
        for line in proc.stdout.decode("utf8","replace").splitlines():
            p=Path(line.strip()).parent
            if (p/"resources/app.asar").is_file():return str(p)
    except (OSError,subprocess.SubprocessError):pass
    return ""

class App:
    def __init__(self,window,auto=True):
        self.w=window;self.events=queue.Queue();self.snapshot=None;self.busy=False;self.task=0;self.timer=None
        w=window;w.title("Antigravity 简中补丁");w.geometry("770x575");w.minsize(670,510)
        s=ttk.Style(w);s.theme_use("clam");bg="#f7f8fb";w.configure(bg=bg)
        s.configure(".",font=("Microsoft YaHei UI",10),background=bg,foreground="#1c2c40")
        s.configure("Hero.TLabel",font=("Microsoft YaHei UI",22,"bold"),foreground="#132b46")
        s.configure("Hint.TLabel",foreground="#52677c");s.configure("Number.TLabel",font=("Microsoft YaHei UI",12,"bold"))
        s.configure("TButton",padding=(10,7));s.configure("Go.TButton",background="#205a89",foreground="white",padding=(25,10))
        s.map("Go.TButton",background=[("disabled","#899ba9"),("active","#184568")])
        s.configure("Horizontal.TProgressbar",background="#34847a",troughcolor="#dde7ed")
        from engine.center import Center
        book=ttk.Notebook(w);book.pack(fill="both",expand=True)
        outer=ttk.Frame(book,padding=(26,16));book.add(outer,text="汉化与还原")
        book.add(Center(book),text="漏译补译");outer.columnconfigure(0,weight=1)
        ttk.Label(outer,text="Antigravity 简中补丁",style="Hero.TLabel").grid(row=0,sticky="w")
        ttk.Label(outer,text="Windows 本地版    ·    补丁 "+VERSION,style="Hint.TLabel").grid(row=1,sticky="w",pady=(1,14))
        ttk.Label(outer,text="客户端安装目录").grid(row=2,sticky="w")
        pathrow=ttk.Frame(outer);pathrow.grid(row=3,sticky="ew",pady=5);pathrow.columnconfigure(0,weight=1)
        self.path=tk.StringVar();self.pathbox=ttk.Entry(pathrow,textvariable=self.path);self.pathbox.grid(row=0,column=0,sticky="ew",ipady=4)
        self.browse=ttk.Button(pathrow,text="浏览…",command=self.choose);self.browse.grid(row=0,column=1,padx=(6,0))
        self.refresh=ttk.Button(pathrow,text="重新检测",command=self.check);self.refresh.grid(row=0,column=2,padx=(6,0))
        cards=ttk.Frame(outer);cards.grid(row=4,sticky="ew",pady=(12,15))
        self.fields=[]
        for i,label in enumerate(["客户端版本","当前状态","官方原版备份"]):
            cards.columnconfigure(i,weight=1)
            ttk.Label(cards,text=label,style="Hint.TLabel").grid(row=0,column=i,sticky="w")
            var=tk.StringVar(value="待检测");self.fields.append(var)
            ttk.Label(cards,textvariable=var,style="Number.TLabel").grid(row=1,column=i,sticky="w",pady=(4,2))
        self.msg=tk.StringVar(value="选择安装目录后即可检测。")
        ttk.Label(outer,textvariable=self.msg,wraplength=650).grid(row=5,sticky="ew")
        self.progress=ttk.Progressbar(outer,maximum=100);self.progress.grid(row=6,sticky="ew",pady=(9,13))
        row=ttk.Frame(outer);row.grid(row=7,sticky="w")
        self.apply=ttk.Button(row,text="一键汉化",style="Go.TButton",command=lambda:self.start("apply"));self.apply.pack(side="left")
        self.restore=ttk.Button(row,text="一键还原",command=lambda:self.start("restore"));self.restore.pack(side="left",padx=9)
        self.toggle=ttk.Button(outer,text="展开诊断日志",command=self.logs);self.toggle.grid(row=8,sticky="w",pady=(11,0))
        self.panel=ttk.Frame(outer);self.panel.grid(row=9,sticky="nsew",pady=6);self.panel.columnconfigure(0,weight=1);self.panel.rowconfigure(0,weight=1);outer.rowconfigure(9,weight=1)
        self.log=tk.Text(self.panel,height=5,state="disabled",wrap="word",font=("Microsoft YaHei UI",9));self.log.grid(row=0,column=0,sticky="nsew",columnspan=2)
        ttk.Button(self.panel,text="复制日志",command=self.copy).grid(row=1,column=0,sticky="w");ttk.Button(self.panel,text="导出日志…",command=self.export).grid(row=1,column=1,sticky="e")
        self.panel.grid_remove();self.controls()
        self.path.trace_add("write",self.changed);w.protocol("WM_DELETE_WINDOW",self.close)
        w.after(75,self.poll)
        if auto:self.worker(lambda:("detect",detect()))
    def worker(self,fn):
        def run():
            try:self.events.put(fn())
            except Exception as e:self.events.put(("error",str(e)))
        threading.Thread(target=run,daemon=True).start()
    def controls(self):
        ok=self.snapshot and self.snapshot.get("clean") and not self.busy and not self.snapshot.get("running")
        for btn in (self.apply,self.restore):btn.configure(state="normal" if ok else "disabled")
        for item in (self.pathbox,self.browse,self.refresh):item.configure(state="disabled" if self.busy else "normal")
    def changed(self,*_):
        if self.timer:self.w.after_cancel(self.timer)
        self.task+=1;self.snapshot=None;self.controls();self.timer=self.w.after(400,self.check)
    def choose(self):
        p=filedialog.askdirectory(title="选择 Antigravity 安装目录")
        if p:self.path.set(p)
    def check(self,keep=False):
        self.timer=None;self.task+=1;num=self.task;p=self.path.get().strip()
        if not keep:self.msg.set("正在检测…" if p else "请选择安装目录。")
        self.snapshot=None;self.controls()
        def inspect():
            try:
                if not p:raise ValueError("请选择安装目录。")
                st=status(p);st["running"]=occupied(st["root"]);return ("status",num,st,keep)
            except (OSError,ValueError,KeyError) as e:return ("invalid",num,str(e))
        self.worker(inspect)
    def append(self,t):
        self.log.configure(state="normal");self.log.insert("end",t+"\n");self.log.see("end");self.log.configure(state="disabled")
    def start(self,action):
        st=self.snapshot
        if not st or self.busy:return
        approved=None
        if st["state"]=="foreign":
            if not messagebox.askyesno("检测到已有第三方修改","建议先卸载旧汉化。已找到经过校验的官方原包。\n\n继续将另存现有修改，并使用干净原包执行操作。已有 .bak 将受到保护。继续吗？",default="no"):return
            approved=st["actual"]
        self.task+=1;self.busy=True;self.controls();self.progress["value"]=0
        self.append("开始汉化" if action=="apply" else "开始恢复官方原版")
        self.worker(lambda:("done",action,operate(st["root"],action,lambda t,n:self.events.put(("step",t,n)),approved)))
    def poll(self):
        while not self.events.empty():
            e=self.events.get();k=e[0]
            if k=="detect" and not self.path.get():self.path.set(e[1])
            elif k=="invalid" and e[1]==self.task:
                for v in self.fields:v.set("—")
                self.msg.set(e[2]);self.controls()
            elif k=="status" and e[1]==self.task:
                st=e[2];self.snapshot=st
                for v,x in zip(self.fields,[st["version"],{"original":"官方原版","upgraded":"客户端已升级","foreign":"已有第三方修改","patched":"已汉化 "+st["patch"],"damaged":"汉化包需修复"}[st["state"]],"已校验" if st["backup"] else "待创建"]):v.set(x)
                if st["running"]:self.msg.set("客户端正在运行。请保存工作并完全退出，然后点击“重新检测”。")
                elif not e[3]:self.msg.set("找不到可验证的官方原包，请先修复安装。" if not st["clean"] else "可从已验证的官方原包继续。" if st["state"]=="foreign" else "环境已就绪。")
                self.controls()
            elif k=="step":self.msg.set(e[1]);self.progress["value"]=e[2];self.append(e[1])
            elif k=="done":
                self.busy=False;d=e[2];t=("汉化完成。已翻译 %d 处，保留 %d 处，未收录 %d 处。"%(d["translated"],d["retained"],d["unknown"])) if e[1]=="apply" else "已恢复官方原版，SHA-256 校验通过。"
                self.msg.set(t);self.append(t);self.check(True)
            elif k=="error":
                self.busy=False;self.append(e[1]);self.msg.set(e[1]);self.controls();messagebox.showerror("操作未完成",e[1]);self.check(True)
        self.w.after(75,self.poll)
    def logs(self):
        if self.panel.winfo_ismapped():self.panel.grid_remove();self.toggle.configure(text="展开诊断日志")
        else:self.panel.grid();self.toggle.configure(text="收起诊断日志")
    def copy(self):self.w.clipboard_clear();self.w.clipboard_append(self.log.get("1.0","end-1c"))
    def export(self):
        p=filedialog.asksaveasfilename(defaultextension=".txt",initialfile="Antigravity-Lingua-诊断.txt")
        if p:Path(p).write_text(self.log.get("1.0","end-1c"),"utf-8-sig")
    def close(self):
        if self.busy:messagebox.showinfo("操作进行中","请等待当前操作完成。");return
        self.w.destroy()

if __name__=="__main__":
    win=tk.Tk()
    win.iconbitmap(default=str(ROOT/"assets/app.ico"))
    win.iconbitmap(str(ROOT/"assets/app.ico"))
    if len(sys.argv) in (3,4) and sys.argv[1]=="--self-test":
        win.withdraw()
        try:
            from engine.catalog import catalog,ROOT
            App(win,False);win.update_idletasks()
            words,_,dyn=catalog()
            node=ROOT/"runtime/node.exe"
            result=subprocess.run([str(node),"--expose-internals","-e","console.log(require('internal/deps/acorn/acorn/dist/acorn').version)"],capture_output=True,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
            import ctypes
            hwnd=win.winfo_id()
            hwnd=ctypes.windll.user32.GetParent(hwnd) or hwnd
            icon_loaded=any(ctypes.windll.user32.SendMessageW(hwnd,0x007F,size,0) for size in (0,1))
            if not icon_loaded:raise RuntimeError("窗口图标自检失败")
            report=dict(icon=True,gui=True,words=len(words),fields=list(dyn),acorn=result.stdout.decode().strip())
            if len(sys.argv)==4:
                import tempfile
                from engine.archive import Asar,sha
                from engine.compiler import compile_local,collect
                st=status(sys.argv[3])
                archive=Asar(st["clean"].read_bytes())
                with tempfile.TemporaryDirectory() as temp:
                    raw,web,details=compile_local(archive,st["server"],Path(temp),lambda *_:None)
                    finished=Asar(raw)
                    finished.check(st["external"])
                    actual=collect(finished,st["server"],Path(temp)/"audit",web)[3]["reported"]
                    report.update(patched=sha(raw),zip=sha(web),rescan=actual==details["after"],
                                  remaining=[x["word"] for x in actual if x["word"] in words])
            Path(sys.argv[2]).write_text(json.dumps(report),"utf8")
        finally:win.destroy()
    else:
        App(win);win.mainloop()
