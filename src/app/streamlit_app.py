"""Streamlit interactivo para uso local — filtros completos.

Ejecutar: streamlit run src/app/streamlit_app.py
"""

from __future__ import annotations

import pathlib
import subprocess
import sys
from datetime import date, datetime, timedelta

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.analytics.curves import BUCKET_MIDPOINTS, BUCKET_ORDER, con, ust_monthly  # noqa: E402
from src.analytics.ratings import TIER_DESC, TIER_ORDER  # noqa: E402
from src.analytics.capital import (  # noqa: E402
    CAR_MIN_TOTAL,
    INSTRUMENT_TO_ASSET_CLASS,
    RISK_WEIGHTS_SBP,
    capital_for_position,
    credit_capacity_by_rw,
    resolve_asset_class,
)
from src.analytics.provisiones import (  # noqa: E402
    LGD_BY_INSTRUMENT,
    PD_BY_TIER,
    pd_table,
    provision_for_position,
    sensitivity_table,
)
from src.analytics.credit_adjustments import (  # noqa: E402
    PD_QUALITATIVE_SIGNALS,
    compute_adjusted_credit,
)
from src.analytics.concentration import concentration_charge  # noqa: E402
from src.analytics.curve_fit import (  # noqa: E402
    fit_observed,
    observed_points,
    spread_decomposition,
)

st.set_page_config(page_title="Renta Fija Panamá", layout="wide", page_icon="📊")


def _git_short() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True, timeout=2
        ).strip()
    except Exception:
        return "unknown"


COMMIT = _git_short()
BOOT_TS = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")


@st.cache_resource
def get_con():
    return con()


@st.cache_data
def load_trades() -> pd.DataFrame:
    c = get_con()
    df = c.execute(
        """
        SELECT fecha_d, nemotecnico, emisor, sector, instrumento_clase,
               plazo_residual_anos, bucket_plazo, ytm_calc, precio, monto, es_tasa_fija,
               rating_tier, rating_proxy, spread_bp, quarter
        FROM trades
        WHERE es_tasa_fija = TRUE
          AND ytm_calc BETWEEN 0.005 AND 0.40
          AND plazo_residual_anos BETWEEN 0 AND 30
        """
    ).df()
    # Normalizar fecha a datetime.date (Streamlit slider no acepta pd.Timestamp)
    df["fecha_d"] = pd.to_datetime(df["fecha_d"]).dt.date
    return df


@st.cache_data
def load_instruments() -> pd.DataFrame:
    c = get_con()
    return c.execute("SELECT * FROM instruments").df()


@st.cache_data
def load_ust() -> pd.DataFrame:
    return ust_monthly(get_con())


trades = load_trades()
instruments = load_instruments()

st.title("📊 Renta Fija de Panamá — Niveles actuales vs historia")
st.caption(
    f"Latinex · {len(trades):,} trades con YTM · ventana {trades['fecha_d'].min()} → {trades['fecha_d'].max()} "
    f"· **commit `{COMMIT}` · boot {BOOT_TS}**"
)

# ============ SIDEBAR ============
with st.sidebar:
    st.header("Filtros")

    foco_bancos = st.checkbox("🏦 Foco: sector bancario (Financiero)", value=False)

    sectores = ["(todos)"] + sorted(trades["sector"].dropna().unique().tolist())
    sector_sel = "Financiero" if foco_bancos else st.selectbox("Sector", sectores)

    instrs = ["(todos)"] + sorted(trades["instrumento_clase"].dropna().unique().tolist())
    instr_sel = st.multiselect("Instrumento", instrs, default=["(todos)"],
                                help="Vacío o '(todos)' = no filtra por instrumento.")

    ratings_sel = st.multiselect(
        "Rating tier",
        TIER_ORDER,
        default=TIER_ORDER,
        format_func=lambda t: f"{t} · {TIER_DESC[t].split(' — ')[0]}",
        help="Vacío = todos los tiers (no filtra). Selecciona uno o más para acotar.",
    )

    fmin, fmax = trades["fecha_d"].min(), trades["fecha_d"].max()
    default_start = max(fmin, fmax - timedelta(days=365))
    fecha_range = st.date_input(
        "Rango de fechas",
        value=(default_start, fmax),
        min_value=fmin,
        max_value=fmax,
        format="YYYY-MM-DD",
    )
    # Si el usuario aún no seleccionó las dos fechas, st.date_input devuelve un solo date
    if isinstance(fecha_range, (list, tuple)) and len(fecha_range) == 2:
        fecha_ini, fecha_fin = fecha_range
    else:
        fecha_ini, fecha_fin = default_start, fmax

    buckets = st.multiselect("Buckets de plazo", BUCKET_ORDER, default=BUCKET_ORDER,
                              help="Vacío = todos los buckets (no filtra). Selecciona uno o más para acotar.")

    emisores_top = ["(todos)"] + sorted(trades["emisor"].dropna().value_counts().head(50).index.tolist())
    emisor_sel = st.selectbox("Emisor (top 50)", emisores_top)

    with st.expander("Leyenda de rating tiers"):
        for t in TIER_ORDER:
            st.markdown(f"**{t}** · {TIER_DESC[t]}")

    st.divider()
    if st.button("🔄 Limpiar cache y recargar", use_container_width=True):
        st.cache_data.clear()
        st.cache_resource.clear()
        st.rerun()

# ============ FILTRO ============
df = trades.copy()
df = df[(df["fecha_d"] >= fecha_ini) & (df["fecha_d"] <= fecha_fin)]
active_filters = [f"fechas: {fecha_ini} → {fecha_fin}"]
if sector_sel != "(todos)":
    df = df[df["sector"] == sector_sel]
    active_filters.append(f"sector: {sector_sel}")
if "(todos)" not in instr_sel and instr_sel:
    df = df[df["instrumento_clase"].isin(instr_sel)]
    active_filters.append(f"instrumento: {', '.join(instr_sel)}")
if ratings_sel and len(ratings_sel) < len(TIER_ORDER):
    df = df[df["rating_tier"].isin(ratings_sel)]
    active_filters.append(f"rating: {', '.join(ratings_sel)}")
if buckets and len(buckets) < len(BUCKET_ORDER):
    df = df[df["bucket_plazo"].isin(buckets)]
    active_filters.append(f"plazos: {', '.join(buckets)}")
if emisor_sel != "(todos)":
    df = df[df["emisor"] == emisor_sel]
    active_filters.append(f"emisor: {emisor_sel}")

st.info("🔎 **Filtros activos:** " + " · ".join(active_filters))

if df.empty:
    st.warning("No hay trades que cumplan los filtros. Ajusta los criterios.")
    st.stop()

# ============ STATS ============
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Trades", f"{len(df):,}")
c2.metric("Yield mediano", f"{df['ytm_calc'].median()*100:.2f}%")
spread_med = df["spread_bp"].dropna().median()
c3.metric("Spread mediano", f"{spread_med:.0f} pb" if pd.notna(spread_med) else "—")
c4.metric("Emisores", f"{df['emisor'].nunique()}")
c5.metric("Volumen USD", f"${df['monto'].sum()/1e6:,.1f}M")

# ============ TABS ============
tab1, tab_sp, tab_cx, tab_calc, tab2, tab3, tab4, tab5 = st.tabs(
    ["Curva", "Spread × Rating", "Cross-ref", "🧮 Calculadora",
     "Historia", "Dispersión", "Distribución", "Tabla"]
)

