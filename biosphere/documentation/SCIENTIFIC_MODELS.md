# Modelos matemáticos iniciales

Implementado en [`models/`](../models/biosphere/models/), salvo lo que se indica como pendiente de
la Fase 5 (calibración).  Todo por **m² de suelo** y en SI, salvo que se indique. Los valores numéricos son de **demostración** excepto los que llevan cita.

Clasificación: **[E]** modelo establecido, **[A]** aproximación matemática, **[H]** hipótesis propia por contrastar.

## 1. Estado, entradas y perturbaciones

| Estado | Símbolo | Unidad |
|---|---|---|
| Temperatura del aire | $T$ | °C |
| Vapor de agua del aire | $\chi$ | kg/m³ |
| CO2 del aire | $C$ | kg/m³ |
| Temperatura del sustrato | $T_s$ | °C |
| Agua en el sustrato | $W$ | L/m² |
| Sales disueltas | $S$ | (mS/cm)·L/m² |
| Biomasa seca | $B$ | kg/m² |
| pH del sustrato | $pH$ | — |
| Agua del depósito | $V_d$ | L |

Entradas: niveles de los actuadores (0 a 1). Perturbaciones: temperatura, humedad, radiación $I$ y viento exteriores. Los sensores no ven el estado: ven el estado más ruido, deriva y fallos, y el controlador solo recibe eso.

## 2. Balance térmico [E], de un solo nodo de aire [A]

$$C_{th}\frac{dT}{dt}=Q_{sol}+Q_{cal}+Q_{lamp}-Q_{ref}-Q_{vent}-Q_{pérd}-Q_{sus}-\lambda E$$

| Término (W/m²) | Expresión | Parámetros iniciales |
|---|---|---|
| Solar | $Q_{sol}=a\,\tau\,I$ | $\tau=0{,}60$ transmisividad; $a=0{,}80$ absorción |
| Calefacción | $Q_{cal}=u\,Q_{max}$ | 150 W/m² |
| Lámparas | potencia eléctrica instalada | 60 W/m²; toda acaba como calor o radiación absorbida |
| Refrigeración | $Q_{ref}=\lambda F$, con $F$ agua nebulizada | máx. 250 W/m², decrece por encima del 80 % de HR |
| Ventilación | $Q_{vent}=g\,\rho c_p\,(T-T_{ext})$ | $g=N\,h/3600$ m/s; $N$ renovaciones/h; $h=4$ m |
| Pérdidas | $Q_{pérd}=U\,r\,(T-T_{ext})$ | $U=6$ W/m²K; $r=1{,}6$ m² cubierta/m² suelo |
| Sustrato | $Q_{sus}=h_s(T-T_s)$ | $h_s=8$ W/m²K |
| Latente | $\lambda E$ (apartado 3) | $\lambda=2{,}45$ MJ/kg |

$C_{th}=30$ kJ/m²K agrupa aire, estructura y dosel (el aire solo aporta unos 5). El sustrato sigue $C_s\,dT_s/dt=Q_{sus}$, con $C_s=45$ kJ/m²K.

La renovación de aire suma fugas, ventana (proporcional al viento, coherente con [BOULARD-1995]) y ventiladores: $N=0{,}5+10\,u_{vent}v+40\,u_{fan}$ [A].

**Limitaciones:** temperatura uniforme, sin nodo de cubierta ni radiación térmica al cielo, por lo que subestima el enfriamiento en noches despejadas. El modelo de referencia completo es [VANTHOOR-2011].

## 3. Transpiración: Penman-Monteith de hoja grande [E]

$$\lambda E=\frac{\Delta R_n+\rho c_p\,VPD/r_a}{\Delta+\gamma\,(1+r_c/r_a)}$$

- $R_n=0{,}8\,f_i\,\tau I$, con $f_i=1-e^{-k\,LAI}$ y $k=0{,}7$.
- $r_a=200/(2\,LAI)$ s/m [A].
- $r_c=\left[100+1400\,e^{-\tau I/60}\right]/(LAI\cdot K_s)$ s/m: estomas abiertos con luz, cerrados de noche o con déficit [H].
- $e_s$, $\Delta$ y $\gamma$ según [FAO-56].

Es más adecuado que $K_c\cdot ET_0$ dentro de un invernadero, porque $ET_0$ se define para una pradera al aire libre. Los $K_{cb}$ de los perfiles solo sirven de contraste. Referencias para invernadero: [STANGHELLINI-1987] y [BAILLE-1994].

## 4. Vapor y CO2 [E]

$$h\frac{d\chi}{dt}=E+F-g(\chi-\chi_{ext})-k_c\,r\,[\chi-\chi_{sat}(T_{cub})]^+$$

$$h\frac{dC}{dt}=R_{CO_2}+Iny-P-g(C-C_{ext})$$

La condensación usa una temperatura de cubierta aproximada $T_{cub}=(T+2T_{ext})/3$ [A].

## 5. Balance hídrico del sustrato [E]

$$\frac{dW}{dt}=R-E-D,\qquad D=\frac{[W-W_{cc}]^+}{\tau_d}$$

Es la forma continua de $W_{t+1}=W_t+R-ET-D$. Humedad volumétrica $\theta=W/V$, con $V=15$ L/m², capacidad de contenedor $\theta_{cc}=0{,}60$ y límite de extracción $\theta_{wp}=0{,}15$.

Estrés hídrico, según [FAO-56]:

$$K_s=\min\left(1,\frac{\theta-\theta_{wp}}{(1-p)(\theta_{cc}-\theta_{wp})}\right)$$

con $p$ del cultivo (tomate 0,40; pimiento y lechuga 0,30). **Limitación:** $p$ se definió para suelo; en sustrato, con poco volumen, conviene regar antes.

## 6. Fotosíntesis y crecimiento

Luz y CO2 se combinan en una hipérbola rectangular (forma de [VANHENTEN-1994]) [E para lechuga, H para tomate y pimiento]:

$$P=K_s\,K_n\,f_i\,\frac{(\varepsilon\,PAR)\,(\sigma(T)\,[C-\Gamma])}{\varepsilon\,PAR+\sigma(T)\,[C-\Gamma]}$$

$$\frac{dB}{dt}=c_{\alpha\beta}\,P-c_r\,B\,2^{(T-25)/10}$$

- $c_{\alpha\beta}=0{,}544$ y $c_r=2{,}65\cdot10^{-7}$ s⁻¹ [VANHENTEN-1994].
- $\varepsilon=12{,}8\cdot10^{-9}$ kg CO2/J de PAR interior: el valor publicado, $3{,}55\cdot10^{-9}$ por J de radiación exterior, dividido por un factor supuesto de 0,28 (PAR × transmisión) [H].
- $\sigma(T)$ es una parábola con óptimo cerca de 22 °C, y $\Gamma=5{,}2\cdot10^{-5}$ kg/m³. **Pendiente:** estos coeficientes no se han podido leer en la fuente; hay que verificarlos en la Fase 5.

