# klient/app.py
"""
Prezentačná vrstva aplikácie Meteostanica v knižnici Streamlit.
Aplikácia pracuje s dátami výhradne volaním FastAPI servera.
"""

import sys
from pathlib import Path
from datetime import datetime
import requests
import pandas as pd
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

try:
    from klient.analytika import zobraz_analytiku
except ModuleNotFoundError:
    from analytika import zobraz_analytiku

API_URL = "http://127.0.0.1:8000"

st.set_page_config(
    page_title="Meteostanica",
    page_icon="🌤️",
    layout="wide",
    initial_sidebar_state="expanded"
)

if "token" not in st.session_state:
    st.session_state.token = None
if "user" not in st.session_state:
    st.session_state.user = None
if "rola" not in st.session_state:
    st.session_state.rola = None


def get_headers():
    """Vráti hlavičky s Bearer tokenom pre HTTP požiadavky na API."""
    if st.session_state.token:
        return {"Authorization": f"Bearer {st.session_state.token}"}
    return {}


# ==========================================
# BOČNÝ PANEL: AUTENTIFIKÁCIA
# ==========================================
st.sidebar.title("🌤️ Meteostanica")

if not st.session_state.token:
    tab_login, tab_register = st.sidebar.tabs(["Prihlásenie", "Registrácia"])

    with tab_login:
        with st.form("form_login"):
            meno = st.text_input("Používateľské meno", placeholder="Zadajte meno")
            heslo = st.text_input("Heslo", type="password", placeholder="Zadajte heslo")
            btn_login = st.form_submit_button("Prihlásiť sa", use_container_width=True)

            if btn_login:
                try:
                    res = requests.post(
                        f"{API_URL}/auth/login",
                        json={"meno": meno, "heslo": heslo}
                    )
                    if res.status_code == 200:
                        data = res.json()
                        st.session_state.token = data["access_token"]
                        st.session_state.user = data["meno"]
                        st.session_state.rola = data["rola"]
                        st.rerun()
                    else:
                        st.sidebar.error(res.json().get("detail", "Nesprávne prihlasovacie údaje."))
                except requests.exceptions.ConnectionError:
                    st.sidebar.error("FastAPI server nie je dostupný (http://127.0.0.1:8000).")

    with tab_register:
        with st.form("form_register"):
            reg_meno = st.text_input("Používateľské meno", placeholder="Min. 3 znaky")
            reg_heslo = st.text_input("Heslo", type="password", placeholder="Min. 6 znakov")
            reg_rola = st.selectbox("Rola", ["clen", "admin"])
            btn_reg = st.form_submit_button("Zaregistrovať sa", use_container_width=True)

            if btn_reg:
                try:
                    res = requests.post(
                        f"{API_URL}/auth/register",
                        json={"meno": reg_meno, "heslo": reg_heslo, "rola": reg_rola}
                    )
                    if res.status_code == 201:
                        st.sidebar.success("Registrácia úspešná. Môžete sa prihlásiť.")
                    else:
                        detail = res.json().get("detail", "Chyba registrácie.")
                        st.sidebar.error(detail)
                except requests.exceptions.ConnectionError:
                    st.sidebar.error("FastAPI server nie je dostupný.")

else:
    st.sidebar.write(f"Používateľ: **{st.session_state.user}**")
    st.sidebar.write(f"Rola: `{st.session_state.rola}`")

    if st.sidebar.button("Odhlásiť sa", use_container_width=True):
        st.session_state.token = None
        st.session_state.user = None
        st.session_state.rola = None
        st.rerun()


# ==========================================
# HLAVNÝ OBSAH APLIKÁCIE
# ==========================================
if not st.session_state.token:
    st.title("🌤️ Meteostanica")
    st.info("Pre pokračovanie sa prihláste v bočnom paneli.")
    st.stop()

headers = get_headers()
is_admin = (st.session_state.rola == "admin")

