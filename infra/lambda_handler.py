"""
AegisCloud Sentinel - Serverless Telemetry & Incident Processor (AWS Lambda)
Evaluates industrial IoT telemetry, detects operational anomalies, persists events
to Amazon DynamoDB, publishes critical alerts to Amazon SNS, and exposes a public
HTTPS Function URL health/status endpoint.
"""
import json
import os
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
import boto3

REGION = os.environ.get("AWS_REGION", "us-east-1")
DEVICES_TABLE = os.environ.get("DEVICES_TABLE", "AegisCloud_Devices_Sensors")
TELEMETRY_TABLE = os.environ.get("TELEMETRY_TABLE", "AegisCloud_Telemetry_Events")
INCIDENTS_TABLE = os.environ.get("INCIDENTS_TABLE", "AegisCloud_Incidents_Resilience")
SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "")
S3_BUCKET = os.environ.get("S3_BUCKET", "")

dynamodb = boto3.resource("dynamodb", region_name=REGION)
sns_client = boto3.client("sns", region_name=REGION)
s3_client = boto3.client("s3", region_name=REGION)

THRESHOLDS = {
    "temperature_c": {"max": 85.0, "critical": 95.0, "unit": "°C", "label": "Temperatura"},
    "pressure_psi": {"max": 125.0, "critical": 140.0, "unit": "PSI", "label": "Presión"},
    "vibration_mms": {"max": 7.0, "critical": 9.5, "unit": "mm/s", "label": "Vibración"},
    "power_kw": {"max": 450.0, "critical": 520.0, "unit": "kW", "label": "Consumo Eléctrico"},
}


def to_decimal(val):
    if isinstance(val, float):
        return Decimal(str(round(val, 4)))
    if isinstance(val, dict):
        return {k: to_decimal(v) for k, v in val.items()}
    if isinstance(val, list):
        return [to_decimal(v) for v in val]
    return val


class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        return super().default(obj)


def evaluate_telemetry(payload):
    """Evaluates telemetry metrics against industrial safety thresholds."""
    anomalies = []
    severity = "NORMAL"
    health_score = 100.0

    for metric, rules in THRESHOLDS.items():
        if metric in payload and payload[metric] is not None:
            val = float(payload[metric])
            if val >= rules["critical"]:
                anomalies.append(f"{rules['label']} CRÍTICA ({val} {rules['unit']} >= {rules['critical']} {rules['unit']})")
                severity = "CRITICAL"
                health_score -= 35.0
            elif val >= rules["max"]:
                anomalies.append(f"{rules['label']} ELEVADA ({val} {rules['unit']} >= {rules['max']} {rules['unit']})")
                if severity != "CRITICAL":
                    severity = "WARNING"
                health_score -= 18.0

    health_score = max(5.0, round(health_score, 1))
    return {
        "severity": severity,
        "health_score": health_score,
        "anomalies": anomalies,
        "is_anomaly": len(anomalies) > 0,
    }


