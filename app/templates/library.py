"""Six starter templates for GCC small businesses, fully bilingual.

Each template is a function of the business (`Brand`) that returns validated page documents, so a
template can never drift out of the block schema: the test suite builds all of them and runs the
pre-publish checklist on each (no blocking issues allowed).
"""

from collections.abc import Callable
from dataclasses import dataclass

from app.blocks.localized import LocalizedText
from app.blocks.schema import (
    ContactFormBlock,
    CtaBlock,
    FaqBlock,
    FaqItem,
    FeatureItem,
    FeaturesBlock,
    GalleryBlock,
    HeroBlock,
    ImageBlock,
    ImageRef,
    MapBlock,
    PricingBlock,
    PricingPlan,
    RichTextBlock,
    Testimonial,
    TestimonialsBlock,
    Theme,
)
from app.core.errors import NotFound
from app.templates.kit import (
    Brand,
    BuiltSite,
    R,
    T,
    TemplatePage,
    bid,
    brand_glossary,
    footer,
    hours,
    img,
    page,
    section,
    site_seo,
    unsplash,
    week,
)

__all__ = [
    "TEMPLATES",
    "Brand",
    "BuiltSite",
    "TemplatePage",
    "blank_site",
    "build_site",
    "closest_template",
]

PORTRAITS = {
    "w1": "1544005313-94ddf0286df2",
    "m1": "1507003211169-0a1dd7228f2d",
    "w2": "1494790108377-be9c29b29330",
    "m2": "1500648767791-00dcc994a43e",
}


def _avatar(key: str, name: str) -> ImageRef:
    return img(PORTRAITS[key], f"Portrait of {name}", f"صورة {name}", 200)


def _form(intro: LocalizedText, submit: LocalizedText) -> ContactFormBlock:
    return ContactFormBlock(
        id=bid(),
        heading=T("Get in touch", "تواصل معنا"),
        intro=intro,
        submit_label=submit,
        success_message=T(
            "Thank you! We'll get back to you within one working day.",
            "شكرًا لك! سنعود إليك خلال يوم عمل واحد.",
        ),
    )


def _map(b: Brand, heading: LocalizedText) -> MapBlock:
    return MapBlock(
        id=bid(),
        heading=heading,
        address=T(f"{b.area_en}, United Arab Emirates", f"{b.area_ar}، الإمارات العربية المتحدة"),
        lat=b.lat,
        lng=b.lng,
        zoom=15,
    )


def _plan(
    name: LocalizedText,
    price: float,
    period: LocalizedText,
    features: list[LocalizedText],
    cta: LocalizedText,
    href: str = "/contact",
    *,
    highlighted: bool = False,
) -> PricingPlan:
    return PricingPlan(
        name=name,
        price=price,
        period=period,
        features=features,
        cta_label=cta,
        cta_href=href,
        highlighted=highlighted,
    )


def _feature(icon: str, title: LocalizedText, body: LocalizedText) -> FeatureItem:
    return FeatureItem(icon=icon, title=title, body=body)


def _quote(quote: LocalizedText, author: str, role: LocalizedText, portrait: str) -> Testimonial:
    return Testimonial(
        quote=quote, author=author, role=role, rating=5, avatar=_avatar(portrait, author)
    )


# --- 1. Restaurant -------------------------------------------------------------------------------