**Factores limitantes.** Luz y CO2 se compensan gradualmente, por eso no se usa un mínimo entre ellos. Agua y nutrientes multiplican como $K=\min(K_s,K_n)$ (ley del mínimo) [A].

**Área foliar:** $LAI=\min(LAI_{max},\,a_f B)$. **Cosecha potencial:** $Y=B\cdot IC/ms$, con índice de cosecha $IC$ y materia seca del producto $ms$. En tomate, entre el 54 y el 60 % de la materia seca acaba en frutos [HEUVELINK-TESIS].

**Qué es cada número:** la cosecha pesada es *medida*; $B$ hasta hoy es *estimada*; $B$ desde hoy es *predicha* y lleva intervalo.

## 7. Nutrientes: EC y pH

$$\frac{dS}{dt}=R\,EC_{riego}+dosis-E\,EC_{abs}-D\,EC,\qquad EC=S/W$$

$EC_{abs}$ es la concentración con que la planta absorbe [A]. Si es menor que la del riego, la EC sube y hay que lixiviar. **La EC mide sales totales: no dice qué nutriente falta.** La lectura se corrige a 25 °C.

$K_n$ baja linealmente fuera del rango de EC o pH del cultivo [H].

El pH es una escala logarítmica: no se promedia ni se mezcla linealmente. Se modela el balance de ácido con capacidad tampón constante, válido entre pH 5 y 7 [A]:

$$\frac{dpH}{dt}=\frac{-\,n_{ácido}+n_{base}}{\beta\,W}+d_{pH}$$

## 8. Estrés y riesgo de enfermedad

Son **índices de riesgo ambiental de 0 a 1, no diagnósticos**.

- **Térmico:** grados-hora fuera del rango del cultivo.
- **Hídrico:** $1-K_s$ acumulado.
- **Fúngico:** modelo de infección de [MAGAREY-2005], que combina temperatura cardinal y horas de humectación. Sin sensor de hoja mojada, se aproxima por HR > 90 % [A]. Para *Botrytis* en tomate, óptimo de 18 a 23 °C y de 4 a 6 h de agua libre [NCSU-BOTRYTIS]; otras guías dan 2 o 3 h, así que se tratará como rango.

## 8 bis. Lámparas y depósito (implementados)

Las lámparas aportan PAR y calor: $I_{PAR}\,[\mu mol/m^2 s] = \eta\,u_{luz}\,P$ y, a la vez, un término
de calor sensible proporcional a la potencia eléctrica consumida. El control no persigue una
irradiancia instantánea sino la **integral diaria de luz**: acumula el PAR recibido desde el amanecer
y enciende solo si, al ritmo actual, no se alcanzará el objetivo del cultivo [PURDUE-HO238].

El depósito es un estado más: el riego lo vacía y el supervisor bloquea el riego por debajo del 10 %.
Sin esta restricción el modelo regaría con agua inexistente, que es el tipo de incoherencia que hace
inútil a un gemelo.

El índice fúngico es un estado con memoria: sube mientras las condiciones son favorables y baja más
despacio cuando dejan de serlo, saturando en 1. No es un diagnóstico: es un acumulador de horas de
riesgo.

## 9. Método numérico y comprobación

RK4 con paso de 60 s y entradas constantes dentro del paso. El integrador **rechaza** un paso mayor
que el límite de estabilidad en lugar de devolver un número sin sentido. La constante de tiempo más corta es la del vapor: $h/g\approx 50$ s a 70 renovaciones/h, y RK4 es estable hasta unas 2,8 veces ese valor.

[`validacion/comprobacion_diseno.py`](validacion/comprobacion_diseno.py) ejecuta estas ecuaciones 7 días con un tiempo sintético de verano e invierno (sin lámparas, inyección de CO2, $K_n$, pH ni enfermedades, que quedan para las Fases 2 y 5):

| Comprobación | Verano | Invierno |
|---|---|---|
| Cierre de energía y agua | error de redondeo | error de redondeo |
| ET (L/m²·d) | 6,2 | 1,3 |
| Temperatura interior tras el primer día | 21 a 31 °C | 15 a 19 °C |
| Crecimiento (g MS/m²·d) | 10,7 | 5,0 |
| EC del sustrato a los 7 días (inicio 2,5) | 5,1 | 3,1 |

Reducir el paso de 60 a 7,5 s cambia la temperatura final menos de 10⁻⁷ °C.

**Qué demuestra y qué no.** Demuestra coherencia interna y órdenes de magnitud razonables. No es una validación experimental: eso exige comparar con mediciones reales (Fase 5).

## 10. Cinética biológica y oxígeno

Funciones puras en [`kinetics.py`](../models/biosphere/models/kinetics.py), comunes a cualquier sistema. Concentraciones en g/L.

| Relación | Ecuación | Qué significa | Límite |
|---|---|---|---|
| Monod [MONOD-1949] **[E]** | $\mu=\mu_{max}\frac{S}{K_s+S}$ | Con poco sustrato manda encontrarlo; con mucho, la maquinaria celular está saturada | Empírica y para un solo sustrato limitante. $K_s$ y $\mu_{max}$ publicados son muy dispersos [KOVAROVA-1998] |
| Michaelis-Menten **[E]** | $v=\frac{V_{max}S}{K_m(1+I/K_i)+S}$ | Misma forma, pero deducida del complejo enzima-sustrato. El inhibidor compite por el sitio activo: sube la $K_m$ aparente, no baja $V_{max}$ | Enzima muy inferior al sustrato |
| Exceso de sustrato [ANDREWS-1968] **[E]** | $\mu=\mu_{max}\frac{S}{K_s+S+S^2/K_i}$ | Demasiado sustrato también frena; máximo en $S=\sqrt{K_sK_i}$ | En continuo puede dar dos estados estacionarios |
| Producto **[A]** | $(1-P/P_{max})^n$ | El producto acumulado frena hasta detener el crecimiento | $n$ se ajusta con datos |
| Arrhenius **[E]** | $e^{\frac{E_a}{R}\left(\frac{1}{T_{ref}}-\frac{1}{T}\right)}$ | Más temperatura, más moléculas superan la barrera de energía | Solo crece: no vale por encima del óptimo |
| Temperaturas cardinales [ROSSO-1993] **[E]** | Ver código | Curva asimétrica: sube despacio desde $T_{min}$ y cae rápido entre $T_{opt}$ y $T_{max}$ | Exige $T_{opt}>(T_{min}+T_{max})/2$ |
| Consumo **[E]** | $q_S=\mu/Y_{xs}+m$ | Sustrato para construir biomasa más el gasto de seguir viva | Rendimiento constante |
| Producto [LUEDEKING-1959] **[E]** | $q_P=\alpha\mu+\beta$ | Una parte se forma al crecer, otra solo por haber células | |
| Oxígeno | $OTR=k_La\,(O^*-O)$ | El oxígeno entra en proporción a lo que falta para saturar | Líquido bien mezclado |
| Saturación [APHA-OXIGENO] **[E]** | Benson y Krause | A 25 °C solo caben 8,26 mg/L: por eso suele limitar el cultivo | Agua dulce, 1 atm, 0 a 40 °C. Con sales y azúcar cabe menos |
| $k_La$ [VANTRIET-1979] **[A]** | $0{,}026\,(P/V)^{0{,}4}\,v_s^{0{,}5}$ | Agitar y airear crean superficie de contacto | Agua sin electrolitos, 500 a 10 000 W/m³, error de un 40 % |