with tab1:
    g = df.groupby("bucket_plazo", observed=True)["ytm_calc"].agg(["median", "count"]).reset_index()
    g["x"] = g["bucket_plazo"].map(BUCKET_MIDPOINTS)
    g["yld_pct"] = g["median"] * 100
    g = g.sort_values("x")
    fig = px.line(
        g, x="x", y="yld_pct", markers=True,
        hover_data={"bucket_plazo": True, "count": True, "yld_pct": ":.2f"},
        labels={"x": "Plazo residual (años)", "yld_pct": "Yield mediano (%)"},
    )
    fig.update_layout(template="plotly_white", height=450)
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Yield mediano por bucket bajo los filtros actuales.")

with tab_sp:
    st.markdown("**Percentil del SPREAD vs últimos 5 años, por rating × plazo.** Verde = barato (spread amplio vs historia). Rojo = caro (spread comprimido).")
    # Histórico para distribución 5y
    hist_min = df["fecha_d"].max() - timedelta(days=1825) if not df.empty else None
    full_trades = trades
    if sector_sel != "(todos)":
        full_trades = full_trades[full_trades["sector"] == sector_sel]
    if "(todos)" not in instr_sel and instr_sel:
        full_trades = full_trades[full_trades["instrumento_clase"].isin(instr_sel)]
    if ratings_sel and len(ratings_sel) < len(TIER_ORDER):
        full_trades = full_trades[full_trades["rating_tier"].isin(ratings_sel)]

    hist = full_trades[
        (full_trades["fecha_d"] >= hist_min)
        & full_trades["spread_bp"].between(-200, 3000)
    ].copy()
    curr_window = full_trades[
        (full_trades["fecha_d"] >= full_trades["fecha_d"].max() - timedelta(days=90))
        & full_trades["spread_bp"].between(-200, 3000)
    ].copy()

    if hist.empty or curr_window.empty:
        st.info("No hay suficientes trades con spread bajo los filtros.")
    else:
        cur_agg = (
            curr_window.groupby(["rating_tier", "bucket_plazo"], observed=True)["spread_bp"]
            .median().reset_index().rename(columns={"spread_bp": "spread_now"})
        )
        hist_agg = (
            hist.groupby(["rating_tier", "bucket_plazo"], observed=True)["spread_bp"]
            .agg(
                p10=lambda s: s.quantile(0.10),
                p25=lambda s: s.quantile(0.25),
                p50=lambda s: s.quantile(0.50),
                p75=lambda s: s.quantile(0.75),
                p90=lambda s: s.quantile(0.90),
                n_hist="count",
            ).reset_index()
        )
        merged = cur_agg.merge(hist_agg, on=["rating_tier", "bucket_plazo"])
        merged = merged[merged["n_hist"] >= 20]

        if merged.empty:
            st.info("No hay celdas con suficiente historia (n>=20).")
        else:
            def _pos(row):
                breaks = [0.10, 0.25, 0.50, 0.75, 0.90]
                vals = [row["p10"], row["p25"], row["p50"], row["p75"], row["p90"]]
                y = row["spread_now"]
                if y <= vals[0]: return 0.05
                if y >= vals[-1]: return 0.95
                for i in range(4):
                    if vals[i] <= y <= vals[i+1]:
                        denom = vals[i+1] - vals[i]
                        frac = (y - vals[i]) / denom if denom else 0
                        return breaks[i] + frac * (breaks[i+1] - breaks[i])
                return 0.5
            merged["percentil"] = merged.apply(_pos, axis=1)
            merged["label"] = merged["rating_tier"] + " · " + merged["bucket_plazo"].astype(str)
            merged = merged.sort_values("percentil")

            fig = px.bar(
                merged, x="percentil", y="label", color="percentil",
                color_continuous_scale="RdYlGn", range_color=[0, 1], orientation="h",
                hover_data={"spread_now": ":.0f", "p50": ":.0f", "p25": ":.0f", "p75": ":.0f", "n_hist": True, "percentil": ":.0%"},
            )
            fig.add_vline(x=0.5, line_dash="dash", line_color="gray")
            fig.update_layout(template="plotly_white", height=max(380, 30 * len(merged)),
                              coloraxis_showscale=False, yaxis_title="", xaxis_title="Percentil 5y")
            st.plotly_chart(fig, use_container_width=True)

with tab_cx:
    st.markdown("**Cross-reference rating × plazo.** Heatmap 1 = spread mediano actual (pb). Heatmap 2 = percentil 5y de ese spread (verde = barato vs su historia).")
    cur_w = df[(df["fecha_d"] >= df["fecha_d"].max() - timedelta(days=90)) & df["spread_bp"].between(-200, 3000)]
    if cur_w.empty:
        st.info("No hay trades con spread en los últimos 90 días bajo los filtros.")
    else:
        mat = (
            cur_w.groupby(["rating_tier", "bucket_plazo"], observed=True)
            .agg(spread=("spread_bp", "median"), yld=("ytm_calc", "median"), n=("spread_bp", "count"))
            .reset_index()
        )
        pivot_sp = mat.pivot(index="rating_tier", columns="bucket_plazo", values="spread")
        pivot_sp = pivot_sp.reindex([t for t in TIER_ORDER if t in pivot_sp.index])
        pivot_sp = pivot_sp[[b for b in BUCKET_ORDER if b in pivot_sp.columns]]
        fig_h = go.Figure(
            data=go.Heatmap(
                z=pivot_sp.values, x=pivot_sp.columns, y=pivot_sp.index,
                colorscale="YlOrRd",
                text=[[f"{v:.0f} pb" if pd.notna(v) else "" for v in row] for row in pivot_sp.values],
                texttemplate="%{text}",
                hovertemplate="Tier %{y} · %{x}<br>Spread: %{z:.0f} pb<extra></extra>",
            )
        )
        fig_h.update_layout(template="plotly_white", height=380, title="Spread mediano actual (pb)",
                            xaxis_title="Plazo", yaxis_title="Rating tier")
        st.plotly_chart(fig_h, use_container_width=True)

        # ----- Heatmap 2: percentil 5y -----
        # Histórico SIN respetar filtro de fechas para tener base estadística (5y atrás desde el max global)
        hist_max = trades["fecha_d"].max()
        hist_min = hist_max - timedelta(days=1825)
        hist_base = trades.copy()
        # Aplicar mismos filtros que df EXCEPTO fechas
        if sector_sel != "(todos)":
            hist_base = hist_base[hist_base["sector"] == sector_sel]
        if "(todos)" not in instr_sel and instr_sel:
            hist_base = hist_base[hist_base["instrumento_clase"].isin(instr_sel)]
        if ratings_sel and len(ratings_sel) < len(TIER_ORDER):
            hist_base = hist_base[hist_base["rating_tier"].isin(ratings_sel)]
        if buckets:
            hist_base = hist_base[hist_base["bucket_plazo"].isin(buckets)]
        if emisor_sel != "(todos)":
            hist_base = hist_base[hist_base["emisor"] == emisor_sel]
        hist = hist_base[
            (hist_base["fecha_d"] >= hist_min)
            & hist_base["spread_bp"].between(-200, 3000)
        ]
        if hist.empty:
            st.info("No hay historia 5y suficiente para computar percentiles bajo los filtros.")
        else:
            hist_q = (
                hist.groupby(["rating_tier", "bucket_plazo"], observed=True)["spread_bp"]
                .agg(
                    p10=lambda s: s.quantile(0.10),
                    p25=lambda s: s.quantile(0.25),
                    p50=lambda s: s.quantile(0.50),
                    p75=lambda s: s.quantile(0.75),
                    p90=lambda s: s.quantile(0.90),
                    n_hist="count",
                ).reset_index()
            )
            merged = mat[["rating_tier", "bucket_plazo", "spread"]].rename(columns={"spread": "spread_now"})
            merged = merged.merge(hist_q, on=["rating_tier", "bucket_plazo"])
            merged = merged[merged["n_hist"] >= 20]

            if merged.empty:
                st.info("No hay celdas con n>=20 en la ventana 5y.")
            else:
                def _pos(row):
                    breaks = [0.10, 0.25, 0.50, 0.75, 0.90]
                    vals = [row["p10"], row["p25"], row["p50"], row["p75"], row["p90"]]
                    y = row["spread_now"]
                    if y <= vals[0]: return 0.05
                    if y >= vals[-1]: return 0.95
                    for i in range(4):
                        if vals[i] <= y <= vals[i+1]:
                            denom = vals[i+1] - vals[i]
                            frac = (y - vals[i]) / denom if denom else 0
                            return breaks[i] + frac * (breaks[i+1] - breaks[i])
                    return 0.5
                merged["percentil"] = merged.apply(_pos, axis=1)

                pivot_pc = merged.pivot(index="rating_tier", columns="bucket_plazo", values="percentil")
                pivot_pc = pivot_pc.reindex([t for t in TIER_ORDER if t in pivot_pc.index])
                pivot_pc = pivot_pc[[b for b in BUCKET_ORDER if b in pivot_pc.columns]]
                fig_h2 = go.Figure(
                    data=go.Heatmap(
                        z=pivot_pc.values, x=pivot_pc.columns, y=pivot_pc.index,
                        colorscale="RdYlGn",
                        zmin=0, zmax=1,
                        text=[[f"{v*100:.0f}%" if pd.notna(v) else "" for v in row] for row in pivot_pc.values],
                        texttemplate="%{text}",
                        hovertemplate="Tier %{y} · %{x}<br>Percentil 5y: %{z:.0%}<extra></extra>",
                        colorbar=dict(tickformat=".0%"),
                    )
                )
                fig_h2.update_layout(template="plotly_white", height=380,
                                     title="Percentil 5y del spread (verde = barato vs su propia historia)",
                                     xaxis_title="Plazo", yaxis_title="Rating tier")
                st.plotly_chart(fig_h2, use_container_width=True)

        # Datos de la tabla
        st.markdown("**Tabla cruzada (90 días)**")
        show_mat = mat.copy()
        show_mat["yld"] = (show_mat["yld"] * 100).round(2)
        show_mat["spread"] = show_mat["spread"].round(0)
        st.dataframe(
            show_mat.pivot(index="rating_tier", columns="bucket_plazo", values="spread").reindex([t for t in TIER_ORDER if t in show_mat["rating_tier"].unique()]),
            use_container_width=True,
        )