def restaurant(b: Brand) -> BuiltSite:
    nav = [
        (T("Home", "الرئيسية"), "/"),
        (T("Menu", "القائمة"), "/menu"),
        (T("Visit us", "زورونا"), "/contact"),
    ]
    foot = footer(b, nav, T("Modern Emirati & Levantine kitchen", "مطبخ إماراتي وشامي معاصر"))
    open_hours = hours(
        T("Opening hours", "ساعات العمل"),
        week("12:00", "23:30", friday=("13:00", "23:59")),
        T(
            "Kitchen closes 30 minutes before closing.",
            "يغلق المطبخ قبل موعد الإغلاق بثلاثين دقيقة.",
        ),
    )
    home = page(
        "home",
        T("Home", "الرئيسية"),
        T(
            f"{b.name_en} in {b.area_en}: slow-cooked Emirati and Levantine dishes, saffron desserts and family tables.",
            f"{b.ar} في {b.area_ar}: أطباق إماراتية وشامية مطهوّة على مهل، وحلويات بالزعفران، وموائد عائلية.",
        ),
        section(
            HeroBlock(
                id=bid(),
                eyebrow=T(f"{b.area_en} · Since 2014", f"{b.area_ar} · منذ 2014"),
                heading=T(
                    f"Saffron, smoke and slow cooking at {b.name_en}",
                    f"الزعفران والجمر والطهي على مهل في {b.ar}",
                ),
                subheading=T(
                    "Family recipes from the Gulf and the Levant, cooked over charcoal and served to share.",
                    "وصفات عائلية من الخليج والشام، تُطهى على الفحم وتُقدَّم للمشاركة.",
                ),
                cta_label=T("Book a table", "احجز طاولة"),
                cta_href="/contact",
                image=img(
                    "1517248135467-4c7edcad34c4",
                    "Warmly lit dining room with set tables",
                    "قاعة طعام بإضاءة دافئة وطاولات مُعدّة",
                ),
                layout="split",
            ),
            padding="lg",
        ),
        section(
            FeaturesBlock(
                id=bid(),
                heading=T("Why guests come back", "لماذا يعود ضيوفنا"),
                intro=T("Three things we never compromise on.", "ثلاثة أمور لا نتنازل عنها أبدًا."),
                items=[
                    _feature(
                        "flame",
                        T("Charcoal grill", "مشاوي على الفحم"),
                        T(
                            "Lamb, chicken and hammour grilled to order over natural charcoal.",
                            "لحم الضأن والدجاج والهامور تُشوى حسب الطلب على الفحم الطبيعي.",
                        ),
                    ),
                    _feature(
                        "leaf",
                        T("Local produce", "منتجات محلية"),
                        T(
                            "Dates from Liwa, greens from Al Ain farms, fish from Deira market every morning.",
                            "تمور من ليوا، وخضار من مزارع العين، وسمك من سوق ديرة كل صباح.",
                        ),
                    ),
                    _feature(
                        "users",
                        T("Made for sharing", "مصمَّم للمشاركة"),
                        T(
                            "Generous platters and a private majlis for up to 14 guests.",
                            "أطباق سخية ومجلس خاص يتسع لأربعة عشر ضيفًا.",
                        ),
                    ),
                ],
            ),
            background="muted",
        ),
        section(
            GalleryBlock(
                id=bid(),
                heading=T("From our kitchen", "من مطبخنا"),
                columns=3,
                images=[
                    img(
                        "1414235077428-338989a2e8c0",
                        "Plated main course with herbs",
                        "طبق رئيسي مزيّن بالأعشاب",
                        900,
                    ),
                    img(
                        "1504674900247-0877df9cc836",
                        "Table spread with grilled dishes",
                        "مائدة عامرة بالمشاوي",
                        900,
                    ),
                    img("1540189549336-e6e99c3679fe", "Fresh salad bowl", "طبق سلطة طازجة", 900),
                ],
            ),
        ),
        section(
            TestimonialsBlock(
                id=bid(),
                heading=T("What our guests say", "ماذا يقول ضيوفنا"),
                items=[
                    _quote(
                        T(
                            "The machboos tastes like my grandmother's. We come every Friday.",
                            "طعم المجبوس يشبه طبخ جدتي. نأتي كل جمعة.",
                        ),
                        "Mariam A.",
                        T("Regular guest", "ضيفة دائمة"),
                        "w1",
                    ),
                    _quote(
                        T(
                            "Perfect for a business lunch: quick, quiet and excellent coffee.",
                            "مثالي لغداء العمل: سريع وهادئ وقهوة ممتازة.",
                        ),
                        "Omar K.",
                        T("Office manager", "مدير مكتب"),
                        "m1",
                    ),
                ],
            ),
            background="muted",
        ),
        section(
            CtaBlock(
                id=bid(),
                heading=T("Planning a gathering?", "تخطط لتجمّع عائلي؟"),
                body=T(
                    "Our majlis seats 14. Tell us the date and we'll prepare a set menu.",
                    "يتسع مجلسنا لأربعة عشر ضيفًا. أخبرنا بالموعد وسنُعِدّ قائمة خاصة.",
                ),
                button_label=T("Reserve the majlis", "احجز المجلس"),
                button_href="/contact",
            ),
            background="primary",
        ),
        section(open_hours, anchor="hours"),
        section(foot, background="dark", padding="sm"),
    )
    menu = page(
        "menu",
        T("Menu", "القائمة"),
        T(
            "Set menus and signature dishes, with prices in AED.",
            "قوائم ثابتة وأطباق مميزة، والأسعار بالدرهم الإماراتي.",
        ),
        section(
            HeroBlock(
                id=bid(),
                heading=T("Our menu", "قائمتنا"),
                subheading=T(
                    "Seasonal, generous and cooked to order.", "موسمية وسخية وتُطهى حسب الطلب."
                ),
                image=img(
                    "1555396273-367ea4eb4db5",
                    "Restaurant terrace with set tables",
                    "شرفة المطعم مع طاولات مُعدّة",
                ),
                layout="overlay",
            ),
        ),
        section(
            PricingBlock(
                id=bid(),
                heading=T("Set menus", "القوائم الثابتة"),
                intro=T(
                    "Prices are per person and include Arabic coffee and dates.",
                    "الأسعار للشخص الواحد وتشمل القهوة العربية والتمر.",
                ),
                plans=[
                    _plan(
                        T("Business lunch", "غداء العمل"),
                        75,
                        T("per person", "للشخص"),
                        [
                            T("Soup or salad", "شوربة أو سلطة"),
                            T("Grill of the day", "مشاوي اليوم"),
                            T("Fresh juice", "عصير طازج"),
                        ],
                        T("Book lunch", "احجز الغداء"),
                    ),
                    _plan(
                        T("Family feast", "وليمة العائلة"),
                        145,
                        T("per person", "للشخص"),
                        [
                            T("Six mezze to share", "ست مقبلات للمشاركة"),
                            T("Lamb machboos", "مجبوس لحم"),
                            T("Luqaimat with date syrup", "لقيمات بدبس التمر"),
                        ],
                        T("Book a feast", "احجز الوليمة"),
                        highlighted=True,
                    ),
                    _plan(
                        T("Majlis evening", "أمسية المجلس"),
                        220,
                        T("per person", "للشخص"),
                        [
                            T("Private majlis", "مجلس خاص"),
                            T("Whole grilled hammour", "هامور مشوي كامل"),
                            T("Saffron kunafa", "كنافة بالزعفران"),
                        ],
                        T("Ask us", "اسألنا"),
                    ),
                ],
            ),
        ),
        section(
            GalleryBlock(
                id=bid(),
                heading=T("Signature dishes", "أطباقنا المميزة"),
                columns=2,
                images=[
                    img(
                        "1565299624946-b28f40a0ae38",
                        "Stone-baked flatbread with toppings",
                        "خبز مخبوز على الحجر مع إضافات",
                        900,
                    ),
                    img(
                        "1559339352-11d035aa65de",
                        "Chef plating a dish in the kitchen",
                        "الطاهي يجهّز طبقًا في المطبخ",
                        900,
                    ),
                ],
            ),
            background="muted",
        ),
        section(
            RichTextBlock(
                id=bid(),
                body=R(
                    "<h2>Allergies and dietary needs</h2><p>Most dishes can be made <strong>gluten-free</strong> or <strong>vegetarian</strong>. Tell your server about allergies and the kitchen will adapt.</p>",
                    "<h2>الحساسية والاحتياجات الغذائية</h2><p>يمكن تحضير معظم الأطباق <strong>خالية من الغلوتين</strong> أو <strong>نباتية</strong>. أخبر النادل بأي حساسية وسيتكيّف المطبخ معها.</p>",
                ),
            ),
        ),
        section(foot, background="dark", padding="sm"),
    )
    contact = page(
        "contact",
        T("Visit us", "زورونا"),
        T(
            f"Book a table at {b.name_en} in {b.area_en}.",
            f"احجز طاولتك في {b.ar} في {b.area_ar}.",
        ),
        section(
            HeroBlock(
                id=bid(),
                heading=T("Book a table", "احجز طاولة"),
                subheading=T(
                    "Lunch, dinner or the whole majlis: tell us when.",
                    "غداء أو عشاء أو المجلس بأكمله: أخبرنا بالموعد.",
                ),
                layout="center",
            ),
        ),
        section(
            _form(
                T(
                    "Reservations for 1 to 40 guests. We confirm by phone.",
                    "حجوزات من شخص إلى أربعين ضيفًا، ونؤكد الحجز هاتفيًا.",
                ),
                T("Request a booking", "اطلب الحجز"),
            ),
            anchor="book",
        ),
        section(_map(b, T("Find us", "موقعنا")), background="muted"),
        section(open_hours),
        section(foot, background="dark", padding="sm"),
    )
    return BuiltSite(
        theme=Theme(
            primary="#9a3412",
            accent="#d97706",
            background="#fffbf5",
            surface="#f6ede1",
            text="#2b1d14",
            font_pair="classic",
            radius=10,
        ),
        seo=site_seo(
            b,
            T("Emirati and Levantine restaurant", "مطعم إماراتي وشامي"),
            unsplash("1517248135467-4c7edcad34c4", 1200),
        ),
        glossary=brand_glossary(
            b, ("majlis", "مجلس"), ("machboos", "مجبوس"), ("luqaimat", "لقيمات")
        ),
        pages=[home, menu, contact],
        business_type="restaurant",
    )


# --- 2. Dental clinic ----------------------------------------------------------------------------


