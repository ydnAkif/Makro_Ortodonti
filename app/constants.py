"""Uygulama genelinde paylaşılan sabitler.

Bu modül tek doğru kaynak (single source of truth) olarak tasarlanmıştır;
aynı sabitin birden fazla dosyada tanımlanmasını (DRY ihlali) önler.
"""

from decimal import Decimal

# ---------------------------------------------------------------------------
# Türkçe ay isimleri  (numara, isim) çifti
# ---------------------------------------------------------------------------
MONTHS: list[tuple[int, str]] = [
    (1, "Ocak"),
    (2, "Şubat"),
    (3, "Mart"),
    (4, "Nisan"),
    (5, "Mayıs"),
    (6, "Haziran"),
    (7, "Temmuz"),
    (8, "Ağustos"),
    (9, "Eylül"),
    (10, "Ekim"),
    (11, "Kasım"),
    (12, "Aralık"),
]

# İndeks tabanlı erişim için tuple versiyonu: MONTH_NAMES[ay_no] → "Ocak"
# 0 indeksli boşluk kasıtlıdır; ay numaraları 1'den başlar.
MONTH_NAMES: tuple[str, ...] = ("",) + tuple(name for _, name in MONTHS)

# Aylık hesap özetleri ve KDV doktor raporlarında kullanılan sabit oran.
VAT_RATE = Decimal("10.00")

# ---------------------------------------------------------------------------
# Durum etiketleri
# ---------------------------------------------------------------------------
MAKBUZ_STATUS_LABELS: dict[str, str] = {
    "draft": "Taslak",
    "sent": "Tahsilat bekliyor",
    "paid": "Ödendi",
}

# ---------------------------------------------------------------------------
# Tedavi / aparey kataloğu — tek doğru kaynak
#
# Hem `app/models/seeds.py` (yeni veritabanı kurulumu) hem de
# `20260720_02_replace_treatments_catalog` migration'ı (eski kataloğu
# değiştirme) bu listeleri okur; böylece fiyat/para birimi değerleri tek yerde
# tutulur ve iki kopya arasında kayma (drift) olmaz.
#
# Kategori değerleri `TreatmentCategory` ile aynı olmalıdır:
#   "ana_islemler"   -> TreatmentCategory.ANA_ISLEMLER
#   "ekstra_islemler" -> TreatmentCategory.EKSTRA_ISLEMLER
#
# Kayıt biçimi: (ad, fiyat, para birimi). Fiyatlar üretim veritabanındaki
# gerçek değerlerle hizalıdır.
# ---------------------------------------------------------------------------
ANA_ISLEMLER: list[tuple[str, Decimal, str]] = [
    ("Dijital Planlama (Tek Çene)", Decimal("1750.00"), "TL"),
    ("Lingual Ark", Decimal("1000.00"), "TL"),
    ("Dijital Plak (Adet)", Decimal("1200.00"), "TL"),
    ("Nance", Decimal("1100.00"), "TL"),
    ("Şeffaf Plak (Soft, Medium, Hard)", Decimal("1600.00"), "TL"),
    ("TPA", Decimal("1000.00"), "TL"),
    ("Set-up'lı Sx", Decimal("1100.00"), "TL"),
    ("Habit Appliances", Decimal("1200.00"), "TL"),
    ("Dijital Model (Adet)", Decimal("500.00"), "TL"),
    ("Quad Helix", Decimal("1200.00"), "TL"),
    ("Bi Helix", Decimal("1200.00"), "TL"),
    ("Lingual Indirect Bonding Tek Çene 7-7", Decimal("3500.00"), "TL"),
    ("Lingual Indirect Bonding set-upsız Tek Diş", Decimal("300.00"), "TL"),
    ("Rapid Expansion (Hyrax Type) (Vidasız)", Decimal("1400.00"), "TL"),
    ("Labial Indirect Bonding Tek Çene", Decimal("1600.00"), "TL"),
    ("Rapid Expansion (Mc Namara) (Vidasız)", Decimal("1500.00"), "TL"),
    ("Rapid Expansion (Fan Type) (Vidasız)", Decimal("1500.00"), "TL"),
    ("Hawley", Decimal("1100.00"), "TL"),
    ("Molar Slider", Decimal("1500.00"), "TL"),
    ("Wrap Around", Decimal("1100.00"), "TL"),
    ("Pendulum Appliance", Decimal("1500.00"), "TL"),
    ("Lingual Retainer", Decimal("450.00"), "TL"),
    ("Expansion (Transverse)", Decimal("1500.00"), "TL"),
    ("Sx Plak", Decimal("375.00"), "TL"),
    ("Expansion (3 way Type) (Vidasız)", Decimal("1400.00"), "TL"),
    ("Yer Tutucu (Sabit)", Decimal("850.00"), "TL"),
    ("Expansion (Fan Type) (Vidasız)", Decimal("1400.00"), "TL"),
    ("Yer Tutucu (Hareketli)", Decimal("1100.00"), "TL"),
    ("Bite Plate", Decimal("1500.00"), "TL"),
    ("Gece Plağı", Decimal("1000.00"), "TL"),
    ("Activator (FKO)", Decimal("2500.00"), "TL"),
    ("Durasoft Gece Plağı (2.5 mm)", Decimal("1600.00"), "TL"),
    ("Bionator (Açık-Kapalı)", Decimal("2700.00"), "TL"),
    ("Eklem Splinti", Decimal("1750.00"), "TL"),
    ("Frankel (I, II, III, IV)", Decimal("3000.00"), "TL"),
    ("Twin Block", Decimal("3300.00"), "TL"),
    ("Horlama Apareyi (Akrilik)", Decimal("2900.00"), "TL"),
    ("Herbst", Decimal("4000.00"), "TL"),
    ("Horlama Apareyi (Plak)", Decimal("3600.00"), "TL"),
    ("Horlama Apareyi (SomnoMed)", Decimal("5000.00"), "TL"),
    ("Hotz Plate", Decimal("1100.00"), "TL"),
    ("Beyazlatma Plağı", Decimal("1100.00"), "TL"),
    ("Sporcu Plağı", Decimal("2800.00"), "TL"),
    ("PRO Sporcu Plağı", Decimal("4000.00"), "TL"),
]

EKSTRA_ISLEMLER: list[tuple[str, Decimal, str]] = [
    ("Bant", Decimal("3.00"), "USD"),
    ("Activator Tüpü", Decimal("5.00"), "EUR"),
    ("Tüplü Bant", Decimal("4.00"), "USD"),
    ("Hyrax Vida", Decimal("20.00"), "EUR"),
    ("Lingual Sheat", Decimal("4.00"), "USD"),
    ("3 way (Bertoni)", Decimal("25.00"), "EUR"),
    ("Ekstra Vida", Decimal("4.50"), "EUR"),
    ("Fantype (Hyrax)", Decimal("60.00"), "EUR"),
    ("Z Zemberek, Finger Spring Vs.", Decimal("30.00"), "TL"),
    ("Oklüzyon Yükseltme", Decimal("100.00"), "TL"),
]

# (ad, kategori, fiyat, para birimi) — kategori `TreatmentCategory` değerleridir.
TREATMENT_CATALOG: list[tuple[str, str, Decimal, str]] = [
    (name, "ana_islemler", price, currency) for name, price, currency in ANA_ISLEMLER
] + [(name, "ekstra_islemler", price, currency) for name, price, currency in EKSTRA_ISLEMLER]