Fuera de su intervalo, la saturación y el $k_La$ devuelven error en vez de extrapolar.

## 11. Métodos numéricos fuera de línea

En [`numerics.py`](../models/biosphere/models/numerics.py), sobre SciPy. Todos devuelven un error si no hay solución fiable.

- **Trayectorias (LSODA).** Un sistema es *rígido* cuando mezcla procesos muy rápidos y muy lentos: un método explícito debe dar pasos al ritmo del rápido aunque solo interese el lento. LSODA pasa a un método implícito cuando lo detecta.
- **Estado estacionario.** El punto en el que todas las derivadas valen cero. Es *estable* si los autovalores de la matriz jacobiana tienen parte real negativa: cualquier empujón pequeño se amortigua. Puede haber varios y solo se encuentra el cercano al punto de partida.
- **Sensibilidad local.** Cuánto cambia el resultado, en %, por cada 1 % que cambia un parámetro. Dice qué parámetro merece medirse bien. No ve interacciones.

## 12. Biorreactor

Segundo sistema del motor, en [`bioreactor.py`](../models/biosphere/models/bioreactor.py). Estado por **cantidad total** (g, mg, L) y no por concentración, para que el cambio de volumen no obligue a añadir a mano el término de dilución.

$$\frac{dX}{dt}=\mu X-F_{out}\frac{X}{V},\quad \frac{dS}{dt}=F_{in}S_{in}-q_SX-F_{out}\frac{S}{V},\quad \frac{dP}{dt}=q_PX-F_{out}\frac{P}{V}$$

$$\frac{dO}{dt}=k_La(O^*-O)V-\frac{\mu X}{Y_{xo}}-F_{out}\frac{O}{V},\qquad \frac{dV}{dt}=F_{in}-F_{out}$$

Un reactor, tres modos: discontinuo ($F_{in}=F_{out}=0$), semicontinuo ($F_{in}>0$, $F_{out}=0$) y continuo ($F_{in}=F_{out}$, con $D=F/V$).

**Los frenos se multiplican** (sustrato, temperatura, producto y oxígeno): manda el más restrictivo, que es la versión continua de la ley del mínimo.

| Propiedad comprobada | Resultado |
|---|---|
| Estado estacionario del quimiostato | $\mu=D$ y $S^*=\frac{K_sD}{\mu_{max}-D}$, reproducido con error menor del 0,1 % **sin** inhibición por producto ni limitación por oxígeno |
| Lavado | Por encima de $D_{crit}=\mu_{max}\frac{S_{in}}{K_s+S_{in}}$ la biomasa desaparece y queda medio fresco |
| Balance de sustrato | Lo consumido = biomasa/$Y_{xs}$ + mantenimiento integrado |
| Producto | Igual a $\alpha\Delta X+\beta\int X\,dt$ |
| Oxígeno | Sin células se queda en saturación; con transferencia pobre, $S^*$ sube muy por encima de la teoría |

**Dos detalles que corrigen errores fáciles de cometer.** El mantenimiento se multiplica por la saturación de Monod: sin eso, el balance seguiría consumiendo sustrato inexistente y $S$ se volvería negativo. Y el paso máximo de integración depende del $k_La$, porque la constante de tiempo del oxígeno es $1/k_La$: **cuanto mejor aireado está el reactor, más corto debe ser el paso**.

**Estable no es exacto.** El límite se fijó primero en $2/k_La$, que es donde RK4 deja de ser estable. A $k_La$ = 180 h⁻¹ ese paso daba 12,7 mg/L de oxígeno disuelto, por encima de la saturación física, en lugar de los 0,31 reales; con $k_La$ = 20 h⁻¹ daba oxígeno **negativo**. Ahora el límite es $0{,}25/k_La$ y, además, `step` comprueba el dominio del estado y **falla** en vez de devolver un número imposible. La lección general: un método estable puede devolver cualquier disparate con buena cara, y el único modo de detectarlo es comprobar la física del resultado.

Para fermentaciones largas se usa el integrador de paso variable, no RK4 fijo: el sistema es rígido. Un test comprueba que ambos coinciden.

## 13. Componentes hidráulicos

Piezas sueltas en [`hydraulics.py`](../models/biosphere/models/hydraulics.py), compartidas por los sistemas en lugar de repetidas dentro de cada uno.

| Componente | Relación | Comprobación |
|---|---|---|
| Depósito | Balance con rebosadero y succión en vacío | Informa de lo rebosado y lo no servido en vez de perderlo |
| Bomba **[A]** | $Q(H)=Q_{max}\sqrt{1-H/H_{max}}$, con semejanza: $Q\propto n$, $H\propto n^2$ | Caudal nulo en $H_{max}$; potencia $=\rho gQH/\eta$ |
| Válvula **[E]** | $Q=K_v\,f(a)\sqrt{\Delta p}$, con apertura lineal o isoporcentual | Kv reproducido a 1 bar; caudal con la raíz de la presión |
| Tubería **[E]** | Darcy-Weisbach con $f=64/Re$ (laminar) o Swamee-Jain (turbulento) | En laminar coincide con Hagen-Poiseuille hasta 1e-9; en liso, exponente 1,77 (Blasius predice 1,75) |
| Punto de trabajo | Corte de la curva de la bomba con la del circuito, por bisección | El resultado está en las dos curvas a la vez |

Ejemplo con bomba de 1,2 L/s y 20 m sobre 50 m de tubo de 25 mm: a 2 m de altura geométrica da 0,885 L/s (132 W) y a 15 m, 0,452 L/s (126 W). Subir la altura reduce el caudal, no la potencia: eso es lo que hace que una bomba mal elegida gaste casi lo mismo moviendo la mitad.

**Qué no incluye:** golpe de ariete, transitorios de arranque, cavitación (NPSH), accesorios y codos, y fluidos distintos del agua a 20 °C.

## 14. Tratamiento biológico de agua residual

Tercer sistema del motor, en [`wastewater.py`](../models/biosphere/models/wastewater.py): fangos activos con decantador y recirculación, dos poblaciones (heterótrofas y nitrificantes) y seis estados en kg.

**La variable de operación es la edad del fango**, no el caudal de agua:

$$SRT=\frac{\text{biomasa en el reactor}}{\text{biomasa purgada al día}}=\frac{V}{Q_{purga}\cdot f_{espesado}}$$

El decantador devuelve la biomasa al reactor, así que dentro hay mucha más de la que entraría con el agua: por eso un reactor pequeño trata un caudal grande. Solo sale la que se purga. Por debajo de $1/(\mu-b)$ la población se lava, y como las nitrificantes crecen siete veces más despacio, **son siempre las primeras en perderse**.