def dental(b: Brand) -> BuiltSite:
    nav = [
        (T("Home", "الرئيسية"), "/"),
        (T("Treatments", "العلاجات"), "/treatments"),
        (T("Book", "احجز"), "/contact"),
    ]
    foot = footer(b, nav, T("DHA-licensed dental clinic", "عيادة أسنان مرخّصة من هيئة الصحة بدبي"))
    open_hours = hours(
        T("Clinic hours", "مواعيد العيادة"),
        week("09:00", "21:00", friday=("14:00", "21:00")),
        T("Emergency line open 24/7.", "خط الطوارئ متاح على مدار الساعة."),
    )
    home = page(
        "home",
        T("Home", "الرئيسية"),
        T(
            f"{b.name_en}: gentle family dentistry, implants and clear aligners in {b.area_en}.",
            f"{b.ar}: طب أسنان لطيف للعائلة وزراعة وتقويم شفاف في {b.area_ar}.",
        ),
        section(
            HeroBlock(
                id=bid(),
                eyebrow=T(
                    "DHA licensed · Most insurance accepted",
                    "مرخّصة من هيئة الصحة · نقبل معظم التأمينات",
                ),
                heading=T(
                    "Calm, modern dentistry for the whole family", "طب أسنان هادئ وحديث لكل العائلة"
                ),
                subheading=T(
                    "Same-week appointments, clear prices and dentists who explain before they treat.",
                    "مواعيد خلال الأسبوع نفسه، وأسعار واضحة، وأطباء يشرحون قبل العلاج.",
                ),
                cta_label=T("Book a check-up", "احجز فحصًا"),
                cta_href="/contact",
                image=img(
                    "1629909613654-28e377c37b09",
                    "Bright treatment room with dental chair",
                    "غرفة علاج مضيئة مع كرسي أسنان",
                ),
            ),
            padding="lg",
        ),
        section(
            FeaturesBlock(
                id=bid(),
                heading=T("Treatments", "العلاجات"),
                columns=4,
                items=[
                    _feature(
                        "smile",
                        T("Check-ups & cleaning", "الفحص والتنظيف"),
                        T(
                            "Hygienist visits with digital X-rays.",
                            "زيارات أخصائي صحة الفم مع أشعة رقمية.",
                        ),
                    ),
                    _feature(
                        "sparkles",
                        T("Whitening", "التبييض"),
                        T("In-clinic and take-home whitening.", "تبييض في العيادة وفي المنزل."),
                    ),
                    _feature(
                        "shield-check",
                        T("Implants", "زراعة الأسنان"),
                        T(
                            "Guided implants with a 10-year warranty.",
                            "زراعة موجّهة بضمان عشر سنوات.",
                        ),
                    ),
                    _feature(
                        "heart",
                        T("Kids dentistry", "طب أسنان الأطفال"),
                        T(
                            "A play corner and patient specialists.",
                            "ركن ألعاب وأخصائيون صبورون.",
                        ),
                    ),
                ],
            ),
            background="muted",
        ),
        section(
            ImageBlock(
                id=bid(),
                image=img(
                    "1606811971618-4486d14f3f99",
                    "Dentist explaining a treatment plan to a patient",
                    "طبيبة أسنان تشرح خطة العلاج لمريضة",
                ),
                caption=T(
                    "Every plan is explained on screen before we start.",
                    "نشرح كل خطة علاج على الشاشة قبل البدء.",
                ),
                aspect="wide",
            ),
        ),
        section(
            TestimonialsBlock(
                id=bid(),
                heading=T("Patients on their visit", "مرضانا يتحدثون"),
                items=[
                    _quote(
                        T(
                            "I used to dread the dentist. Here they explained every step and it didn't hurt.",
                            "كنت أخاف من طبيب الأسنان. هنا شرحوا كل خطوة ولم أشعر بألم.",
                        ),
                        "Layla H.",
                        T("Patient since 2022", "مريضة منذ 2022"),
                        "w2",
                    ),
                    _quote(
                        T(
                            "Booked on Sunday, treated on Monday, and the price matched the quote.",
                            "حجزت يوم الأحد وتعالجت يوم الاثنين، والسعر طابق العرض.",
                        ),
                        "Rashid M.",
                        T("Implant patient", "مريض زراعة"),
                        "m2",
                    ),
                ],
            ),
            background="muted",
        ),
        section(
            FaqBlock(
                id=bid(),
                heading=T("Questions we hear often", "أسئلة متكررة"),
                items=[
                    FaqItem(
                        question=T("Do you accept insurance?", "هل تقبلون التأمين؟"),
                        answer=T(
                            "Yes, we bill most UAE insurers directly. Bring your card to your first visit.",
                            "نعم، نتعامل مباشرة مع معظم شركات التأمين في الإمارات. أحضر بطاقتك في الزيارة الأولى.",
                        ),
                    ),
                    FaqItem(
                        question=T(
                            "Can I get an emergency appointment?", "هل يمكنني الحصول على موعد طارئ؟"
                        ),
                        answer=T(
                            "Call our emergency line and we'll see you the same day.",
                            "اتصل بخط الطوارئ وسنستقبلك في اليوم نفسه.",
                        ),
                    ),
                ],
            ),
        ),
        section(
            CtaBlock(
                id=bid(),
                heading=T("Your first check-up is AED 199", "الفحص الأول بـ 199 درهمًا"),
                body=T(
                    "Includes examination, X-rays and a written treatment plan.",
                    "يشمل الفحص والأشعة وخطة علاج مكتوبة.",
                ),
                button_label=T("Book now", "احجز الآن"),
                button_href="/contact",
            ),
            background="primary",
        ),
        section(foot, background="dark", padding="sm"),
    )
    treatments = page(
        "treatments",
        T("Treatments & prices", "العلاجات والأسعار"),
        T("Transparent dental prices in AED.", "أسعار علاج أسنان واضحة بالدرهم الإماراتي."),
        section(
            HeroBlock(
                id=bid(),
                heading=T("Treatments & prices", "العلاجات والأسعار"),
                subheading=T(
                    "No surprises: the price we quote is the price you pay.",
                    "بلا مفاجآت: السعر الذي نعرضه هو السعر الذي تدفعه.",
                ),
                image=img(
                    "1588776814546-1ffcf47267a5",
                    "Dentist at work with a patient",
                    "طبيب أسنان يعالج مريضًا",
                ),
                layout="split",
            ),
        ),
        section(
            PricingBlock(
                id=bid(),
                heading=T("Popular treatments", "العلاجات الأكثر طلبًا"),
                plans=[
                    _plan(
                        T("Check-up & cleaning", "فحص وتنظيف"),
                        199,
                        T("per visit", "للزيارة"),
                        [
                            T("Full examination", "فحص شامل"),
                            T("Digital X-rays", "أشعة رقمية"),
                            T("Scaling & polishing", "تنظيف وتلميع"),
                        ],
                        T("Book", "احجز"),
                    ),
                    _plan(
                        T("Whitening", "التبييض"),
                        899,
                        T("per course", "للجلسات كاملة"),
                        [
                            T("Shade assessment", "تقييم درجة اللون"),
                            T("One in-clinic session", "جلسة في العيادة"),
                            T("Home kit", "عدة منزلية"),
                        ],
                        T("Book", "احجز"),
                        highlighted=True,
                    ),
                    _plan(
                        T("Clear aligners", "التقويم الشفاف"),
                        12500,
                        T("full treatment", "العلاج الكامل"),
                        [
                            T("3D smile preview", "معاينة ثلاثية الأبعاد للابتسامة"),
                            T("All aligners", "جميع القوالب"),
                            T("Retainers included", "المثبّتات مشمولة"),
                        ],
                        T("Free consultation", "استشارة مجانية"),
                    ),
                ],
            ),
        ),
        section(open_hours, background="muted"),
        section(foot, background="dark", padding="sm"),
    )
    contact = page(
        "contact",
        T("Book an appointment", "احجز موعدًا"),
        T(f"Book online with {b.name_en}.", f"احجز موعدك عبر الإنترنت لدى {b.ar}."),
        section(
            HeroBlock(
                id=bid(),
                heading=T("Book an appointment", "احجز موعدًا"),
                subheading=T(
                    "We reply within two hours during clinic hours.",
                    "نرد خلال ساعتين أثناء مواعيد العيادة.",
                ),
                image=img(
                    "1609840114035-3c981b782dfe",
                    "Modern dental clinic reception",
                    "استقبال عيادة أسنان حديثة",
                ),
                layout="split",
            ),
        ),
        section(
            _form(
                T(
                    "Tell us what you need and your preferred time.",
                    "أخبرنا بما تحتاجه والوقت المناسب لك.",
                ),
                T("Request appointment", "اطلب موعدًا"),
            ),
        ),
        section(_map(b, T("Clinic location", "موقع العيادة")), background="muted"),
        section(foot, background="dark", padding="sm"),
    )
    return BuiltSite(
        theme=Theme(
            primary="#0e7490",
            accent="#14b8a6",
            background="#ffffff",
            surface="#f0f9fb",
            text="#0f2530",
            font_pair="modern",
            radius=16,
        ),
        seo=site_seo(
            b,
            T("Family dental clinic", "عيادة أسنان عائلية"),
            unsplash("1629909613654-28e377c37b09", 1200),
        ),
        glossary=brand_glossary(b, ("DHA", "هيئة الصحة بدبي"), ("X-ray", "أشعة")),
        pages=[home, treatments, contact],
        business_type="dental",
    )


