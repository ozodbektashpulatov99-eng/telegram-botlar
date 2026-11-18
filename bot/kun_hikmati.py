"""Kun hikmati: bugungi sana va shu sanada ro'y bergan tarixiy voqea yoki bayram.

Vikipediyaning "On this day" ma'lumotidan nomzodlar olinadi (haqiqiy manba,
shuning uchun AI voqeani o'zi uydirmaydi). Gemini bittasini tanlab, o'zbekcha post yozadi.
Tanlangan voqeaning rasmi bor bo'lsa, rasm bilan, bo'lmasa oddiy matn bilan yuboriladi.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
from common import (GeminiError, HttpError, TelegramError, env, gemini_generate,  # noqa: E402
                    http_request, now_tashkent, sana_uzbekcha, send_message,
                    send_photo, trim_caption)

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
    original, thumb = page.get("originalimage"), page.get("thumbnail")
    if original and re.search(r"\.(jpe?g|png|webp)$", original.get("source", ""), re.I):
        if original.get("width", 99999) <= 1600:
            return original["source"]
        if thumb:
            return re.sub(r"/\d+px-", "/960px-", thumb["source"], count=1)
    if thumb and re.search(r"\.svg", thumb.get("source", ""), re.I):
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
    chat_id = env("HIKMAT_CHAT_ID")
    thread_id = env("HIKMAT_THREAD_ID")
    if not chat_id and not dry_run:
        raise SystemExit("HIKMAT_CHAT_ID sozlanmagan (GitHub Variables).")

    today = now_tashkent()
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
