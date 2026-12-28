# Plan projektu – KSC Incident Register

Dokument roboczy: zakres, wymagania, model danych, architektura. Będzie podstawą rozdziałów dokumentacji technicznej (PDF).

## 1. Cel i zakres

**Cel:** aplikacja webowa wspierająca podmiot kluczowy lub ważny w obsłudze incydentów i dotrzymaniu terminów zgłoszeń z art. 11 ust. 1 pkt 4–4c UKSC.

**Model wdrożenia:** aplikacja uniwersalna – dla dowolnego podmiotu kluczowego lub ważnego. **Jedna instalacja = jeden podmiot** (każdy podmiot uruchamia własną kopię przez `docker compose`; dane podmiotów są fizycznie rozdzielone). Świeża instalacja jest pusta – zawiera tylko konto administratora utworzone poleceniem przy instalacji.

**Dane demonstracyjne (fikcyjne):** *EnergoSieć Testowa sp. z o.o.* – operator systemu dystrybucyjnego energii elektrycznej, podmiot kluczowy (sektor energii, zał. nr 1 do UKSC). Ładowane osobnym poleceniem, tylko na potrzeby prezentacji i testów – nie są częścią czystej instalacji.

**Kolejność uruchomienia u podmiotu:**
1. Informatyk instaluje aplikację i poleceniem tworzy konto **Administratora**.
2. Administrator wpisuje podstawowe dane podmiotu (nazwa, adres, NIP) i zakłada konta użytkowników z danymi wymaganymi do raportowania (imię, nazwisko, telefon służbowy, e-mail służbowy – art. 12 ust. 1 pkt 2–3 UKSC) i rolą.
3. **Kierownik** uzupełnia dane podmiotu potrzebne do raportowania (m.in. numer z właściwego rejestru, siedziba, typ podmiotu, sektor, właściwy CSIRT – art. 12 ust. 1 pkt 1 UKSC) i potwierdza swoim PIN-em poprawność danych swoich oraz każdego pracownika.

**Założenie zakresu:** zakres funkcji wyprowadzono z tytułu tematu i z przepisów UKSC, bo zapis „oczekiwanego rezultatu” w wykazie tematów nie jest jednoznaczny. Jeśli prowadzący go doprecyzuje, zakres zostanie dopasowany.

**Poza zakresem:**
- Aplikacja nie przekazuje raportów do systemu teleinformatycznego z art. 46 ust. 1 UKSC. Ustawa wymaga przekazania raportów tym systemem (art. 11 ust. 2), więc aplikacja przygotowuje raport, a użytkownik oznacza go jako przekazany i wpisuje numer referencyjny.
- Aplikacja nie zawiera progów sektorowych z rozporządzenia wydanego na podstawie art. 11 ust. 4. Wskazuje akt, w którym są progi dla sektora podmiotu; ocenę według kryteriów z art. 11 ust. 4 pkt 1–4 wpisuje zespół.

## 2. Podstawa prawna i normatywna

Stan prawny na 9.11.2026 r.

| Akt | Publikator | Wykorzystane przepisy |
|---|---|---|
| Ustawa z 5.07.2018 r. o krajowym systemie cyberbezpieczeństwa | t.j. Dz. U. z 2026 r. poz. 20, z późn. zm. (poz. 252, 815, 1003, 1206) | art. 2 pkt 5–7, 10; art. 10 ust. 4, 6; art. 11 ust. 1 pkt 1–5, ust. 1a, 2, 2b, 4; art. 12; art. 12a–12c; art. 73 |
| Ustawa z 23.01.2026 r. o zmianie UKSC (NIS2) | Dz. U. z 2026 r. poz. 252 | art. 23, art. 32 pkt 1, art. 44, art. 49 (przepisy przejściowe) |
| Ustawa z 29.05.2026 r. o zmianie ustawy o zarządzaniu kryzysowym (CER) | Dz. U. z 2026 r. poz. 815 | art. 6zv ust. 1 i 2 ustawy o zarządzaniu kryzysowym (moduł opcjonalny) |
| Dyrektywa (UE) 2022/2555 (NIS2) | Dz. Urz. UE L 333 z 27.12.2022, str. 80 | art. 23 (do weryfikacji w EUR-Lex) |
| PN-EN ISO/IEC 27001:2023-08 | PKN | zał. A: 5.24, 5.25, 5.26, 5.27, 5.28, 6.8 |

Do pozyskania: rozporządzenie RM w sprawie progów uznania incydentu za poważny (art. 11 ust. 4 UKSC; art. 32 pkt 1 noweli).

## 3. Reguły terminów (silnik deadline'ów)

T_wykr – moment wykrycia incydentu, T_zgł – moment przekazania zgłoszenia z pkt 4a, T_zak – zakończenie obsługi.

