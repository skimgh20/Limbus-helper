"""림버스 컴퍼니 헬퍼 화면 (tkinter).

판단만 돕는다. 게임 조작·자동 입력 기능은 없다.
캡처는 스팀 PC 게임 창 / scrcpy 미러링 창(읽기 전용 --no-control) / 전체 화면 /
ADB 화면 읽기(exec-out screencap -p)만 쓴다.
"""

import datetime
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import (__version__, advisor, capture, data, imaging, matching, ocr,
               search, storage)

FONT = ("맑은 고딕", 10)
FONT_BOLD = ("맑은 고딕", 10, "bold")
FONT_BIG = ("맑은 고딕", 15, "bold")
FONT_SMALL = ("맑은 고딕", 8)

TARGET_ORDER = [capture.TARGET_STEAM, capture.TARGET_SCRCPY, capture.TARGET_FULL]
TARGET_LABEL_TO_CODE = {capture.TARGET_LABELS[t]: t for t in TARGET_ORDER}
TARGET_LABEL_LIST = [capture.TARGET_LABELS[t] for t in TARGET_ORDER]

TIER_FILTERS = ["전체", "I", "II", "III", "IV", "V", "EX"]
KEYWORD_FILTERS = ["전체"] + data.KEYWORDS + [data.UNIVERSAL]


def settings_path():
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
        if not os.access(base, os.W_OK):
            appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
            base = os.path.join(appdata, "LimbusHelper")
            try:
                os.makedirs(base, exist_ok=True)
            except OSError:
                pass
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "limbus-helper-settings.json")


