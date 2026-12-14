# Análisis comparativo — "Curvas de Rendimiento, Panamá y Venezuela" (mesa de crédito, 14-dic-2026) vs. metodología del repo

Fecha del análisis: 2026-12-14. Base de datos del repo con corte 2026-10-20 (91,228 operaciones Latinex, 18,435 con YTM calculada).

## 1. Qué es el documento

Nota de mercado para un hedge fund. Construye curvas de rendimiento "fair value" de 0 a 5 años para cinco calificaciones locales de Panamá (AAA(pan) a BB(pan)) con cuatro modelos (Nelson-Siegel-Svensson, spline cúbico, regresión log-lineal y un modelo estructural PD/recuperación), añade una prima por tamaño de emisión (cap. 8) y extiende el ejercicio a papeles comerciales de Venezuela (cap. 9-17) con un quinto modelo 25% mercado / 75% académico.

Su propósito es *pricing relativo* para un inversionista externo. No trata provisiones, capital regulatorio ni posicionamiento histórico, que son el núcleo de nuestra herramienta.

## 2. Comparación metodológica

| Dimensión | Documento (mesa de crédito) | Repo (credito_Panama) |
|---|---|---|
| Fuente de niveles | **Ninguna operación panameña observada.** Anclas construidas por "matrix pricing": UST + spread soberano interpolado desde EMBI + prima AAA(pan) supuesta (30-85 pb) × ratios de OAS corporativo de EE.UU. (ICE BofA/FRED) | **Operaciones reales de Latinex** vía API pública; YTM recalculada por bisección sobre flujos reconstruidos; 6,540 operaciones corporativas a tasa fija < 5.5 años en los últimos 365 días |
| Benchmark libre de riesgo | UST (par, 10-jul-2026) + spread soberano externo (EMBI, duración 7-8 años, interpolado a 1-10 años por el escritorio) | **Tesoro Panamá negociado localmente** (Letras, Notas, Bonos) por mismo bucket y trimestre; spread_bp = YTM − Tesoro |
| Forma de la curva | Suave y monótona por construcción (NSS / spline sobre 6 anclas) | Mediana observada por bucket (0-1, 1-3, 3-5, 5-7, 7-10, 10+); sin suavizado, captura jorobas reales |
| Calificación | 5 escalones nacionales, curva por escalón | Tiers T1-T5 (proxy nacional histórico) + `CURRENT_RATINGS`; separación explícita entre rating histórico y actual |
| Historia | Ninguna: foto a jul-ago 2026 | 10 años de operaciones; percentil 5 años por bucket y por spread |
| Tamaño de emisión | Prima por tramo (0-10 / 10-50 / 50+ MM) con elasticidad β≈0.40 de literatura; curva "base" = 50 MM+ | No modelada explícitamente; `montoSerie` disponible por ISIN (ver §3.5) |
| Riesgo de crédito estructural | M4: spread = −ln(1−PD)(1−R)/T, R=40%, PD de estudios S&P/Moody's con mapeo local→global del escritorio | Provisión EL = PD × LGD × EAD con PD acumulada 1−(1−p)^h; dos tablas de PD (nacional Basel-proxy e internacional anclada en S&P 2020); LGD por instrumento (45% bonos, 75% T2, 100% AT1) |
| Capital | No tratado | RWA × 8% (Acuerdo 1-2015), RW por clase de activo según Acuerdo 3-2016; vista económica opcional 150% |
| Ajustes idiosincráticos | Excluidos expresamente (§6.3) | Multiplicadores cualitativos de PD, haircuts por garantías, recargo por concentración |
| Verdicto | Rango "fair value" por calificación y tenor | Margen neto vs. hurdle de capital, por escenario |

## 3. Verificación empírica contra nuestra base

### 3.1 El insumo UST está bien
Los siete puntos UST que cita (1m 3.71, 3m 3.85, 6m 3.99, 1y 4.06, 2y 4.21, 3y 4.22, 5y 4.30) coinciden exactamente con nuestra serie del Tesoro de EE.UU. del 2026-07-10.

### 3.2 El soberano local no es el EMBI
Tesoro Panamá negociado en Latinex (mediana YTM, últimos 365 días, tenor ±0.5 años):