| Propiedad comprobada | Resultado |
|---|---|
| Edad del fango | 20 d con la purga por defecto, e **independiente del caudal de agua**: al doblar el caudal no cambia |
| Lavado selectivo | Con SRT 1,25 d (límite teórico 1,47 d) las nitrificantes desaparecen, el amonio sale entero y la DQO se sigue eliminando |
| Balance de DQO | Entrada + lisis = salida + consumo + acumulación, con error menor del 0,3 % |
| Balance de nitrógeno | Entrada = salida + lo acumulado + lo que se va con el fango, error menor del 0,5 % |
| Estado estacionario | Localizado con el buscador de raíces y **estable**: todos los autovalores tienen parte real negativa |
| Demanda de oxígeno | 1,22 kg O₂ por kg de DQO aplicada, dentro del intervalo de ingeniería (1 a 1,5) |

**Dos cosas que el modelo obliga a entender.** La biomasa que muere vuelve al agua como DQO soluble y amonio (lisis): sin ese término, el carbono y el nitrógeno del fango muerto **desaparecerían del balance**, y los tests lo detectan. Y la aireación tiene un umbral neto: con $k_La$ de 1,5 h⁻¹ se elimina el 94 % de la materia orgánica pero solo se nitrifica el 20 %; a partir de 2,5 h⁻¹ el tratamiento es completo y la demanda ya no sube.

**Qué no incluye:** desnitrificación, fósforo, hidrólisis de la fracción particulada, fracción inerte del fango, manto del decantador, alcalinidad y efecto de la temperatura. Es una simplificación docente de ASM1 (13 componentes, 8 procesos), no un sustituto suyo.

## 15. Sensores y actuadores virtuales

En [`instruments.py`](../models/biosphere/models/instruments.py). No modelan biología: modelan **la distancia entre lo que pasa y lo que se mide**, que es donde fallan los controles que funcionaban en simulación.

| Efecto | Qué hace | Comprobación |
|---|---|---|
| Ruido | Gaussiano de desviación declarada | Media centrada en el valor real y σ reproducida al 5 % en 4000 lecturas |
| Deriva | Por día, acumulativa; se borra al calibrar | 0,1 pH/día da exactamente +0,1 tras un día |
| Resolución | Cuantiza la lectura al escalón | 20,2 °C se lee 20,0 con escalón de 0,5; incertidumbre = escalón/√12 |
| Retardo | Cola del valor verdadero | Un escalón tarda en aparecer los segundos declarados |
| Saturación | Recorta **y lo declara** | Fuera de escala, condición `saturado` y `usable = False` |
| Avería | Lectura sin significado | Condición `averiado`, incertidumbre infinita |

El orden importa: el retardo se aplica a la magnitud física, antes de añadir el ruido y la deriva, porque lo que llega tarde es la temperatura, no el error del termómetro.

**Dos niveles de información, no uno.** La *calidad* usa el vocabulario del núcleo (`Quality`: buena, dudosa, mala), que es con el que deciden la base de datos y los lazos de control; la *condición* dice el motivo (nominal, fuera de calibración, derivando, saturado, averiado), que es lo que sirve para diagnosticar. No se define aquí una procedencia ni una calidad paralelas: reutilizar las del núcleo es lo que impide que acaben divergiendo.

Los actuadores llevan recorrido, banda muerta, límite de velocidad y respuesta de primer orden; `command` registra la orden y `advance` mueve la posición, separación que impide el salto instantáneo que un modelo ingenuo permite. Con límite y constante de tiempo a la vez manda el más lento de los dos.

**Toda lectura sale con `Provenance.SIMULATED`**, y el tipo lo impone: construir una con otra procedencia lanza un error. El hardware real de la fase 5 producirá `MEASURED`. Es la garantía estructural de que una simulación no puede pasar por una medición.

## 16. Descriptor de gemelo

En [`twin.py`](../models/biosphere/models/twin.py). No añade física: añade **la correspondencia entre un sistema y una instalación concreta**, que es lo que falta para poder comparar simulación y realidad.

Tres piezas:

1. **`SystemDriver`**: lo que un sistema debe ofrecer para ser un gemelo — avanzar en segundos con unas entradas, exponer observables y declarar sus entradas manipulables. Lo implementan el biorreactor y la depuradora; el resto del programa no los distingue.
2. **`TwinSpec`**: la instalación, en un YAML. Qué sensor mide qué observable, con qué defectos y a qué ritmo; qué actuador mueve qué entrada y con qué recorrido.
3. **`Twin`**: la ejecución, con el estado verdadero separado de las lecturas.

**Observable no es estado.** El biorreactor guarda gramos de biomasa y el sensor mide g/L: la conversión la hace el sistema, que es el único que sabe hacerla. El descriptor no convierte unidades a escondidas; si no coinciden, falla al cargar.

Lo que el descriptor rechaza antes de simular nada: un sensor que mide algo que el sistema no expone, unidades distintas, un actuador que saldría del recorrido físico de su entrada, dos actuadores sobre la misma entrada, una entrada declarada a la vez constante y accionada, un gemelo sin sensores y un descriptor aplicado al sistema equivocado. Cada error dice qué observables o entradas sí existen.

**Lo que todavía no hace:** corregir el estado simulado con las lecturas. Eso es la asimilación de datos (subfase 4.2) y es justo lo que este descriptor permite escribir una sola vez en lugar de una por sistema.

## 17. Asimilación de datos

En [`assimilation.py`](../models/biosphere/models/assimilation.py). Es lo que separa un simulador de un gemelo: **corregir el estado con lo que dicen los sensores** en lugar de dejarlo correr a ciegas.

Se usa un **filtro de Kalman de conjunto** (EnKF). En vez de propagar una matriz de covarianza, se propagan muchas copias del estado y se mide cómo se dispersan:

$$x_i^a = x_i^f + K\,(y + \varepsilon_i - H(x_i^f)),\qquad K = P^{fh}\,(P^{hh} + R)^{-1}$$

donde $P^{fh}$ y $P^{hh}$ se estiman del propio conjunto. Conviene aquí por tres razones: no hay que derivar nada (el modelo se usa como caja negra, así que sirve para los cuatro sistemas), aguanta la no linealidad, y el coste es una integración por miembro.

**Resultado medido.** Gemelo del fermentador con un organismo más rápido que el del modelo ($\mu_{max}$ = 0,52 frente a 0,40 h⁻¹), doce horas, sensores con su ruido y sus periodos reales:

| | Error cuadrático medio en biomasa |
|---|---|
| Simulación a ciegas | 1,41 g/L |
| Con asimilación | 0,58 g/L |

Un 59 % menos de error, **y el filtro sigue yendo por detrás de la verdad**: eso es lo que hay que entender. El filtro no corrige el parámetro equivocado, solo tira del estado hacia las medidas cada vez que llega una. En cuanto se dejara de medir, el error volvería. Estimar parámetros es otro problema (fase 7).

**Tres reglas que el código impone:**

