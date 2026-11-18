"""Umumiy yordamchi funksiyalar: Telegram, Gemini, HTTP, vaqt va CSV.

Hech qanday tashqi kutubxona kerak emas (faqat Python standart kutubxonasi).
Maxfiy kalitlar faqat muhit o'zgaruvchilaridan (GitHub Secrets) olinadi.
"""
import csv
import json
import os
import re
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone

TASHKENT = timezone(timedelta(hours=5))  # Toshkent: UTC+5, yozgi vaqt yo'q
USER_AGENT = "kompaniya-telegram-bot/1.0 (GitHub Actions; ichki guruh uchun o'quv postlari)"

OYLAR = ["yanvar", "fevral", "mart", "aprel", "may", "iyun",
         "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"]
HAFTA_KUNLARI = ["dushanba", "seshanba", "chorshanba", "payshanba",
                 "juma", "shanba", "yakshanba"]


def env(name, default=""):
    """Bo'sh qiymat ham 'berilmagan' hisoblanadi (GitHub vars bo'sh bo'lib kelishi mumkin)."""
    value = os.environ.get(name, "")
    return value.strip() if value.strip() else default


def now_tashkent():
    return datetime.now(TASHKENT)


def sana_uzbekcha(d):
    return f"{d.day}-{OYLAR[d.month - 1]}, {d.year}-yil, {HAFTA_KUNLARI[d.weekday()]}"


def trim_caption(text, limit=1000):
    """Telegram sarlavhasi 1024 belgigacha. Imkon bo'lsa gap oxirida kesadi."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    last = max(cut.rfind(". "), cut.rfind("\n"), cut.rfind("! "), cut.rfind("? "))
    if last > limit * 0.6:
        cut = cut[: last + 1]
    return cut.rstrip()


# ---------------------------------------------------------------- HTTP

class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


def http_request(url, method="GET", headers=None, data=None, timeout=60, retries=2):
    """Oddiy so'rov. Vaqtinchalik xatolarda (5xx, tarmoq) qayta urinadi.

    Qaytaradi: (status, content_type, body_bytes).
    URL ichida token bo'lishi mumkin, shuning uchun xato matnida URL ko'rsatilmaydi.
    """
    hdrs = {"User-Agent": USER_AGENT}
    hdrs.update(headers or {})
    last_error = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, resp.headers.get("Content-Type", ""), resp.read()
        except urllib.error.HTTPError as e:
            body = e.read()[:500].decode("utf-8", "replace")
            if e.code >= 500 and attempt < retries:
                last_error = HttpError(e.code, body)
                time.sleep(3 * (attempt + 1))
                continue
            raise HttpError(e.code, body) from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last_error = HttpError(0, f"tarmoq xatosi: {type(e).__name__}")
            if attempt < retries:
                time.sleep(3 * (attempt + 1))
                continue
            raise last_error from None
    raise last_error


# ------------------------------------------------------------ Telegram

class TelegramError(Exception):
    pass


def _multipart(fields, files):
    boundary = uuid.uuid4().hex
    body = bytearray()
    for key, value in fields.items():
        body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n".encode()
        body += str(value).encode("utf-8") + b"\r\n"
    for key, (filename, content, ctype) in files.items():
        body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"; "
                 f"filename=\"{filename}\"\r\nContent-Type: {ctype}\r\n\r\n").encode()
        body += content + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    return bytes(body), f"multipart/form-data; boundary={boundary}"


def _tg(method, fields, files=None):
    token = env("TELEGRAM_BOT_TOKEN")
    if not token:
        raise TelegramError("TELEGRAM_BOT_TOKEN sozlanmagan (GitHub Secrets).")
    url = f"https://api.telegram.org/bot{token}/{method}"
    if files:
        data, ctype = _multipart(fields, files)
    else:
        data, ctype = json.dumps(fields).encode("utf-8"), "application/json"
    try:
        _, _, raw = http_request(url, "POST", {"Content-Type": ctype}, data, timeout=90, retries=1)
    except HttpError as e:
        # Telegram xato tafsilotini JSON ichida beradi
        detail = re.sub(r"bot\d+:[A-Za-z0-9_-]+", "bot***", str(e))
        raise TelegramError(f"{method}: {detail}") from None
    result = json.loads(raw)
    if not result.get("ok"):
        raise TelegramError(f"{method}: {result.get('description')}")
    return result["result"]


def _thread(thread_id):
    thread_id = str(thread_id or "").strip()
    return int(thread_id) if thread_id.lstrip("-").isdigit() else None


def send_photo(chat_id, thread_id, photo_bytes, caption, filename="rasm.png", ctype="image/png"):
    fields = {"chat_id": chat_id, "caption": caption}
    if _thread(thread_id):
        fields["message_thread_id"] = _thread(thread_id)
    return _tg("sendPhoto", fields, {"photo": (filename, photo_bytes, ctype)})


def send_message(chat_id, thread_id, text):
    fields = {"chat_id": chat_id, "text": text}
    if _thread(thread_id):
        fields["message_thread_id"] = _thread(thread_id)
    return _tg("sendMessage", fields)


# -------------------------------------------------------------- Gemini

class GeminiError(Exception):
    pass


def gemini_generate(system, prompt, response_schema=None, temperature=0.7):
    """Gemini'dan matn oladi. Model ro'yxati GEMINI_MODELS orqali o'zgartiriladi.

    Bepul kunlik limit (429) tugasa, keyingi modelga o'tadi.
    """
    key = env("GEMINI_API_KEY")
    if not key:
        raise GeminiError("GEMINI_API_KEY sozlanmagan (GitHub Secrets).")
    models = [m.strip() for m in env("GEMINI_MODELS", "gemini-3-flash-preview,gemini-2.5-flash").split(",") if m.strip()]
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature},
    }
    if response_schema:
        body["generationConfig"]["responseMimeType"] = "application/json"
        body["generationConfig"]["responseSchema"] = response_schema
    payload = json.dumps(body).encode("utf-8")
    errors = []
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            _, _, raw = http_request(
                url, "POST",
                {"Content-Type": "application/json", "x-goog-api-key": key},
                payload, timeout=120, retries=2)
        except HttpError as e:
            errors.append(f"{model}: {e}")
            continue
        data = json.loads(raw)
        parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
        text = "".join(p.get("text", "") for p in parts).strip()
        if text:
            return text
        errors.append(f"{model}: bo'sh javob")
    raise GeminiError("Gemini javob bermadi: " + " | ".join(errors))


# ----------------------------------------------------------------- CSV

def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        return list(reader), reader.fieldnames


def write_csv(path, rows, fieldnames):
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, lineterminator="\r\n")
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, path)