| Tenor | n | YTM mediana | Implícito en el documento (AAA(pan) − prima AAA) |
|---|---|---|---|
| 1 año | 87 | 4.88% | ≈ 4.69% |
| 3 años | 86 | 5.71% | ≈ 5.1% |
| 5 años | 169 | 5.65% | ≈ 5.22% |

El soberano local opera 20-60 pb por encima de la curva externa interpolada que usa el documento. Para una tesorería panameña el costo de oportunidad es el Tesoro local, no UST + EMBI.

### 3.3 Las curvas corporativas del documento son demasiado apretadas en 1-3 años
Mediana YTM observada en Latinex por calificación (sin sector-proxy), últimos 365 días, vs. curva "Central" del documento (tramo 50 MM+):

| Calificación | Tenor | Observado Latinex | n | Documento (Central) | Diferencia |
|---|---|---|---|---|---|
| AA(pan) | 1y | 5.96% | 123 | 5.13% | +83 pb |
| AA(pan) | 5y | 6.95% | 33 | 6.35% | +60 pb |
| A(pan) | 1y | 5.79% | 404 | 5.23% | +56 pb |
| BBB(pan) | 1y | 6.96% | 1,512 | 5.45% | **+151 pb** |
| BBB(pan) | 2y | 7.90% | 1,302 | 5.95% | **+195 pb** |
| BBB(pan) | 3y | 6.98% | 352 | 6.36% | +62 pb |
| BBB(pan) | 5y | 7.38% | 294 | 6.99% | +39 pb |
| BB(pan)/NR | 2y | 8.00% | 48 | 6.40% | **+160 pb** |
| BB(pan)/NR | 5y | 7.51% | 213 | 7.70% | −19 pb |

En la ventana jul-ago 2026 (fecha de referencia del documento) los niveles observados son prácticamente los mismos (BBB(pan) 2y: 7.86%; BB(pan) 2y: 8.04%), así que la diferencia no es de fecha.

Lecturas:
- A 5 años el documento y el mercado coinciden dentro de ±60 pb. Ahí el matrix pricing funciona.
- A 1-3 años el mercado panameño exige 150-200 pb más que el documento en BBB y BB. El mercado observado tiene una **joroba en 1-3 años** (BBB: 6.96 → 7.90 → 6.98%) que un NSS o spline ajustado sobre anclas sintéticas monótonas no puede reproducir. Esa joroba es real (emisiones 2024-2025 a tasas altas, VCN y bonos cortos de emisores medianos) y es exactamente el tramo donde cae MASPV Serie B (18 meses).
- Los ratios de OAS de EE.UU. (BB ≈ 3.7× AAA) subestiman la discriminación por riesgo en Panamá en el tramo corto, donde el spread BBB(pan) observado es 262-284 pb sobre Tesoro, no 40-90 pb.

### 3.4 El Modelo 4 (estructural) es un piso por debajo del propio soberano
El M4 del documento da AAA(pan) 5y = 4.36%, que está 130 pb **por debajo** del Tesoro Panamá a 5 años (5.65%). Un "piso teórico" corporativo inferior al soberano local no es utilizable como piso. El motivo es que M4 usa UST + PD global, sin spread soberano, y las PD del mapeo "AAA(pan) ≈ BBB global" son muy bajas.

PD anual implícita en el M4 (despejada de spread = −ln(1−PD)(1−R)/T con R = 40%):

| Calificación | PD 1 año implícita (desde 5y) | Equivalente S&P 2020 (tabla 26) | Nuestra PD T-tier (nacional / internacional) |
|---|---|---|---|
| AAA(pan) | 0.10% | BBB+/A- | T1: 0.03% / 0.30% |
| AA(pan) | 0.18% | BBB | T2: 0.10% / 0.70% |
| A(pan) | 0.45% | BB+/BB | T3: 0.30% / 1.20% |
| BBB(pan) | 1.14% | BB-/B+ | T4: 1.00% / 1.86% |
| BB(pan) | 1.96% | B+ | T5: 3.00% / 4.50% |

