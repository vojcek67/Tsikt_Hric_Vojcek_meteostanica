# server/api.py
"""
Hlavný serverový súbor FastAPI.
Implementuje:
- Autentifikáciu (registrácia, prihlásenie, profil).
- Úplný CRUD pre stanice a merania.
- CSV import meraní s detailnou validáciou a reportovaním chýb.
- Kontrolu prístupov: Admin vidí a edituje všetko (POST, PUT, DELETE),
  člen vidí len svoje priradené stanice a má práva len na čítanie (GET).
- Analytické endpointy vykonávané priamo cez DuckDB SQL dopyty.
- Správne HTTP návratové kódy: 200, 201, 204, 400, 401, 403, 404, 422.
"""

import csv
import io
from datetime import datetime
from typing import List, Optional
from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from server.db import init_db, seed_data, fetch_all, fetch_one, execute_query, get_db, _db_lock
from server.auth import (
    registruj_pouzivatela,
    prihlas_pouzivatela,
    get_current_user,
    require_admin,
    check_station_access,
    ROLE_ADMIN
)
from server.modely import (
    PouzivatelCreate,
    PouzivatelLogin,
    PouzivatelResponse,
    Token,
    StanicaCreate,
    StanicaUpdate,
    StanicaResponse,
    MeranieCreate,
    MeranieUpdate,
    MeranieResponse,
    PouzivatelStanicaAssign,
    CSVImportResult,
    CSVImportErrorDetail
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Inicializácia databázy a počiatočných demo dát pri štarte servera
    init_db()
    seed_data()
    yield


app = FastAPI(
    title="Meteostanica API",
    description="Semestrálny projekt - Webová aplikácia Meteostanica s DuckDB, FastAPI a JWT autentifikáciou.",
    version="2.0.0",
    lifespan=lifespan
)

# Povolenie CORS pre prepojenie s klientom
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _get_accessible_station_ids(current_user: dict) -> List[int]:
    """Pomocná funkcia: vráti zoznam ID staníc, ku ktorým má používateľ prístup."""
    if current_user["rola"] == ROLE_ADMIN:
        rows = fetch_all("SELECT id FROM stanice")
        return [r[0] for r in rows]
    rows = fetch_all("SELECT stanica_id FROM pouzivatelia_stanice WHERE pouzivatel_id = ?", (current_user["id"],))
    return [r[0] for r in rows]


# ==========================================
# 1. AUTENTIFIKÁCIA A SPRÁVA POUŽÍVATEĽOV
# ==========================================

@app.post("/auth/register", response_model=PouzivatelResponse, status_code=status.HTTP_201_CREATED, tags=["Autentifikácia"])
def register(udaje: PouzivatelCreate):
    """Zaregistruje nového používateľa s heslom zahašovaným cez bcrypt."""
    return registruj_pouzivatela(udaje)


@app.post("/auth/login", response_model=Token, tags=["Autentifikácia"])
def login(udaje: PouzivatelLogin):
    """Overí prihlasovacie údaje a vráti JWT token a informácie o používateľovi."""
    return prihlas_pouzivatela(udaje)


@app.get("/auth/me", response_model=PouzivatelResponse, tags=["Autentifikácia"])
def get_me(current_user: dict = Depends(get_current_user)):
    """Vráti informácie o aktuálne prihlásenom používateľovi."""
    row = fetch_one("SELECT id, meno, rola, vytvorene FROM pouzivatelia WHERE id = ?", (current_user["id"],))
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Používateľ nebol nájdený.")
    return PouzivatelResponse(id=row[0], meno=row[1], rola=row[2], vytvorene=row[3])


@app.get("/pouzivatelia", response_model=List[PouzivatelResponse], tags=["Používatelia (Admin)"])
def get_users(admin: dict = Depends(require_admin)):
    """Vráti zoznam všetkých registrovaných používateľov (iba pre admina)."""
    rows = fetch_all("SELECT id, meno, rola, vytvorene FROM pouzivatelia ORDER BY id ASC")
    return [PouzivatelResponse(id=r[0], meno=r[1], rola=r[2], vytvorene=r[3]) for r in rows]


@app.get("/pouzivatelia/{user_id}/stanice", response_model=List[StanicaResponse], tags=["Používatelia (Admin)"])
def get_user_stations(user_id: int, admin: dict = Depends(require_admin)):
    """Vráti stanice, ku ktorým má konkrétny používateľ prístup (M:N väzba)."""
    user = fetch_one("SELECT id FROM pouzivatelia WHERE id = ?", (user_id,))
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Používateľ neexistuje.")

    rows = fetch_all("""
        SELECT s.id, s.nazov, s.lokalita, s.nadmorska_vyska, s.vytvorene
        FROM stanice s
        JOIN pouzivatelia_stanice ps ON s.id = ps.stanica_id
        WHERE ps.pouzivatel_id = ?
        ORDER BY s.id ASC
    """, (user_id,))
    return [StanicaResponse(id=r[0], nazov=r[1], lokalita=r[2], nadmorska_vyska=r[3], vytvorene=r[4]) for r in rows]


@app.post("/pouzivatelia/{user_id}/stanice/{stanica_id}", status_code=status.HTTP_201_CREATED, tags=["Používatelia (Admin)"])
def assign_station_to_user(user_id: int, stanica_id: int, admin: dict = Depends(require_admin)):
    """Priradí používateľovi prístup k stanici (M:N spojenie)."""
    user = fetch_one("SELECT id FROM pouzivatelia WHERE id = ?", (user_id,))
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Používateľ neexistuje.")

    station = fetch_one("SELECT id FROM stanice WHERE id = ?", (stanica_id,))
    if not station:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stanica neexistuje.")

    existing = fetch_one(
        "SELECT 1 FROM pouzivatelia_stanice WHERE pouzivatel_id = ? AND stanica_id = ?",
        (user_id, stanica_id)
    )
    if existing:
        return {"sprava": "Stanica už bola priradená používateľovi."}

    execute_query(
        "INSERT INTO pouzivatelia_stanice (pouzivatel_id, stanica_id) VALUES (?, ?)",
        (user_id, stanica_id)
    )
    return {"sprava": f"Stanica ID {stanica_id} bola úspešne priradená používateľovi ID {user_id}."}


@app.delete("/pouzivatelia/{user_id}/stanice/{stanica_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Používatelia (Admin)"])
def remove_station_from_user(user_id: int, stanica_id: int, admin: dict = Depends(require_admin)):
    """Odoberie používateľovi prístup k stanici."""
    execute_query(
        "DELETE FROM pouzivatelia_stanice WHERE pouzivatel_id = ? AND stanica_id = ?",
        (user_id, stanica_id)
    )
    return None


