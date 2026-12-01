# 🌤️ Webová aplikácia Meteostanica

Semestrálne zadanie zamerané na návrh a implementáciu modernej trojvrstvovej webovej aplikácie pre monitorovanie, správu a analytiku meteorologických údajov.

---

## 📖 1. Popis aplikácie

### Čo aplikácia robí
Webová aplikácia **Meteostanica** slúži ako komplexný systém na zber, evidenciu, validáciu, administráciu a analytické vyhodnocovanie údajov z meteorologických staníc (teplota, vlhkosť, úhrn zrážok, čas merania).

### Pre koho je určená
- **Administrátori (správcovia siete staníc):** Plný prístup k správe meteostaníc (CRUD), manuálnemu zadávaniu a mazaniu meraní, hromadnému CSV importu s automatickou validáciou a správe prístupových práv pre používateľov (M:N väzba).
- **Členovia (pozorovatelia / výskumníci):** Prístup k meraniam a analytickým reportom výhradne pre stanice, ku ktorým im administrátor udelil oprávnenie.

---

## 🏛️ 2. Architektúra a ER diagram

Aplikácia dodržiava striktnú **trojvrstvovú architektúru** s dôrazom na bezpečnosť dát:
1. **Dátová vrstva (DuckDB):** Súbor `meteostanica.duckdb` je otváraný **výhradne serverom**. Klient nemá priamy prístup k súboru databázy. Všetky dopyty sú prísne parametrizované pomocou zástupných znakov `(?)` na ochranu pred SQL Injection.
2. **Biznis vrstva (FastAPI & Pydantic):** REST API zabezpečuje autentifikáciu (bcrypt + JWT), autorizáciu (Role-Based Access Control – role `admin` a `clen`), striktnú validáciu vstupov a výstupov cez Pydantic modely a vykonávanie analytických SQL agregácií.
3. **Prezentačná vrstva (Streamlit & Plotly):** Interaktívny webový klient komunikujúci so serverom **výhradne cez HTTP požiadavky** s odosielaním Bearer JWT tokenu v hlavičke `Authorization`.

### Architektonický diagram
```
┌───────────────────────────────────────────────┐
│       Prezentačná vrstva (Streamlit)          │
│       klient/app.py | klient/analytika.py     │
└───────────────────────┬───────────────────────┘
                        │ HTTP / REST (JSON + Bearer JWT)
┌───────────────────────▼───────────────────────┐
│         Biznis vrstva (FastAPI)               │
│    server/api.py | server/auth.py             │
│    server/modely.py                           │
└───────────────────────┬───────────────────────┘
                        │ Python DuckDB API (prísne parametrizované '?')
┌───────────────────────▼───────────────────────┐
│          Dátová vrstva (DuckDB)               │
│          server/db.py (meteostanica.duckdb)   │
└───────────────────────────────────────────────┘
```

### Dátový model a ER diagram (Mermaid)

```mermaid
erDiagram
    POUZIVATELIA ||--o{ POUZIVATELIA_STANICE : "má priradené"
    STANICE ||--o{ POUZIVATELIA_STANICE : "je priradená"
    STANICE ||--o{ MERANIA : "zaznamenáva"

    POUZIVATELIA {
        INTEGER id PK
        VARCHAR meno UK
        VARCHAR heslo_hash
        VARCHAR rola "admin | clen"
        TIMESTAMP vytvorene
    }

    STANICE {
        INTEGER id PK
        VARCHAR nazov
        VARCHAR lokalita
        DOUBLE nadmorska_vyska
        TIMESTAMP vytvorene
    }

    MERANIA {
        INTEGER id PK
        INTEGER stanica_id FK
        DOUBLE teplota
        DOUBLE vlhkost
        DOUBLE zrazky
        TIMESTAMP cas
    }

    POUZIVATELIA_STANICE {
        INTEGER pouzivatel_id PK, FK
        INTEGER stanica_id PK, FK
    }
```

---

## 🚀 3. Návod na inštaláciu a spustenie krok za krokom

### Požiadavky
- Python 3.10 alebo novší
- Nainštalovaný nástroj `pip` a `virtualenv`

### Krok 1: Klonovanie / otvorenie repozitára
```bash
git clone <url-repozitara>
cd projek
```

### Krok 2: Vytvorenie a aktivácia virtuálneho prostredia
- **Windows (PowerShell):**
  ```powershell
  python -m venv .venv
  .\.venv\Scripts\Activate.ps1
  ```
- **Linux / macOS:**
  ```bash
  python3 -m venv .venv
  source .venv/bin/activate
  ```

### Krok 3: Inštalácia závislostí
```bash
pip install -r requirements.txt
```

