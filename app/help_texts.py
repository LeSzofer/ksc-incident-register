"""Wyjaśnienia pól pokazywane po najechaniu na ikonkę (i) (moduł 6a+, prośba autora 05.12.2026).

Źródło treści: KSC-notatki/OBJASNIENIA-PRZEPISOW.md – przepisy sprawdzone z tekstem ujednoliconym
UKSC (stan 9.11.2026) i pozostałymi źródłami. Normy ISO nie cytujemy (licencja PKN) – tylko numery.
Jeden słownik = jedno miejsce do poprawek; klucz używa makro `info(...)` w szablonach.
"""

HELP = {
    # --- dane o firmie (art. 7 ust. 2 UKSC – wykaz podmiotów) ---
    "registry_number": (
        "Numer z rejestru, w którym podmiot jest wpisany – np. KRS dla spółki. "
        "Wymagany we wczesnym ostrzeżeniu jako część danych podmiotu (art. 12 ust. 1 pkt 1 UKSC)."
    ),
    "regon": "Numer z rejestru GUS (art. 7 ust. 2 pkt 7 UKSC). Aplikacja sprawdza sumę kontrolną.",
    "regulated_activity_number": (
        "Tylko gdy działalność wymaga wpisu do rejestru działalności regulowanej "
        "(art. 7 ust. 2 pkt 8 UKSC). Jeśli takiego wpisu nie ma – zostaw puste."
    ),
    "correspondence_address": (
        "Adres do korespondencji, jeśli inny niż siedziba (art. 7 ust. 2 pkt 3)."
    ),
    "e_delivery_address": (
        "Adres do e-Doręczeń – tylko jeżeli podmiot jest wpisany do bazy adresów "
        "elektronicznych (art. 7 ust. 2 pkt 4)."
    ),
    "email": "Ogólny adres e-mail podmiotu (art. 7 ust. 2 pkt 5).",
    "phone": "Numer telefonu przyporządkowany do wykonywanej działalności (art. 7 ust. 2 pkt 12).",
    "entity_type": (
        "Decyduje o raportach i terminach. Kluczowy: duży podmiot z załącznika nr 1 (albo z listy "
        "„niezależnie od wielkości”, np. podmiot krytyczny). Ważny: średni z załącznika nr 1, "
        "średni lub większy z załącznika nr 2 (art. 5 UKSC). Uwaga: średnia firma z załącznika "
        "nr 1 jest ważna, nie kluczowa. Podmiot ważny publiczny – tylko zgłoszenie 72 h "
        "(art. 12c); dostawca usług zaufania – zgłoszenie w 24 h (art. 11 ust. 1a)."
    ),
    "sector_choice": (
        "Skąd: ustawa o krajowym systemie cyberbezpieczeństwa (t.j. Dz. U. z 2026 r. poz. 20 "
        "ze zm.), art. 7 ust. 2 pkt 2 – wykaz zawiera „sektor, podsektor i rodzaj lub rodzaje "
        "podmiotu, zgodnie z załącznikiem nr 1 lub 2 do ustawy”. Sektor = kolumna I, "
        "podsektor = kolumna II załącznika nr 1 („Sektory kluczowe”) albo nr 2 („Sektory "
        "ważne”). Numer załącznika aplikacja ustala sama."
    ),
    "entity_kind": (
        "Skąd: ustawa o krajowym systemie cyberbezpieczeństwa (t.j. Dz. U. z 2026 r. poz. 20 "
        "ze zm.), art. 7 ust. 2 pkt 2 → załącznik nr 1 albo nr 2 do ustawy, kolumna III "
        "„Rodzaj podmiotu” – w wierszu wybranego podsektora. Przepisz pasujący opis (można "
        "kilka – „rodzaj lub rodzaje”). Przykład: zał. nr 1, kol. I „Energia”, kol. II "
        "„Energia elektryczna”, kol. III: „Przedsiębiorstwo energetyczne, o którym mowa "
        "w art. 3 pkt 25 ustawy z dnia 10 kwietnia 1997 r. – Prawo energetyczne, posiadające "
        "koncesję na wykonywanie działalności gospodarczej w zakresie dystrybucji energii "
        "elektrycznej”."
    ),
    "size_category": (
        "Wg rozporządzenia 651/2014: mikro < 10 osób i ≤ 2 mln EUR; mały < 50 osób i ≤ 10 mln EUR; "
        "średni < 250 osób i obrót ≤ 50 mln EUR lub suma bilansowa ≤ 43 mln EUR. Wlicza się "
        "przedsiębiorstwa partnerskie i powiązane (art. 7 ust. 2 pkt 13 UKSC)."
    ),
    "is_critical_entity": (
        "Podmiot krytyczny w rozumieniu ustawy o zarządzaniu kryzysowym jest kluczowy niezależnie "
        "od wielkości (art. 5 ust. 1 pkt 4 lit. c UKSC); ma też osobny tor zgłoszeń "
        "(art. 6zv u.z.k.)."
    ),
    "competent_csirt": (
        "Do kogo dziś idą zgłoszenia. Do komunikatu o zdolności CSIRT sektorowego – CSIRT MON, "
        "NASK albo GOV (art. 44 noweli, Dz. U. 2026 poz. 252; nie dotyczy sektora, w którym zespół "
        "sektorowy powołano przed 2025 r. – ust. 3). Podmioty kluczowe i ważne co do "
        "zasady – CSIRT NASK (art. 26 ust. 6 pkt 1 lit. j); wyjątki (ust. 5 i 7) to m.in. "
        "wojsko – MON, systemy z wykazu z art. 6r u.z.k. – GOV."
    ),
    "dpo": (
        "Inspektor ochrony danych albo inny punkt kontaktowy – jego dane trafiają do zgłoszenia "
        "naruszenia ochrony danych do Prezesa UODO (RODO art. 33 ust. 3 lit. b)."
    ),
    # --- incydent ---
    "detected_at": (
        "Od tej chwili (co do minuty) liczą się terminy incydentu poważnego: wczesne ostrzeżenie "
        "24 h, zgłoszenie 72 h (art. 11 ust. 1 pkt 4 i 4a UKSC). Weekend nic nie zmienia."
    ),
    "occurred_at": (
        "Kiedy incydent się zaczął, jeśli wiadomo – wchodzi do wczesnego ostrzeżenia "
        "(art. 12 ust. 1 pkt 4). Nie może być później niż wykrycie."
    ),
    "detected_change_reason": (
        "Zmiana momentu wykrycia przesuwa terminy ustawowe, więc wymaga powodu (trafia do "
        "dziennika zmian) i jest możliwa tylko, dopóki nic nie poszło do CSIRT."
    ),
    "owner": "Osoba prowadząca incydent. Zmienia ją Kierownik albo obecny opiekun.",
    "next_deadline": (
        "Najwcześniejszy termin raportu, który nie został przekazany. Przy incydencie jeszcze "
        "niesklasyfikowanym – termin, który obowiązywałby, gdyby okazał się poważny."
    ),
    # --- klasyfikacja (art. 11 ust. 4 UKSC) ---
    "classification": (
        "Progi według tych 4 kryteriów określa rozporządzenie Rady Ministrów "
        "(art. 11 ust. 4 UKSC). Do wydania nowego obowiązuje rozporządzenie z 31.10.2018 r. "
        "(Dz. U. poz. 2180) – "
        "najdłużej 12 miesięcy od wejścia noweli w życie (art. 32 pkt 1 noweli); nie obejmuje "
        "sektorów dodanych w 2026 r. Ocenę i uzasadnienie wpisuje zespół."
    ),
    "affected_users": (
        "Liczba użytkowników, których dotyczy zakłócenie usługi (art. 11 ust. 4 pkt 1)."
    ),
    "impact_duration": "Czas oddziaływania incydentu na usługę, w minutach (art. 11 ust. 4 pkt 2).",
    "geographic_scope": (
        "Zasięg geograficzny obszaru, którego dotyczy incydent (art. 11 ust. 4 pkt 3)."
    ),
    "sector_factors": (
        "Inne czynniki charakterystyczne dla sektora lub podsektora (art. 11 ust. 4 pkt 4)."
    ),
    "is_serious": (
        "Incydent poważny: powoduje lub może spowodować poważne obniżenie jakości lub przerwanie "
        "usługi, straty finansowe albo poważną szkodę u innych (art. 2 pkt 7 UKSC). "
        "„Tak” → powstają raporty do CSIRT z terminami."
    ),
    # --- statusy ---
    "backward": (
        "Cofnięcie do analizy (np. nowe informacje, reklasyfikacja) – powód trafia do historii."
    ),
    "lessons_learned": (
        "Wnioski po incydencie – wymagane przy zamknięciu (PN-EN ISO/IEC 27001 zał. A 5.27). "
        "Zamknięty incydent jest tylko do odczytu."
    ),
    "rejection_reason": "Dlaczego to fałszywy alarm – incydent zostaje w rejestrze jako odrzucony.",
    "csirt_notice": (
        "Raport już poszedł do CSIRT, a ustawa nie przewiduje „wycofania” – fałszywy alarm "
        "przekazuje się jako uzupełnienie z wyjaśnieniem (art. 12 ust. 5 UKSC)."
    ),
    # --- raporty ---
    "submitted": (
        "Raporty przekazuje się systemem teleinformatycznym z art. 46 ust. 1 UKSC "
        "(art. 11 ust. 2), "
        "nie z tej aplikacji. Tu zapisujesz datę i numer referencyjny z tamtego systemu. "
        "Oznacza tylko osoba zweryfikowana przez Kierownika."
    ),
    # --- konta ---
    "contact_data": (
        "Imię, nazwisko, telefon i e-mail służbowy – trafiają do raportów jako dane osoby "
        "zgłaszającej i osoby do wyjaśnień (art. 12 ust. 1 pkt 2–3 UKSC). Zmiana kasuje "
        "potwierdzenie Kierownika."
    ),
    "verification": (
        "Kierownik potwierdza PIN-em, że dane kontaktowe są prawdziwe. Niezweryfikowana osoba "
        "nie może być osobą zgłaszającą ani oznaczyć raportu jako przekazanego."
    ),
}