# ==========================================
# 2. CRUD PRE ENTITU: STANICE
# ==========================================

@app.get("/stanice", response_model=List[StanicaResponse], tags=["Stanice"])
def get_stanice(current_user: dict = Depends(get_current_user)):
    """
    Zoznam staníc:
    - Admin vidí všetky meteostanice v systéme.
    - Člen vidí výhradne stanice, ku ktorým mu bol udelený prístup v M:N tabuľke.
    """
    if current_user["rola"] == ROLE_ADMIN:
        rows = fetch_all("SELECT id, nazov, lokalita, nadmorska_vyska, vytvorene FROM stanice ORDER BY id ASC")
    else:
        rows = fetch_all("""
            SELECT s.id, s.nazov, s.lokalita, s.nadmorska_vyska, s.vytvorene
            FROM stanice s
            JOIN pouzivatelia_stanice ps ON s.id = ps.stanica_id
            WHERE ps.pouzivatel_id = ?
            ORDER BY s.id ASC
        """, (current_user["id"],))

    return [StanicaResponse(id=r[0], nazov=r[1], lokalita=r[2], nadmorska_vyska=r[3], vytvorene=r[4]) for r in rows]


@app.get("/stanice/{stanica_id}", response_model=StanicaResponse, tags=["Stanice"])
def get_stanica(stanica_id: int, current_user: dict = Depends(get_current_user)):
    """Získanie detailu stanice s overením prístupu používateľa."""
    row = fetch_one("SELECT id, nazov, lokalita, nadmorska_vyska, vytvorene FROM stanice WHERE id = ?", (stanica_id,))
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Stanica s ID {stanica_id} nebola nájdená.")

    check_station_access(current_user, stanica_id)
    return StanicaResponse(id=row[0], nazov=row[1], lokalita=row[2], nadmorska_vyska=row[3], vytvorene=row[4])