# ==========================================================================
# TAB CALCULADORA: Diferencial de yield vs Diferencial de crédito
#                  + Adecuación de capital + Provisiones potenciales
# ==========================================================================
with tab_calc:
    st.markdown("### 🧮 Calculadora: Yield vs Crédito · Capital · Provisiones")
    st.caption(
        "Ingresa un instrumento hipotético (rating, plazo, monto) y calcula los cuatro "
        "componentes en paralelo. Los supuestos de PD/LGD/RW son editables y su procedencia "
        "es visible; nada está inventado."
    )

    # ---------- Preset ----------
    preset_col1, preset_col2 = st.columns([1, 3])
    with preset_col1:
        preset_choice = st.selectbox(
            "Preset (opcional)",
            ["(sin preset)", "MASPV Serie B — BBB-.pa"],
            help="Carga inputs verificados de un caso real."
        )
    with preset_col2:
        if preset_choice.startswith("MASPV"):
            st.info(
                "**MASPV Serie B (Teaser mayo 2026, rating Moody's Local BBB-.pa):** "
                "SPV SB-6 Project Inc., bono corporativo con garantía SAMDRO + personal CEO, "
                "10.25% cupón fijo trimestral, 18 meses bullet, $12.5MM. "
                "Uso: $10MM pre-construcción Project Estanzuela + $2.5MM garantía pre-op. "
                "Estructurado por Mercantil IB."
            )
    _preset_active = preset_choice.startswith("MASPV")
    _preset_tier_idx = TIER_ORDER.index("T4") if _preset_active else 2
    _preset_plazo = 1.5 if _preset_active else 5.0
    _preset_ead = 2_000_000.0 if _preset_active else 10_000_000.0
    _preset_sector_idx = 3 if _preset_active else 1  # 3 = Industriales (no financiero)

    # ---------- Escala de calificación + hurdle ----------
    esc1, esc2 = st.columns([1.4, 1])
    with esc1:
        escala_label = st.radio(
            "Escala de calificación",
            ["Nacional (pan) — rating tal cual", "Internacional — equivalencia global"],
            index=1 if _preset_active else 0,
            horizontal=True,
            help=(
                "Las calificaciones .pa/(pan) comparan solo dentro de Panamá y topean en el "
                "soberano. 'Internacional' traduce el tier a su equivalente global para la PD "
                "(T4 BBB-.pa ≡ B+, PD 1.86% — tabla Riesgos Mercantil; sin mapa oficial "
                "publicado por Moody's Local). La ponderación REGULATORIA no cambia: el "
                "Acuerdo 3-2016 (6.8) pondera al 100% los instrumentos con calificación local."
            ),
        )
        calc_escala = "internacional" if escala_label.startswith("Internacional") else "nacional"
        econ_rw = st.checkbox(
            "Vista de capital económico interno (RW por equivalencia global: B+ → 150%)",
            value=False,
            help=(
                "NO es el requerimiento regulatorio. Acuerdo 3-2016: 6.8 → calificación local "
                "pondera 100%; 8.4 → 150% solo con calificación INTERNACIONAL < BB-. Actívalo "
                "si la política interna de Riesgos pondera con la equivalencia global."
            ),
        )
    with esc2:
        hurdle_roe = st.slider(
            "Hurdle de capital (ROE exigido, %)",
            min_value=6.0, max_value=25.0, value=12.0, step=0.5,
            help="Retorno anual que los accionistas exigen sobre el capital congelado. "
                 "Supuesto interno del banco; banca panameña 11-15%.",
        ) / 100
    _pd_tbl = pd_table(calc_escala)

    # ---------- Inputs ----------
    ci1, ci2, ci3, ci4 = st.columns([1, 1, 1.2, 1.4])
    with ci1:
        calc_tier = st.selectbox(
            "Rating tier",
            TIER_ORDER,
            index=_preset_tier_idx,
            format_func=lambda t: f"{t} · {TIER_DESC[t].split(' — ')[0]}",
            help="Escala nacional Panamá (T1=AAA(pan) → T5=BB(pan)/NR). MASPV BBB-.pa → T4.",
        )
    with ci2:
        calc_plazo = st.number_input(
            "Plazo residual (años)",
            min_value=0.25, max_value=30.0, value=_preset_plazo, step=0.25,
            help="Horizonte para PD acumulada y para bucket de plazo.",
        )
    with ci3:
        instr_options = list(INSTRUMENT_TO_ASSET_CLASS.keys())
        calc_instrumento = st.selectbox(
            "Instrumento",
            instr_options,
            index=instr_options.index("BONOS") if "BONOS" in instr_options else 0,
            help=(
                "Determina asset class regulatoria y LGD default. "
                "SUB_T2 y AT1 aplican para bonos de capital regulatorio."
            ),
        )
    with ci4:
        calc_ead = st.number_input(
            "EAD (USD)",
            min_value=1_000.0, max_value=1_000_000_000.0, value=_preset_ead,
            step=100_000.0, format="%.0f",
            help="Exposición al default. Para bono bullet ≈ face value.",
        )
    sector_options = ["(sin sector — usar default)", "Financiero", "Gobierno", "Industriales",
         "Comunicaciones", "Energía", "Utilidades", "Bienes Raíces", "Consumo Básico",
         "Consumo Discresional", "Materiales", "Salud", "Tecnología", "Servicios"]
    _energia_idx = sector_options.index("Energía") if _preset_active else _preset_sector_idx
    calc_sector = st.selectbox(
        "Sector emisor (afecta asset class regulatoria)",
        sector_options,
        index=_energia_idx,
        help="Si es 'Financiero', bonos senior se clasifican como BANK (RW puede diferir). MASPV → Energía.",
    )
    sector_arg = None if calc_sector.startswith("(") else calc_sector

    # ---------- Resolver bucket_plazo para lookup en df ----------
    def _plazo_to_bucket(p: float) -> str:
        for label, (lo, hi) in zip(
            BUCKET_ORDER,
            [(0, 1), (1, 3), (3, 5), (5, 7), (7, 10), (10, 100)],
        ):
            if lo <= p < hi or (label == "0-1y" and p == 0):
                return label
        return BUCKET_ORDER[-1]

    calc_bucket = _plazo_to_bucket(calc_plazo)

    # ---------- Cálculos ----------
    # (A) Diferencial de yield: buscar spread observado bajo los filtros actuales
    df_calc_ctx = df[
        (df["rating_tier"] == calc_tier)
        & (df["bucket_plazo"] == calc_bucket)
        & (df["instrumento_clase"] == calc_instrumento)
    ]
    if df_calc_ctx.empty:
        # Relajar filtro: solo tier + bucket
        df_calc_ctx = df[(df["rating_tier"] == calc_tier)
                         & (df["bucket_plazo"] == calc_bucket)]
    n_ctx = len(df_calc_ctx)
    spread_obs = df_calc_ctx["spread_bp"].dropna().median() if n_ctx > 0 else float("nan")
    yield_obs = df_calc_ctx["ytm_calc"].dropna().median() if n_ctx > 0 else float("nan")

    # (C) Capital
    try:
        cap_res = capital_for_position(
            tier=calc_tier, ead=calc_ead,
            instrumento=calc_instrumento, sector=sector_arg, escala=calc_escala,
            rw_economico_intl=econ_rw,
        )
    except Exception as exc:
        cap_res = None
        cap_err = str(exc)
    # (D) Provisión
    prov_res = provision_for_position(
        tier=calc_tier, ead=calc_ead,
        instrumento=calc_instrumento, horizon_years=calc_plazo, escala=calc_escala,
    )

    st.markdown("---")

    # ---------- Panel A: Diferencial de yield (mercado) ----------
    pa, pb = st.columns(2)
    with pa:
        st.markdown("#### A. Diferencial de yield (mercado)")
        if pd.isna(spread_obs):
            st.warning(
                f"No hay trades observados para tier={calc_tier}, bucket={calc_bucket}, "
                f"instrumento={calc_instrumento} bajo los filtros actuales. "
                "Prueba a relajar rango de fechas o instrumentos."
            )
        else:
            st.metric("Spread mediano vs Tesoro Panamá", f"{spread_obs:,.0f} pb",
                       help=(
                           f"n={n_ctx} trades en el filtro actual, mismo bucket-quarter. "
                           "Es el diferencial de yield que el mercado cobra hoy por este "
                           "combo tier+plazo+instrumento."
                       ))
            st.metric("Yield mediano (todo-incluido)", f"{yield_obs*100:.2f}%")
            st.caption(
                "El spread está calculado como (YTM − yield Tesoro Panamá mismo bucket, "
                "mismo trimestre) × 10000."
            )

    # ---------- Panel B: Diferencial de crédito por rating (curva de tiers) ----------
    with pb:
        st.markdown("#### B. Diferencial de crédito por rating")
        # Calcular spread mediano por tier para este bucket
        df_bucket = df[df["bucket_plazo"] == calc_bucket]
        tier_curve = (
            df_bucket.groupby("rating_tier", observed=True)["spread_bp"]
            .median().reindex(TIER_ORDER).dropna()
        )
        if tier_curve.empty:
            st.info(f"No hay data suficiente para bucket {calc_bucket}.")
        else:
            fig_tier = px.bar(
                x=tier_curve.index, y=tier_curve.values,
                labels={"x": "Rating tier", "y": "Spread mediano (pb)"},
                text=[f"{v:.0f}" for v in tier_curve.values],
                color=tier_curve.values, color_continuous_scale="YlOrRd",
            )
            fig_tier.update_traces(textposition="outside")
            fig_tier.update_layout(
                template="plotly_white", height=290,
                title=f"Spread por tier en bucket {calc_bucket}",
                margin=dict(l=10, r=10, t=40, b=10),
                showlegend=False, coloraxis_showscale=False,
            )
            # Marcar el tier seleccionado
            if calc_tier in tier_curve.index:
                fig_tier.add_annotation(
                    x=calc_tier, y=tier_curve[calc_tier],
                    text="👆 seleccionado", showarrow=True, arrowhead=2, yshift=25,
                )
            st.plotly_chart(fig_tier, use_container_width=True)
            # Diferencial vs T1 (soberano)
            if "T1" in tier_curve.index and calc_tier in tier_curve.index:
                credit_prem = tier_curve[calc_tier] - tier_curve["T1"]
                st.caption(
                    f"Diferencial de crédito {calc_tier} vs T1 en {calc_bucket}: "
                    f"**{credit_prem:+.0f} pb**"
                )

    st.markdown("---")

    # ---------- Panel C: Adecuación de capital ----------
    pc, pd_ = st.columns(2)
    with pc:
        st.markdown("#### C. Adecuación de capital (SBP)")
        if cap_res is None:
            st.error(f"Error calculando capital: {cap_err}")
        else:
            st.metric("Asset class regulatoria", cap_res.asset_class)
            st.metric("Risk Weight aplicado", f"{cap_res.risk_weight*100:.1f}%",
                       help=cap_res.rw_source)
            st.metric("RWA", f"${cap_res.rwa:,.0f}")
            st.metric(
                f"Capital requerido ({cap_res.car_min*100:.1f}%)",
                f"${cap_res.capital_required:,.0f}",
                help="RWA × CAR mínimo SBP (8% Acuerdo 1-2015).",
            )
            st.caption(
                f"Fuente RW: {cap_res.rw_source} · "
                f"Capital = EAD × RW × CAR_min. "
                f"Para {calc_tier} {cap_res.asset_class} = "
                f"{cap_res.ead:,.0f} × {cap_res.risk_weight*100:.0f}% × "
                f"{cap_res.car_min*100:.1f}%."
            )

    # ---------- Panel D: Provisión esperada por calificación ----------
    with pd_:
        st.markdown("#### D. Provisión esperada por calificación")
        st.metric("PD (1 año)", f"{prov_res.pd_1y*100:.3f}%",
                   help=_pd_tbl[calc_tier]["source"])
        st.metric(f"PD acumulada ({calc_plazo:.2f}y)",
                   f"{prov_res.pd_cumulative*100:.3f}%")
        st.metric("LGD aplicada", f"{prov_res.lgd*100:.1f}%",
                   help=LGD_BY_INSTRUMENT.get(calc_instrumento,
                                               LGD_BY_INSTRUMENT["DEFAULT"])["source"])
        st.metric(
            f"EL @ {calc_plazo:.2f}y (provisión esperada)",
            f"${prov_res.el_horizon:,.0f}",
            delta=f"{prov_res.provision_pct_ead*100:.3f}% del EAD",
            help="EL = PD_cumulative × LGD × EAD",
        )
        st.metric("EL @ 1 año (referencia)", f"${prov_res.el_1y:,.0f}")

    st.markdown("---")

    # ---------- Panel E: Curva suavizada + descomposición del spread ----------
    st.markdown("#### E. Curva suavizada y descomposición del spread")
    st.caption(
        "Nelson-Siegel ajustado sobre las medianas OBSERVADAS en Latinex por tenor "
        "(no sobre anclas sintéticas). Sirve para leer un plazo intermedio, p. ej. 1.5 años, "
        "sin depender del bucket. Usa todo el mercado en el rango de fechas del panel "
        "lateral; ignora los demás filtros."
    )
    excl_proxy = st.checkbox(
        "Excluir calificaciones asignadas por proxy sectorial",
        value=True,
        help="Las calificaciones '[sector-proxy]' se infieren del sector, no del emisor, "
             "y son más ruidosas. Excluirlas deja sólo emisores con calificación propia.",
    )
    df_curve = trades[(trades["fecha_d"] >= fecha_ini) & (trades["fecha_d"] <= fecha_fin)]
    pts_tier = observed_points(df_curve, tier=calc_tier, exclude_sector_proxy=excl_proxy)
    pts_gov = observed_points(df_curve, tesoro=True)
    fit_tier = fit_observed(pts_tier)
    fit_gov = fit_observed(pts_gov)
    fit_tier_y = None   # yield ajustado del tier al plazo (se reutiliza más abajo)
    fit_gov_y = None

    pe1, pe2 = st.columns([1.35, 1])
    with pe1:
        fig_fit = go.Figure()
        for pts, fit, nombre, color in [
            (pts_gov, fit_gov, "Tesoro Panamá", "#1f77b4"),
            (pts_tier, fit_tier, f"{calc_tier} corporativo", "#d62728"),
        ]:
            if not pts.empty:
                fig_fit.add_trace(go.Scatter(
                    x=pts["tenor"], y=pts["ytm"] * 100, mode="markers", name=f"{nombre} · mediana",
                    marker=dict(color=color, size=(6 + 2.2 * pts["n"] ** 0.33).clip(upper=22),
                                opacity=0.55, line=dict(color=color, width=1)),
                    customdata=pts["n"],
                    hovertemplate="%{x:.2f} años · %{y:.2f}% · n=%{customdata}<extra>" + nombre + "</extra>",
                ))
            if fit is not None:
                grid = [fit.t_min + i * (fit.t_max - fit.t_min) / 60 for i in range(61)]
                fig_fit.add_trace(go.Scatter(
                    x=grid, y=fit.predict(grid) * 100, mode="lines", name=f"{nombre} · ajuste",
                    line=dict(color=color, width=2.5),
                    hovertemplate="%{x:.2f} años · %{y:.2f}%<extra>" + nombre + " (ajuste)</extra>",
                ))
        fig_fit.add_vline(x=calc_plazo, line_dash="dot", line_color="#555",
                          annotation_text=f"{calc_plazo:g} años", annotation_position="top")
        fig_fit.update_layout(
            template="plotly_white", height=340,
            margin=dict(l=10, r=10, t=30, b=10),
            xaxis_title="Plazo residual (años)", yaxis_title="YTM (%)",
            legend=dict(orientation="h", yanchor="top", y=-0.25, x=0),
        )
        st.plotly_chart(fig_fit, use_container_width=True)
        st.caption("Tamaño del punto ∝ número de operaciones. La curva sólo se dibuja "
                   "dentro del rango de plazos observado: no se extrapola.")

    with pe2:
        if fit_tier is None:
            st.warning(
                f"No hay suficientes puntos observados para ajustar {calc_tier} "
                f"({len(pts_tier)} tenores con ≥5 operaciones; se requieren 3). "
                "Amplía el rango de fechas o incluye el proxy sectorial."
            )
        elif not fit_tier.in_range(calc_plazo):
            st.warning(
                f"El plazo {calc_plazo:g} años está fuera del rango observado para {calc_tier} "
                f"({fit_tier.t_min:.1f}–{fit_tier.t_max:.1f} años). No se extrapola."
            )
        else:
            fit_tier_y = float(fit_tier.predict(calc_plazo))
            st.metric(
                f"Yield de curva {calc_tier} a {calc_plazo:g} años", f"{fit_tier_y*100:.2f}%",
                help=f"Nelson-Siegel sobre {fit_tier.n_points} tenores observados. "
                     f"Error de ajuste (RMSE): {fit_tier.rmse*1e4:.0f} pb. "
                     + ("Con 3 puntos el ajuste es interpolación exacta, no suavizado."
                        if fit_tier.exact else ""),
            )
            if fit_gov is not None and fit_gov.in_range(calc_plazo):
                fit_gov_y = float(fit_gov.predict(calc_plazo))
                st.metric(f"Tesoro Panamá a {calc_plazo:g} años", f"{fit_gov_y*100:.2f}%",
                          help=f"Mismo ajuste sobre {fit_gov.n_points} tenores del Tesoro. "
                               f"RMSE: {fit_gov.rmse*1e4:.0f} pb.")
            if fit_tier.rmse * 1e4 > 30:
                st.caption(
                    f"⚠️ Dispersión alta entre tenores (RMSE {fit_tier.rmse*1e4:.0f} pb): "
                    "los puntos observados forman un diente de sierra por composición de "
                    "emisores. Lee la curva como nivel central, no como precio exacto."
                )

    # Descomposición: spread de curva al plazo (si hay) o spread mediano del bucket
    _lgd_calc = LGD_BY_INSTRUMENT.get(calc_instrumento, LGD_BY_INSTRUMENT["DEFAULT"])["lgd"]
    _pd_calc = _pd_tbl[calc_tier]["pd_1y"]
    if fit_tier_y is not None and fit_gov_y is not None:
        _spread_dec = (fit_tier_y - fit_gov_y) * 1e4
        _spread_src = f"curva ajustada {calc_tier} − Tesoro a {calc_plazo:g} años"
    elif not pd.isna(spread_obs):
        _spread_dec = float(spread_obs)
        _spread_src = f"spread mediano observado del bucket {calc_bucket} (Panel A)"
    else:
        _spread_dec = None
    if _spread_dec is not None:
        dec = spread_decomposition(_spread_dec, _pd_calc, _lgd_calc, calc_plazo)
        d1, d2, d3 = st.columns(3)
        d1.metric("Spread sobre Tesoro", f"{dec.spread_total_bp:,.0f} pb", help=f"Fuente: {_spread_src}.")
        d2.metric(
            "Compensa pérdida esperada", f"{dec.perdida_esperada_bp:,.0f} pb",
            help=f"−ln(1−PD) × LGD, con PD {_pd_calc*100:.2f}% (escala {calc_escala}) y "
                 f"LGD {_lgd_calc*100:.0f}%. Misma PD y LGD del Panel D.",
        )
        d3.metric(
            "Residual: liquidez y técnica", f"{dec.residual_bp:,.0f} pb",
            delta=(f"spread = {dec.multiplo_cobertura:.1f}× la pérdida esperada"
                   if dec.perdida_esperada_bp > 0 else None),
            delta_color="off",
        )
        if not dec.cubre_perdida_esperada:
            st.error(
                f"El spread de mercado ({dec.spread_total_bp:,.0f} pb) NO cubre la pérdida "
                f"esperada ({dec.perdida_esperada_bp:,.0f} pb) con la PD de escala {calc_escala}. "
                "O el mercado valora este riesgo como mejor que la tabla de PD, o el papel "
                "está caro."
            )
        st.caption(
            "El residual no es ganancia libre: paga la iliquidez de series pequeñas, la técnica "
            "de oferta/demanda y el riesgo de que la calificación sea optimista. Tampoco "
            "descuenta el costo de capital, que se resta en el Resumen integrado."
        )

    st.markdown("---")

    # ---------- Resumen: Yield vs Costo integrado ----------
    st.markdown("#### 📊 Resumen integrado")
    # yield observado - LO EL "amortizado por año" (aproximación)
    if not pd.isna(yield_obs) and cap_res is not None:
        # Costo de capital anual asumiendo return on capital 12%
        rendimiento_capital_esperado = hurdle_roe
        costo_capital_anual = cap_res.capital_required * rendimiento_capital_esperado
        el_anual_aprox = prov_res.el_1y  # aproximación año 1
        ingreso_bruto_anual = calc_ead * yield_obs
        margen_neto = ingreso_bruto_anual - el_anual_aprox - costo_capital_anual
        margen_bp = (margen_neto / calc_ead) * 10000 if calc_ead > 0 else 0
        st.markdown(
            f"""
            | Componente | Valor anual |
            |---|---:|
            | (+) Ingreso bruto (EAD × yield {yield_obs*100:.2f}%) | ${ingreso_bruto_anual:,.0f} |
            | (−) Provisión esperada (EL 1y) | ${el_anual_aprox:,.0f} |
            | (−) Costo de capital ({rendimiento_capital_esperado*100:.0f}% s/ ${cap_res.capital_required:,.0f}) | ${costo_capital_anual:,.0f} |
            | **= Margen neto** | **${margen_neto:,.0f}** ({margen_bp:+,.0f} pb sobre EAD) |
            """
        )
        st.caption(
            "El 'costo de capital' asume 12% de retorno esperado sobre el capital "
            "que la posición inmoviliza. Este supuesto es editable por el usuario "
            "(en versión futura). Marcado como supuesto interno del banco."
        )
    else:
        st.info(
            "Selecciona un combo con trades observados para ver el resumen integrado "
            "(necesita yield de mercado)."
        )

    # ---------- Procedencia expandible ----------
    with st.expander("🔎 Procedencia de los supuestos", expanded=False):
        st.markdown(
            f"""
**PD (T{calc_tier[1:]}, 1y): {_pd_tbl[calc_tier]['pd_1y']*100:.3f}%**
Fuente: {_pd_tbl[calc_tier]['source']}
Confianza: {_pd_tbl[calc_tier]['confidence']}
Nota: {_pd_tbl[calc_tier].get('note', 'Equivalente global: ' + _pd_tbl[calc_tier].get('equiv_intl', '—'))}
Escala: {calc_escala}

**LGD ({calc_instrumento}): {LGD_BY_INSTRUMENT.get(calc_instrumento, LGD_BY_INSTRUMENT['DEFAULT'])['lgd']*100:.0f}%**
Fuente: {LGD_BY_INSTRUMENT.get(calc_instrumento, LGD_BY_INSTRUMENT['DEFAULT'])['source']}
Confianza: {LGD_BY_INSTRUMENT.get(calc_instrumento, LGD_BY_INSTRUMENT['DEFAULT'])['confidence']}

**Risk Weight ({cap_res.asset_class if cap_res else '—'}, {calc_tier}): {cap_res.risk_weight*100 if cap_res else '—'}%**
Fuente: {cap_res.rw_source if cap_res else '—'}

**CAR mínimo:** 8% (SBP Acuerdo 1-2015 Art. 4)
"""
        )

    # ==========================================================================
    # SUB-VISTA: SENSIBILIDAD
    # ==========================================================================
    st.markdown("---")
    st.markdown("### 🎛️ Sensibilidad")
    st.caption(
        "Mueve los sliders para PD y LGD y observa cómo cambian la provisión "
        "esperada y el capital requerido. Útil para stress testing y para "
        "calibrar contra data histórica interna del banco."
    )

    sc1, sc2, sc3 = st.columns(3)
    with sc1:
        pd_base = _pd_tbl[calc_tier]["pd_1y"]
        pd_mult = st.slider(
            "Multiplicador PD (× base)",
            min_value=0.1, max_value=5.0, value=1.0, step=0.1,
            help=f"PD base para {calc_tier}: {pd_base*100:.3f}%. Multiplicador 2.0 → 2×.",
        )
        pd_custom = pd_base * pd_mult
        st.caption(f"PD aplicada: **{pd_custom*100:.3f}%**")
    with sc2:
        lgd_base = LGD_BY_INSTRUMENT.get(
            calc_instrumento, LGD_BY_INSTRUMENT["DEFAULT"]
        )["lgd"]
        lgd_custom = st.slider(
            "LGD (fracción)",
            min_value=0.05, max_value=1.00, value=float(lgd_base), step=0.05,
            help=f"LGD base para {calc_instrumento}: {lgd_base*100:.0f}%.",
        )
    with sc3:
        rw_base = cap_res.risk_weight if cap_res else 0.50
        rw_custom = st.slider(
            "Risk Weight (fracción)",
            min_value=0.00, max_value=2.50, value=float(rw_base), step=0.05,
            help=f"RW base para ({cap_res.asset_class if cap_res else 'CORPORATE'}, {calc_tier}): {rw_base*100:.0f}%.",
        )

    # Recalcular con los overrides
    prov_sens = provision_for_position(
        tier=calc_tier, ead=calc_ead, instrumento=calc_instrumento,
        horizon_years=calc_plazo, pd_override=pd_custom, lgd_override=lgd_custom,
        escala=calc_escala,
    )
    cap_sens = capital_for_position(
        tier=calc_tier, ead=calc_ead, instrumento=calc_instrumento,
        sector=sector_arg, rw_override=rw_custom, escala=calc_escala,
        rw_economico_intl=econ_rw,
    )

    ss1, ss2, ss3 = st.columns(3)
    with ss1:
        st.metric(
            "Provisión esperada (sensibilidad)",
            f"${prov_sens.el_horizon:,.0f}",
            delta=f"${prov_sens.el_horizon - prov_res.el_horizon:+,.0f} vs base",
        )
    with ss2:
        st.metric(
            "Capital requerido (sensibilidad)",
            f"${cap_sens.capital_required:,.0f}",
            delta=f"${cap_sens.capital_required - (cap_res.capital_required if cap_res else 0):+,.0f} vs base",
        )
    with ss3:
        # % del EAD que representa la carga total (provisión + capital)
        carga_pct = (prov_sens.el_horizon + cap_sens.capital_required) / calc_ead * 100
        st.metric(
            "Carga total sobre EAD",
            f"{carga_pct:.2f}%",
            help="(Provisión + Capital requerido) / EAD",
        )

    # Heatmap de sensibilidad PD × LGD
    st.markdown("**Heatmap: EL sobre grid de PD × LGD**")
    sens_df = sensitivity_table(
        tier=calc_tier, ead=calc_ead, instrumento=calc_instrumento,
        horizon_years=calc_plazo, escala=calc_escala,
    )
    pivot = sens_df.pivot(index="lgd", columns="pd_1y", values="el_pct_ead")
    fig_heat = go.Figure(data=go.Heatmap(
        z=pivot.values * 100,
        x=[f"{v*100:.2f}%" for v in pivot.columns],
        y=[f"{v*100:.0f}%" for v in pivot.index],
        colorscale="Reds",
        text=[[f"{v*100:.2f}%" for v in row] for row in pivot.values],
        texttemplate="%{text}",
        colorbar=dict(title="EL % EAD"),
        hovertemplate="PD %{x} · LGD %{y}<br>EL/EAD: %{z:.2f}%<extra></extra>",
    ))
    fig_heat.update_layout(
        template="plotly_white", height=380,
        xaxis_title="PD (1y)", yaxis_title="LGD",
        title=f"Provisión / EAD como % (horizonte {calc_plazo:.1f}y)",
        margin=dict(l=10, r=10, t=50, b=10),
    )
    st.plotly_chart(fig_heat, use_container_width=True)

    # ==========================================================================
    # SUB-VISTA: AJUSTES POR CASO ESPECÍFICO
    # Garantías, señales cualitativas del rating report, concentración
    # ==========================================================================
    st.markdown("---")
    st.markdown("### 🔧 Ajustes por caso específico")
    st.caption(
        "El rating externo promedia señales que pueden desviar la PD real. Y las garantías, "
        "cuando son admisibles (Basilea/SBP), reducen la LGD. Este bloque aplica esos ajustes "
        "y muestra cómo se mueve el margen neto. Ideal para diligencia de un deal concreto."
    )

    # Presets para las señales
    if _preset_active:
        default_signals = [
            "fco_cover_below_1x",
            "d_ebitda_above_6x",
            "no_consolidated_audited_financials",
            "spv_rollover_dependent",
            "spot_price_exposure",
        ]
        default_corp_guarantee_amt = 12_500_000.0
        default_corp_tier_idx = TIER_ORDER.index("T5")
        default_audited = False
        default_personal = True
    else:
        default_signals = []
        default_corp_guarantee_amt = 0.0
        default_corp_tier_idx = TIER_ORDER.index("T3")
        default_audited = True
        default_personal = False

    aj1, aj2 = st.columns(2)

    with aj1:
        st.markdown("**Garantías**")
        corp_guarantee_amt = st.number_input(
            "Corporate guarantee (USD)", min_value=0.0,
            value=default_corp_guarantee_amt, step=100_000.0,
            help="Monto de la corporate guarantee que respalda el bono.",
        )
        corp_guarantee_tier = st.selectbox(
            "Tier del garantor", TIER_ORDER, index=default_corp_tier_idx,
            format_func=lambda t: f"{t} · {TIER_DESC[t].split(' — ')[0]}",
            help="Rating del garantor (define el haircut Basilea).",
        )
        corp_guarantee_audited = st.checkbox(
            "Garantor con EEFF consolidados AUDITADOS", value=default_audited,
            help="Sin auditoría, la garantía NO se descuenta (BCBS 2017).",
        )
        personal_guarantee = st.checkbox(
            "Personal guarantee (persona física)", value=default_personal,
            help="Se registra pero NO reduce LGD regulatoria.",
        )
        cash_coll = st.number_input(
            "Cash collateral (USD)", min_value=0.0, value=0.0, step=10_000.0,
            help="Efectivo pledged: reduce LGD 1:1.",
        )

    with aj2:
        st.markdown("**Señales cualitativas del rating report**")
        signal_labels = {
            k: v["trigger"] for k, v in PD_QUALITATIVE_SIGNALS.items()
        }
        active_signals = st.multiselect(
            "Marca las señales aplicables al deal",
            list(PD_QUALITATIVE_SIGNALS.keys()),
            default=default_signals,
            format_func=lambda k: f"{signal_labels[k]} (×{PD_QUALITATIVE_SIGNALS[k]['multiplier']:.1f})",
            help=(
                "Estas señales aparecen en el rating report como debilidades / "
                "riesgos. La calculadora las traduce a un multiplicador de PD."
            ),
        )

    # ---------- Aplicar ajustes ----------
    pd_base_calc = _pd_tbl[calc_tier]["pd_1y"]
    lgd_base_calc = LGD_BY_INSTRUMENT.get(
        calc_instrumento, LGD_BY_INSTRUMENT["DEFAULT"]
    )["lgd"]

    adj = compute_adjusted_credit(
        pd_base=pd_base_calc,
        lgd_base=lgd_base_calc,
        ead=calc_ead,
        horizon_years=calc_plazo,
        active_signals=active_signals,
        corporate_guarantee_amount=corp_guarantee_amt,
        corporate_guarantee_tier=corp_guarantee_tier,
        corporate_guarantee_audited=corp_guarantee_audited,
        personal_guarantee=personal_guarantee,
        cash_collateral_amount=cash_coll,
    )

    # ---------- Concentración ----------
    st.markdown("**Concentración**")
    cc1, cc2, cc3 = st.columns(3)
    with cc1:
        capital_reg_banco = st.number_input(
            "Capital regulatorio del banco (USD MM)",
            min_value=1.0, value=450.0, step=10.0,
            help="Capital regulatorio total (Tier 1 + Tier 2).",
        ) * 1_000_000
    with cc2:
        exposure_group = st.number_input(
            "Exposición TOTAL al grupo económico (USD MM)",
            min_value=0.0, value=float(calc_ead / 1_000_000), step=1.0,
            help="Incluye esta posición + otras al mismo grupo.",
        ) * 1_000_000
    with cc3:
        exposure_sector_pct = st.slider(
            "Exposición al sector (% portafolio)",
            min_value=0.0, max_value=50.0, value=5.0, step=1.0,
            help="Ninguna concentración si es < 15%.",
        )
    conc = concentration_charge(
        exposure_individual=calc_ead,
        capital_base=cap_res.capital_required if cap_res else 0.0,
        capital_regulatorio_banco=capital_reg_banco,
        exposure_group_total=exposure_group,
        portafolio_total_banco=100.0,  # normalizado; pct define
        exposure_sector=exposure_sector_pct,
    )

    # ---------- Resumen ajustado ----------
    st.markdown("---")
    st.markdown("### 💡 Margen neto AJUSTADO")

    if not pd.isna(yield_obs):
        yield_market_adj = yield_obs
    else:
        yield_market_adj = None
    # Permitir override manual del yield (para casos con teaser sin trades en base)
    yield_override_pct = st.number_input(
        "Yield del deal (%) — override manual si no hay data en la base",
        min_value=0.0, max_value=30.0,
        value=10.25 if _preset_active else float((yield_market_adj or 0.07) * 100),
        step=0.05,
    )
    yield_deal = yield_override_pct / 100
    if fit_tier_y is not None:
        _exceso_bp = (yield_deal - fit_tier_y) * 1e4
        _txt = (
            f"**Deal vs curva (Panel E):** el yield del deal ({yield_deal*100:.2f}%) está "
            f"**{_exceso_bp:+,.0f} pb** respecto de la curva ajustada {calc_tier} a "
            f"{calc_plazo:g} años ({fit_tier_y*100:.2f}%)."
        )
        if fit_gov_y is not None:
            _dec_deal = spread_decomposition(
                (yield_deal - fit_gov_y) * 1e4, _pd_calc, _lgd_calc, calc_plazo
            )
            _txt += (
                f" Sobre Tesoro paga {_dec_deal.spread_total_bp:,.0f} pb: "
                f"{_dec_deal.perdida_esperada_bp:,.0f} pb de pérdida esperada (PD base) y "
                f"{_dec_deal.residual_bp:,.0f} pb de residual."
            )
        if _exceso_bp > 150:
            _txt += (" Un exceso de este tamaño también puede indicar que el mercado no le "
                     "cree la calificación.")
        st.caption(_txt)

    ingreso_bruto_horizon = calc_ead * yield_deal * calc_plazo
    provision_ajustada_horizon = adj.el_ajustada
    capital_ajustado = conc.capital_with_concentration
    costo_capital_horizon_adj = capital_ajustado * hurdle_roe * calc_plazo
    margen_ajustado = ingreso_bruto_horizon - provision_ajustada_horizon - costo_capital_horizon_adj
    margen_pct_anual_adj = (margen_ajustado / calc_ead / calc_plazo) * 100

    # Base comparison
    provision_base_horizon = adj.el_base
    capital_base_val = cap_res.capital_required if cap_res else 0.0
    costo_capital_base_horizon = capital_base_val * hurdle_roe * calc_plazo
    margen_base = ingreso_bruto_horizon - provision_base_horizon - costo_capital_base_horizon
    margen_pct_anual_base = (margen_base / calc_ead / calc_plazo) * 100

    rc1, rc2 = st.columns(2)
    with rc1:
        st.markdown("**Base (rating externo tal cual)**")
        st.markdown(
            f"""
| Componente | 1.5y horizonte |
|---|---:|
| Ingreso bruto | ${ingreso_bruto_horizon:,.0f} |
| Provisión base (PD {adj.pd_base*100:.2f}% × LGD {adj.lgd_base*100:.0f}%) | −${provision_base_horizon:,.0f} |
| Costo capital ({cap_res.capital_required if cap_res else 0:,.0f} × 12% × plazo) | −${costo_capital_base_horizon:,.0f} |
| **Margen** | **${margen_base:,.0f}** |
| **Anualizado** | **{margen_pct_anual_base:.2f}%** |
"""
        )
    with rc2:
        st.markdown("**Ajustado (señales + garantías + concentración)**")
        color = "🟢" if margen_ajustado > 0 else "🔴"
        st.markdown(
            f"""
| Componente | 1.5y horizonte |
|---|---:|
| Ingreso bruto | ${ingreso_bruto_horizon:,.0f} |
| Provisión ajust. (PD {adj.pd_ajustada*100:.2f}% × LGD {adj.lgd_ajustada*100:.0f}%) | −${provision_ajustada_horizon:,.0f} |
| Costo capital ajust. (${capital_ajustado:,.0f} × 12%) | −${costo_capital_horizon_adj:,.0f} |
| **Margen** | **{color} ${margen_ajustado:,.0f}** |
| **Anualizado** | **{margen_pct_anual_adj:.2f}%** |
"""
        )

    # Delta de margen
    delta_margen_pp = margen_pct_anual_adj - margen_pct_anual_base
    if delta_margen_pp < 0:
        st.error(
            f"⚠️  Los ajustes **reducen el margen anualizado en {abs(delta_margen_pp):.2f} pp** "
            f"(de {margen_pct_anual_base:.2f}% a {margen_pct_anual_adj:.2f}%). "
            f"Los factores idiosincráticos del deal absorben spread."
        )
    else:
        st.success(
            f"Los ajustes suman **+{delta_margen_pp:.2f} pp** al margen "
            f"(de {margen_pct_anual_base:.2f}% a {margen_pct_anual_adj:.2f}%)."
        )

    # Detalles con expander
    with st.expander("🔍 Detalle de los ajustes aplicados", expanded=_preset_active):
        col_pd, col_lgd, col_conc = st.columns(3)
        with col_pd:
            st.markdown("**Ajuste PD**")
            st.markdown(f"PD base: {adj.pd_base*100:.3f}%")
            st.markdown(f"PD ajustada: **{adj.pd_ajustada*100:.3f}%**")
            if adj.active_signals:
                total_mult = adj.pd_ajustada / adj.pd_base if adj.pd_base > 0 else 1
                st.markdown(f"Multiplicador total: **×{total_mult:.2f}**")
                st.markdown("**Señales activas:**")
                for s in adj.active_signals:
                    m = PD_QUALITATIVE_SIGNALS[s]["multiplier"]
                    st.markdown(f"- {PD_QUALITATIVE_SIGNALS[s]['trigger']} (×{m:.1f})")
            else:
                st.markdown("_Sin ajuste (0 señales activas)_")

        with col_lgd:
            st.markdown("**Ajuste LGD**")
            st.markdown(f"LGD base: {adj.lgd_base*100:.0f}%")
            st.markdown(f"LGD ajustada: **{adj.lgd_ajustada*100:.1f}%**")
            for n in adj.guarantee_notes:
                st.markdown(f"- {n}")

        with col_conc:
            st.markdown("**Recargo concentración**")
            st.markdown(f"Capital base (Pillar 1): ${conc.capital_base:,.0f}")
            st.markdown(f"Recargo total: **+{conc.charge_total*100:.1f}%**")
            st.markdown(f"Capital con recargo: **${conc.capital_with_concentration:,.0f}**")
            for n in conc.notes:
                st.markdown(f"- {n}")