# Nazwa pola do opisu ikonki (i) dla czytnika ekranu: „Wyjaśnienie: …”
HELP_NAMES = {
    "registry_number": "numer z właściwego rejestru",
    "regon": "REGON",
    "regulated_activity_number": "numer wpisu do rejestru działalności regulowanej",
    "correspondence_address": "adres do korespondencji",
    "e_delivery_address": "adres do doręczeń elektronicznych",
    "email": "adres e-mail podmiotu",
    "phone": "telefon podmiotu",
    "entity_type": "typ podmiotu",
    "sector_choice": "sektor i podsektor",
    "entity_kind": "rodzaj podmiotu",
    "size_category": "wielkość podmiotu",
    "is_critical_entity": "podmiot krytyczny",
    "competent_csirt": "właściwy CSIRT",
    "dpo": "inspektor ochrony danych",
    "detected_at": "moment wykrycia",
    "occurred_at": "moment wystąpienia",
    "detected_change_reason": "powód zmiany momentu wykrycia",
    "owner": "opiekun",
    "next_deadline": "najbliższy termin",
    "classification": "klasyfikacja",
    "affected_users": "liczba użytkowników",
    "impact_duration": "czas trwania wpływu",
    "geographic_scope": "zasięg geograficzny",
    "sector_factors": "czynniki sektorowe",
    "is_serious": "incydent poważny",
    "backward": "powód cofnięcia",
    "lessons_learned": "wnioski po incydencie",
    "rejection_reason": "uzasadnienie odrzucenia",
    "csirt_notice": "informacja przekazana CSIRT",
    "submitted": "przekazanie raportu",
    "contact_data": "dane kontaktowe",
    "verification": "weryfikacja użytkownika",
}