1. **Una lectura inservible no se asimila nunca.** Un sensor saturado o averiado arrastraría el estado hacia un valor inventado y el filtro le daría apariencia de mejora. Se descarta y se dice por qué.
2. **Una medida sin incertidumbre declarada tampoco.** Tendría peso infinito y anularía el modelo.
3. **El conjunto no sale del dominio físico.** Ni el ruido de proceso ni la corrección pueden dejar una concentración negativa.

El estado analizado es una **estimación** (`Provenance.ESTIMATED`), no una medida, y así sale marcado.

**Limitaciones declaradas:** con pocos miembros la covarianza se subestima y el filtro acaba ignorando las medidas, por eso la inflación es un parámetro explícito y se comprueba la dispersión; no hay localización, que haría falta con muchos más estados; y el ruido de proceso se declara, no se deduce: declararlo mal es la causa habitual de que un filtro no funcione.

## 18. Predicción con incertidumbre

En [`forecast.py`](../models/biosphere/models/forecast.py). El conjunto del filtro ya es una muestra de estados posibles: propagarlo hacia delante da una distribución, sin inventar ningún intervalo de confianza.

Lo que importa no es dibujar la banda, es **comprobar que vale lo que dice**. Dos medidas:

- **Cobertura**: fracción de veces que el valor verdadero cae dentro de la banda. Una banda del 80 % debería acertar el 80 %.
- **CRPS**: error medio de la distribución completa, en las unidades de la variable. Se reduce al error absoluto cuando la predicción es una sola cifra, así que permite comparar un gemelo con banda contra uno sin ella.

**Resultado medido** (36 casos, tres semillas, banda del 80 % a una hora vista sobre la biomasa):

| Ruido declarado | Modelo | Cobertura | CRPS (g/L) | Anchura (g/L) |
|---|---|---|---|---|
| 1 %/h | acertado | 0,21 | 0,230 | 0,078 |
| 6 %/h | acertado | 0,69 | 0,138 | 0,364 |
| **10 %/h** | acertado | **0,90** | **0,134** | 0,599 |
| 25 %/h | acertado | 0,98 | 0,234 | 1,636 |
| 10 %/h | sesgado | 0,33 | 0,410 | 0,816 |
| 25 %/h | sesgado | 0,67 | 0,441 | 2,293 |

Con el modelo acertado existe un valor del ruido de proceso que **acierta la cobertura y minimiza el error a la vez**: declarar de menos engaña y declarar de más solo ensancha. Con el modelo sesgado no hay forma: ni al 25 % por hora se alcanza la cobertura prometida, y el CRPS no baja de 0,40. **Un sesgo del modelo no se arregla declarando más incertidumbre.**

**Un detalle numérico con consecuencias.** El ruido de proceso se declara como tasa por hora y crece con la raíz del tiempo, como un paseo aleatorio. Sin eso, avanzar una hora de golpe o en seis tandas de diez minutos daría incertidumbres distintas, y el resultado dependería de un detalle de implementación en vez de del sistema.

La predicción no modifica el gemelo: es una pregunta sobre el futuro, no un avance. Sale marcada como `Provenance.PREDICTED`, que no es ni una medida ni el estado estimado.

## 19. Calibración de instrumentos

En [`iot/calibration.py`](../iot/biosphere/iot/calibration.py). Calibrar es comparar lo que el sensor
lee con un **patrón** de valor conocido. De esa comparación sale una corrección, y de la serie de
correcciones, la deriva.

Modelo de corrección, el de siempre, una recta:

$$ \text{lectura} = g \cdot \text{patrón} + b $$

y el valor corregido es $(\text{lectura} - b)/g$. El ajuste es por mínimos cuadrados.

| Patrones disponibles | Qué se puede afirmar |
|---|---|
| Uno | Solo el cero: $b$ = lectura − patrón, con $g = 1$ |
| El mismo repetido | Lo mismo, más la repetibilidad (desviación entre repeticiones) |
| Dos o más distintos | Cero y ganancia, con el residuo de lo que la recta no explica |

**La regla que más se incumple en la práctica es la primera.** Con un único punto no se puede
afirmar una ganancia: sería deducir una recta de un punto. El tipo lo impide (`gain` vale 1 y
`single_point` es verdadero), y la API publica `gain: null` en vez de un 1,0 que parecería medido.

Fuera del intervalo de patrones usados, corregir es **extrapolar**: `Fit.covers(valor)` dice si el
valor cae dentro, y la decisión de extrapolar se toma sabiéndolo.

**Deriva.** Con una sola calibración no hay deriva que medir, y devolver cero sería afirmar que el
instrumento no deriva: se devuelve `None`. Con dos o más, es el ritmo medio de desplazamiento del
cero, en unidades por día. De ahí sale la única cifra que de verdad se usa al discutir un dato
antiguo: el **error de cero que cabe esperar hoy**, deriva por días transcurridos desde la última
calibración.

**Lo que la calibración no hace.** Un instrumento vencido sigue midiendo y su lectura se sigue
usando: lo que se pierde no es el dato, es la posibilidad de defenderlo. Por eso es un aviso y no un
descarte. Y en modo simulado no hay nada que calibrar: un sensor virtual no deriva ni se ensucia, así
que no se avisa de lo que no existe. Calibrar un modelo contra datos es otra cosa, y no se llama
calibración de instrumento.

## 20. Diseño de experimentos

En [`experiments/design.py`](../experiments/biosphere/experiments/design.py). Un experimento de
invernadero casi nunca falla en el análisis: falla antes, en dos sitios.

**La unidad experimental.** Si el tratamiento se aplica a un compartimento entero, la unidad es el
compartimento y no la planta. Medir cincuenta plantas en dos compartimentos no da $n = 100$, da
$n = 2$ con cincuenta submuestras cada una. El error tiene nombre, pseudorreplicación, y es el más
extendido en el trabajo de invernadero. Aquí lo impide el tipo: `analyse` exige saber en qué unidad
se tomó cada dato, promedia dentro de cada unidad **antes** de comparar, y publica las dos cifras,
`replicates` y `subsamples`, para que se vea la diferencia en vez de ocultarla.

**La potencia.** La diferencia más pequeña que un diseño puede detectar se sabe antes de empezar:

$$ \delta_{\min} = \sigma \sqrt{\tfrac{2}{n}} \cdot \lambda(\alpha, \text{potencia}, \nu) $$

donde $\lambda$ sale de la **t no central**, que es la distribución que de verdad sigue el
contraste, y no de la aproximación normal de los manuales, que se queda corta justo con pocas
unidades. Comprobado contra resultados conocidos: con 16 unidades por grupo se detecta $1{,}03\sigma$
y con 64, $0{,}50\sigma$ (valores de tabla: $1{,}0$ y $0{,}5$). Si $\delta_{\min}$ es mayor que el
efecto que se espera, el experimento no se hace: se rediseña.