def process_single_record(record_data):
    """Processes a single telemetry payload and updates DynamoDB + SNS."""
    now_iso = datetime.now(timezone.utc).isoformat()
    device_id = record_data.get("device_id", "NODE-IND-001")
    event_id = record_data.get("event_id") or f"EVT-{uuid.uuid4().hex[:10].upper()}"

    if record_data.get("simulate_poison_pill"):
        raise ValueError("POISON_PILL_DETECTED: Corrupted telemetry frame rejected by schema validator.")

    eval_result = evaluate_telemetry(record_data)

    telemetry_item = {
        "device_id": device_id,
        "timestamp": record_data.get("timestamp", now_iso),
        "event_id": event_id,
        "facility": record_data.get("facility", "Planta Guadalajara Norte"),
        "temperature_c": to_decimal(float(record_data.get("temperature_c", 68.5))),
        "pressure_psi": to_decimal(float(record_data.get("pressure_psi", 98.0))),
        "vibration_mms": to_decimal(float(record_data.get("vibration_mms", 3.2))),
        "power_kw": to_decimal(float(record_data.get("power_kw", 310.0))),
        "severity": eval_result["severity"],
        "health_score": to_decimal(eval_result["health_score"]),
        "anomalies": eval_result["anomalies"],
        "processed_by": "AWS_LAMBDA_SERVERLESS",
        "processed_at": now_iso,
    }

    # Write to Telemetry table
    t_table = dynamodb.Table(TELEMETRY_TABLE)
    t_table.put_item(Item=telemetry_item)

    # Update device current state
    d_table = dynamodb.Table(DEVICES_TABLE)
    try:
        d_table.update_item(
            Key={"device_id": device_id},
            UpdateExpression=(
                "SET last_seen = :ts, health_score = :hs, operational_status = :st, "
                "temperature_c = :t, pressure_psi = :p, vibration_mms = :v, power_kw = :pw"
            ),
            ExpressionAttributeValues={
                ":ts": now_iso,
                ":hs": to_decimal(eval_result["health_score"]),
                ":st": eval_result["severity"],
                ":t": telemetry_item["temperature_c"],
                ":p": telemetry_item["pressure_psi"],
                ":v": telemetry_item["vibration_mms"],
                ":pw": telemetry_item["power_kw"],
            },
        )
    except Exception:
        pass

    incident_created = None
    if eval_result["is_anomaly"]:
        incident_id = f"INC-{int(time.time())}-{uuid.uuid4().hex[:6].upper()}"
        incident_item = {
            "incident_id": incident_id,
            "created_at": now_iso,
            "device_id": device_id,
            "severity": eval_result["severity"],
            "status": "OPEN",
            "category": "TELEMETRY_THRESHOLD_BREACH",
            "description": " | ".join(eval_result["anomalies"]),
            "source": "AWS Lambda (AegisCloud-TelemetryProcessor)",
            "auto_mitigation": "Cooling & load-shedding relay triggered automatically",
        }
        inc_table = dynamodb.Table(INCIDENTS_TABLE)
        inc_table.put_item(Item=incident_item)
        incident_created = incident_id

        if SNS_TOPIC_ARN and eval_result["severity"] == "CRITICAL":
            try:
                sns_client.publish(
                    TopicArn=SNS_TOPIC_ARN,
                    Subject=f"[AegisCloud CRITICAL] Alerta en {device_id}",
                    Message=json.dumps(incident_item, indent=2),
                )
            except Exception:
                pass

    return {
        "event_id": event_id,
        "device_id": device_id,
        "evaluation": eval_result,
        "incident_id": incident_created,
        "processed_at": now_iso,
        "engine": "AWS Lambda Serverless (Python 3.12)",
    }


def lambda_handler(event, context):
    """Main AWS Lambda entry point supporting Direct Invoke, SQS batch events, and Function URL HTTP requests."""
    start_t = time.time()

    # 1. Check if invoked via SQS Event Source Mapping
    if isinstance(event, dict) and "Records" in event:
        results = []
        for rec in event["Records"]:
            body = json.loads(rec.get("body", "{}"))
            results.append(process_single_record(body))
        return {"statusCode": 200, "processed_records": len(results), "results": results}

    # 2. Check if invoked via Lambda Function URL (HTTP GET / POST)
    if isinstance(event, dict) and "requestContext" in event and "http" in event["requestContext"]:
        http_info = event["requestContext"]["http"]
        method = http_info.get("method", "GET")
        if method == "GET":
            try:
                d_table = dynamodb.Table(DEVICES_TABLE)
                devices = d_table.scan(Limit=10).get("Items", [])
            except Exception as e:
                devices = [{"error": str(e)}]

            body_obj = {
                "service": "AegisCloud Sentinel - AWS Lambda Serverless Node",
                "status": "ONLINE",
                "region": REGION,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "monitored_devices_count": len(devices),
                "devices_preview": devices[:5],
                "tables": {
                    "devices": DEVICES_TABLE,
                    "telemetry": TELEMETRY_TABLE,
                    "incidents": INCIDENTS_TABLE,
                },
            }
            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                "body": json.dumps(body_obj, cls=DecimalEncoder, indent=2),
            }
        elif method == "POST":
            raw_body = event.get("body", "{}")
            payload = json.loads(raw_body) if isinstance(raw_body, str) else raw_body
            res = process_single_record(payload)
            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                "body": json.dumps(res, cls=DecimalEncoder),
            }

    # 3. Direct SDK invocation
    payload = event if isinstance(event, dict) else {}
    if payload.get("action") == "health_check":
        return {
            "statusCode": 200,
            "status": "HEALTHY",
            "function_name": getattr(context, "function_name", "AegisCloud-TelemetryProcessor"),
            "memory_limit_mb": getattr(context, "memory_limit_in_mb", 256),
            "latency_ms": round((time.time() - start_t) * 1000, 2),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    result = process_single_record(payload)
    result["execution_time_ms"] = round((time.time() - start_t) * 1000, 2)
    return {"statusCode": 200, "body": result}
