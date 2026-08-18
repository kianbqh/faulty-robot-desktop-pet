from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import html
import json
import logging
from logging.handlers import RotatingFileHandler
import math
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time
from typing import Any


# Resolve every writable path before importing Qt.  The packaged app is built as
# an onedir bundle, so it never needs to unpack itself into the system temp dir.
SELF_TEST_MODE = "--self-test" in sys.argv
if getattr(sys, "frozen", False):
    APP_ROOT = Path(sys.executable).resolve().parent
    BUNDLE_ROOT = Path(getattr(sys, "_MEIPASS", APP_ROOT))
else:
    APP_ROOT = Path(__file__).resolve().parents[1]
    BUNDLE_ROOT = APP_ROOT

# Portable by default: settings, history, logs and encrypted credentials live
# beside the source checkout or the onedir executable.  An explicit override is
# available for managed installations; no Windows profile directory is chosen
# implicitly.
storage_override = os.environ.get("FAULTY_ROBOT_DATA_DIR", "").strip()
STORAGE_ROOT = Path(storage_override).expanduser().resolve() if storage_override else APP_ROOT

if SELF_TEST_MODE:
    STORAGE_ROOT = APP_ROOT / "work" / "self-test-runtime"

DATA_ROOT = STORAGE_ROOT / "data"
TEMP_ROOT = DATA_ROOT / "tmp"
LOG_ROOT = DATA_ROOT / "logs"
PROFILE_ROOT = DATA_ROOT / "profile"
try:
    for folder in (DATA_ROOT, TEMP_ROOT, LOG_ROOT, PROFILE_ROOT / "Roaming", PROFILE_ROOT / "Local"):
        folder.mkdir(parents=True, exist_ok=True)
except OSError as exc:
    message = f"故障机器人无法创建本地运行目录：\n{DATA_ROOT}\n\n{exc}"
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, message, "故障机器人", 0x10)
        except Exception:
            pass
    else:
        print(message, file=sys.stderr)
    raise SystemExit(1)

for key, value in {
    "TEMP": TEMP_ROOT,
    "TMP": TEMP_ROOT,
    "TMPDIR": TEMP_ROOT,
    "APPDATA": PROFILE_ROOT / "Roaming",
    "LOCALAPPDATA": PROFILE_ROOT / "Local",
    "XDG_CACHE_HOME": DATA_ROOT / "cache",
    "PYTHONPYCACHEPREFIX": DATA_ROOT / "pycache",
}.items():
    os.environ[key] = str(value)
tempfile.tempdir = str(TEMP_ROOT)

os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
os.environ.setdefault("QT_SCALE_FACTOR_ROUNDING_POLICY", "PassThrough")

from PySide6.QtCore import (  # noqa: E402
    QByteArray,
    QEvent,
    QLockFile,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (  # noqa: E402
    QAction,
    QActionGroup,
    QColor,
    QDesktopServices,
    QFont,
    QGuiApplication,
    QIcon,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtNetwork import (  # noqa: E402
    QNetworkAccessManager,
    QNetworkReply,
    QNetworkRequest,
)
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSystemTrayIcon,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)


APP_NAME = "故障机器人"
APP_VERSION = "1.2.0"
ASSET_PATH = BUNDLE_ROOT / "assets" / "robot-pet.png"
CHIBI_ASSET_PATH = BUNDLE_ROOT / "assets" / "robot-pet-chibi.png"
CHIBI_FRONT_ASSET_PATH = BUNDLE_ROOT / "assets" / "robot-pet-chibi-front-v2.png"
ICON_PATH = BUNDLE_ROOT / "assets" / "tower-pet.ico"
CONFIG_PATH = DATA_ROOT / "settings.json"
HISTORY_PATH = DATA_ROOT / "conversation.json"
API_KEY_PATH = DATA_ROOT / "secrets" / "openai-api-key.dpapi.json"

PET_SIZE_MIN = 60
PET_SIZE_MAX = 150
PET_SIZE_DEFAULT = 80

SKIN_SPECS: dict[
    str,
    tuple[str, Path, bool, tuple[float, float], tuple[float, float]],
] = {
    "original": ("原版故障机器人", ASSET_PATH, True, (0.475, 0.462), (0.69, 0.08)),
    "chibi_front": ("Q版 · 抱芯", CHIBI_FRONT_ASSET_PATH, False, (0.50, 0.55), (0.50, 0.075)),
    "chibi": ("Q版 · 活泼", CHIBI_ASSET_PATH, True, (0.505, 0.565), (0.66, 0.07)),
}


def normalize_pet_size(value: Any) -> int:
    if type(value) is not int:
        return PET_SIZE_DEFAULT
    return max(PET_SIZE_MIN, min(PET_SIZE_MAX, value))


LOGGING_ERROR = ""


def setup_logging() -> logging.Logger:
    global LOGGING_ERROR
    logger = logging.getLogger("tower_pet")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        try:
            handler = RotatingFileHandler(
                LOG_ROOT / "tower-pet.log",
                maxBytes=1_000_000,
                backupCount=2,
                encoding="utf-8",
            )
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            logger.addHandler(handler)
        except OSError as exc:
            LOGGING_ERROR = f"日志无法写入程序目录：{exc}"
            logger.addHandler(logging.NullHandler())
    return logger


LOGGER = setup_logging()


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


class SettingsStore:
    DEFAULTS: dict[str, Any] = {
        "x": None,
        "y": None,
        "always_on_top": True,
        "reduced_motion": False,
        "save_history": True,
        "facing_mode": "auto",
        "skin": "original",
        "pet_size_percent": PET_SIZE_DEFAULT,
        "model": "gpt-5.6-luna",
        "safety_identifier": "",
    }

    def __init__(self, path: Path, read_only: bool = False):
        self.path = path
        self.read_only = read_only
        self.values = dict(self.DEFAULTS)
        self.loaded_keys: set[str] = set()
        self.load()

    def load(self) -> None:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for key in self.DEFAULTS:
                        if key in raw:
                            self.values[key] = raw[key]
                            self.loaded_keys.add(key)
            except Exception as exc:
                LOGGER.warning("Settings could not be loaded: %s", type(exc).__name__)
        if not self.values.get("safety_identifier"):
            self.values["safety_identifier"] = "tower-pet-" + secrets.token_hex(12)

    def save(self) -> None:
        if self.read_only:
            return
        try:
            atomic_write_json(self.path, self.values)
        except Exception as exc:
            LOGGER.error("Settings could not be saved: %s", type(exc).__name__)

    def get(self, key: str) -> Any:
        return self.values.get(key, self.DEFAULTS.get(key))

    def was_loaded(self, key: str) -> bool:
        return key in self.loaded_keys

    def set(self, key: str, value: Any, save: bool = True) -> None:
        if key in self.DEFAULTS:
            self.values[key] = value
            if save:
                self.save()


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


class ApiKeyStore:
    """Stores only a Windows DPAPI-protected blob on the G drive."""

    VERSION = 1
    CRYPTPROTECT_UI_FORBIDDEN = 0x1

    def __init__(self, path: Path):
        self.path = path
        self.last_error = ""
        self._crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._crypt32.CryptProtectData.argtypes = [
            ctypes.POINTER(_DataBlob),
            wintypes.LPCWSTR,
            ctypes.POINTER(_DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_DataBlob),
        ]
        self._crypt32.CryptProtectData.restype = wintypes.BOOL
        self._crypt32.CryptUnprotectData.argtypes = [
            ctypes.POINTER(_DataBlob),
            ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(_DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_DataBlob),
        ]
        self._crypt32.CryptUnprotectData.restype = wintypes.BOOL
        self._kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        self._kernel32.LocalFree.restype = ctypes.c_void_p

    @staticmethod
    def _input_blob(value: bytearray) -> tuple[_DataBlob, Any]:
        buffer_type = ctypes.c_ubyte * len(value)
        buffer = buffer_type.from_buffer(value)
        blob = _DataBlob(
            len(value),
            ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)),
        )
        return blob, buffer

    def _free_blob(self, blob: _DataBlob) -> None:
        if blob.pbData:
            ctypes.memset(blob.pbData, 0, blob.cbData)
            self._kernel32.LocalFree(ctypes.cast(blob.pbData, ctypes.c_void_p))

    def _protect(self, plaintext: str) -> bytes:
        source = bytearray(plaintext.encode("utf-8"))
        input_blob, input_buffer = self._input_blob(source)
        output_blob = _DataBlob()
        try:
            ok = self._crypt32.CryptProtectData(
                ctypes.byref(input_blob),
                APP_NAME,
                None,
                None,
                None,
                self.CRYPTPROTECT_UI_FORBIDDEN,
                ctypes.byref(output_blob),
            )
            if not ok:
                raise ctypes.WinError(ctypes.get_last_error())
            return ctypes.string_at(output_blob.pbData, output_blob.cbData)
        finally:
            del input_buffer
            for index in range(len(source)):
                source[index] = 0
            self._free_blob(output_blob)

    def _unprotect(self, encrypted: bytes) -> str:
        source = bytearray(encrypted)
        input_blob, input_buffer = self._input_blob(source)
        output_blob = _DataBlob()
        description = wintypes.LPWSTR()
        clear = bytearray()
        try:
            ok = self._crypt32.CryptUnprotectData(
                ctypes.byref(input_blob),
                ctypes.byref(description),
                None,
                None,
                None,
                self.CRYPTPROTECT_UI_FORBIDDEN,
                ctypes.byref(output_blob),
            )
            if not ok:
                raise ctypes.WinError(ctypes.get_last_error())
            clear = bytearray(output_blob.cbData)
            if clear:
                clear_buffer = (ctypes.c_ubyte * len(clear)).from_buffer(clear)
                ctypes.memmove(clear_buffer, output_blob.pbData, len(clear))
            return clear.decode("utf-8")
        finally:
            del input_buffer
            for index in range(len(source)):
                source[index] = 0
            for index in range(len(clear)):
                clear[index] = 0
            self._free_blob(output_blob)
            if description:
                self._kernel32.LocalFree(ctypes.cast(description, ctypes.c_void_p))

    @staticmethod
    def _validated(api_key: str) -> str:
        normalized = api_key.strip()
        if not 20 <= len(normalized) <= 512:
            raise ValueError("API Key 长度不正确。")
        if any(character in normalized for character in ("\r", "\n", "\x00")):
            raise ValueError("API Key 中包含无效字符。")
        return normalized

    def has_saved(self) -> bool:
        return self.path.exists()

    def save(self, api_key: str) -> None:
        normalized = self._validated(api_key)
        encrypted = self._protect(normalized)
        if self._unprotect(encrypted) != normalized:
            raise RuntimeError("API Key 加密校验失败。")
        atomic_write_json(
            self.path,
            {
                "version": self.VERSION,
                "provider": "windows-dpapi-user",
                "blob": base64.b64encode(encrypted).decode("ascii"),
            },
        )
        self.last_error = ""

    def load(self) -> str:
        self.last_error = ""
        if not self.path.exists():
            return ""
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict) or payload.get("version") != self.VERSION:
                raise ValueError("unsupported credential format")
            encoded = payload.get("blob")
            if not isinstance(encoded, str):
                raise ValueError("credential blob is missing")
            encrypted = base64.b64decode(encoded, validate=True)
            return self._validated(self._unprotect(encrypted))
        except Exception as exc:
            self.last_error = "本地 API Key 无法解密，请重新输入。"
            LOGGER.warning("Local API credential could not be loaded: %s", type(exc).__name__)
            return ""

    def delete(self) -> None:
        if self.path.exists():
            self.path.unlink()
        self.last_error = ""

    def resolve(self) -> tuple[str, str]:
        local = self.load()
        if local:
            return local, "local"
        environment = os.environ.get("OPENAI_API_KEY", "").strip()
        if environment:
            return environment, "environment"
        return "", "missing"

    def roundtrip_self_test(self) -> None:
        sample = "self-test-placeholder-key-1234567890"
        if self._unprotect(self._protect(sample)) != sample:
            raise RuntimeError("DPAPI roundtrip failed")


class HistoryStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> list[dict[str, str]]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                return []
            result: list[dict[str, str]] = []
            for item in raw[-50:]:
                if (
                    isinstance(item, dict)
                    and item.get("role") in {"user", "assistant"}
                    and isinstance(item.get("content"), str)
                ):
                    result.append({"role": item["role"], "content": item["content"]})
            return result
        except Exception as exc:
            LOGGER.warning("Conversation could not be loaded: %s", type(exc).__name__)
            return []

    def save(self, messages: list[dict[str, str]]) -> None:
        try:
            atomic_write_json(self.path, messages[-50:])
        except Exception as exc:
            LOGGER.error("Conversation could not be saved: %s", type(exc).__name__)

    def clear(self) -> None:
        try:
            if self.path.exists():
                self.path.unlink()
        except Exception as exc:
            LOGGER.warning("Conversation file could not be removed: %s", type(exc).__name__)


def extract_output_text(payload: dict[str, Any]) -> str:
    direct = payload.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    chunks: list[str] = []
    for item in payload.get("output", []):
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        for content in item.get("content", []):
            if not isinstance(content, dict):
                continue
            if content.get("type") in {"output_text", "text"} and isinstance(content.get("text"), str):
                chunks.append(content["text"])
    return "\n".join(chunks).strip()


def extract_refusal_text(payload: dict[str, Any]) -> str:
    for item in payload.get("output", []):
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        for content in item.get("content", []):
            if not isinstance(content, dict) or content.get("type") != "refusal":
                continue
            refusal = content.get("refusal") or content.get("text")
            if isinstance(refusal, str) and refusal.strip():
                return refusal.strip()
    return ""


def interpret_response(payload: dict[str, Any]) -> tuple[str, str]:
    error = payload.get("error")
    if isinstance(error, dict):
        return "", "OpenAI 返回了处理错误，请稍后重试。"

    status = payload.get("status")
    text = extract_output_text(payload)
    refusal = extract_refusal_text(payload)
    if refusal:
        return refusal, ""
    if status == "failed":
        return "", "回复生成失败，请稍后重试。"
    if status == "incomplete":
        reason = payload.get("incomplete_details")
        reason_value = reason.get("reason") if isinstance(reason, dict) else ""
        if text:
            suffix = "\n\n（回复达到长度限制，已提前结束。）" if reason_value == "max_output_tokens" else "\n\n（回复未完整生成。）"
            return text + suffix, ""
        return "", "回复未完整生成，请缩短问题后重试。"
    if text:
        return text, ""
    return "", "回复完成了，但没有返回文字内容。请换一种问法重试。"


