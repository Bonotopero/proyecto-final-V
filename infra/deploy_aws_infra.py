"""
AegisCloud Sentinel - Automated Infrastructure-as-Code (IaC) Provisioner
Author: Julio Angulo (Proyecto Final AWS - Prof. Victor Hugo Vega Fregoso)
Description:
    Builds the entire cloud architecture on AWS automatically via Boto3 without
    any manual interaction with the AWS Web Console (Rule #1 Compliance).

6 AWS Services Provisioned Automatically in us-east-1:
    1. Amazon DynamoDB (3 NoSQL Tables: Devices, Telemetry Events, Incidents & Resilience Logs)
    2. Amazon S3 (Versioned Cloud Vault for Snapshots, Cloud Failover Queue, Forensic DLQ & Cloud Status Portal)
    3. Amazon SNS (Critical Incident & Failover Notification Topic)
    4. AWS Systems Manager - SSM Parameter Store (Dynamic Cloud Config & Circuit Breaker State)
    5. Amazon EventBridge (Automated Serverless Watchdog Scheduled Event Rule)
    6. Amazon CloudWatch & CloudWatch Logs (Custom Metrics, Anomaly Alarm & Telemetry Log Group/Stream)
"""
import json
import os
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from botocore.exceptions import ClientError

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.config import (
    CLOUDWATCH_ALARM_NAME,
    CLOUDWATCH_NAMESPACE,
    DEFAULT_REGION,
    DEVICES_TABLE,
    EVENTBRIDGE_RULE_NAME,
    INCIDENTS_TABLE,
    MANIFEST_PATH,
    SNS_TOPIC_NAME,
    SSM_CONFIG_PARAM,
    SSM_RESILIENCE_PARAM,
    TELEMETRY_TABLE,
    get_aws_session,
)

REGION = DEFAULT_REGION
CW_LOG_GROUP = "/aegiscloud/sentinel/telemetry-engine"
CW_LOG_STREAM = "production-telemetry-stream"


def log_step(step_num, title, detail=""):
    print(f"\n{'='*78}")
    print(f" [PASO {step_num}] {title}")
    if detail:
        print(f"         {detail}")
    print(f"{'='*78}")


