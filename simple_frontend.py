import locale
import os
import subprocess
import sys
import threading
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk


#这是个轻量前端，负责把三个脚本串起来点按钮运行


class FrontendApp(tk.Tk):
    """GUI"""

    def __init__(self):
        super().__init__()

        #先把窗口基础属性定好。
        self.title("CheckView 训练工具前端")
        self.geometry("1050x760")
        self.minsize(980, 680)

        #统一记录脚本路径和Python解释器
        self.python_exec = sys.executable
        self.base_dir = Path(__file__).resolve().parent
        self.make_train_py = self.base_dir / "make_train.py"
        self.visualize_py = self.base_dir / "visualize.py"
        self.check_py = self.base_dir / "check.py"
        self.default_encoding = locale.getpreferredencoding(False) or "utf-8"

        #同一时间只跑一个任务，避免输出互相打架
        self.is_running = False

        self._build_ui()


    def _build_ui(self):
        top_row = ttk.Frame(self)
        top_row.pack(fill="x", padx=10, pady=(10, 6))

        ttk.Label(top_row, text="脚本目录：").pack(side="left")
        self.base_label = ttk.Label(top_row, text=str(self.base_dir))
        self.base_label.pack(side="left", padx=6)

        button_row = ttk.Frame(self)
        button_row.pack(fill="x", padx=10, pady=(0, 8))

        ttk.Button(button_row, text="清空运行日志", command=self._clear_log).pack(side="left")
        ttk.Button(button_row, text="打开脚本目录", command=self._open_base_dir).pack(side="left", padx=8)

        #三个核心功能分别放在三个tab
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        self._build_make_tab()
        self._build_visualize_tab()
        self._build_check_tab()

        #日志面板共用，所有任务输出都进这里
        log_frame = ttk.LabelFrame(self, text="运行日志面板")
        log_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.log_text = scrolledtext.ScrolledText(log_frame, height=14, wrap="word")
        self.log_text.pack(fill="both", expand=True, padx=8, pady=8)
        self._append_log("图形界面已启动，请先填写参数，再执行对应任务。")

    def _build_make_tab(self):
        make_tab = ttk.Frame(self.notebook)
        self.notebook.add(make_tab, text="1) Make")

        #先放make的基础参数
        self.mk_input_dir = tk.StringVar(value="data/train")
        self.mk_output_jsonl = tk.StringVar(value="data/train.jsonl")
        self.mk_prefix_text = tk.StringVar(value="QwenVL HTML")
        self.mk_visualize_dir = tk.StringVar(value="data/visualize")

        #这组参数只在启用拆分时用到
        self.mk_enable_split = tk.BooleanVar(value=False)
        self.mk_split_seed = tk.StringVar(value="")
        self.mk_split_ratio = tk.StringVar(value="0.8")
        self.mk_part1_name = tk.StringVar(value="train")
        self.mk_part2_name = tk.StringVar(value="eval")
        self.mk_split_output_dir = tk.StringVar(value="")

        #拆分时图片同步相关参数
        self.mk_copy_split_images = tk.BooleanVar(value=False)
        self.mk_split_image_source_dir = tk.StringVar(value="")
        self.mk_part1_image_dir = tk.StringVar(value="")
        self.mk_part2_image_dir = tk.StringVar(value="")

        self.mk_append_mode = tk.BooleanVar(value=True)
        self.mk_skip_done = tk.BooleanVar(value=True)
        self.mk_save_visualize = tk.BooleanVar(value=False)
        self.mk_debug_mode = tk.BooleanVar(value=False)

        make_row = 0
        self._path_row(make_tab, make_row, "输入图像目录", self.mk_input_dir, pick_dir=True)
        make_row += 1
        self._path_row(
            make_tab,
            make_row,
            "输出 JSONL 文件",
            self.mk_output_jsonl,
            pick_save=True,
            filetypes=[("JSONL", "*.jsonl"), ("All", "*.*")],
        )
        make_row += 1
        self._text_row(make_tab, make_row, "前缀（prefix）", self.mk_prefix_text)
        make_row += 1
        self._path_row(make_tab, make_row, "可视化输出目录", self.mk_visualize_dir, pick_dir=True)
        make_row += 1

        option_row_frame = ttk.Frame(make_tab)
        option_row_frame.grid(row=make_row, column=0, columnspan=3, sticky="w", padx=8, pady=6)

        #append/skip在脚本里是反向标记
        ttk.Checkbutton(option_row_frame, text="追加写入（默认启用）", variable=self.mk_append_mode).pack(side="left", padx=(0, 10))
        ttk.Checkbutton(option_row_frame, text="跳过已标注（默认启用）", variable=self.mk_skip_done).pack(side="left", padx=(0, 10))
        ttk.Checkbutton(option_row_frame, text="保存可视化图像", variable=self.mk_save_visualize).pack(side="left", padx=(0, 10))
        ttk.Checkbutton(
            option_row_frame,
            text="启用数据拆分",
            variable=self.mk_enable_split,
            command=self._toggle_make_split_fields,
        ).pack(side="left", padx=(0, 10))
        ttk.Checkbutton(option_row_frame, text="调试模式", variable=self.mk_debug_mode).pack(side="left")

        self.mk_split_frame = ttk.LabelFrame(make_tab, text="拆分参数（启用后显示）")
        self.mk_split_frame.grid(row=make_row + 1, column=0, columnspan=3, sticky="ew", padx=8, pady=(0, 8))

        split_row = 0
        self._text_row(self.mk_split_frame, split_row, "拆分随机种子（留空则随机）", self.mk_split_seed)
        split_row += 1
        self._text_row(self.mk_split_frame, split_row, "拆分比例（默认0.8）", self.mk_split_ratio)
        split_row += 1
        self._text_row(self.mk_split_frame, split_row, "第一部分名称（可选）", self.mk_part1_name)
        split_row += 1
        self._text_row(self.mk_split_frame, split_row, "第二部分名称（可选）", self.mk_part2_name)
        split_row += 1
        self._path_row(self.mk_split_frame, split_row, "拆分输出目录（可选）", self.mk_split_output_dir, pick_dir=True)
        split_row += 1

        ttk.Checkbutton(
            self.mk_split_frame,
            text="拆分时复制图像",
            variable=self.mk_copy_split_images,
            command=self._toggle_make_split_image_fields,
        ).grid(row=split_row, column=0, columnspan=3, sticky="w", padx=8, pady=(4, 6))
        split_row += 1

        self.mk_split_image_frame = ttk.Frame(self.mk_split_frame)
        self.mk_split_image_frame.grid(row=split_row, column=0, columnspan=3, sticky="ew", padx=0, pady=(0, 4))

        image_row = 0
        self._path_row(self.mk_split_image_frame, image_row, "拆分图像源目录（可选）", self.mk_split_image_source_dir, pick_dir=True)
        image_row += 1
        self._path_row(self.mk_split_image_frame, image_row, "第一部分图像目录（可选）", self.mk_part1_image_dir, pick_dir=True)
        image_row += 1
        self._path_row(self.mk_split_image_frame, image_row, "第二部分图像目录（可选）", self.mk_part2_image_dir, pick_dir=True)

        self._uniform_grid(self.mk_split_frame)
        self._uniform_grid(self.mk_split_image_frame)

        ttk.Button(make_tab, text="运行 Make", command=self.run_make).grid(
            row=make_row + 2,
            column=0,
            sticky="w",
            padx=8,
            pady=(6, 10),
        )

        self._uniform_grid(make_tab)
        self._toggle_make_split_fields()
        self._toggle_make_split_image_fields()

    def _build_visualize_tab(self):
        visualize_tab = ttk.Frame(self.notebook)
        self.notebook.add(visualize_tab, text="2) Visualize")

        #single/compare共用的参数
        self.v_mode = tk.StringVar(value="single")
        self.v_image_dir = tk.StringVar(value="data/train")
        self.v_output_dir = tk.StringVar(value="data/vis_out")
        self.v_limit = tk.StringVar(value="0")
        self.v_line = tk.StringVar(value="2")
        self.v_size = tk.StringVar(value="0.5")
        self.v_debug_mode = tk.BooleanVar(value=False)

        #single模式专用参数
        self.v_single_jsonl = tk.StringVar(value="data/train.jsonl")
        self.v_single_html_field = tk.StringVar(value="auto")
        self.v_single_draw_mode = tk.StringVar(value="semantic")

        #compare模式专用参数
        self.v_gt_jsonl = tk.StringVar(value="data/train.jsonl")
        self.v_pred_jsonl = tk.StringVar(value="data/pred.jsonl")
        self.v_gt_html_field = tk.StringVar(value="auto")
        self.v_pred_html_field = tk.StringVar(value="auto")
        self.v_show_id = tk.BooleanVar(value=True)

        mode_row_frame = ttk.Frame(visualize_tab)
        mode_row_frame.grid(row=0, column=0, columnspan=3, sticky="w", padx=8, pady=(8, 4))
        ttk.Label(mode_row_frame, text="运行模式：").pack(side="left")
        ttk.Radiobutton(mode_row_frame, text="single", value="single", variable=self.v_mode).pack(side="left", padx=8)
        ttk.Radiobutton(mode_row_frame, text="compare", value="compare", variable=self.v_mode).pack(side="left", padx=4)

        self.v_single_frame = ttk.LabelFrame(visualize_tab, text="Single 参数设置")
        self.v_single_frame.grid(row=1, column=0, columnspan=3, sticky="ew", padx=8, pady=(4, 6))

        single_row = 0
        self._path_row(
            self.v_single_frame,
            single_row,
            "single JSONL",
            self.v_single_jsonl,
            pick_file=True,
            filetypes=[("JSONL", "*.jsonl"), ("All", "*.*")],
        )
        single_row += 1
        self._text_row(self.v_single_frame, single_row, "single html_field(auto/answer/suffix)", self.v_single_html_field)
        single_row += 1
        self._text_row(self.v_single_frame, single_row, "single draw_mode(semantic/id)", self.v_single_draw_mode)

        self.v_compare_frame = ttk.LabelFrame(visualize_tab, text="Compare 参数设置")
        self.v_compare_frame.grid(row=1, column=0, columnspan=3, sticky="ew", padx=8, pady=(4, 6))

        compare_row = 0
        self._path_row(
            self.v_compare_frame,
            compare_row,
            "GT JSONL",
            self.v_gt_jsonl,
            pick_file=True,
            filetypes=[("JSONL", "*.jsonl"), ("All", "*.*")],
        )
        compare_row += 1
        self._path_row(
            self.v_compare_frame,
            compare_row,
            "PRED JSONL",
            self.v_pred_jsonl,
            pick_file=True,
            filetypes=[("JSONL", "*.jsonl"), ("All", "*.*")],
        )
        compare_row += 1
        self._text_row(self.v_compare_frame, compare_row, "compare gt_field(auto/answer/suffix)", self.v_gt_html_field)
        compare_row += 1
        self._text_row(self.v_compare_frame, compare_row, "compare pred_field(auto/answer/suffix)", self.v_pred_html_field)
        compare_row += 1
        ttk.Checkbutton(self.v_compare_frame, text="compare show-id", variable=self.v_show_id).grid(
            row=compare_row,
            column=0,
            columnspan=3,
            sticky="w",
            padx=8,
            pady=(4, 4),
        )

        common_frame = ttk.LabelFrame(visualize_tab, text="通用参数设置")
        common_frame.grid(row=2, column=0, columnspan=3, sticky="ew", padx=8, pady=(0, 8))

        common_row = 0
        self._path_row(common_frame, common_row, "图像目录", self.v_image_dir, pick_dir=True)
        common_row += 1
        self._path_row(common_frame, common_row, "输出目录", self.v_output_dir, pick_dir=True)
        common_row += 1

        number_row = ttk.Frame(common_frame)
        number_row.grid(row=common_row, column=0, columnspan=3, sticky="w", padx=8, pady=6)
        ttk.Label(number_row, text="limit").pack(side="left")
        ttk.Entry(number_row, width=8, textvariable=self.v_limit).pack(side="left", padx=(4, 12))
        ttk.Label(number_row, text="line").pack(side="left")
        ttk.Entry(number_row, width=8, textvariable=self.v_line).pack(side="left", padx=(4, 12))
        ttk.Label(number_row, text="size").pack(side="left")
        ttk.Entry(number_row, width=8, textvariable=self.v_size).pack(side="left", padx=(4, 12))
        ttk.Checkbutton(number_row, text="debug", variable=self.v_debug_mode).pack(side="left")

        ttk.Button(visualize_tab, text="运行 Visualize", command=self.run_visualize).grid(
            row=3,
            column=0,
            sticky="w",
            padx=8,
            pady=(6, 10),
        )

        self._uniform_grid(self.v_single_frame)
        self._uniform_grid(self.v_compare_frame)
        self._uniform_grid(common_frame)
        self._uniform_grid(visualize_tab)

        self.v_mode.trace_add("write", lambda *_: self._toggle_visualize_mode_fields())
        self._toggle_visualize_mode_fields()

    def _build_check_tab(self):
        check_tab = ttk.Frame(self.notebook)
        self.notebook.add(check_tab, text="3) Check")

        self.c_gt_jsonl = tk.StringVar(value="data/train.jsonl")
        self.c_pred_jsonl = tk.StringVar(value="data/pred.jsonl")
        self.c_gt_mode = tk.StringVar(value="auto")
        self.c_pred_mode = tk.StringVar(value="auto")
        self.c_min_score = tk.StringVar(value="0.2")
        self.c_tag_penalty = tk.StringVar(value="0.2")
        self.c_contain_judge = tk.StringVar(value="10")
        self.c_row_judge = tk.StringVar(value="0.6")
        self.c_save_result = tk.StringVar(value="")

        check_row = 0
        self._path_row(
            check_tab,
            check_row,
            "GT JSONL",
            self.c_gt_jsonl,
            pick_file=True,
            filetypes=[("JSONL", "*.jsonl"), ("All", "*.*")],
        )
        check_row += 1
        self._path_row(
            check_tab,
            check_row,
            "PRED JSONL",
            self.c_pred_jsonl,
            pick_file=True,
            filetypes=[("JSONL", "*.jsonl"), ("All", "*.*")],
        )
        check_row += 1
        self._text_row(check_tab, check_row, "gt_mode(auto/suffix/answer)", self.c_gt_mode)
        check_row += 1
        self._text_row(check_tab, check_row, "pred_mode(auto/suffix/answer)", self.c_pred_mode)
        check_row += 1
        self._text_row(check_tab, check_row, "min_score", self.c_min_score)
        check_row += 1
        self._text_row(check_tab, check_row, "tag_penalty", self.c_tag_penalty)
        check_row += 1
        self._text_row(check_tab, check_row, "contain_judge", self.c_contain_judge)
        check_row += 1
        self._text_row(check_tab, check_row, "row_judge", self.c_row_judge)
        check_row += 1
        self._path_row(
            check_tab,
            check_row,
            "保存结果JSON文件（可选）",
            self.c_save_result,
            pick_save=True,
            filetypes=[("JSON", "*.json"), ("All", "*.*")],
        )

        check_row += 1
        ttk.Button(check_tab, text="运行 Check", command=self.run_check).grid(
            row=check_row,
            column=0,
            sticky="w",
            padx=8,
            pady=(6, 10),
        )

        self._uniform_grid(check_tab)

    def _uniform_grid(self, parent):
        parent.grid_columnconfigure(1, weight=1)

    def _toggle_make_split_fields(self):
        if self.mk_enable_split.get():
            self.mk_split_frame.grid()
        else:
            self.mk_split_frame.grid_remove()
        self._toggle_make_split_image_fields()

    def _toggle_make_split_image_fields(self):
        if self.mk_enable_split.get() and self.mk_copy_split_images.get():
            self.mk_split_image_frame.grid()
        else:
            self.mk_split_image_frame.grid_remove()

    def _toggle_visualize_mode_fields(self):
        mode_text = self.v_mode.get().strip().lower()
        if mode_text == "compare":
            self.v_single_frame.grid_remove()
            self.v_compare_frame.grid()
        else:
            self.v_compare_frame.grid_remove()
            self.v_single_frame.grid()

    def _text_row(self, parent, row, title, variable):
        ttk.Label(parent, text=title).grid(row=row, column=0, sticky="w", padx=8, pady=4)
        ttk.Entry(parent, textvariable=variable).grid(row=row, column=1, sticky="ew", padx=8, pady=4)

    def _path_row(
        self,
        parent,
        row,
        title,
        variable,
        pick_dir=False,
        pick_file=False,
        pick_save=False,
        filetypes=None,
    ):
        """一个包含文本输入和浏览按钮的行"""
        ttk.Label(parent, text=title).grid(row=row, column=0, sticky="w", padx=8, pady=4)
        ttk.Entry(parent, textvariable=variable).grid(row=row, column=1, sticky="ew", padx=8, pady=4)

        def choose_path():
            if pick_dir:
                selected = filedialog.askdirectory(title=title)
            elif pick_file:
                selected = filedialog.askopenfilename(title=title, filetypes=filetypes or [("All", "*.*")])
            elif pick_save:
                selected = filedialog.asksaveasfilename(title=title, filetypes=filetypes or [("All", "*.*")])
            else:
                selected = ""

            if selected:
                variable.set(selected)

        ttk.Button(parent, text="浏览", command=choose_path).grid(row=row, column=2, sticky="w", padx=8, pady=4)


    def _append_log(self, text):
        self.log_text.insert("end", text + "\n")
        self.log_text.see("end")

    def _clear_log(self):
        self.log_text.delete("1.0", "end")

    def _open_base_dir(self):
        try:
            os.startfile(str(self.base_dir))
        except Exception as error:
            messagebox.showerror("错误", f"打开目录失败：{error}")

    def _run_command(self, command_parts):
        """Run one command in a background thread."""
        if self.is_running:
            messagebox.showwarning("提示", "已有任务正在运行，请等待完成。")
            return

        self.is_running = True
        self._append_log("\n>>> " + " ".join(command_parts))

        def worker():
            exit_code = -1
            try:
                env_map = os.environ.copy()
                env_map["PYTHONIOENCODING"] = self.default_encoding
                env_map["PYTHONUNBUFFERED"] = "1"

                process = subprocess.Popen(
                    command_parts,
                    cwd=str(self.base_dir),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding=self.default_encoding,
                    errors="replace",
                    env=env_map,
                )

                if process.stdout is not None:
                    for one_line in process.stdout:
                        #UI 更新要回主线程，这里用 after 投递。
                        self.after(0, self._append_log, one_line.rstrip("\n"))

                exit_code = process.wait()
            except Exception as error:
                self.after(0, self._append_log, f"[error] 启动失败：{error}")
            finally:
                self.after(0, self._append_log, f"[done] 退出码：{exit_code}")
                self.after(0, self._set_idle)

        threading.Thread(target=worker, daemon=True).start()

    def _set_idle(self):
        self.is_running = False

    def run_make(self):
        if not self.make_train_py.exists():
            messagebox.showerror("错误", f"找不到脚本：{self.make_train_py}")
            return

        if not self.mk_input_dir.get().strip() or not self.mk_output_jsonl.get().strip():
            messagebox.showwarning("提示", "请至少填写输入目录和输出 JSONL。")
            return

        command_parts = [
            self.python_exec,
            "-u",
            str(self.make_train_py),
            "--input",
            self.mk_input_dir.get().strip(),
            "--output",
            self.mk_output_jsonl.get().strip(),
            "--prefix",
            self.mk_prefix_text.get().strip(),
            "--visualize_path",
            self.mk_visualize_dir.get().strip(),
        ]

        #按勾选状态组装可选参数
        if not self.mk_append_mode.get():
            command_parts.append("--append")
        if not self.mk_skip_done.get():
            command_parts.append("--skip")

        if self.mk_save_visualize.get():
            command_parts.append("--save_visualize")

        if self.mk_enable_split.get():
            #拆分参数按最小可用集先拼上。
            command_parts.extend(
                [
                    "--split",
                    "--split_ratio",
                    self.mk_split_ratio.get().strip() or "0.8",
                    "--split_part1_name",
                    self.mk_part1_name.get().strip() or "train",
                    "--split_part2_name",
                    self.mk_part2_name.get().strip() or "eval",
                ]
            )

            seed_text = self.mk_split_seed.get().strip()
            if seed_text:
                command_parts.extend(["--split_seed", seed_text])

            split_output_text = self.mk_split_output_dir.get().strip()
            if split_output_text:
                command_parts.extend(["--split_output_dir", split_output_text])

            if self.mk_copy_split_images.get():
                #图片复制参数全部可选，填了才透传
                command_parts.append("--split_copy_images")

                image_source_text = self.mk_split_image_source_dir.get().strip()
                if image_source_text:
                    command_parts.extend(["--split_image_dir", image_source_text])

                part1_image_text = self.mk_part1_image_dir.get().strip()
                if part1_image_text:
                    command_parts.extend(["--split_part1_img_dir", part1_image_text])

                part2_image_text = self.mk_part2_image_dir.get().strip()
                if part2_image_text:
                    command_parts.extend(["--split_part2_img_dir", part2_image_text])

        if self.mk_debug_mode.get():
            command_parts.append("--debug")

        self._run_command(command_parts)

    def run_visualize(self):
        if not self.visualize_py.exists():
            messagebox.showerror("错误", f"找不到脚本：{self.visualize_py}")
            return

        mode_text = self.v_mode.get().strip().lower()
        if mode_text not in {"single", "compare"}:
            messagebox.showwarning("提示", "模式仅支持 single 或 compare。")
            return

        #这段是两个模式都共用的参数尾巴
        common_tail = [
            "--image-dir",
            self.v_image_dir.get().strip(),
            "--output-dir",
            self.v_output_dir.get().strip(),
            "--limit",
            self.v_limit.get().strip(),
            "--line",
            self.v_line.get().strip(),
            "--size",
            self.v_size.get().strip(),
        ]

        if mode_text == "single":
            if not self.v_single_jsonl.get().strip():
                messagebox.showwarning("提示", "single 模式需要填写 single JSONL。")
                return

            #single只需要一份jsonl
            command_parts = [
                self.python_exec,
                str(self.visualize_py),
                "single",
                "--jsonl",
                self.v_single_jsonl.get().strip(),
                "--draw-mode",
                self.v_single_draw_mode.get().strip() or "semantic",
                "--html-field",
                self.v_single_html_field.get().strip() or "auto",
            ] + common_tail
        else:
            if not self.v_gt_jsonl.get().strip() or not self.v_pred_jsonl.get().strip():
                messagebox.showwarning("提示", "compare 模式需要填写 GT 和 PRED JSONL。")
                return

            #compare需要GT和PRED两份输入
            command_parts = [
                self.python_exec,
                str(self.visualize_py),
                "compare",
                "--gt-jsonl",
                self.v_gt_jsonl.get().strip(),
                "--pred-jsonl",
                self.v_pred_jsonl.get().strip(),
                "--gt-html-field",
                self.v_gt_html_field.get().strip() or "auto",
                "--pred-html-field",
                self.v_pred_html_field.get().strip() or "auto",
            ] + common_tail

            if self.v_show_id.get():
                command_parts.append("--show-id")

        if self.v_debug_mode.get():
            command_parts.append("--debug")

        self._run_command(command_parts)

    def run_check(self):
        if not self.check_py.exists():
            messagebox.showerror("错误", f"找不到脚本：{self.check_py}")
            return

        if not self.c_gt_jsonl.get().strip() or not self.c_pred_jsonl.get().strip():
            messagebox.showwarning("提示", "请填写 GT 和 PRED 路径。")
            return

        #check 参数比较固定，直接按顺序拼起来。
        command_parts = [
            self.python_exec,
            str(self.check_py),
            "--gt_path",
            self.c_gt_jsonl.get().strip(),
            "--pred_path",
            self.c_pred_jsonl.get().strip(),
            "--gt_mode",
            self.c_gt_mode.get().strip() or "auto",
            "--pred_mode",
            self.c_pred_mode.get().strip() or "auto",
            "--min_score",
            self.c_min_score.get().strip() or "0.2",
            "--tag_penalty",
            self.c_tag_penalty.get().strip() or "0.2",
            "--contain_judge",
            self.c_contain_judge.get().strip() or "10",
            "--row_judge",
            self.c_row_judge.get().strip() or "0.6",
        ]

        save_result_text = self.c_save_result.get().strip()
        if save_result_text:
            command_parts.extend(["--save_result", save_result_text])

        self._run_command(command_parts)


def main():
    app = FrontendApp()
    app.mainloop()


if __name__ == "__main__":
    main()