### Krok 4: Spustenie FastAPI backend servera
Server automaticky pri štarte inicializuje schému DuckDB a naplní databázu ukážkovými stanicami, používateľmi a meraniami:
```bash
uvicorn server.api:app --reload --port 8000
```
*Server beží na adrese: `http://127.0.0.1:8000`*  
*Interaktívna Swagger dokumentácia: `http://127.0.0.1:8000/docs`*

### Krok 5: Spustenie Streamlit klientskej aplikácie
V novom okne terminálu (s aktivovaným virtuálnym prostredím):
```bash
streamlit run klient/app.py
```
*Klientska aplikácia sa otvorí v prehliadači na adrese: `http://localhost:8501`*

---

## 🔑 4. Predvolené používateľské kontá

Databáza je predpripravená so seeded účtami:
| Používateľ | Heslo | Rola | Prístup k staniciam |
|---|---|---|---|
| **admin** | `admin123` | `admin` | Vidí **všetky stanice** a merania, má plné práva na CRUD a CSV import |
| **clen** | `clen123` | `clen` | Vidí **iba stanice 1 a 2** (Bratislava, Tatry), práva iba na čítanie (GET) |

---

## 📡 5. Zoznam REST API endpointov

Interaktívna dokumentácia s možnosťou testovania je dostupná na adrese **[`http://127.0.0.1:8000/docs`](http://127.0.0.1:8000/docs)**.

| Kategória | Metóda | Cesta | Potrebná rola | Popis |
|---|---|---|---|---|
| **Auth** | `POST` | `/auth/register` | Verejný | Registrácia nového používateľa (heslo hashované bcryptom) |
| **Auth** | `POST` | `/auth/login` | Verejný | Prihlásenie, overenie hesla a vrátenie Bearer JWT tokenu |
| **Auth** | `GET` | `/auth/me` | Prihlásený | Vrátenie profilu aktuálne prihláseného používateľa |
| **Stanice** | `GET` | `/stanice` | Prihlásený | Zoznam staníc (admin vidí všetky, člen len priradené) |
| **Stanice** | `GET` | `/stanice/{id}` | Prihlásený | Detail stanice (s kontrolou prístupu používateľa) |
| **Stanice** | `POST` | `/stanice` | `admin` | Vytvorenie novej meteostanice (201 Created) |
| **Stanice** | `PUT` | `/stanice/{id}` | `admin` | Úprava existujúcej stanice |
| **Stanice** | `DELETE` | `/stanice/{id}` | `admin` | Zmazanie stanice a kaskádové prečistenie (204 No Content) |
| **Merania** | `GET` | `/merania` | Prihlásený | Zoznam meraní s filtrami `stanica_id`, `od_datumu`, `do_datumu` |
| **Merania** | `GET` | `/merania/{id}` | Prihlásený | Detail konkrétneho merania |
| **Merania** | `POST` | `/merania` | `admin` | Vytvorenie merania s Pydantic validáciou (201 Created) |
| **Merania** | `PUT` | `/merania/{id}` | `admin` | Úprava nameraných hodnôt |
| **Merania** | `DELETE` | `/merania/{id}` | `admin` | Zmazanie merania |
| **CSV Import** | `POST` | `/merania/import-csv` | `admin` | Hromadný import meraní s validáciou a reportovaním chýb |
| **Používatelia** | `GET` | `/pouzivatelia` | `admin` | Zoznam registrovaných používateľov |
| **Používatelia** | `GET` | `/pouzivatelia/{id}/stanice`| `admin` | Stanice priradené konkrétnemu používateľovi |
| **Používatelia** | `POST` | `/pouzivatelia/{id}/stanice/{st_id}` | `admin` | Priradenie prístupu k stanici (M:N) |
| **Používatelia** | `DELETE` | `/pouzivatelia/{id}/stanice/{st_id}` | `admin` | Odobratie prístupu k stanici |
| **Analytika** | `GET` | `/analytika/otazka1-hodinovy-priebeh` | Prihlásený | Otázka 1: Priemerná teplota podľa hodiny dňa |
| **Analytika** | `GET` | `/analytika/otazka2-uhrn-zrazok` | Prihlásený | Otázka 2: Celkový úhrn zrážok a vlhkosť podľa staníc |
| **Analytika** | `GET` | `/analytika/otazka3-denne-extremy` | Prihlásený | Otázka 3: Časový vývoj a denné extrémy (Min, Avg, Max) |

### Spracovanie HTTP chybových stavov:
- **`401 Unauthorized`:** Chýbajúci, neplatný alebo expirovaný JWT token.
- **`403 Forbidden`:** Člen sa pokúša vykonať modifikačnú operáciu (POST, PUT, DELETE) alebo pristúpiť k stanici mimo svojich práv.
- **`404 Not Found`:** Požadovaná stanica, meranie alebo používateľ neexistuje.
- **`422 Unprocessable Entity`:** Vstupné dáta nespĺňajú validačné schémy (rozsahy teplôt, typy dát) alebo nahraný súbor nie je formátu `.csv`.

---

## 🖥️ 6. Práca s aplikáciou (Používateľská príručka)

1. **Prihlásenie / Odhlásenie:** V ľavom bočnom paneli zadajte prihlasovacie meno a heslo. Po overení sa vygeneruje JWT token, ktorý sa uloží v `st.session_state` a odosiela s každou požiadavkou.
2. **Prehľad staníc:** Zobrazuje tabuľku dostupných staníc. Administrátor vidí celú sieť, člen len pridelené stanice.
3. **Namerané dáta:** Tabuľka meraní umožňuje kombinované filtrovanie podľa stanice, počiatočného a koncového dátumu. Súčasťou sú sumarizačné metriky.
4. **Analytika & Grafy:** Zobrazuje vyriešené 3 analytické otázky s interaktívnymi Plotly grafmi (zoom, tooltipy, filtre).
5. **Administrátorská sekcia (Iba pre rolu `admin`):**
   - **Správa staníc:** Formuláre na vytvorenie, aktualizáciu parametrov a zmazanie stanice.
   - **Správa meraní:** Manuálne zadanie merania a mazanie záznamov.
   - **CSV Import:** Nahratie súboru `.csv` (vzorové súbory v `klient/data/`: `merania_vzor.csv` s 8 riadkami a `merania_1000.csv` s 1000 riadkami a 5 zámernými chybami, generátor `klient/data/generuj_csv.py`). Systém odfiltruje chybné riadky (neexistujúca stanica, teplota či vlhkosť mimo fyzikálny rozsah), uloží platné záznamy a zobrazí detailnú chybovú tabuľku s číslami riadkov.
   - **Prístupy používateľov:** Prideľovanie a odoberanie prístupov k staniciam pre jednotlivých členov (M:N spojenie).

---

## 📊 7. Analytické otázky a zistenia

Všetky 3 otázky sú počítané pomocou optimalizovaných SQL agregačných dopytov priamo v **DuckDB** cez serverové API endpointy a zohľadňujú oprávnenia prihláseného používateľa:

### Otázka 1: Priemerná teplota a vlhkosť podľa stanice a hodiny dňa (0 - 23 h)
- **Cieľ analýzy:** Určiť 24-hodinový denný chod meteorologických prvkov pre jednotlivé stanice a identifikovať čas denného maxima a minima.
- **Použitý SQL dopyt (DuckDB):**
  ```sql
  SELECT 
      s.nazov AS stanica,
      EXTRACT(HOUR FROM m.cas) AS hodina,
      ROUND(AVG(m.teplota), 2) AS priemerna_teplota,
      ROUND(AVG(m.vlhkost), 2) AS priemerna_vlhkost,
      ROUND(AVG(m.zrazky), 2) AS priemerne_zrazky
  FROM merania m
  JOIN stanice s ON m.stanica_id = s.id
  WHERE m.stanica_id IN (?, ...)
  GROUP BY s.id, s.nazov, EXTRACT(HOUR FROM m.cas)
  ORDER BY s.nazov, hodina ASC;
  ```
- **Zistenie / Odpoveď:** Teplotné minimum na nížinných staniciach nastáva typicky medzi 04:00 až 06:00 ráno. Denné maximum sa dosahuje okolo 14:00 až 15:00. Na vysokohorskej stanici (Lomnický štít) sú priemerné teploty výrazne posunuté pod bod mrazu s vyššou priemernou vlhkosťou vzduchu.
- **Vizualizácia:** Interaktívny líniový graf (`px.line`) s vyznačenými bodmi meraní pre každú stanicu.

---

### Otázka 2: Porovnanie úhrnu zrážok a priemernej vlhkosti medzi stanicami
- **Cieľ analýzy:** Kvantifikovať zrážkovú bilanciu naprieč sledovanými lokalitami a porovnať celkový úhrn zrážok (mm) a priemernú vlhkosť (%).
- **Použitý SQL dopyt (DuckDB):**
  ```sql
  SELECT 
      s.nazov AS stanica,
      s.lokalita,
      ROUND(SUM(m.zrazky), 2) AS celkove_zrazky,
      ROUND(MAX(m.zrazky), 2) AS max_jednorazove_zrazky,
      ROUND(AVG(m.vlhkost), 2) AS priemerna_vlhkost,
      COUNT(m.id) AS pocet_merani
  FROM stanice s
  JOIN merania m ON s.id = m.stanica_id
  WHERE s.id IN (?, ...)
  GROUP BY s.id, s.nazov, s.lokalita
  ORDER BY celkove_zrazky DESC;
  ```
- **Zistenie / Odpoveď:** Horská stanica Lomnický štít zaznamenala najvyšší celkový úhrn zrážok a najvyššiu priemernú vlhkosť vzduchu v porovnaní s nížinnými stanicami v Bratislave a Košiciach.
- **Vizualizácia:** Interaktívny stĺpcový graf (`px.bar`) porovnávajúci celkové zrážky podľa staníc a lokalít.

---

### Otázka 3: Časový vývoj teploty a denné extrémy (MIN / AVG / MAX)
- **Cieľ analýzy:** Sledovať vývoj teploty v čase pre jednotlivé dni a identifikovať dennú teplotnú amplitúdu (rozdiel medzi maximálnou a minimálnou dennou teplotou).
- **Použitý SQL dopyt (DuckDB):**
  ```sql
  SELECT 
      s.nazov AS stanica,
      CAST(m.cas AS DATE) AS datum,
      ROUND(MIN(m.teplota), 2) AS min_teplota,
      ROUND(AVG(m.teplota), 2) AS priemerna_teplota,
      ROUND(MAX(m.teplota), 2) AS max_teplota,
      ROUND(SUM(m.zrazky), 2) AS denne_zrazky
  FROM merania m
  JOIN stanice s ON m.stanica_id = s.id
  WHERE m.stanica_id IN (?, ...)
  GROUP BY s.nazov, CAST(m.cas AS DATE)
  ORDER BY datum ASC, s.nazov ASC;
  ```
- **Zistenie / Odpoveď:** Teplotná amplitúda dosahuje na nížinných staniciach 8 až 12 °C medzi dňom a nocou, zatiaľ čo vo vysokohorskom prostredí je denný rozptyl menší, no s častejšími zrážkovými epizódami.
- **Vizualizácia:** Interaktívny časový multilíniový graf (`go.Scatter`) zobrazujúci pásma minimálnych, priemerných a maximálnych denných teplôt.

---

## 🤖 8. Práca s AI

Pri návrhu a implementácii tohto semestrálneho projektu boli využité moderné AI nástroje:
- **Použitý AI asistent:** Google Antigravity (Advanced Agentic Coding) s modelom Gemini 3.8.
- **Spôsob využitia:**
  1. **Návrh a overenie databázovej architektúry:** Pomoc pri formulácii DDL skriptov pre DuckDB, overenie syntaxe a obmedzení cudzích kľúčov v DuckDB (zistenie nepodpory `ON DELETE CASCADE` v parseri DuckDB a implementácia aplikačného kaskádového čistenia).
  2. **Bezpečnosť a parametrizácia:** Návrh prísne parametrizovaných SQL dopytov s `(?)` vo všetkých vrstvách, implementácia bcrypt hashovania s bezpečným solením hesiel a generovanie JWT tokenov.
  3. **Biznis logika a validácia:** Tvorba robustných Pydantic v2 modelov vrátane obmedzení (`ge`, `le`, `pattern`), detailný CSV parser s evidenciou chýb podľa riadkov a implementácia Role-Based Access Control (RBAC).
  4. **Frontend a vizualizácia:** Implementácia klientskej vrstvy v Streamlite a interaktívnych grafov v Plotly s dodržaním striktného pravidla, že súbor `.duckdb` otvára výhradne server.
  5. **Automatizované testovanie:** Príprava testovacích skriptov pomocou `TestClient` na overenie návratových HTTP kódov (401, 403, 404, 422) a správneho fungovania M:N prístupových pravidiel.
- **Čo bolo potrebné upraviť a doladiť:**
  - Relatívna cesta k súboru `.duckdb` spôsobovala chybu pri spúšťaní skriptov z podadresárov — cesta bola upravená na absolútnu voči koreňu projektu (`Path(__file__).resolve().parent.parent`).
  - Importy v Streamlite (`from klient.analytika import ...`) zlyhávali pri priamom spustení `streamlit run klient/app.py` — pridané nastavenie `sys.path` a `__init__.py`.
  - Do administrácie doplnený formulár na úpravu (`PUT`) jednotlivých meraní a očistené používateľské rozhranie.
- **Čo sme sa naučili:**
  - Oddeliť dátovú, biznis a prezentačnú vrstvu tak, aby klient nikdy nepristupoval k databáze priamo.
  - Bezpečne ukladať heslá pomocou `bcrypt` a autorizovať požiadavky cez JWT tokeny a roly na strane servera.
  - Predchádzať SQL injection prísnou parametrizáciou `(?)` a validovať hromadný CSV import cez Pydantic.