with tab2:
    df_m = df.copy()
    df_m["quarter"] = pd.to_datetime(df_m["fecha_d"]).dt.to_period("Q").dt.to_timestamp()
    s = df_m.groupby(["quarter", "bucket_plazo"], observed=True)["ytm_calc"].median().reset_index()
    s["yld_pct"] = s["ytm_calc"] * 100
    fig = px.line(s, x="quarter", y="yld_pct", color="bucket_plazo",
                  category_orders={"bucket_plazo": BUCKET_ORDER},
                  labels={"quarter": "Trimestre", "yld_pct": "Yield (%)"})
    fig.update_layout(template="plotly_white", height=480)
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Evolución trimestral mediana por bucket de plazo (filtros aplicados).")

with tab3:
    fig = px.scatter(
        df, x="plazo_residual_anos", y=df["ytm_calc"] * 100,
        color="instrumento_clase", size="monto", size_max=22, opacity=0.6,
        hover_data={"nemotecnico": True, "emisor": True, "fecha_d": True, "sector": True},
        labels={"plazo_residual_anos": "Plazo residual (años)", "y": "YTM (%)"},
    )
    fig.update_layout(template="plotly_white", height=560)
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Cada punto = un trade. Tamaño = monto. Útil para ver clusters y outliers.")

