# 🎤 Guion Cronometrado para la Presentación y Defensa en Clase (8 a 10 Minutos)

**Proyecto:** AegisCloud Sentinel — Plataforma Cloud-Native de Telemetría Industrial IoT y Resiliencia en AWS  
**Alumno:** Julio Angulo (`julio.angulo0549@alumnos.udg.mx`)  
**Profesor:** Victor Hugo Vega Fregoso  

---

## ⏱️ PARTE 1: DEMOSTRACIÓN EN VIVO (5 Minutos)

### 🔹 Minuto 0:00 – 1:15 | Demostración de la Regla #1 (Cero Clics en Consola Web)
1. **Qué mostrar en pantalla:** La terminal abierta en la carpeta del proyecto.
2. **Qué ejecutar:**
   ```bash
   python infra/deploy_aws_infra.py
   ```
3. **Qué decir al profesor:**
   > *"Para cumplir con la Regla #1 de cero clics manuales en la consola web, desarrollé el aprovisionador automatizado e idempotente `infra/deploy_aws_infra.py` junto con `deploy.sh`. En menos de 8 segundos autentica contra AWS `us-east-1`, crea las 3 tablas NoSQL en Amazon DynamoDB en modo On-Demand, crea el bucket de Amazon S3 habilitando el versionado automático, configura el tópico Pub/Sub en Amazon SNS, registra los parámetros dinámicos en AWS Systems Manager (SSM Parameter Store), crea el grupo y stream de logs en Amazon CloudWatch, programa la regla Watchdog en Amazon EventBridge y genera la alarma de anomalías críticas."*

---

### 🔹 Minuto 1:15 – 2:30 | Aplicación Web Funcionando en Vivo (Flujo Nominal)
1. **Qué mostrar en pantalla:** El navegador en `http://127.0.0.1:8050` (Pestaña **📊 Monitoreo & Telemetría en Vivo**).
2. **Qué hacer:**
   - Señalar la barra superior con los **6 servicios de AWS en estado ONLINE / CLOSED (OK)** y la gráfica con los 5 nodos industriales de Guadalajara, Zapopan, Tlaquepaque y Tonalá.
   - Hacer clic en el botón rojo **"🔥 Simular Sobrecarga Crítica (SNS + Incidente)"**.
3. **Qué decir al profesor:**
   > *"Aquí vemos la aplicación web conectada en tiempo real a nuestra cuenta de AWS `471112618125`. Cuando envío una lectura de sobrecarga térmica (99.6 °C y 146.5 PSI), el sistema evalúa las reglas industriales, reduce el Health Score del activo, persiste la serie de tiempo en `AegisCloud_Telemetry_Events`, registra automáticamente un incidente crítico en `AegisCloud_Incidents_Resilience`, publica una alerta inmediata en nuestro tópico de Amazon SNS y transmite el evento estructurado a Amazon CloudWatch Logs."*

---

### 🔹 Minuto 2:30 – 4:15 | Regla #2: Pruebas de Resiliencia (*"Demuéstrame que no se rompe"*)
1. **Qué mostrar en pantalla:** Cambiar a la pestaña **🛡️ Laboratorio de Resiliencia ("Demuéstrame que no se rompe")**.
2. **Qué hacer paso a paso:**
   - **Paso A:** Hacer clic en **"💥 Simular Caída de DynamoDB (Abrir Circuit Breaker)"**. Señalar cómo aparece el banner ámbar de contingencia arriba y la tarjeta de DynamoDB cambia a `OPEN (FAILOVER)`.
   - **Paso B:** Volver a la pestaña de Telemetría (o lanzar la **"🚀 Ráfaga de Estrés"** ahí mismo). Mostrar que la aplicación **NO se rompe ni arroja error 500**: el contador de **"Registros en Buffer Contingencia (WAL / SQS)"** sube inmediatamente.
   - **Paso C:** Hacer clic en **"☠️ Inyectar Poison Pill -> Cuarentena DLQ + S3"**. Mostrar que el contador de **"Mensajes Corruptos Aislados (DLQ)"** sube a +1 sin detener el sistema.
