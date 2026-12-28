# KSC Incident Register

System rejestracji i obsługi incydentów zgodny z ustawą o krajowym systemie cyberbezpieczeństwa (UKSC) po nowelizacji wdrażającej dyrektywę NIS2. Aplikacja prowadzi rejestr incydentów, pilnuje ustawowych terminów zgłoszeń (24 h / 72 h / sprawozdanie końcowe), śledzi statusy obsługi i generuje raporty z gotowych szablonów.

> **Status:** projekt w trakcie realizacji – działa rejestr, obsługa, klasyfikacja, raporty do CSIRT, informowanie użytkowników usług, notatki, dziennik zmian oraz tor RODO (zgłoszenie naruszenia do Prezesa UODO). Postęp prac: [CHANGELOG.md](CHANGELOG.md), [plan projektu](docs/PLAN.md). Dokumentacja techniczna: [docs/dokumentacja.pdf](docs/dokumentacja.pdf), zrzuty ekranu: [docs/zrzuty/](docs/zrzuty/README.md), skan zależności: [docs/pip-audit.txt](docs/pip-audit.txt).

Projekt zaliczeniowy z przedmiotu *Standardy cyberbezpieczeństwa* (forma A – aplikacja).
Temat: „Rejestr i obsługa incydentów zgodna z KSC (24 h / 72 h / raport końcowy). System zgłaszania incydentów z terminami, statusami i szablonami raportów”.

---

## Co zabezpieczamy, po co i jak

**Co zabezpieczamy.** Proces obsługi incydentów w podmiocie kluczowym lub ważnym – na przykładzie fikcyjnego operatora systemu dystrybucyjnego energii elektrycznej. Chronionym zasobem jest ciągłość świadczenia usługi kluczowej oraz kompletność i terminowość informacji przekazywanych do CSIRT.

**Po co.** UKSC nakłada na podmiot obowiązek obsługi incydentów (art. 11 ust. 1 pkt 1), ich klasyfikacji (art. 11 ust. 1 pkt 3) i zgłaszania incydentów poważnych w ściśle określonych terminach (art. 11 ust. 1 pkt 4–4c). Niedotrzymanie terminów lub niekompletny raport to naruszenie zagrożone karą pieniężną (art. 73). W praktyce terminy liczone w godzinach łatwo przegapić w trakcie gaszenia pożaru – aplikacja ma to wykluczyć.

**Jak.** Aplikacja:

- prowadzi rejestr incydentów z pełną historią zmian (dziennik zmian dla Kierownika i Administratora) i notatkami do incydentów,
- prowadzi klasyfikację incydentu na podstawie kryteriów z art. 11 ust. 4 (ocenę wpisuje zespół; aplikacja wskazuje akt z progami dla sektora podmiotu),
- automatycznie wylicza terminy wczesnego ostrzeżenia, zgłoszenia i sprawozdania końcowego oraz ostrzega o zbliżających się i przekroczonych terminach,
- udostępnia formularze raportów z polami wymaganymi przez art. 12 i art. 12a (brzmienie przepisów słowo w słowo), sprawdza ich kompletność, zapisuje moment przekazania i numer referencyjny z systemu z art. 46 oraz drukuje raport do PDF z przeglądarki.

## Podstawa prawna (skrót)

| Funkcja aplikacji | Przepis |
|---|---|
| Definicje: incydent, incydent poważny, obsługa incydentu | art. 2 pkt 5, 7, 10 UKSC |
| Rejestr i dostęp CSIRT do informacji o incydentach | art. 11 ust. 1 pkt 2 UKSC |
| Klasyfikacja incydentu jako poważnego | art. 11 ust. 1 pkt 3, art. 11 ust. 4 UKSC; progi – rozporządzenie RM z 31.10.2018 (Dz.U. poz. 2180), przejściowo (art. 32 pkt 1 ustawy z 23.01.2026, Dz.U. poz. 252) |
| Wczesne ostrzeżenie – 24 h od wykrycia | art. 11 ust. 1 pkt 4, art. 12 ust. 1–2 UKSC |
| Zgłoszenie incydentu poważnego – 72 h od wykrycia | art. 11 ust. 1 pkt 4a, art. 12 ust. 3–5 UKSC |
| Sprawozdanie okresowe (na wniosek CSIRT) | art. 11 ust. 1 pkt 4b UKSC |
| Sprawozdanie końcowe – miesiąc od zgłoszenia | art. 11 ust. 1 pkt 4c, art. 12a UKSC |
| Sprawozdanie z postępu, gdy obsługa trwa dłużej | art. 12b UKSC |
| Oznaczanie tajemnic prawnie chronionych | art. 12 ust. 8 UKSC |
| Informowanie użytkowników usług | art. 11 ust. 2b UKSC |
| Naruszenie ochrony danych osobowych: zgłoszenie do Prezesa UODO w 72 h, zawiadomienie osób | art. 33 i 34 RODO (rozporządzenie (UE) 2016/679) |
| Zarządzanie incydentami w SZBI | PN-EN ISO/IEC 27001:2023, zał. A, pkt 5.24–5.28, 6.8 |

