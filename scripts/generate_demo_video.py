"""OOP short-form video (9:16 1080x1920) generator showcasing Calorie & Weight Tracker features.

Pipeline:
    1. `LiveAppCapturer` launches the real FastAPI app against an isolated temp DB and uses
       Playwright (headless Chromium) to interact with all 4 tabs and capture high-DPI screenshots.
    2. `SynthAudioComposer` synthesizes a clean stereo electronic/lo-fi background track +
       soft scene transition chimes using NumPy (zero external audio dependencies).
    3. `SceneCardRenderer` + `ShortVideoProducer` compose smooth 30fps motion graphics frames
       with Pillow and encode H.264 (yuv420p) + AAC into `docs/demo_short.mp4` via PyAV / ffmpeg.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Callable

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_VIDEO = ROOT_DIR / "docs" / "demo_short.mp4"
FIGURES_DIR = ROOT_DIR / "docs" / "figures"

WIDTH = 1080
HEIGHT = 1920
FPS = 30

# CJK & Latin font lookup (Ubuntu Noto Sans CJK TC)
FONT_BOLD_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
FONT_REG_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def _resolve_font_path(candidates: list[str]) -> str:
    for path in candidates:
        if Path(path).exists():
            return path
    raise FileNotFoundError(f"No suitable font found among {candidates}")


class FontBook:
    """Caches Pillow TrueType fonts across sizes for crisp CJK + English rendering."""

    def __init__(self) -> None:
        self._bold_path = _resolve_font_path(FONT_BOLD_CANDIDATES)
        self._reg_path = _resolve_font_path(FONT_REG_CANDIDATES)
        self._cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}

    def bold(self, size: int) -> ImageFont.FreeTypeFont:
        key = ("bold", size)
        if key not in self._cache:
            # Index 3 in NotoSansCJK .ttc is typically TC (Traditional Chinese); fallback to 0
            try:
                self._cache[key] = ImageFont.truetype(self._bold_path, size=size, index=3)
            except OSError:
                self._cache[key] = ImageFont.truetype(self._bold_path, size=size, index=0)
        return self._cache[key]

    def regular(self, size: int) -> ImageFont.FreeTypeFont:
        key = ("reg", size)
        if key not in self._cache:
            try:
                self._cache[key] = ImageFont.truetype(self._reg_path, size=size, index=3)
            except OSError:
                self._cache[key] = ImageFont.truetype(self._reg_path, size=size, index=0)
        return self._cache[key]


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_in_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 0.5 - 0.5 * math.cos(math.pi * t)


class LiveAppCapturer:
    """Starts the FastAPI server and captures live interactive UI states via Playwright."""

    def __init__(self, port: int = 8765) -> None:
        self._port = port
        self._base_url = f"http://127.0.0.1:{port}"

    def capture_all(self, output_dir: Path) -> dict[str, Path]:
        output_dir.mkdir(parents=True, exist_ok=True)
        temp_db = output_dir / "demo_video_temp.db"
        env = os.environ.copy()
        env["DATABASE_URL"] = f"sqlite:///{temp_db}"
        env["USDA_API_KEY"] = ""  # deterministic offline bilingual catalog

        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self._port),
                "--log-level",
                "warning",
            ],
            cwd=str(ROOT_DIR),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        try:
            self._wait_ready()
            return self._drive_browser(output_dir)
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()

    def _wait_ready(self, timeout_s: float = 20.0) -> None:
        import urllib.request

        deadline = time.time() + timeout_s
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"{self._base_url}/api/v1/health", timeout=1.0) as resp:
                    if resp.status == 200:
                        return
            except Exception:
                time.sleep(0.25)
        raise RuntimeError("FastAPI server failed to start for screenshot capture")

    def _drive_browser(self, output_dir: Path) -> dict[str, Path]:
        shots: dict[str, Path] = {}
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 1220, "height": 1060},
                device_scale_factor=2,
            )
            page = context.new_page()

            # Block slow external CDN requests if offline (Chart.js is vendored locally)
            page.route("https://cdn.jsdelivr.net/**", lambda route: route.abort())

            page.goto(self._base_url, wait_until="domcontentloaded")
            page.wait_for_timeout(500)

            # 1) Seed 14-day demo logs on Tab 2 first so Tab 1 shows all 3 curves (Static/Dynamic/Calibrated)!
            page.click('button[data-target="tab-logs"]')
            page.wait_for_timeout(300)
            page.click("#seedDemoBtn")
            page.wait_for_timeout(850)
            logs_path = output_dir / "tab_logs.png"
            page.screenshot(path=str(logs_path), clip={"x": 0, "y": 82, "width": 1220, "height": 880})
            shots["logs"] = logs_path

            # 2) Run Multi-Model Prediction on Tab 1
            page.click('button[data-target="tab-predict"]')
            page.wait_for_timeout(300)
            page.click("#runPredictBtn")
            page.wait_for_timeout(850)
            predict_path = output_dir / "tab_predict.png"
            page.screenshot(path=str(predict_path), clip={"x": 0, "y": 82, "width": 1220, "height": 880})
            shots["predict"] = predict_path

            # 3) Solve Two-Stage LP Meal Plan on Tab 3
            page.click('button[data-target="tab-lp"]')
            page.wait_for_timeout(300)
            page.click("#solveLpBtn")
            page.wait_for_timeout(850)
            lp_path = output_dir / "tab_lp.png"
            page.screenshot(path=str(lp_path), clip={"x": 0, "y": 82, "width": 1220, "height": 900})
            shots["lp"] = lp_path

            # 4) Bilingual USDA Search + Two-Tier Cache on Tab 4 (MISS -> L1_HIT + save history)
            page.click('button[data-target="tab-food"]')
            page.wait_for_timeout(300)
            page.fill("#foodQuery", "雞胸肉")
            page.click('#foodSearchForm button[type="submit"]')
            page.wait_for_timeout(450)
            if page.locator("#foodResultsGrid button").count() > 0:
                page.locator("#foodResultsGrid button").first.click()
                page.wait_for_timeout(350)
            page.fill("#foodQuery", "地瓜")
            page.click('#foodSearchForm button[type="submit"]')
            page.wait_for_timeout(400)
            if page.locator("#foodResultsGrid button").count() > 0:
                page.locator("#foodResultsGrid button").first.click()
                page.wait_for_timeout(350)
            # Hit 雞胸肉 again so L1_HIT badge is displayed clearly
            page.fill("#foodQuery", "雞胸肉")
            page.click('#foodSearchForm button[type="submit"]')
            page.wait_for_timeout(500)
            food_path = output_dir / "tab_food.png"
            page.screenshot(path=str(food_path), clip={"x": 0, "y": 82, "width": 1220, "height": 880})
            shots["food"] = food_path

            browser.close()
        return shots


class SynthAudioComposer:
    """Synthesizes an upbeat, warm stereo lo-fi/tech synth soundtrack with scene chimes."""

    def __init__(self, duration_s: float, sample_rate: int = 44100) -> None:
        self._duration = duration_s
        self._sr = sample_rate

    def compose(self, scene_starts_s: list[float]) -> np.ndarray:
        """Return stereo float32 PCM array of shape (2, num_samples) in [-1.0, 1.0]."""
        n_samples = int(self._duration * self._sr)
        t = np.arange(n_samples, dtype=np.float64) / self._sr
        left = np.zeros(n_samples, dtype=np.float64)
        right = np.zeros(n_samples, dtype=np.float64)

        # 112 BPM -> 0.5357s per beat, 4-bar chord progression (Cmaj9 -> Am9 -> Fmaj7 -> G6)
        beat_s = 60.0 / 112.0
        bar_s = beat_s * 4.0
        chords = [
            [261.63, 329.63, 392.00, 493.88, 587.33],  # Cmaj9
            [220.00, 261.63, 329.63, 392.00, 493.88],  # Am9
            [174.61, 220.00, 261.63, 329.63, 392.00],  # Fmaj7
            [196.00, 246.94, 293.66, 329.63, 392.00],  # G6
        ]
        bass_notes = [130.81, 110.00, 87.31, 98.00]

        total_bars = int(math.ceil(self._duration / bar_s))
        for bar_idx in range(total_bars):
            start_t = bar_idx * bar_s
            end_t = min(self._duration, (bar_idx + 1) * bar_s)
            i0 = int(start_t * self._sr)
            i1 = int(end_t * self._sr)
            if i1 <= i0:
                continue
            lt = t[i0:i1] - start_t
            seg_len = end_t - start_t

            # Warm electric-piano pad envelope
            env = np.minimum(1.0, lt / 0.08) * np.exp(-lt * 0.55) * np.minimum(1.0, (seg_len - lt) / 0.06)
            chord = chords[bar_idx % len(chords)]
            pad_l = np.zeros_like(lt)
            pad_r = np.zeros_like(lt)
            for k, freq in enumerate(chord):
                detune = 1.0 + (k - 2) * 0.0014
                wave = np.sin(2.0 * np.pi * freq * lt) + 0.22 * np.sin(4.0 * np.pi * freq * lt)
                wave_r = np.sin(2.0 * np.pi * freq * detune * lt) + 0.22 * np.sin(4.0 * np.pi * freq * detune * lt)
                pad_l += wave * (0.065 / len(chord))
                pad_r += wave_r * (0.065 / len(chord))
            left[i0:i1] += pad_l * env
            right[i0:i1] += pad_r * env

            # Soft pulsing bass on beats 1 and 3
            bass_f = bass_notes[bar_idx % len(bass_notes)]
            for b_offset in (0.0, 2.0):
                bt0 = start_t + b_offset * beat_s
                if bt0 >= self._duration:
                    break
                bi0 = int(bt0 * self._sr)
                bi1 = min(n_samples, int((bt0 + beat_s * 1.6) * self._sr))
                blt = t[bi0:bi1] - bt0
                benv = np.minimum(1.0, blt / 0.015) * np.exp(-blt * 3.0)
                bwave = 0.14 * (np.sin(2.0 * np.pi * bass_f * blt) + 0.3 * np.sin(4.0 * np.pi * bass_f * blt)) * benv
                left[bi0:bi1] += bwave
                right[bi0:bi1] += bwave

            # Light melodic arpeggio plucks on eighth notes
            arp_steps = 8
            for step in range(arp_steps):
                st = start_t + step * (beat_s * 0.5)
                if st >= self._duration:
                    break
                si0 = int(st * self._sr)
                si1 = min(n_samples, int((st + 0.28) * self._sr))
                slt = t[si0:si1] - st
                note_f = chord[(step + bar_idx) % len(chord)] * (2.0 if step % 3 == 0 else 1.0)
                senv = np.minimum(1.0, slt / 0.008) * np.exp(-slt * 11.0)
                pluck = 0.045 * np.sin(2.0 * np.pi * note_f * slt) * senv
                pan = 0.35 + 0.3 * ((step % 2) * 1.0)
                left[si0:si1] += pluck * (1.0 - pan)
                right[si0:si1] += pluck * pan

            # Subtle soft kick on beats 1 & 3 + gentle shaker tick on off-beats
            for beat_i in range(4):
                kt = start_t + beat_i * beat_s
                if kt >= self._duration:
                    break
                if beat_i in (0, 2):
                    ki0 = int(kt * self._sr)
                    ki1 = min(n_samples, int((kt + 0.14) * self._sr))
                    klt = t[ki0:ki1] - kt
                    kfreq = 125.0 * np.exp(-klt * 26.0) + 46.0
                    kphase = 2.0 * np.pi * np.cumsum(kfreq) / self._sr
                    kick = 0.16 * np.sin(kphase) * np.exp(-klt * 22.0)
                    left[ki0:ki1] += kick
                    right[ki0:ki1] += kick
                # Off-beat crisp soft tick
                ht = kt + beat_s * 0.5
                if ht < self._duration:
                    hi0 = int(ht * self._sr)
                    hi1 = min(n_samples, int((ht + 0.035) * self._sr))
                    hlt = t[hi0:hi1] - ht
                    rng = np.random.default_rng(bar_idx * 100 + beat_i)
                    tick = 0.022 * rng.standard_normal(hi1 - hi0) * np.exp(-hlt * 90.0)
                    left[hi0:hi1] += tick
                    right[hi0:hi1] += tick

        # Soft crystalline transition chimes at scene changes
        for idx, st in enumerate(scene_starts_s[1:], start=1):
            ci0 = int(st * self._sr)
            ci1 = min(n_samples, int((st + 0.45) * self._sr))
            if ci1 <= ci0:
                continue
            clt = t[ci0:ci1] - st
            f1 = 587.33 if idx % 2 == 1 else 659.25
            f2 = f1 * 1.5
            cenv = np.minimum(1.0, clt / 0.012) * np.exp(-clt * 8.0)
            chime = 0.055 * (np.sin(2.0 * np.pi * f1 * clt) + 0.5 * np.sin(2.0 * np.pi * f2 * clt)) * cenv
            left[ci0:ci1] += chime
            right[ci0:ci1] += chime

        # Global smooth fade-in (0.8s) and fade-out (1.6s) + soft limiter
        fade_in = np.minimum(1.0, t / 0.8)
        fade_out = np.minimum(1.0, np.maximum(0.0, (self._duration - t) / 1.6))
        master_env = fade_in * fade_out
        stereo = np.vstack([left * master_env, right * master_env])
        peak = np.max(np.abs(stereo)) + 1e-6
        if peak > 0.88:
            stereo = stereo * (0.88 / peak)
        return stereo.astype(np.float32)


@dataclass(frozen=True)
class SceneSpec:
    """Declarative storyboard scene definition."""

    scene_id: str
    duration_s: float
    renderer: Callable[[float, float], Image.Image]


class ShortVideoProducer:
    """Composes 1080x1920 vertical motion graphics cards with real app screenshots and audio."""

    def __init__(self, shots: dict[str, Path]) -> None:
        self._fonts = FontBook()
        self._shots = {k: Image.open(v).convert("RGBA") for k, v in shots.items()}
        self._figures = {
            "weight": Image.open(FIGURES_DIR / "weight_model_benchmark.png").convert("RGBA"),
            "meal": Image.open(FIGURES_DIR / "meal_optimizer_benchmark.png").convert("RGBA"),
            "cache": Image.open(FIGURES_DIR / "cache_latency_benchmark.png").convert("RGBA"),
        }
        self._bg_dark = self._make_gradient_bg((9, 34, 27), (18, 72, 55), accent=(28, 128, 94))
        self._bg_deep = self._make_gradient_bg((12, 24, 38), (15, 62, 54), accent=(37, 99, 235))
        self._shadow_cache: dict[tuple[int, int, int], Image.Image] = {}
        self._mask_cache: dict[tuple[int, int, int], Image.Image] = {}
        self._fitted_cache: dict[tuple[int, int, int, int], Image.Image] = {}

    @staticmethod
    def _make_gradient_bg(
        top_rgb: tuple[int, int, int],
        bot_rgb: tuple[int, int, int],
        accent: tuple[int, int, int],
    ) -> Image.Image:
        y = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None]
        x = np.linspace(0.0, 1.0, WIDTH, dtype=np.float32)[None, :]
        arr = np.zeros((HEIGHT, WIDTH, 3), dtype=np.float32)
        for c in range(3):
            arr[:, :, c] = top_rgb[c] * (1.0 - y) + bot_rgb[c] * y
        dist = np.sqrt(((x - 0.5) * 1.15) ** 2 + ((y - 0.28) * 1.6) ** 2)
        glow = np.clip(1.0 - dist * 1.35, 0.0, 1.0) ** 2.2
        for c in range(3):
            arr[:, :, c] = np.clip(arr[:, :, c] + glow * (accent[c] * 0.45), 0, 255)
        return Image.fromarray(arr.astype(np.uint8), mode="RGB")

    def _get_shadow_and_mask(self, bw: int, bh: int, radius: int) -> tuple[Image.Image, Image.Image]:
        key = (bw, bh, radius)
        if key not in self._shadow_cache:
            shadow = Image.new("RGBA", (bw + 36, bh + 36), (0, 0, 0, 0))
            sdraw = ImageDraw.Draw(shadow)
            sdraw.rounded_rectangle((18, 18, bw + 18, bh + 18), radius=radius, fill=(0, 0, 0, 110))
            self._shadow_cache[key] = shadow.filter(ImageFilter.GaussianBlur(12))

            mask = Image.new("L", (bw, bh), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, bw, bh), radius=radius, fill=255)
            self._mask_cache[key] = mask
        return self._shadow_cache[key], self._mask_cache[key]

    def _draw_top_chrome(
        self,
        draw: ImageDraw.ImageDraw,
        global_progress: float,
        tag_text: str,
        step_label: str,
    ) -> None:
        draw.rounded_rectangle((64, 52, WIDTH - 64, 60), radius=4, fill=(255, 255, 255, 48))
        bar_w = int((WIDTH - 128) * max(0.01, min(1.0, global_progress)))
        draw.rounded_rectangle((64, 52, 64 + bar_w, 60), radius=4, fill=(74, 222, 128, 255))

        draw.text((64, 82), tag_text, font=self._fonts.bold(28), fill=(167, 243, 208))
        step_w = draw.textlength(step_label, font=self._fonts.bold(26))
        draw.text((WIDTH - 64 - step_w, 84), step_label, font=self._fonts.bold(26), fill=(203, 213, 225))

    def _draw_centered_text(
        self,
        draw: ImageDraw.ImageDraw,
        y: int,
        text: str,
        font: ImageFont.FreeTypeFont,
        fill: tuple[int, ...],
    ) -> None:
        tw = draw.textlength(text, font=font)
        draw.text(((WIDTH - tw) / 2, y), text, font=font, fill=fill)

    def _paste_framed_screenshot(
        self,
        canvas: Image.Image,
        shot: Image.Image,
        box: tuple[int, int, int, int],
        zoom: float = 1.0,
        pad_px: int = 12,
        radius: int = 26,
    ) -> None:
        """Contain-fit an image inside a crisp white rounded card so 100% of UI/charts remain visible."""
        x0, y0, x1, y1 = box
        bw, bh = x1 - x0, y1 - y0
        shadow, mask = self._get_shadow_and_mask(bw, bh, radius)
        canvas.paste(shadow, (x0 - 18, y0 - 10), shadow)

        # Cache static fitted card when zoom == 1.0 (instant blit for benchmark charts)
        cache_key = (id(shot), bw, bh, int(round(zoom * 1000)))
        card = self._fitted_cache.get(cache_key)
        if card is None:
            card = Image.new("RGBA", (bw, bh), (255, 255, 255, 255))
            inner_w = max(1, bw - pad_px * 2)
            inner_h = max(1, bh - pad_px * 2)
            sw, sh = shot.size
            scale = min(inner_w / sw, inner_h / sh) * zoom
            rw = max(1, int(round(sw * scale)))
            rh = max(1, int(round(sh * scale)))
            resized = shot.resize((rw, rh), Image.Resampling.BILINEAR)
            ox = (bw - rw) // 2
            oy = (bh - rh) // 2
            card.paste(resized, (ox, oy), resized)
            if len(self._fitted_cache) < 24 and abs(zoom - 1.0) < 1e-4:
                self._fitted_cache[cache_key] = card

        canvas.paste(card, (x0, y0), mask)
        overlay = ImageDraw.Draw(canvas, "RGBA")
        overlay.rounded_rectangle(
            (x0, y0, x1, y1),
            radius=radius,
            outline=(255, 255, 255, 95),
            width=3,
        )

    def _draw_metric_cards(
        self,
        draw: ImageDraw.ImageDraw,
        y: int,
        cards: list[tuple[str, str, tuple[int, int, int]]],
        slide_p: float,
    ) -> None:
        n = len(cards)
        margin = 56
        gap = 18
        card_w = (WIDTH - margin * 2 - gap * (n - 1)) // n
        card_h = 156
        y_off = int((1.0 - ease_out_cubic(slide_p)) * 42)

        for idx, (label, value, accent) in enumerate(cards):
            x0 = margin + idx * (card_w + gap)
            x1 = x0 + card_w
            yy = y + y_off
            draw.rounded_rectangle(
                (x0, yy, x1, yy + card_h),
                radius=22,
                fill=(14, 34, 28, 224),
                outline=(255, 255, 255, 60),
                width=2,
            )
            draw.rounded_rectangle((x0 + 22, yy + 18, x0 + 96, yy + 25), radius=4, fill=accent)
            draw.text((x0 + 22, yy + 40), label, font=self._fonts.regular(24), fill=(203, 213, 225))
            draw.text((x0 + 22, yy + 82), value, font=self._fonts.bold(40), fill=(255, 255, 255))

    def _render_scene1_hook(self, t: float, gp: float) -> Image.Image:
        img = self._bg_dark.copy()
        draw = ImageDraw.Draw(img, "RGBA")
        self._draw_top_chrome(draw, gp, "CALORIE & WEIGHT TRACKER", "v2.1 OOP")

        e1 = ease_out_cubic(t / 0.7)
        e2 = ease_out_cubic((t - 0.55) / 0.7)
        e3 = ease_out_cubic((t - 1.25) / 0.8)

        self._draw_centered_text(
            draw,
            int(270 + (1 - e1) * 40),
            "減脂預測總是失真？",
            self._fonts.bold(78),
            (255, 255, 255, int(255 * e1)),
        )
        self._draw_centered_text(
            draw,
            int(378 + (1 - e2) * 40),
            "排餐永遠算不準？",
            self._fonts.bold(78),
            (110, 231, 183, int(255 * e2)),
        )

        if e3 > 0.01:
            cy = int(535 + (1 - e3) * 45)
            draw.rounded_rectangle(
                (64, cy, WIDTH - 64, cy + 530),
                radius=32,
                fill=(10, 26, 22, int(218 * e3)),
                outline=(74, 222, 128, int(135 * e3)),
                width=3,
            )
            self._draw_centered_text(
                draw,
                cy + 50,
                "熱量飲食與體重模擬引擎",
                self._fonts.bold(54),
                (255, 255, 255, int(255 * e3)),
            )
            self._draw_centered_text(
                draw,
                cy + 126,
                "Calorie & Weight Tracker · FastAPI + OOP",
                self._fonts.regular(31),
                (167, 243, 208, int(255 * e3)),
            )

            pills = [
                ("01  逐日動態代謝模擬 & 個人殘差校正", (34, 197, 94)),
                ("02  SciPy HiGHS 兩階段線性規劃排餐", (59, 130, 246)),
                ("03  中英雙語查詢 × L1/L2 雙層快取", (245, 158, 11)),
                ("04  全端 OOP 物件導向架構 × 53 項測試", (45, 212, 191)),
            ]
            for idx, (label, dot_col) in enumerate(pills):
                pe = ease_out_cubic((t - 1.45 - idx * 0.22) / 0.5)
                if pe <= 0.01:
                    continue
                py = cy + 206 + idx * 72
                px = int(108 + (1 - pe) * 32)
                draw.rounded_rectangle(
                    (px, py, WIDTH - 108, py + 56),
                    radius=16,
                    fill=(255, 255, 255, int(24 * pe)),
                )
                draw.ellipse((px + 20, py + 19, px + 38, py + 37), fill=(*dot_col, int(255 * pe)))
                draw.text((px + 54, py + 11), label, font=self._fonts.bold(29), fill=(241, 245, 249, int(255 * pe)))

        if t > 2.1:
            ep = ease_out_cubic((t - 2.1) / 0.7)
            y_shift = int((1 - ep) * 55)
            self._paste_framed_screenshot(
                img,
                self._shots["predict"],
                (64, 1120 + y_shift, WIDTH - 64, 1805 + y_shift),
                zoom=1.0,
                pad_px=8,
            )
        return img

    def _render_feature_scene(
        self,
        *,
        t: float,
        dur: float,
        gp: float,
        step: str,
        headline: str,
        subtitle_1: str,
        subtitle_2: str,
        shot: Image.Image,
        inset_fig: Image.Image | None,
        cards: list[tuple[str, str, tuple[int, int, int]]],
        use_deep_bg: bool = False,
        callout_lines: list[tuple[str, str]] | None = None,
    ) -> Image.Image:
        img = (self._bg_deep if use_deep_bg else self._bg_dark).copy()
        draw = ImageDraw.Draw(img, "RGBA")
        self._draw_top_chrome(draw, gp, "CALORIE & WEIGHT TRACKER", step)

        e_title = ease_out_cubic(t / 0.55)
        e_sub = ease_out_cubic((t - 0.2) / 0.55)
        e_img = ease_out_cubic((t - 0.12) / 0.65)

        draw.text(
            (56, int(150 + (1 - e_title) * 26)),
            headline,
            font=self._fonts.bold(56),
            fill=(255, 255, 255, int(255 * e_title)),
        )
        draw.text(
            (56, int(230 + (1 - e_sub) * 20)),
            subtitle_1,
            font=self._fonts.regular(33),
            fill=(167, 243, 208, int(255 * e_sub)),
        )
        draw.text(
            (56, int(278 + (1 - e_sub) * 20)),
            subtitle_2,
            font=self._fonts.regular(30),
            fill=(203, 213, 225, int(255 * e_sub)),
        )

        # Contain-fit live dashboard screenshot (1220x880 -> 968x700 exact aspect match!)
        progress = t / max(0.1, dur)
        subtle_zoom = 1.0 + 0.025 * ease_in_out(progress)
        y_off = int((1 - e_img) * 32)
        top_box = (56, 350 + y_off, WIDTH - 56, 1054 + y_off)
        self._paste_framed_screenshot(img, shot, top_box, zoom=subtle_zoom, pad_px=8)

        if inset_fig is not None:
            e_fig = ease_out_cubic((t - 0.55) / 0.6)
            if e_fig > 0.02:
                fy_off = int((1 - e_fig) * 30)
                fig_box = (56, 1094 + fy_off, WIDTH - 56, 1528 + fy_off)
                self._paste_framed_screenshot(img, inset_fig, fig_box, zoom=1.0, pad_px=12, radius=24)
        elif callout_lines:
            e_box = ease_out_cubic((t - 0.55) / 0.6)
            if e_box > 0.02:
                draw_mid = ImageDraw.Draw(img, "RGBA")
                by0 = int(1098 + (1 - e_box) * 30)
                by1 = by0 + 428
                draw_mid.rounded_rectangle(
                    (56, by0, WIDTH - 56, by1),
                    radius=26,
                    fill=(12, 28, 42, int(226 * e_box)),
                    outline=(59, 130, 246, int(150 * e_box)),
                    width=3,
                )
                draw_mid.text(
                    (92, by0 + 32),
                    "殘差校正核心演算法（ResidualBiasCalibrator）",
                    font=self._fonts.bold(34),
                    fill=(147, 197, 253, int(255 * e_box)),
                )
                for idx, (k, v) in enumerate(callout_lines):
                    ry = by0 + 106 + idx * 96
                    draw_mid.rounded_rectangle(
                        (88, ry, WIDTH - 88, ry + 78),
                        radius=16,
                        fill=(255, 255, 255, int(18 * e_box)),
                    )
                    draw_mid.text((112, ry + 10), k, font=self._fonts.bold(27), fill=(110, 231, 183, int(255 * e_box)))
                    draw_mid.text((112, ry + 43), v, font=self._fonts.regular(25), fill=(226, 232, 240, int(255 * e_box)))

        draw2 = ImageDraw.Draw(img, "RGBA")
        self._draw_metric_cards(draw2, 1595, cards, (t - 0.45) / 0.65)
        return img

    def _render_scene6_oop(self, t: float, gp: float) -> Image.Image:
        img = self._bg_deep.copy()
        draw = ImageDraw.Draw(img, "RGBA")
        self._draw_top_chrome(draw, gp, "OOP ARCHITECTURE UPGRADE", "05 / 05")

        e_h = ease_out_cubic(t / 0.55)
        draw.text(
            (64, int(152 + (1 - e_h) * 28)),
            "全端 OOP 物件導向架構",
            font=self._fonts.bold(58),
            fill=(255, 255, 255, int(255 * e_h)),
        )
        draw.text(
            (64, int(234 + (1 - e_h) * 24)),
            "封裝 · 繼承 · 多型 · 組合 · 倉儲模式",
            font=self._fonts.regular(34),
            fill=(147, 197, 253, int(255 * e_h)),
        )

        blocks = [
            (
                "01 · Domain Value Objects（封裝與不變量）",
                "UserProfile · MacroNutrients (+/-/*) · FoodCatalogItem",
                "不可變資料類別統一封裝 BMI/BMR/TDEE 與雙語比對邏輯",
                (34, 197, 94),
            ),
            (
                "02 · Strategy & Polymorphism（抽象與多型）",
                "WeightPredictionModel · BaseMealOptimizer",
                "Static / Dynamic / Calibrated 與 LP / Greedy 可插拔切換",
                (59, 130, 246),
            ),
            (
                "03 · Composition & Chain（組合與責任鏈）",
                "TwoTierFoodCache (L1+L2) · NutritionProvider Chain",
                "L1 RAM LRU + L2 SQLite 自動回填，外部 API 無縫降級",
                (245, 158, 11),
            ),
            (
                "04 · Repository & ES6 OOP（前後端分層）",
                "SQLAlchemyRepository[T] · TrackerDashboardApp",
                "路由層零 SQL 耦合；前端類別化管理圖表與離線繪圖備援",
                (45, 212, 191),
            ),
        ]

        for idx, (title, classes, desc, accent) in enumerate(blocks):
            be = ease_out_cubic((t - 0.35 - idx * 0.38) / 0.55)
            if be <= 0.01:
                continue
            y0 = int(336 + idx * 296 + (1 - be) * 42)
            y1 = y0 + 260
            draw.rounded_rectangle(
                (64, y0, WIDTH - 64, y1),
                radius=26,
                fill=(13, 28, 42, int(225 * be)),
                outline=(*accent, int(170 * be)),
                width=3,
            )
            draw.rounded_rectangle((88, y0 + 28, 100, y1 - 28), radius=6, fill=(*accent, int(255 * be)))
            draw.text((124, y0 + 30), title, font=self._fonts.bold(35), fill=(255, 255, 255, int(255 * be)))
            draw.text((124, y0 + 98), classes, font=self._fonts.bold(27), fill=(*accent, int(255 * be)))
            draw.text((124, y0 + 158), desc, font=self._fonts.regular(28), fill=(203, 213, 225, int(255 * be)))

        # Bottom green test banner
        ev = ease_out_cubic((t - 2.2) / 0.6)
        if ev > 0.01:
            by = int(1560 + (1 - ev) * 35)
            draw.rounded_rectangle(
                (64, by, WIDTH - 64, by + 188),
                radius=26,
                fill=(16, 86, 58, int(235 * ev)),
                outline=(110, 231, 183, int(200 * ev)),
                width=3,
            )
            self._draw_centered_text(
                draw,
                by + 34,
                "53 / 53 pytest 全數通過",
                self._fonts.bold(48),
                (255, 255, 255, int(255 * ev)),
            )
            self._draw_centered_text(
                draw,
                by + 112,
                "GitHub Actions CI · Docker · 可重現基準實驗",
                self._fonts.regular(30),
                (209, 250, 229, int(255 * ev)),
            )
        return img

    def _render_scene7_outro(self, t: float, gp: float) -> Image.Image:
        img = self._bg_dark.copy()
        draw = ImageDraw.Draw(img, "RGBA")
        self._draw_top_chrome(draw, gp, "CALORIE & WEIGHT TRACKER", "OPEN SOURCE")

        e1 = ease_out_cubic(t / 0.65)
        e2 = ease_out_cubic((t - 0.45) / 0.65)
        e3 = ease_out_cubic((t - 0.95) / 0.65)

        self._draw_centered_text(
            draw,
            int(510 + (1 - e1) * 36),
            "Calorie & Weight Tracker",
            self._fonts.bold(70),
            (255, 255, 255, int(255 * e1)),
        )
        self._draw_centered_text(
            draw,
            int(622 + (1 - e2) * 30),
            "用科學模型與最佳化演算法",
            self._fonts.bold(48),
            (110, 231, 183, int(255 * e2)),
        )
        self._draw_centered_text(
            draw,
            int(696 + (1 - e2) * 30),
            "精準規劃你的每一餐與體重目標",
            self._fonts.bold(48),
            (226, 232, 240, int(255 * e2)),
        )

        # Highlight summary strip
        if e3 > 0.01:
            cy = int(880 + (1 - e3) * 40)
            draw.rounded_rectangle(
                (94, cy, WIDTH - 94, cy + 430),
                radius=32,
                fill=(10, 28, 23, int(225 * e3)),
                outline=(74, 222, 128, int(160 * e3)),
                width=3,
            )
            stats = [
                ("180 天體重預測誤差降幅", "-71.5% RMSE"),
                ("Two-Stage LP 多約束通過率", "100.0%"),
                ("L1 記憶體快取查詢加速", "> 38,000x"),
                ("自動化單元與整合測試", "53 Passed"),
            ]
            for idx, (k, v) in enumerate(stats):
                sy = cy + 44 + idx * 88
                draw.text((146, sy), k, font=self._fonts.regular(32), fill=(203, 213, 225, int(255 * e3)))
                vw = draw.textlength(v, font=self._fonts.bold(36))
                draw.text((WIDTH - 146 - vw, sy - 4), v, font=self._fonts.bold(36), fill=(74, 222, 128, int(255 * e3)))

            # GitHub repo badge
            gy = cy + 490
            draw.rounded_rectangle(
                (116, gy, WIDTH - 116, gy + 114),
                radius=57,
                fill=(20, 108, 78, int(245 * e3)),
                outline=(167, 243, 208, int(210 * e3)),
                width=3,
            )
            self._draw_centered_text(
                draw,
                gy + 34,
                "github.com/ISHshue/calorie-weight-tracker",
                self._fonts.bold(34),
                (255, 255, 255, int(255 * e3)),
            )

        return img

    def build_scenes(self) -> list[SceneSpec]:
        return [
            SceneSpec("hook", 4.5, self._render_scene1_hook),
            SceneSpec(
                "prediction",
                6.5,
                lambda t, gp: self._render_feature_scene(
                    t=t,
                    dur=6.5,
                    gp=gp,
                    step="01 / 05",
                    headline="逐日動態代謝模擬",
                    subtitle_1="每日依最新體重更新 BMR / TDEE 與代謝適應",
                    subtitle_2="三條曲線即時比較：Static · Dynamic · Calibrated",
                    shot=self._shots["predict"],
                    inset_fig=self._figures["weight"],
                    cards=[
                        ("30 天 RMSE", "-59.4%", (34, 197, 94)),
                        ("180 天 RMSE", "-71.5%", (59, 130, 246)),
                        ("代謝模型", "Hall 2011", (45, 212, 191)),
                    ],
                ),
            ),
            SceneSpec(
                "calibration",
                5.5,
                lambda t, gp: self._render_feature_scene(
                    t=t,
                    dur=5.5,
                    gp=gp,
                    step="02 / 05",
                    headline="個人化殘差校正引擎",
                    subtitle_1="比對歷史體重與理論曲線，抓出飲食低報偏差",
                    subtitle_2="Empirical-Bayes 縮減權重，有效過濾水分波動",
                    shot=self._shots["logs"],
                    inset_fig=None,
                    callout_lines=[
                        ("端點雙日平均平滑（Endpoint Smoothing）", "首尾各取兩日平均，降低單日體重水分波動雜訊 50%"),
                        ("經驗貝氏 L2 縮減（Empirical-Bayes Shrinkage）", "w = ΔT / (ΔT + 10)，短天數不過度擬合，長期精準收斂"),
                        ("即時殘差視覺化（GET /api/v1/logs/analysis）", "同步對比實測體重與理論曲線，一鍵套用校正重算預測"),
                    ],
                    cards=[
                        ("範例偵測偏差", "+280 kcal/d", (245, 158, 11)),
                        ("端點平滑", "抗水分雜訊", (34, 197, 94)),
                        ("資料層", "SQLite WAL", (59, 130, 246)),
                    ],
                    use_deep_bg=True,
                ),
            ),
            SceneSpec(
                "meal_lp",
                6.5,
                lambda t, gp: self._render_feature_scene(
                    t=t,
                    dur=6.5,
                    gp=gp,
                    step="03 / 05",
                    headline="兩階段線性規劃自動排餐",
                    subtitle_1="SciPy HiGHS 同時滿足熱量、三大營養素與飲食禁忌",
                    subtitle_2="支援中英文排除食材，自動分配早／午／晚／點心",
                    shot=self._shots["lp"],
                    inset_fig=self._figures["meal"],
                    cards=[
                        ("多約束通過率", "100.0%", (34, 197, 94)),
                        ("營養素偏差", "3.28%", (59, 130, 246)),
                        ("LP 求解速度", "5.5 ms", (245, 158, 11)),
                    ],
                ),
            ),
            SceneSpec(
                "cache",
                5.5,
                lambda t, gp: self._render_feature_scene(
                    t=t,
                    dur=5.5,
                    gp=gp,
                    step="04 / 05",
                    headline="雙語查詢 × L1/L2 雙層快取",
                    subtitle_1="支援中英文與別名檢索（如雞胸肉、地瓜、鮭魚）",
                    subtitle_2="L1 記憶體 LRU + L2 SQLite 持久化自動回填",
                    shot=self._shots["food"],
                    inset_fig=self._figures["cache"],
                    cards=[
                        ("L2 SQLite", "0.57 ms", (59, 130, 246)),
                        ("L1 RAM LRU", "0.008 ms", (34, 197, 94)),
                        ("查詢加速", ">38,000x", (245, 158, 11)),
                    ],
                    use_deep_bg=True,
                ),
            ),
            SceneSpec("oop", 5.5, self._render_scene6_oop),
            SceneSpec("outro", 4.0, self._render_scene7_outro),
        ]

    def export_mp4(self, output_path: Path, preview_dir: Path | None = None) -> None:
        scenes = self.build_scenes()
        total_dur = sum(s.duration_s for s in scenes)
        scene_starts: list[float] = []
        acc = 0.0
        for s in scenes:
            scene_starts.append(acc)
            acc += s.duration_s

        print(f"Synthesizing stereo soundtrack ({total_dur:.1f}s)...")
        sample_rate = 44100
        stereo_pcm = SynthAudioComposer(total_dur, sample_rate=sample_rate).compose(scene_starts)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        raw_mp4 = output_path.with_suffix(".raw.mp4")

        print(f"Rendering {int(total_dur * FPS)} frames ({WIDTH}x{HEIGHT} @ {FPS}fps)...")
        container = av.open(str(raw_mp4), mode="w")
        vstream = container.add_stream("libx264", rate=FPS)
        vstream.width = WIDTH
        vstream.height = HEIGHT
        vstream.pix_fmt = "yuv420p"
        vstream.options = {"crf": "20", "preset": "faster"}

        astream = container.add_stream("aac", rate=sample_rate)
        astream.layout = "stereo"
        astream.bit_rate = 160000

        # Render video frames with smooth 0.35s cross-fades between scenes
        fade_s = 0.35
        total_frames = int(round(total_dur * FPS))
        saved_previews: set[str] = set()

        for frame_idx in range(total_frames):
            global_t = frame_idx / FPS
            gp = global_t / total_dur

            # Locate active scene
            scene_idx = len(scenes) - 1
            for i, start_t in enumerate(scene_starts):
                if global_t < start_t + scenes[i].duration_s:
                    scene_idx = i
                    break

            local_t = global_t - scene_starts[scene_idx]
            cur_scene = scenes[scene_idx]
            frame_img = cur_scene.renderer(local_t, gp)

            # Cross-fade with previous scene at the beginning of each new scene
            if scene_idx > 0 and local_t < fade_s:
                prev_scene = scenes[scene_idx - 1]
                prev_img = prev_scene.renderer(prev_scene.duration_s, gp)
                alpha = ease_in_out(local_t / fade_s)
                frame_img = Image.blend(prev_img, frame_img, alpha)

            # Save one representative mid-scene frame for visual QA if requested
            if preview_dir is not None and cur_scene.scene_id not in saved_previews:
                if local_t >= min(cur_scene.duration_s * 0.62, cur_scene.duration_s - 0.5):
                    preview_dir.mkdir(parents=True, exist_ok=True)
                    frame_img.save(preview_dir / f"preview_{scene_idx + 1}_{cur_scene.scene_id}.png")
                    saved_previews.add(cur_scene.scene_id)

            vframe = av.VideoFrame.from_image(frame_img)
            for packet in vstream.encode(vframe):
                container.mux(packet)

            if (frame_idx + 1) % 150 == 0 or frame_idx + 1 == total_frames:
                print(f"  Encoded {frame_idx + 1}/{total_frames} frames...")

        # Flush video stream
        for packet in vstream.encode():
            container.mux(packet)

        # Encode audio in 1024-sample stereo float planar frames
        chunk = 1024
        n_audio = stereo_pcm.shape[1]
        pts = 0
        for pos in range(0, n_audio, chunk):
            block = stereo_pcm[:, pos : pos + chunk]
            if block.shape[1] < chunk:
                pad = np.zeros((2, chunk - block.shape[1]), dtype=np.float32)
                block = np.hstack([block, pad])
            aframe = av.AudioFrame.from_ndarray(block, format="fltp", layout="stereo")
            aframe.sample_rate = sample_rate
            aframe.pts = pts
            pts += chunk
            for packet in astream.encode(aframe):
                container.mux(packet)

        for packet in astream.encode():
            container.mux(packet)

        container.close()

        # Apply faststart moov atom optimization if ffmpeg is installed
        if shutil.which("ffmpeg"):
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(raw_mp4),
                    "-c",
                    "copy",
                    "-movflags",
                    "+faststart",
                    str(output_path),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            raw_mp4.unlink(missing_ok=True)
        else:
            raw_mp4.replace(output_path)

        size_mb = output_path.stat().st_size / (1024 * 1024)
        print(f"Exported short video: {output_path} ({size_mb:.2f} MB, {total_dur:.1f}s)")


def main() -> None:
    preview_dir = Path(os.environ.get("VIDEO_PREVIEW_DIR", "")) if os.environ.get("VIDEO_PREVIEW_DIR") else None
    with tempfile.TemporaryDirectory() as tmpdir:
        shots_dir = Path(tmpdir) / "shots"
        print("Capturing live screenshots from running FastAPI dashboard...")
        shots = LiveAppCapturer(port=8765).capture_all(shots_dir)
        producer = ShortVideoProducer(shots)
        producer.export_mp4(OUT_VIDEO, preview_dir=preview_dir)


if __name__ == "__main__":
    main()