class ResponsesClient(QObject):
    succeeded = Signal(str)
    failed = Signal(str)
    busy_changed = Signal(bool)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.manager = QNetworkAccessManager(self)
        self.reply: QNetworkReply | None = None
        self.cancel_reason = ""

    @property
    def busy(self) -> bool:
        return self.reply is not None

    def send(
        self,
        api_key: str,
        model: str,
        messages: list[dict[str, str]],
        safety_identifier: str,
    ) -> None:
        if self.reply is not None:
            return
        payload = {
            "model": model,
            "instructions": (
                "你是名为“故障机器人”的友好桌面机械助手。优先使用自然、简洁的中文；"
                "用户使用其他语言时跟随用户。先直接回答，再补充必要信息。"
                "不要声称已完成你实际无法完成的后台操作。"
            ),
            "input": messages[-16:],
            "store": False,
            "max_output_tokens": 1200,
            "text": {"verbosity": "low"},
            "safety_identifier": safety_identifier,
        }
        body = QByteArray(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        request = QNetworkRequest(QUrl("https://api.openai.com/v1/responses"))
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
        request.setRawHeader(b"Authorization", ("Bearer " + api_key).encode("utf-8"))
        request.setRawHeader(b"User-Agent", f"TowerPet/{APP_VERSION}".encode("ascii"))
        request.setTransferTimeout(90_000)
        self.cancel_reason = ""
        self.reply = self.manager.post(request, body)
        self.reply.finished.connect(self._on_finished)
        self.busy_changed.emit(True)

    def cancel(self, reason: str = "user") -> None:
        if self.reply is not None:
            self.cancel_reason = reason
            self.reply.abort()

    def _friendly_error(
        self,
        status: int,
        network_error: QNetworkReply.NetworkError,
        error_code: str = "",
    ) -> str:
        if self.cancel_reason == "user":
            return "已取消这次请求。"
        if self.cancel_reason == "timeout":
            return "请求超时了，问题已经保留，可以稍后重试。"
        if network_error == QNetworkReply.NetworkError.TimeoutError:
            return "请求超时了，问题已经保留，可以稍后重试。"
        if status in {401, 403}:
            return "API 密钥无效、已过期，或当前项目没有该模型权限。请检查设置中的 API Key。"
        if status in {400, 404, 422}:
            if "model" in error_code.lower():
                return "所选模型不可用。请在设置中更换模型名称后重试。"
            return "所选模型或请求参数不受支持，请检查设置后重试。"
        if status in {402}:
            return "API 账户的计费或额度当前不可用，请检查 OpenAI 平台用量。"
        if status in {408}:
            return "请求超时了，请稍后重试。"
        if status == 429:
            return "请求太频繁或额度不足，请稍后再试并检查 API 用量。"
        if status >= 500:
            return "OpenAI 服务暂时不可用，请稍后重试。"
        if network_error != QNetworkReply.NetworkError.NoError:
            return "当前无法连接网络。桌宠仍可正常使用，联网后请手动重试。"
        return "没有收到可用回复，请稍后重试。"

    def _on_finished(self) -> None:
        reply = self.reply
        if reply is None:
            return
        status_value = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        status = int(status_value) if status_value is not None else 0
        network_error = reply.error()
        raw = bytes(reply.readAll())
        request_id = bytes(reply.rawHeader(b"x-request-id")).decode("ascii", "replace")[:128]
        self.reply = None
        self.busy_changed.emit(False)

        try:
            if status == 200 and network_error == QNetworkReply.NetworkError.NoError:
                try:
                    payload = json.loads(raw.decode("utf-8"))
                    text, error_message = interpret_response(payload)
                    if text:
                        self.succeeded.emit(text)
                    else:
                        LOGGER.warning("Response had no usable text: request_id=%s", request_id)
                        self.failed.emit(error_message)
                except Exception as exc:
                    LOGGER.warning(
                        "Response JSON could not be parsed: error=%s request_id=%s",
                        type(exc).__name__,
                        request_id,
                    )
                    self.failed.emit("回复格式异常，请稍后重试。")
            else:
                error_code = ""
                try:
                    error_payload = json.loads(raw.decode("utf-8"))
                    error_object = error_payload.get("error") if isinstance(error_payload, dict) else None
                    if isinstance(error_object, dict):
                        error_code = str(error_object.get("code") or error_object.get("type") or "")[:80]
                except Exception:
                    pass
                LOGGER.warning(
                    "OpenAI request failed: status=%s network_error=%s error_code=%s request_id=%s",
                    status,
                    network_error.name,
                    error_code,
                    request_id,
                )
                self.failed.emit(self._friendly_error(status, network_error, error_code))
        finally:
            reply.deleteLater()


class MessageInput(QPlainTextEdit):
    send_requested = Signal()
    escape_requested = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter}:
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                super().keyPressEvent(event)
            else:
                self.send_requested.emit()
            return
        if event.key() == Qt.Key.Key_Escape:
            self.escape_requested.emit()
            return
        super().keyPressEvent(event)


class ChatPanel(QWidget):
    send_requested = Signal(str)
    cancel_requested = Signal()
    clear_requested = Signal()
    settings_requested = Signal()
    close_requested = Signal()
    position_committed = Signal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("故障机器人 · AI 对话")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(440, 540)
        self._drag_offset: QPoint | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        card = QFrame(self)
        card.setObjectName("chatCard")
        card.setStyleSheet(
            """
            QFrame#chatCard { background: #10282f; border: 1px solid #2c7180; border-radius: 20px; }
            QLabel { color: #dff9fb; background: transparent; }
            QTextBrowser { background: #0a1c22; color: #e9fbfc; border: 1px solid #24535e;
                           border-radius: 12px; padding: 8px; selection-background-color: #168da0; }
            QPlainTextEdit { background: #0b2026; color: #f1ffff; border: 1px solid #317481;
                             border-radius: 11px; padding: 8px; selection-background-color: #168da0; }
            QPushButton { background: #1b8192; color: white; border: none; border-radius: 10px;
                          padding: 8px 13px; font-weight: 600; }
            QPushButton:hover { background: #24a0b2; }
            QPushButton:pressed { background: #126573; }
            QPushButton:disabled { background: #34525a; color: #8da4aa; }
            QPushButton#ghost { background: transparent; border: 1px solid #315f69; color: #c7e9ed; }
            QPushButton#ghost:hover { background: #173b44; }
            """
        )
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 15)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("◉  故障机器人 · AI 对话")
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: #71e3ed;")
        title.setCursor(Qt.CursorShape.SizeAllCursor)
        title.installEventFilter(self)
        header.addWidget(title)
        header.addStretch(1)
        settings = QPushButton("设置")
        settings.setObjectName("ghost")
        settings.setFixedHeight(30)
        settings.clicked.connect(self.settings_requested)
        header.addWidget(settings)
        close = QPushButton("×")
        close.setObjectName("ghost")
        close.setFixedSize(32, 30)
        close.clicked.connect(lambda _checked=False: self.close_requested.emit())
        header.addWidget(close)
        layout.addLayout(header)

        self.transcript = QTextBrowser()
        self.transcript.setOpenExternalLinks(False)
        self.transcript.setFont(QFont("Microsoft YaHei UI", 10))
        layout.addWidget(self.transcript, 1)

        self.status = QLabel("准备好了")
        self.status.setStyleSheet("color: #8fc0c7; font-size: 12px;")
        layout.addWidget(self.status)

        self.input = MessageInput()
        self.input.setPlaceholderText("问我任何问题…  Enter 发送，Shift+Enter 换行")
        self.input.setFont(QFont("Microsoft YaHei UI", 10))
        self.input.setMinimumHeight(76)
        self.input.setMaximumHeight(100)
        self.input.send_requested.connect(self._emit_send)
        self.input.escape_requested.connect(self.close_requested.emit)
        layout.addWidget(self.input)

        buttons = QHBoxLayout()
        self.clear_button = QPushButton("清空")
        self.clear_button.setObjectName("ghost")
        self.clear_button.clicked.connect(self.clear_requested)
        buttons.addWidget(self.clear_button)
        buttons.addStretch(1)
        self.send_button = QPushButton("发送")
        self.send_button.clicked.connect(self._send_or_cancel)
        buttons.addWidget(self.send_button)
        layout.addLayout(buttons)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.MouseButtonPress:
            mouse = event
            if mouse.button() == Qt.MouseButton.LeftButton:
                self._drag_offset = mouse.globalPosition().toPoint() - self.frameGeometry().topLeft()
                return True
        if event.type() == QEvent.Type.MouseMove and self._drag_offset is not None:
            mouse = event
            if mouse.buttons() & Qt.MouseButton.LeftButton:
                self.move(mouse.globalPosition().toPoint() - self._drag_offset)
                return True
        if event.type() == QEvent.Type.MouseButtonRelease:
            was_dragging = self._drag_offset is not None
            self._drag_offset = None
            if was_dragging:
                self.position_committed.emit()
            return True
        return super().eventFilter(watched, event)

    def _emit_send(self) -> None:
        text = self.input.toPlainText().strip()
        if text and self.send_button.text() != "取消":
            self.input.clear()
            self.send_requested.emit(text)

    def _send_or_cancel(self) -> None:
        if self.send_button.text() == "取消":
            self.cancel_requested.emit()
        else:
            self._emit_send()

    def set_busy(self, busy: bool) -> None:
        self.send_button.setText("取消" if busy else "发送")
        self.clear_button.setEnabled(not busy)
        self.input.setEnabled(not busy)
        self.status.setText("正在思考…" if busy else "准备好了")
        if not busy:
            self.input.setFocus()

    def set_key_status(self, present: bool, model: str, source: str = "missing") -> None:
        if present:
            source_text = "本地加密密钥" if source == "local" else "环境变量密钥"
            self.status.setText(f"已使用{source_text} · {model}")
        else:
            self.status.setText("未设置 API Key")

    def append_message(self, role: str, text: str) -> None:
        safe = html.escape(text).replace("\n", "<br>")
        if role == "user":
            block = (
                "<div style='margin:9px 0 9px 42px;padding:10px 12px;background:#175b68;"
                "border-radius:12px;color:#f2ffff;'><b>你</b><br>" + safe + "</div>"
            )
        elif role == "assistant":
            block = (
                "<div style='margin:9px 38px 9px 0;padding:10px 12px;background:#143b44;"
                "border-radius:12px;color:#e8fbfd;'><b style='color:#66dce7'>故障机器人</b><br>"
                + safe
                + "</div>"
            )
        else:
            block = (
                "<div style='margin:8px 18px;padding:9px 11px;background:#443921;"
                "border-radius:10px;color:#ffe6a6;'>" + safe + "</div>"
            )
        self.transcript.append(block)
        bar = self.transcript.verticalScrollBar()
        bar.setValue(bar.maximum())

    def reset_messages(self, messages: list[dict[str, str]]) -> None:
        self.transcript.clear()
        if not messages:
            self.append_message(
                "assistant",
                "你好，我是故障机器人。点住我可以拖动，右键可以打开菜单；在设置中填入 API Key 后我就能和你聊天。",
            )
        else:
            for item in messages:
                self.append_message(item["role"], item["content"])

    def position_next_to(self, pet_geometry: QRect) -> None:
        center = pet_geometry.center()
        screen = QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()
        available = screen.availableGeometry()
        gap = 10
        if pet_geometry.left() - available.left() >= self.width() + gap:
            x = pet_geometry.left() - self.width() - gap
        else:
            x = pet_geometry.right() + gap
        x = max(available.left(), min(x, available.right() - self.width() + 1))
        y = pet_geometry.bottom() - self.height() + 20
        y = max(available.top(), min(y, available.bottom() - self.height() + 1))
        self.move(x, y)