# --- 3. Real estate --------------------------------------------------------------------------------


def real_estate(b: Brand) -> BuiltSite:
    nav = [
        (T("Home", "الرئيسية"), "/"),
        (T("Properties", "العقارات"), "/properties"),
        (T("Contact", "تواصل"), "/contact"),
    ]
    foot = footer(b, nav, T("RERA-registered brokerage", "وساطة عقارية مسجّلة لدى ريرا"))
    home = page(
        "home",
        T("Home", "الرئيسية"),
        T(
            f"{b.name_en}: buy, sell and rent homes across Dubai with RERA-certified agents.",
            f"{b.ar}: بيع وشراء وتأجير المنازل في دبي مع وسطاء معتمدين من ريرا.",
        ),
        section(
            HeroBlock(
                id=bid(),
                eyebrow=T("RERA certified agents", "وسطاء معتمدون من ريرا"),
                heading=T(
                    "Find a home you'll love coming back to", "اعثر على منزل تحب العودة إليه"
                ),
                subheading=T(
                    "Apartments, townhouses and villas across Dubai, with honest advice from people who live here.",
                    "شقق وتاون هاوس وفلل في أنحاء دبي، مع نصيحة صادقة من أشخاص يعيشون هنا.",
                ),
                cta_label=T("See properties", "تصفّح العقارات"),
                cta_href="/properties",
                image=img(
                    "1512453979798-5ea266f8880c", "Dubai skyline at sunset", "أفق دبي عند الغروب"
                ),
                layout="overlay",
            ),
            padding="lg",
        ),
        section(
            FeaturesBlock(
                id=bid(),
                heading=T("How we help", "كيف نساعدك"),
                items=[
                    _feature(
                        "home",
                        T("Buy", "شراء"),
                        T(
                            "Off-plan and ready homes, mortgage advice and snagging.",
                            "منازل على الخريطة وجاهزة، مع استشارات التمويل والفحص.",
                        ),
                    ),
                    _feature(
                        "key",
                        T("Rent", "إيجار"),
                        T(
                            "Ejari, DEWA and move-in handled for you.",
                            "نتولى عنك إيجاري وديوا والانتقال.",
                        ),
                    ),
                    _feature(
                        "trending-up",
                        T("Sell", "بيع"),
                        T(
                            "Free valuation and professional photography.",
                            "تقييم مجاني وتصوير احترافي.",
                        ),
                    ),
                ],
            ),
            background="muted",
        ),
        section(
            GalleryBlock(
                id=bid(),
                heading=T("Featured homes", "منازل مميزة"),
                columns=3,
                images=[
                    img(
                        "1600596542815-ffad4c1539a9",
                        "Modern villa with pool",
                        "فيلا حديثة مع مسبح",
                        900,
                    ),
                    img(
                        "1600585154340-be6161a56a0c",
                        "Contemporary townhouse exterior",
                        "واجهة تاون هاوس عصرية",
                        900,
                    ),
                    img(
                        "1560448204-e02f11c3d0e2",
                        "Bright apartment living room",
                        "غرفة معيشة مضيئة في شقة",
                        900,
                    ),
                ],
            ),
        ),
        section(
            TestimonialsBlock(
                id=bid(),
                heading=T("Clients who moved with us", "عملاء انتقلوا معنا"),
                items=[
                    _quote(
                        T(
                            "They found us a villa in nine days and negotiated AED 40,000 off the price.",
                            "وجدوا لنا فيلا خلال تسعة أيام وخفّضوا السعر 40 ألف درهم.",
                        ),
                        "Sara P.",
                        T("Buyer", "مشترية"),
                        "w1",
                    ),
                    _quote(
                        T(
                            "Honest about which buildings to avoid. Rare in this market.",
                            "صادقون بشأن المباني التي يجب تجنبها. وهذا نادر في هذا السوق.",
                        ),
                        "Khalid S.",
                        T("Tenant, Dubai Marina", "مستأجر، دبي مارينا"),
                        "m1",
                    ),
                ],
            ),
            background="muted",
        ),
        section(
            CtaBlock(
                id=bid(),
                heading=T("What is your home worth?", "كم تساوي قيمة منزلك؟"),
                body=T(
                    "Get a free valuation within 48 hours.", "احصل على تقييم مجاني خلال 48 ساعة."
                ),
                button_label=T("Request valuation", "اطلب تقييمًا"),
                button_href="/contact",
            ),
            background="primary",
        ),
        section(foot, background="dark", padding="sm"),
    )
    properties = page(
        "properties",
        T("Properties", "العقارات"),
        T("Selected homes for sale and rent.", "منازل مختارة للبيع والإيجار."),
        section(
            HeroBlock(
                id=bid(),
                heading=T("Selected properties", "عقارات مختارة"),
                subheading=T(
                    "A short list, personally viewed by our agents.",
                    "قائمة قصيرة عاينها وسطاؤنا بأنفسهم.",
                ),
                layout="center",
            ),
        ),
        section(
            PricingBlock(
                id=bid(),
                heading=T("This week's picks", "اختيارات هذا الأسبوع"),
                plans=[
                    _plan(
                        T("1BR, Dubai Marina", "غرفة نوم، دبي مارينا"),
                        115000,
                        T("per year", "سنويًا"),
                        [
                            T("Sea view", "إطلالة بحرية"),
                            T("Chiller free", "التبريد مجاني"),
                            T("Gym & pool", "نادٍ رياضي ومسبح"),
                        ],
                        T("Arrange viewing", "رتّب معاينة"),
                    ),
                    _plan(
                        T("3BR townhouse, JVC", "تاون هاوس 3 غرف، قرية جميرا الدائرية"),
                        2350000,
                        T("for sale", "للبيع"),
                        [
                            T("Private garden", "حديقة خاصة"),
                            T("Maid's room", "غرفة خادمة"),
                            T("Ready to move", "جاهز للسكن"),
                        ],
                        T("Arrange viewing", "رتّب معاينة"),
                        highlighted=True,
                    ),
                    _plan(
                        T("5BR villa, Palm Jumeirah", "فيلا 5 غرف، نخلة جميرا"),
                        18900000,
                        T("for sale", "للبيع"),
                        [
                            T("Private beach", "شاطئ خاص"),
                            T("Infinity pool", "مسبح لا متناهي"),
                            T("Fully upgraded", "مُحدَّثة بالكامل"),
                        ],
                        T("Arrange viewing", "رتّب معاينة"),
                    ),
                ],
            ),
        ),
        section(
            ImageBlock(
                id=bid(),
                image=img(
                    "1502672260266-1c1ef2d93688",
                    "Furnished apartment with large windows",
                    "شقة مفروشة بنوافذ واسعة",
                ),
                caption=T(
                    "Every listing is visited before we publish it.", "نزور كل عقار قبل نشره."
                ),
                aspect="wide",
            ),
            background="muted",
        ),
        section(foot, background="dark", padding="sm"),
    )
    contact = page(
        "contact",
        T("Contact", "تواصل معنا"),
        T(f"Talk to a {b.name_en} agent today.", f"تحدّث مع وسيط من {b.ar} اليوم."),
        section(
            HeroBlock(
                id=bid(),
                heading=T("Talk to an agent", "تحدّث مع وسيط"),
                subheading=T(
                    "Buying, selling or renting? We call back the same day.",
                    "شراء أو بيع أو إيجار؟ نتصل بك في اليوم نفسه.",
                ),
                layout="center",
            ),
        ),
        section(
            _form(
                T(
                    "Leave your number and an agent will call you back today.",
                    "اترك رقمك وسيتصل بك وسيط اليوم.",
                ),
                T("Call me back", "اتصلوا بي"),
            ),
        ),
        section(_map(b, T("Our office", "مكتبنا")), background="muted"),
        section(hours(T("Office hours", "ساعات العمل"), week("09:00", "19:00", closed=("fri",)))),
        section(foot, background="dark", padding="sm"),
    )
    return BuiltSite(
        theme=Theme(
            primary="#1e3a5f",
            accent="#c8a24a",
            background="#ffffff",
            surface="#f3f4f6",
            text="#111827",
            font_pair="geometric",
            radius=6,
        ),
        seo=site_seo(
            b,
            T("Dubai real estate brokerage", "وساطة عقارية في دبي"),
            unsplash("1512453979798-5ea266f8880c", 1200),
        ),
        glossary=brand_glossary(b, ("RERA", "ريرا"), ("Ejari", "إيجاري"), ("DEWA", "ديوا")),
        pages=[home, properties, contact],
        business_type="real_estate",
    )


