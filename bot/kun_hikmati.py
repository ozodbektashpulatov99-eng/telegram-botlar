"""Kun hikmati: bugungi sana va shu sanada ro'y bergan tarixiy voqea yoki bayram.

Avval data/kun_tarixi.json ro'yxatidan bugungi sana yozuvi olinadi ("sana - nom" va izoh),
AI ishlatilmaydi. Ro'yxatda bugun uchun yozuv bo'lmasa, quyidagi zaxira usul ishlaydi:
Vikipediyaning "On this day" ma'lumotidan nomzodlar olinadi (haqiqiy manba,
shuning uchun AI voqeani o'zi uydirmaydi). Gemini bittasini tanlab, o'zbekcha post yozadi.
Tanlangan voqeaning rasmi bor bo'lsa, rasm bilan, bo'lmasa oddiy matn bilan yuboriladi.
"""
import json
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(__file__))
from common import (GeminiError, HttpError, TelegramError, env, gemini_generate,  # noqa: E402
                    http_request, now_tashkent, sana_uzbekcha, send_message,
                    send_photo, trim_caption)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIST_JSON = os.path.join(ROOT, "data", "kun_tarixi.json")

DEFAULT_CHAT_ID = "-1002475433505"
DEFAULT_THREAD_ID = "93"           # "Kun hikmati" mavzusi
DEFAULT_SINOV_CHAT_ID = "-1004476943709"  # bot sinov guruhi