class SettingsDialog(QDialog):
    def __init__(
        self,
        settings: SettingsStore,
        key_source: str,
        has_saved_key: bool,
        key_error: str = "",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("故障机器人设置")
        self.setModal(True)
        self.setMinimumWidth(470)
        self.setStyleSheet(
            """
            QDialog { background: #10282f; color: #e9fbfc; }
            QLabel, QCheckBox { color: #e9fbfc; }
            QComboBox, QLineEdit { background:#0b2026; color:#f1ffff; border:1px solid #317481;
                                  border-radius:8px; padding:7px; }
            QSlider::groove:horizontal { height:6px; background:#254953; border-radius:3px; }
            QSlider::handle:horizontal { width:18px; margin:-6px 0; background:#71e3ed;
                                         border-radius:9px; }
            QPushButton { background:#1b8192; color:white; border:none; border-radius:9px;
                          padding:8px 14px; }
            QPushButton:hover { background:#24a0b2; }
            """
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(13)

        title = QLabel("故障机器人设置")
        title.setStyleSheet("font-size:18px;font-weight:700;color:#71e3ed;")
        layout.addWidget(title)

        if key_source == "local":
            key_text = "正在使用本地加密 API Key"
        elif key_source == "environment":
            key_text = "正在使用 Windows 环境变量中的 API Key"
        else:
            key_text = "尚未设置 API Key"
        key_label = QLabel(key_text)
        key_label.setStyleSheet("color:#8fe6bd;" if key_source != "missing" else "color:#ffd38c;")
        layout.addWidget(key_label)

        help_label = QLabel(
            "可以直接在下方填写。保存时会由 Windows 当前用户专属加密，"
            "程序只把密文文件写到当前程序目录；换电脑或 Windows 用户后需重新输入。\n"
            "留空表示不更改。没有本地密钥时，仍兼容 OPENAI_API_KEY 环境变量。"
        )
        help_label.setWordWrap(True)
        help_label.setStyleSheet("color:#b8d9de;")
        layout.addWidget(help_label)

        if key_error:
            error_label = QLabel(key_error)
            error_label.setWordWrap(True)
            error_label.setStyleSheet("color:#ffb0a8;")
            layout.addWidget(error_label)

        api_key_label = QLabel("API Key")
        layout.addWidget(api_key_label)
        key_row = QHBoxLayout()
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setMaxLength(512)
        self.api_key.setClearButtonEnabled(True)
        self.api_key.setPlaceholderText(
            "已保存；留空表示不更改" if has_saved_key else "粘贴你的 OpenAI API Key"
        )
        self.api_key.textChanged.connect(self._api_key_edited)
        key_row.addWidget(self.api_key, 1)
        self.remove_api_key_requested = False
        self.remove_key_button = QPushButton("删除本地 Key")
        self.remove_key_button.setEnabled(has_saved_key)
        self.remove_key_button.clicked.connect(self._request_api_key_removal)
        key_row.addWidget(self.remove_key_button)
        layout.addLayout(key_row)

        model_label = QLabel("模型")
        layout.addWidget(model_label)
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.addItems(["gpt-5.6-luna", "gpt-5.6-terra", "gpt-5.6", "chat-latest"])
        current_model = str(os.environ.get("OPENAI_MODEL") or settings.get("model"))
        self.model.setCurrentText(current_model)
        layout.addWidget(self.model)

        skin_label = QLabel("皮肤")
        layout.addWidget(skin_label)
        self.skin = QComboBox()
        for skin_key, (label, _, _, _, _) in SKIN_SPECS.items():
            self.skin.addItem(label, skin_key)
        configured_skin = str(settings.get("skin") or "original")
        skin_index = self.skin.findData(
            configured_skin if configured_skin in SKIN_SPECS else "original"
        )
        self.skin.setCurrentIndex(max(0, skin_index))
        layout.addWidget(self.skin)

        size_header = QHBoxLayout()
        size_header.addWidget(QLabel("桌宠大小"))
        size_header.addStretch(1)
        self.pet_size_value = QLabel()
        self.pet_size_value.setStyleSheet("color:#71e3ed;font-weight:700;")
        size_header.addWidget(self.pet_size_value)
        layout.addLayout(size_header)
        self.pet_size = QSlider(Qt.Orientation.Horizontal)
        self.pet_size.setRange(PET_SIZE_MIN, PET_SIZE_MAX)
        self.pet_size.setSingleStep(5)
        self.pet_size.setPageStep(10)
        self.pet_size.setTickInterval(10)
        self.pet_size.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.pet_size.setValue(normalize_pet_size(settings.get("pet_size_percent")))
        self.pet_size.valueChanged.connect(self._update_size_label)
        self._update_size_label(self.pet_size.value())
        layout.addWidget(self.pet_size)

        self.always_top = QCheckBox("始终置顶")
        self.always_top.setChecked(bool(settings.get("always_on_top")))
        layout.addWidget(self.always_top)

        self.reduced_motion = QCheckBox("减少动态效果")
        self.reduced_motion.setChecked(bool(settings.get("reduced_motion")))
        layout.addWidget(self.reduced_motion)

        self.save_history = QCheckBox("把最近对话保存在本地")
        self.save_history.setChecked(bool(settings.get("save_history")))
        layout.addWidget(self.save_history)

        note = QLabel("设置、对话、日志和缓存均保存在当前程序目录。")
        note.setWordWrap(True)
        note.setStyleSheet("color:#7faab2;font-size:12px;")
        layout.addWidget(note)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        save = QPushButton("保存")
        save.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def _api_key_edited(self, text: str) -> None:
        if text:
            self.remove_api_key_requested = False
            self.remove_key_button.setText("删除本地 Key")

    def _request_api_key_removal(self) -> None:
        if self.remove_api_key_requested:
            self.remove_api_key_requested = False
            self.api_key.setPlaceholderText("已保存；留空表示不更改")
            self.remove_key_button.setText("删除本地 Key")
            return
        self.remove_api_key_requested = True
        self.api_key.clear()
        self.api_key.setPlaceholderText("保存后删除本地加密 Key")
        self.remove_key_button.setText("已标记删除")

    def _update_size_label(self, value: int) -> None:
        self.pet_size_value.setText(f"{value}%")


class PetWindow(QWidget):
    BASE_WIDTH = 340
    BASE_HEIGHT = 370
    BASE_SPRITE = 318.0

    toggle_chat_requested = Signal()
    context_menu_requested = Signal(QPoint)
    position_committed = Signal(int, int)

    def __init__(
        self,
        sprite: QPixmap,
        always_on_top: bool,
        reduced_motion: bool,
        directional: bool = True,
        core_anchor: tuple[float, float] = (0.475, 0.462),
        thought_anchor: tuple[float, float] = (0.69, 0.08),
        size_percent: int = PET_SIZE_DEFAULT,
    ):
        super().__init__()
        self.sprites: dict[str, QPixmap] = {}
        self.sprite_images: dict[str, Any] = {}
        self.render_cache_key: tuple[int, int] | None = None
        self.size_percent = normalize_pet_size(size_percent)
        self.size_factor = self.size_percent / 100.0
        self.directional = True
        self.core_anchor = core_anchor
        self.thought_anchor = thought_anchor
        self.facing = "right"
        self.current_render_facing = "right"
        self.current_sprite_image = sprite.toImage()
        self.turn_from = "right"
        self.turn_started: float | None = None
        self.turn_duration = 0.16
        self.reduced_motion = reduced_motion
        self.phase = 0.0
        self.hovered = False
        self.thinking = False
        self.happy_until = 0.0
        self.error_until = 0.0
        self.press_global: QPoint | None = None
        self.press_window: QPoint | None = None
        self.dragged = False
        self.current_sprite_rect = QRect()
        self.set_sprite(sprite, directional, core_anchor, thought_anchor)
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setFixedSize(
            round(self.BASE_WIDTH * self.size_factor),
            round(self.BASE_HEIGHT * self.size_factor),
        )
        self.setWindowTitle(APP_NAME)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._animate)
        self.timer.start(90 if reduced_motion else 42)

    def _rebuild_sprite_cache(self, force: bool = False) -> None:
        logical_size = self.BASE_SPRITE * self.size_factor
        dpr = max(1.0, float(self.devicePixelRatioF()))
        cache_key = (round(logical_size * 100), round(dpr * 100))
        if not force and cache_key == self.render_cache_key:
            return
        physical_size = max(1, round(logical_size * dpr))
        sprites: dict[str, QPixmap] = {}
        for facing, image in self.sprite_images.items():
            scaled = image.scaled(
                physical_size,
                physical_size,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            pixmap = QPixmap.fromImage(scaled)
            pixmap.setDevicePixelRatio(dpr)
            sprites[facing] = pixmap
        self.sprites = sprites
        self.render_cache_key = cache_key

    def set_size_percent(self, value: int) -> None:
        normalized = normalize_pet_size(value)
        if normalized == self.size_percent:
            return
        self.size_percent = normalized
        self.size_factor = normalized / 100.0
        self.setFixedSize(
            round(self.BASE_WIDTH * self.size_factor),
            round(self.BASE_HEIGHT * self.size_factor),
        )
        self.current_sprite_rect = QRect()
        self.render_cache_key = None
        self._rebuild_sprite_cache(force=True)
        self.update()

    def set_sprite(
        self,
        sprite: QPixmap,
        directional: bool,
        core_anchor: tuple[float, float],
        thought_anchor: tuple[float, float],
    ) -> None:
        if sprite.isNull():
            raise ValueError("角色皮肤图片为空")
        right_image = sprite.toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        self.directional = bool(directional)
        self.core_anchor = core_anchor
        self.thought_anchor = thought_anchor
        if self.directional:
            left_image = right_image.flipped(Qt.Orientation.Horizontal)
        else:
            left_image = right_image
        self.sprite_images = {"right": right_image, "left": left_image}
        self.render_cache_key = None
        self._rebuild_sprite_cache(force=True)
        stable_facing = self.facing if self.directional else "right"
        self.facing = stable_facing
        self.current_render_facing = stable_facing
        self.turn_from = stable_facing
        self.turn_started = None
        self.current_sprite_image = self.sprite_images[stable_facing]
        self.current_sprite_rect = QRect()
        self.update()

    def set_reduced_motion(self, enabled: bool) -> None:
        self.reduced_motion = enabled
        self.timer.setInterval(90 if enabled else 42)
        if enabled and self.turn_started is not None:
            self.turn_started = None
            self.current_render_facing = self.facing
            self.current_sprite_image = self.sprite_images[self.facing]
        self.update()

    def set_facing(self, facing: str, animate: bool = True) -> None:
        if not self.directional:
            self.facing = "right"
            self.current_render_facing = "right"
            self.turn_from = "right"
            self.turn_started = None
            self.current_sprite_image = self.sprite_images["right"]
            self.update()
            return
        if facing not in self.sprites:
            return
        if facing == self.current_render_facing:
            self.facing = facing
            self.turn_from = facing
            self.turn_started = None
            self.current_sprite_image = self.sprite_images[facing]
            self.update()
            return
        if facing == self.facing:
            if not animate and self.turn_started is not None:
                self.turn_started = None
                self.current_render_facing = facing
                self.current_sprite_image = self.sprite_images[facing]
                self.update()
            return
        self.turn_from = self.current_render_facing
        self.facing = facing
        if animate and not self.reduced_motion and self.isVisible():
            self.turn_started = time.monotonic()
        else:
            self.turn_started = None
            self.current_render_facing = facing
            self.current_sprite_image = self.sprite_images[facing]
        self.update()

    def _turn_state(self, now: float) -> tuple[str, float]:
        if self.turn_started is None:
            return self.facing, 1.0
        progress = (now - self.turn_started) / self.turn_duration
        if progress >= 1.0:
            self.turn_started = None
            self.current_render_facing = self.facing
            return self.facing, 1.0
        progress = max(0.0, progress)
        facing = self.turn_from if progress < 0.5 else self.facing
        squash = 1.0 - 0.88 * math.sin(math.pi * progress)
        return facing, max(0.12, squash)

    def set_thinking(self, enabled: bool) -> None:
        self.thinking = enabled
        self.update()

    def celebrate(self) -> None:
        self.happy_until = time.monotonic() + 0.85
        self.update()

    def show_error(self) -> None:
        self.error_until = time.monotonic() + 1.5
        self.update()

    def _animate(self) -> None:
        now = time.monotonic()
        self.phase += 0.14 if self.reduced_motion else 0.22
        self.update()

    def paintEvent(self, event: QEvent) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        self._rebuild_sprite_cache()
        now = time.monotonic()
        render_facing, turn_scale = self._turn_state(now)
        self.current_render_facing = render_facing
        self.current_sprite_image = self.sprite_images[render_facing]
        sprite = self.sprites[render_facing]
        ui_scale = self.size_factor
        bob = (
            0.0
            if self.reduced_motion
            else math.sin(self.phase) * (2.6 if not self.hovered else 4.0) * ui_scale
        )
        if now < self.happy_until and not self.reduced_motion:
            bob -= abs(math.sin(self.phase * 2.4)) * 9.0 * ui_scale
        sprite_size = float(sprite.deviceIndependentSize().width())
        x = (self.width() - sprite_size) / 2.0
        y = 24.0 * ui_scale + bob
        target = QRectF(x, y, sprite_size, sprite_size)
        draw_width = max(1.0, sprite_size * turn_scale)
        self.current_sprite_rect = QRectF(
            (self.width() - draw_width) / 2.0,
            y,
            draw_width,
            sprite_size,
        ).toAlignedRect()

        center_x = self.width() / 2.0
        painter.save()
        painter.translate(center_x, 0.0)
        painter.scale(turn_scale, 1.0)
        painter.translate(-center_x, 0.0)
        painter.drawPixmap(target.topLeft(), sprite)

        # The restored character's transparent energy chamber is at this point.
        core_u = self.core_anchor[0]
        if self.directional and render_facing == "left":
            core_u = 1.0 - core_u
        core_x = target.x() + target.width() * core_u
        core_y = target.y() + target.height() * self.core_anchor[1]
        pulse = (math.sin(self.phase * 1.4) + 1.0) / 2.0
        radius = (12 + pulse * (7 if self.thinking else 3)) * ui_scale
        if now < self.error_until:
            glow_color = QColor(255, 176, 65, 150)
        else:
            glow_color = QColor(68, 242, 255, 170 if self.thinking else 95)
        gradient = QRadialGradient(core_x, core_y, radius)
        gradient.setColorAt(0.0, glow_color)
        gradient.setColorAt(0.45, QColor(glow_color.red(), glow_color.green(), glow_color.blue(), 45))
        gradient.setColorAt(1.0, QColor(glow_color.red(), glow_color.green(), glow_color.blue(), 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawEllipse(QPointF(core_x, core_y), radius, radius)

        if self.thinking:
            for index in range(3):
                angle = self.phase + index * (2 * math.pi / 3)
                dot_u = self.thought_anchor[0]
                if self.directional and render_facing == "left":
                    dot_u = 1.0 - dot_u
                orbit_x = math.cos(angle) * 24 * ui_scale
                if self.directional and render_facing == "left":
                    orbit_x = -orbit_x
                dot_x = target.x() + target.width() * dot_u + orbit_x
                dot_y = (
                    target.y()
                    + target.height() * self.thought_anchor[1]
                    + math.sin(angle) * 11 * ui_scale
                )
                alpha = 135 + int(100 * ((math.sin(angle) + 1) / 2))
                painter.setBrush(QColor(91, 235, 245, alpha))
                painter.setPen(Qt.PenStyle.NoPen)
                dot_radius = max(2.0, 4.0 * ui_scale)
                painter.drawEllipse(QPointF(dot_x, dot_y), dot_radius, dot_radius)

        painter.restore()

        if self.hovered and not self.dragged and ui_scale >= 0.72:
            hint = QRectF(
                91 * ui_scale,
                self.height() - 34 * ui_scale,
                158 * ui_scale,
                27 * ui_scale,
            )
            painter.setBrush(QColor(9, 37, 44, 220))
            painter.setPen(QPen(QColor(70, 194, 207, 180), max(1.0, ui_scale)))
            painter.drawRoundedRect(hint, 13 * ui_scale, 13 * ui_scale)
            painter.setPen(QColor(218, 252, 255))
            hint_font = QFont("Microsoft YaHei UI")
            hint_font.setPointSizeF(max(7.0, 9.0 * ui_scale))
            painter.setFont(hint_font)
            painter.drawText(hint, Qt.AlignmentFlag.AlignCenter, "点击聊天 · 右键菜单")

    def enterEvent(self, event: QEvent) -> None:  # noqa: N802
        self.hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self.hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.press_global = event.globalPosition().toPoint()
            self.press_window = self.pos()
            self.dragged = False
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton:
            self.context_menu_requested.emit(event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.press_global is not None and event.buttons() & Qt.MouseButton.LeftButton:
            delta = event.globalPosition().toPoint() - self.press_global
            if delta.manhattanLength() >= max(4, round(6 * self.size_factor)):
                self.dragged = True
            if self.dragged and self.press_window is not None:
                self.move(self._clamped_position(self.press_window + delta))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.press_global is not None:
            was_dragged = self.dragged
            self.press_global = None
            self.press_window = None
            self.dragged = False
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            if was_dragged:
                position = self._clamped_position(self.pos())
                self.move(position)
                self.position_committed.emit(position.x(), position.y())
            else:
                self.toggle_chat_requested.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _clamped_position(self, requested: QPoint) -> QPoint:
        probe = QRect(requested, self.size())
        screen = QGuiApplication.screenAt(probe.center()) or QGuiApplication.primaryScreen()
        available = screen.availableGeometry()
        grip = max(32, round(54 * self.size_factor))
        min_x = available.left() - self.width() + grip
        max_x = available.right() - grip + 1
        min_y = available.top() - self.height() + grip
        max_y = available.bottom() - grip + 1
        return QPoint(
            max(min_x, min(requested.x(), max_x)),
            max(min_y, min(requested.y(), max_y)),
        )

    def clamp_to_screen(self) -> None:
        self.move(self._clamped_position(self.pos()))

    if sys.platform == "win32":
        def nativeEvent(self, event_type: QByteArray, message: int) -> tuple[bool, int]:  # noqa: N802
            # Let clicks fall through the genuinely transparent part of the window.
            try:
                import ctypes
                from ctypes import wintypes

                msg = wintypes.MSG.from_address(int(message))
                if msg.message == 0x0084:  # WM_NCHITTEST
                    x = ctypes.c_short(msg.lParam & 0xFFFF).value
                    y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
                    local = self.mapFromGlobal(QPoint(x, y))
                    rect = self.current_sprite_rect
                    if not rect.contains(local):
                        return True, -1  # HTTRANSPARENT
                    image = self.current_sprite_image
                    source_x = int((local.x() - rect.x()) * image.width() / rect.width())
                    source_y = int((local.y() - rect.y()) * image.height() / rect.height())
                    if 0 <= source_x < image.width() and 0 <= source_y < image.height():
                        if QColor.fromRgba(image.pixel(source_x, source_y)).alpha() < 24:
                            return True, -1
            except Exception:
                pass
            return super().nativeEvent(event_type, message)


class TowerPetController(QObject):
    def __init__(self, app: QApplication, settings: SettingsStore, self_test: bool = False):
        super().__init__()
        self.app = app
        self.settings = settings
        self.self_test = self_test
        self.api_keys = ApiKeyStore(API_KEY_PATH)
        self.needs_settings_persist = not settings.was_loaded("safety_identifier")
        self.needs_size_migration = not settings.was_loaded("pet_size_percent")
        self.pet_size_percent = normalize_pet_size(settings.get("pet_size_percent"))
        if settings.get("pet_size_percent") != self.pet_size_percent:
            settings.values["pet_size_percent"] = self.pet_size_percent
            self.needs_settings_persist = True
        configured_facing = str(settings.get("facing_mode") or "auto")
        self.facing_mode = configured_facing if configured_facing in {"auto", "left", "right"} else "auto"
        if configured_facing != self.facing_mode:
            settings.values["facing_mode"] = self.facing_mode
            self.needs_settings_persist = True
        configured_skin = str(settings.get("skin") or "original")
        if configured_skin in SKIN_SPECS:
            self.skin = configured_skin
        else:
            self.skin = "original"
            settings.values["skin"] = self.skin
            self.needs_settings_persist = True
        self.history_store = HistoryStore(HISTORY_PATH)
        self.messages = (
            self.history_store.load()
            if settings.get("save_history") and not self_test
            else []
        )
        self.client = ResponsesClient(self)

        _, skin_path, directional, core_anchor, thought_anchor = SKIN_SPECS[self.skin]
        sprite = QPixmap(str(skin_path))
        if sprite.isNull() and self.skin != "original":
            LOGGER.warning("Configured skin is unavailable, falling back to original: %s", self.skin)
            self.skin = "original"
            self.settings.values["skin"] = self.skin
            self.needs_settings_persist = True
            _, skin_path, directional, core_anchor, thought_anchor = SKIN_SPECS[self.skin]
            sprite = QPixmap(str(skin_path))
        if sprite.isNull():
            raise RuntimeError(f"角色素材无法读取：{skin_path}")
        self.icon = QIcon(str(ICON_PATH)) if ICON_PATH.exists() else QIcon(sprite)
        self.pet = PetWindow(
            sprite,
            bool(settings.get("always_on_top")),
            bool(settings.get("reduced_motion")),
            directional,
            core_anchor,
            thought_anchor,
            self.pet_size_percent,
        )
        self.pet.setWindowIcon(self.icon)
        self.chat = ChatPanel()
        self.chat.setWindowIcon(self.icon)
        self.chat.reset_messages(self.messages)
        self._build_actions()
        self._build_tray()
        self._connect_signals()
        self._place_pet()
        if self_test:
            self.chat.set_key_status(False, self.current_model(), "missing")
        else:
            self._refresh_key_status()

    def _build_actions(self) -> None:
        self.open_chat_action = QAction("打开 / 收起聊天", self)
        self.open_chat_action.triggered.connect(self.toggle_chat)
        self.top_action = QAction("始终置顶", self)
        self.top_action.setCheckable(True)
        self.top_action.setChecked(bool(self.settings.get("always_on_top")))
        self.top_action.toggled.connect(self.set_always_on_top)
        self.motion_action = QAction("减少动态效果", self)
        self.motion_action.setCheckable(True)
        self.motion_action.setChecked(bool(self.settings.get("reduced_motion")))
        self.motion_action.toggled.connect(self.set_reduced_motion)
        self.skin_group = QActionGroup(self)
        self.skin_group.setExclusive(True)
        self.skin_actions: dict[str, QAction] = {}
        for skin_key, (label, _, _, _, _) in SKIN_SPECS.items():
            action = QAction(label, self)
            action.setCheckable(True)
            action.setData(skin_key)
            self.skin_group.addAction(action)
            self.skin_actions[skin_key] = action
        self.skin_actions[self.skin].setChecked(True)
        self.skin_group.triggered.connect(self._skin_action_triggered)
        self.facing_group = QActionGroup(self)
        self.facing_group.setExclusive(True)
        self.facing_actions: dict[str, QAction] = {}
        for mode, label in (
            ("auto", "自动朝向"),
            ("left", "固定朝左"),
            ("right", "固定朝右"),
        ):
            action = QAction(label, self)
            action.setCheckable(True)
            action.setData(mode)
            self.facing_group.addAction(action)
            self.facing_actions[mode] = action
        self.facing_actions[self.facing_mode].setChecked(True)
        self.facing_group.triggered.connect(self._facing_action_triggered)
        self._sync_facing_actions()
        self.reset_action = QAction("恢复默认位置", self)
        self.reset_action.triggered.connect(self.reset_position)
        self.settings_action = QAction("设置…", self)
        self.settings_action.triggered.connect(self.open_settings)
        self.clear_action = QAction("清空对话", self)
        self.clear_action.triggered.connect(self.clear_history)
        self.hide_action = QAction("隐藏桌宠", self)
        self.hide_action.triggered.connect(self.hide_pet)
        self.quit_action = QAction("退出故障机器人", self)
        self.quit_action.triggered.connect(self.app.quit)

    def _menu(self) -> QMenu:
        menu = QMenu()
        menu.setStyleSheet(
            "QMenu { background:#10282f;color:#e9fbfc;border:1px solid #2c7180;padding:6px;}"
            "QMenu::item { padding:7px 24px;border-radius:6px;}"
            "QMenu::item:selected { background:#1b8192;}"
        )
        menu.addAction(self.open_chat_action)
        menu.addSeparator()
        menu.addAction(self.top_action)
        menu.addAction(self.motion_action)
        skin_menu = menu.addMenu("皮肤")
        for skin_key in SKIN_SPECS:
            skin_menu.addAction(self.skin_actions[skin_key])
        facing_menu = menu.addMenu("朝向")
        for mode in ("auto", "left", "right"):
            facing_menu.addAction(self.facing_actions[mode])
        menu.addAction(self.reset_action)
        menu.addSeparator()
        menu.addAction(self.settings_action)
        menu.addAction(self.clear_action)
        menu.addSeparator()
        menu.addAction(self.hide_action)
        menu.addAction(self.quit_action)
        return menu

    def _build_tray(self) -> None:
        self.tray: QSystemTrayIcon | None = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            LOGGER.warning("System tray is not available")
            self.hide_action.setEnabled(False)
            self.hide_action.setToolTip("当前系统托盘不可用，不能隐藏桌宠。")
            return
        self.tray = QSystemTrayIcon(self.icon, self)
        self.tray.setToolTip("故障机器人 · 点击打开聊天")
        self.tray_menu = self._menu()
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

    def _connect_signals(self) -> None:
        self.pet.toggle_chat_requested.connect(self.toggle_chat)
        self.pet.context_menu_requested.connect(self.show_context_menu)
        self.pet.position_committed.connect(self.save_position)
        self.chat.send_requested.connect(self.send_message)
        self.chat.cancel_requested.connect(self.client.cancel)
        self.chat.clear_requested.connect(self.clear_history)
        self.chat.settings_requested.connect(self.open_settings)
        self.chat.close_requested.connect(self.toggle_chat)
        self.chat.position_committed.connect(self._refresh_facing)
        self.client.succeeded.connect(self._on_reply)
        self.client.failed.connect(self._on_error)
        self.client.busy_changed.connect(self._on_busy_changed)
        self.app.aboutToQuit.connect(self.shutdown)

    def _place_pet(self) -> None:
        x = self.settings.get("x")
        y = self.settings.get("y")
        if type(x) is int and type(y) is int:
            if self.needs_size_migration:
                old_bottom_center = QPoint(
                    x + PetWindow.BASE_WIDTH // 2,
                    y + PetWindow.BASE_HEIGHT - 1,
                )
                migrated = QPoint(
                    old_bottom_center.x() - self.pet.width() // 2,
                    old_bottom_center.y() - self.pet.height() + 1,
                )
                self.pet.move(self.pet._clamped_position(migrated))
            else:
                self.pet.move(x, y)
                self.pet.clamp_to_screen()
        else:
            screen = QGuiApplication.primaryScreen().availableGeometry()
            self.pet.move(
                screen.right() - self.pet.width() - 18,
                screen.bottom() - self.pet.height() - 16,
            )
        if (self.needs_size_migration or self.needs_settings_persist) and not self.self_test:
            self.settings.values["pet_size_percent"] = self.pet_size_percent
            self.settings.values["x"] = self.pet.x()
            self.settings.values["y"] = self.pet.y()
            self.settings.save()
        self.needs_size_migration = False
        self.needs_settings_persist = False
        self._refresh_facing(animate=False)
        self.pet.show()

    def _refresh_facing(self, animate: bool = True) -> None:
        if not self.pet.directional:
            return
        if self.facing_mode in {"left", "right"}:
            self.pet.set_facing(self.facing_mode, animate)
            return

        pet_center = self.pet.frameGeometry().center()
        if self.chat.isVisible():
            chat_center_x = self.chat.frameGeometry().center().x()
            target = "right" if chat_center_x > pet_center.x() else "left"
            self.pet.set_facing(target, animate)
            return

        screen = QGuiApplication.screenAt(pet_center) or QGuiApplication.primaryScreen()
        delta = screen.availableGeometry().center().x() - pet_center.x()
        if abs(delta) <= 120:
            return
        self.pet.set_facing("right" if delta > 0 else "left", animate)

    def _facing_action_triggered(self, action: QAction) -> None:
        self.set_facing_mode(str(action.data()))

    def _skin_action_triggered(self, action: QAction) -> None:
        self.set_skin(str(action.data()))

    def _sync_facing_actions(self) -> None:
        for action in self.facing_actions.values():
            action.setEnabled(self.pet.directional)

    def set_skin(
        self,
        skin: str,
        persist: bool = True,
        celebrate: bool = True,
        notify: bool = True,
    ) -> bool:
        normalized = skin if skin in SKIN_SPECS else "original"
        if normalized == self.skin:
            self.skin_actions[normalized].setChecked(True)
            self._sync_facing_actions()
            return True

        _, skin_path, directional, core_anchor, thought_anchor = SKIN_SPECS[normalized]
        sprite = QPixmap(str(skin_path))
        if sprite.isNull():
            self.skin_actions[self.skin].setChecked(True)
            message = f"皮肤素材无法读取：\n{skin_path}"
            LOGGER.error("Skin asset could not be loaded: %s", skin_path)
            if notify:
                QMessageBox.warning(self.pet, APP_NAME, message)
            return False

        self.skin = normalized
        self.pet.set_sprite(sprite, directional, core_anchor, thought_anchor)
        self.skin_actions[normalized].setChecked(True)
        self._sync_facing_actions()
        if persist:
            self.settings.set("skin", normalized)
        self._refresh_facing(animate=False)
        if celebrate:
            self.pet.celebrate()
        return True

    def set_facing_mode(self, mode: str) -> None:
        normalized = mode if mode in {"auto", "left", "right"} else "auto"
        self.facing_mode = normalized
        self.facing_actions[normalized].setChecked(True)
        self.settings.set("facing_mode", normalized)
        self._refresh_facing()

    def _refresh_key_status(self) -> None:
        if self.self_test:
            self.chat.set_key_status(False, self.current_model(), "missing")
            return
        api_key, source = self.api_keys.resolve()
        self.chat.set_key_status(bool(api_key), self.current_model(), source)

    def current_api_key(self) -> tuple[str, str]:
        if self.self_test:
            return "", "missing"
        return self.api_keys.resolve()

    def current_model(self) -> str:
        return str(os.environ.get("OPENAI_MODEL") or self.settings.get("model") or "gpt-5.6-luna")

    def toggle_chat(self) -> None:
        if self.chat.isVisible():
            self.chat.hide()
            self._refresh_facing()
        else:
            self.pet.show()
            self.pet.raise_()
            self.chat.position_next_to(self.pet.frameGeometry())
            self.chat.show()
            self._refresh_facing()
            self.chat.raise_()
            self.chat.activateWindow()
            self.chat.input.setFocus()
            self._refresh_key_status()

    def show_context_menu(self, point: QPoint) -> None:
        menu = self._menu()
        menu.exec(point)
        menu.deleteLater()

    def _tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in {QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick}:
            self.toggle_chat()

    def send_message(self, text: str) -> None:
        if self.client.busy:
            return
        api_key, _ = self.current_api_key()
        if not api_key:
            self.chat.append_message(
                "system",
                "还没有设置 API Key。请打开“设置”，直接填入你的 OpenAI API Key 后保存。",
            )
            self.chat.input.setPlainText(text)
            self.chat.input.setFocus()
            self.pet.show_error()
            return
        message = {"role": "user", "content": text}
        self.messages.append(message)
        self.chat.append_message("user", text)
        self._persist_history()
        self.client.send(
            api_key,
            self.current_model(),
            self.messages,
            str(self.settings.get("safety_identifier")),
        )

    def _on_reply(self, text: str) -> None:
        self.messages.append({"role": "assistant", "content": text})
        self.chat.append_message("assistant", text)
        self._persist_history()
        self.pet.celebrate()

    def _on_error(self, message: str) -> None:
        if message != "已取消这次请求。":
            self.chat.append_message("system", message)
            self.pet.show_error()

    def _on_busy_changed(self, busy: bool) -> None:
        self.chat.set_busy(busy)
        self.pet.set_thinking(busy)
        if not busy:
            self._refresh_key_status()

    def _persist_history(self) -> None:
        if self.settings.get("save_history"):
            self.history_store.save(self.messages)

    def clear_history(self) -> None:
        if self.client.busy:
            return
        self.messages.clear()
        self.history_store.clear()
        self.chat.reset_messages([])

    def open_settings(self) -> None:
        _, key_source = self.current_api_key()
        dialog = SettingsDialog(
            self.settings,
            key_source,
            self.api_keys.has_saved(),
            self.api_keys.last_error,
            self.chat if self.chat.isVisible() else self.pet,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new_api_key = dialog.api_key.text().strip()
        try:
            if new_api_key:
                self.api_keys.save(new_api_key)
            elif dialog.remove_api_key_requested:
                if self.client.busy:
                    self.client.cancel("user")
                self.api_keys.delete()
        except Exception as exc:
            LOGGER.error("API credential update failed: %s", type(exc).__name__)
            QMessageBox.warning(
                dialog.parentWidget(),
                APP_NAME,
                f"API Key 无法安全保存：\n{exc}",
            )
            return
        finally:
            dialog.api_key.clear()
            new_api_key = ""
        model = dialog.model.currentText().strip() or "gpt-5.6-luna"
        selected_skin = str(dialog.skin.currentData() or "original")
        if selected_skin != self.skin and not self.set_skin(selected_skin, persist=False):
            selected_skin = self.skin
        selected_size = normalize_pet_size(dialog.pet_size.value())
        self.set_pet_size(selected_size, persist=False)
        old_save_history = bool(self.settings.get("save_history"))
        self.settings.values.update(
            {
                "model": model,
                "skin": selected_skin,
                "pet_size_percent": selected_size,
                "x": self.pet.x(),
                "y": self.pet.y(),
                "always_on_top": dialog.always_top.isChecked(),
                "reduced_motion": dialog.reduced_motion.isChecked(),
                "save_history": dialog.save_history.isChecked(),
            }
        )
        self.settings.save()
        self.top_action.setChecked(dialog.always_top.isChecked())
        self.motion_action.setChecked(dialog.reduced_motion.isChecked())
        if old_save_history and not dialog.save_history.isChecked():
            self.history_store.clear()
        elif dialog.save_history.isChecked():
            self.history_store.save(self.messages)
        self._refresh_key_status()

    def set_always_on_top(self, enabled: bool) -> None:
        position = self.pet.pos()
        visible = self.pet.isVisible()
        chat_visible = self.chat.isVisible()
        self.pet.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, enabled)
        if visible:
            self.pet.show()
            self.pet.move(position)
        self.chat.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, enabled)
        if chat_visible:
            self.chat.show()
        self._refresh_facing(animate=False)
        self.settings.set("always_on_top", enabled)

    def set_reduced_motion(self, enabled: bool) -> None:
        self.pet.set_reduced_motion(enabled)
        self.settings.set("reduced_motion", enabled)

    def set_pet_size(self, percent: int, persist: bool = True) -> None:
        normalized = normalize_pet_size(percent)
        if normalized == self.pet_size_percent:
            return
        old_geometry = self.pet.frameGeometry()
        bottom_center = QPoint(old_geometry.center().x(), old_geometry.bottom())
        self.pet_size_percent = normalized
        self.pet.set_size_percent(normalized)
        requested = QPoint(
            bottom_center.x() - self.pet.width() // 2,
            bottom_center.y() - self.pet.height() + 1,
        )
        position = self.pet._clamped_position(requested)
        self.pet.move(position)
        if self.chat.isVisible():
            self.chat.position_next_to(self.pet.frameGeometry())
        self._refresh_facing(animate=False)
        if persist:
            self.settings.values["pet_size_percent"] = normalized
            self.settings.values["x"] = position.x()
            self.settings.values["y"] = position.y()
            self.settings.save()

    def save_position(self, x: int, y: int) -> None:
        self.settings.values["x"] = x
        self.settings.values["y"] = y
        self.settings.save()
        if self.chat.isVisible():
            self.chat.position_next_to(self.pet.frameGeometry())
        self._refresh_facing()

    def reset_position(self) -> None:
        screen = QGuiApplication.primaryScreen().availableGeometry()
        position = QPoint(
            screen.right() - self.pet.width() - 18,
            screen.bottom() - self.pet.height() - 16,
        )
        self.pet.move(position)
        self.save_position(position.x(), position.y())

    def hide_pet(self) -> None:
        self.chat.hide()
        self.pet.hide()
        if self.tray:
            self.tray.showMessage(
                "故障机器人仍在运行",
                "点击系统托盘中的故障机器人图标可以再次打开。",
                QSystemTrayIcon.MessageIcon.Information,
                2500,
            )

    def shutdown(self) -> None:
        if self.client.busy:
            self.client.cancel("user")
        if not self.self_test:
            self.save_position(self.pet.x(), self.pet.y())
        if self.tray:
            self.tray.hide()
        LOGGER.info("Tower Pet stopped")


def main() -> int:
    self_test = SELF_TEST_MODE
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("LocalTowerPet")
    app.setQuitOnLastWindowClosed(False)
    if LOGGING_ERROR and not self_test:
        QTimer.singleShot(
            0,
            lambda: QMessageBox.warning(
                None,
                APP_NAME,
                LOGGING_ERROR + "\n请检查程序目录的写入权限和剩余空间。",
            ),
        )

    lock = QLockFile(str(DATA_ROOT / "tower-pet.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(150):
        if self_test:
            LOGGER.error("Self-test could not acquire the application lock")
        else:
            QMessageBox.information(None, APP_NAME, "故障机器人已经在桌面上运行了。")
        return 2 if self_test else 0

    try:
        settings = SettingsStore(CONFIG_PATH, read_only=self_test)
        controller = TowerPetController(app, settings, self_test=self_test)
        app.controller = controller  # keep a strong reference for the full event loop
        LOGGER.info("Tower Pet %s started from %s", APP_VERSION, APP_ROOT)
        if self_test:
            controller.toggle_chat()
            controller.chat.append_message("user", "你好，故障机器人！")
            controller.chat.append_message(
                "assistant",
                "你好！透明窗口、动画、聊天气泡和本地数据目录都已经准备好了。",
            )

            def capture_and_quit() -> None:
                original_skin = controller.skin
                original_size = controller.pet_size_percent
                original_position = QPoint(controller.pet.pos())
                try:
                    controller.api_keys.roundtrip_self_test()
                    output = APP_ROOT / "work"
                    output.mkdir(parents=True, exist_ok=True)
                    for skin_key in SKIN_SPECS:
                        if not controller.set_skin(
                            skin_key,
                            persist=False,
                            celebrate=False,
                            notify=False,
                        ):
                            raise RuntimeError(f"皮肤自检失败：{skin_key}")
                        app.processEvents()
                        controller.pet.repaint()
                        app.processEvents()
                        if not controller.pet.grab().save(
                            str(output / f"self-test-pet-{skin_key}.png")
                        ):
                            raise RuntimeError(f"皮肤截图失败：{skin_key}")
                    controller.set_skin(original_skin, persist=False, celebrate=False)
                    for size_percent in (PET_SIZE_MIN, PET_SIZE_DEFAULT, 100, PET_SIZE_MAX):
                        controller.set_pet_size(size_percent, persist=False)
                        app.processEvents()
                        controller.pet.repaint()
                        app.processEvents()
                        if not controller.pet.grab().save(
                            str(output / f"self-test-pet-size-{size_percent}.png")
                        ):
                            raise RuntimeError(f"尺寸截图失败：{size_percent}")
                    controller.set_pet_size(original_size, persist=False)
                    controller.pet.move(original_position)
                    controller.chat.position_next_to(controller.pet.frameGeometry())
                    app.processEvents()
                    if not controller.pet.grab().save(str(output / "self-test-pet.png")):
                        raise RuntimeError("最终桌宠截图失败")
                    if not controller.chat.grab().save(str(output / "self-test-chat.png")):
                        raise RuntimeError("聊天窗口截图失败")
                    settings_dialog = SettingsDialog(settings, "missing", False)
                    settings_dialog.show()
                    app.processEvents()
                    if not settings_dialog.grab().save(str(output / "self-test-settings.png")):
                        raise RuntimeError("设置窗口截图失败")
                    settings_dialog.close()
                    LOGGER.info("Self-test screenshots saved to %s", output)
                    app.quit()
                except Exception:
                    LOGGER.exception("Self-test failed")
                    app.exit(2)
                finally:
                    try:
                        controller.set_skin(
                            original_skin,
                            persist=False,
                            celebrate=False,
                            notify=False,
                        )
                        controller.set_pet_size(original_size, persist=False)
                        controller.pet.move(original_position)
                    except Exception:
                        LOGGER.exception("Self-test state restoration failed")

            QTimer.singleShot(700, capture_and_quit)
        return app.exec()
    except Exception as exc:
        LOGGER.exception("Fatal startup error")
        if not self_test:
            QMessageBox.critical(None, APP_NAME, f"桌宠启动失败：\n{exc}")
        return 1
    finally:
        lock.unlock()


if __name__ == "__main__":
    raise SystemExit(main())