| Raport | Termin | Podstawa | Uwagi |
|---|---|---|---|
| Wczesne ostrzeżenie | T_wykr + 24 h | art. 11 ust. 1 pkt 4 | nie dotyczy podmiotu ważnego będącego podmiotem publicznym (art. 12c) |
| Zgłoszenie incydentu poważnego | T_wykr + 72 h | art. 11 ust. 1 pkt 4a | dostawca usług zaufania: T_wykr + 24 h (art. 11 ust. 1a) |
| Sprawozdanie okresowe | termin z wniosku CSIRT | art. 11 ust. 1 pkt 4b | uruchamiane ręcznie |
| Sprawozdanie końcowe | T_zgł + 1 miesiąc | art. 11 ust. 1 pkt 4c | gdy obsługa trwa → sprawozdanie z postępu w tym terminie (art. 12b ust. 1), a końcowe: T_zak + 1 miesiąc (art. 12b ust. 2) |
| *Opcja CER:* zgłoszenie incydentu istotnego | T_wyst lub T_wykr + 24 h | art. 6zv ust. 1 pkt 4 u.z.k. | tylko gdy podmiot jest podmiotem krytycznym |
| *Opcja CER:* sprawozdanie | T_wyst + 30 dni | art. 6zv ust. 1 pkt 7 u.z.k. | |

Decyzje techniczne:
- Czas przechowywany w UTC, wyświetlany w strefie Europe/Warsaw.
- „Miesiąc” liczony kalendarzowo (`dateutil.relativedelta`). Zasadę liczenia terminów miesięcznych sprawdzić w źródle (KC) przed opisaniem w dokumentacji.
- Progi ostrzeżeń: termin „zbliżający się” przy < 25% pozostałego czasu, „przekroczony” po upływie.

## 4. Wymagania funkcjonalne

| ID | Wymaganie | Priorytet |
|---|---|---|
| FR-01 | Rejestr incydentów: dodawanie, edycja, lista z filtrowaniem, numer `INC-RRRR-NNNN` | MUST |
| FR-02 | Profil podmiotu (jeden na instalację). Administrator: nazwa, adres, NIP. Kierownik: numer z właściwego rejestru, siedziba, typ (kluczowy / ważny / ważny publiczny / dostawca usług zaufania), sektor/podsektor, flaga „podmiot krytyczny”, właściwy CSIRT | MUST |
| FR-03 | Klasyfikacja: incydent / incydent poważny wg kryteriów art. 11 ust. 4 pkt 1–4; oznaczenie incydentu krytycznego nadanego przez CSIRT (art. 2 pkt 6) | MUST |
| FR-04 | Silnik terminów wg sekcji 3, przeliczany przy każdej zmianie danych | MUST |
| FR-05 | Statusy obsługi zgodne z art. 2 pkt 10 i maszyna stanów z sekcji 4.1 (w tym cofnięcia i fałszywy alarm), z kontrolą dozwolonych przejść | MUST |
| FR-06 | Statusy raportów: `WYMAGANY → SZKIC → PRZEKAZANY` (+ `PO_TERMINIE`, `NIE_DOTYCZY`), z datą i numerem referencyjnym przekazania; przekazany raport jest niezmienny | MUST |
| FR-06a | Uzupełnienie przekazanego raportu (art. 12 ust. 5) jako osobny raport typu `UZUPEŁNIENIE`, powiązany z raportem pierwotnym, z własnym statusem, datą przekazania i PDF | MUST |
| FR-07 | Szablony raportów z polami z art. 12 ust. 1, art. 12 ust. 3, art. 12a, art. 12b; walidacja kompletności przed oznaczeniem „przekazany” | MUST |
| FR-08 | Eksport raportu do PDF | MUST |
| FR-09 | Pulpit terminów: najbliższe i przekroczone terminy | MUST |
| FR-10 | Dziennik zmian (audit log) incydentów i raportów – kto, kiedy, co (art. 10 ust. 4 i 6) | MUST |
| FR-11 | Oznaczanie informacji stanowiących tajemnicę prawnie chronioną (art. 12 ust. 8) – widoczne w PDF | SHOULD |
| FR-12 | Zadanie „poinformuj użytkowników usług” dla incydentu poważnego (art. 11 ust. 2b) | SHOULD |
| FR-13 | Logowanie i role: **Administrator** (tylko konta użytkowników i podstawowe dane podmiotu, bez wglądu w incydenty, notatki i raporty), **Kierownik** (wgląd we wszystko, modyfikacje, weryfikacja użytkowników), **Pracownik** (rejestracja i obsługa incydentów, raporty, osoba kontaktowa dla CSIRT). Po 5 nieudanych próbach blokada konta na 30 min (wcześniej odblokowuje Kierownik). Sesja: 1 h bezczynności + 5 min na potwierdzenie | MUST |
| FR-14 | Eksport rejestru do CSV | COULD |
| FR-15 | Moduł CER – drugi tor terminów dla podmiotu krytycznego | COULD |
| FR-16 | Czysta instalacja: pusta baza, pierwsze konto Administratora tworzone poleceniem (bez domyślnego hasła w kodzie i konfiguracji) | MUST |
| FR-17 | Weryfikacja użytkowników: Kierownik potwierdza osobnym PIN-em (6 cyfr, hash argon2, ustawiany przy pierwszym logowaniu; po 5 błędnych próbach blokada, reset przez Administratora wymusza ustawienie nowego PIN-u przez Kierownika) poprawność danych swoich i każdego pracownika; zmiana danych kontaktowych kasuje potwierdzenie. Użytkownik niezweryfikowany pracuje z incydentami, ale nie może być osobą zgłaszającą / do wyjaśnień ani oznaczyć raportu jako przekazany | MUST |
| FR-18 | Notatki do zgłoszeń: krótkie notatki przypisane do incydentu (rodzaje: wysłane do CSIRT, zbieranie informacji, wewnętrzna / przekazanie sprawy), panel notatek z odnośnikiem do zgłoszenia | SHOULD |
| FR-19 | Dane demonstracyjne (fikcyjny podmiot i 2–3 incydenty) ładowane osobnym poleceniem | SHOULD |

