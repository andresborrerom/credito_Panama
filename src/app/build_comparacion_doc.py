"""Gráficos comparativos: nota externa "Curvas de Rendimiento — Panamá" vs. Latinex observado.

Reproduce las cuatro figuras de la Parte I (Panamá) de la nota externa archivada en
``data/external/docs_usuario_2026-12-14/`` y superpone, en cada una, nuestros
cálculos sobre operaciones reales de Latinex (Nelson-Siegel sobre medianas por tenor,
ver ``src/analytics/curve_fit.py``).

Las figuras de la Parte II (Venezuela) no se reproducen: el repo no tiene datos de ese mercado.

Ejecutar:  python -m src.app.build_comparacion_doc
Salida:    data/external/docs_usuario_2026-12-14/graficos/*.png  +  tabla_comparacion.csv
"""

from __future__ import annotations

import pathlib
import sys
from datetime import timedelta

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.analytics.curve_fit import fit_observed, observed_points  # noqa: E402
from src.analytics.curves import con  # noqa: E402

DOC_DIR = ROOT / "data" / "external" / "docs_usuario_2026-12-14"
OUT_DIR = DOC_DIR / "graficos"
WINDOW_DAYS = 365
T_START = 1.0   # el documento cubre 1-5 años

# Calificación del documento -> tier del repo
RATING_TO_TIER = {"AAA(pan)": "T1", "AA(pan)": "T2", "A(pan)": "T3", "BBB(pan)": "T4", "BB(pan)": "T5"}
RATINGS = list(RATING_TO_TIER)

# --- Paleta (validada con dataviz/validate_palette.js, modo claro) -------------
# Color = fuente (azul: documento; naranja: Latinex). Dentro de cada fuente, la
# calificación o el tramo de tamaño usa una rampa ordinal claro -> oscuro.
BLUE = "#257de0"
BLUE_RAMP5 = ["#84b9f3", "#519ced", "#257de0", "#1b64be", "#0e3d7e"]
BLUE_RAMP3 = ["#84b9f3", "#257de0", "#0e3d7e"]
ORANGE = "#f47230"
ORANGE_RAMP4 = ["#f5a27a", "#f47230", "#c2541b", "#873a11"]
INK = "#191919"
INK2 = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
NEUTRAL = "#4a4a4a"   # Tesoro Panamá (referencia, no serie de color)

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "text.color": INK,
    "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "axes.linewidth": 0.8,
    "xtick.color": INK2, "ytick.color": INK2, "xtick.labelsize": 8.5, "ytick.labelsize": 8.5,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "grid.linestyle": "-",
    "axes.axisbelow": True, "figure.facecolor": "white", "axes.facecolor": "white",
    "lines.linewidth": 2, "lines.solid_capstyle": "round", "lines.solid_joinstyle": "round",
    "savefig.dpi": 200, "savefig.bbox": "tight", "savefig.pad_inches": 0.25,
})


# --- Datos ---------------------------------------------------------------------
def load_doc():
    cur = pd.read_csv(DOC_DIR / "doc_curvas_panama.csv")
    tam = pd.read_csv(DOC_DIR / "doc_curvas_tamano.csv")
    ust = pd.read_csv(DOC_DIR / "doc_ust.csv")
    return cur, tam, ust