@app.post("/stanice", response_model=StanicaResponse, status_code=status.HTTP_201_CREATED, tags=["Stanice"])
def create_stanica(stanica: StanicaCreate, admin: dict = Depends(require_admin)):
    """Vytvorenie novej meteostanice (iba pre admina)."""
    execute_query(
        "INSERT INTO stanice (nazov, lokalita, nadmorska_vyska) VALUES (?, ?, ?)",
        (stanica.nazov, stanica.lokalita, stanica.nadmorska_vyska or 0.0)
    )
    # Získame posledne vytvorenú stanicu
    row = fetch_one(
        "SELECT id, nazov, lokalita, nadmorska_vyska, vytvorene FROM stanice WHERE nazov = ? ORDER BY id DESC LIMIT 1",
        (stanica.nazov,)
    )
    return StanicaResponse(id=row[0], nazov=row[1], lokalita=row[2], nadmorska_vyska=row[3], vytvorene=row[4])


@app.put("/stanice/{stanica_id}", response_model=StanicaResponse, tags=["Stanice"])
def update_stanica(stanica_id: int, update_data: StanicaUpdate, admin: dict = Depends(require_admin)):
    """Úprava údajov existujúcej stanice (iba pre admina)."""
    existing = fetch_one("SELECT id, nazov, lokalita, nadmorska_vyska FROM stanice WHERE id = ?", (stanica_id,))
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Stanica s ID {stanica_id} nebola nájdená.")

    novy_nazov = update_data.nazov if update_data.nazov is not None else existing[1]
    nova_lokalita = update_data.lokalita if update_data.lokalita is not None else existing[2]
    nova_vyska = update_data.nadmorska_vyska if update_data.nadmorska_vyska is not None else existing[3]

    execute_query(
        "UPDATE stanice SET nazov = ?, lokalita = ?, nadmorska_vyska = ? WHERE id = ?",
        (novy_nazov, nova_lokalita, nova_vyska, stanica_id)
    )

    row = fetch_one("SELECT id, nazov, lokalita, nadmorska_vyska, vytvorene FROM stanice WHERE id = ?", (stanica_id,))
    return StanicaResponse(id=row[0], nazov=row[1], lokalita=row[2], nadmorska_vyska=row[3], vytvorene=row[4])


@app.delete("/stanice/{stanica_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Stanice"])
def delete_stanica(stanica_id: int, admin: dict = Depends(require_admin)):
    """Zmazanie stanice a kaskádovité prečistenie súvisiacich meraní a väzieb (iba admin)."""
    existing = fetch_one("SELECT id FROM stanice WHERE id = ?", (stanica_id,))
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Stanica s ID {stanica_id} nebola nájdená.")

    execute_query("DELETE FROM merania WHERE stanica_id = ?", (stanica_id,))
    execute_query("DELETE FROM pouzivatelia_stanice WHERE stanica_id = ?", (stanica_id,))
    execute_query("DELETE FROM stanice WHERE id = ?", (stanica_id,))
    return None


# ==========================================
# 3. CRUD PRE ENTITU: MERANIA
# ==========================================