**Bloques.** Un invernadero no es homogéneo. Un diseño en bloques completos al azar agrupa las
unidades parecidas (una zona, una tanda) y sortea los tratamientos dentro de cada bloque, con lo que
la variabilidad entre zonas sale de la comparación en vez de ensuciarla. Grados de libertad del
error: $(t-1)(b-1)$, más los que añaden las unidades repetidas dentro de cada bloque.

El análisis es un ANOVA con bloques sobre las medias por unidad. Cuando no queda dispersión residual
—habitual con un modelo determinista— el contraste **no está definido**: $F$ y $p$ se devuelven sin valor, en
lugar de un $p = 0$ que se leería como certeza y que saldría igual con dos tratamientos idénticos.

**Tasas de error comprobadas por simulación** (1 500 experimentos por caso, 6 bloques): sin efecto se
declara significativo cerca del 5 %, y con el efecto que `minimum_difference` promete detectar, cerca
del 80 %. Los intervalos cubren la diferencia verdadera cerca del 95 %. Con más de dos tratamientos se
corrigen por Bonferroni.

## 22. Correcciones de la revisión científica

Las ecuaciones de los apartados anteriores describen el modelo **ya corregido**. Lo que cambió, y por
qué, está en D-32 de TECHNICAL_DECISIONS.md. En resumen:

**Depuradora, demanda de oxígeno.** La DQO consumida que no acaba en biomasa se respira:

$$ \text{O}_2 = 1{,}0\,\bigl(\text{DQO consumida} - 1{,}42\,X_{\text{formada}}\bigr) + 4{,}57\,N_{\text{nitrificado}} $$

El 1,42 es la DQO equivalente de la biomasa (kg DQO/kg SSV), de su fórmula empírica C₅H₇NO₂.
Descontar los kilos de sólidos en vez de su DQO da un 39 % de más. Resultado tras la corrección:
**0,98 kg O₂/kg DQO** aplicada, con nitrificación parcial.

**Invernadero, condensación.** El vapor que condensa en la cubierta cede su calor de vaporización al
aire interior, así que entra en el balance de energía con signo positivo. En una noche húmeda con
2 °C fuera son **86 W/m²**, la mitad de lo que se pierde por la cubierta.

**Biorreactor, oxígeno de mantenimiento.** El sustrato de mantenimiento se oxida por completo a CO₂ y
agua: para glucosa, 192 g de O₂ por cada 180 g de sustrato (1,067 mg de O₂ por mg de sustrato). No
forma biomasa, pero consume oxígeno.

**Biorreactor, paso de integración.** El paso fijo se limita a 0,125/kLa, un octavo de la constante de
tiempo del oxígeno. El valor anterior, 0,25/kLa, era estable pero daba un 15,8 % de error en un
reactor poco aireado. Contra lo que sugiere la intuición, el caso difícil es el reactor **pobre**: su
oxígeno vive en un cuasi-estacionario más rígido.

## 23. Evaluación de modelos aprendidos de datos

Un modelo aprendido no se juzga por su error, sino por su **destreza**: cuánto error quita respecto a
la cosa más tonta que se pueda hacer en su lugar.

$$ \text{destreza} = 1 - \frac{\text{RMSE del modelo}}{\text{RMSE de la referencia}} $$

Vale 0 si empatan, 1 si el modelo acierta exactamente, y negativa si es peor que la referencia. Un
valor negativo se publica tal cual: es un resultado.

**Las dos referencias obligatorias.** Ninguna de las dos tiene parámetros que ajustar, y por eso son
el suelo contra el que medir:

- **Persistencia:** «dentro de un rato habrá lo mismo que ahora». Durísima a corto plazo.
- **Climatología:** la media histórica a esa hora del día, calculada solo con el tramo de
  entrenamiento. Es la que importa a horizontes largos, donde la persistencia ya no vale nada.

**La división de los datos es temporal, con hueco.** En una serie de invernadero la autocorrelación
entre muestras consecutivas es de **0,999** a diez minutos. Repartir al azar pone en el conjunto de
prueba el vecino en el tiempo de un dato de entrenamiento, y el modelo ya lo ha visto. Además hay una
segunda fuga, más fina: al predecir a `h` pasos vista, la respuesta de la última muestra de
entrenamiento está `h` pasos más allá, es decir **dentro del tramo de prueba**. Por eso entre los dos
tramos se deja un hueco del tamaño del horizonte.

Medido sobre 40 días del invernadero virtual, con una regresión lineal de seis coeficientes:

| Horizonte | RMSE con reparto aleatorio | RMSE con reparto temporal | Persistencia |
|---|---|---|---|
| 1 h | 1,20 °C | 1,34 °C | 2,85 °C |
| 6 h | 2,96 °C | 4,20 °C | 14,6 °C |
| 24 h | 3,17 °C | **4,34 °C** | **3,70 °C** |

A una hora la fuga esconde un 11 % del error; a seis, un 30 %. Lo grave está en la fila de 24 h: con
reparto aleatorio el modelo parece batir a la persistencia (3,17 frente a 3,70) y con reparto temporal
no la bate (4,34 frente a 3,70). **La fuga no abarata el número, cambia la conclusión.**

**No se usa R².** En una serie con ciclo diario, el R² se hace alto sin que el modelo aporte nada: le
basta con reproducir que de día hace más calor que de noche. La destreza frente a la climatología
mide justo eso y no se deja engañar.

**Lo que esta evaluación no puede decir.** Si los datos salen del invernadero virtual, mide el acuerdo
con el modelo mecanicista, no con una instalación real. La procedencia es un campo obligatorio de la
ficha y aparece en su primera línea, precisamente para que nadie lea la tabla sin leer eso.

## 24. Detección de averías de sensor por reconstrucción

El control de calidad en línea mira cada sensor por separado: rango, salto brusco y valor congelado.
Eso deja pasar las averías que no parecen averías. Medido en el invernadero virtual, **no detecta
ninguna** de estas cuatro, porque las cuatro dan valores plausibles y sin saltos:

| Avería inyectada | Control por sensor | Reconstrucción |
|---|---|---|
| Sesgo repentino de +1 °C | no la ve | 32,2 h |
| Sesgo repentino de +3 °C | no la ve | 6,5 h |
| Deriva de 4 °C en 30 días | no la ve | 129,3 h |
| Atascado en 21 °C con ruido de 0,1 °C | no la ve | 3,3 h |

**Cómo funciona.** Se reconstruye la temperatura del aire a partir de las demás variables —la del
sustrato, la humedad relativa, la exterior, la radiación y la hora del día— **sin usarla a ella**. Si
el sensor se reconstruyera a partir de sí mismo, un sesgo entraría por los dos lados y se cancelaría.
El residuo de esa reconstrucción es de 0,79 °C, y sobre él va un CUSUM de dos colas, que acumula los
desvíos pequeños y sostenidos y pasa por alto los picos sueltos: la diferencia entre una avería y una
nube.

La variable testigo más valiosa es la temperatura del sustrato. Sigue a la del aire con retardo por
pura inercia térmica, así que un sensor de aire averiado rompe esa relación aunque el resto cuadre.