def load_market():
    c = con()
    df = c.execute(
        """SELECT fecha_d, instrumento_clase, plazo_residual_anos, ytm_calc, rating_tier, rating_proxy
           FROM trades WHERE es_tasa_fija AND ytm_calc BETWEEN 0.005 AND 0.40
             AND plazo_residual_anos BETWEEN 0 AND 30"""
    ).df()
    fmax = df["fecha_d"].max()
    df = df[df["fecha_d"] >= fmax - timedelta(days=WINDOW_DAYS)]
    ust = c.execute(
        "SELECT fecha_d, BC_6MONTH, BC_1YEAR, BC_2YEAR, BC_3YEAR, BC_5YEAR FROM ust ORDER BY fecha_d DESC LIMIT 1"
    ).df().iloc[0]
    ust_now = pd.DataFrame({
        "tenor": [0.5, 1, 2, 3, 5],
        "ust_par": [ust["BC_6MONTH"], ust["BC_1YEAR"], ust["BC_2YEAR"], ust["BC_3YEAR"], ust["BC_5YEAR"]],
    })
    # Mismo ajuste que el Panel E de la Calculadora (todos los puntos observados),
    # para que los números del correo coincidan con la herramienta. Las curvas se
    # dibujan desde 1 año, que es donde empieza el documento.
    fits = {}
    pts_gov = observed_points(df, tesoro=True)
    fits["TESORO"] = (pts_gov, fit_observed(pts_gov))
    for tier in RATING_TO_TIER.values():
        p = observed_points(df, tier=tier)
        fits[tier] = (p, fit_observed(p))
    return df, fits, ust_now, pd.Timestamp(ust["fecha_d"]).date(), fmax


def curve_xy(fit, t_hi=5.0, n=80):
    lo, hi = max(fit.t_min, T_START), min(fit.t_max, t_hi)
    x = np.linspace(lo, hi, n)
    return x, fit.predict(x) * 100


def fmt_date(d) -> str:
    meses = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
    return f"{d.day}-{meses[d.month - 1]}-{d.year}"


def style_axes(ax, ylim, xlabel=True, xmax=5.4):
    ax.set_xlim(0, xmax)
    ax.set_ylim(*ylim)
    ax.set_xticks([1, 2, 3, 4, 5])
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    ax.tick_params(length=0)
    ax.grid(axis="x", visible=False)
    if xlabel:
        ax.set_xlabel("Plazo (años)")


def end_label(ax, x, y, text, dy=0.0, color=INK, size=8.5):
    """Etiqueta al final de una línea; con guía fina si se desplaza."""
    if abs(dy) > 1e-9:
        ax.plot([x + 0.04, x + 0.13], [y, y + dy], color=AXIS, lw=0.8, solid_capstyle="butt")
    ax.text(x + 0.16 if dy else x + 0.08, y + dy, text, va="center", ha="left", color=color, fontsize=size)


def titles(fig, title, subtitle, y=0.995):
    fig.text(0.012, y, title, fontsize=13, fontweight="bold", va="top", ha="left", color=INK)
    fig.text(0.012, y - 0.058, subtitle, fontsize=9.5, va="top", ha="left", color=INK2)


def source_note(fig, text, y=-0.02, width=165):
    import textwrap
    fig.text(0.012, y, "\n".join(textwrap.wrap(text, width)), fontsize=7.8, va="top", ha="left",
             color=INK2, linespacing=1.5)


