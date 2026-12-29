"""Desktop GUI for converting SM-R210 dual-fisheye photos to panoramas.

The interface is bilingual (Chinese / English); all user-facing strings live in
TRANSLATIONS so switching languages refreshes every widget in place.
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import cv2

from .calibration import MODEL_PRESETS, preset_for
from .metadata import build_exif, capture_datetime, save_panorama
from .projection import ConversionCancelled, convert
from .recenter_gui import RecenterApp

SIZE_PRESETS = {
    "native": (5760, 2880),
    "4k": (4096, 2048),
    "2k": (2048, 1024),
    "1k": (1024, 512),
}

SIZE_KEYS = ("native", "4k", "2k", "1k")

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}

TRANSLATIONS: dict[str, dict[str, str]] = {
    "zh": {
        "title": "Gear 360 双鱼眼转全景图",
        "recenter_tool": "调整全景中心…",
        "language": "语言",
        "lang_zh": "中文",
        "lang_en": "English",
        "input_frame": "输入图片（单张或批量）",
        "add_files": "添加文件…",
        "add_folder": "添加文件夹…",
        "remove_selected": "移除选中",
        "clear": "清空",
        "output_frame": "输出",
        "outdir": "输出目录：",
        "browse": "浏览…",
        "filename_hint": "文件名：<原名>_eq.JPG（保留原图 EXIF，并写入全景标记）",
        "options_frame": "选项",
        "size": "输出尺寸：",
        "width": "宽：",
        "height": "高：",
        "quality": "JPEG 质量：",
        "keep_exif": "保留 EXIF / GPano 标记",
        "size_native": "原生 5760x2880",
        "size_4k": "4K 4096x2048",
        "size_2k": "2K 2048x1024",
        "size_1k": "1K 1024x512",
        "start": "开始转换",
        "cancel": "取消",
        "status_ready": "就绪",
        "log_frame": "处理日志",
        "dlg_open_title": "选择双鱼眼图片（可多选）",
        "dlg_images": "图片文件",
        "dlg_all": "所有文件",
        "dlg_folder_title": "选择包含图片的文件夹",
        "dlg_outdir_title": "选择输出目录",
        "warn_no_input_title": "没有输入",
        "warn_no_input": "请先添加至少一张双鱼眼图片。",
        "err_size_title": "尺寸无效",
        "err_size": "输出宽高需为不小于 512 / 256 的整数。",
        "confirm_exit_title": "退出",
        "confirm_exit": "转换仍在进行，确定要取消并退出吗？",
        "err_title": "错误",
        "done_title": "转换完成",
        "log_added": "已添加 {n} 张图片，共 {total} 张",
        "log_remaining": "剩余 {n} 张图片",
        "log_cleared": "已清空输入列表",
        "status_preparing": "准备中…",
        "status_cancelling": "正在取消…",
        "log_cancel_request": "收到取消请求，正在停止…",
        "err_outdir": "无法创建输出目录：{exc}",
        "warn_model": "  警告：机型 {model} 无专用标定，使用 SM-R210 参数",
        "log_processing": "[{i}/{total}] {name}",
        "err_read": "无法读取图片",
        "log_done_file": "  完成 → {dest}",
        "log_cancelled": "  已取消",
        "log_failed": "  失败：{exc}",
        "status_processing": "正在转换第 {i}/{total} 张…",
        "log_error_prefix": "错误：{msg}",
        "status_cancelled": "已取消（成功 {ok}，失败 {fail}）",
        "status_done": "完成：成功 {ok}，失败 {fail}",
        "log_all_done": "全部完成：成功 {ok}，失败 {fail}",
        "done_msg": "成功 {ok} 张，失败 {fail} 张。",
    },
    "en": {
        "title": "Gear 360 Dual-Fisheye to Panorama",
        "recenter_tool": "Re-center panorama…",
        "language": "Language",
        "lang_zh": "中文",
        "lang_en": "English",
        "input_frame": "Input images (single or batch)",
        "add_files": "Add files…",
        "add_folder": "Add folder…",
        "remove_selected": "Remove selected",
        "clear": "Clear",
        "output_frame": "Output",
        "outdir": "Output directory:",
        "browse": "Browse…",
        "filename_hint": "Filename: <original>_eq.JPG (keeps EXIF, writes GPano tags)",
        "options_frame": "Options",
        "size": "Output size:",
        "width": "Width:",
        "height": "Height:",
        "quality": "JPEG quality:",
        "keep_exif": "Keep EXIF / GPano tags",
        "size_native": "Native 5760x2880",
        "size_4k": "4K 4096x2048",
        "size_2k": "2K 2048x1024",
        "size_1k": "1K 1024x512",
        "start": "Start conversion",
        "cancel": "Cancel",
        "status_ready": "Ready",
        "log_frame": "Processing log",
        "dlg_open_title": "Select dual-fisheye images (multiple allowed)",
        "dlg_images": "Image files",
        "dlg_all": "All files",
        "dlg_folder_title": "Select a folder containing images",
        "dlg_outdir_title": "Select output directory",
        "warn_no_input_title": "No input",
        "warn_no_input": "Please add at least one dual-fisheye image first.",
        "err_size_title": "Invalid size",
        "err_size": "Output width and height must be integers of at least 512 / 256.",
        "confirm_exit_title": "Quit",
        "confirm_exit": "Conversion is still running. Cancel and quit anyway?",
        "err_title": "Error",
        "done_title": "Conversion complete",
        "log_added": "Added {n} image(s), {total} in total",
        "log_remaining": "{n} image(s) remaining",
        "log_cleared": "Input list cleared",
        "status_preparing": "Preparing…",
        "status_cancelling": "Cancelling…",
        "log_cancel_request": "Cancellation requested, stopping…",
        "err_outdir": "Could not create output directory: {exc}",
        "warn_model": "  Warning: no preset for model {model}, using SM-R210 parameters",
        "log_processing": "[{i}/{total}] {name}",
        "err_read": "Could not read image",
        "log_done_file": "  Done → {dest}",
        "log_cancelled": "  Cancelled",
        "log_failed": "  Failed: {exc}",
        "status_processing": "Converting image {i}/{total}…",
        "log_error_prefix": "Error: {msg}",
        "status_cancelled": "Cancelled ({ok} succeeded, {fail} failed)",
        "status_done": "Done: {ok} succeeded, {fail} failed",
        "log_all_done": "All finished: {ok} succeeded, {fail} failed",
        "done_msg": "{ok} succeeded, {fail} failed.",
    },
}


def _default_language() -> str:
    # Chinese by default; English when the OS locale clearly starts with "en".
    import os

    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(var, "")
        if value:
            return "en" if value.lower().startswith("en") else "zh"
    return "zh"


class StitchGUI:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.lang = _default_language()
        self.root.title(self.t("title"))
        self.root.geometry("880x640")
        self.root.minsize(780, 560)

        self.files: list[Path] = []
        self.cancel_event = threading.Event()
        self.msg_queue: queue.Queue = queue.Queue()
        self.worker: threading.Thread | None = None
        self.output_touched = False
        self.size_key = "native"
        self._status_args: tuple = ("status_ready", {})

        self._text_widgets: list[tuple[tk.Widget, str]] = []
        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(120, self._poll_queue)

    # ---------- Language ----------

    def t(self, key: str, **kwargs) -> str:
        text = TRANSLATIONS[self.lang].get(key, TRANSLATIONS["en"].get(key, key))
        return text.format(**kwargs) if kwargs else text

    def set_language(self, lang: str) -> None:
        if lang not in TRANSLATIONS:
            return
        self.lang = lang
        self.root.title(self.t("title"))
        for widget, key in self._text_widgets:
            try:
                widget.configure(text=self.t(key))
            except tk.TclError:
                pass
        self.size_combo.configure(values=[self.t(f"size_{k}") for k in SIZE_KEYS])
        self.size_var.set(self.t(f"size_{self.size_key}"))
        self.lang_var.set(lang)
        self.lang_menu.entryconfigure(0, label=self.t("lang_zh"))
        self.lang_menu.entryconfigure(1, label=self.t("lang_en"))
        self._render_status()

    # ---------- UI construction ----------

    def _bind_text(self, widget: tk.Widget, key: str) -> tk.Widget:
        self._text_widgets.append((widget, key))
        return widget

    def _build_ui(self) -> None:
        root = self.root
        root.columnconfigure(0, weight=1)
        for row in range(6):
            root.rowconfigure(row, weight=0)
        root.rowconfigure(6, weight=1)

        # Toolbar with language menu at top right
        bar = ttk.Frame(root)
        bar.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 2))
        bar.columnconfigure(0, weight=1)
        ttk.Label(bar, text="Gear 360 · SM-R210", font=("", 11, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        self._bind_text(
            ttk.Button(bar, text=self.t("recenter_tool"), command=self.open_recenter),
            "recenter_tool",
        ).grid(row=0, column=1, sticky="e", padx=(0, 8))
        self.lang_var = tk.StringVar(value=self.lang)
        lang_btn = ttk.Menubutton(bar, text=self.t("language"), direction="right")
        self.lang_menu = tk.Menu(lang_btn, tearoff=0)
        self.lang_menu.add_radiobutton(
            label=self.t("lang_zh"), variable=self.lang_var, value="zh",
            command=lambda: self.set_language("zh"),
        )
        self.lang_menu.add_radiobutton(
            label=self.t("lang_en"), variable=self.lang_var, value="en",
            command=lambda: self.set_language("en"),
        )
        lang_btn["menu"] = self.lang_menu
        lang_btn.grid(row=0, column=2, sticky="e")
        self.lang_btn = self._bind_text(lang_btn, "language")

        # Input files
        inp = ttk.LabelFrame(root, text=self.t("input_frame"), padding=8)
        inp.grid(row=1, column=0, sticky="nsew", padx=10, pady=4)
        inp.columnconfigure(0, weight=1)
        inp.rowconfigure(0, weight=1)

        list_frame = ttk.Frame(inp)
        list_frame.grid(row=0, column=0, sticky="nsew")
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)
        scroll = ttk.Scrollbar(list_frame, orient=tk.VERTICAL)
        self.listbox = tk.Listbox(
            list_frame, height=7, selectmode=tk.EXTENDED, yscrollcommand=scroll.set
        )
        scroll.config(command=self.listbox.yview)
        self.listbox.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")

        btn_frame = ttk.Frame(inp)
        btn_frame.grid(row=1, column=0, sticky="w", pady=(6, 0))
        self._bind_text(ttk.Button(btn_frame, text=self.t("add_files"), command=self.add_files), "add_files").pack(side=tk.LEFT)
        self._bind_text(ttk.Button(btn_frame, text=self.t("add_folder"), command=self.add_folder), "add_folder").pack(side=tk.LEFT, padx=6)
        self._bind_text(ttk.Button(btn_frame, text=self.t("remove_selected"), command=self.remove_selected), "remove_selected").pack(side=tk.LEFT, padx=6)
        self._bind_text(ttk.Button(btn_frame, text=self.t("clear"), command=self.clear_files), "clear").pack(side=tk.LEFT)

        # Output directory
        outf = ttk.LabelFrame(root, text=self.t("output_frame"), padding=8)
        outf.grid(row=2, column=0, sticky="ew", padx=10, pady=4)
        outf.columnconfigure(1, weight=1)
        self._bind_text(ttk.Label(outf, text=self.t("outdir")), "outdir").grid(row=0, column=0, sticky="w")
        self.out_var = tk.StringVar(value=str(Path.cwd() / "output"))
        ttk.Entry(outf, textvariable=self.out_var).grid(row=0, column=1, sticky="ew", padx=6)
        self._bind_text(ttk.Button(outf, text=self.t("browse"), command=self.choose_output), "browse").grid(row=0, column=2)
        self._bind_text(
            ttk.Label(outf, text=self.t("filename_hint"), foreground="#888888"),
            "filename_hint",
        ).grid(row=1, column=1, columnspan=2, sticky="w", pady=(4, 0))

        # Options
        opt = ttk.LabelFrame(root, text=self.t("options_frame"), padding=8)
        opt.grid(row=3, column=0, sticky="ew", padx=10, pady=4)
        self._bind_text(ttk.Label(opt, text=self.t("size")), "size").grid(row=0, column=0, sticky="w")
        self.size_var = tk.StringVar(value=self.t(f"size_{self.size_key}"))
        self.size_combo = ttk.Combobox(
            opt, textvariable=self.size_var,
            values=[self.t(f"size_{k}") for k in SIZE_KEYS],
            state="readonly", width=20,
        )
        self.size_combo.grid(row=0, column=1, sticky="w")
        self.size_combo.bind("<<ComboboxSelected>>", self._on_size_preset)

        self.width_var = tk.StringVar(value=str(SIZE_PRESETS[self.size_key][0]))
        self.height_var = tk.StringVar(value=str(SIZE_PRESETS[self.size_key][1]))
        self._bind_text(ttk.Label(opt, text=self.t("width")), "width").grid(row=0, column=2, sticky="w", padx=(12, 0))
        ttk.Spinbox(opt, from_=512, to=8192, textvariable=self.width_var, width=7).grid(row=0, column=3)
        self._bind_text(ttk.Label(opt, text=self.t("height")), "height").grid(row=0, column=4, sticky="w", padx=(8, 0))
        ttk.Spinbox(opt, from_=256, to=4096, textvariable=self.height_var, width=7).grid(row=0, column=5)

        self.quality_var = tk.IntVar(value=95)
        self._bind_text(ttk.Label(opt, text=self.t("quality")), "quality").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Scale(
            opt, from_=60, to=100, orient=tk.HORIZONTAL, variable=self.quality_var, length=160
        ).grid(row=1, column=1, sticky="w", pady=(8, 0))
        self.quality_label = ttk.Label(opt, text="95")
        self.quality_label.grid(row=1, column=2, sticky="w", pady=(8, 0))
        self.quality_var.trace_add("write", lambda *_: self.quality_label.config(text=str(self.quality_var.get())))
        self.keep_exif_var = tk.BooleanVar(value=True)
        self._bind_text(
            ttk.Checkbutton(opt, text=self.t("keep_exif"), variable=self.keep_exif_var), "keep_exif"
        ).grid(row=1, column=3, columnspan=2, sticky="w", pady=(8, 0))

        # Progress + actions
        action = ttk.Frame(root)
        action.grid(row=4, column=0, sticky="ew", padx=10, pady=4)
        self.progress = ttk.Progressbar(action, orient=tk.HORIZONTAL, mode="determinate")
        self.progress.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.start_btn = self._bind_text(
            ttk.Button(action, text=self.t("start"), command=self.start, width=16), "start"
        )
        self.start_btn.pack(side=tk.LEFT, padx=(10, 4))
        self.cancel_btn = self._bind_text(
            ttk.Button(action, text=self.t("cancel"), command=self.cancel, state=tk.DISABLED, width=8), "cancel"
        )
        self.cancel_btn.pack(side=tk.LEFT)

        self.status_var = tk.StringVar(value=self.t("status_ready"))
        ttk.Label(root, textvariable=self.status_var, padding=(12, 2)).grid(row=5, column=0, sticky="w")

        # Log
        logf = ttk.LabelFrame(root, text=self.t("log_frame"), padding=4)
        logf.grid(row=6, column=0, sticky="nsew", padx=10, pady=(0, 10))
        logf.columnconfigure(0, weight=1)
        logf.rowconfigure(0, weight=1)
        lscroll = ttk.Scrollbar(logf, orient=tk.VERTICAL)
        self.log = tk.Text(logf, height=7, yscrollcommand=lscroll.set, wrap=tk.WORD)
        lscroll.config(command=self.log.yview)
        self.log.grid(row=0, column=0, sticky="nsew")
        lscroll.grid(row=0, column=1, sticky="ns")

    # ---------- UI actions ----------

    def _add_paths(self, paths: list[Path]) -> None:
        added = 0
        for p in paths:
            if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES and p not in self.files:
                self.files.append(p)
                self.listbox.insert(tk.END, str(p))
                added += 1
        if added:
            self._log(self.t("log_added", n=added, total=len(self.files)))
            if not self.output_touched:
                self.out_var.set(str(self.files[0].parent / "output"))

    def add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title=self.t("dlg_open_title"),
            filetypes=[
                (self.t("dlg_images"), "*.jpg *.jpeg *.png *.JPG *.JPEG *.PNG"),
                (self.t("dlg_all"), "*.*"),
            ],
        )
        self._add_paths([Path(p) for p in paths])

    def add_folder(self) -> None:
        folder = filedialog.askdirectory(title=self.t("dlg_folder_title"))
        if folder:
            d = Path(folder)
            self._add_paths(sorted(p for p in d.iterdir() if p.is_file()))

    def remove_selected(self) -> None:
        for i in reversed(self.listbox.curselection()):
            self.listbox.delete(i)
            del self.files[i]
        self._log(self.t("log_remaining", n=len(self.files)))

    def clear_files(self) -> None:
        self.listbox.delete(0, tk.END)
        self.files.clear()
        self._log(self.t("log_cleared"))

    def open_recenter(self) -> None:
        """Open the standalone panorama re-centering window."""
        win = tk.Toplevel(self.root)
        RecenterApp(win, lang=self.lang)
        win.transient(self.root)
        win.grab_set()

    def choose_output(self) -> None:
        folder = filedialog.askdirectory(title=self.t("dlg_outdir_title"), initialdir=self.out_var.get())
        if folder:
            self.out_var.set(folder)
            self.output_touched = True

    def _on_size_preset(self, _event=None) -> None:
        label = self.size_var.get()
        for key in SIZE_KEYS:
            if label == self.t(f"size_{key}"):
                self.size_key = key
                break
        w, h = SIZE_PRESETS[self.size_key]
        self.width_var.set(str(w))
        self.height_var.set(str(h))

    def _set_status(self, key: str, **kwargs) -> None:
        self._status_args = (key, kwargs)
        self._render_status()

    def _render_status(self) -> None:
        key, kwargs = self._status_args
        self.status_var.set(self.t(key, **kwargs))

    def start(self) -> None:
        if self.worker is not None and self.worker.is_alive():
            return
        if not self.files:
            messagebox.showwarning(self.t("warn_no_input_title"), self.t("warn_no_input"))
            return
        try:
            width = int(self.width_var.get())
            height = int(self.height_var.get())
            if width < 512 or height < 256:
                raise ValueError
        except ValueError:
            messagebox.showerror(self.t("err_size_title"), self.t("err_size"))
            return

        params = {
            "outdir": Path(self.out_var.get().strip() or Path.cwd() / "output"),
            "width": width,
            "height": height,
            "quality": int(self.quality_var.get()),
            "keep_exif": bool(self.keep_exif_var.get()),
            "files": list(self.files),
        }
        self.cancel_event = threading.Event()
        self.progress["value"] = 0
        self.start_btn.config(state=tk.DISABLED)
        self.cancel_btn.config(state=tk.NORMAL)
        self._set_status("status_preparing")
        self.worker = threading.Thread(target=self._worker, args=(params,), daemon=True)
        self.worker.start()

    def cancel(self) -> None:
        self.cancel_event.set()
        self.cancel_btn.config(state=tk.DISABLED)
        self._set_status("status_cancelling")
        self._log(self.t("log_cancel_request"))

    def _on_close(self) -> None:
        if self.worker is not None and self.worker.is_alive():
            if not messagebox.askokcancel(self.t("confirm_exit_title"), self.t("confirm_exit")):
                return
            self.cancel_event.set()
            self.worker.join(timeout=2.0)
        self.root.destroy()

    # ---------- Worker thread ----------

    def _emit(self, kind: str, *args) -> None:
        self.msg_queue.put((kind, *args))

    def _worker(self, params: dict) -> None:
        files: list[Path] = params["files"]
        total = len(files)
        outdir: Path = params["outdir"]
        succeeded = failed = 0
        try:
            outdir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._emit("error", self.t("err_outdir", exc=exc))
            self._emit("done", False, 0, total)
            return

        for index, src in enumerate(files):
            if self.cancel_event.is_set():
                break
            self._emit("log", self.t("log_processing", i=index + 1, total=total, name=src.name))
            try:
                raw = cv2.imread(str(src), cv2.IMREAD_COLOR)
                if raw is None:
                    raise ValueError(self.t("err_read"))

                calib = preset_for("sm-r210").scaled_to(raw.shape[1], raw.shape[0])
                model = self._detect_model(src)
                if model and model not in MODEL_PRESETS:
                    self._emit("log", self.t("warn_model", model=model))

                def on_progress(done: int, all_rows: int, idx: int = index) -> None:
                    self._emit("progress", idx, done, all_rows)

                panorama = convert(
                    raw,
                    calib,
                    width=params["width"],
                    height=params["height"],
                    progress_callback=on_progress,
                    cancel_event=self.cancel_event,
                )
                exif = build_exif(src, params["width"], params["height"]) if params["keep_exif"] else None
                date_created, mtime = capture_datetime(src) if params["keep_exif"] else (None, None)
                dest = outdir / f"{src.stem}_eq.JPG"
                save_panorama(
                    panorama,
                    dest,
                    quality=params["quality"],
                    exif=exif,
                    xmp=params["keep_exif"],
                    date_created=date_created,
                    mtime=mtime,
                )
                succeeded += 1
                self._emit("log", self.t("log_done_file", dest=dest))
                self._emit("file_done", index, total)
            except ConversionCancelled:
                self._emit("log", self.t("log_cancelled"))
                break
            except Exception as exc:  # keep processing the remaining files
                failed += 1
                self._emit("log", self.t("log_failed", exc=exc))
                self._emit("file_done", index, total)

        self._emit("done", self.cancel_event.is_set(), succeeded, failed)

    @staticmethod
    def _detect_model(path: Path) -> str | None:
        try:
            import piexif

            exif = piexif.load(str(path))
            raw = exif.get("0th", {}).get(piexif.ImageIFD.Model)
            if raw:
                return raw.decode("ascii", errors="ignore").rstrip("\x00")
        except Exception:
            pass
        return None

    # ---------- Queue polling ----------

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, *args = self.msg_queue.get_nowait()
                if kind == "log":
                    self._log(args[0])
                elif kind == "progress":
                    index, done, total_rows = args
                    count = len(self.files)
                    value = 100.0 * (index + done / max(total_rows, 1)) / max(count, 1)
                    self.progress["value"] = min(value, 100)
                    self._set_status("status_processing", i=index + 1, total=count)
                elif kind == "file_done":
                    index, count = args
                    self.progress["value"] = 100.0 * (index + 1) / max(count, 1)
                elif kind == "error":
                    self._log(self.t("log_error_prefix", msg=args[0]))
                    messagebox.showerror(self.t("err_title"), args[0])
                elif kind == "done":
                    cancelled, succeeded, failed = args
                    self.progress["value"] = 100 if not cancelled else self.progress["value"]
                    self.start_btn.config(state=tk.NORMAL)
                    self.cancel_btn.config(state=tk.DISABLED)
                    self.worker = None
                    if cancelled:
                        self._set_status("status_cancelled", ok=succeeded, fail=failed)
                    else:
                        self._set_status("status_done", ok=succeeded, fail=failed)
                        self._log(self.t("log_all_done", ok=succeeded, fail=failed))
                        messagebox.showinfo(self.t("done_title"), self.t("done_msg", ok=succeeded, fail=failed))
        except queue.Empty:
            pass
        except tk.TclError:
            return
        self.root.after(120, self._poll_queue)

    def _log(self, text: str) -> None:
        self.log.insert(tk.END, text + "\n")
        self.log.see(tk.END)


def main() -> None:
    root = tk.Tk()
    StitchGUI(root)
    root.mainloop()


if __name__ == "__main__":  # pragma: no cover
    main()