nav_options = ["📋 Prehľad staníc", "🌡️ Namerané dáta", "📊 Analytika"]
if is_admin:
    nav_options.append("⚙️ Administrácia")

zvolena_sekcia = st.sidebar.radio("Navigácia", nav_options)


# ==========================================
# 1. PREHĽAD STANÍC
# ==========================================
if zvolena_sekcia == "📋 Prehľad staníc":
    st.title("📋 Prehľad staníc")

    try:
        res = requests.get(f"{API_URL}/stanice", headers=headers)
        if res.status_code == 200:
            stanice = res.json()
            if stanice:
                df_stanice = pd.DataFrame(stanice).rename(columns={
                    "id": "ID",
                    "nazov": "Názov stanice",
                    "lokalita": "Lokalita",
                    "nadmorska_vyska": "Nadmorská výška (m)",
                    "vytvorene": "Vytvorené"
                })
                st.dataframe(df_stanice, use_container_width=True)

                col1, col2 = st.columns(2)
                col1.metric("Počet staníc", len(stanice))
                priem_vyska = round(df_stanice["Nadmorská výška (m)"].mean(), 1)
                col2.metric("Priemerná nadmorská výška", f"{priem_vyska} m")
            else:
                st.info("Žiadne stanice nie sú k dispozícii.")
        elif res.status_code == 401:
            st.error("Relácia vypršala, prihláste sa znova.")
        else:
            st.error(f"Chyba servera: {res.text}")
    except requests.exceptions.RequestException as e:
        st.error(f"Chyba spojenia: {e}")


# ==========================================
# 2. NAMERANÉ DÁTA S FILTRAMI
# ==========================================
elif zvolena_sekcia == "🌡️ Namerané dáta":
    st.title("🌡️ Namerané dáta")

    stanice_map = {}
    try:
        stanice_res = requests.get(f"{API_URL}/stanice", headers=headers)
        if stanice_res.status_code == 200:
            for s in stanice_res.json():
                stanice_map[f"{s['nazov']} ({s['lokalita']})"] = s["id"]
    except requests.exceptions.RequestException:
        pass

    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1:
        vybrana_stanica = st.selectbox("Stanica", ["Všetky"] + list(stanice_map.keys()))
    with col_f2:
        datum_od = st.date_input("Dátum od", value=None)
    with col_f3:
        datum_do = st.date_input("Dátum do", value=None)

    params = {}
    if vybrana_stanica != "Všetky":
        params["stanica_id"] = stanice_map[vybrana_stanica]
    if datum_od:
        params["od_datumu"] = f"{datum_od}T00:00:00"
    if datum_do:
        params["do_datumu"] = f"{datum_do}T23:59:59"

    try:
        res = requests.get(f"{API_URL}/merania", headers=headers, params=params)
        if res.status_code == 200:
            merania = res.json()
            if merania:
                df = pd.DataFrame(merania)
                df["cas"] = pd.to_datetime(df["cas"])

                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Počet záznamov", len(df))
                m2.metric("Priemerná teplota", f"{round(df['teplota'].mean(), 1)} °C")
                m3.metric("Priemerná vlhkosť", f"{round(df['vlhkost'].mean(), 1)} %")
                m4.metric("Úhrn zrážok", f"{round(df['zrazky'].sum(), 1)} mm")

                df_display = df.rename(columns={
                    "id": "ID",
                    "stanica_nazov": "Stanica",
                    "teplota": "Teplota (°C)",
                    "vlhkost": "Vlhkosť (%)",
                    "zrazky": "Zrážky (mm)",
                    "cas": "Čas"
                })[["ID", "Stanica", "Teplota (°C)", "Vlhkosť (%)", "Zrážky (mm)", "Čas"]]

                st.dataframe(df_display, use_container_width=True, height=450)
            else:
                st.info("Pre zvolené filtre neboli nájdené žiadne záznamy.")
        elif res.status_code == 403:
            st.error("Nemáte oprávnenie pre túto stanicu.")
        else:
            st.error(f"Chyba servera: {res.text}")
    except requests.exceptions.RequestException as e:
        st.error(f"Chyba spojenia: {e}")


