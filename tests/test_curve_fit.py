"""Tests para src/analytics/curve_fit.py — Nelson-Siegel sobre medianas
observadas y descomposición del spread."""

from __future__ import annotations

import math
import pathlib
import sys

import numpy as np
import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.analytics.curve_fit import (  # noqa: E402
    MIN_TRADES_PER_POINT,
    NSFit,
    expected_loss_spread_bp,
    fit_nelson_siegel,
    fit_observed,
    nelson_siegel,
    observed_points,
    spread_decomposition,
)
from src.analytics.provisiones import LGD_BY_INSTRUMENT, pd_table  # noqa: E402


# ---------------------------------------------------------------------------
# Nelson-Siegel
# ---------------------------------------------------------------------------
class TestNelsonSiegel:
    def test_limite_largo_plazo_es_beta0(self):
        assert nelson_siegel(500.0, 0.06, -0.02, 0.01, 1.5) == pytest.approx(0.06, abs=1e-4)

    def test_limite_corto_plazo_es_beta0_mas_beta1(self):
        assert nelson_siegel(1e-6, 0.06, -0.02, 0.01, 1.5) == pytest.approx(0.04, abs=1e-6)

    def test_escalar_y_vector(self):
        assert isinstance(nelson_siegel(2.0, 0.06, -0.02, 0.01, 1.5), float)
        v = nelson_siegel([1.0, 2.0], 0.06, -0.02, 0.01, 1.5)
        assert v.shape == (2,)

    def test_tenor_no_positivo_falla(self):
        with pytest.raises(ValueError):
            nelson_siegel(0.0, 0.06, -0.02, 0.01, 1.5)

    def test_recupera_parametros_sin_ruido(self):
        t = np.array([0.5, 1, 2, 3, 4, 5, 7, 10])
        y = nelson_siegel(t, 0.065, -0.02, 0.015, 1.8)
        fit = fit_nelson_siegel(t, y)
        assert fit.lam == pytest.approx(1.8, abs=1e-9)
        assert fit.beta0 == pytest.approx(0.065, abs=1e-8)
        assert fit.beta1 == pytest.approx(-0.02, abs=1e-8)
        assert fit.beta2 == pytest.approx(0.015, abs=1e-8)
        assert fit.rmse < 1e-10

    def test_reproduce_joroba_observada(self):
        """Curva tipo BBB(pan) Latinex: 1y 6.96, 2y 7.90, 3y 6.98, 5y 7.38."""
        t = [0.5, 1, 2, 3, 4, 5]
        y = [0.0612, 0.0696, 0.0790, 0.0745, 0.0735, 0.0738]
        fit = fit_nelson_siegel(t, y)
        # El máximo de la curva ajustada cae en el tramo 1-3 años, no al final
        grid = np.linspace(0.5, 5, 46)
        t_peak = grid[int(np.argmax(fit.predict(grid)))]
        assert 1.0 <= t_peak <= 3.5
        assert fit.predict(2.0) > fit.predict(0.5)
        assert fit.rmse < 0.004  # < 40 pb

    def test_suaviza_no_interpola_con_mas_de_3_puntos(self):
        t = [0.5, 1, 2, 3, 4, 5]
        y = [0.060, 0.070, 0.079, 0.070, 0.077, 0.074]  # diente de sierra
        fit = fit_nelson_siegel(t, y)
        assert fit.rmse > 1e-4
        assert not fit.exact

    def test_tres_puntos_es_exacto(self):
        fit = fit_nelson_siegel([1, 3, 5], [0.05, 0.057, 0.0565])
        assert fit.exact
        assert fit.rmse < 1e-6

    def test_pesos_acercan_la_curva_al_punto_pesado(self):
        t = [0.5, 1, 2, 3, 4, 5]
        y = [0.060, 0.070, 0.079, 0.070, 0.077, 0.074]
        base = fit_nelson_siegel(t, y)
        pesado = fit_nelson_siegel(t, y, weights=[1, 1, 1, 400, 1, 1])
        assert abs(pesado.predict(3.0) - 0.070) < abs(base.predict(3.0) - 0.070)

    @pytest.mark.parametrize("t,y", [([1, 2], [0.05, 0.06]), ([1, 1, 1], [0.05, 0.06, 0.07])])
    def test_menos_de_tres_tenores_distintos_falla(self, t, y):
        with pytest.raises(ValueError):
            fit_nelson_siegel(t, y)

    def test_longitudes_distintas_falla(self):
        with pytest.raises(ValueError):
            fit_nelson_siegel([1, 2, 3], [0.05, 0.06])

    def test_pesos_invalidos_fallan(self):
        with pytest.raises(ValueError):
            fit_nelson_siegel([1, 2, 3], [0.05, 0.06, 0.07], weights=[1, 0, 1])

    def test_in_range(self):
        fit = fit_nelson_siegel([1, 3, 5, 7], [0.05, 0.057, 0.0565, 0.059])
        assert fit.in_range(1.5) and fit.in_range(7.0)
        assert not fit.in_range(0.5) and not fit.in_range(10.0)


# ---------------------------------------------------------------------------
# Puntos observados
# ---------------------------------------------------------------------------
def _trades(rows):
    return pd.DataFrame(
        rows,
        columns=["plazo_residual_anos", "ytm_calc", "instrumento_clase",
                 "rating_tier", "rating_proxy"],
    )