# --- Figura 1: panorama ---------------------------------------------------------
def fig1(cur, ust_doc, fits, ust_now, ust_date, fmax, nota):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11.5, 5.4), sharey=True)
    fig.subplots_adjust(top=0.80, wspace=0.22, left=0.05, right=0.93)
    ylim = (3.5, 8.6)

    # Izquierda: documento
    for rating, col in zip(RATINGS, BLUE_RAMP5):
        d = cur[cur["calificacion"] == rating]
        a1.plot(d["tenor"], d["central"], color=col)
        a1.plot(d["tenor"].iloc[-1], d["central"].iloc[-1], "o", color=col, ms=6, mec="white", mew=1.5)
    dy1 = {"AAA(pan)": -0.06, "AA(pan)": 0.0, "A(pan)": 0.10, "BBB(pan)": 0.0, "BB(pan)": 0.0}
    for rating in RATINGS:
        v = cur[(cur["calificacion"] == rating) & (cur["tenor"] == 5)]["central"].iloc[0]
        a1.text(5.1, v + dy1[rating], rating, va="center", ha="left", fontsize=8.5)
    u = ust_doc[ust_doc["tenor"].between(0.5, 5)]
    a1.plot(u["tenor"], u["ust_par"], color=INK2, lw=1.5, ls=(0, (6, 4)))
    a1.text(5.1, u["ust_par"].iloc[-1], "Tesoro EE.UU.\n10-jul-2026", va="center", ha="left", fontsize=8, color=INK2)
    a1.set_title("Documento: curva central por calificación", loc="left", fontsize=10.5, color=INK, pad=10)
    style_axes(a1, ylim)
    a1.set_ylabel("Rendimiento anual")

    # Derecha: Latinex
    labels2 = {}
    for (rating, tier), col in zip(list(RATING_TO_TIER.items())[1:], ORANGE_RAMP4):
        _, fit = fits[tier]
        if fit is None:
            continue
        x, y = curve_xy(fit)
        a2.plot(x, y, color=col)
        a2.plot(x[-1], y[-1], "o", color=col, ms=6, mec="white", mew=1.5)
        labels2[rating] = (x[-1], y[-1])
    # Separar etiquetas que chocan (guía fina hacia la línea)
    order = sorted(labels2.items(), key=lambda kv: kv[1][1])
    placed = []
    for rating, (x, y) in order:
        yy = y
        if placed and yy - placed[-1] < 0.30:
            yy = placed[-1] + 0.30
        placed.append(yy)
        end_label(a2, 5.0, y, rating, dy=yy - y)
    _, fit_g = fits["TESORO"]
    x, y = curve_xy(fit_g)
    a2.plot(x, y, color=NEUTRAL)
    a2.plot(x[-1], y[-1], "o", color=NEUTRAL, ms=6, mec="white", mew=1.5)
    a2.text(5.1, y[-1], "Tesoro Panamá\n(local)", va="center", ha="left", fontsize=8.5)
    a2.plot(ust_now["tenor"], ust_now["ust_par"], color=INK2, lw=1.5, ls=(0, (6, 4)))
    a2.text(5.1, ust_now["ust_par"].iloc[-1] - 0.12, f"Tesoro EE.UU.\n{fmt_date(ust_date)}", va="center",
            ha="left", fontsize=8, color=INK2)
    a2.set_title("Latinex: curva ajustada sobre operaciones reales", loc="left", fontsize=10.5, color=INK, pad=10)
    style_axes(a2, ylim)
    a2.tick_params(labelleft=True)

    titles(fig, "Figura 1 · Panorama: el mercado real paga más que las curvas del documento en plazos cortos",
           "Misma escala en ambos paneles. A 5 años los niveles se parecen. En plazos cortos BBB(pan) opera hasta 1.8 puntos por encima y BB(pan) hasta 1.5.")
    source_note(fig, nota + " No hay corporativos AAA(pan) operando en Latinex, por eso no aparece a la derecha.")
    fig.savefig(OUT_DIR / "fig1_panorama.png")
    plt.close(fig)