# --- 4. Beauty salon -------------------------------------------------------------------------------


def salon(b: Brand) -> BuiltSite:
    nav = [(T("Home", "الرئيسية"), "/"), (T("Book", "احجزي"), "/book")]
    foot = footer(b, nav, T("Ladies' salon & spa", "صالون وسبا للسيدات"))
    home = page(
        "home",
        T("Home", "الرئيسية"),
        T(
            f"{b.name_en}: hair, nails and bridal styling in {b.area_en}.",
            f"{b.ar}: تصفيف الشعر والأظافر وتجهيز العرائس في {b.area_ar}.",
        ),
        section(
            HeroBlock(
                id=bid(),
                eyebrow=T("Ladies only · Private rooms", "للسيدات فقط · غرف خاصة"),
                heading=T("Take an hour for yourself", "خصّصي ساعة لنفسك"),
                subheading=T(
                    "Hair, nails and bridal styling by senior stylists, in a calm space just for women.",
                    "تصفيف الشعر والأظافر وتجهيز العرائس على يد خبيرات، في مكان هادئ للسيدات فقط.",
                ),
                cta_label=T("Book an appointment", "احجزي موعدًا"),
                cta_href="/book",
                image=img(
                    "1560066984-138dadb4c035",
                    "Elegant salon interior with mirrors",
                    "صالون أنيق بمرايا",
                ),
            ),
            padding="lg",
        ),
        section(
            FeaturesBlock(
                id=bid(),
                heading=T("Services", "خدماتنا"),
                columns=3,
                items=[
                    _feature(
                        "scissors",
                        T("Hair", "الشعر"),
                        T("Cuts, colour, keratin and blow-dry.", "قص وصبغ وكيراتين وتجفيف."),
                    ),
                    _feature(
                        "sparkles",
                        T("Nails", "الأظافر"),
                        T("Gel, BIAB and nail art.", "جل وبناء وفنون الأظافر."),
                    ),
                    _feature(
                        "heart",
                        T("Bridal", "العرائس"),
                        T(
                            "Trials, henna nights and the big day.",
                            "تجربة مسبقة وليلة الحناء ويوم الزفاف.",
                        ),
                    ),
                ],
            ),
            background="muted",
        ),
        section(
            PricingBlock(
                id=bid(),
                heading=T("Popular packages", "الباقات الأكثر طلبًا"),
                plans=[
                    _plan(
                        T("Blow-dry", "تجفيف وتصفيف"),
                        120,
                        T("from", "ابتداءً من"),
                        [T("Wash & treatment", "غسيل وعلاج"), T("Styling", "تصفيف")],
                        T("Book", "احجزي"),
                        "/book",
                    ),
                    _plan(
                        T("Glow day", "يوم الإشراقة"),
                        450,
                        T("package", "باقة"),
                        [
                            T("Facial", "تنظيف بشرة"),
                            T("Gel manicure", "مناكير جل"),
                            T("Blow-dry", "تجفيف وتصفيف"),
                        ],
                        T("Book", "احجزي"),
                        "/book",
                        highlighted=True,
                    ),
                    _plan(
                        T("Bridal", "العروس"),
                        2500,
                        T("from", "ابتداءً من"),
                        [
                            T("Trial session", "جلسة تجريبية"),
                            T("Hair & make-up", "شعر ومكياج"),
                            T("Home visit", "زيارة منزلية"),
                        ],
                        T("Enquire", "استفسري"),
                        "/book",
                    ),
                ],
            ),
        ),
        section(
            GalleryBlock(
                id=bid(),
                heading=T("Our work", "من أعمالنا"),
                columns=3,
                images=[
                    img(
                        "1522337360788-8b13dee7a37e",
                        "Stylist finishing a blow-dry",
                        "مصففة تنهي تجفيف الشعر",
                        900,
                    ),
                    img(
                        "1487412947147-5cebf100ffc2", "Make-up close-up", "لقطة قريبة للمكياج", 900
                    ),
                    img(
                        "1516975080664-ed2fc6a32937",
                        "Salon chairs and mirrors",
                        "كراسي ومرايا الصالون",
                        900,
                    ),
                ],
            ),
            background="muted",
        ),
        section(
            TestimonialsBlock(
                id=bid(),
                heading=T("Kind words", "كلمات لطيفة"),
                items=[
                    _quote(
                        T(
                            "My bridal hair stayed perfect all night. Thank you!",
                            "بقي شعري مثاليًا طوال ليلة الزفاف. شكرًا لكم!",
                        ),
                        "Noura A.",
                        T("Bride", "عروس"),
                        "w2",
                    ),
                    _quote(
                        T(
                            "The calmest hour of my week, and the best gel nails in Dubai.",
                            "أهدأ ساعة في أسبوعي، وأفضل أظافر جل في دبي.",
                        ),
                        "Reem K.",
                        T("Regular client", "عميلة دائمة"),
                        "w1",
                    ),
                ],
            ),
        ),
        section(
            hours(
                T("Opening hours", "ساعات العمل"), week("10:00", "22:00", friday=("14:00", "22:00"))
            ),
            background="muted",
        ),
        section(foot, background="dark", padding="sm"),
    )
    book = page(
        "book",
        T("Book", "احجزي"),
        T(f"Book your visit at {b.name_en}.", f"احجزي زيارتك في {b.ar}."),
        section(
            HeroBlock(
                id=bid(),
                heading=T("Book your visit", "احجزي زيارتك"),
                subheading=T(
                    "Choose a service and a time; we'll confirm on WhatsApp.",
                    "اختاري الخدمة والوقت، وسنؤكد عبر واتساب.",
                ),
                layout="center",
            ),
        ),
        section(
            _form(
                T(
                    "Tell us the service and your preferred day.",
                    "أخبرينا بالخدمة واليوم المناسب لك.",
                ),
                T("Request booking", "اطلبي الحجز"),
            ),
        ),
        section(_map(b, T("Find the salon", "موقع الصالون")), background="muted"),
        section(foot, background="dark", padding="sm"),
    )
    return BuiltSite(
        theme=Theme(
            primary="#9d174d",
            accent="#f9a8d4",
            background="#fffafb",
            surface="#fbeef3",
            text="#2a1420",
            font_pair="friendly",
            radius=20,
        ),
        seo=site_seo(
            b,
            T("Ladies' beauty salon", "صالون تجميل للسيدات"),
            unsplash("1560066984-138dadb4c035", 1200),
        ),
        glossary=brand_glossary(b, ("BIAB", "BIAB"), ("keratin", "كيراتين")),
        pages=[home, book],
        business_type="beauty_salon",
    )


# --- 5. Tech startup -------------------------------------------------------------------------------