Esto es un cruce útil para la discusión MASPV: el mapeo implícito del documento pone BBB(pan) entre BB- y B+, por lo que BBB-(pan) (un escalón abajo) cae en B+. Coincide con la convención que usamos (BBB-.pa ≡ B+, PD 1.86%). El documento mismo lo califica como "aproximación del escritorio, no tabla oficial" (§6.2), igual que nosotros. No es una verificación independiente, pero sí dos escritorios llegando al mismo rango.

### 3.5 La prima por tamaño no se puede validar con datos panameños, y el "tramo base" apenas existe
Cruzando cada operación con el `montoSerie` del instrumento (últimos 730 días, corporativo tasa fija < 5 años):

| Tier | Bucket | Series 0-10 MM (ops / series) | Series 10-50 MM | Series 50 MM+ |
|---|---|---|---|---|
| T4 (BBB) | 1-3y | 2,322 / 47 | 0 | 0 |
| T4 (BBB) | 3-5y | 593 / 21 | 2 / 1 | 53 / 2 |
| T5 (BB/NR) | 1-3y | 112 / 7 | 0 | 0 |
| T3 (A) | 0-1y | 294 / 66 | 11 / 2 | 0 |

El mercado secundario corporativo panameño opera casi en su totalidad en **series menores a USD 10 MM** (los programas son grandes, las series no). La curva "base" del documento (USD 50 MM+) describe un segmento que casi no se negocia; lo que el documento llama "ajuste por tamaño" es, en la práctica, el mercado entero. Con dos series grandes no hay forma de estimar β. La elasticidad 0.40 y los +102-150 pb a 5 años son literatura (Houweling 2005, Edwards 2007) aplicada por analogía, no una medición local.

Ojo: nuestras medianas observadas ya incorporan la iliquidez de serie pequeña. No hay que sumarle la prima del cap. 8 encima, se duplicaría.

### 3.6 Convergencia M1-M3 es tautológica
M1 (NSS) y M2 (spline) coinciden a dos decimales en todas las tablas. Un NSS de 6 parámetros sobre 6 anclas (1, 2, 3, 5, 7, 10 años) es interpolación exacta. Los "tres modelos de mercado que convergen" son una ancla dibujada tres veces; el documento lo reconoce en §4.5 ("parten de las mismas anclas y solo difieren en la técnica de suavizado"). El rango min-máx de la Figura 3 mide la diferencia entre suavizadores, no incertidumbre de mercado.

## 4. Qué es más defendible y para qué

- **Para pricing relativo de emisiones grandes a 3-5 años**: el documento es razonable y su estructura aditiva (libre de riesgo + soberano + corporativo) es estándar. Nuestras medianas confirman sus niveles dentro de ±60 pb en ese tramo.
- **Para el tramo 0-3 años y para series pequeñas (el mercado real de Panamá)**: nuestra base es más defensible porque mide lo que se negocia. El documento subestima rendimientos en 150-200 pb en BBB/BB.
- **Para decisiones de tesorería bancaria (MASPV, Mercantil T2)**: el documento no responde la pregunta. No tiene provisión, capital, hurdle ni historia. Es un insumo de curva, no un veredicto.
- **Para posicionamiento histórico**: sólo nuestra base (percentiles 5 años).

## 5. Qué vale la pena tomar del documento

1. **Suavizado sobre nuestras medianas observadas.** Ajustar NSS o spline sobre las medianas Latinex por tier (no sobre anclas sintéticas) daría una curva continua por calificación, útil para interpolar tenores intermedios (p. ej. 1.5 años para MASPV) sin perder la joroba real. Esfuerzo bajo: ya tenemos los puntos.
2. **Modelo 4 como control de sanidad, corregido.** Reemplazar UST por Tesoro Panamá como base y usar nuestras PD internacionales: el "piso" dejaría de caer por debajo del soberano. Ya tenemos todos los componentes en `provisiones.py`.
3. **Descomposición explícita spread = default + liquidez** (Longstaff-Mithal-Neis). Con nuestra PD × LGD podemos mostrar qué parte del spread observado de BBB(pan) a 2 años (284 pb) es pérdida esperada (≈ 84 pb con PD 1.86% y LGD 45%) y qué parte es liquidez/técnica (≈ 200 pb). Es un argumento directo para la discusión de Tesorería: el spread que paga MASPV excede varias veces la pérdida esperada.
4. **Tabla de PD implícita** como cruce con nuestra tabla de equivalencia nacional→internacional.