def royxat_yuklash():
    try:
        with open(LIST_JSON, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def royxat_post_matni(day, yozuv):
    return (f"📅 {sana_uzbekcha(day)}\n\n"
            f"{day:%d.%m} - {yozuv['nom'].strip()}\n\n"
            f"{yozuv['izoh'].strip()}")


def wiki_rasm(sarlavha):
    """Rasm havolasi: ro'yxatda tayyor havola bo'lsa o'zi, aks holda ingliz
    Vikipediyasidagi shu nomli maqolaning asosiy rasmi (bo'lmasa bo'sh qator)."""
    if not sarlavha or sarlavha.startswith("https://"):
        return sarlavha or ""
    url = ("https://en.wikipedia.org/api/rest_v1/page/summary/"
           + urllib.parse.quote(sarlavha.replace(" ", "_"), safe=""))
    for urinish in range(3):
        try:
            _, _, raw = http_request(url, timeout=30, retries=1)
            return pick_image(json.loads(raw))
        except HttpError as e:
            if e.status == 429 and urinish < 2:
                time.sleep(10)
                continue
            print(f"Rasm topilmadi ({sarlavha}): {e}")
            return ""
        except ValueError as e:
            print(f"Rasm topilmadi ({sarlavha}): {e}")
            return ""
    return ""


def yubor(chat_id, thread_id, post, img):
    """Rasm bo'lsa rasm bilan, bo'lmasa yoki xato bo'lsa oddiy matn bilan yuboradi."""
    if img:
        try:
            _, ctype, body = http_request(img, timeout=45, retries=1)
            if ctype.startswith("image/") and body and len(body) < 9_000_000:
                send_photo(chat_id, thread_id, body, trim_caption(post), filename="hikmat.jpg", ctype=ctype)
                return
            print("Rasm mos kelmadi, matn rasmsiz yuboriladi.")
        except (HttpError, TelegramError) as e:
            print(f"Rasm bilan yuborib bo'lmadi ({e}), matn rasmsiz yuboriladi.")
    send_message(chat_id, thread_id, post)


SYSTEM_PROMPT = """Sen kompaniya xodimlari uchun Telegram guruhiga "Kun hikmati" postini yozasan. Faqat o'zbek tilida (lotin yozuvi) yoz.

Vazifa: berilgan raqamlangan nomzodlardan BITTA voqeani yoki bayramni tanla va qisqa post yoz. Tanlangan nomzodning rasmi postga biriktiriladi.

Tanlash qoidalari: qiziqarli, ilhomlantiruvchi yoki o'rgatuvchi bo'lsin (fan, kashfiyot, madaniyat, sport, bayram, xalqaro kun). Urush, qotillik, fojea va siyosiy mojarolarni tanlama.

FAKTLAR: faqat nomzod matniga tayan. Unda yo'q yil, son, ism yoki tafsilotni qo'shma va uydirma. Yilni nomzoddagidek yoz.

Post (post maydoni) tuzilishi:
1-qator: 📅 va berilgan o'zbekcha sana (aynan shu ko'rinishda).
2-qator bo'sh.
"Tarixda bugun:" voqea yoki bayram haqida 2-3 gap (yil bilan).
"💡 Kun hikmati:" shu voqeadan kelib chiqadigan bir gaplik foydali fikr.

Format: oddiy matn, Markdown yoki HTML ishlatma, ozgina emoji bo'lsin. Post 800 belgidan oshmasin.

JSON maydonlari: tanlov (tanlangan nomzodning raqami, son), post (tayyor matn)."""

SCHEMA = {
    "type": "OBJECT",
    "properties": {"tanlov": {"type": "INTEGER"}, "post": {"type": "STRING"}},
    "required": ["tanlov", "post"],
}


def pick_image(page):
    """Sahifadan Telegramga mos rasm havolasini tanlaydi (bo'lmasa bo'sh qator)."""
    def path(img):  # havoladagi ?utm_... qismisiz yo'l
        return (img or {}).get("source", "").split("?")[0]

    original, thumb = page.get("originalimage"), page.get("thumbnail")
    if original and re.search(r"\.(jpe?g|png|webp)$", path(original), re.I):
        if original.get("width", 99999) < 600 and "/thumb/" in original["source"]:
            return re.sub(r"/\d+px-", "/960px-", original["source"], count=1)
        if original.get("width", 99999) <= 1600:
            return original["source"]
        if thumb:
            return re.sub(r"/\d+px-", "/960px-", thumb["source"], count=1)
    if thumb and re.search(r"\.(svg|jpe?g|png|webp)", path(thumb), re.I):
        return re.sub(r"/\d+px-", "/960px-", thumb["source"], count=1)
    return ""


def build_candidates(data, need_image):
    out = []

    def add(items, kind, limit):
        count = 0
        for e in items or []:
            if count >= limit:
                break
            pages = e.get("pages") or []
            page = next((p for p in pages if not need_image or pick_image(p)), None)
            img = pick_image(page) if page else ""
            if need_image and not img:
                continue
            out.append({"n": len(out) + 1, "kind": kind, "year": e.get("year") or "",
                        "text": e.get("text", ""), "img": img})
            count += 1

    add(data.get("holidays"), "bayram", 6)
    add(data.get("selected"), "mashhur voqea", 10)
    add(data.get("events"), "voqea", 20)
    return out


def fetch_candidates(today):
    url = f"https://api.wikimedia.org/feed/v1/wikipedia/en/onthisday/all/{today:%m}/{today:%d}"
    _, _, raw = http_request(url, timeout=45, retries=2)
    data = json.loads(raw)
    candidates = build_candidates(data, True) or build_candidates(data, False)
    if not candidates:
        raise SystemExit("Vikipediyadan bugungi voqealar topilmadi.")
    return candidates


def main():
    dry_run = env("DRY_RUN", "0") == "1"
    chat_id = env("HIKMAT_CHAT_ID", DEFAULT_CHAT_ID)
    thread_id = env("HIKMAT_THREAD_ID", DEFAULT_THREAD_ID)
    if env("SINOV_GURUH", "0") == "1":
        chat_id, thread_id = env("SINOV_CHAT_ID", DEFAULT_SINOV_CHAT_ID), ""

    today = now_tashkent()
    if env("SANA"):  # sinov uchun boshqa sana, masalan SANA=2026-12-25
        from datetime import date
        d = date.fromisoformat(env("SANA"))
        today = today.replace(year=d.year, month=d.month, day=d.day)

    royxat = royxat_yuklash()
    if env("HAMMASI", "0") == "1":  # sinov: ro'yxatdagi barcha kunlar va rasmlarini ko'rsatish
        for key, yozuv in sorted(royxat.items(), key=lambda kv: (kv[0] < "07", kv[0])):
            img = wiki_rasm(yozuv.get("rasm", ""))
            print(f"{key} | {img or 'RASM YOQ'}")
            if not yozuv.get("rasm", "").startswith("https://"):
                time.sleep(2)  # Vikipediya so'rovlar chegarasi
        return

    yozuv = royxat.get(f"{today:%m-%d}")
    if yozuv:
        post = royxat_post_matni(today, yozuv)
        img = wiki_rasm(yozuv.get("rasm", ""))
        print(f"Ro'yxatdan olindi ({today:%d.%m}).\nRasm: {img or 'yoq'}\n---\n{post}\n---")
        if dry_run:
            print("SINOV REJIMI: Telegramga yuborilmadi.")
            return
        yubor(chat_id, thread_id, post, img)
        print("Yuborildi.")
        return

    print("Ro'yxatda bugun uchun yozuv yo'q, Vikipediya va Gemini orqali tayyorlanadi.")
    candidates = fetch_candidates(today)
    listing = "\n".join(
        f"{c['n']}. [{c['kind']}] " + (f"{c['year']}: " if c['year'] else "") + c["text"]
        for c in candidates)
    prompt = (f"Bugungi sana: {today:%Y-%m-%d}\nO'zbekcha sana (postda aynan shunday yoz): "
              f"{sana_uzbekcha(today)}\n\nNomzodlar (raqamlangan):\n{listing}")

    result = json.loads(gemini_generate(SYSTEM_PROMPT, prompt, response_schema=SCHEMA))
    post = trim_caption(result["post"])
    choice = next((c for c in candidates if c["n"] == int(result.get("tanlov", 0))), candidates[0])
    print(f"Tanlov: {choice['n']} ({choice['kind']}, {choice['year']})\n---\n{post}\n---")
    if dry_run:
        print(f"Rasm: {choice['img'] or 'yo`q'}\nSINOV REJIMI: Telegramga yuborilmadi.")
        return

    photo = None
    if choice["img"]:
        try:
            _, ctype, body = http_request(choice["img"], timeout=45, retries=1)
            if ctype.startswith("image/") and body and len(body) < 9_000_000:
                photo = (body, ctype)
        except HttpError as e:
            print(f"Rasm yuklanmadi ({e}), matn rasmsiz yuboriladi.")
    sent = False
    if photo:
        try:
            send_photo(chat_id, thread_id, photo[0], post, filename="hikmat.jpg", ctype=photo[1])
            sent = True
        except TelegramError as e:
            print(f"Rasm bilan yuborib bo'lmadi ({e}), matn rasmsiz yuboriladi.")
    if not sent:
        send_message(chat_id, thread_id, post)
    print("Yuborildi.")


if __name__ == "__main__":
    try:
        main()
    except GeminiError as e:
        raise SystemExit(str(e))