def tech_startup(b: Brand) -> BuiltSite:
    nav = [
        (T("Product", "المنتج"), "/"),
        (T("About", "من نحن"), "/about"),
        (T("Contact", "تواصل"), "/contact"),
    ]
    foot = footer(b, nav, T("Built in the UAE for the GCC", "صُنع في الإمارات لدول الخليج"))
    home = page(
        "home",
        T("Product", "المنتج"),
        T(
            f"{b.name_en}: invoicing and payments for GCC SMEs, VAT-ready and bilingual.",
            f"{b.ar}: الفوترة والمدفوعات للشركات الصغيرة والمتوسطة في الخليج، جاهزة لضريبة القيمة المضافة وثنائية اللغة.",
        ),
        section(
            HeroBlock(
                id=bid(),
                eyebrow=T("New: e-invoicing for the UAE", "جديد: الفوترة الإلكترونية في الإمارات"),
                heading=T(
                    "Get paid faster, in Arabic and English",
                    "احصل على مستحقاتك أسرع، بالعربية والإنجليزية",
                ),
                subheading=T(
                    "VAT-compliant invoices, payment links and automatic reminders for small businesses in the Gulf.",
                    "فواتير متوافقة مع ضريبة القيمة المضافة وروابط دفع وتذكيرات تلقائية للشركات الصغيرة في الخليج.",
                ),
                cta_label=T("Start free trial", "ابدأ التجربة المجانية"),
                cta_href="/contact",
                image=img(
                    "1551434678-e076c223a692",
                    "Team working together on laptops",
                    "فريق يعمل معًا على الحواسيب",
                ),
            ),
            padding="lg",
        ),
        section(
            FeaturesBlock(
                id=bid(),
                heading=T("Everything you need to get paid", "كل ما تحتاجه لتحصيل مستحقاتك"),
                columns=3,
                items=[
                    _feature(
                        "zap",
                        T("Invoices in seconds", "فواتير في ثوانٍ"),
                        T(
                            "Bilingual templates with your logo and TRN.",
                            "قوالب ثنائية اللغة بشعارك ورقمك الضريبي.",
                        ),
                    ),
                    _feature(
                        "lock",
                        T("Secure payment links", "روابط دفع آمنة"),
                        T(
                            "Cards, Apple Pay and bank transfer.",
                            "البطاقات وApple Pay والتحويل البنكي.",
                        ),
                    ),
                    _feature(
                        "bar-chart",
                        T("Cash-flow insights", "رؤى التدفق النقدي"),
                        T("See who owes what, and when.", "اعرف من يدين لك وبكم ومتى."),
                    ),
                ],
            ),
            background="muted",
        ),
        section(
            PricingBlock(
                id=bid(),
                heading=T("Simple pricing", "أسعار بسيطة"),
                intro=T(
                    "Prices exclude VAT. Cancel anytime.",
                    "الأسعار لا تشمل ضريبة القيمة المضافة. يمكنك الإلغاء في أي وقت.",
                ),
                plans=[
                    _plan(
                        T("Starter", "المبتدئ"),
                        0,
                        T("per month", "شهريًا"),
                        [
                            T("10 invoices a month", "10 فواتير شهريًا"),
                            T("Payment links", "روابط الدفع"),
                        ],
                        T("Start free", "ابدأ مجانًا"),
                    ),
                    _plan(
                        T("Growth", "النمو"),
                        149,
                        T("per month", "شهريًا"),
                        [
                            T("Unlimited invoices", "فواتير غير محدودة"),
                            T("Automatic reminders", "تذكيرات تلقائية"),
                            T("3 team members", "3 أعضاء في الفريق"),
                        ],
                        T("Start trial", "ابدأ التجربة"),
                        highlighted=True,
                    ),
                    _plan(
                        T("Scale", "التوسع"),
                        499,
                        T("per month", "شهريًا"),
                        [
                            T("E-invoicing API", "واجهة برمجة للفوترة الإلكترونية"),
                            T("Unlimited team", "فريق غير محدود"),
                            T("Priority support", "دعم بأولوية"),
                        ],
                        T("Talk to sales", "تحدث مع المبيعات"),
                    ),
                ],
            ),
        ),
        section(
            TestimonialsBlock(
                id=bid(),
                heading=T("Loved by founders", "يحبه المؤسسون"),
                items=[
                    _quote(
                        T(
                            "We cut our average payment time from 41 to 12 days.",
                            "خفّضنا متوسط مدة التحصيل من 41 يومًا إلى 12 يومًا.",
                        ),
                        "Fatima Z.",
                        T("Founder, design studio", "مؤسسة استوديو تصميم"),
                        "w1",
                    ),
                    _quote(
                        T(
                            "Finally an invoicing tool my Saudi clients can read in Arabic.",
                            "أخيرًا أداة فوترة يستطيع عملائي في السعودية قراءتها بالعربية.",
                        ),
                        "Yousef R.",
                        T("Consultant", "مستشار"),
                        "m2",
                    ),
                ],
            ),
            background="muted",
        ),
        section(
            FaqBlock(
                id=bid(),
                heading=T("FAQ", "الأسئلة الشائعة"),
                items=[
                    FaqItem(
                        question=T(
                            "Is it FTA compliant?", "هل هو متوافق مع الهيئة الاتحادية للضرائب؟"
                        ),
                        answer=T(
                            "Yes. Invoices include your TRN, VAT breakdown and Arabic text.",
                            "نعم. تتضمن الفواتير رقمك الضريبي وتفاصيل الضريبة ونصًا عربيًا.",
                        ),
                    ),
                    FaqItem(
                        question=T("Where is my data stored?", "أين تُخزَّن بياناتي؟"),
                        answer=T(
                            "In UAE data centres, encrypted at rest.",
                            "في مراكز بيانات داخل الإمارات، ومشفّرة أثناء التخزين.",
                        ),
                    ),
                ],
            ),
        ),
        section(
            CtaBlock(
                id=bid(),
                heading=T("Send your first invoice today", "أرسل فاتورتك الأولى اليوم"),
                body=T("Free for 14 days, no card needed.", "مجانًا لمدة 14 يومًا، دون بطاقة."),
                button_label=T("Get started", "ابدأ الآن"),
                button_href="/contact",
            ),
            background="primary",
        ),
        section(foot, background="dark", padding="sm"),
    )
    about = page(
        "about",
        T("About", "من نحن"),
        T(f"The team behind {b.name_en}.", f"الفريق وراء {b.ar}."),
        section(
            HeroBlock(
                id=bid(),
                heading=T(
                    "We build for the businesses we grew up with", "نبني للشركات التي نشأنا معها"
                ),
                subheading=T(
                    "A team of 18 in Dubai Internet City.", "فريق من 18 شخصًا في مدينة دبي للإنترنت."
                ),
                image=img(
                    "1519389950473-47ba0277781c",
                    "Team meeting around a table with laptops",
                    "اجتماع فريق حول طاولة مع حواسيب",
                ),
            ),
        ),
        section(
            RichTextBlock(
                id=bid(),
                body=R(
                    "<h2>Our story</h2><p>We started in 2023 after watching family businesses chase payments on WhatsApp. Today thousands of GCC companies send invoices with us.</p><h3>What we believe</h3><ul><li>Arabic is a first-class language, not a translation.</li><li>Small businesses deserve enterprise-grade tools.</li></ul>",
                    "<h2>قصتنا</h2><p>بدأنا في 2023 بعدما رأينا الشركات العائلية تلاحق مستحقاتها عبر واتساب. واليوم ترسل آلاف الشركات الخليجية فواتيرها معنا.</p><h3>ما نؤمن به</h3><ul><li>العربية لغة أساسية وليست مجرد ترجمة.</li><li>الشركات الصغيرة تستحق أدوات بمستوى الشركات الكبرى.</li></ul>",
                ),
            ),
        ),
        section(
            ImageBlock(
                id=bid(),
                image=img(
                    "1460925895917-afdab827c52f",
                    "Laptop showing analytics charts",
                    "حاسوب يعرض رسومًا بيانية",
                ),
                caption=T("Designed and built in Dubai.", "صُمم وبُني في دبي."),
            ),
            background="muted",
        ),
        section(foot, background="dark", padding="sm"),
    )
    contact = page(
        "contact",
        T("Contact", "تواصل معنا"),
        T(f"Talk to the {b.name_en} team.", f"تحدث مع فريق {b.ar}."),
        section(
            HeroBlock(
                id=bid(),
                heading=T("Talk to us", "تحدث معنا"),
                subheading=T(
                    "Questions, demos or partnerships: we reply within a day.",
                    "أسئلة أو عروض توضيحية أو شراكات: نرد خلال يوم.",
                ),
                image=img(
                    "1531297484001-80022131f5a1",
                    "Laptop on a desk in a bright office",
                    "حاسوب على مكتب في مكتب مضيء",
                ),
                layout="split",
            ),
        ),
        section(
            _form(
                T("Tell us about your business.", "أخبرنا عن نشاطك التجاري."),
                T("Send message", "أرسل الرسالة"),
            ),
        ),
        section(_map(b, T("Our office", "مكتبنا")), background="muted"),
        section(foot, background="dark", padding="sm"),
    )
    return BuiltSite(
        theme=Theme(
            primary="#4f46e5",
            accent="#06b6d4",
            background="#ffffff",
            surface="#f5f7ff",
            text="#0f172a",
            font_pair="geometric",
            radius=14,
        ),
        seo=site_seo(
            b,
            T("Invoicing for GCC SMEs", "الفوترة للشركات الصغيرة والمتوسطة في الخليج"),
            unsplash("1551434678-e076c223a692", 1200),
        ),
        glossary=brand_glossary(
            b, ("VAT", "ضريبة القيمة المضافة"), ("TRN", "الرقم الضريبي"), ("Apple Pay", "Apple Pay")
        ),
        pages=[home, about, contact],
        business_type="tech_startup",
    )