class LimbusHelper(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"림버스 컴퍼니 헬퍼 v{__version__}")
        self.settings_file = settings_path()
        raw = storage.load_json(self.settings_file, {})
        self.settings = storage.normalize_settings(
            raw, set(data.KEYWORDS), set(data.GIFT_NAMES))
        self.deck_keywords = set(self.settings["deck_keywords"])
        self.owned = set(self.settings["owned_gifts"])
        self.mini_mode = False
        self._last_result = None
        self._normal_geometry = None

        self.target_var = tk.StringVar(
            value=capture.TARGET_LABELS[self.settings["target"]])
        self.adb_capture_var = tk.BooleanVar(value=self.settings["adb_capture"])
        self.split_three_var = tk.BooleanVar(value=self.settings["split_three"])
        self.topmost_var = tk.BooleanVar(value=self.settings["topmost"])
        self.scrcpy_var = tk.StringVar(value=self.settings.get("scrcpy_path", ""))
        self.only_fusion_var = tk.BooleanVar(value=False)

        try:
            self.geometry(self.settings.get("geometry") or storage.DEFAULT_GEOMETRY)
        except tk.TclError:
            self.geometry(storage.DEFAULT_GEOMETRY)
        self.minsize(storage.MIN_WINDOW_WIDTH, storage.MIN_WINDOW_HEIGHT)
        self.attributes("-topmost", self.topmost_var.get())

        self.main_frame = ttk.Frame(self)
        self.main_frame.pack(fill="both", expand=True)
        self._build_top_bar()
        notebook = ttk.Notebook(self.main_frame)
        notebook.pack(fill="both", expand=True, padx=6, pady=6)
        self.notebook = notebook
        self._build_deck_tab(notebook)
        self._build_capture_tab(notebook)
        self._build_search_tab(notebook)
        self._build_mini_bar()
        try:
            notebook.select(int(self.settings.get("tab", 0)))
        except (tk.TclError, ValueError, TypeError):
            pass
        notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.refresh_deck()
        self.run_search()

    # ---------- 공통 ----------
    def _build_top_bar(self):
        bar = ttk.Frame(self.main_frame)
        bar.pack(fill="x", padx=6, pady=(6, 0))
        ttk.Label(bar, text=f"림버스 컴퍼니 헬퍼 v{__version__}", font=FONT_BOLD).pack(side="left")
        ttk.Label(
            bar,
            text=f"데이터 {data.DATA_DATE} 패치 · 조회 {data.COLLECTED_AT} · 읽기 전용(조작 없음)",
            font=FONT_SMALL, foreground="#666666",
        ).pack(side="left", padx=8)
        ttk.Checkbutton(
            bar, text="항상 위", variable=self.topmost_var,
            command=self._apply_topmost,
        ).pack(side="right")

    def _apply_topmost(self):
        if not self.mini_mode:
            self.attributes("-topmost", self.topmost_var.get())
        self.save_settings()

    def save_settings(self):
        try:
            tab_index = int(self.notebook.index("now")) if hasattr(self, "notebook") else 0
        except (tk.TclError, ValueError):
            tab_index = 0
        geometry = storage.geometry_for_save(
            self.geometry(), mini_mode=self.mini_mode,
            normal_geometry=self._normal_geometry,
            previous=self.settings.get("geometry"))
        order = {k: i for i, k in enumerate(data.KEYWORDS)}
        self.settings = {
            "deck_keywords": sorted(self.deck_keywords, key=lambda k: order.get(k, 99)),
            "owned_gifts": sorted(self.owned),
            "target": self._current_target(),
            "adb_capture": bool(self.adb_capture_var.get()),
            "split_three": bool(self.split_three_var.get()),
            "topmost": bool(self.topmost_var.get()),
            "scrcpy_path": self.scrcpy_var.get().strip(),
            "geometry": geometry,
            "tab": tab_index,
        }
        try:
            storage.save_json(self.settings_file, self.settings)
        except OSError:
            pass

    def _on_tab_changed(self, _event=None):
        self.save_settings()

    def _on_close(self):
        self.save_settings()
        self.destroy()

    def _current_target(self):
        return TARGET_LABEL_TO_CODE.get(self.target_var.get(), capture.TARGET_STEAM)

    def _fill_text(self, widget, lines):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        for line in lines:
            widget.insert("end", str(line) + "\n")
        widget.configure(state="disabled")

    # ---------- 탭 1: 내 덱 ----------
    def _build_deck_tab(self, notebook):
        frame = ttk.Frame(notebook)
        notebook.add(frame, text="✅ 내 덱")
        self.deck_tab = frame

        kw_box = ttk.LabelFrame(frame, text="주력 키워드 (복수 선택)")
        kw_box.pack(fill="x", padx=8, pady=(8, 4))
        self.keyword_vars = {}
        grid = ttk.Frame(kw_box)
        grid.pack(fill="x", padx=4, pady=4)
        for i, keyword in enumerate(data.KEYWORDS):
            var = tk.BooleanVar(value=keyword in self.deck_keywords)
            self.keyword_vars[keyword] = var
            ttk.Checkbutton(
                grid, text=keyword, variable=var,
                command=lambda k=keyword: self._toggle_keyword(k),
            ).grid(row=i // 5, column=i % 5, sticky="w", padx=4, pady=1)

        owned_box = ttk.LabelFrame(frame, text="보유 에깊 (거던에서 얻은 것 체크)")
        owned_box.pack(fill="both", expand=True, padx=8, pady=4)

        add_row = ttk.Frame(owned_box)
        add_row.pack(fill="x", padx=6, pady=(4, 2))
        ttk.Label(add_row, text="에깊 검색 추가:", font=FONT).pack(side="left")
        self.gift_search_var = tk.StringVar()
        entry = ttk.Entry(add_row, textvariable=self.gift_search_var)
        entry.pack(side="left", fill="x", expand=True, padx=4)
        entry.bind("<KeyRelease>", lambda _e: self._update_suggestions())
        entry.bind("<Return>", lambda _e: self._add_from_entry())
        ttk.Button(add_row, text="추가", command=self._add_from_entry).pack(side="left")

        mid = ttk.Frame(owned_box)
        mid.pack(fill="both", expand=True, padx=6, pady=2)
        left = ttk.Frame(mid)
        left.pack(side="left", fill="both", expand=True)
        ttk.Label(left, text="검색 결과 (누르면 추가)", font=FONT_SMALL,
                  foreground="#666666").pack(anchor="w")
        self.suggest_list = tk.Listbox(left, height=4, font=FONT, exportselection=False)
        self.suggest_list.pack(fill="both", expand=True)
        self.suggest_list.bind("<ButtonRelease-1>", self._on_suggest_click)
        right = ttk.Frame(mid)
        right.pack(side="left", fill="both", expand=True, padx=(6, 0))
        self.owned_count_label = ttk.Label(right, text="보유 0개", font=FONT_SMALL,
                                           foreground="#666666")
        self.owned_count_label.pack(anchor="w")
        self.owned_list = tk.Listbox(right, height=4, font=FONT, exportselection=False)
        self.owned_list.pack(fill="both", expand=True)
        owned_btns = ttk.Frame(right)
        owned_btns.pack(fill="x", pady=(2, 0))
        ttk.Button(owned_btns, text="선택 제거",
                   command=self._remove_selected_owned).pack(side="left")
        ttk.Button(owned_btns, text="전체 비우기",
                   command=self._clear_owned).pack(side="left", padx=4)
        self.deck_status = ttk.Label(owned_box, text="", font=FONT_SMALL,
                                     foreground="#9a6700", wraplength=560)
        self.deck_status.pack(anchor="w", padx=6)

        craft_box = ttk.LabelFrame(frame, text="합성 현황 (보유 에깊 기준 자동 계산)")
        craft_box.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        self.craft_text = tk.Text(craft_box, font=FONT, wrap="word", height=12,
                                  padx=8, pady=6)
        self.craft_text.pack(fill="both", expand=True, padx=4, pady=4)
        self._update_suggestions()

    def _toggle_keyword(self, keyword):
        if self.keyword_vars[keyword].get():
            self.deck_keywords.add(keyword)
        else:
            self.deck_keywords.discard(keyword)
        self.save_settings()
        self.refresh_deck()

    def _update_suggestions(self):
        query = matching.normalize(self.gift_search_var.get())
        self.suggest_list.delete(0, "end")
        if not query:
            return
        hits = []
        for name in data.GIFT_NAMES:
            n = matching.normalize(name)
            if query in n:
                hits.append((0 if n.startswith(query) else 1, len(n), name))
            if len(hits) >= 40:
                break
        hits.sort()
        for _rank, _len, name in hits[:15]:
            gift = data.GIFT_BY_NAME[name]
            self.suggest_list.insert(
                "end", f"{name} · {gift.get('tier', '')} {gift.get('keyword', '')}")

    def _on_suggest_click(self, _event=None):
        sel = self.suggest_list.curselection()
        if not sel:
            return
        text = self.suggest_list.get(sel[0])
        name = text.split(" · ")[0]
        self._add_owned(name)

    def _add_from_entry(self):
        query = self.gift_search_var.get().strip()
        if not query:
            return
        if query in data.GIFT_BY_NAME:
            self._add_owned(query)
            return
        matches = matching.find_names(query, data.GIFT_NAMES)
        if matches:
            self._add_owned(matches[0]["name"])
            return
        norm = matching.normalize(query)
        partial = [n for n in data.GIFT_NAMES if norm and norm in matching.normalize(n)]
        if partial:
            self._add_owned(partial[0])
            return
        self.deck_status.configure(text=f"'{query}' 에 해당하는 에깊을 못 찾았어.")

    def _add_owned(self, name):
        if name not in data.GIFT_BY_NAME:
            self.deck_status.configure(text=f"'{name}' 에 해당하는 에깊을 못 찾았어.")
            return
        if name in self.owned:
            self.deck_status.configure(text=f"'{name}' 은(는) 이미 보유 목록에 있어.")
            return
        self.owned.add(name)
        self.gift_search_var.set("")
        self._update_suggestions()
        self.save_settings()
        self.refresh_deck()
        self.deck_status.configure(text=f"'{name}' 추가됨.")

    def _remove_selected_owned(self):
        sel = self.owned_list.curselection()
        if not sel:
            return
        text = self.owned_list.get(sel[0])
        name = text.split(" · ")[0]
        self.owned.discard(name)
        self.save_settings()
        self.refresh_deck()
        self.deck_status.configure(text=f"'{name}' 제거됨.")

    def _clear_owned(self):
        if not self.owned:
            return
        self.owned.clear()
        self.save_settings()
        self.refresh_deck()
        self.deck_status.configure(text="보유 목록을 비웠어.")

    def refresh_deck(self):
        """내 덱 탭의 보유 목록·합성 현황을 다시 그린다."""
        self.owned_list.delete(0, "end")
        for name in sorted(self.owned):
            gift = data.GIFT_BY_NAME.get(name, {})
            self.owned_list.insert(
                "end", f"{name} · {gift.get('tier', '')} {gift.get('keyword', '')}")
        self.owned_count_label.configure(text=f"보유 {len(self.owned)}개")
        status = advisor.craft_status(self.owned)
        can_make = [e for e in status["can_make"] if not e["result_owned"]]
        one_left = [e for e in status["one_left"] if not e["result_owned"]]
        owned_results = sorted({e["result"] for e in status["can_make"] if e["result_owned"]})

        deck = ", ".join(k for k in data.KEYWORDS if k in self.deck_keywords) or "(아직 없음)"
        lines = [f"내 덱 주력 키워드: {deck}", ""]
        lines.append(f"■ 지금 바로 만들 수 있는 합성 기프트 ({len(can_make)})")
        if can_make:
            for e in can_make:
                lines.append(f"  · {e['result']} ({e['tier']}티어·{e['keyword']}) ← {e['label']}")
        else:
            lines.append("  · 없음")
        lines.append("")
        lines.append(f"■ 재료 1개 남은 합성 기프트 ({len(one_left)})")
        if one_left:
            for e in one_left:
                need = e["missing"][0] if e["missing"] else "?"
                lines.append(f"  · {e['result']} ({e['tier']}티어·{e['keyword']}) ← 남은 재료: {need}"
                             f"  [{e['label']}]")
        else:
            lines.append("  · 없음")
        if owned_results:
            lines.append("")
            lines.append("(이미 보유라 제외한 합성 결과: " + ", ".join(owned_results) + ")")
        lines.append("")
        lines.append("보유 에깊을 추가하면 여기서 바로 합성 가능 여부가 다시 계산돼.")
        self._fill_text(self.craft_text, lines)

    # ---------- 탭 2: 인식 ----------
    def _build_capture_tab(self, notebook):
        frame = ttk.Frame(notebook)
        notebook.add(frame, text="📷 인식")
        self.capture_tab = frame
        self.capture_image = None
        self.capture_scale = 1.0
        self.capture_region = None
        self._drag_start = None
        self._preview_photo = None

        ttk.Label(
            frame,
            text="스팀 게임 창·scrcpy 미러링 창·전체 화면을 캡처해 지금 3선택/이벤트의 1순위를 정해줘. "
                 "조작은 안 해, 읽기만 해.",
            font=FONT, wraplength=580,
        ).pack(anchor="w", padx=8, pady=(6, 2))
        engines = ocr.available_engines()
        engine_text = ("OCR: " + ", ".join(engines) if engines
                       else "OCR: 쓸 수 있는 엔진 없음 — 수동 입력으로 판정해줘")
        ttk.Label(
            frame,
            text=engine_text + " · 인식 정확도는 실제 게임 화면으로 맞춰야 해 (아직 미검수)",
            font=FONT_SMALL, foreground="#666666", wraplength=580,
        ).pack(anchor="w", padx=8)

        target_row = ttk.Frame(frame)
        target_row.pack(fill="x", padx=8, pady=(4, 0))
        ttk.Label(target_row, text="캡처 대상:", font=FONT).pack(side="left")
        self.target_box = ttk.Combobox(
            target_row, textvariable=self.target_var, values=TARGET_LABEL_LIST,
            state="readonly", width=34)
        self.target_box.pack(side="left", padx=4)
        self.target_box.bind("<<ComboboxSelected>>", lambda _e: self.save_settings())
        # scrcpy 경로 (미러링 창 캡처·ADB 폴백에 씀)
        self.scrcpy_entry = ttk.Entry(target_row, textvariable=self.scrcpy_var, width=18)
        self.scrcpy_entry.pack(side="left", padx=(8, 2))
        ttk.Button(target_row, text="scrcpy 찾기", command=self._browse_scrcpy).pack(side="left")
        ttk.Button(target_row, text="미러링 실행", command=self._run_scrcpy).pack(side="left", padx=2)

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", padx=8, pady=6)
        ttk.Button(buttons, text="캡처", command=self._capture).pack(side="left", padx=2)
        ttk.Button(buttons, text="이미지 열기", command=self._open_image).pack(side="left", padx=2)
        ttk.Button(buttons, text="캡처 저장", command=self._save_capture).pack(side="left", padx=2)
        ttk.Button(buttons, text="영역 초기화", command=self._clear_region).pack(side="left", padx=2)
        ttk.Button(buttons, text="미니 모드", command=self._enter_mini).pack(side="right", padx=2)

        self.capture_status = ttk.Label(frame, text="아직 캡처한 화면이 없어.",
                                        font=FONT, wraplength=580)
        self.capture_status.pack(anchor="w", padx=8)

        self.preview_canvas = tk.Canvas(frame, height=220, bg="#222222", highlightthickness=1)
        self.preview_canvas.pack(fill="x", padx=8, pady=6)
        self.preview_canvas.bind("<ButtonPress-1>", self._drag_begin)
        self.preview_canvas.bind("<B1-Motion>", self._drag_move)
        self.preview_canvas.bind("<ButtonRelease-1>", self._drag_end)
        ttk.Label(
            frame, text="미리보기에서 드래그하면 인식 영역을 좁힐 수 있어. 그냥 두면 전체를 읽어. "
                        "작은 창은 OCR 전에 자동으로 2배 이상 부드럽게 확대해.",
            font=FONT_SMALL, foreground="#666666", wraplength=580,
        ).pack(anchor="w", padx=8)

        opts_row = ttk.Frame(frame)
        opts_row.pack(fill="x", padx=8, pady=(2, 2))
        ttk.Checkbutton(
            opts_row, text="최소화 시 ADB 직접 캡처", variable=self.adb_capture_var,
            command=self.save_settings,
        ).pack(side="left")
        ttk.Checkbutton(
            opts_row, text="3칸 분할 인식 (에깊 3선택)", variable=self.split_three_var,
            command=self.save_settings,
        ).pack(side="left", padx=10)

        row = ttk.Frame(frame)
        row.pack(fill="x", padx=8, pady=4)
        self.ocr_button = ttk.Button(row, text="인식해서 1순위 정하기", command=self._run_ocr)
        self.ocr_button.pack(side="left", padx=2)

        manual = ttk.LabelFrame(frame, text="수동 입력 (OCR이 안 될 때 · 화면 문구를 그대로)")
        manual.pack(fill="x", padx=8, pady=2)
        manual_row = ttk.Frame(manual)
        manual_row.pack(fill="x", padx=6, pady=4)
        self.manual_var = tk.StringVar()
        entry = ttk.Entry(manual_row, textvariable=self.manual_var)
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<Return>", lambda _e: self._manual_rank())
        ttk.Button(manual_row, text="판정", command=self._manual_rank).pack(side="left", padx=4)

        self.pick_label = ttk.Label(frame, text="", font=FONT_BIG, wraplength=580)
        self.pick_label.pack(anchor="w", padx=8, pady=(6, 2))
        self.capture_result = tk.Text(frame, font=FONT, wrap="word", height=9, padx=8, pady=6)
        self.capture_result.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self._fill_text(self.capture_result, [
            "사용법:",
            "1. 캡처 대상 고르기 — '스팀 PC 게임 창 (LimbusCompany)' 또는 'scrcpy 미러링 창 (폰)'",
            "2. 보상 3선택·이벤트 화면에서 '캡처' → '인식해서 1순위 정하기'",
            "   scrcpy 창을 최소화했으면 '최소화 시 ADB 직접 캡처'로 폰 원본을 읽어(읽기 전용)",
            "3. 3선택 화면이면 '3칸 분할 인식'을 켜둬. 작은 창은 OCR 전에 자동 확대됨",
            "4. 회사에서는 '미니 모드'로 작은 막대만 띄워둘 수 있어 (항상 위)",
        ])

    def _set_capture_image(self, image, source_label):
        self.capture_image = image
        self.capture_region = None
        preview, scale = image.scaled_to_fit(560, 220)
        self.capture_scale = scale
        self._preview_photo = tk.PhotoImage(data=preview.to_ppm())
        canvas = self.preview_canvas
        canvas.delete("all")
        canvas.configure(height=max(40, preview.height))
        canvas.create_image(0, 0, anchor="nw", image=self._preview_photo, tags="preview")
        note = ""
        if not any(image.rgb[::997]):
            note = " 화면이 검게 캡처됐어. 창이 최소화됐으면 펼치거나 전체 화면 캡처를 써줘."
        if "ADB" in source_label:
            status = f"{source_label} 캡처 완료. 이제 인식 버튼을 눌러줘.{note}"
        else:
            status = (f"{source_label} 캡처 완료 ({image.width}×{image.height}). "
                      f"이제 인식 버튼을 눌러줘.{note}")
        self.capture_status.configure(text=status)

    def _capture(self):
        try:
            image, source_label = capture.capture_target(
                self._current_target(), self.scrcpy_var.get().strip(),
                allow_adb=bool(self.adb_capture_var.get()))
        except (capture.CaptureError, imaging.ImageError, OSError, ValueError) as exc:
            self.capture_status.configure(text=str(exc))
            return
        self._set_capture_image(image, source_label)

    def _open_image(self):
        path = filedialog.askopenfilename(
            title="캡처 이미지 열기",
            filetypes=[("이미지", "*.png *.bmp *.ppm"), ("모든 파일", "*.*")],
        )
        if not path:
            return
        try:
            image = imaging.load_image_file(path)
        except (imaging.ImageError, OSError) as exc:
            self.capture_status.configure(text=f"이미지를 못 열었어: {exc}")
            return
        self._set_capture_image(image, os.path.basename(path))

    def _save_capture(self):
        if self.capture_image is None:
            self.capture_status.configure(text="저장할 캡처가 없어. 먼저 캡처해줘.")
            return
        folder = capture.default_capture_dir()
        try:
            os.makedirs(folder, exist_ok=True)
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            path = os.path.join(folder, f"limbus-capture-{stamp}.png")
            self.capture_image.save_png(path)
        except OSError as exc:
            self.capture_status.configure(text=f"캡처 저장 실패: {exc}")
            return
        self.capture_status.configure(text=f"캡처 저장했어: {path}")

    def _drag_begin(self, event):
        self._drag_start = (event.x, event.y)

    def _drag_move(self, event):
        if not self._drag_start or self.capture_image is None:
            return
        canvas = self.preview_canvas
        canvas.delete("region")
        canvas.create_rectangle(
            self._drag_start[0], self._drag_start[1], event.x, event.y,
            outline="#ffd60a", width=2, tags="region")

    def _drag_end(self, event):
        if not self._drag_start or self.capture_image is None:
            self._drag_start = None
            return
        x0, y0 = self._drag_start
        x1, y1 = event.x, event.y
        self._drag_start = None
        if abs(x1 - x0) < 8 or abs(y1 - y0) < 8:
            return
        scale = self.capture_scale or 1.0
        region = (int(min(x0, x1) / scale), int(min(y0, y1) / scale),
                  int(max(x0, x1) / scale), int(max(y0, y1) / scale))
        self.capture_region = region
        self.capture_status.configure(
            text=f"인식 영역 지정했어 ({region[2] - region[0]}×{region[3] - region[1]}). "
                 f"인식 버튼을 눌러줘.")

    def _clear_region(self):
        self.capture_region = None
        self.preview_canvas.delete("region")
        self.capture_status.configure(text="영역을 초기화했어. 전체 화면을 읽을게.")

    @staticmethod
    def _probe_choices(text, deck, owned):
        """3칸 분할 OCR이 완전한지 판단할 때 쓰는 선택지 수."""
        result = advisor.advise(text, deck, owned)
        if result.get("kind") == "event":
            return len(result.get("choices") or [])
        return len([c for c in result.get("choices") or [] if c.get("known")])

    def _run_ocr(self, mini=False):
        status_label = self.mini_status if mini else self.capture_status
        if self.capture_image is None:
            status_label.configure(text="먼저 캡처하거나 이미지를 열어줘.")
            return
        image = self.capture_image
        if self.capture_region:
            image = image.crop(*self.capture_region)
        self.ocr_button.configure(state="disabled")
        status_label.configure(text="인식 중…")
        result_queue = queue.Queue()
        split = bool(self.split_three_var.get())
        deck = set(self.deck_keywords)
        owned = set(self.owned)

        def probe(text):
            return self._probe_choices(text, deck, owned)

        def work():
            try:
                ocr_input = imaging.prepare_for_ocr(image)
                extra_note = ""
                if ocr_input is not image and image.width > 0:
                    factor = ocr_input.width / float(image.width)
                    extra_note = (f" · 작은 화면 자동 확대 {factor:.1f}배"
                                  f"({ocr_input.width}×{ocr_input.height})")
                text, engine, used_split = ocr.ocr_with_split(ocr_input, split, probe=probe)
                result_queue.put((True, text, engine, used_split, extra_note))
            except (ocr.OcrUnavailable, ocr.OcrFailed) as exc:
                result_queue.put((False, str(exc), "", False, ""))
            except Exception as exc:  # 예상 못 한 오류도 화면에 알린다
                result_queue.put((False, f"인식 중 오류: {exc}", "", False, ""))

        def poll():
            try:
                ok, payload, engine, used_split, extra_note = result_queue.get_nowait()
            except queue.Empty:
                self.after(100, poll)
                return
            self.ocr_button.configure(state="normal")
            if not ok:
                self.capture_status.configure(text=payload)
                self.mini_status.configure(text=payload)
                self.pick_label.configure(text="인식 불가 (미확인)", foreground="#cf222e")
                self._fill_text(self.capture_result, [
                    payload, "",
                    "수동 입력 칸에 화면의 에깊 이름·이벤트 문구를 그대로 적으면 바로 판정해줄게.",
                ])
                return
            note = " · 3칸 분할(+전체 재확인)" if used_split else ""
            self.capture_status.configure(text=f"인식 완료 ({engine}{note}{extra_note}).")
            self.mini_status.configure(text=f"인식 완료 ({engine}{note}{extra_note}).")
            self._show_ranking(payload, ocr_text=payload)

        threading.Thread(target=work, daemon=True).start()
        self.after(100, poll)

    def _manual_rank(self):
        text = self.manual_var.get().strip()
        if not text:
            self.capture_status.configure(text="화면 문구를 먼저 적어줘.")
            return
        self._show_ranking(text, ocr_text=None)

    def _show_ranking(self, text, ocr_text):
        result = advisor.advise(text, self.deck_keywords, self.owned)
        self._last_result = result
        ok = bool(result.get("pick"))
        if ok:
            self.pick_label.configure(text=result.get("headline", ""), foreground="#1a7f37")
        else:
            self.pick_label.configure(
                text=result.get("headline") or "1순위 판정 불가 (미확인)",
                foreground="#cf222e")
        self._update_mini_labels(result)
        lines = [result.get("summary", ""), ""]
        lines.extend(result.get("lines", []))
        if result.get("note"):
            lines.append("")
            lines.append("참고: " + result["note"])
        if ocr_text is not None:
            lines.append("")
            lines.append("[인식 원문]")
            lines.append(ocr_text if ocr_text else "(아무 글자도 못 읽었어)")
            lines.append("")
            lines.append("원문이 실제 화면과 다르면 영역을 좁혀 다시 인식하거나, "
                         "캡처를 저장해서 보내줘.")
        self._fill_text(self.capture_result, lines)

    # ---------- 탭 3: 검색 ----------
    def _build_search_tab(self, notebook):
        frame = ttk.Frame(notebook)
        notebook.add(frame, text="🔎 검색")
        self.search_tab = frame

        query_row = ttk.Frame(frame)
        query_row.pack(fill="x", padx=8, pady=(8, 2))
        ttk.Label(query_row, text="검색:", font=FONT).pack(side="left")
        self.query_var = tk.StringVar()
        entry = ttk.Entry(query_row, textvariable=self.query_var)
        entry.pack(side="left", fill="x", expand=True, padx=4)
        entry.bind("<KeyRelease>", lambda _e: self.run_search())
        ttk.Button(query_row, text="검색", command=self.run_search).pack(side="left")

        filter_row = ttk.Frame(frame)
        filter_row.pack(fill="x", padx=8, pady=2)
        ttk.Label(filter_row, text="종류:", font=FONT).pack(side="left")
        self.kind_var = tk.StringVar(value=search.KIND_ALL)
        kind_box = ttk.Combobox(filter_row, textvariable=self.kind_var,
                                values=list(search.KINDS), state="readonly", width=10)
        kind_box.pack(side="left", padx=(2, 8))
        kind_box.bind("<<ComboboxSelected>>", lambda _e: self.run_search())
        ttk.Label(filter_row, text="키워드:", font=FONT).pack(side="left")
        self.keyword_filter_var = tk.StringVar(value="전체")
        kw_box = ttk.Combobox(filter_row, textvariable=self.keyword_filter_var,
                              values=KEYWORD_FILTERS, state="readonly", width=7)
        kw_box.pack(side="left", padx=(2, 8))
        kw_box.bind("<<ComboboxSelected>>", lambda _e: self.run_search())
        ttk.Label(filter_row, text="티어:", font=FONT).pack(side="left")
        self.tier_filter_var = tk.StringVar(value="전체")
        tier_box = ttk.Combobox(filter_row, textvariable=self.tier_filter_var,
                                values=TIER_FILTERS, state="readonly", width=5)
        tier_box.pack(side="left", padx=(2, 8))
        tier_box.bind("<<ComboboxSelected>>", lambda _e: self.run_search())
        ttk.Checkbutton(
            filter_row, text="합성 가능만 보기", variable=self.only_fusion_var,
            command=self.run_search).pack(side="left")

        self.search_count_label = ttk.Label(frame, text="", font=FONT_SMALL,
                                            foreground="#666666")
        self.search_count_label.pack(anchor="w", padx=8)

        self.search_list = tk.Listbox(frame, height=8, font=FONT, exportselection=False)
        self.search_list.pack(fill="both", expand=True, padx=8, pady=2)
        self.search_list.bind("<<ListboxSelect>>", self._show_search_detail)
        self.search_results = []

        detail = ttk.LabelFrame(frame, text="상세")
        detail.pack(fill="both", expand=True, padx=8, pady=(2, 8))
        self.search_detail = tk.Text(detail, font=FONT, wrap="word", height=12,
                                     padx=8, pady=6)
        self.search_detail.pack(fill="both", expand=True, padx=4, pady=4)
        self._fill_text(self.search_detail, [
            "검색어를 입력하면 에깊·합성 레시피·이벤트를 바로 찾아줘.",
            "예: '진혼', '화상', '합성', '홍염나방', '출혈'",
        ])

    def run_search(self):
        keyword = self.keyword_filter_var.get()
        tier = self.tier_filter_var.get()
        results = search.search_all(
            self.query_var.get(),
            kind=self.kind_var.get(),
            keyword="" if keyword == "전체" else keyword,
            tier="" if tier == "전체" else tier,
            only_fusion=bool(self.only_fusion_var.get()),
        )
        self.search_results = results
        self.search_list.delete(0, "end")
        for r in results:
            self.search_list.insert("end", f"[{r['kind']}] {r['name']} — {r['sub']}")
        self.search_count_label.configure(text=f"결과 {len(results)}개")
        if results:
            self.search_list.selection_set(0)
            self._show_search_detail()

    def _show_search_detail(self, _event=None):
        sel = self.search_list.curselection()
        if not sel or sel[0] >= len(self.search_results):
            return
        result = self.search_results[sel[0]]
        lines = search.detail_text(result, self.deck_keywords, self.owned)
        self._fill_text(self.search_detail, lines)

    # ---------- 미니 모드 ----------
    def _build_mini_bar(self):
        self.mini_frame = ttk.Frame(self)
        top = ttk.Frame(self.mini_frame)
        top.pack(fill="x", padx=6, pady=(6, 2))
        ttk.Label(top, text="림버스 헬퍼 미니", font=FONT_BOLD).pack(side="left")
        ttk.Button(top, text="펼치기", command=self._exit_mini).pack(side="right")
        ttk.Button(top, text="인식", command=self._mini_recognize).pack(side="right", padx=4)
        self.mini_pick = ttk.Label(
            self.mini_frame, text="1순위: 아직 없음",
            font=("맑은 고딕", 12, "bold"), wraplength=410)
        self.mini_pick.pack(anchor="w", padx=6)
        self.mini_reason = ttk.Label(
            self.mini_frame, text="인식 버튼을 누르면 화면을 읽어줘.",
            font=("맑은 고딕", 9), foreground="#666666", wraplength=410)
        self.mini_reason.pack(anchor="w", padx=6, pady=(0, 2))
        self.mini_status = ttk.Label(
            self.mini_frame, text="", font=FONT_SMALL,
            foreground="#1a7f37", wraplength=410)
        self.mini_status.pack(anchor="w", padx=6, pady=(0, 6))

    def _update_mini_labels(self, result):
        if not hasattr(self, "mini_pick"):
            return
        pick = result.get("pick") if isinstance(result, dict) else None
        if pick:
            self.mini_pick.configure(text=result.get("headline") or
                                     f"1순위: {pick.get('name', '')}", foreground="#1a7f37")
            self.mini_reason.configure(text=result.get("summary") or "")
        else:
            self.mini_pick.configure(text=result.get("headline") or "1순위 판정 불가 (미확인)",
                                     foreground="#cf222e")
            self.mini_reason.configure(
                text=(result.get("summary") or result.get("note") or "") if isinstance(result, dict) else "")

    def _enter_mini(self):
        if self.mini_mode:
            return
        self._normal_geometry = self.geometry()
        self.main_frame.pack_forget()
        self.mini_frame.pack(fill="both", expand=True)
        self.mini_mode = True
        self.attributes("-topmost", True)
        self.minsize(340, 110)
        try:
            self.geometry("440x160")
        except tk.TclError:
            pass
        if self._last_result:
            self._update_mini_labels(self._last_result)

    def _exit_mini(self):
        if not self.mini_mode:
            return
        self.mini_frame.pack_forget()
        self.main_frame.pack(fill="both", expand=True)
        self.mini_mode = False
        self.attributes("-topmost", self.topmost_var.get())
        self.minsize(storage.MIN_WINDOW_WIDTH, storage.MIN_WINDOW_HEIGHT)
        if self._normal_geometry:
            try:
                self.geometry(self._normal_geometry)
            except tk.TclError:
                pass

    def _mini_recognize(self):
        try:
            image, source_label = capture.capture_target(
                self._current_target(), self.scrcpy_var.get().strip(),
                allow_adb=bool(self.adb_capture_var.get()))
        except (capture.CaptureError, imaging.ImageError, OSError, ValueError) as exc:
            self.mini_status.configure(text=str(exc))
            return
        self._set_capture_image(image, source_label)
        self._run_ocr(mini=True)

    # ---------- scrcpy ----------
    def _browse_scrcpy(self):
        path = filedialog.askopenfilename(
            title="scrcpy.exe 선택",
            filetypes=[("실행 파일", "*.exe"), ("모든 파일", "*.*")],
        )
        if path:
            if not capture.is_scrcpy_path(path):
                messagebox.showwarning(
                    "림버스 컴퍼니 헬퍼",
                    "파일명이 scrcpy.exe인 파일만 지정할 수 있어.\n"
                    "공식 깃허브 Genymobile/scrcpy 에서 받은 scrcpy.exe를 골라줘.")
                return
            self.scrcpy_var.set(path)
            self.save_settings()

    def _run_scrcpy(self):
        path = self.scrcpy_var.get().strip()
        if not capture.is_scrcpy_path(path):
            messagebox.showwarning(
                "림버스 컴퍼니 헬퍼",
                "파일명이 scrcpy.exe인 경로를 먼저 지정해줘.\n"
                "공식 깃허브 Genymobile/scrcpy 에서 받을 수 있어.")
            return
        self.save_settings()
        try:
            popen_kwargs = {"cwd": os.path.dirname(path)}
            if os.name == "nt":
                popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            # 미러링만 한다(--no-control). 창 제목을 고정해야 캡처가 미러링 창을 찾는다.
            subprocess.Popen([path] + capture.scrcpy_args(), **popen_kwargs)
        except OSError as exc:
            messagebox.showerror("림버스 컴퍼니 헬퍼", f"scrcpy 실행 실패: {exc}")


def main():
    capture.set_dpi_awareness()
    app = LimbusHelper()
    app.mainloop()


if __name__ == "__main__":
    main()