**Dos cosas que hay que calibrar con datos, no con una tabla.**

1. *El umbral.* Los residuos tienen una autocorrelación de **0,993**: las muestras consecutivas no
   son independientes ni de lejos, y el CUSUM supone que lo son. Con el umbral de libro (5 veces la
   desviación acumulada) dispara cientos de veces al mes. El umbral que de verdad da una falsa alarma
   al mes es **106**, veinte veces mayor, y solo se averigua probándolo sobre un tramo sano.
2. *El tramo de calibración.* Tiene que cubrir al menos el intervalo entre falsas alarmas que se
   pide. Calibrar «una al mes» con diez días es calibrar «ninguna en diez días», que es mucho más
   exigente: el umbral sale en 793 en vez de 106 y un sesgo de un grado deja de detectarse. El
   módulo rechaza esa petición en vez de devolver un número inútil.

**La reconstrucción caduca, y por eso se reajusta.** La relación entre variables cambia conforme
crece el cultivo: el dosel que había hace dos meses tenía la mitad de hoja y transpiraba la mitad.
Con una reconstrucción ajustada una sola vez, el umbral calibrado para una falsa alarma al mes da
**diecisiete** en el tramo siguiente. Reajustando a diario con los treinta días anteriores, la tasa
medida en un tramo sano distinto se queda en **0,0 al mes**.

**El precio del reajuste, declarado.** Un detector que se reajusta aprende como normal cualquier
desvío que crezca más despacio que su ventana, y una deriva lenta de sensor es exactamente eso: tarda
129 h (5,4 días) en delatarse, y con una ventana de 14 días en vez de 30 tarda 346 h. Para esa avería
la herramienta correcta es la calibración contra patrón (apartado 19), que la mide en una tarde. Los
dos métodos no compiten: la calibración dice dónde está el sensor el día que se calibra, y esto dice
qué pasa entre dos calibraciones.

## 25. Anunciar la cosecha antes de recogerla

La pregunta que **no** se contesta aquí es «¿cuánto va a cosechar esta finca?». Para eso harían falta
cosechas reales, y no las hay. Lo que sí se puede medir es **cuánta información del ciclo hace falta**
para que la predicción valga más que la media histórica, y eso es una propiedad del procedimiento.

**Lo primero es comprobar que hay algo que predecir.** Si solo cambia el tiempo, la cosecha simulada
varía un **1,7 %** entre temporadas: con esa variación la media histórica ya acierta y cualquier
modelo parece magnífico sin serlo. Si cambia también el manejo —cada cuánto se riega, cuánto se
ventila, con qué EC—, la variación sube al **14 %**. Por eso las temporadas se generan con el manejo
sorteado, que es lo que pasa entre fincas y entre campañas.

**La unidad de muestreo es la temporada, no el día.** Los cuarenta y un días de una temporada
comparten su cosecha, así que basta un día en el lado de prueba para que el modelo ya haya visto la
respuesta. Medido: repartiendo por temporadas enteras el error es de **0,116 kg/m²**; repartiendo las
mismas filas al azar sale **0,086**, un **26 % más bajo y mentira**. Es la misma lección de la unidad
experimental del apartado 20, aplicada a la validación, y es lo que hace `group_split`.

**El ciclo no es homogéneo.** Un solo modelo lineal para todos los días es entre dos y cinco veces
peor que uno ajustado a cada día del ciclo:

| Día del ciclo | Un modelo | Por día | Media histórica | Regla de tres |
|---|---|---|---|---|
| 10 | 0,170 | 0,076 | 0,215 | 0,155 |
| 20 | 0,114 | 0,046 | 0,215 | 0,111 |
| 30 | 0,080 | 0,021 | 0,215 | 0,072 |
| 40 | 0,069 | 0,014 | 0,215 | 0,036 |

(RMSE en kg frescos/m², sobre doce temporadas guardadas aparte.)

**El modelo por día tiene un límite duro: necesita más temporadas que coeficientes.** Con siete
coeficientes y nueve temporadas, el ajuste pasa por todos los puntos y la predicción de una temporada
nueva se va a 9 kg/m² sobre una cosecha de kilo y medio. El experimento publica cuántas filas por
coeficiente tiene y avisa por debajo de tres.

**Qué no dice esta tabla.** Que el error del día 40 sea el 1 % de la cosecha media no es una promesa
de precisión. Con el manejo fijo la variación es del 1,7 %, así que dentro del simulador la cosecha es
casi una función del estado y del manejo, y una regresión la recupera: eso no es predecir una cosecha,
es recuperar el modelo. Un invernadero real varía mucho más, porque tiene plagas, fallos de riego,
suelo desigual y plantas distintas entre sí, y nada de eso está en el modelo. **No se publica un
predictor de cosecha en la aplicación**: lo que queda establecido es el procedimiento con el que se
evaluará el día que haya cosechas reales.

## 26. Qué puede afirmar un texto sobre la instalación

No es un modelo físico, pero es la regla que protege a todos los demás: ningún texto de la aplicación
puede afirmar una cifra que no salga de una lectura o de un modelo, ni mandar hacer nada.

Cada hecho afirmable lleva **valor, unidad, procedencia y origen**. La procedencia no se declara a
mano: la trae la lectura, así que el día que un sensor sea físico el texto lo dirá sin tocar una
línea. Una lectura marcada como dudosa por el control de calidad no entra en el brief, porque explicar
algo a partir de un dato del que el propio sistema desconfía sería darlo por bueno.

El aviso al pie tampoco se escribe a mano: se deduce de lo que hay dentro. Si hay valores simulados,
lo dice; si hay previstos, lo dice; si hay estimados, lo dice. Si se pudiera escribir a mano, se
podría omitir.

Y un brief sin hechos no autoriza a decir nada: el endpoint devuelve `available: false` y la
aplicación no enseña texto. Rellenar ese hueco con generalidades es justo lo que la pieza impide.

## 27. Elegir consignas: rejilla y búsqueda guiada

El problema es de optimización, no de física: dadas unas tarifas y unas preferencias, qué combinación
de consignas sale más a cuenta durante los próximos tres días. El objetivo es el coste más lo que se
paga por cada hora de estrés y por cada gramo que se deja de crecer, con la referencia de crecimiento
**fija** en la de las consignas actuales.

**Lo que se juega con cada consigna, y cómo cambia con el clima.** El recorrido del objetivo al mover
una sola consigna, en el invernadero virtual, a tres días:

| Consigna | Día frío | Día templado | Día caluroso |
|---|---|---|---|
| Calefacción | **0,3985** | 0,1015 | 0,0000 |
| Ventilación | 0,0023 | 0,0080 | **0,0291** |
| Agotamiento de riego | 0,0064 | 0,0025 | 0,0049 |
| Luz artificial | 0,0620 | 0,0000 | 0,0000 |