# --- Figura 2: pequeños múltiplos ----------------------------------------------
def fig2(cur, fits, nota):
    fig, axes = plt.subplots(2, 3, figsize=(11.5, 7.6), sharey=True)
    fig.subplots_adjust(top=0.86, hspace=0.42, wspace=0.12, left=0.05, right=0.985)
    ylim = (3.8, 9.2)
    _, fit_g = fits["TESORO"]
    xg, yg = curve_xy(fit_g)
    for ax, rating in zip(axes.flat, RATINGS):
        d = cur[cur["calificacion"] == rating]
        models = d[["m1_nss", "m2_spline", "m3_econometrico", "m4_estructural"]]
        ax.fill_between(d["tenor"], models.min(axis=1), models.max(axis=1), color=BLUE, alpha=0.10, lw=0)
        ax.plot(d["tenor"], d["m4_estructural"], color=BLUE_RAMP5[0], lw=1.5)
        ax.plot(d["tenor"], d["central"], color=BLUE)
        ax.plot(xg, yg, color=NEUTRAL, lw=1.5)
        pts, fit = fits[RATING_TO_TIER[rating]]
        if fit is not None:
            p = pts[(pts["tenor"] >= 0.9) & (pts["tenor"] <= 5.6)]
            ax.scatter(p["tenor"], p["ytm"] * 100, s=(18 + 3.2 * np.sqrt(p["n"])).clip(upper=150),
                       color=ORANGE, alpha=0.55, edgecolor="white", linewidth=1.5, zorder=3)
            x, y = curve_xy(fit)
            ax.plot(x, y, color=ORANGE, zorder=4)
            n_ops = int(p["n"].sum())
            ax.text(0.03, 0.95, f"{n_ops:,} operaciones".replace(",", "."), transform=ax.transAxes,
                    va="top", ha="left", fontsize=8, color=INK2)
        else:
            ax.text(0.5, 0.80, "Sin corporativos AAA(pan)\noperando en Latinex", transform=ax.transAxes,
                    va="center", ha="center", fontsize=8.5, color=INK2)
        ax.set_title(rating, loc="left", fontsize=10.5, color=INK, pad=6, fontweight="bold")
        style_axes(ax, ylim, xlabel=False, xmax=5.7)
        ax.tick_params(labelleft=True)
        ax.set_xlabel("Plazo (años)", fontsize=8.5)

    # Sexta celda: leyenda
    lg = axes.flat[5]
    lg.axis("off")
    handles = [
        Line2D([], [], color=BLUE, lw=2, label="Documento · curva central (promedio de 3 modelos)"),
        Line2D([], [], color=BLUE_RAMP5[0], lw=1.5, label="Documento · modelo 4, “piso teórico”"),
        Patch(facecolor=BLUE, alpha=0.10, label="Documento · rango entre sus 4 modelos"),
        Line2D([], [], color=ORANGE, lw=2, label="Latinex · curva ajustada"),
        Line2D([], [], color=ORANGE, lw=0, marker="o", ms=8, alpha=0.55, mec="white", mew=1.5,
               label="Latinex · mediana observada por plazo\n(tamaño = número de operaciones)"),
        Line2D([], [], color=NEUTRAL, lw=1.5, label="Tesoro Panamá negociado localmente"),
    ]
    lg.legend(handles=handles, loc="center left", frameon=False, fontsize=8.8, labelspacing=1.05,
              handlelength=2.4, bbox_to_anchor=(0.0, 0.5))

    titles(fig, "Figura 2 · Por calificación: sus cuatro modelos frente a lo que realmente se negocia",
           "El “piso teórico” del documento queda por debajo del propio Tesoro Panamá en las cinco calificaciones.",
           y=0.985)
    source_note(fig, nota, y=0.03, width=150)
    fig.savefig(OUT_DIR / "fig2_por_calificacion.png")
    plt.close(fig)


# --- Figura 3: rango entre modelos vs distancia al mercado ----------------------
def fig3(cur, fits, nota):
    ratings = RATINGS[1:]
    tenors = [1, 2, 3, 5]
    fig, axes = plt.subplots(1, 4, figsize=(11.5, 4.9), sharey=True)
    fig.subplots_adjust(top=0.74, wspace=0.10, left=0.06, right=0.985, bottom=0.14)
    w = 0.34
    for ax, rating in zip(axes, ratings):
        d = cur[(cur["calificacion"] == rating) & (cur["tenor"].isin(tenors))]
        models = d[["m1_nss", "m2_spline", "m3_econometrico", "m4_estructural"]]
        rango = ((models.max(axis=1) - models.min(axis=1)) * 100).to_numpy()
        _, fit = fits[RATING_TO_TIER[rating]]
        gap = (fit.predict(np.array(tenors, dtype=float)) * 100 - d["central"].to_numpy()) * 100
        x = np.arange(len(tenors))
        ax.bar(x - w / 2 - 0.02, rango, width=w, color=BLUE)
        ax.bar(x + w / 2 + 0.02, gap, width=w, color=ORANGE)
        for xi, g in zip(x, gap):
            ax.text(xi + w / 2 + 0.02, g + (6 if g >= 0 else -6), f"{g:+.0f}", ha="center",
                    va="bottom" if g >= 0 else "top", fontsize=8, color=INK)
        ax.axhline(0, color=AXIS, lw=0.8)
        ax.set_xticks(x)
        ax.set_xticklabels([f"{t} a" for t in tenors])
        ax.set_title(rating, loc="left", fontsize=10.5, color=INK, pad=6, fontweight="bold")
        ax.tick_params(length=0)
        ax.grid(axis="x", visible=False)
        ax.spines["bottom"].set_visible(False)
        ax.set_xlabel("Plazo", fontsize=8.5)
    axes[0].set_ylabel("Puntos básicos")
    axes[0].set_ylim(-40, 270)
    handles = [Patch(facecolor=BLUE, label="Documento · diferencia entre su modelo más alto y el más bajo"),
               Patch(facecolor=ORANGE, label="Mercado observado (Latinex) menos su curva central")]
    fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.008, 0.865), frameon=False, ncol=2,
               fontsize=8.8, handlelength=1.2, columnspacing=2.2)
    titles(fig, "Figura 3 · La incertidumbre que reporta el documento frente a su distancia real al mercado",
           "En BBB y BB el mercado queda hasta 180 pb por encima de su curva central entre 1 y 3 años. A 5 años la diferencia casi desaparece, salvo en A.",
           y=0.99)
    source_note(fig, nota + " En A(pan) hay pocas operaciones a más de 1 año; leer con cautela.", y=0.0)
    fig.savefig(OUT_DIR / "fig3_rango_vs_mercado.png")
    plt.close(fig)


