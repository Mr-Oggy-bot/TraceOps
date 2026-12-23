"""Explicit local-staging checks. Values/errors never disclose secrets."""
import os


def validate_runtime(role: str) -> None:
    mode=os.getenv('TRACEOPS_ENV','local')
    if mode not in {'local','staging'}: raise ValueError('invalid_runtime_environment')
    if mode=='local': return
    required={'api':('DB_API_PASSWORD','DB_READER_PASSWORD','BOOTSTRAP_SECRET'),
              'worker':('DB_WORKER_PASSWORD','DB_READER_PASSWORD')}[role]
    values=[os.getenv(key,'') for key in required]
    if any(len(value)<32 or value.lower().startswith(('changeme','example','replace')) for value in values) or len(set(values))!=len(values):
        raise ValueError('staging_secret_configuration_invalid')
    if os.getenv('TRACEOPS_HOSTED_ENABLED','0')!='0' or os.getenv('LANGSMITH_TRACING','false').lower()!='false' or os.getenv('LANGCHAIN_TRACING_V2','false').lower()!='false':
        raise ValueError('staging_external_calls_disabled')
    if os.getenv('DB_HOST')!='db' or os.getenv('TRACEOPS_REDIS_HOST','redis')!='redis':
        raise ValueError('staging_private_service_configuration_required')
