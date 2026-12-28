"""Unit tests for perf helpers without Delta writes."""

from __future__ import annotations

import json
from typing import cast
from unittest.mock import MagicMock

import pytest
from pyspark.errors.exceptions.base import PySparkAttributeError
from pyspark.sql import SparkSession

from ambient_pipeline.perf import (
    PipelinePerfRecorder,
    _spark_connect_master_fallback,
    _spark_master_for_environment,
)


def test_capture_plan_handles_jdf_failure(spark: SparkSession) -> None:
    recorder = PipelinePerfRecorder(spark)
    broken = MagicMock()
    broken._jdf.queryExecution.side_effect = RuntimeError("no plan")
    broken.explain = MagicMock()
    plan = recorder.capture_plan(broken, "label")
    assert "[label]" in plan
    broken.explain.assert_called()


def test_flush_default_path_calls_write_delta(
    monkeypatch: pytest.MonkeyPatch, spark: SparkSession
) -> None:
    recorder = PipelinePerfRecorder(spark, run_id="r1")
    recorder.record_stage("gold", wall_seconds=0.0)
    called: list[str] = []

    def fake_write(path: str) -> None:
        called.append(path)

    monkeypatch.setattr(recorder, "_write_delta", fake_write)
    recorder.flush()
    assert called


def test_collect_spark_metrics_reads_stage_accumulators(
    spark: SparkSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorder = PipelinePerfRecorder(spark)

    class Metric:
        def __init__(self, name: str, value: int) -> None:
            self.name = name
            self.value = value

    class Stage:
        def accumulatorUpdates(self) -> list[Metric]:
            return [
                Metric("shuffle read bytes", 10),
                Metric("shuffle write bytes", 20),
                Metric("memory spill bytes", 5),
            ]

    status = MagicMock()
    status.getStageInfos.return_value = [Stage()]
    monkeypatch.setattr(
        recorder.spark.sparkContext,
        "statusTracker",
        MagicMock(return_value=status),
    )
    metrics = recorder._collect_spark_metrics()  # noqa: SLF001
    assert metrics["shuffle_read_bytes"] == 10
    assert metrics["shuffle_write_bytes"] == 20
    assert metrics["spill_bytes"] == 5


def test_collect_spark_metrics_swallows_errors(spark: SparkSession) -> None:
    recorder = PipelinePerfRecorder(spark)
    broken = MagicMock()
    broken.sparkContext.statusTracker.side_effect = RuntimeError("no status")
    recorder.spark = broken
    metrics = recorder._collect_spark_metrics()  # noqa: SLF001
    assert metrics["shuffle_read_bytes"] == 0


class _FakeServerlessSparkSession:
    @property
    def sparkContext(self) -> object:
        raise PySparkAttributeError(
            "[JVM_ATTRIBUTE_NOT_SUPPORTED] Directly accessing the underlying Spark "
            "driver JVM using the attribute 'sparkContext' is not supported on "
            "serverless compute."
        )


class _FakeGenericConnectSparkSession:
    @property
    def sparkContext(self) -> object:
        raise PySparkAttributeError("Spark Connect remote session")


def test_spark_connect_master_fallback_labels() -> None:
    serverless_msg = (
        "[JVM_ATTRIBUTE_NOT_SUPPORTED] attribute 'sparkContext' on serverless"
    )
    assert _spark_connect_master_fallback(serverless_msg) == "serverless"
    assert _spark_connect_master_fallback("unrelated connect failure") == "spark-connect"


def test_environment_label_serverless_without_jvm() -> None:
    fake = cast(SparkSession, _FakeServerlessSparkSession())
    recorder = PipelinePerfRecorder(fake, run_id="srv")
    env = json.loads(recorder._environment_label())  # noqa: SLF001
    assert env["spark_master"] == "serverless"
    assert "platform" in env


def test_environment_label_classic_spark_reports_master(spark: SparkSession) -> None:
    master = _spark_master_for_environment(spark)
    assert master.startswith("local")


def test_record_stage_succeeds_on_serverless_spark_session() -> None:
    fake_spark = cast(SparkSession, _FakeServerlessSparkSession())
    recorder = PipelinePerfRecorder(fake_spark, run_id="srv-stage")
    metrics = recorder.record_stage("silver", wall_seconds=0.01)
    assert metrics.stage == "silver"
    assert metrics.environment
    env = json.loads(metrics.environment)
    assert env["spark_master"] == "serverless"
    assert recorder._rows  # noqa: SLF001


def test_environment_label_generic_spark_connect() -> None:
    fake = cast(SparkSession, _FakeGenericConnectSparkSession())
    recorder = PipelinePerfRecorder(fake)
    env = json.loads(recorder._environment_label())  # noqa: SLF001
    assert env["spark_master"] == "spark-connect"
