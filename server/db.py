# server/db.py
"""
Dátová vrstva aplikácie Meteostanica.
Používa databázu DuckDB. Súbor .duckdb otvára výhradne server.
Všetky SQL dopyty sú prísne parametrizované (?), aby sa zamedzilo SQL injection.
"""

import os
from pathlib import Path
import threading
from datetime import datetime, timedelta
import random
import bcrypt
import duckdb

# Absolútna cesta k súboru databázy v koreňovom priečinku projektu
BASE_DIR = Path(__file__).resolve().parent.parent
DB_FILE = os.getenv("DB_FILE", str(BASE_DIR / "meteostanica.duckdb"))
_db_lock = threading.Lock()


def get_db():
    """
    Vytvorí a vráti pripojenie k DuckDB databáze.
    Súbor .duckdb spracováva výhradne server.
    """
    return duckdb.connect(DB_FILE)


def execute_query(query: str, params: tuple = ()) -> None:
    """
    Vykoná zápisový/úpravový SQL dopyt (INSERT, UPDATE, DELETE) s parametrami (?).
    Chráni pred SQL injection pomocou prísnej parametrizácie.
    """
    with _db_lock:
        conn = get_db()
        try:
            conn.execute(query, params)
            conn.commit()
        finally:
            conn.close()


def fetch_all(query: str, params: tuple = ()) -> list:
    """
    Vykoná SELECT dopyt s parametrami (?) a vráti všetky nájdené riadky ako zoznam n-tíc.
    """
    with _db_lock:
        conn = get_db()
        try:
            return conn.execute(query, params).fetchall()
        finally:
            conn.close()


def fetch_one(query: str, params: tuple = ()):
    """
    Vykoná SELECT dopyt s parametrami (?) a vráti prvý nájdený riadok alebo None.
    """
    with _db_lock:
        conn = get_db()
        try:
            return conn.execute(query, params).fetchone()
        finally:
            conn.close()