@app.get("/merania", response_model=List[MeranieResponse], tags=["Merania"])
def get_merania(
    stanica_id: Optional[int] = Query(None, description="Filtrovať podľa ID stanice"),
    od_datumu: Optional[datetime] = Query(None, description="Začiatok časového intervalu"),
    do_datumu: Optional[datetime] = Query(None, description="Koniec časového intervalu"),
    current_user: dict = Depends(get_current_user)
):
    """
    Zoznam meraní s možnosťou filtrovania:
    - Ak je zadaná stanica, overí sa prístup používateľa (člen vidí len svoje stanice).
    - Ak stanica zadaná nie je, admin vidí všetky merania, člen vidí merania len zo svojich povolených staníc.
    """
    accessible_ids = _get_accessible_station_ids(current_user)
    if not accessible_ids:
        return []

    conditions = []
    params = []

    if stanica_id is not None:
        check_station_access(current_user, stanica_id)
        conditions.append("m.stanica_id = ?")
        params.append(stanica_id)
    else:
        placeholders = ", ".join(["?"] * len(accessible_ids))
        conditions.append(f"m.stanica_id IN ({placeholders})")
        params.extend(accessible_ids)

    if od_datumu is not None:
        conditions.append("m.cas >= ?")
        params.append(od_datumu)

    if do_datumu is not None:
        conditions.append("m.cas <= ?")
        params.append(do_datumu)

    where_clause = " WHERE " + " AND ".join(conditions) if conditions else ""
    query = f"""
        SELECT m.id, m.stanica_id, s.nazov, m.teplota, m.vlhkost, m.zrazky, m.cas
        FROM merania m
        JOIN stanice s ON m.stanica_id = s.id
        {where_clause}
        ORDER BY m.cas DESC
        LIMIT 500
    """

    rows = fetch_all(query, tuple(params))
    return [
        MeranieResponse(
            id=r[0],
            stanica_id=r[1],
            stanica_nazov=r[2],
            teplota=r[3],
            vlhkost=r[4],
            zrazky=r[5],
            cas=r[6]
        )
        for r in rows
    ]


@app.get("/merania/{meranie_id}", response_model=MeranieResponse, tags=["Merania"])
def get_meranie(meranie_id: int, current_user: dict = Depends(get_current_user)):
    """Detail konkrétneho merania s kontrolou prístupu."""
    row = fetch_one("""
        SELECT m.id, m.stanica_id, s.nazov, m.teplota, m.vlhkost, m.zrazky, m.cas
        FROM merania m
        JOIN stanice s ON m.stanica_id = s.id
        WHERE m.id = ?
    """, (meranie_id,))

    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Meranie s ID {meranie_id} nebolo nájdené.")

    check_station_access(current_user, row[1])
    return MeranieResponse(
        id=row[0],
        stanica_id=row[1],
        stanica_nazov=row[2],
        teplota=row[3],
        vlhkost=row[4],
        zrazky=row[5],
        cas=row[6]
    )


@app.post("/merania", response_model=MeranieResponse, status_code=status.HTTP_201_CREATED, tags=["Merania"])
def create_meranie(meranie: MeranieCreate, admin: dict = Depends(require_admin)):
    """Vloženie nového merania (iba pre admina)."""
    station = fetch_one("SELECT id, nazov FROM stanice WHERE id = ?", (meranie.stanica_id,))
    if not station:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Stanica s ID {meranie.stanica_id} neexistuje.")

    cas_merania = meranie.cas or datetime.now()
    execute_query(
        "INSERT INTO merania (stanica_id, teplota, vlhkost, zrazky, cas) VALUES (?, ?, ?, ?, ?)",
        (meranie.stanica_id, meranie.teplota, meranie.vlhkost, meranie.zrazky, cas_merania)
    )

    row = fetch_one(
        "SELECT id, stanica_id, teplota, vlhkost, zrazky, cas FROM merania WHERE stanica_id = ? ORDER BY id DESC LIMIT 1",
        (meranie.stanica_id,)
    )
    return MeranieResponse(
        id=row[0],
        stanica_id=row[1],
        stanica_nazov=station[1],
        teplota=row[2],
        vlhkost=row[3],
        zrazky=row[4],
        cas=row[5]
    )


