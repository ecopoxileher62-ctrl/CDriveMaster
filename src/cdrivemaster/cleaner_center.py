from __future__ import annotations
import csv, json, os, queue, threading, tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog, messagebox, simpledialog
from .migration.profiles import discover_migration_profiles
from .migration.windows_cache_cleanup import build_windows_cache_cleanup_plan, execute_windows_cache_cleanup
from .migration.cache_cleanup import restore_cache_cleanup_backup
from .migration.cache_batch import build_cache_cleanup_batch_plan, execute_cache_cleanup_batch
from .gui import format_bytes
from .analysis.execution_center import build_execution_center_overview
from .analysis.space_ledger import record_space_event, default_ledger_path
from .analysis.cleanup_report import build_cleanup_transaction_report
from .analysis.cache_file_preview import summarize_cache_file_preview
from .analysis.cleanup_history import build_history_view, filter_history_events
from .maintenance.delivery_optimization import (
    clear_delivery_optimization_cache, CONFIRM_TOKEN as DO_CONFIRM_TOKEN
)
from .maintenance.windows_component_store import (
    analyze_component_store, run_component_store_cleanup, CONFIRM_TOKEN as DISM_CONFIRM_TOKEN
)

class CacheCleanupCenter:
    def __init__(self, master):
        self.window=tk.Toplevel(master); self.window.title("C Drive Master · 安全瘦身中心")
        self.window.geometry("1080x700"); self.window.minsize(900,600)
        self.events=queue.Queue(); self.busy=False; self.candidates=[]; self.plan=None
        self.backup_parent=tk.StringVar(); self.plan_request=None; self.status=tk.StringVar(value="扫描只读取目录信息，不修改文件。")
        outer=ttk.Frame(self.window,padding=16); outer.pack(fill="both",expand=True)
        ttk.Label(outer,text="安全瘦身中心",font=("Microsoft YaHei UI",18,"bold")).pack(anchor="w")
        ttk.Label(outer,text="选缓存 → 检查空间 → 确认清理    |    请先退出相关应用。缓存跨盘备份；用户临时文件单独确认，永久删除。").pack(anchor="w",pady=(4,10))
        bar=ttk.Frame(outer); bar.pack(fill="x",pady=(0,8))
        self.scan_button=ttk.Button(bar,text="扫描缓存",command=self.scan); self.scan_button.pack(side="left")
        ttk.Button(bar,text="设计软件",command=lambda: self.scan(True)).pack(side="left", padx=4)
        self.temp_preview = None
        self.temp_button = ttk.Button(bar, text="用户临时文件", command=self.review_temp, state="disabled")
        self.temp_button.pack(side="left")
        self.scope = tk.StringVar()
        ttk.Label(outer,textvariable=self.scope,wraplength=840).pack(fill="x")
        ttk.Label(bar,text="备份到其他盘：").pack(side="left",padx=(18,4))
        ttk.Entry(bar,textvariable=self.backup_parent,width=52).pack(side="left",fill="x",expand=True)
        ttk.Button(bar,text="选择目录",command=self.choose_backup).pack(side="left",padx=6)
        self.tree=ttk.Treeview(outer,columns=("app","category","size","risk","path"),show="headings",height=9)
        for col,title,width,anchor in [("app","缓存项目",180,"w"),("category","类别",190,"center"),("size","预检状态",100,"center"),("risk","风险",80,"center"),("path","源目录",470,"w")]:
            self.tree.heading(col,text=title); self.tree.column(col,width=width,anchor=anchor)
        self.tree.pack(fill="both",expand=True); self.tree.bind("<<TreeviewSelect>>",self._selected)
        actions=ttk.Frame(outer); actions.pack(fill="x",pady=10)
        self.plan_button=ttk.Button(actions,text="检查空间和占用",command=self.make_plan,state="disabled"); self.plan_button.pack(side="left")
        self.execute_button=ttk.Button(actions,text="确认清理…",command=self.execute,state="disabled"); self.execute_button.pack(side="left",padx=8)
        ttk.Button(actions,text="恢复已有缓存备份",command=self.restore_backup).pack(side="left",padx=8)
        maintenance = tk.Menu(actions, tearoff=False)
        maintenance.add_command(label="分析 Windows 组件存储", command=self.analyze_component_store)
        maintenance.add_command(label="执行官方组件清理", command=self.cleanup_component_store)
        maintenance.add_command(label="清理传递优化缓存", command=self.cleanup_delivery_optimization)
        ttk.Menubutton(actions, text="系统维护", menu=maintenance).pack(side="right")
        ttk.Button(actions,text="清理历史记录",command=self.open_history).pack(side="left",padx=8)
        self.detail=tk.Text(outer,height=8,wrap="word"); self.detail.pack(fill="both",expand=True)
        self._set_detail("操作步骤：\n1. 扫描并选择一个或多个缓存目录（Ctrl/Shift 多选）。\n2. 选择另一块磁盘上的备份目录。\n3. 生成只读预检，检查占用、容量、文件清单和异常项。\n4. 通过后需两次确认，先备份并逐文件 SHA-256 校验，再清理源缓存。\n\n任何检查为占用、未知、异常或空间不足，都会拒绝执行。")
        ttk.Label(outer,textvariable=self.status,wraplength=1020).pack(anchor="w",pady=(8,0))
        self.backup_parent.trace_add("write", self._selected)
        self.window.after(150,self._poll)
    def open_history(self):
        try:
            view = build_history_view()
        except Exception as exc:
            messagebox.showerror("历史记录读取失败", str(exc), parent=self.window)
            return
        win = tk.Toplevel(self.window)
        win.title("C Drive Master · 清理历史记录")
        win.geometry("1120x720")
        win.minsize(860, 540)
        outer = ttk.Frame(win, padding=12)
        outer.pack(fill="both", expand=True)
        summary = view["summary"]
        summary_text = (
            f"历史事务：{summary['event_count']} 条    "
            f"成功实测事务：{summary['successful_measured_event_count']} 条    "
            f"各卷已归属净变化：{' / '.join(f'{drive} {format_bytes(delta)}' for drive, delta in summary.get('successful_net_free_delta_by_volume', {}).items()) or '无'}    "
            f"未测量：{summary['unmeasured_event_count']} 条    "
            f"失败：{summary['failed_event_count']} 条"
        )
        ttk.Label(outer, text=summary_text, wraplength=1060).pack(anchor="w", pady=(0, 6))
        ttk.Label(outer, text=f"账本位置：{view['ledger_path']}", wraplength=1060).pack(anchor="w", pady=(0, 8))

        filters=ttk.LabelFrame(outer,text="筛选历史记录",padding=8)
        filters.pack(fill="x",pady=(0,8))
        query_var=tk.StringVar()
        status_var=tk.StringVar(value="全部")
        from_var=tk.StringVar()
        to_var=tk.StringVar()
        ttk.Label(filters,text="关键词").grid(row=0,column=0,sticky="w")
        query_entry=ttk.Entry(filters,textvariable=query_var,width=24)
        query_entry.grid(row=0,column=1,padx=(4,12),sticky="w")
        ttk.Label(filters,text="状态").grid(row=0,column=2,sticky="w")
        status_box=ttk.Combobox(filters,textvariable=status_var,values=("全部","成功","失败","未测量"),state="readonly",width=10)
        status_box.grid(row=0,column=3,padx=(4,12),sticky="w")
        ttk.Label(filters,text="开始日期").grid(row=0,column=4,sticky="w")
        ttk.Entry(filters,textvariable=from_var,width=12).grid(row=0,column=5,padx=(4,8),sticky="w")
        ttk.Label(filters,text="结束日期").grid(row=0,column=6,sticky="w")
        ttk.Entry(filters,textvariable=to_var,width=12).grid(row=0,column=7,padx=(4,8),sticky="w")
        count_var=tk.StringVar(value="")
        ttk.Label(filters,textvariable=count_var).grid(row=0,column=8,padx=8,sticky="e")
        filters.columnconfigure(8,weight=1)

        table_frame=ttk.Frame(outer)
        table_frame.pack(fill="both",expand=True)
        columns=("date","action","status","logical","delta","backup","rollback")
        tree=ttk.Treeview(table_frame,columns=columns,show="headings")
        headings=[
            ("date","记录时间",155),("action","操作",180),("status","状态",160),
            ("logical","逻辑大小",105),("delta","空间净变化",120),
            ("backup","备份校验",95),("rollback","回滚",90)
        ]
        for col,title,width in headings:
            tree.heading(col,text=title);tree.column(col,width=width,anchor="w")
        ybar=ttk.Scrollbar(table_frame,orient="vertical",command=tree.yview)
        xbar=ttk.Scrollbar(table_frame,orient="horizontal",command=tree.xview)
        tree.configure(yscrollcommand=ybar.set,xscrollcommand=xbar.set)
        tree.grid(row=0,column=0,sticky="nsew");ybar.grid(row=0,column=1,sticky="ns")
        xbar.grid(row=1,column=0,sticky="ew")
        table_frame.rowconfigure(0,weight=1);table_frame.columnconfigure(0,weight=1)
        event_by_iid={}
        current_rows=[]

        def selected_rows():
            try:
                return filter_history_events(
                    view["display_events"],query=query_var.get(),status=status_var.get(),
                    date_from=from_var.get(),date_to=to_var.get()
                )
            except ValueError as exc:
                messagebox.showwarning("日期范围无效",str(exc),parent=win)
                return []

        def refresh_rows():
            nonlocal current_rows
            current_rows=selected_rows()
            for iid in tree.get_children():tree.delete(iid)
            event_by_iid.clear()
            for index,row in enumerate(current_rows):
                logical=format_bytes(row["logical_bytes"]) if isinstance(row["logical_bytes"],int) else "未记录"
                delta=format_bytes(row["measured_delta_bytes"]) if isinstance(row["measured_delta_bytes"],int) else "未测量"
                backup="已验证" if row["backup_verified"] is True else "未验证" if row["backup_verified"] is False else "未报告"
                rollback="不完整" if row["rollback_incomplete"] else "未报告"
                iid=str(index)
                tree.insert("","end",iid=iid,values=(
                    row["recorded_at"],row["action"],row["status"],logical,delta,backup,rollback
                ))
                event_by_iid[iid]=row
            count_var.set(f"{len(current_rows)} / {view['total_count']} 条")

        def show_detail(_event=None):
            selection=tree.selection()
            if not selection:return
            row=event_by_iid[selection[0]]
            content=[
                f"操作：{row['action']}",f"状态：{row['status']}",
                f"源目录：{row['source'] or '未记录'}",
                f"备份目录：{row['backup_directory'] or '未记录'}",
                f"备份日志：{row['journal'] or '未关联'}",
                f"错误：{row['error'] or '无'}",
                f"说明：{row['notice'] or ''}",
            ]
            detail.configure(state="normal");detail.delete("1.0","end")
            detail.insert("1.0","\n".join(content));detail.configure(state="disabled")

        tree.bind("<<TreeviewSelect>>",show_detail)
        for variable in (query_var,status_var,from_var,to_var):
            variable.trace_add("write",lambda *_:refresh_rows())
        detail=tk.Text(outer,height=7,wrap="word")
        detail.pack(fill="x",pady=(8,0))
        detail.insert("1.0","选择一条记录查看源目录、备份位置、备份日志和错误原因。")
        detail.configure(state="disabled")

        buttons=ttk.Frame(outer);buttons.pack(fill="x",pady=(8,0))
        def export_csv():
            target=filedialog.asksaveasfilename(parent=win,title="导出筛选后的清理历史 CSV",
                defaultextension=".csv",filetypes=[("CSV 文件","*.csv")])
            if not target:return
            try:
                with open(target,"w",newline="",encoding="utf-8-sig") as stream:
                    writer=csv.DictWriter(stream,fieldnames=[
                        "recorded_at","action","status","successful","logical_bytes",
                        "measured_net_free_delta_bytes","backup_verified","backup_retained",
                        "source","backup_directory","journal","error"
                    ])
                    writer.writeheader()
                    for row in current_rows:
                        writer.writerow({
                            "recorded_at":row["recorded_at"],"action":row["action"],
                            "status":row["status"],"successful":row["successful"],
                            "logical_bytes":row["logical_bytes"],
                            "measured_net_free_delta_bytes":row["measured_delta_bytes"],
                            "backup_verified":row["backup_verified"],
                            "backup_retained":row["backup_retained"],
                            "source":row["source"],"backup_directory":row["backup_directory"],
                            "journal":row["journal"],"error":row["error"],
                        })
                messagebox.showinfo("导出完成",f"筛选后的历史记录已导出：\n{target}",parent=win)
            except Exception as exc:
                messagebox.showerror("导出失败",str(exc),parent=win)

        def export_json():
            target=filedialog.asksaveasfilename(parent=win,title="导出完整清理审计 JSON",
                defaultextension=".json",filetypes=[("JSON 文件","*.json")])
            if not target:return
            try:
                payload={
                    "schema":"cdrivemaster.cleanup-history-export.v1",
                    "exported_at":view["generated_at"],
                    "filters":{"query":query_var.get(),"status":status_var.get(),
                               "date_from":from_var.get(),"date_to":to_var.get()},
                    "summary":view["summary"],
                    "events":current_rows,
                    "notice":view["notice"],
                }
                with open(target,"w",encoding="utf-8") as stream:
                    json.dump(payload,stream,ensure_ascii=False,indent=2)
                messagebox.showinfo("导出完成",f"完整审计记录已导出：\n{target}",parent=win)
            except Exception as exc:
                messagebox.showerror("导出失败",str(exc),parent=win)

        def restore_selected():
            selection=tree.selection()
            if not selection:
                messagebox.showwarning("未选择记录","请先选择一条清理记录。",parent=win);return
            row=event_by_iid[selection[0]]
            journal=row.get("journal")
            if not journal:
                messagebox.showinfo("没有恢复日志","这条记录没有关联可用的缓存恢复日志。",parent=win);return
            if not Path(journal).is_file():
                messagebox.showwarning("恢复日志不存在","历史记录中的恢复日志路径已不可用，请检查备份磁盘。",parent=win);return
            win.destroy()
            self.restore_backup(journal)

        ttk.Button(buttons,text="导出 CSV",command=export_csv).pack(side="left")
        ttk.Button(buttons,text="导出完整 JSON",command=export_json).pack(side="left",padx=8)
        ttk.Button(buttons,text="从所选记录恢复",command=restore_selected).pack(side="left",padx=8)
        ttk.Button(buttons,text="刷新",command=lambda:(win.destroy(),self.open_history())).pack(side="left",padx=8)
        ttk.Button(buttons,text="关闭",command=win.destroy).pack(side="right")
        ttk.Label(outer,text=view["notice"],wraplength=1060).pack(anchor="w",pady=(8,0))
        refresh_rows()

    def _record_space_result(self, payload, action):
        try:
            report = build_cleanup_transaction_report(payload, action=action)
            ledger_payload = {
                **payload,
                "candidate_reclaim_upper_bound_bytes": report["planned_candidate_upper_bound_bytes"],
            }
            result = record_space_event(ledger_payload, action=action)
            summary = result.get("summary", {})
            report_lines = [
                "",
                "统一清理事务报告",
                f"操作：{report['action']}",
                f"状态：{report['transaction_status']}",
                f"候选回收上限：{report['planned_candidate_upper_bound_bytes']}",
                f"逻辑处理大小：{report['logical_bytes_processed']}",
                f"源卷可用空间净变化：{format_bytes(report['measured_net_free_delta_bytes'])}",
                f"备份卷可用空间净变化：{format_bytes((payload.get('backup_space_measurement') or {}).get('verified_free_space_delta_bytes'))}",
                f"空间结果判断：{report['impact_analysis']['observed_result']}",
                f"备份与源文件同卷：{report['impact_analysis']['backup_same_volume_as_source']}",
                f"收益说明：{report['impact_analysis']['conclusion']}",
                *[f"注意：{item}" for item in report['impact_analysis']['cautions']],
                f"备份校验：{report['backup_verified']}",
                f"备份保留：{report['backup_retained']}",
                f"回滚状态：{report['rollback_status']}",
                f"空间账本记录：{'重复事务' if result.get('duplicate') else '已写入' if result.get('recorded') else '未写入'}",
                f"历史事务数：{summary.get('event_count', result.get('event_count', 0))}",
                report["notice"],
            ]
            return "\\n\\n" + "\\n".join(report_lines)
        except Exception as exc:
            return f"\\n\\n统一清理报告/空间账本写入失败：{exc!r}"

    def _set_detail(self,value):
        self.detail.configure(state="normal"); self.detail.delete("1.0","end"); self.detail.insert("1.0",value); self.detail.configure(state="disabled")
    def choose_backup(self):
        p=filedialog.askdirectory(parent=self.window,title="选择另一块磁盘上的备份目标目录")
        if p: self.backup_parent.set(p); self.plan=None; self.execute_button.configure(state="disabled")
    def review_temp(self):
        if self.busy or not self.temp_preview:
            return
        v = self.temp_preview
        if v["errors"] or v["truncated"]:
            messagebox.showwarning("未清理", "有无法读取的项目或扫描不完整，已保留。", parent=self.window)
            return
        if not messagebox.askyesno("永久删除过期用户临时文件",
            f"{v['path']}\n仅删除超过 7 天的 {v['file_count']} 个普通文件，合计 {format_bytes(v['logical_bytes'])}。"
            "\n此项不备份，无法撤销。请先保存工作、退出应用。是否继续？", default="no", parent=self.window):
            return
        self._selected()
        self.busy = True
        self.temp_button.configure(state="disabled")
        self.status.set("正在核对并清理过期用户临时文件…")
        def run():
            try:
                from .analysis.temp_cleaner import clean_stale_temp_files, CONFIRM_TOKEN
                self.events.put(("user_temp", clean_stale_temp_files(v, confirmation=CONFIRM_TOKEN)))
            except Exception as e:
                self.events.put(("error", str(e)))
        threading.Thread(target=run, daemon=True).start()

    def scan(self, design=False):
        if self.busy:return
        self.design = design
        self.temp_preview = None
        self.temp_button.configure(state="disabled", text="用户临时文件")
        self.tree.delete(*self.tree.get_children())
        self.candidates = []
        self._set_detail("正在检查设计软件缓存…" if design else "正在检查缓存…")
        self.plan=None; self.execute_button.configure(state="disabled")
        self.busy=True; self.scan_button.configure(state="disabled"); self.status.set("正在识别缓存目录……")
        self.plan_button.configure(state="disabled")
        threading.Thread(target=self._scan_worker,daemon=True).start()
    def _scan_worker(self):
        try:
            from .migration.profiles import design_inventory
            report = discover_migration_profiles()
            from .migration.su_temp import inventory
            if self.design:
                report = design_inventory(report)
            sessions, notes = inventory()
            report["candidates"][:0] = sessions
            report["candidate_count"] = len(report["candidates"])
            report["su_notes"] = notes
            if not self.design:
                from .analysis.temp_cleaner import discover_temp_roots, preview_stale_temp_files
                try:
                    root = next((r for r in discover_temp_roots() if r["kind"] == "USER_TEMP"), None)
                    if root:
                        report["temp"] = preview_stale_temp_files(root)
                    else:
                        notes.append("未找到标准用户 Temp 目录。")
                except (OSError, ValueError, RuntimeError) as exc:
                    notes.append(f"用户 Temp 检查失败：{exc}")
            self.events.put(("scan", report))
        except Exception as e:self.events.put(("error",repr(e)))
    def _selected(self,*_args):
        self.plan=None; self.execute_button.configure(state="disabled")
        sel=self.tree.selection()
        if not self.busy:
            self.plan_button.configure(state="normal" if sel else "disabled")
            self.status.set(f"已选 {len(sel)} 项。点击「检查空间和占用」继续。" if sel else "请选择需要清理的缓存。")
        if len(sel)>1:
            self._set_detail(f"已选择 {len(sel)} 个缓存项目；生成预检后查看整批容量和各项清单。")
        elif sel:
            r=self.candidates[int(sel[0])]
            self._set_detail(f"项目：{r['application']}\n类别：{r['category']}\n风险：{r['risk']}\n路径：{r['path']}\n说明：{r['notes']}\n\n必须先正常退出相关应用；系统级 Restart Manager 检查未通过时不能执行。")
    def make_plan(self):
        if self.busy:return
        sel=self.tree.selection(); target=self.backup_parent.get().strip()
        if not sel: messagebox.showwarning("未选择缓存","请先选择一个或多个缓存项目。",parent=self.window); return
        if not target:
            self.choose_backup()
            target = self.backup_parent.get().strip()
            if not target:
                return
        if not Path(target).is_dir(): messagebox.showwarning("备份目录无效","请选择已存在的目标目录。",parent=self.window); return
        if os.name!="nt": messagebox.showerror("平台不支持","实际缓存清理仅允许在 Windows 10/11 执行。",parent=self.window); return
        rows=[self.candidates[int(i)] for i in sel]; self.plan=None
        if any(r.get("recent_count") for r in rows):
            if not messagebox.askyesno("含近期 SU 临时文件", "所选目录含不足 24 小时的文件。请确认模型已保存、SketchUp 已退出且没有待恢复工作。继续检查？", default="no", parent=self.window):
                return
        self.plan_request=(tuple(sel),target)
        self.busy=True; self.scan_button.configure(state="disabled"); self.plan_button.configure(state="disabled"); self.execute_button.configure(state="disabled")
        self.status.set("正在进行 Restart Manager、文件清单和跨盘容量预检……")
        threading.Thread(target=self._plan_worker,args=(rows,target),daemon=True).start()
    def _plan_worker(self,rows,target):
        try:self.events.put(("plan",build_cache_cleanup_batch_plan(rows,target,plan_builder=build_windows_cache_cleanup_plan)))
        except Exception as e:self.events.put(("error",repr(e)))
    def execute(self):
        if self.busy or not self.plan:return
        p=self.plan
        if not p.get("ready") or self.plan_request != (tuple(self.tree.selection()),self.backup_parent.get().strip()):
            self._selected(); return
        summary=(f"缓存项目：{p['item_count']} 项\n文件数：{p['total_files']:,}\n"
                 f"待备份大小：{format_bytes(p['total_bytes'])}\n目标盘可用：{format_bytes(p['backup_free_bytes'])}\n"
                 f"整批所需空间（含余量）：{format_bytes(p['required_backup_free_bytes'])}\n\n"
                 + "\n".join(f"{row['application']}：{row['source']}" for row in p['plans'])
                 + "\n\n逐项备份校验后清理；遇失败停止，已完成项目保留备份。请确认应用已退出。")
        if not messagebox.askyesno("第一次确认：检查清理范围",summary,parent=self.window):return
        phrase=f"清理 {p['item_count']} 项"
        answer=simpledialog.askstring("第二次确认",f"如确认执行，请输入：\n{phrase}",parent=self.window)
        if answer!=phrase: messagebox.showinfo("已取消","确认文字不匹配，未执行清理。",parent=self.window); return
        self.busy=True; self.scan_button.configure(state="disabled"); self.plan_button.configure(state="disabled"); self.execute_button.configure(state="disabled")
        self.status.set("正在跨盘备份、SHA-256 校验并执行清理……请勿关闭程序。")
        threading.Thread(target=self._execute_worker,args=(p,),daemon=True).start()
    def _execute_worker(self,p):
        def execute_one(plan, confirm):
            result=execute_windows_cache_cleanup(plan,confirm=confirm)
            result["ledger_note"]=self._record_space_result(result,"缓存清理")
            return result
        try:self.events.put(("execute",execute_cache_cleanup_batch(p,confirm=True,executor=execute_one)))
        except Exception as e:self.events.put(("error",repr(e)))
    def restore_backup(self, journal_override=None):
        journal = journal_override or filedialog.askopenfilename(
            parent=self.window, title="选择缓存清理备份日志",
            filetypes=[("缓存清理日志", "cache-cleanup-journal.json"), ("JSON", "*.json")]
        )
        if not journal:
            return
        phrase = "恢复缓存备份"
        answer = simpledialog.askstring(
            "确认恢复", f"将只恢复原位置不存在且校验通过的文件，不覆盖现有文件。\\n请输入：{phrase}",
            parent=self.window
        )
        if answer != phrase:
            messagebox.showinfo("已取消", "确认文字不匹配，未执行恢复。", parent=self.window)
            return
        if self.busy:
            return
        self.busy = True
        self.scan_button.configure(state="disabled")
        self.plan_button.configure(state="disabled")
        self.execute_button.configure(state="disabled")
        self.status.set("正在验证备份并恢复缺失缓存文件……")
        threading.Thread(target=self._restore_worker, args=(journal,), daemon=True).start()

    def _restore_worker(self, journal):
        try:
            self.events.put(("restore", restore_cache_cleanup_backup(journal, confirm=True)))
        except Exception as exc:
            self.events.put(("error", repr(exc)))

    def analyze_component_store(self):
        if self.busy:
            return
        if os.name != "nt":
            messagebox.showerror("平台不支持", "该功能仅支持 Windows 10/11。", parent=self.window)
            return
        if not messagebox.askyesno("只读分析", "将调用 Windows DISM 分析组件存储，不会执行清理。是否继续？", parent=self.window):
            return
        self.busy = True
        self.scan_button.configure(state="disabled")
        self.status.set("正在运行 DISM 只读分析……")
        threading.Thread(target=self._component_analysis_worker, daemon=True).start()

    def _component_analysis_worker(self):
        try:
            self.events.put(("component_analysis", analyze_component_store()))
        except Exception as exc:
            self.events.put(("error", repr(exc)))

    def cleanup_component_store(self):
        if self.busy:
            return
        if os.name != "nt":
            messagebox.showerror("平台不支持", "该功能仅支持 Windows 10/11。", parent=self.window)
            return
        phrase = "执行 Windows 组件存储清理"
        answer = simpledialog.askstring(
            "确认系统维护操作",
            "将调用微软 DISM /StartComponentCleanup。该操作不可保证撤销，"
            "不会使用 /ResetBase，也不会清理个人文件。\\n请输入：" + phrase,
            parent=self.window
        )
        if answer != phrase:
            return
        self.busy = True
        self.scan_button.configure(state="disabled")
        self.status.set("正在运行 Windows 官方组件存储维护……")
        threading.Thread(target=self._component_cleanup_worker, daemon=True).start()

    def _component_cleanup_worker(self):
        try:
            self.events.put(("component_cleanup", run_component_store_cleanup(
                confirmation=DISM_CONFIRM_TOKEN
            )))
        except Exception as exc:
            self.events.put(("error", repr(exc)))

    def cleanup_delivery_optimization(self):
        if self.busy:
            return
        if os.name != "nt":
            messagebox.showerror("平台不支持", "该功能仅支持 Windows 10/11。", parent=self.window)
            return
        phrase = "清理 Windows 传递优化缓存"
        answer = simpledialog.askstring(
            "确认系统缓存维护",
            "将通过 Windows DeliveryOptimization 官方 PowerShell 命令清理其管理的缓存。"
            "该操作不保证可撤销，不会直接删除 Windows Update 数据库或个人文件。\\n请输入：" + phrase,
            parent=self.window
        )
        if answer != phrase:
            return
        self.busy = True
        self.scan_button.configure(state="disabled")
        self.status.set("正在调用 Windows Delivery Optimization 官方缓存维护命令……")
        threading.Thread(target=self._delivery_optimization_worker, daemon=True).start()

    def _delivery_optimization_worker(self):
        try:
            self.events.put(("delivery_optimization", clear_delivery_optimization_cache(
                confirmation=DO_CONFIRM_TOKEN
            )))
        except Exception as exc:
            self.events.put(("error", repr(exc)))

    def _poll(self):
        try:
            while True:
                kind,payload=self.events.get_nowait(); self.busy=False; self.scan_button.configure(state="normal")
                if kind=="user_temp":
                    self.temp_preview = None
                    self.temp_button.configure(text="请重新扫描")
                    self.status.set(f"删除 {payload['removed_file_count']} 个，跳过 {payload['changed_or_missing_count']} 个，失败 {payload['failed_count']} 个。实测空间变化 {format_bytes(payload.get('actual_free_space_delta_bytes'))}")
                    self._set_detail(self.status.get() + "\n" + str(payload["failures"][:8]))
                    continue
                if kind=="scan":
                    self.temp_preview = v = payload.get("temp")
                    if v:
                        self.temp_button.configure(text=f"用户临时文件 {format_bytes(v['logical_bytes'])}", state="normal" if v["file_count"] else "disabled")
                        payload["su_notes"].insert(0, f"用户 Temp 超过 7 天 {v['file_count']} 个，近期保留 {v['skipped_recent']} 个，异常 {v['errors']} 个。点击上方用户临时文件单独处理。")
                    self.scope.set(("设计软件 · SketchUp / PS / Lightroom / Adobe 媒体缓存    |    "
                                    f"PS 暂存文件（C 盘根目录与临时目录，只读）{payload['scratch_count']} 个，{format_bytes(payload['scratch_bytes'])}"
                                    + ("，部分位置无法读取" if payload["incomplete"] else "")) if self.design else "")
                    self.candidates=payload.get("candidates",[])
                    overview = build_execution_center_overview(payload)
                    for x in self.tree.get_children():self.tree.delete(x)
                    for i,r in enumerate(self.candidates):
                        self.tree.insert("","end",iid=str(i),values=(r["application"],("含近期文件" if r.get("recent_count") else "超过 24 小时") if "session_bytes" in r else r["category"],format_bytes(r["session_bytes"]) if "session_bytes" in r else "待预检",r["risk"],r["path"]))
                    self.plan_button.configure(state="disabled")
                    self.status.set(f"找到 {len(self.candidates)} 个缓存目录。选中项目后点「检查空间和占用」，可按 Ctrl 多选。" if self.candidates else "没有匹配的缓存目录，请查看上方临时文件统计及扫描说明。")
                    overview_lines = [
                        "统一瘦身中心扫描摘要",
                        f"已发现缓存目录：{overview['cache_candidate_count']} 个",
                        f"缓存类别：{overview['cache_category_count']} 类",
                        f"系统保护范围：{overview['protected_scope_count']} 类",
                        "自动删除授权：0",
                        "",
                        "【建议预检顺序（不是清理许可）】",
                    ]
                    for index, row in enumerate(overview["items"], start=1):
                        if row["category"] == "系统治理":
                            continue
                        overview_lines.append(
                            f"{index}. {row['title']}｜{row['priority_tier']}｜风险：{row['risk']}"
                        )
                    overview_lines.extend(["", "【缓存分类】"])
                    for category, data in overview["categories"].items():
                        overview_lines.append(
                            f"- {category}：{data['count']} 个（" + "、".join(data["applications"]) + "）"
                        )
                    overview_lines.extend([
                        "", "【受保护范围】",
                        *[f"- {item}" for item in overview["protected_scope"]],
                        "", overview["notice"],
                    ])
                    self._set_detail("\n".join(payload["su_notes"] + overview_lines))
                elif kind=="plan":
                    self.plan_button.configure(state="normal")
                    if self.plan_request != (tuple(self.tree.selection()),self.backup_parent.get().strip()):
                        self.plan=None; self.execute_button.configure(state="disabled")
                        self.status.set("选择或目标已变化，请重新预检。")
                        continue
                    self.plan=payload; ok=payload.get("ready") is True
                    self.execute_button.configure(state="normal" if ok else "disabled")
                    lines=[f"整批预检：{'通过' if ok else '未通过'}",
                           f"项目：{payload['item_count']} 项；文件：{payload['total_files']:,} 个",
                           f"候选逻辑大小：{format_bytes(payload['total_bytes'])}",
                           f"备份所需空间（含余量）：{format_bytes(payload['required_backup_free_bytes'])}",
                           f"备份盘可用：{format_bytes(payload['backup_free_bytes'])}",
                           "候选不是实际释放量；预检不会删除文件。"]
                    for row in payload['plans']:
                        preview=summarize_cache_file_preview(row)
                        lines.extend(["", f"【{preview['application']}】 {preview['source']}",
                                      f"文件 {preview['file_count']:,} 个；逻辑大小 {format_bytes(preview['logical_bytes_in_manifest'])}",
                                      f"SHA-256 完整：{'是' if preview['sha256_complete'] else '否'}；拒绝项：{preview['rejected_count']}"])
                        lines.extend(f"- {item['relative_path']}：{format_bytes(item['size_bytes'])}" for item in preview['largest_files'])
                    lines.extend(["", *[str(error) for error in payload['errors']], "【完整预检数据】",json.dumps(payload,ensure_ascii=False,indent=2)])
                    self._set_detail("\n".join(lines))
                    self.status.set(f"检查通过，待备份 {format_bytes(payload['total_bytes'])}。核对明细后点「确认清理…」。" if ok else "检查未通过，未清理。请查看上方明细。")
                elif kind=="execute":
                    self.plan=None; self.execute_button.configure(state="disabled")
                    succeeded=payload.get("succeeded_count",0)
                    self.status.set(
                        f"批量执行结果：{payload.get('status')}；完成 {succeeded}/{payload.get('planned_count',0)} 项；"
                        f"已处理 {payload.get('processed_count',0)} 项；剩余 {payload.get('remaining_count',0)} 项停止执行。备份保留。"
                    )
                    payload["measurement_note"] = (
                        "每个子事务独立返回卷级空间变化；同期系统活动可能影响测量，"
                        "不应将候选逻辑大小视为实际净释放量。"
                    )
                    lines=[self.status.get()]
                    for row in payload['results']:
                        result=row.get('result') or {}
                        lines.extend(["", f"【{row['index']}】 {row['source']}",
                                      f"状态：{result.get('status') or row.get('error') or '未知'}",
                                      f"源卷净变化：{format_bytes(result.get('measured_volume_free_delta'))}",
                                      f"备份卷净变化：{format_bytes((result.get('backup_space_measurement') or {}).get('verified_free_space_delta_bytes'))}",
                                      f"备份位置：{result.get('backup_directory') or '未记录'}",
                                      result.get('ledger_note','')])
                    lines.extend(["", "【完整执行记录】",json.dumps(payload,ensure_ascii=False,indent=2)])
                    self._set_detail("\n".join(lines))
                    self.plan_button.configure(state="normal")
                    messagebox.showinfo("批量清理事务结束",self.status.get(),parent=self.window)
                elif kind=="delivery_optimization":
                    self._set_detail(json.dumps(payload, ensure_ascii=False, indent=2))
                    self.status.set(
                        f"传递优化缓存维护：{payload.get('status')}；"
                        f"系统卷可用空间净变化 {format_bytes(payload.get('measured_net_free_delta_bytes'))}。"
                        + (" 最终日志未保存，请检查维护状态，勿立即重试。" if payload.get("journal_persisted") is False else "")
                        + (" 命令超时，先检查系统维护状态，勿立即重试。" if payload.get("status") == "TIMEOUT_OR_STILL_RUNNING" else "")
                    )
                    ledger_note = self._record_space_result(payload, "Delivery Optimization")
                    self._set_detail(json.dumps(payload, ensure_ascii=False, indent=2) + ledger_note)
                    self.status.set(self.status.get() + ledger_note)
                    messagebox.showinfo("传递优化缓存维护结果", self.status.get(), parent=self.window)
                elif kind=="component_analysis":
                    self._set_detail(json.dumps(payload, ensure_ascii=False, indent=2))
                    self.status.set(
                        "Windows 组件存储只读分析完成。" if payload.get("status") == "ANALYZED"
                        else "Windows 组件存储分析失败；未执行清理。"
                    )
                elif kind=="component_cleanup":
                    self._set_detail(json.dumps(payload, ensure_ascii=False, indent=2))
                    self.status.set(
                        f"Windows 组件存储维护：{payload.get('status')}；"
                        f"系统卷可用空间净变化 {format_bytes(payload.get('measured_net_free_delta_bytes'))}。"
                        + (" 最终日志未保存，请检查维护状态，勿立即重试。" if payload.get("journal_persisted") is False else "")
                        + (" 命令超时，先检查系统维护状态，勿立即重试。" if payload.get("status") == "TIMEOUT_OR_STILL_RUNNING" else "")
                    )
                    ledger_note = self._record_space_result(payload, "Windows DISM")
                    self._set_detail(json.dumps(payload, ensure_ascii=False, indent=2) + ledger_note)
                    self.status.set(self.status.get() + ledger_note)
                    messagebox.showinfo("Windows 组件存储维护结果", self.status.get(), parent=self.window)
                elif kind=="restore":
                    self.plan=None; self.execute_button.configure(state="disabled")
                    self.status.set(
                        f"备份恢复结果：{payload.get('status')}；恢复 {payload.get('restored_file_count',0)} 个文件；"
                        f"冲突 {payload.get('conflict_count',0)}；失败 {payload.get('failure_count',0)}。备份保留。"
                    )
                    self._set_detail(json.dumps(payload,ensure_ascii=False,indent=2))
                    messagebox.showinfo("缓存备份恢复结束",self.status.get(),parent=self.window)
                else:
                    self.plan=None; self.plan_button.configure(state="normal" if self.candidates else "disabled"); self.execute_button.configure(state="disabled"); self.status.set("操作未完成；未将异常状态视为成功。"); self._set_detail(str(payload))
                    messagebox.showerror("操作未完成",str(payload),parent=self.window)
        except queue.Empty:pass
        self.window.after(150,self._poll)

def open_cache_cleanup_center(master): CacheCleanupCenter(master)
def launch_standalone():
    root = tk.Tk()
    root.withdraw()
    center = CacheCleanupCenter(root)
    center.window.protocol("WM_DELETE_WINDOW", root.destroy)
    center.scan()
    root.mainloop()
if __name__=="__main__": launch_standalone()
