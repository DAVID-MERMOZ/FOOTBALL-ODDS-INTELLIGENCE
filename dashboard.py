import streamlit as st
import pandas as pd
from database import connect
from stats_engine import report_rows

st.set_page_config(page_title="Football Odds Intelligence", layout="wide")
st.title("⚽ Football Odds Intelligence V1.0")
st.caption("Données observées — aucune cote ou issue n'est estimée.")

conn = connect()
try:
    fixtures = pd.read_sql_query("""
      SELECT league_name AS Championnat, COUNT(*) AS Matchs,
             SUM(CASE WHEN status_short IN ('FT','AET','PEN') AND result_verified_at IS NOT NULL THEN 1 ELSE 0 END) AS Résultats_vérifiés
      FROM fixtures GROUP BY league_name ORDER BY league_name
    """, conn)
    odds_count = conn.execute("SELECT COUNT(*) FROM odds_snapshots").fetchone()[0]
    fixtures_count = conn.execute("SELECT COUNT(*) FROM fixtures").fetchone()[0]
    verified_count = conn.execute("SELECT COUNT(*) FROM fixtures WHERE result_verified_at IS NOT NULL").fetchone()[0]
    c1,c2,c3 = st.columns(3)
    c1.metric("Rencontres", fixtures_count)
    c2.metric("Observations de cotes", odds_count)
    c3.metric("Résultats vérifiés", verified_count)
    st.subheader("Couverture par championnat")
    st.dataframe(fixtures, use_container_width=True)
    coverage = pd.read_sql_query("SELECT league_id, season, odds_coverage, market_1x2, market_btts, last_checked_at FROM league_coverage ORDER BY league_id", conn)
    st.subheader("Disponibilité observée des marchés")
    st.dataframe(coverage, use_container_width=True)
finally:
    conn.close()

st.subheader("Statistiques par championnat et bookmaker")
report = report_rows()
if not report["ready"]:
    st.info(report["reason"])
else:
    st.success(f"Rapport activé — {report['collection_days']} jours de collecte.")
    df = pd.DataFrame(report["rows"])
    if not df.empty:
        st.dataframe(df, use_container_width=True)
        st.download_button("Télécharger le rapport CSV", df.to_csv(index=False).encode("utf-8-sig"),
                           file_name="football_odds_statistics.csv", mime="text/csv")
    else:
        st.warning("Seuil de collecte atteint, mais aucun échantillon vérifié ne permet encore de calculer les statistiques.")