@app.put("/merania/{meranie_id}", response_model=MeranieResponse, tags=["Merania"])
def update_meranie(meranie_id: int, meranie: MeranieUpdate, admin: dict = Depends(require_admin)):
    """Úprava nameraných údajov (iba pre admina)."""
    existing = fetch_one("SELECT id, stanica_id, teplota, vlhkost, zrazky, cas FROM merania WHERE id = ?", (meranie_id,))
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Meranie s ID {meranie_id} nebolo nájdené.")

    stanica_id = meranie.stanica_id if meranie.stanica_id is not None else existing[1]
    station = fetch_one("SELECT id, nazov FROM stanice WHERE id = ?", (stanica_id,))
    if not station:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Stanica s ID {stanica_id} neexistuje.")

    teplota = meranie.teplota if meranie.teplota is not None else existing[2]
    vlhkost = meranie.vlhkost if meranie.vlhkost is not None else existing[3]
    zrazky = meranie.zrazky if meranie.zrazky is not None else existing[4]
    cas = meranie.cas if meranie.cas is not None else existing[5]

    execute_query("""
        UPDATE merania
        SET stanica_id = ?, teplota = ?, vlhkost = ?, zrazky = ?, cas = ?
        WHERE id = ?
    """, (stanica_id, teplota, vlhkost, zrazky, cas, meranie_id))

    return MeranieResponse(
        id=meranie_id,
        stanica_id=stanica_id,
        stanica_nazov=station[1],
        teplota=teplota,
        vlhkost=vlhkost,
        zrazky=zrazky,
        cas=cas
    )


@app.delete("/merania/{meranie_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Merania"])
def delete_meranie(meranie_id: int, admin: dict = Depends(require_admin)):
    """Zmazanie konkrétneho merania (iba pre admina)."""
    existing = fetch_one("SELECT id FROM merania WHERE id = ?", (meranie_id,))
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Meranie s ID {meranie_id} nebolo nájdené.")

    execute_query("DELETE FROM merania WHERE id = ?", (meranie_id,))
    return None


# ==========================================
# 4. CSV IMPORT NAMERANÝCH DÁT
# ==========================================

