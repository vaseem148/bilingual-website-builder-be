"""Fictional demo content: contact-form leads per business type and the media library."""

from typing import Any

LEADS: dict[str, list[dict[str, Any]]] = {
    "restaurant": [
        {
            "locale": "en",
            "name": "Hannah Brooks",
            "email": "hannah.brooks@example.com",
            "message": "Table for 6 this Friday at 8 pm, one guest is vegetarian.",
        },
        {
            "locale": "ar",
            "name": "سالم الكتبي",
            "phone": "+971 50 123 4567",
            "message": "أرغب في حجز المجلس لعشرة أشخاص يوم الخميس القادم.",
        },
        {
            "locale": "en",
            "name": "Ravi Menon",
            "email": "ravi.menon@example.com",
            "message": "Do you cater office lunches in JLT for about 25 people?",
        },
        {
            "locale": "ar",
            "name": "نورة الحمادي",
            "email": "noura.h@example.com",
            "message": "هل لديكم قائمة خاصة لأعياد الميلاد؟",
        },
        {
            "locale": "en",
            "name": "Lucas Fernandes",
            "phone": "+971 55 987 6543",
            "message": "Booking for two on Saturday, anniversary dinner.",
        },
    ],
    "dental": [
        {
            "locale": "en",
            "name": "Emma Clarke",
            "email": "emma.clarke@example.com",
            "message": "I'd like a check-up and cleaning, weekday evenings if possible.",
        },
        {
            "locale": "ar",
            "name": "خالد المرزوقي",
            "phone": "+971 52 222 3344",
            "message": "ابني عمره سبع سنوات ويحتاج إلى فحص أسنان.",
        },
        {
            "locale": "en",
            "name": "Daniel Kim",
            "email": "daniel.kim@example.com",
            "message": "Interested in clear aligners. Do you offer payment plans?",
        },
        {
            "locale": "ar",
            "name": "مريم السويدي",
            "email": "mariam.s@example.com",
            "message": "هل تقبلون تأمين ثقة؟ أحتاج إلى تبييض الأسنان.",
        },
    ],
    "real_estate": [
        {
            "locale": "en",
            "name": "Oliver Grant",
            "email": "oliver.grant@example.com",
            "message": "Looking for a 2BR in Business Bay, budget AED 140k a year.",
        },
        {
            "locale": "ar",
            "name": "عبدالله النعيمي",
            "phone": "+971 56 765 4321",
            "message": "أريد تقييمًا لفيلا في المرابع العربية.",
        },
        {
            "locale": "en",
            "name": "Sofia Rossi",
            "email": "sofia.rossi@example.com",
            "message": "Can I view the JVC townhouse this weekend?",
        },
        {
            "locale": "ar",
            "name": "هند الشامسي",
            "email": "hind.s@example.com",
            "message": "أبحث عن شقة بغرفتين قريبة من المترو.",
        },
        {
            "locale": "en",
            "name": "Arjun Patel",
            "phone": "+971 50 555 0101",
            "message": "First-time buyer, would like mortgage advice for off-plan.",
        },
        {
            "locale": "en",
            "name": "Chloe Martin",
            "email": "chloe.martin@example.com",
            "message": "Relocating from London in March, need a furnished 1BR.",
        },
    ],
}

# (unsplash photo id, file name, alt EN, alt AR): every URL was checked to return an image.
MEDIA: list[tuple[str, str, str, str]] = [
    (
        "1517248135467-4c7edcad34c4",
        "dining-room.jpg",
        "Warmly lit dining room",
        "قاعة طعام بإضاءة دافئة",
    ),
    ("1414235077428-338989a2e8c0", "plated-dish.jpg", "Plated main course", "طبق رئيسي مُقدَّم"),
    (
        "1504674900247-0877df9cc836",
        "table-spread.jpg",
        "Table spread with grilled dishes",
        "مائدة عامرة بالمشاوي",
    ),
    (
        "1629909613654-28e377c37b09",
        "treatment-room.jpg",
        "Bright dental treatment room",
        "غرفة علاج أسنان مضيئة",
    ),
    (
        "1606811971618-4486d14f3f99",
        "dentist-patient.jpg",
        "Dentist talking to a patient",
        "طبيبة أسنان تتحدث مع مريضة",
    ),
    (
        "1512453979798-5ea266f8880c",
        "dubai-skyline.jpg",
        "Dubai skyline at sunset",
        "أفق دبي عند الغروب",
    ),
    (
        "1600596542815-ffad4c1539a9",
        "villa-pool.jpg",
        "Modern villa with a pool",
        "فيلا حديثة مع مسبح",
    ),
    (
        "1560448204-e02f11c3d0e2",
        "living-room.jpg",
        "Bright apartment living room",
        "غرفة معيشة مضيئة",
    ),
    ("1560066984-138dadb4c035", "salon.jpg", "Elegant salon interior", "صالون أنيق"),
    ("1551434678-e076c223a692", "team.jpg", "Team working on laptops", "فريق يعمل على الحواسيب"),
    ("1534438327276-14e5300c3a48", "gym.jpg", "Gym with weights", "صالة رياضية بأوزان"),
    ("1518611012118-696072aa579a", "class.jpg", "Group fitness class", "حصة لياقة جماعية"),
]
