"""Розпізнавання мовлення через OpenAI Whisper (https://github.com/openai/whisper).

Тут лише логіка без прив'язки до двигуна:
  Segmenter      ріже безперервний потік звуку з мікрофона на фрази (за паузами в мовленні);
  WhisperEngine  завантажує модель Whisper і перетворює фразу на текст (локально, без інтернету після першого завантаження);
  фільтри        відсікають «галюцинації» Whisper на тиші й звертання до стрімера за ім'ям.
Мікрофон і подачу подій у чергу робить listeners/voice.py."""
import importlib
import importlib.util
import os
import re
import sys
import time
from collections import deque

from paths import APP_DIR, FROZEN

SAMPLE_RATE = 16000                      # Whisper працює лише з 16 кГц, моно
MODELS = ("tiny", "base", "small", "medium", "turbo", "large")
MODEL_DIR = os.path.join(APP_DIR, "models", "whisper")

# Фрази, які Whisper «домальовує» на тиші чи шумі (субтитрові титри з навчальних даних). Шукаємо як підрядок.
HALLUCINATIONS = (
    "субтитри створив", "субтитри зроблені", "субтитрувальник", "редактор субтитрів",
    "дякую за перегляд", "дякуємо за перегляд", "дякую за увагу, до нових", "підписуйтесь на канал",
    "підписуйтеся на канал", "продовження наступне",
    "thanks for watching", "thank you for watching",
    "please subscribe", "amara.org", "dimatorzok",
)


LOG_PATH = os.path.join(APP_DIR, "whisper.log")
PACKAGES = {"numpy": "numpy", "sounddevice": "sounddevice", "whisper": "openai-whisper"}
NO_BUNDLE = ("У цьому exe немає Whisper. Перезберіть exe через build_exe.bat (тепер він додає Whisper) "
             "або запустіть програму через Python")