# --- Figura 4: tamaño de emisión -------------------------------------------------
def fig4(tam, fits, nota):
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 5.3), sharey=True)
    fig.subplots_adjust(top=0.76, wspace=0.30, left=0.05, right=0.90)
    ylim = (5.0, 9.6)
    tramos = [("usd_50mm_mas", "USD 50 MM o más"), ("usd_10_50mm", "USD 10-50 MM"), ("usd_0_10mm", "USD 0-10 MM")]
    for ax, rating in zip(axes, ["BBB(pan)", "BB(pan)"]):
        d = tam[tam["calificacion"] == rating]
        for (col, lab), color in zip(tramos, BLUE_RAMP3):
            ax.plot(d["tenor"], d[col], color=color)
            ax.plot(d["tenor"].iloc[-1], d[col].iloc[-1], "o", color=color, ms=6, mec="white", mew=1.5)
            ax.text(5.1, d[col].iloc[-1], lab, va="center", ha="left", fontsize=8.5)
        pts, fit = fits[RATING_TO_TIER[rating]]
        p = pts[(pts["tenor"] >= 0.9) & (pts["tenor"] <= 5.6)]
        ax.scatter(p["tenor"], p["ytm"] * 100, s=(18 + 3.2 * np.sqrt(p["n"])).clip(upper=150),
                   color=ORANGE, alpha=0.55, edgecolor="white", linewidth=1.5, zorder=3)
        x, y = curve_xy(fit)
        ax.plot(x, y, color=ORANGE, zorder=4)
        ax.plot(x[-1], y[-1], "o", color=ORANGE, ms=6, mec="white", mew=1.5, zorder=5)
        # etiqueta de la curva propia, donde no choque con las del documento
        doc_ends = [d[c].iloc[-1] for c, _ in tramos]
        yy = y[-1]
        for e in sorted(doc_ends):
            if abs(yy - e) < 0.22:
                yy = e - 0.24 if yy <= e else e + 0.24
        end_label(ax, 5.0, y[-1], "Latinex observado", dy=yy - y[-1])
        ax.set_title(rating, loc="left", fontsize=10.5, color=INK, pad=8, fontweight="bold")
        style_axes(ax, ylim)
        ax.tick_params(labelleft=True)
    axes[0].set_ylabel("Rendimiento anual")
    handles = [Line2D([], [], color=BLUE_RAMP3[1], lw=2, label="Documento · curva por tamaño de emisión (más oscuro = emisión más pequeña)"),
               Line2D([], [], color=ORANGE, lw=2, marker="o", ms=7, mec="white", mew=1.5,
                      label="Latinex · curva ajustada y medianas observadas")]
    fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.008, 0.885), frameon=False, ncol=2,
               fontsize=8.8, columnspacing=2.2)
    titles(fig, "Figura 4 · Tamaño de emisión: el mercado real ya es el tramo pequeño",
           "Casi todo lo que opera en Latinex son series de menos de USD 10 MM. A 1-2 años paga igual o más que el tramo más pequeño del documento; a 5 años, menos.")
    source_note(fig, nota + " El tramo “USD 50 MM o más” del documento casi no existe en el mercado secundario local.")
    fig.savefig(OUT_DIR / "fig4_tamano_emision.png")
    plt.close(fig)