with tab4:
    fig = px.box(df, x="instrumento_clase", y=df["ytm_calc"] * 100, points="suspectedoutliers",
                 labels={"instrumento_clase": "Instrumento", "y": "YTM (%)"})
    fig.update_layout(template="plotly_white", height=500, xaxis_tickangle=-30)
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Distribución de yields por tipo de instrumento (filtros aplicados).")

with tab5:
    show = df.sort_values("fecha_d", ascending=False).head(500)[
        ["fecha_d", "nemotecnico", "emisor", "sector", "instrumento_clase",
         "rating_tier", "rating_proxy",
         "plazo_residual_anos", "bucket_plazo",
         "ytm_calc", "spread_bp", "precio", "monto"]
    ].copy()
    show["ytm_calc"] = (show["ytm_calc"] * 100).round(3)
    show["spread_bp"] = show["spread_bp"].round(0)
    show["plazo_residual_anos"] = show["plazo_residual_anos"].round(2)
    show = show.rename(columns={
        "ytm_calc": "ytm_%",
        "spread_bp": "spread_pb",
        "rating_tier": "tier",
        "rating_proxy": "rating",
        "instrumento_clase": "instrumento",
    })
    st.dataframe(show, use_container_width=True)
    st.caption("Mostrando 500 más recientes. El CSV incluye TODOS los trades filtrados con columnas tier, rating, spread_pb, etc.")
    st.download_button(
        "📥 Bajar CSV (filtrado, con rating)",
        data=df.to_csv(index=False).encode(),
        file_name=f"trades_filtrados_{date.today().isoformat()}.csv",
        mime="text/csv",
    )

st.markdown("---")
st.caption("Datos: Latinex (latinexbolsa.com) · UST: home.treasury.gov · No constituye recomendación de inversión.")
