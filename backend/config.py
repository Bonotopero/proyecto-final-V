"""
AegisCloud Sentinel - Configuration, Credential Resolver & Manifest Loader
Automatically loads .env and resolves AWS Academy Lab developer credentials via
CloudFormation stack outputs if invoked with read-only voclabs STS credentials.
"""
import json
import os
from pathlib import Path
import boto3

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = PROJECT_ROOT / "infra" / "aws_manifest.json"
WAL_DB_PATH = PROJECT_ROOT / "backend" / "local_wal_buffer.db"
ENV_PATH = PROJECT_ROOT / ".env"

if ENV_PATH.exists():
    with open(ENV_PATH, "r", encoding="utf-8") as _ef:
        for _line in _ef:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _v = _line.split("=", 1)
                os.environ[_k.strip()] = _v.strip()

DEFAULT_REGION = os.environ.get("AWS_REGION", "us-east-1")
DEVICES_TABLE = "AegisCloud_Devices_Sensors"
TELEMETRY_TABLE = "AegisCloud_Telemetry_Events"
INCIDENTS_TABLE = "AegisCloud_Incidents_Resilience"
SNS_TOPIC_NAME = "AegisCloud-CriticalAlerts-Topic"
LAMBDA_FUNCTION_NAME = "AegisCloud-TelemetryProcessor"
EVENTBRIDGE_RULE_NAME = "AegisCloud-Watchdog-Heartbeat"
SSM_CONFIG_PARAM = "/aegiscloud/sentinel/config"
SSM_RESILIENCE_PARAM = "/aegiscloud/sentinel/resilience_state"
CLOUDWATCH_NAMESPACE = "AegisCloud/Operations"
CLOUDWATCH_ALARM_NAME = "AegisCloud-CriticalAnomaly-Alarm"


def get_aws_session(region: str = DEFAULT_REGION) -> boto3.Session:
    """
    Returns an authenticated boto3.Session.
    If current credentials are temporary ASIA/voclabs credentials, automatically
    queries CloudFormation stack outputs to use the lab's active IAM developer key.
    """
    ak = os.environ.get("AWS_ACCESS_KEY_ID", "")
    sk = os.environ.get("AWS_SECRET_ACCESS_KEY", "")
    st = os.environ.get("AWS_SESSION_TOKEN", "")

    if ak.startswith("AKIA") and sk:
        return boto3.Session(
            aws_access_key_id=ak,
            aws_secret_access_key=sk,
            region_name=region,
        )

    base_sess = (
        boto3.Session(
            aws_access_key_id=ak,
            aws_secret_access_key=sk,
            aws_session_token=st or None,
            region_name=region,
        )
        if ak
        else boto3.Session(region_name=region)
    )

    try:
        cf = base_sess.client("cloudformation")
        for stack in cf.describe_stacks().get("Stacks", []):
            outputs = {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])}
            if "AccessKey" in outputs and "SecretKey" in outputs:
                os.environ["AWS_ACCESS_KEY_ID"] = outputs["AccessKey"]
                os.environ["AWS_SECRET_ACCESS_KEY"] = outputs["SecretKey"]
                os.environ.pop("AWS_SESSION_TOKEN", None)
                return boto3.Session(
                    aws_access_key_id=outputs["AccessKey"],
                    aws_secret_access_key=outputs["SecretKey"],
                    region_name=outputs.get("Region", region),
                )
    except Exception:
        pass

    return base_sess


def load_manifest():
    if MANIFEST_PATH.exists():
        try:
            with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}