def init_db(db_path: str = DB_FILE):
    """
    Inicializuje databázovú schému:
    - Vytvorí sekvencie pre autoincrement ID.
    - Vytvorí minimálne 3 hlavné tabuľky: 'pouzivatelia', 'stanice', 'merania'.
    - Vytvorí M:N väzbu cez spojovaciu tabuľku 'pouzivatelia_stanice'.
    """
    with _db_lock:
        conn = duckdb.connect(db_path)
        try:
            # 1. Sekvencie pre autoincrement
            conn.execute("CREATE SEQUENCE IF NOT EXISTS seq_pouzivatelia_id START 1;")
            conn.execute("CREATE SEQUENCE IF NOT EXISTS seq_stanice_id START 1;")
            conn.execute("CREATE SEQUENCE IF NOT EXISTS seq_merania_id START 1;")

            # 2. Tabuľka: pouzivatelia
            conn.execute("""
                CREATE TABLE IF NOT EXISTS pouzivatelia (
                    id INTEGER PRIMARY KEY DEFAULT nextval('seq_pouzivatelia_id'),
                    meno VARCHAR UNIQUE NOT NULL,
                    heslo_hash VARCHAR NOT NULL,
                    rola VARCHAR NOT NULL,
                    vytvorene TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)

            # 3. Tabuľka: stanice
            conn.execute("""
                CREATE TABLE IF NOT EXISTS stanice (
                    id INTEGER PRIMARY KEY DEFAULT nextval('seq_stanice_id'),
                    nazov VARCHAR NOT NULL,
                    lokalita VARCHAR NOT NULL,
                    nadmorska_vyska DOUBLE DEFAULT 0.0,
                    vytvorene TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)

            # 4. Tabuľka: merania (1:N väzba na stanice)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS merania (
                    id INTEGER PRIMARY KEY DEFAULT nextval('seq_merania_id'),
                    stanica_id INTEGER NOT NULL,
                    teplota DOUBLE NOT NULL,
                    vlhkost DOUBLE NOT NULL,
                    zrazky DOUBLE NOT NULL DEFAULT 0.0,
                    cas TIMESTAMP NOT NULL,
                    FOREIGN KEY (stanica_id) REFERENCES stanice(id)
                );
            """)

            # 5. Spojovacia tabuľka M:N: pouzivatelia_stanice
            # Umožňuje definovať, ku ktorým staniciam má daný používateľ prístup
            conn.execute("""
                CREATE TABLE IF NOT EXISTS pouzivatelia_stanice (
                    pouzivatel_id INTEGER NOT NULL,
                    stanica_id INTEGER NOT NULL,
                    PRIMARY KEY (pouzivatel_id, stanica_id),
                    FOREIGN KEY (pouzivatel_id) REFERENCES pouzivatelia(id),
                    FOREIGN KEY (stanica_id) REFERENCES stanice(id)
                );
            """)

            conn.commit()
        finally:
            conn.close()


def _hash_hesla(heslo: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(heslo.encode("utf-8"), salt).decode("utf-8")


def seed_data(db_path: str = DB_FILE):
    """
    Naplní databázu počiatočnými dátami, ak je prázdna:
    - Používatelia: admin (admin123), clen (clen123)
    - Stanice: Bratislava - Koliba, Lomnický štít, Košice - Letisko
    - M:N priradenie: používateľ 'clen' vidí len stanice 1 a 2
    - Namerané dáta za posledných niekoľko dní pre analytiku a grafy
    """
    with _db_lock:
        conn = duckdb.connect(db_path)
        try:
            # Overíme existenciu používateľov
            user_count = conn.execute("SELECT COUNT(*) FROM pouzivatelia").fetchone()[0]
            if user_count == 0:
                admin_hash = _hash_hesla("admin123")
                clen_hash = _hash_hesla("clen123")

                conn.execute(
                    "INSERT INTO pouzivatelia (meno, heslo_hash, rola) VALUES (?, ?, ?)",
                    ("admin", admin_hash, "admin")
                )
                conn.execute(
                    "INSERT INTO pouzivatelia (meno, heslo_hash, rola) VALUES (?, ?, ?)",
                    ("clen", clen_hash, "clen")
                )

            # Overíme existenciu staníc
            station_count = conn.execute("SELECT COUNT(*) FROM stanice").fetchone()[0]
            if station_count == 0:
                conn.execute(
                    "INSERT INTO stanice (nazov, lokalita, nadmorska_vyska) VALUES (?, ?, ?)",
                    ("Bratislava - Koliba", "Bratislava", 285.0)
                )
                conn.execute(
                    "INSERT INTO stanice (nazov, lokalita, nadmorska_vyska) VALUES (?, ?, ?)",
                    ("Lomnický štít", "Vysoké Tatry", 2634.0)
                )
                conn.execute(
                    "INSERT INTO stanice (nazov, lokalita, nadmorska_vyska) VALUES (?, ?, ?)",
                    ("Košice - Letisko", "Košice", 230.0)
                )

            # Nastavíme M:N prístupy pre používateľa 'clen' (len stanica 1 a 2)
            clen_row = conn.execute("SELECT id FROM pouzivatelia WHERE meno = ?", ("clen",)).fetchone()
            if clen_row:
                clen_id = clen_row[0]
                ps_count = conn.execute(
                    "SELECT COUNT(*) FROM pouzivatelia_stanice WHERE pouzivatel_id = ?",
                    (clen_id,)
                ).fetchone()[0]

                if ps_count == 0:
                    stations = conn.execute("SELECT id FROM stanice ORDER BY id LIMIT 2").fetchall()
                    for st in stations:
                        conn.execute(
                            "INSERT INTO pouzivatelia_stanice (pouzivatel_id, stanica_id) VALUES (?, ?)",
                            (clen_id, st[0])
                        )

            # Namerané dáta: ak ešte nie sú merania, vygenerujeme realistické hodnoty za posledných 5 dní
            meas_count = conn.execute("SELECT COUNT(*) FROM merania").fetchone()[0]
            if meas_count == 0:
                stations = conn.execute("SELECT id, nazov FROM stanice").fetchall()
                base_time = datetime.now().replace(minute=0, second=0, microsecond=0) - timedelta(days=5)

                records = []
                for s_id, s_nazov in stations:
                    # Rôzne klimatické podmienky pre rôzne stanice
                    if "Lomnický" in s_nazov:
                        base_temp = -2.0
                        rain_prob = 0.35
                    elif "Bratislava" in s_nazov:
                        base_temp = 17.0
                        rain_prob = 0.15
                    else:
                        base_temp = 15.0
                        rain_prob = 0.20

                    for step in range(5 * 24):  # každú hodinu za 5 dní
                        curr_time = base_time + timedelta(hours=step)
                        hour = curr_time.hour
                        # Denný chod teploty (chladnejšie ráno okolo 5:00, najteplejšie o 14:00)
                        temp_variation = -4.0 + 8.0 * ((hour - 4) % 24) / 12.0 if 4 <= hour <= 16 else 4.0 - 8.0 * ((hour - 16) % 24) / 12.0
                        noise = random.uniform(-1.0, 1.0)
                        temp = round(base_temp + temp_variation + noise, 1)

                        # Vlhkosť nepriamo úmerná teplote
                        vlhkost = round(max(30.0, min(98.0, 75.0 - (temp_variation * 3.0) + random.uniform(-5, 5))), 1)

                        # Zrážky v mm
                        if random.random() < rain_prob:
                            zrazky = round(random.uniform(0.2, 7.5), 1)
                        else:
                            zrazky = 0.0

                        records.append((s_id, temp, vlhkost, zrazky, curr_time))

                conn.executemany(
                    "INSERT INTO merania (stanica_id, teplota, vlhkost, zrazky, cas) VALUES (?, ?, ?, ?, ?)",
                    records
                )

            conn.commit()
        finally:
            conn.close()


if __name__ == "__main__":
    init_db()
    seed_data()
    print("Databáza DuckDB bola úspešne inicializovaná a naplnená štartovacími dátami.")