Stan prawny: na dzień 9 listopada 2026 r. (tekst ujednolicony UKSC, Dz. U. z 2026 r. poz. 20 z późn. zm.). Szczegóły w [docs/PLAN.md](docs/PLAN.md).

## Technologie

- Python 3.12, FastAPI
- PostgreSQL 16, SQLAlchemy 2, Alembic
- Jinja2 (strony renderowane na serwerze) + własny JavaScript bez zewnętrznych bibliotek (CSP `default-src 'self'`); wydruk do PDF z przeglądarki
- pytest, ruff, pip-audit, GitHub Actions
- Docker Compose

## Wymagania

- Docker i Docker Compose v2
- Git

## Instalacja i uruchomienie

```bash
git clone https://github.com/LeSzofer/ksc-incident-register.git
cd ksc-incident-register
cp .env.example .env        # ustaw własne POSTGRES_PASSWORD
docker compose up --build
```

Aplikacja jest dostępna pod adresem `http://localhost:8000`. Kontrola stanu:

- `GET /health` – aplikacja działa,
- `GET /health/ready` – aplikacja ma połączenie z bazą (503, gdy baza jest niedostępna).

Porty aplikacji i bazy są wystawione wyłącznie na `127.0.0.1`. Aplikacja odpowiada tylko pod adresami z `ALLOWED_HOSTS` w `.env` (domyślnie `localhost` i `127.0.0.1`). Migracje bazy (Alembic) uruchamiają się automatycznie przy starcie kontenera.

Po pierwszym uruchomieniu – **jedno z dwóch**:

```bash
# czysta instalacja: pierwsze konto Administratora (hasło min. 15 znaków, w tym znak specjalny)
docker compose exec app python -m app.admin

# albo dane demonstracyjne (fikcyjna EnergoSieć Testowa, testdata/demo.json) – tylko do pustej bazy
docker compose exec app python -m app.demo
```

Dane demonstracyjne zakładają konta `admin`, `kierownik` i `pracownik` z **hasłami jednorazowymi** wypisanymi raz w terminalu; przy pierwszym logowaniu każde konto ustawia własne hasło, a Kierownik – PIN.

Potem logowanie na `http://localhost:8000/login`. Sesja wygasa po 1 h bez działania (z 5 min na potwierdzenie „Czy nadal pracujesz?”); konto z hasłem od Administratora najpierw zmienia hasło.

### Testy i lint (bez Dockera)

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt   # Windows: .venv\Scripts\pip
.venv/bin/pip install -e . --no-deps
ruff check . && ruff format --check .
pytest
```

Testy jednostkowe nie wymagają działającej bazy. Testy bazodanowe używają osobnej bazy `ksc_test` (lokalnie są pomijane, gdy jej nie ma). Utworzenie bazy testowej w kontenerze – jednorazowo:

```bash
docker compose up -d db
docker compose exec db sh -c 'createdb -U "$POSTGRES_USER" ksc_test'
```

## Dane testowe

Repozytorium zawiera wyłącznie **fikcyjne** dane – w testach (`tests/`) i w danych demonstracyjnych (katalog `testdata/`, ładowane przez `python -m app.demo`). Aplikacja nie przetwarza rzeczywistych danych osobowych.

## Struktura repozytorium

```
.
├── app/          # kod aplikacji (FastAPI)
│   ├── api/      #   endpointy HTTP
│   ├── models/   #   modele ORM (SQLAlchemy)
│   ├── services/ #   logika domenowa (silnik terminów, statusy, raporty)
│   ├── templates/#   widoki Jinja2
│   └── static/   #   CSS i JavaScript
├── alembic/      # migracje bazy danych
├── tests/        # testy automatyczne
├── testdata/     # fikcyjne dane demonstracyjne (demo.json)
├── docs/         # dokumentacja techniczna (PDF), plan, zrzuty ekranu, wynik pip-audit
└── docker-compose.yml
```

## Autor

Mateusz Gawor - Nr Albumu: 63950
Prowadzący: Grzegorz Kawaler

## Licencja

MIT – zobacz [LICENSE](LICENSE).