# ==========================================
# 3. ANALYTIKA A GRAFY
# ==========================================
elif zvolena_sekcia == "📊 Analytika":
    zobraz_analytiku(API_URL, headers)


# ==========================================
# 4. ADMINISTRÁCIA (IBA PRE ADMINA)
# ==========================================
elif zvolena_sekcia == "⚙️ Administrácia":
    if not is_admin:
        st.error("Prístup vyhradený iba pre rolu admin.")
        st.stop()

    st.title("⚙️ Administrácia")

    tab_stanice, tab_merania, tab_import, tab_pristupy = st.tabs([
        "Stanice",
        "Merania",
        "CSV Import",
        "Prístupy používateľov"
    ])

    # -------------------------------------------------------------
    # STANICE (POST, PUT, DELETE)
    # -------------------------------------------------------------
    with tab_stanice:
        col_st1, col_st2 = st.columns(2)

        with col_st1:
            st.subheader("Pridať stanicu")
            with st.form("form_add_station"):
                novy_nazov = st.text_input("Názov stanice")
                nova_lokalita = st.text_input("Lokalita")
                nova_vyska = st.number_input("Nadmorská výška (m)", value=300.0, step=10.0)
                if st.form_submit_button("Vytvoriť stanicu"):
                    if novy_nazov and nova_lokalita:
                        r = requests.post(
                            f"{API_URL}/stanice",
                            headers=headers,
                            json={"nazov": novy_nazov, "lokalita": nova_lokalita, "nadmorska_vyska": nova_vyska}
                        )
                        if r.status_code == 201:
                            st.success(f"Stanica '{novy_nazov}' bola vytvorená.")
                            st.rerun()
                        else:
                            st.error(f"Chyba: {r.text}")
                    else:
                        st.warning("Vyplňte názov a lokalitu.")

        with col_st2:
            st.subheader("Upraviť alebo zmazať stanicu")
            stanice_res = requests.get(f"{API_URL}/stanice", headers=headers)
            if stanice_res.status_code == 200 and stanice_res.json():
                s_list = stanice_res.json()
                s_dict = {f"[{s['id']}] {s['nazov']} ({s['lokalita']})": s for s in s_list}
                vybrana = st.selectbox("Vyberte stanicu", list(s_dict.keys()), key="select_edit_st")
                obj = s_dict[vybrana]

                with st.form("form_edit_station"):
                    edit_nazov = st.text_input("Názov", value=obj["nazov"])
                    edit_lokalita = st.text_input("Lokalita", value=obj["lokalita"])
                    edit_vyska = st.number_input("Nadmorská výška (m)", value=float(obj["nadmorska_vyska"]))
                    if st.form_submit_button("Uložiť zmeny"):
                        r = requests.put(
                            f"{API_URL}/stanice/{obj['id']}",
                            headers=headers,
                            json={"nazov": edit_nazov, "lokalita": edit_lokalita, "nadmorska_vyska": edit_vyska}
                        )
                        if r.status_code == 200:
                            st.success("Stanica bola upravená.")
                            st.rerun()
                        else:
                            st.error(f"Chyba: {r.text}")

                if st.button("Zmazať vybranú stanicu", type="primary"):
                    r = requests.delete(f"{API_URL}/stanice/{obj['id']}", headers=headers)
                    if r.status_code == 204:
                        st.success("Stanica bola zmazaná.")
                        st.rerun()
                    else:
                        st.error(f"Chyba: {r.text}")

    # -------------------------------------------------------------
    # MERANIA (POST, PUT, DELETE)
    # -------------------------------------------------------------
    with tab_merania:
        col_m1, col_m2, col_m3 = st.columns(3)

        stanice_res = requests.get(f"{API_URL}/stanice", headers=headers)
        stanice_opts = {f"[{s['id']}] {s['nazov']}": s["id"] for s in stanice_res.json()} if stanice_res.status_code == 200 else {}

        with col_m1:
            st.subheader("Pridať meranie")
            if stanice_opts:
                with st.form("form_add_measurement"):
                    st_vyber = st.selectbox("Stanica", list(stanice_opts.keys()))
                    teplota_in = st.number_input("Teplota (°C)", value=15.0, min_value=-60.0, max_value=65.0, step=0.1)
                    vlhkost_in = st.number_input("Vlhkosť (%)", value=60.0, min_value=0.0, max_value=100.0, step=1.0)
                    zrazky_in = st.number_input("Zrážky (mm)", value=0.0, min_value=0.0, max_value=500.0, step=0.1)
                    cas_in = st.text_input("Čas (ISO)", value=datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
                    if st.form_submit_button("Uložiť meranie"):
                        payload = {
                            "stanica_id": stanice_opts[st_vyber],
                            "teplota": teplota_in,
                            "vlhkost": vlhkost_in,
                            "zrazky": zrazky_in,
                            "cas": cas_in if cas_in else None
                        }
                        r = requests.post(f"{API_URL}/merania", headers=headers, json=payload)
                        if r.status_code == 201:
                            st.success("Meranie bolo uložené.")
                        else:
                            st.error(f"Chyba: {r.text}")

        with col_m2:
            st.subheader("Upraviť meranie")
            with st.form("form_edit_measurement"):
                edit_id = st.number_input("ID merania", min_value=1, step=1)
                edit_teplota = st.number_input("Nová teplota (°C)", value=15.0, min_value=-60.0, max_value=65.0, step=0.1)
                edit_vlhkost = st.number_input("Nová vlhkosť (%)", value=60.0, min_value=0.0, max_value=100.0, step=1.0)
                edit_zrazky = st.number_input("Nové zrážky (mm)", value=0.0, min_value=0.0, max_value=500.0, step=0.1)
                if st.form_submit_button("Aktualizovať meranie"):
                    payload = {
                        "teplota": edit_teplota,
                        "vlhkost": edit_vlhkost,
                        "zrazky": edit_zrazky
                    }
                    r = requests.put(f"{API_URL}/merania/{edit_id}", headers=headers, json=payload)
                    if r.status_code == 200:
                        st.success(f"Meranie ID {edit_id} bolo aktualizované.")
                    else:
                        st.error(f"Chyba: {r.text}")

        with col_m3:
            st.subheader("Zmazať meranie")
            with st.form("form_del_measurement"):
                del_id = st.number_input("ID merania", min_value=1, step=1, key="del_meranie_id")
                if st.form_submit_button("Zmazať meranie", type="primary"):
                    r = requests.delete(f"{API_URL}/merania/{del_id}", headers=headers)
                    if r.status_code == 204:
                        st.success(f"Meranie ID {del_id} bolo zmazané.")
                    else:
                        st.error(f"Chyba: {r.text}")

    # -------------------------------------------------------------
    # CSV IMPORT
    # -------------------------------------------------------------
    with tab_import:
        st.subheader("Import meraní z CSV")

        col_d1, col_d2 = st.columns(2)
        try:
            with open("klient/data/merania_vzor.csv", "rb") as f_vzor:
                col_d1.download_button(
                    "Vzorový CSV (8 riadkov)",
                    data=f_vzor.read(),
                    file_name="merania_vzor.csv",
                    mime="text/csv",
                    use_container_width=True
                )
        except Exception:
            pass

        try:
            with open("klient/data/merania_1000.csv", "rb") as f_1000:
                col_d2.download_button(
                    "Testovací CSV (1000 riadkov)",
                    data=f_1000.read(),
                    file_name="merania_1000.csv",
                    mime="text/csv",
                    use_container_width=True
                )
        except Exception:
            pass

        uploaded_file = st.file_uploader("Vyberte súbor (.csv)", type=["csv"])

        if uploaded_file is not None:
            try:
                df_preview = pd.read_csv(uploaded_file)
                st.dataframe(df_preview.head(5), use_container_width=True)
                uploaded_file.seek(0)
            except Exception as e:
                st.warning(f"Náhľad nedostupný: {e}")

            if st.button("Importovať CSV"):
                files = {"file": (uploaded_file.name, uploaded_file.getvalue(), "text/csv")}
                with st.spinner("Prebieha validácia a import..."):
                    res = requests.post(f"{API_URL}/merania/import-csv", headers=headers, files=files)

                if res.status_code == 200:
                    vysledok = res.json()
                    st.success(f"Úspešne importovaných: {vysledok['uspesne']}")

                    if vysledok["chybne"] > 0:
                        st.error(f"Zamietnutých riadkov: {vysledok['chybne']}")
                        chyby_list = [
                            {
                                "Riadok": ch["riadok"],
                                "Dôvod": ch["chyba"],
                                "Hodnoty": str(ch["hodnoty"])
                            }
                            for ch in vysledok["chyby"]
                        ]
                        st.dataframe(pd.DataFrame(chyby_list), use_container_width=True)
                elif res.status_code == 422:
                    st.error(f"Neplatný formát: {res.json().get('detail')}")
                else:
                    st.error(f"Chyba servera ({res.status_code}): {res.text}")

    # -------------------------------------------------------------
    # M:N PRÍSTUPY POUŽÍVATEĽOV K STANICIAM
    # -------------------------------------------------------------
    with tab_pristupy:
        st.subheader("Prístupy používateľov k staniciam")

        users_res = requests.get(f"{API_URL}/pouzivatelia", headers=headers)
        if users_res.status_code == 200:
            users = users_res.json()
            users_map = {f"[{u['id']}] {u['meno']} ({u['rola']})": u for u in users}

            sel_user_label = st.selectbox("Používateľ", list(users_map.keys()))
            sel_user = users_map[sel_user_label]

            u_st_res = requests.get(f"{API_URL}/pouzivatelia/{sel_user['id']}/stanice", headers=headers)
            priradene = u_st_res.json() if u_st_res.status_code == 200 else []
            priradene_ids = {s["id"] for s in priradene}

            col_u1, col_u2 = st.columns(2)
            with col_u1:
                st.write(f"Priradené stanice ({sel_user['meno']}):")
                if priradene:
                    for s in priradene:
                        c1, c2 = st.columns([3, 1])
                        c1.write(f"• {s['nazov']} ({s['lokalita']})")
                        if c2.button("Odobrať", key=f"del_ps_{sel_user['id']}_{s['id']}"):
                            requests.delete(f"{API_URL}/pouzivatelia/{sel_user['id']}/stanice/{s['id']}", headers=headers)
                            st.rerun()
                else:
                    st.info("Žiadne priradené stanice.")

            with col_u2:
                st.write("Priradiť stanicu:")
                all_st_res = requests.get(f"{API_URL}/stanice", headers=headers)
                if all_st_res.status_code == 200:
                    dostupne = [s for s in all_st_res.json() if s["id"] not in priradene_ids]
                    if dostupne:
                        moznosti = {f"{s['nazov']} ({s['lokalita']})": s["id"] for s in dostupne}
                        vybrana_st = st.selectbox("Stanica", list(moznosti.keys()))
                        if st.button("Priradiť prístup"):
                            requests.post(
                                f"{API_URL}/pouzivatelia/{sel_user['id']}/stanice/{moznosti[vybrana_st]}",
                                headers=headers
                            )
                            st.success("Prístup priradený.")
                            st.rerun()
                    else:
                        st.info("Používateľ má prístup ku všetkým staniciam.")