@app.post("/merania/import-csv", response_model=CSVImportResult, tags=["Merania"])
async def import_merania_csv(
    file: UploadFile = File(...),
    admin: dict = Depends(require_admin)
):
    """
    Import nameraných údajov zo súboru CSV:
    - Overí formát súboru (.csv), inak vráti 422 Unprocessable Entity.
    - Každý záznam sa prísne validuje pomocou Pydantic modelu.
    - Chybné záznamy sa neuložia a vrátia sa v odpovedi s číslom riadku a zdôvodnením chyby.
    - Správne záznamy sa uložia do DuckDB.
    """
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Neplatný formát súboru. Očakáva sa súbor s príponou .csv."
        )

    try:
        content = await file.read()
        decoded = content.decode("utf-8-sig")  # ošetrí aj UTF-8 s BOM
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Súbor sa nepodarilo prečítať ako UTF-8 text: {str(e)}"
        )

    reader = csv.DictReader(io.StringIO(decoded))
    if not reader.fieldnames:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="CSV súbor je prázdny alebo neobsahuje platnú hlavičku."
        )

    platne_stanice = {row[0] for row in fetch_all("SELECT id FROM stanice")}

    platne_zaznamy = []
    chybne_zaznamy = []

    for idx, row in enumerate(reader, start=2):  # riadok 1 je hlavička
        try:
            # Overenie povinných stĺpcov
            if "stanica_id" not in row or "teplota" not in row or "vlhkost" not in row:
                raise ValueError("Chýbajú povinné stĺpce (vyžadované: stanica_id, teplota, vlhkost).")

            stanica_id_val = int(row["stanica_id"].strip())
            if stanica_id_val not in platne_stanice:
                raise ValueError(f"Stanica s ID {stanica_id_val} v databáze neexistuje.")

            teplota_val = float(row["teplota"].strip())
            vlhkost_val = float(row["vlhkost"].strip())
            zrazky_val = float(row.get("zrazky", "0").strip() or 0.0)

            cas_str = row.get("cas", "").strip()
            if cas_str:
                cas_val = datetime.fromisoformat(cas_str.replace("Z", ""))
            else:
                cas_val = datetime.now()

            # Pydantic validácia rozsahov
            meranie_obj = MeranieCreate(
                stanica_id=stanica_id_val,
                teplota=teplota_val,
                vlhkost=vlhkost_val,
                zrazky=zrazky_val,
                cas=cas_val
            )
            platne_zaznamy.append((
                meranie_obj.stanica_id,
                meranie_obj.teplota,
                meranie_obj.vlhkost,
                meranie_obj.zrazky,
                meranie_obj.cas
            ))

        except (ValueError, ValidationError) as ve:
            chybne_zaznamy.append(CSVImportErrorDetail(
                riadok=idx,
                chyba=str(ve),
                hodnoty=dict(row)
            ))
        except Exception as ex:
            chybne_zaznamy.append(CSVImportErrorDetail(
                riadok=idx,
                chyba=f"Neočakávaná chyba pri spracovaní: {str(ex)}",
                hodnoty=dict(row)
            ))

    # Uloženie všetkých platných riadkov do databázy
    if platne_zaznamy:
        with _db_lock:
            conn = get_db()
            try:
                conn.executemany(
                    "INSERT INTO merania (stanica_id, teplota, vlhkost, zrazky, cas) VALUES (?, ?, ?, ?, ?)",
                    platne_zaznamy
                )
                conn.commit()
            finally:
                conn.close()

    return CSVImportResult(
        uspesne=len(platne_zaznamy),
        chybne=len(chybne_zaznamy),
        chyby=chybne_zaznamy
    )


# ==========================================
# 5. ANALYTICKÉ ENDPOINTY (DUCKDB SQL)
# ==========================================

@app.get("/analytika/otazka1-hodinovy-priebeh", tags=["Analytika"])
def get_analytics_hourly(current_user: dict = Depends(get_current_user)):
    """
    Analytická otázka 1:
    Priemerná teplota a vlhkosť podľa stanice a hodiny dňa (0-23).
    Používa SQL agregačné funkcie DuckDB (EXTRACT, AVG, ROUND).
    """
    accessible_ids = _get_accessible_station_ids(current_user)
    if not accessible_ids:
        return []

    placeholders = ", ".join(["?"] * len(accessible_ids))
    query = f"""
        SELECT 
            s.id AS stanica_id,
            s.nazov AS stanica_nazov,
            EXTRACT(HOUR FROM m.cas) AS hodina,
            ROUND(AVG(m.teplota), 2) AS priemerna_teplota,
            ROUND(AVG(m.vlhkost), 2) AS priemerna_vlhkost,
            ROUND(AVG(m.zrazky), 2) AS priemerne_zrazky,
            COUNT(m.id) AS pocet_merani
        FROM merania m
        JOIN stanice s ON m.stanica_id = s.id
        WHERE m.stanica_id IN ({placeholders})
        GROUP BY s.id, s.nazov, EXTRACT(HOUR FROM m.cas)
        ORDER BY s.nazov, hodina ASC
    """
    rows = fetch_all(query, tuple(accessible_ids))
    return [
        {
            "stanica_id": r[0],
            "stanica_nazov": r[1],
            "hodina": int(r[2]),
            "priemerna_teplota": float(r[3]),
            "priemerna_vlhkost": float(r[4]),
            "priemerne_zrazky": float(r[5]),
            "pocet_merani": int(r[6])
        }
        for r in rows
    ]