El orden **se invierte**: en un día frío la calefacción lo decide casi todo y la ventilación es lo que
menos pesa; en uno caluroso la calefacción no mueve nada en absoluto y manda la ventilación. Con el
clima sintético del sitio en abril, que mezcla días de los tres tipos, las dos pesan parecido (0,131 y
0,138) y el agotamiento de riego quince veces menos (0,009). Una rejilla se decide una vez; lo que
importa cambia cada semana, y ese es el argumento de fondo contra fijarla.
Además interactúan: con la calefacción alta, el mejor punto de ventilación se desplaza, así que el
mejor valor de cada una por separado no da la mejor combinación.

**Dos búsquedas que no compiten.** La rejilla de doce puntos da estrategias con nombre —«calefacción
2 °C más baja, ventilando 2 °C antes, sin luz artificial»—, que es lo que una persona puede comparar
de un vistazo. La búsqueda guiada da un punto cualquiera del espacio continuo, que casi nunca cae en
un nodo, y por eso llega más lejos. Los números están en el apartado D-40 de TECHNICAL_DECISIONS.md y
se reproducen con `biosphere.experiments.setpoint_search`.

**Lo que esta pieza no hace.** No decide nada: propone consignas, y aplicarlas sigue pasando por el
control con autorización y por el supervisor de seguridad. Y optimiza sobre el modelo, así que
hereda sus límites: lo que el modelo no sabe —una plaga, una puerta abierta— no entra en la cuenta.

## 28. La cámara como sensor: cobertura y área foliar

De una foto cenital se puede sacar la **fracción de suelo cubierta por hoja**, contando píxeles, y de
ahí un índice de área foliar invirtiendo la ley de extinción de la luz en el dosel. Los dos pasos
tienen una forma característica de fallar, y las dos se midieron antes de enseñar ningún número.

**El índice de exceso de verde** se calcula sobre cromaticidad —2g − r − b con r+g+b = 1 en cada
píxel—, y eso lo hace insensible a la intensidad: una sombra multiplica los tres canales por lo
mismo y se cancela. Medido, una banda de sombra al 45 % deja la cobertura igual. Lo que no sobrevive
es la saturación: con un canal al tope deja de haber proporción que cancelar.

**Tres formas de fallar, todas con un número creíble.** Sobre la misma imagen de cobertura real
0,507:

| Fallo | Cobertura medida | Desvío | ¿Se detecta en la imagen? |
|---|---|---|---|
| Algas en el sustrato (5 % de la imagen) | 0,552 | +9 % | **No** |
| Desenfoque (sigma 6) | 0,648 | +28 % | Sí, por la nitidez |
| Sol directo saturando (×4) | 0,578 | +14 % | Sí, por los píxeles al tope |

El alga es el peor caso justamente porque no deja huella: es verde y no es cultivo, y distinguirla
exige saber qué hay en el sustrato, no mirar mejor la foto. Está declarado y tiene su test.

**De cobertura a área foliar.** La luz decae exponencialmente con el área foliar que atraviesa,
I = I₀·e^(−k·L) [MONSI-1953]; desde arriba, la fracción de suelo visible es esa transmisión, así que
L = −ln(1 − cobertura) / k, con k ≈ 0,7 para hoja ancha. Invertir una exponencial amplifica el error
por 1/(k·(1 − cobertura)):

| Cobertura | Índice | Lo que mueve un error de 0,01 |
|---|---|---|
| 0,30 | 0,51 | 0,020 |
| 0,60 | 1,31 | 0,036 |
| 0,80 | 2,30 | 0,071 |
| 0,90 | 3,29 | 0,143 |
| 0,95 | — | 0,286 |
| 0,98 | — | 0,714 |

Por encima del 94 % no se publica número, y esa es la mala noticia de la técnica: **la cámara
cenital se queda ciega justo cuando el cultivo está en su mejor momento**.

**La incertidumbre sale del umbral.** El número que separa hoja de suelo lo elige una persona, y
moverlo mueve el resultado: de 0,591 a 0,506 entre los extremos razonables. Un parámetro arbitrario
no produce un error, produce incertidumbre, así que la cobertura se vuelve a medir con el umbral
desplazado y la diferencia se publica junto al valor.

**Nada de esto se ha probado con una sola fotografía real.** Las cifras salen de imágenes sintéticas
con la cobertura conocida por construcción. Medir si el algoritmo la recupera es una comprobación
legítima **del algoritmo**: la pregunta es si cuenta bien lo que hay en la imagen, no si la imagen se
parece a un invernadero, que no se parece. La calibración de verdad es destructiva: cortar, medir el
área foliar con un planímetro y comparar.

## 29. Ventilar para secar: por qué la humedad relativa no decide

Al abrir una ventana se intercambia aire, y con él vapor de agua. El vapor va de donde hay más
concentración a donde hay menos, y esa concentración es la **densidad de vapor** en g/m³, no la
humedad relativa, que solo dice qué fracción del máximo que admite ese aire está ocupada. El máximo
depende de la temperatura y crece deprisa: la presión de saturación casi se duplica entre 20 y 30 °C
[FAO-56, ecuación 11].

Por eso un aire de fuera a 30 °C y 80 % de humedad relativa tiene **más** vapor (24,2 g/m³) que uno
de dentro a 25 °C y 88 % (20,2 g/m³), aunque su número de humedad relativa sea menor. Abrir en ese
momento con intención de secar moja más.

La comparación se hace con `vapour_density(t, rh)`, que es la presión de saturación por la humedad
relativa dividida por la constante del vapor y la temperatura absoluta. La decisión lleva un margen
de 0,5 g/m³ a favor de abrir, del orden del error de una sonda de humedad: por debajo de eso no se
sabe de qué lado está la diferencia, y dejar la humedad alta tiene un coste —el índice fúngico sube—
que meter unas décimas de gramo no tiene.

## 30. Hasta dónde se puede extrapolar una semana de crecimiento

La proyección simula siete días con el modelo mecanicista y, para dar una cosecha, extrapolaba
linealmente ese crecimiento medio hasta la fecha prevista. El crecimiento de un cultivo no es
lineal: es sigmoide, lento al principio, rápido en la fase de expansión foliar y otra vez lento al
llenar fruto. Extrapolar una recta desde una semana cualquiera hereda el error de esa curva.

Medido contra simular el plazo entero con el mismo modelo, que es la comparación limpia porque
aísla el efecto de extrapolar:

| Plazo | Planta joven (biomasa 5 g/m²) | Planta hecha (350 g/m²) |
|---|---|---|
| 14 días | −20,2 % | +2,7 % |
| 30 días | −38,0 % | +10,9 % |
| 60 días | **−63,7 %** | +17,9 % |

**El signo cambia con la fase.** En una planta joven la semana observada no contiene la aceleración
que viene, y la recta se queda corta; en una planta hecha no contiene la saturación, y se pasa. No
es un error que se pueda corregir con un factor: depende de dónde esté el cultivo en su curva.

Por eso la cifra solo se publica hasta 14 días, donde el error se parece al de otras magnitudes que
sí se enseñan. Más allá no se publica número, se publica el motivo con su cifra. En el invernadero
de prueba, con la cosecha a 119 días, lo que se veía antes era una extrapolación a ese plazo.
