"""Curva suavizada sobre medianas OBSERVADAS y descomposición del spread.

Dos piezas, ambas motivadas por la comparación con la nota externa
"Curvas de Rendimiento — Panamá y Venezuela" (14-dic-2026), archivada en
``data/external/docs_usuario_2026-12-14/``:

1. **Nelson-Siegel sobre puntos observados.** La nota externa ajusta NSS/spline
   sobre anclas sintéticas (UST + EMBI + ratios de OAS de EE.UU.). Aquí se usa la
   misma técnica de suavizado pero sobre medianas de operaciones reales de
   Latinex, de modo que la curva conserve la forma que el mercado muestra
   (p. ej. la joroba en 1-3 años) y permita interpolar un tenor intermedio
   (1.5 años) sin depender del bucket.

   Se usa Nelson-Siegel de 4 parámetros (no Svensson de 6): con 5-8 puntos
   observados por tier, 6 parámetros interpolan exactamente y no suavizan nada.

2. **Descomposición spread = pérdida esperada + residual** (lógica de
   Longstaff, Mithal & Neis, 2005). La parte de pérdida esperada sale de la misma
   PD y LGD que usa ``provisiones.py``; el residual es prima de liquidez,
   técnica de mercado e incertidumbre sobre la calificación.

Sin dependencias fuera de numpy/pandas: el ajuste es una búsqueda en rejilla
sobre lambda con mínimos cuadrados ponderados en forma cerrada para los betas.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np
import pandas as pd

from src.analytics.provisiones import cumulative_pd

TESORO_CLASES = ("LETRAS DEL TESORO", "NOTAS DEL TESORO", "BONOS DEL TESORO")

# Centros de tenor (años) a los que se asigna cada operación por cercanía.
TENOR_CENTERS: tuple[float, ...] = (0.5, 1.0, 2.0, 3.0, 4.0, 5.0, 7.0, 10.0)
MAX_TENOR = 12.0
MIN_TRADES_PER_POINT = 5
MIN_POINTS_FOR_FIT = 3

# Rejilla de lambda (años). El piso de 1.0 es deliberado: con lambda < 1 la
# curvatura se concentra en el tramo de meses y el ajuste persigue el ruido del
# punto de 0.5 años (ondulaciones en 1-2 años). Probado contra Latinex al
# 2026-10-20: subir el piso de 0.3 a 1.0 cuesta ≤ 5 pb de RMSE en Tesoro y T4.
_LAMBDA_GRID = np.round(np.arange(1.0, 5.01, 0.1), 2)


# ---------------------------------------------------------------------------
# Nelson-Siegel
# ---------------------------------------------------------------------------
def _ns_loadings(t: np.ndarray, lam: float) -> np.ndarray:
    """Matriz [1, pendiente, curvatura] de Nelson-Siegel para tenores t > 0."""
    x = np.asarray(t, dtype=float) / lam
    slope = (1.0 - np.exp(-x)) / x
    curv = slope - np.exp(-x)
    return np.column_stack([np.ones_like(x), slope, curv])


def nelson_siegel(t, beta0: float, beta1: float, beta2: float, lam: float):
    """y(t) = b0 + b1·(1−e^(−t/λ))/(t/λ) + b2·[(1−e^(−t/λ))/(t/λ) − e^(−t/λ)]."""
    t_arr = np.atleast_1d(np.asarray(t, dtype=float))
    if np.any(t_arr <= 0):
        raise ValueError("Nelson-Siegel requiere tenores positivos")
    y = _ns_loadings(t_arr, lam) @ np.array([beta0, beta1, beta2])
    return float(y[0]) if np.isscalar(t) else y


@dataclass(frozen=True)
class NSFit:
    beta0: float
    beta1: float
    beta2: float
    lam: float
    rmse: float          # en unidades de yield (decimal)
    n_points: int
    t_min: float
    t_max: float

    def predict(self, t):
        return nelson_siegel(t, self.beta0, self.beta1, self.beta2, self.lam)

    def in_range(self, t: float) -> bool:
        """True si t cae dentro del rango de tenores observados (sin extrapolar)."""
        return self.t_min <= t <= self.t_max

    @property
    def exact(self) -> bool:
        """Con 3 puntos el ajuste es interpolación exacta: no hay suavizado."""
        return self.n_points <= MIN_POINTS_FOR_FIT


def fit_nelson_siegel(
    tenors: Sequence[float],
    yields: Sequence[float],
    weights: Optional[Sequence[float]] = None,
) -> NSFit:
    """Ajusta Nelson-Siegel por mínimos cuadrados ponderados.

    Para cada lambda de la rejilla los betas salen en forma cerrada; se elige
    el lambda de menor error cuadrático ponderado.
    """
    t = np.asarray(tenors, dtype=float)
    y = np.asarray(yields, dtype=float)
    if t.shape != y.shape:
        raise ValueError("tenors y yields deben tener la misma longitud")
    if len(np.unique(t)) < MIN_POINTS_FOR_FIT:
        raise ValueError(
            f"Se requieren al menos {MIN_POINTS_FOR_FIT} tenores distintos, "
            f"recibidos {len(np.unique(t))}"
        )
    if np.any(t <= 0):
        raise ValueError("Los tenores deben ser positivos")
    w = np.ones_like(t) if weights is None else np.asarray(weights, dtype=float)
    if w.shape != t.shape or np.any(w <= 0):
        raise ValueError("weights debe ser positivo y de la misma longitud")
    sw = np.sqrt(w)

    best: Optional[tuple[float, np.ndarray, float]] = None
    for lam in _LAMBDA_GRID:
        X = _ns_loadings(t, float(lam))
        betas, *_ = np.linalg.lstsq(X * sw[:, None], y * sw, rcond=None)
        resid = y - X @ betas
        sse = float(np.sum(w * resid**2))
        if best is None or sse < best[2] - 1e-18:
            best = (float(lam), betas, sse)
    lam, betas, _ = best
    resid = y - _ns_loadings(t, lam) @ betas
    return NSFit(
        beta0=float(betas[0]), beta1=float(betas[1]), beta2=float(betas[2]),
        lam=lam, rmse=float(np.sqrt(np.mean(resid**2))), n_points=int(len(t)),
        t_min=float(t.min()), t_max=float(t.max()),
    )


# ---------------------------------------------------------------------------
# Puntos observados
# ---------------------------------------------------------------------------
def observed_points(
    df: pd.DataFrame,
    tier: Optional[str] = None,
    tesoro: bool = False,
    exclude_sector_proxy: bool = True,
    min_n: int = MIN_TRADES_PER_POINT,
) -> pd.DataFrame:
    """Medianas observadas por tenor, listas para ajustar.

    Cada operación se asigna al centro de tenor más cercano
    (``TENOR_CENTERS``). Por punto se reporta el tenor medio real de las
    operaciones (no el centro), la mediana de YTM y el número de operaciones.

    - ``tesoro=True``: sólo Letras/Notas/Bonos del Tesoro de Panamá.
    - ``tier='T4'``: corporativos de ese tier, excluyendo Tesoro.
    - ``exclude_sector_proxy``: descarta calificaciones asignadas por proxy
      sectorial (``rating_proxy`` con sufijo ``[sector-proxy]``), que son más
      ruidosas que las de emisor.

    Columnas: tenor_centro, tenor, ytm, n, peso (= sqrt(n)).
    """
    if not tesoro and tier is None:
        raise ValueError("Indica tier=... o tesoro=True")
    need = {"plazo_residual_anos", "ytm_calc", "instrumento_clase"}
    missing = need - set(df.columns)
    if missing:
        raise ValueError(f"Faltan columnas: {sorted(missing)}")

    is_gov = df["instrumento_clase"].isin(TESORO_CLASES)
    if tesoro:
        d = df[is_gov]
    else:
        d = df[~is_gov & (df["rating_tier"] == tier)]
        if exclude_sector_proxy and "rating_proxy" in d.columns:
            d = d[~d["rating_proxy"].astype(str).str.contains("sector-proxy", regex=False)]
    d = d[(d["plazo_residual_anos"] > 0.2) & (d["plazo_residual_anos"] <= MAX_TENOR)]
    d = d.dropna(subset=["ytm_calc", "plazo_residual_anos"])
    cols = ["tenor_centro", "tenor", "ytm", "n", "peso"]
    if d.empty:
        return pd.DataFrame(columns=cols)

    centers = np.array(TENOR_CENTERS)
    idx = np.abs(d["plazo_residual_anos"].to_numpy()[:, None] - centers[None, :]).argmin(axis=1)
    d = d.assign(tenor_centro=centers[idx])
    out = (
        d.groupby("tenor_centro")
        .agg(tenor=("plazo_residual_anos", "mean"),
             ytm=("ytm_calc", "median"),
             n=("ytm_calc", "size"))
        .reset_index()
    )
    out = out[out["n"] >= min_n].sort_values("tenor").reset_index(drop=True)
    out["peso"] = np.sqrt(out["n"])
    return out[cols]


def fit_observed(points: pd.DataFrame) -> Optional[NSFit]:
    """Ajusta NS sobre la salida de ``observed_points``; None si hay < 3 puntos."""
    if points is None or len(points) < MIN_POINTS_FOR_FIT:
        return None
    return fit_nelson_siegel(points["tenor"], points["ytm"], points["peso"])


# ---------------------------------------------------------------------------
# Descomposición del spread
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SpreadDecomposition:
    spread_total_bp: float
    perdida_esperada_bp: float
    residual_bp: float          # liquidez + técnica + incertidumbre de calificación
    pd_1y: float
    pd_cumulative: float
    lgd: float
    horizon_years: float

    @property
    def cubre_perdida_esperada(self) -> bool:
        return self.residual_bp >= 0

    @property
    def multiplo_cobertura(self) -> float:
        """Veces que el spread cubre la pérdida esperada anualizada."""
        if self.perdida_esperada_bp <= 0:
            return math.inf
        return self.spread_total_bp / self.perdida_esperada_bp


def expected_loss_spread_bp(pd_1y: float, lgd: float, horizon_years: float = 1.0) -> float:
    """Spread anual (pb) que compensa exactamente la pérdida esperada.

    Fórmula de intensidad de default (reduced-form), la misma del Modelo 4 de
    la nota externa:  s = −ln(1 − PD_acum(h)) × LGD / h.

    Con la PD acumulada de ``provisiones.cumulative_pd`` (riesgo constante),
    esto equivale a −ln(1 − PD_1y) × LGD y no depende del horizonte.
    """
    if not 0 <= lgd <= 1:
        raise ValueError(f"lgd debe estar en [0, 1], recibido {lgd}")
    pd_h = cumulative_pd(pd_1y, horizon_years)
    if pd_h >= 1:
        return math.inf
    return -math.log(1.0 - pd_h) * lgd / horizon_years * 1e4


def spread_decomposition(
    spread_bp: float,
    pd_1y: float,
    lgd: float,
    horizon_years: float = 1.0,
) -> SpreadDecomposition:
    """Parte un spread observado en pérdida esperada y residual.

    El residual NO es ganancia libre: remunera iliquidez de la serie,
    condiciones técnicas de oferta/demanda y el riesgo de que la calificación
    (o su equivalencia global) sea optimista. Tampoco descuenta el costo de
    capital, que la Calculadora trata aparte.
    """
    if spread_bp is None or (isinstance(spread_bp, float) and math.isnan(spread_bp)):
        raise ValueError("spread_bp no disponible")
    el_bp = expected_loss_spread_bp(pd_1y, lgd, horizon_years)
    return SpreadDecomposition(
        spread_total_bp=float(spread_bp),
        perdida_esperada_bp=el_bp,
        residual_bp=float(spread_bp) - el_bp,
        pd_1y=pd_1y,
        pd_cumulative=cumulative_pd(pd_1y, horizon_years),
        lgd=lgd,
        horizon_years=horizon_years,
    )