def log(msg: str):
    """Що почув і чому пропустив: у вікні exe немає консолі, тож пишемо ще й у whisper.log поруч із програмою."""
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    try:
        print("[whisper]", msg)
    except Exception:                                            # noqa: BLE001: без консолі print може не мати куди писати
        pass
    try:
        if os.path.isfile(LOG_PATH) and os.path.getsize(LOG_PATH) > 300_000:
            os.replace(LOG_PATH, LOG_PATH + ".old")
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def fix_std_streams():
    """У exe без консолі sys.stdout/sys.stderr = None, і tqdm (завантаження моделі Whisper) падає. Підставляємо заглушку."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name, None) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def check_imports():
    """Справжній імпорт потрібних бібліотек. Повертає None або зрозумілий текст помилки."""
    fix_std_streams()
    for mod, pkg in PACKAGES.items():
        try:
            importlib.import_module(mod)
        except ImportError as ex:
            if FROZEN and isinstance(ex, ModuleNotFoundError) and (ex.name or "").split(".")[0] == mod:
                return NO_BUNDLE + f" (немає {pkg})"
            return f"не вдалося завантажити {pkg}: {ex}"
        except Exception as ex:                                  # noqa: BLE001: напр. немає PortAudio, пошкоджений torch
            return f"не вдалося завантажити {pkg}: {ex}"
    return None


def installed() -> dict:
    """Які бібліотеки є. Поза exe дивимось без імпорту (він повільний, особливо torch); в exe find_spec ненадійний."""
    if FROZEN:
        out = {}
        for mod in PACKAGES:
            try:
                importlib.import_module(mod)
                out[mod] = True
            except Exception:                                    # noqa: BLE001
                out[mod] = False
        return out
    has = lambda n: importlib.util.find_spec(n) is not None
    return {mod: has(mod) for mod in PACKAGES}


def missing_packages() -> list:
    return [PACKAGES[k] for k, ok in installed().items() if not ok]


# ---------------------------------------------------------------- текст
def clean_transcript(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def is_hallucination(text: str, prompt: str = "") -> bool:
    """True, якщо це схоже на вигадку Whisper, а не на справжню фразу."""
    t = clean_transcript(text).lower()
    letters = re.sub(r"[\W\d_]+", "", t)
    if len(letters) < 2:
        return True                                           # «.», «...», «♪»
    if any(h in t for h in HALLUCINATIONS):
        return True
    if prompt and len(t) > 8 and t.strip(" .!?,") in clean_transcript(prompt).lower():
        return True                                           # повторив підказку (initial_prompt) замість мовлення
    words = re.findall(r"\w+", t)
    if len(words) >= 6 and len(set(words)) <= max(1, len(words) // 5):
        return True                                           # «так так так так так так…»
    return False


def _tokens(text: str) -> list:
    return re.findall(r"[\w'’ʼ-]+", str(text or "").lower())


def match_wake_word(text: str, words) -> tuple:
    """Шукає звертання до стрімера («Кіра, ...»). Повертає (знайдено, текст без звертання на початку)."""
    wake = {w.strip().lower() for w in (words or []) if str(w).strip()}
    if not wake:
        return False, clean_transcript(text)
    original = clean_transcript(text)
    toks = _tokens(original)
    if not any(t in wake for t in toks):
        return False, original
    m = re.match(r"^\W*([\w'’ʼ-]+)[\s,.:;!?—-]*", original)
    if m and m.group(1).lower() in wake:                      # звертання на початку: прибираємо його
        rest = original[m.end():].strip()
        return True, rest or original
    return True, original


# ---------------------------------------------------------------- фрази з потоку звуку
class Segmenter:
    """Енергетичний детектор мовлення: збирає блоки звуку у фрази.

    feed(block) повертає список готових фраз (numpy float32, 16 кГц). Поріг гучності адаптивний:
    він стежить за фоновим шумом, а energy_threshold — це мінімум, нижче якого звук точно тиша."""

    def __init__(self, sample_rate=SAMPLE_RATE, energy_threshold=0.015, noise_ratio=3.0, silence_seconds=0.8,
                 min_speech_seconds=0.4, max_seconds=20.0, preroll_seconds=0.3):
        import numpy as np
        self.np = np
        self.sr = sample_rate
        self.min_rms = float(energy_threshold)
        self.noise_ratio = float(noise_ratio)
        self.silence_limit = float(silence_seconds)
        self.min_speech = float(min_speech_seconds)
        self.max_len = float(max_seconds)
        self.preroll_seconds = float(preroll_seconds)
        self.noise = 0.0
        self.reset()

    def reset(self):
        self._pre = deque()
        self._pre_len = 0.0
        self._buf = []
        self._buf_len = 0.0
        self._levels = []
        self._speech = 0.0
        self._silence = 0.0
        self.active = False

    def level(self, block) -> float:
        return float(self.np.sqrt(self.np.mean(self.np.square(block)))) if len(block) else 0.0

    def threshold(self) -> float:
        return max(self.min_rms, self.noise * self.noise_ratio)

    def feed(self, block) -> list:
        np = self.np
        block = np.asarray(block, dtype=np.float32).reshape(-1)
        dur = len(block) / self.sr
        rms = self.level(block)
        loud = rms >= self.threshold()
        out = []
        if not self.active:
            if not loud:
                self.noise = rms if self.noise == 0.0 else 0.95 * self.noise + 0.05 * rms   # вчимося фону лише на тиші
                self._pre.append(block)
                self._pre_len += dur
                while self._pre_len > self.preroll_seconds and self._pre:
                    self._pre_len -= len(self._pre.popleft()) / self.sr
                return out
            self.active = True                                   # початок мовлення: беремо ще й трохи звуку перед ним
            self._buf = list(self._pre)
            self._buf_len = self._pre_len
            self._levels = []
            self._pre.clear()
            self._pre_len = 0.0
            self._speech = self._silence = 0.0
        self._buf.append(block)
        self._buf_len += dur
        self._levels.append(rms)
        if loud:
            self._speech += dur
            self._silence = 0.0
        else:
            self._silence += dur
        if self._silence >= self.silence_limit or self._buf_len >= self.max_len:
            audio = np.concatenate(self._buf) if self._buf else np.zeros(0, dtype=np.float32)
            speech, cut = self._speech, self._silence < self.silence_limit      # cut: обірвано за довжиною, а не паузою
            steady = cut and self._is_steady_noise()
            if steady:                       # гучність «рівна»: це вентилятор чи гул, а не мова. Підіймаємо поріг над ним
                mean = sum(self._levels) / len(self._levels)
                self.noise = max(self.noise, 1.3 * mean / self.noise_ratio)
            self.reset()
            if speech >= self.min_speech and not steady:
                out.append(audio)
        return out

    def _is_steady_noise(self) -> bool:
        """Мова дуже нерівна за гучністю (склади, паузи), а гул майже постійний: розкид гучності малий."""
        lv = self._levels
        if len(lv) < 30:
            return False
        mean = sum(lv) / len(lv)
        if mean <= 0:
            return False
        std = (sum((x - mean) ** 2 for x in lv) / len(lv)) ** 0.5
        return std / mean < 0.35


# ---------------------------------------------------------------- модель
class WhisperEngine:
    """Обгортка над whisper.load_model / model.transcribe. Модель вантажиться при першому використанні."""

    def __init__(self, cfg: dict):
        self.model_name = str(cfg.get("model") or "small")
        self.language = str(cfg.get("language") or "uk").strip().lower()
        self.device = str(cfg.get("device") or "auto").lower()
        self.prompt = str(cfg.get("prompt") or "").strip()
        self.no_speech_max = float(cfg.get("no_speech_threshold", 0.6))
        self.logprob_min = float(cfg.get("logprob_threshold", -1.0))
        self.model = None
        self.used_device = ""

    def _pick_device(self) -> str:
        if self.device in ("cpu", "cuda", "mps"):
            return self.device
        try:
            import torch
            if torch.cuda.is_available():
                return "cuda"
        except Exception:                                        # noqa: BLE001: без torch просто працюємо на процесорі
            pass
        return "cpu"

    def load(self):
        fix_std_streams()
        import whisper
        os.makedirs(MODEL_DIR, exist_ok=True)
        self.used_device = self._pick_device()
        self.model = whisper.load_model(self.model_name, device=self.used_device, download_root=MODEL_DIR)
        return self.model

    def transcribe(self, audio) -> dict:
        """Фраза (numpy float32, 16 кГц) -> {"text", "language", "confidence", "no_speech"}. Порожній text = нічого не почули."""
        if self.model is None:
            self.load()
        opts = dict(fp16=self.used_device == "cuda", temperature=0.0, condition_on_previous_text=False,
                    no_speech_threshold=self.no_speech_max, logprob_threshold=self.logprob_min,
                    compression_ratio_threshold=2.4, verbose=None)
        if self.language and self.language != "auto":
            opts["language"] = self.language
        if self.prompt:
            opts["initial_prompt"] = self.prompt
        result = self.model.transcribe(audio, **opts)
        segs = result.get("segments") or []
        text = clean_transcript(result.get("text"))
        no_speech = max((float(s.get("no_speech_prob", 0.0)) for s in segs), default=0.0)
        logprob = min((float(s.get("avg_logprob", 0.0)) for s in segs), default=0.0)
        # Whisper впевнений, що тут тиша, і водночас невпевнений у тексті — це галюцинація
        if segs and no_speech > self.no_speech_max and logprob < self.logprob_min:
            text = ""
        if is_hallucination(text, self.prompt):
            text = ""
        conf = 0.0 if not segs else max(0.0, min(1.0, 1.0 + logprob / 2.0))   # avg_logprob 0 -> 1.0, -2 -> 0.0
        return {"text": text, "language": result.get("language") or self.language, "confidence": round(conf, 2),
                "no_speech": round(no_speech, 2)}


# ---------------------------------------------------------------- мікрофони
def list_input_devices() -> list:
    """Назви пристроїв, що вміють записувати звук. Порожній список, якщо sounddevice/PortAudio недоступні."""
    try:
        import sounddevice as sd
        return [d["name"] for d in sd.query_devices() if d.get("max_input_channels", 0) > 0]
    except Exception:                                            # noqa: BLE001
        return []


def resolve_input_device(spec):
    """"" -> типовий мікрофон; число -> індекс; інакше шукаємо за частиною назви. Повертає індекс або None."""
    spec = str(spec if spec is not None else "").strip()
    if not spec:
        return None
    if spec.isdigit():
        return int(spec)
    import sounddevice as sd
    for i, d in enumerate(sd.query_devices()):
        if d.get("max_input_channels", 0) > 0 and spec.lower() in d["name"].lower():
            return i
    raise ValueError(f"мікрофон «{spec}» не знайдено")
