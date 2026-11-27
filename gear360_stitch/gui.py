"""Desktop GUI for converting SM-R210 dual-fisheye photos to panoramas."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import cv2

from .calibration import MODEL_PRESETS, preset_for
from .metadata import build_exif, save_panorama
from .projection import ConversionCancelled, convert

SIZE_PRESETS = {
    "原生 5760x2880": (5760, 2880),
    "4K 4096x2048": (4096, 2048),
    "2K 2048x1024": (2048, 1024),
    "1K 1024x512": (1024, 512),
}

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


class StitchGUI:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Gear 360 双鱼眼转全景图")
        self.root.geometry("880x640")
        self.root.minsize(780, 560)

        self.files: list[Path] = []
        self.cancel_event = threading.Event()
        self.msg_queue: queue.Queue = queue.Queue()
        self.worker: threading.Thread | None = None
        self.output_touched = False

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(120, self._poll_queue)

    # ---------- UI construction ----------

    def _build_ui(self) -> None:
        root = self.root
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=0)
        root.rowconfigure(1, weight=0)
        root.rowconfigure(2, weight=0)
        root.rowconfigure(3, weight=0)
        root.rowconfigure(4, weight=0)
        root.rowconfigure(5, weight=1)

        # Input files
        inp = ttk.LabelFrame(root, text="输入图片（单张或批量）", padding=8)
        inp.grid(row=0, column=0, sticky="nsew", padx=10, pady=(10, 4))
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
        ttk.Button(btn_frame, text="添加文件…", command=self.add_files).pack(side=tk.LEFT)
        ttk.Button(btn_frame, text="添加文件夹…", command=self.add_folder).pack(
            side=tk.LEFT, padx=6
        )
        ttk.Button(btn_frame, text="移除选中", command=self.remove_selected).pack(
            side=tk.LEFT, padx=6
        )
        ttk.Button(btn_frame, text="清空", command=self.clear_files).pack(side=tk.LEFT)

        # Output directory
        outf = ttk.LabelFrame(root, text="输出", padding=8)
        outf.grid(row=1, column=0, sticky="ew", padx=10, pady=4)
        outf.columnconfigure(1, weight=1)
        ttk.Label(outf, text="输出目录：").grid(row=0, column=0, sticky="w")
        self.out_var = tk.StringVar(value=str(Path.cwd() / "output"))
        ttk.Entry(outf, textvariable=self.out_var).grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(outf, text="浏览…", command=self.choose_output).grid(row=0, column=2)
        ttk.Label(
            outf,
            text="文件名：<原名>_eq.JPG（保留原图 EXIF，并写入全景标记）",
            foreground="#666666",
        ).grid(row=1, column=1, columnspan=2, sticky="w", pady=(4, 0))

        # Options
        opt = ttk.LabelFrame(root, text="选项", padding=8)
        opt.grid(row=2, column=0, sticky="ew", padx=10, pady=4)
        ttk.Label(opt, text="输出尺寸：").grid(row=0, column=0, sticky="w")
        self.size_var = tk.StringVar(value=next(iter(SIZE_PRESETS)))
        size_combo = ttk.Combobox(
            opt, textvariable=self.size_var, values=list(SIZE_PRESETS), state="readonly", width=18
        )
        size_combo.grid(row=0, column=1, sticky="w")
        size_combo.bind("<<ComboboxSelected>>", self._on_size_preset)

        self.width_var = tk.StringVar(value="5760")
        self.height_var = tk.StringVar(value="2880")
        ttk.Label(opt, text="宽：").grid(row=0, column=2, sticky="w", padx=(12, 0))
        ttk.Spinbox(opt, from_=512, to=8192, textvariable=self.width_var, width=7).grid(
            row=0, column=3
        )
        ttk.Label(opt, text="高：").grid(row=0, column=4, sticky="w", padx=(8, 0))
        ttk.Spinbox(opt, from_=256, to=4096, textvariable=self.height_var, width=7).grid(
            row=0, column=5
        )

        self.quality_var = tk.IntVar(value=95)
        ttk.Label(opt, text="JPEG 质量：").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Scale(
            opt, from_=60, to=100, orient=tk.HORIZONTAL, variable=self.quality_var, length=160
        ).grid(row=1, column=1, sticky="w", pady=(8, 0))
        self.quality_label = ttk.Label(opt, text="95")
        self.quality_label.grid(row=1, column=2, sticky="w", pady=(8, 0))
        self.quality_var.trace_add("write", lambda *_: self.quality_label.config(text=str(self.quality_var.get())))
        self.keep_exif_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt, text="保留 EXIF / GPano 标记", variable=self.keep_exif_var).grid(
            row=1, column=3, columnspan=2, sticky="w", pady=(8, 0)
        )

        # Progress + actions
        action = ttk.Frame(root)
        action.grid(row=3, column=0, sticky="ew", padx=10, pady=4)
        self.progress = ttk.Progressbar(action, orient=tk.HORIZONTAL, mode="determinate")
        self.progress.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.start_btn = ttk.Button(action, text="开始转换", command=self.start, width=14)
        self.start_btn.pack(side=tk.LEFT, padx=(10, 4))
        self.cancel_btn = ttk.Button(
            action, text="取消", command=self.cancel, state=tk.DISABLED, width=8
        )
        self.cancel_btn.pack(side=tk.LEFT)

        self.status_var = tk.StringVar(value="就绪")
        ttk.Label(root, textvariable=self.status_var, padding=(12, 2)).grid(
            row=4, column=0, sticky="w"
        )

        # Log
        logf = ttk.LabelFrame(root, text="处理日志", padding=4)
        logf.grid(row=5, column=0, sticky="nsew", padx=10, pady=(0, 10))
        logf.columnconfigure(0, weight=1)
        logf.rowconfigure(0, weight=1)
        lscroll = ttk.Scrollbar(logf, orient=tk.VERTICAL)
        self.log = tk.Text(logf, height=8, yscrollcommand=lscroll.set, wrap=tk.WORD)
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
            self._log(f"已添加 {added} 张图片，共 {len(self.files)} 张")
            if not self.output_touched:
                self.out_var.set(str(self.files[0].parent / "output"))

    def add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="选择双鱼眼图片（可多选）",
            filetypes=[
                ("图片文件", "*.jpg *.jpeg *.png *.JPG *.JPEG *.PNG"),
                ("所有文件", "*.*"),
            ],
        )
        self._add_paths([Path(p) for p in paths])

    def add_folder(self) -> None:
        folder = filedialog.askdirectory(title="选择包含图片的文件夹")
        if folder:
            d = Path(folder)
            self._add_paths(sorted(p for p in d.iterdir() if p.is_file()))

    def remove_selected(self) -> None:
        for i in reversed(self.listbox.curselection()):
            self.listbox.delete(i)
            del self.files[i]
        self._log(f"剩余 {len(self.files)} 张图片")

    def clear_files(self) -> None:
        self.listbox.delete(0, tk.END)
        self.files.clear()
        self._log("已清空输入列表")

    def choose_output(self) -> None:
        folder = filedialog.askdirectory(title="选择输出目录", initialdir=self.out_var.get())
        if folder:
            self.out_var.set(folder)
            self.output_touched = True

    def _on_size_preset(self, _event=None) -> None:
        w, h = SIZE_PRESETS[self.size_var.get()]
        self.width_var.set(str(w))
        self.height_var.set(str(h))

    def start(self) -> None:
        if self.worker is not None and self.worker.is_alive():
            return
        if not self.files:
            messagebox.showwarning("没有输入", "请先添加至少一张双鱼眼图片。")
            return
        try:
            width = int(self.width_var.get())
            height = int(self.height_var.get())
            if width < 512 or height < 256:
                raise ValueError
        except ValueError:
            messagebox.showerror("尺寸无效", "输出宽高需为不小于 512 / 256 的整数。")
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
        self.status_var.set("准备中…")
        self.worker = threading.Thread(target=self._worker, args=(params,), daemon=True)
        self.worker.start()

    def cancel(self) -> None:
        self.cancel_event.set()
        self.cancel_btn.config(state=tk.DISABLED)
        self.status_var.set("正在取消…")
        self._log("收到取消请求，正在停止…")

    def _on_close(self) -> None:
        if self.worker is not None and self.worker.is_alive():
            if not messagebox.askokcancel("退出", "转换仍在进行，确定要取消并退出吗？"):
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
            self._emit("error", f"无法创建输出目录：{exc}")
            self._emit("done", False, 0, total)
            return

        for index, src in enumerate(files):
            if self.cancel_event.is_set():
                break
            self._emit("log", f"[{index + 1}/{total}] {src.name}")
            try:
                raw = cv2.imread(str(src), cv2.IMREAD_COLOR)
                if raw is None:
                    raise ValueError("无法读取图片")

                calib = preset_for("sm-r210").scaled_to(raw.shape[1], raw.shape[0])
                # Warn for unexpected camera models but keep the R210 geometry.
                model = self._detect_model(src)
                if model and model not in MODEL_PRESETS:
                    self._emit("log", f"  警告：机型 {model} 无专用标定，使用 SM-R210 参数")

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
                dest = outdir / f"{src.stem}_eq.JPG"
                save_panorama(
                    panorama,
                    dest,
                    quality=params["quality"],
                    exif=exif,
                    xmp=params["keep_exif"],
                )
                succeeded += 1
                self._emit("log", f"  完成 → {dest}")
                self._emit("file_done", index, total)
            except ConversionCancelled:
                self._emit("log", "  已取消")
                break
            except Exception as exc:  # keep processing the remaining files
                failed += 1
                self._emit("log", f"  失败：{exc}")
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
                    self.status_var.set(f"正在转换第 {index + 1}/{count} 张…")
                elif kind == "file_done":
                    index, count = args
                    self.progress["value"] = 100.0 * (index + 1) / max(count, 1)
                elif kind == "error":
                    self._log(f"错误：{args[0]}")
                    messagebox.showerror("错误", args[0])
                elif kind == "done":
                    cancelled, succeeded, failed = args
                    self.progress["value"] = 100 if not cancelled else self.progress["value"]
                    self.start_btn.config(state=tk.NORMAL)
                    self.cancel_btn.config(state=tk.DISABLED)
                    self.worker = None
                    if cancelled:
                        self.status_var.set(f"已取消（成功 {succeeded}，失败 {failed}）")
                    else:
                        self.status_var.set(f"完成：成功 {succeeded}，失败 {failed}")
                        self._log(f"全部完成：成功 {succeeded}，失败 {failed}")
                        messagebox.showinfo("转换完成", f"成功 {succeeded} 张，失败 {failed} 张。")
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