### 4.1. Maszyna stanów obsługi incydentu

```
Ścieżka główna:  ZAREJESTROWANY → ANALIZA → SKLASYFIKOWANY → OBSŁUGA → ZAMKNIĘTY
Cofnięcia:       SKLASYFIKOWANY → ANALIZA,  OBSŁUGA → ANALIZA
Fałszywy alarm:  ZAREJESTROWANY | ANALIZA | SKLASYFIKOWANY → ODRZUCONY
Statusy końcowe: ZAMKNIĘTY, ODRZUCONY
```

Przejścia do przodu:

| Z | Do | Warunek |
|---|---|---|
| ZAREJESTROWANY | ANALIZA | – |
| ANALIZA | SKLASYFIKOWANY | zapisana ocena klasyfikacji (ClassificationAssessment) |
| SKLASYFIKOWANY | OBSŁUGA | – |
| OBSŁUGA | ZAMKNIĘTY | wypełnione pole „wnioski po incydencie” (PN-EN ISO/IEC 27001:2023 zał. A 5.27); ustawia `closed_at` (T_zak) |

Przejścia wstecz (obowiązkowy komentarz, wpis w dzienniku zmian):

| Z | Do | Skutek |
|---|---|---|
| OBSŁUGA | ANALIZA | nowe informacje zmieniają obraz incydentu; po ponownej analizie incydent przechodzi znów przez SKLASYFIKOWANY |
| SKLASYFIKOWANY | ANALIZA | reklasyfikacja. Obniżenie klasy (poważny → zwykły): raporty niewysłane → `NIE_DOTYCZY`. Podniesienie klasy: terminy dalej liczone od T_wykr, więc mogą być od razu przekroczone |

Ponowne otwarcie zamkniętego incydentu (ZAMKNIĘTY → OBSŁUGA) **nie jest dozwolone** – nawrót (np. reinfekcja) rejestruje się jako nowy incydent z powiązaniem do poprzedniego.

Fałszywy alarm – status końcowy `ODRZUCONY`:
- dozwolony z: ZAREJESTROWANY, ANALIZA, SKLASYFIKOWANY;
- wymaga uzasadnienia;
- incydent zostaje w rejestrze (bez usuwania), raporty niewysłane → `NIE_DOTYCZY`;
- jeśli którykolwiek raport ma status `PRZEKAZANY`, aplikacja wymaga odnotowania informacji przekazanej CSIRT (data, treść, numer referencyjny).
- **Do weryfikacji przez autora:** czy UKSC przewiduje formalne „wycofanie” zgłoszenia, czy właściwą drogą jest uzupełnienie z art. 12 ust. 5.

## 5. Wymagania niefunkcjonalne i bezpieczeństwa

| ID | Wymaganie |
|---|---|
| NFR-01 | Uruchomienie jednym poleceniem `docker compose up` na czystym środowisku w czasie < 15 min |
| NFR-02 | Konfiguracja wyłącznie przez zmienne środowiskowe; `.env.example` w repo, `.env` w `.gitignore` |
| NFR-03 | Walidacja wszystkich danych wejściowych (Pydantic); błędne dane → czytelny komunikat, bez awarii |
| NFR-04 | Hasła użytkowników haszowane (argon2); brak zaszytych haseł i kluczy |
| NFR-05 | Ochrona formularzy przed CSRF; nagłówki bezpieczeństwa HTTP |
| NFR-06 | Zapytania do bazy wyłącznie przez ORM (brak sklejania SQL) |
| NFR-07 | Skan zależności `pip-audit` bez podatności krytycznych; wynik w dokumentacji |
| NFR-08 | Testy automatyczne (pytest) uruchamiane w CI; lint `ruff` |
| NFR-09 | Wyłącznie fikcyjne dane testowe |