@app.get("/analytika/otazka2-uhrn-zrazok", tags=["Analytika"])
def get_analytics_rainfall(current_user: dict = Depends(get_current_user)):
    """
    Analytická otázka 2:
    Porovnanie celkového úhrnu zrážok, maximálnych zrážok a priemernej vlhkosti medzi stanicami.
    Používa SQL agregačné funkcie DuckDB (SUM, MAX, AVG).
    """
    accessible_ids = _get_accessible_station_ids(current_user)
    if not accessible_ids:
        return []

    placeholders = ", ".join(["?"] * len(accessible_ids))
    query = f"""
        SELECT 
            s.id AS stanica_id,
            s.nazov AS stanica_nazov,
            s.lokalita,
            ROUND(SUM(m.zrazky), 2) AS celkove_zrazky,
            ROUND(MAX(m.zrazky), 2) AS max_jednorazove_zrazky,
            ROUND(AVG(m.vlhkost), 2) AS priemerna_vlhkost,
            COUNT(m.id) AS pocet_merani
        FROM stanice s
        JOIN merania m ON s.id = m.stanica_id
        WHERE s.id IN ({placeholders})
        GROUP BY s.id, s.nazov, s.lokalita
        ORDER BY celkove_zrazky DESC
    """
    rows = fetch_all(query, tuple(accessible_ids))
    return [
        {
            "stanica_id": r[0],
            "stanica_nazov": r[1],
            "lokalita": r[2],
            "celkove_zrazky": float(r[3] or 0.0),
            "max_jednorazove_zrazky": float(r[4] or 0.0),
            "priemerna_vlhkost": float(r[5] or 0.0),
            "pocet_merani": int(r[6])
        }
        for r in rows
    ]


@app.get("/analytika/otazka3-denne-extremy", tags=["Analytika"])
def get_analytics_daily_extremes(
    stanica_id: Optional[int] = Query(None, description="ID vybranej stanice"),
    current_user: dict = Depends(get_current_user)
):
    """
    Analytická otázka 3:
    Časový vývoj teploty a denné teplotné extrémy (MIN, AVG, MAX) a úhrn zrážok v jednotlivých dňoch.
    """
    accessible_ids = _get_accessible_station_ids(current_user)
    if not accessible_ids:
        return []

    if stanica_id is not None:
        check_station_access(current_user, stanica_id)
        target_ids = [stanica_id]
    else:
        target_ids = accessible_ids

    placeholders = ", ".join(["?"] * len(target_ids))
    query = f"""
        SELECT 
            s.nazov AS stanica_nazov,
            CAST(m.cas AS DATE) AS datum,
            ROUND(MIN(m.teplota), 2) AS min_teplota,
            ROUND(AVG(m.teplota), 2) AS priemerna_teplota,
            ROUND(MAX(m.teplota), 2) AS max_teplota,
            ROUND(SUM(m.zrazky), 2) AS denne_zrazky,
            COUNT(m.id) AS pocet_merani
        FROM merania m
        JOIN stanice s ON m.stanica_id = s.id
        WHERE m.stanica_id IN ({placeholders})
        GROUP BY s.nazov, CAST(m.cas AS DATE)
        ORDER BY datum ASC, s.nazov ASC
    """
    rows = fetch_all(query, tuple(target_ids))
    return [
        {
            "stanica_nazov": r[0],
            "datum": str(r[1]),
            "min_teplota": float(r[2]),
            "priemerna_teplota": float(r[3]),
            "max_teplota": float(r[4]),
            "denne_zrazky": float(r[5] or 0.0),
            "pocet_merani": int(r[6])
        }
        for r in rows
    ]