# --- Versiones angostas para pegar en el cuerpo de un correo ---------------------
EMAIL_RC = {"font.size": 10.5, "xtick.labelsize": 10, "ytick.labelsize": 10}


def _email_title(fig, title, y=0.985):
    fig.text(0.012, y, title, fontsize=12, fontweight="bold", va="top", ha="left", color=INK)


def correo_fig1(tam, fits):
    """BBB y BB por tamaño de emisión (la gráfica del correo original) + Latinex."""
    with plt.rc_context(EMAIL_RC):
        fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.9), sharey=True)
        fig.subplots_adjust(top=0.74, bottom=0.13, wspace=0.20, left=0.075, right=0.925)
        tramos = [("usd_50mm_mas", "50+"), ("usd_10_50mm", "10-50"), ("usd_0_10mm", "0-10")]
        for ax, rating in zip(axes, ["BBB(pan)", "BB(pan)"]):
            d = tam[tam["calificacion"] == rating]
            ends = []
            for (col, lab), color in zip(tramos, BLUE_RAMP3):
                ax.plot(d["tenor"], d[col], color=color)
                ax.plot(d["tenor"].iloc[-1], d[col].iloc[-1], "o", color=color, ms=6, mec="white", mew=1.5)
                ax.text(5.13, d[col].iloc[-1], lab, va="center", ha="left", fontsize=9.5)
                ends.append(d[col].iloc[-1])
            pts, fit = fits[RATING_TO_TIER[rating]]
            p = pts[(pts["tenor"] >= 0.9) & (pts["tenor"] <= 5.6)]
            ax.scatter(p["tenor"], p["ytm"] * 100, s=(16 + 2.6 * np.sqrt(p["n"])).clip(upper=120),
                       color=ORANGE, alpha=0.5, edgecolor="white", linewidth=1.2, zorder=3)
            x, y = curve_xy(fit)
            ax.plot(x, y, color=ORANGE, lw=2.4, zorder=4)
            ax.plot(x[-1], y[-1], "o", color=ORANGE, ms=6, mec="white", mew=1.5, zorder=5)
            yy = y[-1]
            for e in sorted(ends):
                if abs(yy - e) < 0.27:
                    yy = e + 0.29 if yy >= e else e - 0.29
            end_label(ax, 5.0, y[-1], "Latinex", dy=yy - y[-1], size=9.5)
            ax.set_title(rating, loc="left", fontsize=11, color=INK, pad=6, fontweight="bold")
            style_axes(ax, (5.0, 9.6), xmax=6.1)
            ax.tick_params(labelleft=True)
        handles = [Line2D([], [], color=BLUE_RAMP3[1], lw=2, label="Documento, por tamaño de emisión (USD MM)"),
                   Line2D([], [], color=ORANGE, lw=2.4, marker="o", ms=6, mec="white", mew=1.2,
                          label="Latinex, operaciones reales")]
        fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.005, 0.915), frameon=False, ncol=2,
                   fontsize=9.5, columnspacing=1.8, handlelength=1.8)
        _email_title(fig, "Panamá BBB y BB local: curvas del documento y mercado real")
        fig.savefig(OUT_DIR / "correo_fig1_tamano.png")
        plt.close(fig)