## 6. Model danych (wstępny)

- **Entity** – podmiot (dokładnie jeden rekord na instalację). Część Administratora: nazwa, adres, NIP. Część Kierownika: numer z właściwego rejestru, siedziba, typ, sektor/podsektor, `is_critical_entity`, właściwy CSIRT.
- **User** – login, hash hasła (argon2), rola (ADMIN / KIEROWNIK / PRACOWNIK); dane kontaktowe do raportów (art. 12 ust. 1 pkt 2–3): imię, nazwisko, telefon służbowy, e-mail służbowy; licznik nieudanych logowań, `locked_until`; weryfikacja: `verified_at`, `verified_by_id` (kasowane przy zmianie danych kontaktowych); dla Kierownika hash PIN-u (argon2). Osoby zgłaszające i do wyjaśnień w raportach = zweryfikowani użytkownicy (zastępuje osobną encję Contact).
- **Csirt** – słownik CSIRT (MON, NASK, GOV, sektorowe) do wyboru w profilu podmiotu.
- **Note** – notatka do incydentu: rodzaj, treść, autor, znacznik czasu.
- **Incident** – numer, tytuł, opis, `occurred_at`, `detected_at`, `closed_at`, status, klasyfikacja, flagi: działanie bezprawne, wpływ transgraniczny, krytyczny (CSIRT); `lessons_learned` (wymagane przy zamknięciu), `rejection_reason` (przy ODRZUCONY), `related_incident_id` (nawrót).
- **StatusTransition** – historia przejść: z, do, komentarz, użytkownik, znacznik czasu (uzupełnia AuditLog o czytelny przebieg obsługi).
- **ClassificationAssessment** – kryteria art. 11 ust. 4: liczba użytkowników, czas oddziaływania, zasięg geograficzny, czynniki sektorowe, wynik.
- **Report** – typ (EARLY_WARNING, NOTIFICATION, INTERIM, PROGRESS, FINAL, SUPPLEMENT, CER_*), termin, status, treść (JSON wg szablonu), `submitted_at`, numer referencyjny; `parent_report_id` dla SUPPLEMENT (uzupełnienie, art. 12 ust. 5).
- **AuditLog** – encja, id, akcja, użytkownik, znacznik czasu, diff zmian (w tym potwierdzenia PIN-em i odblokowania kont).

Diagram ERD powstanie po zaprojektowaniu migracji (etap 2).

## 7. Architektura

```
Przeglądarka ──HTTP──> FastAPI: strony Jinja2 renderowane na serwerze + własny JavaScript
                       (bez zewnętrznych bibliotek – CSP default-src 'self'); wydruk do PDF
                       z przeglądarki (FR-08)
                          │
                          ├── api/                       (strony i formularze: incydenty, raporty,
                          │                               logowanie, panel Administratora i Kierownika)
                          ├── services/deadlines.py      (silnik terminów – czysta logika)
                          ├── services/incident_workflow.py, report_rules.py (statusy i reguły raportów)
                          ├── services/report_content.py (pola raportów wg art. 12, 12a, 12b, kompletność)
                          ├── services/register.py       (lista, najbliższy termin, raporty incydentu)
                          ├── models/ + audit            (SQLAlchemy, dziennik zmian po każdym zapisie)
                          └── SQLAlchemy ──> PostgreSQL
```

Uzasadnienie wyboru technologii trafi do dokumentacji.

## 8. Scenariusz demonstracyjny (szkic)

1. Czysta instalacja: `docker compose up`, utworzenie konta Administratora poleceniem, Administrator wpisuje dane podmiotu i zakłada Kierownika; Kierownik uzupełnia profil i potwierdza dane PIN-em. Następnie załadowanie danych demonstracyjnych.
2. Rejestracja incydentu: ransomware na serwerze SCADA w fikcyjnym OSD, wykrycie o 08:15.
3. Klasyfikacja jako poważny → aplikacja wylicza terminy 24 h i 72 h.
4. Wypełnienie i eksport wczesnego ostrzeżenia do PDF, oznaczenie jako przekazane.
5. Zgłoszenie incydentu → pojawia się termin sprawozdania końcowego (+1 miesiąc).
6. Pulpit: przykład incydentu z danych testowych z przekroczonym terminem.
7. Próba zapisu niekompletnego raportu → komunikat walidacji.
8. Podgląd dziennika zmian.