3. **Qué decir al profesor:**
   > *"Ahora vamos a demostrar que no se rompe. Primero simulamos una caída total de nuestra base de datos primaria Amazon DynamoDB. Nuestro patrón Circuit Breaker detecta la falla y abre el circuito (`OPEN`). Si enviamos nuevas transacciones mientras DynamoDB está caído, la aplicación sigue operando al 100%: las lecturas se sirven en menos de 2 milisegundos desde la caché local Read-Through y todas las escrituras se aseguran simultáneamente en nuestra cola de contingencia en Amazon S3 (`failover-buffer/`) y en un Write-Ahead Log local en SQLite. Además, si inyectamos una trama corrupta o Poison Pill (-999 °C), el validador la aísla en la bóveda Dead-Letter Quarantine en S3 sin bloquear el flujo principal."*

---

### 🔹 Minuto 4:15 – 5:00 | Auto-Recuperación (Self-Healing) y Bóveda S3
1. **Qué hacer:**
   - Hacer clic en el botón verde **"✨ Ejecutar Auto-Recuperación (Self-Healing -> DynamoDB)"**.
   - Señalar cómo el banner desaparece, el Circuit Breaker regresa a `CLOSED (OK)`, el buffer pendiente baja a `0`, y en la pestaña **☁️ Bóveda Amazon S3 & Incidentes** aparece el evento `SELF_HEALING_RECOVERY` con **0.0% pérdida de datos**, además de los snapshots y archivos forenses en el bucket S3.

---

## 🧠 PARTE 2: EXPLICACIÓN TÉCNICA (3 a 5 Minutos)

*(Puedes abrir `http://127.0.0.1:8050/presentacion` o el PDF `docs/Presentacion_Defensa_AegisCloud_AWS.pdf`)*

1. **Recorrido del Diagrama de Arquitectura (1.5 min):**
   - Explicar las 4 capas del diagrama:
     1. **Capa Cliente Web SPA** (Dashboard + Simulador IoT + Chaos Lab).
     2. **Capa de Resiliencia Local Edge** (Circuit Breaker + SQLite WAL + Read-Through Cache).
     3. **Backend Gateway Asíncrono** (Starlette/Uvicorn + Router Boto3 + Filtro Anti-Poison Pill).
     4. **Nube de AWS (`us-east-1`)**: 3 tablas DynamoDB On-Demand, Bucket S3 con Versionado, Tópico SNS, Parámetros SSM, Regla EventBridge y CloudWatch Logs/Alarms.
2. **Justificación de Decisiones (1 min):**
   - **¿Por qué DynamoDB On-Demand en lugar de RDS SQL?**: Por la naturaleza de ráfagas de telemetría IoT; ofrece latencia de un dígito de milisegundo, replicación automática en 3 zonas de disponibilidad y pago estricto por petición sin servidores ociosos.
   - **¿Por qué S3 con Versionado + WAL Local?**: Combina velocidad local sub-milisegundo con la durabilidad de 11 nueves (99.999999999%) de Amazon S3 para respaldos DR, cola de contingencia y cuarentena forense DLQ.
3. **Análisis de Costos a 1 Año Fuera de la Capa Gratuita (1 min):**
   - **Costo actual generado:** `$0.00 USD` (cubierto por AWS Academy Learner Lab / Free Tier).
   - **Proyección anual en producción (50 nodos IoT, 13.14 millones de eventos/mes, fuera de capa gratuita):**
     - DynamoDB On-Demand: `$19.40 USD/mes` (`$232.80 USD/año`)
     - CloudWatch Metrics, Alarms & Logs: `$11.50 USD/mes` (`$138.00 USD/año`)
     - Amazon S3 (150 GB + Requests): `$4.65 USD/mes` (`$55.80 USD/año`)
     - Amazon SNS + EventBridge + SSM + Data Out: `$9.30 USD/mes` (`$111.60 USD/año`)
     - **Total Anual:** **`$44.85 USD/mes` = `$538.20 USD/año`** (un **ahorro del 81.2%** frente a los `$2,864.00 USD/año` que costaría una arquitectura tradicional con instancias EC2 24/7 y RDS Multi-AZ).
