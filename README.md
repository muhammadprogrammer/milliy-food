# Milliy Food — Onlayn buyurtma (MVP)

Tashloqdagi **Milliy Food** uchun onlayn buyurtma web-app (PWA).

## Imkoniyatlar
- Menyu (pizza va boshqa taomlar), kategoriya, rasm, narx
- Savat va buyurtma berish
- Yetkazib berish yoki olib ketish
- To'lov: naqd yoki karta (online) — online to'lov hozir demo rejimda, Payme/Click integratsiyasiga tayyor
- Buyurtma holatini kuzatish (mijoz sahifasi)
- Admin panel (1 ta admin): buyurtmalar, status, menyu boshqaruvi

## Ishga tushirish

```bash
cd /home/aminov/milliy-food
./.venv/bin/python app.py
```

Keyin brauzerda oching: http://localhost:5000

## Admin
- URL: http://localhost:5000/admin
- Standart parol: `milliy2026`
- Parolni o'zgartirish:

```bash
export ADMIN_PASSWORD="yangi-parol"
export SECRET_KEY="tasodifiy-uzun-kalit"
./.venv/bin/python app.py
```

## Tuzilma
- `app.py` — Flask backend + API + SQLite
- `templates/` — sahifalar (mijoz, buyurtma, admin)
- `static/` — PWA manifest, service worker, icon
- `milliy_food.db` — SQLite baza (avtomatik yaratiladi)

## Keyingi bosqichlar (real startup)
- Payme/Click to'lov integratsiyasi (merchant ID bilan)
- Telefon raqamni tasdiqlash (SMS/OTP)
- Telegram bot xabarnoma (yangi buyurtma)
- Yetkazib berish zonasi va narxi
- Domen va HTTPS (masalan, milliyfood.uz)
- Brend logotipi va real menyu rasmlari
