"""
AegisCloud Sentinel - Automated Infrastructure Teardown Script
Safely removes all provisioned AWS resources (EventBridge, CloudWatch Alarm, SSM Params,
Lambda, SNS, DynamoDB, S3 objects/bucket) when the evaluation ends.
"""
import json
import sys
from pathlib import Path
from botocore.exceptions import ClientError

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.config import (
    CLOUDWATCH_ALARM_NAME,
    DEFAULT_REGION,
    EVENTBRIDGE_RULE_NAME,
    MANIFEST_PATH,
    SSM_CONFIG_PARAM,
    SSM_RESILIENCE_PARAM,
    get_aws_session,
)


def teardown():
    print("\n" + "=" * 72)
    print(" AEGISCLOUD SENTINEL - DESTRUCCIÓN AUTOMÁTICA DE INFRAESTRUCTURA AWS")
    print("=" * 72)

    if not MANIFEST_PATH.exists():
        print("No se encontró aws_manifest.json. Nada que eliminar.")
        return

    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    session = get_aws_session(manifest.get("aws_region", DEFAULT_REGION))

    # 1. EventBridge Rule
    events = session.client("events")
    try:
        events.remove_targets(Rule=EVENTBRIDGE_RULE_NAME, Ids=["AegisCloudWatchdogLambdaTarget"])
        events.delete_rule(Name=EVENTBRIDGE_RULE_NAME)
        print(f" [OK] Regla Amazon EventBridge eliminada: {EVENTBRIDGE_RULE_NAME}")
    except ClientError as e:
        print(f" [Aviso] EventBridge: {e}")

    # 2. CloudWatch Alarm
    cw = session.client("cloudwatch")
    try:
        cw.delete_alarms(AlarmNames=[CLOUDWATCH_ALARM_NAME])
        print(f" [OK] Alarma Amazon CloudWatch eliminada: {CLOUDWATCH_ALARM_NAME}")
    except ClientError as e:
        print(f" [Aviso] CloudWatch: {e}")

    # 3. SSM Parameters
    ssm = session.client("ssm")
    for p_name in [SSM_CONFIG_PARAM, SSM_RESILIENCE_PARAM]:
        try:
            ssm.delete_parameter(Name=p_name)
            print(f" [OK] Parámetro AWS SSM eliminado: {p_name}")
        except ClientError:
            pass

    # 4. Delete Lambda
    lam = session.client("lambda")
    fn_name = manifest.get("lambda", {}).get("function_name")
    if fn_name:
        try:
            try:
                lam.delete_function_url_config(FunctionName=fn_name)
            except ClientError:
                pass
            lam.delete_function(FunctionName=fn_name)
            print(f" [OK] Función AWS Lambda eliminada: {fn_name}")
        except ClientError as e:
            print(f" [Aviso] Lambda: {e}")

    # 5. Delete SNS Topic
    sns = session.client("sns")
    topic_arn = manifest.get("sns", {}).get("topic_arn")
    if topic_arn:
        try:
            sns.delete_topic(TopicArn=topic_arn)
            print(f" [OK] Tópico SNS eliminado: {topic_arn}")
        except ClientError as e:
            print(f" [Aviso] SNS: {e}")

    # 6. Delete DynamoDB Tables
    ddb = session.client("dynamodb")
    for t_name in manifest.get("dynamodb", {}).keys():
        try:
            ddb.delete_table(TableName=t_name)
            print(f" [OK] Tabla DynamoDB eliminada: {t_name}")
        except ClientError as e:
            print(f" [Aviso] DynamoDB {t_name}: {e}")

    # 7. Empty and Delete S3 Bucket
    s3_res = session.resource("s3")
    bucket_name = manifest.get("s3", {}).get("bucket_name")
    if bucket_name:
        try:
            bucket = s3_res.Bucket(bucket_name)
            bucket.object_versions.delete()
            bucket.objects.all().delete()
            bucket.delete()
            print(f" [OK] Bucket S3 vaciado y eliminado: s3://{bucket_name}")
        except ClientError as e:
            print(f" [Aviso] S3: {e}")

    print("\n[COMPLETADO] Todos los recursos de AegisCloud Sentinel fueron eliminados.\n")


if __name__ == "__main__":
    teardown()