# --- 6. Fitness studio -----------------------------------------------------------------------------


def fitness(b: Brand) -> BuiltSite:
    nav = [
        (T("Home", "الرئيسية"), "/"),
        (T("Classes", "الحصص"), "/classes"),
        (T("Join", "اشترك"), "/contact"),
    ]
    foot = footer(b, nav, T("Boutique fitness studio", "استوديو لياقة بدنية"))
    home = page(
        "home",
        T("Home", "الرئيسية"),
        T(
            f"{b.name_en}: strength, HIIT and yoga classes in {b.area_en}.",
            f"{b.ar}: حصص القوة والتمارين المتقطعة واليوغا في {b.area_ar}.",
        ),
        section(
            HeroBlock(
                id=bid(),
                eyebrow=T("First class free", "الحصة الأولى مجانية"),
                heading=T("Stronger every week", "أقوى كل أسبوع"),
                subheading=T(
                    "Small-group strength, HIIT and yoga classes with coaches who know your name.",
                    "حصص جماعية صغيرة للقوة والتمارين المتقطعة واليوغا مع مدربين يعرفونك بالاسم.",
                ),
                cta_label=T("Claim free class", "احصل على حصة مجانية"),
                cta_href="/contact",
                image=img(
                    "1534438327276-14e5300c3a48",
                    "Gym with weights and equipment",
                    "صالة رياضية بأوزان ومعدات",
                ),
                layout="overlay",
            ),
            padding="lg",
        ),
        section(
            FeaturesBlock(
                id=bid(),
                heading=T("Classes", "الحصص"),
                items=[
                    _feature(
                        "dumbbell",
                        T("Strength", "القوة"),
                        T(
                            "Barbell technique in groups of eight.",
                            "تقنيات رفع الأثقال في مجموعات من ثمانية.",
                        ),
                    ),
                    _feature(
                        "zap",
                        T("HIIT", "التمارين المتقطعة"),
                        T("45 minutes, heart-rate tracked.", "45 دقيقة مع تتبع نبض القلب."),
                    ),
                    _feature(
                        "heart",
                        T("Yoga & mobility", "اليوغا والمرونة"),
                        T("Recover, stretch and breathe.", "استشفاء وتمدد وتنفس."),
                    ),
                ],
            ),
            background="muted",
        ),
        section(
            PricingBlock(
                id=bid(),
                heading=T("Memberships", "العضويات"),
                plans=[
                    _plan(
                        T("8 classes", "8 حصص"),
                        480,
                        T("per month", "شهريًا"),
                        [
                            T("Any class type", "أي نوع من الحصص"),
                            T("Book in the app", "الحجز عبر التطبيق"),
                        ],
                        T("Join", "اشترك"),
                    ),
                    _plan(
                        T("Unlimited", "غير محدود"),
                        750,
                        T("per month", "شهريًا"),
                        [
                            T("Unlimited classes", "حصص غير محدودة"),
                            T("Monthly body scan", "فحص جسم شهري"),
                            T("Towel service", "خدمة المناشف"),
                        ],
                        T("Join", "اشترك"),
                        highlighted=True,
                    ),
                    _plan(
                        T("Personal training", "تدريب شخصي"),
                        300,
                        T("per session", "للجلسة"),
                        [T("1:1 coaching", "تدريب فردي"), T("Nutrition plan", "خطة تغذية")],
                        T("Enquire", "استفسر"),
                    ),
                ],
            ),
        ),
        section(
            TestimonialsBlock(
                id=bid(),
                heading=T("Member stories", "قصص الأعضاء"),
                items=[
                    _quote(
                        T(
                            "Down 9 kg and deadlifting my bodyweight after six months.",
                            "خسرت 9 كيلوغرامات وأرفع وزن جسمي بعد ستة أشهر.",
                        ),
                        "Hessa M.",
                        T("Member since 2024", "عضوة منذ 2024"),
                        "w2",
                    ),
                    _quote(
                        T(
                            "The 6 am HIIT class is the best start to my day.",
                            "حصة التمارين المتقطعة في السادسة صباحًا أفضل بداية ليومي.",
                        ),
                        "Ahmed T.",
                        T("Member", "عضو"),
                        "m1",
                    ),
                ],
            ),
            background="muted",
        ),
        section(
            hours(
                T("Studio hours", "ساعات الاستوديو"),
                week("06:00", "22:00", friday=("08:00", "20:00")),
            ),
        ),
        section(foot, background="dark", padding="sm"),
    )
    classes = page(
        "classes",
        T("Classes", "الحصص"),
        T("Weekly class timetable.", "جدول الحصص الأسبوعي."),
        section(
            HeroBlock(
                id=bid(),
                heading=T("Weekly timetable", "الجدول الأسبوعي"),
                subheading=T(
                    "Book up to 7 days ahead in the app.",
                    "احجز قبل سبعة أيام كحد أقصى عبر التطبيق.",
                ),
                image=img(
                    "1518611012118-696072aa579a",
                    "Group fitness class stretching",
                    "حصة لياقة جماعية تمارين تمدد",
                ),
                layout="split",
            ),
        ),
        section(
            RichTextBlock(
                id=bid(),
                body=R(
                    "<h2>Mornings</h2><ul><li><strong>06:00</strong> HIIT</li><li><strong>07:15</strong> Strength</li></ul><h2>Evenings</h2><ul><li><strong>18:30</strong> Strength</li><li><strong>19:45</strong> Yoga &amp; mobility</li></ul>",
                    "<h2>الفترة الصباحية</h2><ul><li><strong>06:00</strong> تمارين متقطعة</li><li><strong>07:15</strong> القوة</li></ul><h2>الفترة المسائية</h2><ul><li><strong>18:30</strong> القوة</li><li><strong>19:45</strong> اليوغا والمرونة</li></ul>",
                ),
            ),
        ),
        section(
            ImageBlock(
                id=bid(),
                image=img(
                    "1571019613454-1cb2f99b2d8b", "Coach guiding a member", "مدرب يوجّه أحد الأعضاء"
                ),
                caption=T(
                    "Coaches correct your form in every class.", "يصحح المدربون أداءك في كل حصة."
                ),
            ),
            background="muted",
        ),
        section(
            FaqBlock(
                id=bid(),
                heading=T("Before your first class", "قبل حصتك الأولى"),
                items=[
                    FaqItem(
                        question=T("Do I need experience?", "هل أحتاج إلى خبرة سابقة؟"),
                        answer=T(
                            "No. Every class has beginner options.",
                            "لا. كل حصة فيها خيارات للمبتدئين.",
                        ),
                    ),
                    FaqItem(
                        question=T("Are there ladies-only classes?", "هل توجد حصص للسيدات فقط؟"),
                        answer=T(
                            "Yes, every day at 10:00 and 17:00.",
                            "نعم، يوميًا في العاشرة صباحًا والخامسة مساءً.",
                        ),
                    ),
                ],
            ),
        ),
        section(foot, background="dark", padding="sm"),
    )
    contact = page(
        "contact",
        T("Join", "اشترك"),
        T(f"Book your free class at {b.name_en}.", f"احجز حصتك المجانية في {b.ar}."),
        section(
            HeroBlock(
                id=bid(),
                heading=T("Your first class is on us", "حصتك الأولى علينا"),
                subheading=T(
                    "Tell us your goal and we'll pick the right first class.",
                    "أخبرنا بهدفك وسنختار لك الحصة الأولى المناسبة.",
                ),
                image=img(
                    "1517836357463-d25dfeac3438",
                    "Athlete training with a barbell",
                    "رياضي يتدرب بالبار",
                ),
                layout="split",
            ),
        ),
        section(
            _form(
                T("We'll reply within a few hours.", "سنرد خلال ساعات قليلة."),
                T("Claim free class", "احصل على حصتك المجانية"),
            ),
        ),
        section(_map(b, T("Find the studio", "موقع الاستوديو")), background="muted"),
        section(foot, background="dark", padding="sm"),
    )
    return BuiltSite(
        theme=Theme(
            primary="#15803d",
            accent="#facc15",
            background="#ffffff",
            surface="#f1f5f2",
            text="#111a14",
            font_pair="friendly",
            radius=8,
        ),
        seo=site_seo(
            b,
            T("Boutique fitness studio", "استوديو لياقة بدنية"),
            unsplash("1534438327276-14e5300c3a48", 1200),
        ),
        glossary=brand_glossary(b, ("HIIT", "التمارين المتقطعة عالية الشدة")),
        pages=[home, classes, contact],
        business_type="fitness",
    )


