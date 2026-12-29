"""Standalone window for re-centering an equirectangular panorama.

Equivalent to PTGui's "Set Center Point" / "Numerical Transform": click a point
in the source panorama to make it the centre of the equirectangular image, or
enter yaw / pitch / roll numerically. The sphere itself is unchanged, so 360
viewing behaviour stays identical; only the initial viewing direction changes.
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import cv2
from PIL import Image, ImageTk

from .recenter import RecenterCancelled, process_file, rotate_panorama

TRANSLATIONS: dict[str, dict[str, str]] = {
    "zh": {
        "title": "调整全景中心",
        "language": "语言",
        "open": "打开全景图…",
        "save": "保存结果…",
        "reset": "重置",
        "source_label": "原图（点击主体设为画面中心）",
        "result_label": "调整后预览",
        "yaw": "水平 Yaw：",
        "pitch": "垂直 Pitch：",
        "roll": "水平校正 Roll：",
        "hint": "点击左图任意位置，或用滑块 / 数值设定中心；全景内容不变，仅改变展开方向。",
        "status_ready": "就绪",
        "status_no_image": "请先打开一张等距圆柱全景图",
        "status_loading": "正在读取…",
        "status_preview": "正在预览…",
        "status_preview_done": "中心：Yaw {yaw:.1f}° · Pitch {pitch:.1f}° · Roll {roll:.1f}°",
        "status_saving": "正在保存全分辨率结果…",
        "status_saved": "已保存 → {dest}",
        "status_cancelled": "已取消",
        "err_title": "错误",
        "err_read": "无法读取图片：{path}",
        "err_not_equirect": "图片尺寸异常，请确认是 2:1 的等距圆柱全景图。",
        "dlg_open_title": "选择等距圆柱全景图",
        "dlg_save_title": "保存调整后的全景图",
        "dlg_images": "图片文件",
        "dlg_all": "所有文件",
    },
    "en": {
        "title": "Re-center Panorama",
        "language": "Language",
        "open": "Open panorama…",
        "save": "Save result…",
        "reset": "Reset",
        "source_label": "Source (click subject to set centre)",
        "result_label": "Adjusted preview",
        "yaw": "Yaw:",
        "pitch": "Pitch:",
        "roll": "Roll:",
        "hint": "Click any point on the left, or use the sliders / numeric fields. Content is unchanged; only the unwrap direction rotates.",
        "status_ready": "Ready",
        "status_no_image": "Open an equirectangular panorama first",
        "status_loading": "Loading…",
        "status_preview": "Updating preview…",
        "status_preview_done": "Centre: Yaw {yaw:.1f}° · Pitch {pitch:.1f}° · Roll {roll:.1f}°",
        "status_saving": "Saving full-resolution result…",
        "status_saved": "Saved → {dest}",
        "status_cancelled": "Cancelled",
        "err_title": "Error",
        "err_read": "Could not read image: {path}",
        "err_not_equirect": "Unexpected image dimensions; please open a 2:1 equirectangular panorama.",
        "dlg_open_title": "Select an equirectangular panorama",
        "dlg_save_title": "Save re-centered panorama",
        "dlg_images": "Image files",
        "dlg_all": "All files",
    },
}


def _default_language() -> str:
    import os

    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(var, "")
        if value:
            return "en" if value.lower().startswith("en") else "zh"
    return "zh"


class RecenterApp:
    def __init__(
        self,
        root: tk.Misc,
        *,
        lang: str | None = None,
        initial_path: Path | None = None,
    ) -> None:
        self.root = root
        self.lang = lang if lang in TRANSLATIONS else _default_language()
        self.root.title(self.t("title"))

        self.src_path: Path | None = None
        self.pano: cv2.typing.MatLike | None = None
        self.preview_w = 640
        self.preview_h = 320
        self._source_photo: ImageTk.PhotoImage | None = None
        self._result_photo: ImageTk.PhotoImage | None = None
        self._preview_job: str | None = None
        self.msg_queue: queue.Queue = queue.Queue()
        self.worker: threading.Thread | None = None
        self.cancel_event = threading.Event()
        self._text_widgets: list[tuple[tk.Widget, str]] = []
        self._status_key = "status_ready"
        self._status_kwargs: dict = {}

        self._build_ui()
        if initial_path is not None:
            self.load(Path(initial_path))
        else:
            self._set_status("status_no_image")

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
        self.lang_menu.entryconfigure(0, label="中文")
        self.lang_menu.entryconfigure(1, label="English")
        self.lang_var.set(lang)
        self._render_status()
        if self.pano is not None:
            self._draw_source()

    # ---------- UI ----------

    def _bind_text(self, widget: tk.Widget, key: str) -> tk.Widget:
        self._text_widgets.append((widget, key))
        return widget

    def _build_ui(self) -> None:
        root = self.root
        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()
        self.preview_w = max(320, min(680, int(screen_w * 0.36), int(screen_h * 0.75)))
        self.preview_h = self.preview_w // 2

        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=1)

        # Top toolbar
        bar = ttk.Frame(root)
        bar.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 4))
        bar.columnconfigure(1, weight=1)
        self.open_btn = self._bind_text(
            ttk.Button(bar, text=self.t("open"), command=self.open_file), "open"
        )
        self.open_btn.grid(row=0, column=0, sticky="w")
        self.path_var = tk.StringVar(value="")
        ttk.Label(bar, textvariable=self.path_var, foreground="#888888").grid(
            row=0, column=1, sticky="ew", padx=10
        )
        self.lang_var = tk.StringVar(value=self.lang)
        lang_btn = ttk.Menubutton(bar, text=self.t("language"), direction="right")
        self.lang_menu = tk.Menu(lang_btn, tearoff=0)
        self.lang_menu.add_radiobutton(
            label="中文", variable=self.lang_var, value="zh",
            command=lambda: self.set_language("zh"),
        )
        self.lang_menu.add_radiobutton(
            label="English", variable=self.lang_var, value="en",
            command=lambda: self.set_language("en"),
        )
        lang_btn["menu"] = self.lang_menu
        lang_btn.grid(row=0, column=2, sticky="e")
        self.lang_btn = self._bind_text(lang_btn, "language")

        # Two previews side by side
        views = ttk.Frame(root)
        views.grid(row=1, column=0, sticky="ew", padx=10, pady=4)
        views.columnconfigure(0, weight=1)
        views.columnconfigure(1, weight=1)

        self._bind_text(
            ttk.Label(views, text=self.t("source_label")), "source_label"
        ).grid(row=0, column=0, sticky="w")
        self._bind_text(
            ttk.Label(views, text=self.t("result_label")), "result_label"
        ).grid(row=0, column=1, sticky="w", padx=(10, 0))

        self.source_canvas = tk.Canvas(
            views, width=self.preview_w, height=self.preview_h,
            bg="#1a1a1a", highlightthickness=1, cursor="crosshair",
        )
        self.source_canvas.grid(row=1, column=0, sticky="nsew", pady=(4, 0))
        self.source_canvas.bind("<Button-1>", self._on_source_click)

        self.result_canvas = tk.Canvas(
            views, width=self.preview_w, height=self.preview_h,
            bg="#1a1a1a", highlightthickness=1,
        )
        self.result_canvas.grid(row=1, column=1, sticky="nsew", padx=(10, 0), pady=(4, 0))

        # Controls
        ctrl = ttk.LabelFrame(root, padding=8)
        ctrl.grid(row=2, column=0, sticky="ew", padx=10, pady=4)
        ctrl.columnconfigure(1, weight=1)
        ctrl.columnconfigure(3, weight=1)
        ctrl.columnconfigure(5, weight=1)

        self.yaw_var = tk.DoubleVar(value=0.0)
        self.pitch_var = tk.DoubleVar(value=0.0)
        self.roll_var = tk.DoubleVar(value=0.0)

        for col, (label_key, var, lo, hi) in enumerate(
            (
                ("yaw", self.yaw_var, -180.0, 180.0),
                ("pitch", self.pitch_var, -90.0, 90.0),
                ("roll", self.roll_var, -45.0, 45.0),
            )
        ):
            c = col * 2
            self._bind_text(ttk.Label(ctrl, text=self.t(label_key)), label_key).grid(
                row=0, column=c, sticky="w", padx=(0, 4), pady=(0, 6)
            )
            scale = ttk.Scale(
                ctrl, from_=lo, to=hi, orient=tk.HORIZONTAL, variable=var,
                command=lambda *_: self._schedule_preview(),
            )
            scale.grid(row=0, column=c + 1, sticky="ew", padx=(0, 8), pady=(0, 6))
            spin = ttk.Spinbox(
                ctrl, from_=lo, to=hi, increment=1.0, format="%.1f",
                textvariable=var, width=6,
                command=self._schedule_preview,
            )
            spin.grid(row=0, column=c + 1, sticky="e", pady=(0, 6))
            spin.bind("<Return>", lambda *_: self._schedule_preview())
            spin.bind("<FocusOut>", lambda *_: self._schedule_preview())

        self._bind_text(
            ttk.Label(ctrl, text=self.t("hint"), foreground="#888888"), "hint"
        ).grid(row=1, column=0, columnspan=6, sticky="w", pady=(4, 0))

        # Bottom actions + status
        bottom = ttk.Frame(root)
        bottom.grid(row=3, column=0, sticky="ew", padx=10, pady=(4, 8))
        bottom.columnconfigure(1, weight=1)
        self.status_var = tk.StringVar(value=self.t("status_ready"))
        ttk.Label(bottom, textvariable=self.status_var).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 6)
        )
        self._bind_text(
            ttk.Button(bottom, text=self.t("reset"), command=self.reset, width=10), "reset"
        ).grid(row=1, column=0, sticky="w")
        self.save_btn = self._bind_text(
            ttk.Button(bottom, text=self.t("save"), command=self.save, width=16), "save"
        )
        self.save_btn.grid(row=1, column=1, sticky="e")

        self.root.after(120, self._poll_queue)

    # ---------- Actions ----------

    def _set_status(self, key: str, **kwargs) -> None:
        self._status_key = key
        self._status_kwargs = kwargs
        self._render_status()

    def _render_status(self) -> None:
        self.status_var.set(self.t(self._status_key, **self._status_kwargs))

    def open_file(self) -> None:
        path = filedialog.askopenfilename(
            title=self.t("dlg_open_title"),
            filetypes=[
                (self.t("dlg_images"), "*.jpg *.jpeg *.png *.JPG *.JPEG *.PNG"),
                (self.t("dlg_all"), "*.*"),
            ],
        )
        if path:
            self.load(Path(path))

    def load(self, path: Path) -> None:
        self._set_status("status_loading")
        pano = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if pano is None:
            messagebox.showerror(self.t("err_title"), self.t("err_read", path=path))
            self._render_status()
            return
        h, w = pano.shape[:2]
        if abs(w / max(h, 1) - 2.0) > 0.15:
            messagebox.showwarning(self.t("err_title"), self.t("err_not_equirect"))
        self.src_path = path
        self.pano = pano
        self.path_var.set(str(path))
        self.yaw_var.set(0.0)
        self.pitch_var.set(0.0)
        self.roll_var.set(0.0)
        self._draw_source()
        self._update_preview()

    def _to_photo(self, bgr: cv2.typing.MatLike) -> ImageTk.PhotoImage:
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        return ImageTk.PhotoImage(Image.fromarray(rgb))

    def _draw_source(self) -> None:
        if self.pano is None:
            return
        small = cv2.resize(
            self.pano, (self.preview_w, self.preview_h), interpolation=cv2.INTER_AREA
        )
        self._source_photo = self._to_photo(small)
        self.source_canvas.delete("all")
        self.source_canvas.create_image(0, 0, anchor=tk.NW, image=self._source_photo)
        # Crosshair marking the current centre point in the source image.
        cx = (self.yaw_var.get() / 360.0 + 0.5) * self.preview_w
        cy = (self.pitch_var.get() / 180.0 + 0.5) * self.preview_h
        self.source_canvas.create_line(cx - 12, cy, cx + 12, cy, fill="#ff4040", width=2)
        self.source_canvas.create_line(cx, cy - 12, cx, cy + 12, fill="#ff4040", width=2)
        self.source_canvas.create_oval(cx - 6, cy - 6, cx + 6, cy + 6, outline="#ff4040", width=2)

    def _on_source_click(self, event) -> None:
        if self.pano is None:
            return
        u = max(0.0, min(1.0, event.x / self.preview_w))
        v = max(0.0, min(1.0, event.y / self.preview_h))
        self.yaw_var.set(round((u - 0.5) * 360.0, 1))
        self.pitch_var.set(round((v - 0.5) * 180.0, 1))
        self._draw_source()
        self._schedule_preview()

    def _schedule_preview(self) -> None:
        if self._preview_job is not None:
            try:
                self.root.after_cancel(self._preview_job)
            except tk.TclError:
                pass
        self._preview_job = self.root.after(120, self._update_preview)

    def _update_preview(self) -> None:
        self._preview_job = None
        if self.pano is None:
            return
        self._set_status("status_preview")
        yaw = self.yaw_var.get()
        pitch = self.pitch_var.get()
        roll = self.roll_var.get()
        small = cv2.resize(
            self.pano, (self.preview_w, self.preview_h), interpolation=cv2.INTER_AREA
        )
        rotated = rotate_panorama(
            small, yaw, pitch, roll, tile_rows=64, interpolation=cv2.INTER_LINEAR
        )
        self._result_photo = self._to_photo(rotated)
        self.result_canvas.delete("all")
        self.result_canvas.create_image(0, 0, anchor=tk.NW, image=self._result_photo)
        cx, cy = self.preview_w / 2, self.preview_h / 2
        self.result_canvas.create_line(cx - 10, cy, cx + 10, cy, fill="#40d0ff", width=1)
        self.result_canvas.create_line(cx, cy - 10, cx, cy + 10, fill="#40d0ff", width=1)
        self._set_status("status_preview_done", yaw=yaw, pitch=pitch, roll=roll)

    def reset(self) -> None:
        self.yaw_var.set(0.0)
        self.pitch_var.set(0.0)
        self.roll_var.set(0.0)
        self._draw_source()
        self._schedule_preview()

    def save(self) -> None:
        if self.pano is None or self.src_path is None:
            return
        if self.worker is not None and self.worker.is_alive():
            return
        dest = filedialog.asksaveasfilename(
            title=self.t("dlg_save_title"),
            initialdir=self.src_path.parent,
            initialfile=f"{self.src_path.stem}_centered.JPG",
            filetypes=[
                (self.t("dlg_images"), "*.jpg *.JPEG"),
                (self.t("dlg_all"), "*.*"),
            ],
            defaultextension=".JPG",
        )
        if not dest:
            return
        params = {
            "src": self.src_path,
            "dst": Path(dest),
            "yaw": self.yaw_var.get(),
            "pitch": self.pitch_var.get(),
            "roll": self.roll_var.get(),
        }
        self.cancel_event = threading.Event()
        self.save_btn.config(state=tk.DISABLED)
        self._set_status("status_saving")
        self.worker = threading.Thread(target=self._worker, args=(params,), daemon=True)
        self.worker.start()

    @staticmethod
    def _emit(queue_obj: queue.Queue, kind: str, *args) -> None:
        queue_obj.put((kind, *args))

    def _worker(self, params: dict) -> None:
        try:
            process_file(
                params["src"],
                params["dst"],
                params["yaw"],
                params["pitch"],
                params["roll"],
                cancel_event=self.cancel_event,
            )
            self._emit(self.msg_queue, "done", True, params["dst"])
        except RecenterCancelled:
            self._emit(self.msg_queue, "done", False, self.t("status_cancelled"))
        except Exception as exc:
            self._emit(self.msg_queue, "error", str(exc))

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, *args = self.msg_queue.get_nowait()
                if kind == "done":
                    ok, info = args
                    self.save_btn.config(state=tk.NORMAL)
                    self.worker = None
                    if ok:
                        self._set_status("status_saved", dest=info)
                    else:
                        self._set_status("status_cancelled")
                elif kind == "error":
                    self.save_btn.config(state=tk.NORMAL)
                    self.worker = None
                    messagebox.showerror(self.t("err_title"), args[0])
                    self._render_status()
        except queue.Empty:
            pass
        except tk.TclError:
            return
        self.root.after(120, self._poll_queue)


def main(initial_path: Path | None = None, lang: str | None = None) -> None:
    root = tk.Tk()
    RecenterApp(root, lang=lang, initial_path=initial_path)
    root.mainloop()


if __name__ == "__main__":  # pragma: no cover
    import sys

    main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
