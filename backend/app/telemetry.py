"""OpenTelemetry spans and Prometheus metrics. Metric labels are detector, severity and action names only."""

import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from prometheus_client import Counter, Histogram

tracer = trace.get_tracer("p36-runtime-risk-monitor", "1.0.0")
ingest_outcomes = Counter("p36_ingest_outcomes", "Ingest outcomes", ["outcome"])
events_accepted = Counter("p36_events_accepted", "Events accepted into run histories")
alerts_raised = Counter("p36_alerts_raised", "Alerts raised by detector and severity", ["detector", "severity"])
run_actions = Counter("p36_run_actions", "Run action after evaluation", ["action"])
detector_incomplete = Counter("p36_detector_incomplete", "Detectors skipped by the evaluation deadline", ["detector"])
evaluation_seconds = Histogram(
    "p36_evaluation_seconds",
    "Time to evaluate all detectors over one run",
    buckets=(0.0005, 0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1),
)


def configure_tracing():
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    provider = TracerProvider(resource=Resource.create({"service.name": "p36-runtime-risk-monitor"}))
    trace.set_tracer_provider(provider)
    if not endpoint:
        return provider
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces")))
    return provider
