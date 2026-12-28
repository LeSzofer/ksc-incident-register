# Changelog

Format oparty na [Keep a Changelog](https://keepachangelog.com/pl/1.1.0/), wersjonowanie zgodne z [SemVer](https://semver.org/lang/pl/).

## [Unreleased]

### Added
- Opis projektu (README), plan projektu z wymaganiami i architekturą (docs/PLAN.md).
- Licencja MIT, .gitignore.
- Model statusów obsługi incydentu: cofnięcia, status ODRZUCONY (fałszywy alarm), raport UZUPEŁNIENIE (docs/PLAN.md, sekcja 4.1).
- Szkielet aplikacji FastAPI: konfiguracja ze zmiennych środowiskowych, połączenie z PostgreSQL (SQLAlchemy 2), Alembic, healthcheck `/health` i `/health/ready`.
- Docker Compose (aplikacja + PostgreSQL 16), `.env.example`.
- CI w GitHub Actions: ruff i pytest.
- Silnik terminów (`app/services/deadlines.py`):
  - wczesne ostrzeżenie 24 h i zgłoszenie 72 h od momentu wykrycia (art. 11 ust. 1 pkt 4 i 4a UKSC), wyjątki dla dostawcy usług zaufania (art. 11 ust. 1a) i podmiotu ważnego publicznego (art. 12c),
  - sprawozdanie końcowe miesiąc od dnia zgłoszenia wg art. 112 KC (art. 11 ust. 1 pkt 4c), sprawozdanie z postępu i końcowe po zakończeniu obsługi (art. 12b), sprawozdanie okresowe na wniosek CSIRT (pkt 4b),
  - stan terminu: w toku, zbliżający się (< 25% czasu), przekroczony, przekazany, przekazany po terminie, nie dotyczy,
  - kontrola godzin nieistniejących i dwuznacznych przy zmianie czasu.
- Zależność `tzdata` (baza stref czasowych niezależna od systemu).
- Maszyna stanów obsługi incydentu (`app/services/incident_workflow.py`): ścieżka główna wg etapów obsługi (art. 2 pkt 10 UKSC), cofnięcia z komentarzem, fałszywy alarm (ODRZUCONY) z uzasadnieniem, wymagane wnioski przy zamknięciu.
- Reguły raportów (`app/services/report_rules.py`): wczesne ostrzeżenie i zgłoszenie dopiero po klasyfikacji jako poważny, raporty „nie dotyczy” po obniżeniu klasy lub odrzuceniu, uzupełnienie dla CSIRT (art. 12 ust. 5) po zmianie po przekazaniu i przy zmianie osoby kontaktowej; zamknięcie nie znosi zgłoszenia ani sprawozdań.
- Testy scenariuszy obsługi opisanych przez autora (DDoS, ransomware, rekonesans i atak na PLC).
- Model danych w PostgreSQL z migracjami Alembic (moduł 3):
  - katalog sektorów i podsektorów z załączników nr 1 i 2 do UKSC, walidacja NIP i REGON (sumy kontrolne) oraz KRS,
  - profil podmiotu (jeden na instalację) – część Administratora i Kierownika wg art. 7 ust. 2 i art. 12 ust. 1 pkt 1 UKSC,
  - incydenty z numerem INC-RRRR-NNNN, historią statusów i opiekunem zgłoszenia,
  - ocena klasyfikacji wg art. 11 ust. 4 UKSC i raporty (przekazanie z numerem referencyjnym, uzupełnienia),
  - użytkownicy (Administrator / Kierownik / Pracownik, dane kontaktowe z art. 12 ust. 1 pkt 2–3, weryfikacja kasowana przy zmianie danych),
  - automatyczny dziennik zmian (kto, kiedy, co; tylko do dopisywania, skróty haseł maskowane – art. 10 ust. 4 i 6 UKSC).
- Dane demonstracyjne: `python -m app.demo` (fikcyjna EnergoSieć Testowa, 3 incydenty).
- Testy bazodanowe na PostgreSQL także w CI.
- Logowanie i role (moduł 4):
  - hasła min. 15 znaków ze znakiem specjalnym, tylko skrót argon2id; blokada po 5 nieudanych próbach na 30 min, wcześniej odblokowuje Kierownik z powodem w dzienniku,
  - pierwsze konto Administratora poleceniem `python -m app.admin`,
  - sesja w bazie (jedna na osobę), okno „Czy nadal pracujesz?” po 1 h bezczynności i wylogowanie po kolejnych 5 min, wymuszona zmiana hasła,
  - ochrona formularzy przed CSRF, nagłówki bezpieczeństwa (CSP, X-Frame-Options, nosniff, Referrer-Policy, no-store),
  - panel Administratora: konta (hasło jednorazowe pokazane raz, rola, dezaktywacja, reset hasła i PIN-u), min. 1 aktywny Administrator i Kierownik, podstawowe dane podmiotu,
  - PIN Kierownika (6 cyfr, bez prostych wzorców, blokada po 5 błędach do resetu) i weryfikacja danych Kierowników i Pracowników PIN-em (FR-17).
- Interfejs (moduł 5):
  - lista incydentów według najbliższego terminu z paskiem „Najbliższy termin”, zakładkami stanu (w toku, zamknięte, zamknięte z raportem do przekazania, odrzucone), wyszukiwaniem i filtrem opiekuna,
  - rejestracja i edycja incydentu (zmiana momentu wykrycia z powodem w dzienniku), zmiana statusu, „Przejmij opiekę” dla Kierownika,
  - klasyfikacja wg kryteriów art. 11 ust. 4 z informacją, który akt określa progi dla sektora podmiotu,
  - historia: statusy i dziennik zmian z nazwami pól i osób,
  - dane o firmie (część Kierownika) i dane właściwego CSIRT,
  - wygląd jasny i ciemny, wersja na telefon, dostępność (WCAG 2.1 AA: fokus, czytniki ekranu, obszary dotyku 44 px).
- Raporty do CSIRT (moduł 6):
  - wczesne ostrzeżenie, zgłoszenie, sprawozdania okresowe, z postępu i końcowe oraz uzupełnienia – pola wg art. 12, 12a i 12b w brzmieniu ustawy, grupowane, z oznaczaniem tajemnic (art. 12 ust. 8),
  - kontrola kompletności z odnośnikami do brakujących pól, oznaczenie „przekazany” z numerem referencyjnym, terminy kolejnych raportów liczone od przekazania,
  - zakładka Raporty: do przekazania (z czasem do terminu) i przekazane,
  - widok do druku / PDF z danymi identyfikacyjnymi podmiotu; szkic wyraźnie oznaczony.
- Potwierdzenie z podsumowaniem przed krokami nieodwracalnymi (przekazanie raportu, zamknięcie, odrzucenie); ostrzeżenie o niezapisanych zmianach i zapis szkicu raportu przed wygaśnięciem sesji.
- Weryfikacja kilku osób jednym PIN-em.
- Moduł 7:
  - informowanie użytkowników usług o incydencie poważnym (art. 11 ust. 2b): ocena niekorzystnego wpływu, moment i sposób poinformowania albo uzasadnienie; do czasu uzupełnienia przypomnienie na stronie incydentu,
  - notatki do incydentu (wysłane do CSIRT, zbieranie informacji, wewnętrzna / przekazanie sprawy) – bez edycji i usuwania,
  - dziennik zmian dla całej aplikacji: Kierownik – obsługa incydentów i dane o firmie, Administrator – konta, logowania i dane o firmie; filtr rodzaju, strony po 50 wpisów,
  - lista „Incydenty według terminu” pełni rolę pulpitu terminów (FR-09).
- Tor RODO – naruszenie ochrony danych osobowych (niezależnie od klasyfikacji UKSC):
  - ocena w zakładce Analiza: naruszenie tak / nie / jeszcze nie wiadomo, moment stwierdzenia, ryzyko dla praw lub wolności osób; przy mało prawdopodobnym ryzyku – uzasadnienie (art. 33 ust. 1 i 5 RODO),
  - zgłoszenie do Prezesa UODO z terminem 72 godzin od stwierdzenia na pasku terminu i liście, pola z art. 33 ust. 3 lit. a–d (dane inspektora ochrony danych z profilu), wymagane przyczyny opóźnienia po terminie, wydruk,
  - zawiadomienie osób przy wysokim ryzyku albo wyjątek z art. 34 ust. 3 RODO.
- Katalog `testdata/` z fikcyjnymi danymi demonstracyjnymi (`demo.json`); `python -m app.demo` zakłada konta z hasłami jednorazowymi (wypisywanymi raz, zmiana przy pierwszym logowaniu) i pokazuje także tor RODO.
- Dokumentacja techniczna `docs/dokumentacja.pdf`, 64 zrzuty ekranu (`docs/zrzuty/`), przykładowy wydruk zgłoszenia, wynik pip-audit (`docs/pip-audit.txt`).

### Changed
- Zmiana statusu, klasyfikacja, edycja i przejęcie opieki blokują wiersz incydentu – równoczesne zmiany nie przechodzą obie.
- Serwer `uvicorn` bez dodatków „standard” (mniej zależności).
- Sesja: okno „Czy nadal pracujesz?” po 1 h bezczynności zamiast 30 min (decyzja autora).
- Wydruk do PDF z przeglądarki zamiast generowania PDF na serwerze (decyzja autora).
- Sprawozdanie końcowe przekazuje się po zamknięciu incydentu; gdy obsługa trwa w terminie – sprawozdanie z postępu (art. 12b).
- Aplikacja uniwersalna: jedna instalacja = jeden podmiot, czysta instalacja zawiera tylko konto administratora; role Administrator / Kierownik / Pracownik, weryfikacja użytkowników PIN-em kierownika, notatki do zgłoszeń, dane demonstracyjne ładowane osobno (docs/PLAN.md: FR-02, FR-13, FR-16–FR-19).
- pytest 9.2.0 (pip-audit: PYSEC-2026-1845 w 8.4.2).

### Fixed
- Brakujące pliki konfiguracji i położenie `alembic.ini` w katalogu głównym.
- Połączenie z bazą przez `127.0.0.1` zamiast `localhost` (na Windows zawieszało się na IPv6).
- Kolejne sprawozdanie okresowe nie jest już blokowane po przekazaniu wcześniejszego; zmiana statusu bierze fakty (ocena klasyfikacji, przekazane raporty) z bazy.
- Po przekazaniu zgłoszenia powstaje raport „sprawozdanie końcowe” (art. 11 ust. 1 pkt 4c; nie dla podmiotu ważnego publicznego – art. 12c).
- Konta użytkowników są dezaktywowane zamiast usuwane (dziennik zmian zachowuje autorów).
- Daty w obsłudze incydentu nie mogą być wcześniejsze niż wykrycie; cała ostatnia sekunda dnia terminu miesięcznego jest w terminie.
- Za długi tekst i sektor spoza właściwego załącznika dają czytelny błąd zamiast awarii bazy; ograniczenie bazy: załącznik 1 albo 2.
- Limit czasu połączenia z bazą (5 s).

### Security
- Równoczesne próby logowania i PIN-u liczą się po kolei – wcześniej wysłane naraz omijały limit 5 prób.
- Reset hasła przez Administratora kończy otwartą sesję użytkownika.
- Dziennik zmian: wyzwalacz w bazie odrzuca UPDATE, DELETE i TRUNCATE także z zapytań SQL.
- Limit wielkości żądania (2 MB), najwyżej 4 równoczesne sprawdzenia hasła, odmowa dla obcych nazw hosta (`ALLOWED_HOSTS`).
- Znak NUL, liczby spoza zakresu, brakujące pola i nieprzewidziane błędy dają stronę z komunikatem i nagłówkami bezpieczeństwa.
- Dwaj Administratorzy (albo Kierownicy) nie mogą dezaktywować się nawzajem w tej samej chwili; zapis i przekazanie raportu blokują najpierw incydent – bez zakleszczeń ze zmianą statusu.
- Usuwane ciasteczka mają te same atrybuty co ustawiane; dodatkowe nagłówki (Permissions-Policy, Cross-Origin-Opener-Policy, Cross-Origin-Resource-Policy).
- Kontener aplikacji: system plików tylko do odczytu, bez uprawnień systemowych (`cap_drop: ALL`, `no-new-privileges`).

### Build
- Zależności w zablokowanych wersjach: `requirements.txt` (aplikacja, Docker) i `requirements-dev.txt` (testy, CI).