def correo_fig2(cur, fits):
    """Por calificación: curva base del documento, Latinex y Tesoro Panamá."""
    with plt.rc_context(EMAIL_RC):
        ratings = RATINGS[1:]
        fig, axes = plt.subplots(1, 4, figsize=(7.2, 3.3), sharey=True)
        fig.subplots_adjust(top=0.70, bottom=0.15, wspace=0.10, left=0.075, right=0.99)
        _, fit_g = fits["TESORO"]
        xg, yg = curve_xy(fit_g)
        for ax, rating in zip(axes, ratings):
            d = cur[cur["calificacion"] == rating]
            ax.plot(xg, yg, color=NEUTRAL, lw=1.5)
            ax.plot(d["tenor"], d["central"], color=BLUE)
            pts, fit = fits[RATING_TO_TIER[rating]]
            p = pts[(pts["tenor"] >= 0.9) & (pts["tenor"] <= 5.6)]
            ax.scatter(p["tenor"], p["ytm"] * 100, s=(14 + 2.2 * np.sqrt(p["n"])).clip(upper=90),
                       color=ORANGE, alpha=0.5, edgecolor="white", linewidth=1.0, zorder=3)
            x, y = curve_xy(fit)
            ax.plot(x, y, color=ORANGE, lw=2.4, zorder=4)
            ax.set_title(rating, loc="left", fontsize=10.5, color=INK, pad=5, fontweight="bold")
            style_axes(ax, (4.8, 9.2), xlabel=False, xmax=5.7)
            ax.set_xticks([1, 3, 5])
        fig.text(0.53, 0.02, "Plazo (años)", ha="center", va="bottom", fontsize=10, color=INK2)
        handles = [Line2D([], [], color=BLUE, lw=2, label="Documento, curva base"),
                   Line2D([], [], color=ORANGE, lw=2.4, marker="o", ms=6, mec="white", mew=1.2,
                          label="Latinex, operaciones reales"),
                   Line2D([], [], color=NEUTRAL, lw=1.5, label="Tesoro Panamá local")]
        fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.005, 0.90), frameon=False, ncol=3,
                   fontsize=9.5, columnspacing=1.6, handlelength=1.8)
        _email_title(fig, "Por calificación: documento frente a mercado real")
        fig.savefig(OUT_DIR / "correo_fig2_calificacion.png")
        plt.close(fig)


# --- Tabla ---------------------------------------------------------------------
def tabla(cur, fits) -> pd.DataFrame:
    rows = []
    _, fit_g = fits["TESORO"]
    for rating, tier in RATING_TO_TIER.items():
        pts, fit = fits[tier]
        for t in [1, 2, 3, 5]:
            doc = cur[(cur["calificacion"] == rating) & (cur["tenor"] == t)]["central"].iloc[0]
            ok = fit is not None and fit.t_min <= t <= fit.t_max + 0.15
            ours = float(fit.predict(float(t)) * 100) if ok else np.nan
            rows.append({
                "calificacion": rating, "plazo": t, "documento_pct": doc,
                "latinex_pct": round(ours, 2) if not np.isnan(ours) else np.nan,
                "diferencia_pb": round((ours - doc) * 100) if not np.isnan(ours) else np.nan,
                "tesoro_panama_pct": round(float(fit_g.predict(float(t)) * 100), 2),
            })
    return pd.DataFrame(rows)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cur, tam, ust_doc = load_doc()
    df, fits, ust_now, ust_date, fmax = load_market()
    desde = fmax - timedelta(days=WINDOW_DAYS)
    nota = (f"Documento: nota “Curvas de Rendimiento — Panamá y Venezuela” (14-dic-2026), con datos de mercado de jul-ago 2026. "
            f"Latinex: operaciones a tasa fija del {fmt_date(desde)} al {fmt_date(fmax)}.")
    fig1(cur, ust_doc, fits, ust_now, ust_date, fmax, nota)
    fig2(cur, fits, nota)
    fig3(cur, fits, nota)
    fig4(tam, fits, nota)
    correo_fig1(tam, fits)
    correo_fig2(cur, fits)
    t = tabla(cur, fits)
    t.to_csv(DOC_DIR / "tabla_comparacion.csv", index=False)
    print(t.to_string(index=False))
    print("UST hoy:", ust_date, ust_now.to_dict("list"))
    print("OK ->", OUT_DIR)


if __name__ == "__main__":
    main()