# --- registry --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class TemplateInfo:
    id: str
    name: LocalizedText
    description: LocalizedText
    preview_image: str
    build: Callable[[Brand], BuiltSite]
    keywords: tuple[str, ...]
    sample: Brand


TEMPLATES: dict[str, TemplateInfo] = {
    t.id: t
    for t in (
        TemplateInfo(
            "restaurant",
            T("Restaurant", "مطعم"),
            T(
                "Menu, set menus, opening hours and table bookings.",
                "قائمة الطعام والقوائم الثابتة وساعات العمل وحجز الطاولات.",
            ),
            unsplash("1517248135467-4c7edcad34c4", 800),
            restaurant,
            ("restaurant", "cafe", "café", "food", "kitchen", "bakery", "grill", "مطعم", "مقهى"),
            Brand("Saffron Table", "مائدة الزعفران", "JLT", "أبراج بحيرات جميرا"),
        ),
        TemplateInfo(
            "dental",
            T("Dental clinic", "عيادة أسنان"),
            T(
                "Treatments, transparent prices, FAQ and appointment requests.",
                "العلاجات والأسعار الواضحة والأسئلة الشائعة وطلب المواعيد.",
            ),
            unsplash("1629909613654-28e377c37b09", 800),
            dental,
            ("dental", "dentist", "clinic", "teeth", "orthodont", "medical", "أسنان", "عيادة"),
            Brand(
                "Marina Smiles Dental", "مارينا سمايلز لطب الأسنان", "Dubai Marina", "دبي مارينا"
            ),
        ),
        TemplateInfo(
            "real_estate",
            T("Real-estate agency", "وكالة عقارية"),
            T(
                "Listings, services, valuations and call-back requests.",
                "العقارات والخدمات والتقييمات وطلبات الاتصال.",
            ),
            unsplash("1512453979798-5ea266f8880c", 800),
            real_estate,
            ("real estate", "property", "broker", "realty", "villa", "apartment", "عقار", "عقارات"),
            Brand("Palm Crest Realty", "بالم كرست العقارية", "Business Bay", "الخليج التجاري"),
        ),
        TemplateInfo(
            "beauty_salon",
            T("Beauty salon", "صالون تجميل"),
            T(
                "Services, packages, gallery and bookings.",
                "الخدمات والباقات ومعرض الأعمال والحجوزات.",
            ),
            unsplash("1560066984-138dadb4c035", 800),
            salon,
            ("salon", "beauty", "spa", "hair", "nails", "bridal", "صالون", "تجميل", "سبا"),
            Brand("Velvet Rose Salon", "صالون فيلفت روز", "Jumeirah", "جميرا"),
        ),
        TemplateInfo(
            "tech_startup",
            T("Tech startup", "شركة تقنية ناشئة"),
            T(
                "Product features, pricing plans, FAQ and an about page.",
                "مزايا المنتج وخطط الأسعار والأسئلة الشائعة وصفحة من نحن.",
            ),
            unsplash("1551434678-e076c223a692", 800),
            tech_startup,
            ("startup", "software", "saas", "app", "tech", "platform", "fintech", "تقنية", "تطبيق"),
            Brand("Fatoora", "فاتورة", "Dubai Internet City", "مدينة دبي للإنترنت"),
        ),
        TemplateInfo(
            "fitness",
            T("Fitness studio", "استوديو لياقة"),
            T(
                "Classes, memberships, timetable and free-class sign-ups.",
                "الحصص والعضويات والجدول والتسجيل في حصة مجانية.",
            ),
            unsplash("1534438327276-14e5300c3a48", 800),
            fitness,
            ("gym", "fitness", "yoga", "crossfit", "pilates", "training", "لياقة", "نادي", "رياضة"),
            Brand("Pulse Lab", "بلس لاب", "Al Quoz", "القوز"),
        ),
    )
}


def build_site(template_id: str, brand: Brand) -> BuiltSite:
    info = TEMPLATES.get(template_id)
    if info is None:
        raise NotFound("Template")
    return info.build(brand)


def closest_template(business_type: str | None, description: str = "") -> str:
    """Keyword match on the business type and description; restaurant is the default."""
    if business_type in TEMPLATES:
        return business_type
    haystack = f"{business_type or ''} {description}".lower()
    best, score = "restaurant", 0
    for info in TEMPLATES.values():
        hits = sum(1 for word in info.keywords if word in haystack)
        if hits > score:
            best, score = info.id, hits
    return best


def blank_site(brand: Brand) -> BuiltSite:
    home = page(
        "home",
        T("Home", "الرئيسية"),
        T(brand.name_en, brand.ar),
        section(HeroBlock(id=bid(), heading=T(brand.name_en, brand.name_ar or "")), padding="lg"),
        section(
            footer(
                brand, [(T("Home", "الرئيسية"), "/")], T("Made with Safha", "صُنع باستخدام صفحة")
            ),
            background="dark",
            padding="sm",
        ),
    )
    return BuiltSite(
        theme=Theme(),
        seo=site_seo(brand, T(brand.name_en, brand.name_ar or "")),
        glossary=brand_glossary(brand),
        pages=[home],
    )