No tomar: la prima por tamaño del cap. 8 (duplicaría lo que las medianas ya contienen) ni las curvas 0-3 años.

### 5.1 Implementado (2026-12-14) y corrección a §3.3

Los puntos 1 y 3 quedaron en la Calculadora como **Panel E** (`src/analytics/curve_fit.py`, `tests/test_curve_fit.py`). Se usó Nelson-Siegel de 4 parámetros, no Svensson de 6: con 5-8 puntos por tier, 6 parámetros interpolan y no suavizan.

Al ajustar sobre los datos reales, la forma descrita en §3.3 como "joroba en 1-3 años" resultó ser otra cosa. Los puntos BBB(pan) por tenor forman un **diente de sierra** (0.5y 7.61%, 1.1y 6.89%, 1.8y 7.90%, 3.0y 6.98%, 4.1y 7.70%, 5.0y 7.38%), efecto de qué emisores operan en cada plazo. La curva suavizada es **prácticamente plana en 7.3-7.5% entre 1 y 5 años** (RMSE 40 pb). La conclusión de §3.3 se mantiene, con mejor medida: el documento subestima el tramo corto en BBB(pan) por unos 150-180 pb (curva ajustada 7.28% a 1 año y 7.43% a 2 años, contra 5.45% y 5.95%), y coincide a 5 años (7.37% contra 6.99%).

Resultado del Panel E para BBB(pan) a 1.5 años, últimos 365 días, escala internacional: curva 7.37%, Tesoro Panamá 5.22%, spread 216 pb = 84 pb de pérdida esperada + 131 pb de residual.

## 6. Lectura para MASPV Serie B (BBB-(pan), 18 meses, USD 12.5 MM, 10.25%)

| Referencia | Fair value a ~1.5 años | Exceso del cupón 10.25% |
|---|---|---|
| Documento, BBB(pan) tramo 10-50 MM | 5.78-6.36% | ≈ +400 pb |
| Documento, BB(pan) tramo 10-50 MM | 6.16-6.85% | ≈ +360 pb |
| Latinex observado, BBB(pan) 1-2y | 6.96-7.90% | ≈ +240 pb |
| Latinex observado, BB(pan)/NR 2y | 8.00% | ≈ +225 pb |
| Curva ajustada BBB(pan) a 1.5 años (Panel E) | 7.37% | +288 pb |

Ambos marcos coinciden en que el cupón está muy por encima de la curva de su calificación. El documento lo diría con más fuerza que nosotros, porque sus curvas son más bajas. Eso no cambia el veredicto de la Calculadora (margen neto 8.46% vs. hurdle 12% en escenario base internacional), pero sí lo refuerza desde un marco independiente. La reserva sigue siendo la misma: un cupón tan por encima de curva también puede señalar que el mercado no le cree la calificación.

## 7. Nota sobre la Parte II (Venezuela)

Fuera del alcance del repo. Tres observaciones por si se usa:
- Los cinco datos primarios (sep-nov 2026) no son monótonos en calificación y el documento lo admite (§10.3); B1(ve)* y B2(ve)* son enteramente inventados.
- El Modelo 4 venezolano es un escenario de estrés de convertibilidad (brecha 17% permanente), no un fair value; el documento lo etiqueta correctamente.
- El Modelo 5 (25/75) depende de un solo "exit yield" (VanEck, 10.5%) y el documento advierte que parte de sus cifras provienen de "un resumen automatizado del documento fuente, no de una lectura verbatim" (§16). Verificar antes de usar.
- Aparece Mercantil Servicios Financieros C.A. (A1(ve), 11%, 128 días) entre las emisiones observadas.

## 8. Fuentes

- Documento analizado: `Panama_Curvas_de_Rendimiento.docx` (esta carpeta), 14-dic-2026.
- Base Latinex del repo: `data/processed/trades.parquet`, corte 2026-10-20.
- UST: `data/processed/ust_yields.parquet`, 2026-07-10.
- PD: S&P 2020 Annual Global Corporate Default Study, tabla 26 (`data/external/fuentes_2026-10-22/`).
- Tablas de PD y RW del repo: `src/analytics/provisiones.py`, `src/analytics/capital.py`.
