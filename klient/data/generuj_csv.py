# klient/data/generuj_csv.py
"""
Generátor testovacích dát pre hromadný CSV import do Meteostanice.
Vygeneruje 1000 záznamov meraní:
- 995 platných realistických meraní rozložených medzi stanice v databáze.
- 5 zámerne chybných záznamov na otestovanie validačného mechanizmu API:
  1. Riadok 52: Neexistujúce ID stanice (999)
  2. Riadok 202: Príliš vysoká teplota (125.0 °C > 65.0 °C)
  3. Riadok 452: Príliš vysoká vlhkosť (180.0 % > 100.0 %)
  4. Riadok 702: Príliš nízka teplota (-95.0 °C < -60.0 °C)
  5. Riadok 902: Neexistujúce ID stanice (8888)
"""

import csv
import os
import random
from datetime import datetime, timedelta
import duckdb

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(os.path.dirname(SCRIPT_DIR))
DB_PATH = os.path.join(PROJECT_DIR, "meteostanica.duckdb")
OUTPUT_PATH = os.path.join(SCRIPT_DIR, "merania_1000.csv")


def generuj_1000_zaznamov():
    # Získame existujúce ID staníc z databázy (alebo fallback [1, 2, 3])
    station_ids = [1, 2, 3]
    if os.path.exists(DB_PATH):
        try:
            con = duckdb.connect(DB_PATH, read_only=True)
            db_ids = [r[0] for r in con.execute("SELECT id FROM stanice ORDER BY id").fetchall()]
            con.close()
            if db_ids:
                station_ids = db_ids
        except Exception:
            pass

    start_date = datetime(2026, 9, 1, 0, 0, 0)
    records = []
    total_rows = 1000

    error_map = {
        50: {"stanica_id": 999, "teplota": 18.5, "vlhkost": 60.0, "zrazky": 0.0, "popis": "Neexistujúca stanica ID 999"},
        200: {"stanica_id": station_ids[0], "teplota": 125.0, "vlhkost": 55.0, "zrazky": 0.0, "popis": "Extrémna teplota 125 °C (max 65 °C)"},
        450: {"stanica_id": station_ids[1 % len(station_ids)], "teplota": 12.0, "vlhkost": 180.0, "zrazky": 2.5, "popis": "Vlhkosť 180 % (max 100 %)"},
        700: {"stanica_id": station_ids[2 % len(station_ids)], "teplota": -95.0, "vlhkost": 70.0, "zrazky": 0.0, "popis": "Extrémny mráz -95 °C (min -60 °C)"},
        900: {"stanica_id": 8888, "teplota": 20.0, "vlhkost": 45.0, "zrazky": 1.0, "popis": "Neexistujúca stanica ID 8888"},
    }

    for i in range(total_rows):
        current_time = start_date + timedelta(hours=i)

        if i in error_map:
            err = error_map[i]
            records.append({
                "stanica_id": err["stanica_id"],
                "teplota": err["teplota"],
                "vlhkost": err["vlhkost"],
                "zrazky": err["zrazky"],
                "cas": current_time.isoformat()
            })
            continue

        st_id = random.choice(station_ids)
        hour = current_time.hour

        # Rôzne charakteristiky podľa stanice
        if st_id == 2:  # Horské prostredie
            base_temp = 2.0
            rain_chance = 0.28
        elif st_id == 1:  # Bratislava
            base_temp = 16.5
            rain_chance = 0.14
        else:
            base_temp = 15.0
            rain_chance = 0.17

        daily_cycle = -3.5 + 7.0 * (hour / 24.0)
        noise = random.uniform(-1.5, 1.5)
        temp = round(base_temp + daily_cycle + noise, 1)

        humidity = round(max(25.0, min(99.0, 75.0 - (daily_cycle * 2.5) + random.uniform(-5.0, 5.0))), 1)

        if random.random() < rain_chance:
            rain = round(random.uniform(0.1, 8.5), 1)
        else:
            rain = 0.0

        records.append({
            "stanica_id": st_id,
            "teplota": temp,
            "vlhkost": humidity,
            "zrazky": rain,
            "cas": current_time.isoformat()
        })

    with open(OUTPUT_PATH, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["stanica_id", "teplota", "vlhkost", "zrazky", "cas"])
        writer.writeheader()
        writer.writerows(records)

    print(f"Úspešne vygenerovaných {len(records)} riadkov do súboru: {OUTPUT_PATH}")
    print(f"Platných riadkov: {total_rows - len(error_map)}, Zámerne chybných riadkov: {len(error_map)}")


if __name__ == "__main__":
    generuj_1000_zaznamov()
