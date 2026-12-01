# klient/analytika.py
"""
Prezentačná vrstva - Analytika a vizualizácia dát.
Klient komunikuje výhradne cez HTTP požiadavky na FastAPI server.
"""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests


def zobraz_analytiku(api_url: str, headers: dict):
    """Vykreslí analytickú sekciu s 3 otázkami a interaktívnymi grafmi."""
    st.title("📊 Analytika a vizualizácia dát")

    # 1. Priemerná teplota a vlhkosť podľa stanice a hodiny dňa
    st.subheader("1. Priemerná teplota a vlhkosť podľa stanice a hodiny dňa")
    try:
        res1 = requests.get(f"{api_url}/analytika/otazka1-hodinovy-priebeh", headers=headers)
        if res1.status_code == 200:
            data1 = res1.json()
            if data1:
                df1 = pd.DataFrame(data1)

                col1, col2 = st.columns([2, 1])
                with col1:
                    fig1 = px.line(
                        df1,
                        x="hodina",
                        y="priemerna_teplota",
                        color="stanica_nazov",
                        markers=True,
                        title="Priemerný 24-hodinový priebeh teploty",
                        labels={
                            "hodina": "Hodina dňa (0–23)",
                            "priemerna_teplota": "Priemerná teplota (°C)",
                            "stanica_nazov": "Stanica"
                        }
                    )
                    fig1.update_layout(xaxis=dict(dtick=1, tickmode="linear"), hovermode="x unified")
                    st.plotly_chart(fig1, use_container_width=True)

                with col2:
                    st.dataframe(
                        df1[["stanica_nazov", "hodina", "priemerna_teplota", "priemerna_vlhkost", "priemerne_zrazky"]].rename(
                            columns={
                                "stanica_nazov": "Stanica",
                                "hodina": "Hodina",
                                "priemerna_teplota": "Teplota (°C)",
                                "priemerna_vlhkost": "Vlhkosť (%)",
                                "priemerne_zrazky": "Zrážky (mm)"
                            }
                        ),
                        height=380,
                        use_container_width=True
                    )
            else:
                st.info("Žiadne dáta na zobrazenie.")
        else:
            st.error(f"Chyba servera: {res1.text}")
    except requests.exceptions.RequestException as e:
        st.error(f"Chyba spojenia so serverom: {e}")

    st.divider()

    # 2. Porovnanie úhrnu zrážok medzi stanicami
    st.subheader("2. Porovnanie úhrnu zrážok medzi stanicami")
    try:
        res2 = requests.get(f"{api_url}/analytika/otazka2-uhrn-zrazok", headers=headers)
        if res2.status_code == 200:
            data2 = res2.json()
            if data2:
                df2 = pd.DataFrame(data2)

                col1, col2 = st.columns([2, 1])
                with col1:
                    fig2 = px.bar(
                        df2,
                        x="stanica_nazov",
                        y="celkove_zrazky",
                        color="lokalita",
                        text_auto=True,
                        title="Celkový úhrn zrážok podľa staníc",
                        labels={
                            "stanica_nazov": "Stanica",
                            "celkove_zrazky": "Úhrn zrážok (mm)",
                            "lokalita": "Lokalita"
                        }
                    )
                    fig2.update_layout(yaxis_title="Úhrn zrážok (mm)")
                    st.plotly_chart(fig2, use_container_width=True)

                with col2:
                    st.dataframe(
                        df2[["stanica_nazov", "lokalita", "celkove_zrazky", "max_jednorazove_zrazky", "priemerna_vlhkost", "pocet_merani"]].rename(
                            columns={
                                "stanica_nazov": "Stanica",
                                "lokalita": "Lokalita",
                                "celkove_zrazky": "Zrážky (mm)",
                                "max_jednorazove_zrazky": "Max zrážky (mm)",
                                "priemerna_vlhkost": "Vlhkosť (%)",
                                "pocet_merani": "Merania"
                            }
                        ),
                        height=380,
                        use_container_width=True
                    )
            else:
                st.info("Žiadne dáta na zobrazenie.")
        else:
            st.error(f"Chyba servera: {res2.text}")
    except requests.exceptions.RequestException as e:
        st.error(f"Chyba spojenia so serverom: {e}")

    st.divider()

    # 3. Časový vývoj teploty a denné extrémy
    st.subheader("3. Vývoj teploty v čase a denné extrémy (MIN / AVG / MAX)")

    stanice_dict = {}
    try:
        stanice_res = requests.get(f"{api_url}/stanice", headers=headers)
        if stanice_res.status_code == 200:
            stanice_dict = {f"{s['nazov']} ({s['lokalita']})": s["id"] for s in stanice_res.json()}
    except requests.exceptions.RequestException:
        pass

    vyber_stanica_id = None
    if stanice_dict:
        moznosti = ["Všetky stanice"] + list(stanice_dict.keys())
        vyber = st.selectbox("Stanica:", moznosti)
        if vyber != "Všetky stanice":
            vyber_stanica_id = stanice_dict[vyber]

    endpoint3 = f"{api_url}/analytika/otazka3-denne-extremy"
    if vyber_stanica_id:
        endpoint3 += f"?stanica_id={vyber_stanica_id}"

    try:
        res3 = requests.get(endpoint3, headers=headers)
        if res3.status_code == 200:
            data3 = res3.json()
            if data3:
                df3 = pd.DataFrame(data3)

                fig3 = go.Figure()
                for stanica in df3["stanica_nazov"].unique():
                    subset = df3[df3["stanica_nazov"] == stanica]
                    fig3.add_trace(go.Scatter(
                        x=subset["datum"],
                        y=subset["max_teplota"],
                        mode="lines+markers",
                        name=f"{stanica} – MAX",
                        line=dict(dash="dot")
                    ))
                    fig3.add_trace(go.Scatter(
                        x=subset["datum"],
                        y=subset["priemerna_teplota"],
                        mode="lines+markers",
                        name=f"{stanica} – PRIEMER",
                        line=dict(width=3)
                    ))
                    fig3.add_trace(go.Scatter(
                        x=subset["datum"],
                        y=subset["min_teplota"],
                        mode="lines+markers",
                        name=f"{stanica} – MIN",
                        line=dict(dash="dot")
                    ))

                fig3.update_layout(
                    title="Denné teplotné extrémy v čase",
                    xaxis_title="Dátum",
                    yaxis_title="Teplota (°C)",
                    hovermode="x unified"
                )
                st.plotly_chart(fig3, use_container_width=True)

                st.dataframe(
                    df3.rename(columns={
                        "stanica_nazov": "Stanica",
                        "datum": "Dátum",
                        "min_teplota": "Min (°C)",
                        "priemerna_teplota": "Priemer (°C)",
                        "max_teplota": "Max (°C)",
                        "denne_zrazky": "Zrážky (mm)",
                        "pocet_merani": "Merania"
                    }),
                    use_container_width=True
                )
            else:
                st.info("Žiadne dáta pre vybranú stanicu.")
        else:
            st.error(f"Chyba servera: {res3.text}")
    except requests.exceptions.RequestException as e:
        st.error(f"Chyba spojenia so serverom: {e}")