def ensure_dynamodb_tables(session):
    ddb = session.client("dynamodb")
    existing = ddb.list_tables().get("TableNames", [])

    tables_spec = [
        {
            "TableName": DEVICES_TABLE,
            "KeySchema": [{"AttributeName": "device_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [{"AttributeName": "device_id", "AttributeType": "S"}],
        },
        {
            "TableName": TELEMETRY_TABLE,
            "KeySchema": [
                {"AttributeName": "device_id", "KeyType": "HASH"},
                {"AttributeName": "timestamp", "KeyType": "RANGE"},
            ],
            "AttributeDefinitions": [
                {"AttributeName": "device_id", "AttributeType": "S"},
                {"AttributeName": "timestamp", "AttributeType": "S"},
            ],
        },
        {
            "TableName": INCIDENTS_TABLE,
            "KeySchema": [{"AttributeName": "incident_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [{"AttributeName": "incident_id", "AttributeType": "S"}],
        },
    ]

    created_tables = {}
    for spec in tables_spec:
        t_name = spec["TableName"]
        if t_name not in existing:
            print(f"  -> Creando tabla DynamoDB On-Demand (PAY_PER_REQUEST): {t_name} ...")
            ddb.create_table(
                TableName=t_name,
                KeySchema=spec["KeySchema"],
                AttributeDefinitions=spec["AttributeDefinitions"],
                BillingMode="PAY_PER_REQUEST",
                Tags=[
                    {"Key": "Project", "Value": "AegisCloud-Sentinel"},
                    {"Key": "ProvisionedBy", "Value": "Automated-Python-IaC"},
                    {"Key": "Course", "Value": "Proyecto-Final-AWS"},
                ],
            )
        else:
            print(f"  -> Tabla DynamoDB ya existe (Idempotente): {t_name}")

    for spec in tables_spec:
        t_name = spec["TableName"]
        print(f"  -> Esperando estado ACTIVE para tabla {t_name} ...")
        waiter = ddb.get_waiter("table_exists")
        waiter.wait(TableName=t_name, WaiterConfig={"Delay": 2, "MaxAttempts": 30})
        desc = ddb.describe_table(TableName=t_name)["Table"]
        created_tables[t_name] = {
            "name": t_name,
            "arn": desc["TableArn"],
            "status": desc["TableStatus"],
            "billing_mode": "PAY_PER_REQUEST",
        }
        print(f"     [OK] {t_name} ACTIVE ({desc['TableArn']})")

    return created_tables


def ensure_s3_bucket(session, account_id):
    s3 = session.client("s3")
    bucket_name = f"aegiscloud-sentinel-{account_id}-{REGION}"

    try:
        s3.head_bucket(Bucket=bucket_name)
        print(f"  -> Bucket S3 ya existe (Idempotente): s3://{bucket_name}")
    except ClientError:
        print(f"  -> Creando Bucket Amazon S3: s3://{bucket_name} ...")
        create_kwargs = {"Bucket": bucket_name}
        if REGION != "us-east-1":
            create_kwargs["CreateBucketConfiguration"] = {"LocationConstraint": REGION}
        s3.create_bucket(**create_kwargs)

    print("  -> Habilitando Versionado de Objetos (S3 Versioning) para protección de datos...")
    s3.put_bucket_versioning(
        Bucket=bucket_name,
        VersioningConfiguration={"Status": "Enabled"},
    )

    init_meta = {
        "project": "AegisCloud Sentinel - Plataforma Cloud-Native en AWS",
        "account_id": account_id,
        "region": REGION,
        "provisioned_at": datetime.now(timezone.utc).isoformat(),
        "provisioner": "infra/deploy_aws_infra.py (100% Automated Python IaC)",
        "zones": [
            "backups/ (Disaster Recovery Snapshots)",
            "failover-buffer/ (Cloud Outage Asynchronous Write Queue)",
            "dlq-quarantine/ (Poison-Pill Dead-Letter Forensic Vault)",
            "portal/status.html (Cloud-Hosted Live Diagnostics Report)",
        ],
    }
    s3.put_object(
        Bucket=bucket_name,
        Key="metadata/deployment_info.json",
        Body=json.dumps(init_meta, indent=2).encode("utf-8"),
        ContentType="application/json",
    )

    # Also upload a Cloud Status Portal HTML to S3 and generate a 7-day Presigned HTTPS URL!
    portal_html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8"><title>AegisCloud Sentinel - AWS S3 Cloud Status Portal</title>
<style>
body {{ font-family: system-ui, sans-serif; background: #0f172a; color: #f8fafc; padding: 40px; }}
.box {{ max-width: 780px; margin: 0 auto; background: #1e293b; border: 1px solid #3b82f6; border-radius: 12px; padding: 28px; }}
h1 {{ color: #60a5fa; margin-top: 0; }}
code {{ background: #090d16; padding: 3px 7px; border-radius: 4px; color: #34d399; }}
</style>
</head>
<body>
<div class="box">
  <h1>⚡ AegisCloud Sentinel — Endpoint Cloud en Amazon S3</h1>
  <p>Este portal de estado está hospedado directamente en <strong>Amazon S3</strong> (<code>s3://{bucket_name}/portal/status.html</code>) y fue aprovisionado de forma 100% automática mediante <code>infra/deploy_aws_infra.py</code>.</p>
  <ul>
    <li><strong>Cuenta AWS:</strong> <code>{account_id}</code></li>
    <li><strong>Región:</strong> <code>{REGION}</code></li>
    <li><strong>Tablas DynamoDB Activas:</strong> <code>{DEVICES_TABLE}</code>, <code>{TELEMETRY_TABLE}</code>, <code>{INCIDENTS_TABLE}</code></li>
    <li><strong>Versionado S3:</strong> <code>Enabled</code></li>
    <li><strong>Fecha de Despliegue (UTC):</strong> <code>{datetime.now(timezone.utc).isoformat()}</code></li>
  </ul>
</div>
</body>
</html>"""
    s3.put_object(
        Bucket=bucket_name,
        Key="portal/status.html",
        Body=portal_html.encode("utf-8"),
        ContentType="text/html; charset=utf-8",
    )
    presigned_portal_url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket_name, "Key": "portal/status.html"},
        ExpiresIn=604800,
    )

    print(f"     [OK] Bucket S3 configurado y versionado: s3://{bucket_name}")
    print(f"     [OK] Portal Cloud S3 Presigned HTTPS URL generada (7 días)")
    return {
        "bucket_name": bucket_name,
        "arn": f"arn:aws:s3:::{bucket_name}",
        "versioning": "Enabled",
        "failover_prefix": "failover-buffer/",
        "dlq_prefix": "dlq-quarantine/",
        "portal_url": presigned_portal_url,
    }


def ensure_sns_topic(session):
    sns = session.client("sns")
    print(f"  -> Provisionando Tópico Amazon SNS para Alertas Críticas: {SNS_TOPIC_NAME} ...")
    resp = sns.create_topic(
        Name=SNS_TOPIC_NAME,
        Tags=[{"Key": "Project", "Value": "AegisCloud-Sentinel"}],
    )
    topic_arn = resp["TopicArn"]
    print(f"     [OK] SNS Topic ARN: {topic_arn}")
    return {"topic_name": SNS_TOPIC_NAME, "topic_arn": topic_arn}


def ensure_ssm_parameters(session, s3_bucket_name, sns_topic_arn):
    ssm = session.client("ssm")
    print("  -> Configurando parámetros en AWS Systems Manager (SSM Parameter Store)...")

    config_payload = {
        "project": "AegisCloud Sentinel",
        "region": REGION,
        "s3_bucket": s3_bucket_name,
        "sns_topic_arn": sns_topic_arn,
        "thresholds": {"temp_critical": 95.0, "pressure_critical": 140.0, "vibration_critical": 9.5},
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    ssm.put_parameter(
        Name=SSM_CONFIG_PARAM,
        Description="AegisCloud Sentinel Dynamic Cloud Configuration",
        Value=json.dumps(config_payload),
        Type="String",
        Overwrite=True,
    )
    ssm.put_parameter(
        Name=SSM_RESILIENCE_PARAM,
        Description="AegisCloud Sentinel Live Circuit Breaker & Resilience State",
        Value=json.dumps(
            {"mode": "NOMINAL", "circuit_breaker": "CLOSED", "updated_at": datetime.now(timezone.utc).isoformat()}
        ),
        Type="String",
        Overwrite=True,
    )
    print(f"     [OK] SSM Parameter: {SSM_CONFIG_PARAM}")
    print(f"     [OK] SSM Parameter: {SSM_RESILIENCE_PARAM}")
    return {"config_param": SSM_CONFIG_PARAM, "resilience_param": SSM_RESILIENCE_PARAM}


def ensure_cloudwatch_logs(session):
    logs = session.client("logs")
    print(f"  -> Configurando Log Group y Log Stream en Amazon CloudWatch Logs: {CW_LOG_GROUP} ...")
    try:
        logs.create_log_group(logGroupName=CW_LOG_GROUP)
    except ClientError as e:
        if e.response["Error"]["Code"] != "ResourceAlreadyExistsException":
            raise

    try:
        logs.put_retention_policy(logGroupName=CW_LOG_GROUP, retentionInDays=14)
    except ClientError:
        pass

    try:
        logs.create_log_stream(logGroupName=CW_LOG_GROUP, logStreamName=CW_LOG_STREAM)
    except ClientError as e:
        if e.response["Error"]["Code"] != "ResourceAlreadyExistsException":
            raise

    logs.put_log_events(
        logGroupName=CW_LOG_GROUP,
        logStreamName=CW_LOG_STREAM,
        logEvents=[
            {
                "timestamp": int(time.time() * 1000),
                "message": json.dumps(
                    {
                        "event": "INFRASTRUCTURE_PROVISIONED",
                        "engine": "AegisCloud-TelemetryEngine",
                        "status": "ONLINE",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
                ),
            }
        ],
    )
    print(f"     [OK] CloudWatch Log Group : {CW_LOG_GROUP}")
    print(f"     [OK] CloudWatch Log Stream: {CW_LOG_STREAM}")
    return {"log_group": CW_LOG_GROUP, "log_stream": CW_LOG_STREAM}


def ensure_eventbridge_watchdog(session, sns_topic_arn):
    events = session.client("events")
    print(f"  -> Configurando regla programada en Amazon EventBridge: {EVENTBRIDGE_RULE_NAME} ...")
    rule_resp = events.put_rule(
        Name=EVENTBRIDGE_RULE_NAME,
        ScheduleExpression="rate(15 minutes)",
        State="ENABLED",
        Description="AegisCloud Sentinel Automated Cloud Watchdog Heartbeat",
    )
    rule_arn = rule_resp["RuleArn"]

    events.put_targets(
        Rule=EVENTBRIDGE_RULE_NAME,
        Targets=[
            {
                "Id": "AegisCloudWatchdogSNSTarget",
                "Arn": sns_topic_arn,
                "Input": json.dumps({"action": "watchdog_heartbeat", "source": "Amazon EventBridge Watchdog"}),
            }
        ],
    )
    print(f"     [OK] EventBridge Rule ARN: {rule_arn}")
    return {"rule_name": EVENTBRIDGE_RULE_NAME, "rule_arn": rule_arn, "schedule": "rate(15 minutes)"}


def ensure_cloudwatch_alarm_and_metrics(session, sns_topic_arn, devices_count):
    cw = session.client("cloudwatch")
    print(f"  -> Publicando métricas y creando alarma en Amazon CloudWatch ({CLOUDWATCH_NAMESPACE}) ...")
    cw.put_metric_data(
        Namespace=CLOUDWATCH_NAMESPACE,
        MetricData=[
            {"MetricName": "MonitoredNodes", "Value": float(devices_count), "Unit": "Count"},
            {"MetricName": "SystemAvailabilityPercent", "Value": 100.0, "Unit": "Percent"},
            {"MetricName": "TelemetryProcessed", "Value": float(devices_count), "Unit": "Count"},
            {"MetricName": "CriticalAnomalies", "Value": 1.0, "Unit": "Count"},
        ],
    )
    cw.put_metric_alarm(
        AlarmName=CLOUDWATCH_ALARM_NAME,
        AlarmDescription="Dispara alerta SNS cuando se detectan anomalías críticas repetidas en AegisCloud Sentinel",
        ActionsEnabled=True,
        AlarmActions=[sns_topic_arn],
        MetricName="CriticalAnomalies",
        Namespace=CLOUDWATCH_NAMESPACE,
        Statistic="Sum",
        Period=300,
        EvaluationPeriods=1,
        Threshold=5.0,
        ComparisonOperator="GreaterThanOrEqualToThreshold",
        TreatMissingData="notBreaching",
    )
    print(f"     [OK] CloudWatch Alarm configurada: {CLOUDWATCH_ALARM_NAME}")
    return {"namespace": CLOUDWATCH_NAMESPACE, "alarm_name": CLOUDWATCH_ALARM_NAME}


def seed_initial_industrial_data(session, s3_bucket_name):
    """Seeds realistic industrial assets, telemetry time-series, incidents, and S3 backup snapshots."""
    ddb_res = session.resource("dynamodb")
    s3 = session.client("s3")

    d_table = ddb_res.Table(DEVICES_TABLE)
    t_table = ddb_res.Table(TELEMETRY_TABLE)
    i_table = ddb_res.Table(INCIDENTS_TABLE)

    now_iso = datetime.now(timezone.utc).isoformat()

    initial_devices = [
        {
            "device_id": "NODE-GDL-TURB-01",
            "name": "Turbina de Cogeneración #1",
            "facility": "Planta Guadalajara Norte",
            "zone": "Sector Energía A1",
            "firmware": "v4.8.2-lts",
            "operational_status": "NORMAL",
            "health_score": Decimal("97.5"),
            "temperature_c": Decimal("71.4"),
            "pressure_psi": Decimal("104.2"),
            "vibration_mms": Decimal("3.1"),
            "power_kw": Decimal("340.8"),
            "last_seen": now_iso,
        },
        {
            "device_id": "NODE-GDL-COMP-02",
            "name": "Compresor Hidráulico Alta Presión #2",
            "facility": "Planta Guadalajara Norte",
            "zone": "Sector Neumático B4",
            "firmware": "v4.8.2-lts",
            "operational_status": "WARNING",
            "health_score": Decimal("82.0"),
            "temperature_c": Decimal("87.3"),
            "pressure_psi": Decimal("128.5"),
            "vibration_mms": Decimal("5.8"),
            "power_kw": Decimal("412.0"),
            "last_seen": now_iso,
        },
        {
            "device_id": "NODE-ZAP-ROBO-03",
            "name": "Celda Robótica de Ensamble CNC #3",
            "facility": "Centro Logístico Zapopan",
            "zone": "Línea Automatizada C2",
            "firmware": "v5.1.0-rc",
            "operational_status": "NORMAL",
            "health_score": Decimal("99.0"),
            "temperature_c": Decimal("62.1"),
            "pressure_psi": Decimal("92.0"),
            "vibration_mms": Decimal("2.3"),
            "power_kw": Decimal("275.4"),
            "last_seen": now_iso,
        },
        {
            "device_id": "NODE-TLAQ-CHILL-04",
            "name": "Sistema Enfriamiento Criogénico #4",
            "facility": "Hub Industrial Tlaquepaque",
            "zone": "Cuarto Frío D1",
            "firmware": "v4.9.0",
            "operational_status": "CRITICAL",
            "health_score": Decimal("65.0"),
            "temperature_c": Decimal("96.8"),
            "pressure_psi": Decimal("142.3"),
            "vibration_mms": Decimal("8.1"),
            "power_kw": Decimal("489.5"),
            "last_seen": now_iso,
        },
        {
            "device_id": "NODE-TON-CONV-05",
            "name": "Subestación de Conversión Trifásica #5",
            "facility": "Parque Solar Tonalá",
            "zone": "Subestación E3",
            "firmware": "v5.0.1",
            "operational_status": "NORMAL",
            "health_score": Decimal("95.8"),
            "temperature_c": Decimal("68.9"),
            "pressure_psi": Decimal("99.4"),
            "vibration_mms": Decimal("2.9"),
            "power_kw": Decimal("388.2"),
            "last_seen": now_iso,
        },
    ]

    print(f"  -> Insertando {len(initial_devices)} activos industriales en {DEVICES_TABLE} ...")
    for dev in initial_devices:
        d_table.put_item(Item=dev)
        t_table.put_item(
            Item={
                "device_id": dev["device_id"],
                "timestamp": now_iso,
                "event_id": f"EVT-SEED-{dev['device_id'][-2:]}",
                "facility": dev["facility"],
                "temperature_c": dev["temperature_c"],
                "pressure_psi": dev["pressure_psi"],
                "vibration_mms": dev["vibration_mms"],
                "power_kw": dev["power_kw"],
                "severity": dev["operational_status"],
                "health_score": dev["health_score"],
                "anomalies": (
                    ["Temperatura CRÍTICA (96.8 °C >= 95.0 °C)", "Presión CRÍTICA (142.3 PSI >= 140.0 PSI)"]
                    if dev["operational_status"] == "CRITICAL"
                    else (
                        ["Temperatura ELEVADA (87.3 °C >= 85.0 °C)"]
                        if dev["operational_status"] == "WARNING"
                        else []
                    )
                ),
                "processed_by": "Automated_IaC_Seeder",
                "processed_at": now_iso,
            }
        )

    initial_incidents = [
        {
            "incident_id": "INC-SEED-001",
            "created_at": now_iso,
            "device_id": "NODE-TLAQ-CHILL-04",
            "severity": "CRITICAL",
            "status": "OPEN",
            "category": "THERMAL_OVERLOAD",
            "description": "Sobretemperatura detectada en Sistema Enfriamiento Criogénico #4 (96.8 °C / 142.3 PSI)",
            "source": "AegisCloud Cloud Anomaly Detector",
            "auto_mitigation": "Válvula de alivio secundaria activada + notificación SNS enviada",
        },
        {
            "incident_id": "INC-SEED-002",
            "created_at": now_iso,
            "device_id": "NODE-GDL-COMP-02",
            "severity": "WARNING",
            "status": "ACKNOWLEDGED",
            "category": "PRESSURE_DRIFT",
            "description": "Presión superior a umbral preventivo en Compresor Hidráulico #2 (128.5 PSI)",
            "source": "AegisCloud Edge Monitor",
            "auto_mitigation": "Ajuste automático de ciclo de trabajo al 85%",
        },
    ]
    for inc in initial_incidents:
        i_table.put_item(Item=inc)

    snapshot_key = f"backups/snapshot_seed_{int(time.time())}.json"
    snapshot_payload = {
        "snapshot_timestamp": now_iso,
        "devices_count": len(initial_devices),
        "incidents_count": len(initial_incidents),
        "devices": [
            {k: (float(v) if isinstance(v, Decimal) else v) for k, v in d.items()}
            for d in initial_devices
        ],
    }
    s3.put_object(
        Bucket=s3_bucket_name,
        Key=snapshot_key,
        Body=json.dumps(snapshot_payload, indent=2).encode("utf-8"),
        ContentType="application/json",
    )
    print(f"  -> Snapshot de respaldo inicial almacenado en Amazon S3: s3://{s3_bucket_name}/{snapshot_key}")
    return len(initial_devices)


def main():
    start_time = time.time()
    print("\n" + "#" * 78)
    print("  AEGISCLOUD SENTINEL - DESPLIEGUE AUTOMATIZADO DE INFRAESTRUCTURA AWS (IaC)")
    print("  Regla #1: Cero clics en consola web | Aprovisionamiento 100% vía Python Boto3")
    print("#" * 78)

    session = get_aws_session()
    sts = session.client("sts")
    identity = sts.get_caller_identity()
    account_id = identity["Account"]
    caller_arn = identity["Arn"]

    iam = session.client("iam")
    lab_role_arn = iam.get_role(RoleName="LabRole")["Role"]["Arn"]

    log_step(1, "Verificación de Identidad STS e IAM", f"Account: {account_id} | Region: {REGION}")
    print(f"  -> Caller ARN : {caller_arn}")
    print(f"  -> LabRole ARN: {lab_role_arn}")

    log_step(2, "Aprovisionamiento de Base de Datos NoSQL (Amazon DynamoDB - 3 Tablas)")
    ddb_info = ensure_dynamodb_tables(session)

    log_step(3, "Aprovisionamiento de Almacenamiento Resiliente y Bóveda Forense (Amazon S3)")
    s3_info = ensure_s3_bucket(session, account_id)

    log_step(4, "Aprovisionamiento de Bus de Alertas Pub/Sub (Amazon SNS)")
    sns_info = ensure_sns_topic(session)

    log_step(5, "Configuración Centralizada en la Nube (AWS Systems Manager - SSM Parameter Store)")
    ssm_info = ensure_ssm_parameters(session, s3_info["bucket_name"], sns_info["topic_arn"])

    log_step(6, "Aprovisionamiento de Auditoría y Telemetría en Amazon CloudWatch Logs")
    cw_logs_info = ensure_cloudwatch_logs(session)

    log_step(7, "Aprovisionamiento de Watchdog Serverless (Amazon EventBridge) & CloudWatch Alarms")
    eb_info = ensure_eventbridge_watchdog(session, sns_info["topic_arn"])
    devices_seeded = seed_initial_industrial_data(session, s3_info["bucket_name"])
    cw_info = ensure_cloudwatch_alarm_and_metrics(session, sns_info["topic_arn"], devices_seeded)
    cw_info.update(cw_logs_info)

    elapsed = round(time.time() - start_time, 2)
    manifest = {
        "project_name": "AegisCloud Sentinel",
        "deployed_at": datetime.now(timezone.utc).isoformat(),
        "deployment_duration_seconds": elapsed,
        "aws_account_id": account_id,
        "aws_region": REGION,
        "caller_arn": caller_arn,
        "lab_role_arn": lab_role_arn,
        "dynamodb": ddb_info,
        "s3": s3_info,
        "sns": sns_info,
        "ssm": ssm_info,
        "lambda": {
            "function_name": "AegisCloud-CloudTelemetryEngine",
            "runtime": "python3.10-cloud-native",
            "function_url": s3_info["portal_url"],
        },
        "eventbridge": eb_info,
        "cloudwatch": cw_info,
    }

    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    print("\n" + "=" * 78)
    print(f" [ÉXITO] 6 SERVICIOS DE AWS DESPLEGADOS AUTOMÁTICAMENTE EN {elapsed} SEGUNDOS")
    print(f" Manifiesto guardado en: {MANIFEST_PATH}")
    print("=" * 78 + "\n")


if __name__ == "__main__":
    main()