@pytest.fixture
def df_mercado():
    rows = []
    # Tesoro: 1y, 3y, 5y
    for plazo, y in [(1.0, 0.0488), (3.1, 0.0571), (4.9, 0.0565)]:
        rows += [(plazo, y, "NOTAS DEL TESORO", "T1", "AAA(pan)")] * 6
    # T4 con calificación de emisor: 1y, 2y, 3y, 5y
    for plazo, y in [(0.9, 0.0696), (2.1, 0.0790), (3.0, 0.0698), (5.0, 0.0738)]:
        rows += [(plazo, y, "BONOS", "T4", "BBB(pan)")] * 8
    # T4 por proxy sectorial: mucho más alto, mismo tenor 2y
    rows += [(2.0, 0.0970, "BONOS", "T4", "BBB(pan) [sector-proxy]")] * 20
    # Punto con muy pocas operaciones (se descarta)
    rows += [(7.0, 0.09, "BONOS", "T4", "BBB(pan)")] * (MIN_TRADES_PER_POINT - 1)
    return _trades(rows)


class TestObservedPoints:
    def test_tesoro_solo_instrumentos_del_tesoro(self, df_mercado):
        pts = observed_points(df_mercado, tesoro=True)
        assert list(pts["tenor_centro"]) == [1.0, 3.0, 5.0]
        assert pts["ytm"].tolist() == pytest.approx([0.0488, 0.0571, 0.0565])

    def test_tier_excluye_tesoro_y_proxy_sectorial(self, df_mercado):
        pts = observed_points(df_mercado, tier="T4")
        assert list(pts["tenor_centro"]) == [1.0, 2.0, 3.0, 5.0]
        assert pts.loc[pts["tenor_centro"] == 2.0, "ytm"].iloc[0] == pytest.approx(0.0790)

    def test_incluir_proxy_sectorial_mueve_la_mediana(self, df_mercado):
        pts = observed_points(df_mercado, tier="T4", exclude_sector_proxy=False)
        assert pts.loc[pts["tenor_centro"] == 2.0, "ytm"].iloc[0] == pytest.approx(0.0970)

    def test_descarta_puntos_con_pocas_operaciones(self, df_mercado):
        pts = observed_points(df_mercado, tier="T4")
        assert 7.0 not in pts["tenor_centro"].tolist()

    def test_tenor_reportado_es_el_promedio_real(self, df_mercado):
        pts = observed_points(df_mercado, tier="T4")
        assert pts.loc[pts["tenor_centro"] == 1.0, "tenor"].iloc[0] == pytest.approx(0.9)

    def test_peso_es_raiz_de_n(self, df_mercado):
        pts = observed_points(df_mercado, tier="T4")
        assert np.allclose(pts["peso"], np.sqrt(pts["n"]))

    def test_tier_sin_datos_devuelve_vacio(self, df_mercado):
        pts = observed_points(df_mercado, tier="T2")
        assert pts.empty and "ytm" in pts.columns

    def test_requiere_tier_o_tesoro(self, df_mercado):
        with pytest.raises(ValueError):
            observed_points(df_mercado)

    def test_columnas_faltantes_fallan(self):
        with pytest.raises(ValueError):
            observed_points(pd.DataFrame({"ytm_calc": [0.05]}), tesoro=True)

    def test_fit_observed(self, df_mercado):
        fit = fit_observed(observed_points(df_mercado, tier="T4"))
        assert isinstance(fit, NSFit)
        # A 1.5 años la curva ajustada queda entre los puntos de 1y y 2y
        assert 0.0696 <= fit.predict(1.5) <= 0.0800

    def test_fit_observed_none_si_pocos_puntos(self, df_mercado):
        assert fit_observed(observed_points(df_mercado, tier="T2")) is None
        assert fit_observed(None) is None


# ---------------------------------------------------------------------------
# Descomposición del spread
# ---------------------------------------------------------------------------
class TestSpreadDecomposition:
    def test_pe_bbb_internacional_es_84pb(self):
        """T4 internacional (B+): PD 1.86%, LGD 45% → ~84 pb/año."""
        pd_1y = pd_table("internacional")["T4"]["pd_1y"]
        lgd = LGD_BY_INSTRUMENT["BONOS"]["lgd"]
        assert pd_1y == pytest.approx(0.0186)
        assert expected_loss_spread_bp(pd_1y, lgd) == pytest.approx(84.5, abs=0.5)

    def test_no_depende_del_horizonte(self):
        a = expected_loss_spread_bp(0.0186, 0.45, 1.0)
        b = expected_loss_spread_bp(0.0186, 0.45, 1.5)
        c = expected_loss_spread_bp(0.0186, 0.45, 5.0)
        assert a == pytest.approx(b) == pytest.approx(c)

    def test_formula_reduced_form(self):
        assert expected_loss_spread_bp(0.02, 0.6) == pytest.approx(
            -math.log(0.98) * 0.6 * 1e4
        )

    def test_suma_cierra(self):
        d = spread_decomposition(284.0, 0.0186, 0.45, 2.0)
        assert d.perdida_esperada_bp + d.residual_bp == pytest.approx(284.0)
        assert d.residual_bp == pytest.approx(199.5, abs=1.0)
        assert d.cubre_perdida_esperada
        assert d.multiplo_cobertura == pytest.approx(3.36, abs=0.05)

    def test_spread_que_no_cubre(self):
        d = spread_decomposition(50.0, 0.045, 0.45)
        assert d.residual_bp < 0
        assert not d.cubre_perdida_esperada

    def test_pd_cero(self):
        d = spread_decomposition(100.0, 0.0, 0.45)
        assert d.perdida_esperada_bp == 0
        assert d.multiplo_cobertura == math.inf

    def test_lgd_fuera_de_rango_falla(self):
        with pytest.raises(ValueError):
            expected_loss_spread_bp(0.01, 1.5)

    def test_spread_nan_falla(self):
        with pytest.raises(ValueError):
            spread_decomposition(float("nan"), 0.01, 0.45)

    def test_mayor_pd_mayor_pe(self):
        assert expected_loss_spread_bp(0.03, 0.45) > expected_loss_spread_bp(0.01, 0.45)
