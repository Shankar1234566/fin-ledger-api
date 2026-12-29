"""Logging setup: levels, text/JSON formatters, file sink, reset semantics."""

import io
import json
import logging

import pytest

from src.errors import ValidationError
from src.logging_setup import (
    LOGGER_NAME,
    LOG_LEVELS,
    JsonFormatter,
    configure_logging,
    get_logger,
    resolve_level,
)


@pytest.fixture(autouse=True)
def clean_logger():
    yield
    configure_logging("warning")  # leave the shared logger in a known state


class TestResolveLevel:
    @pytest.mark.parametrize("name", list(LOG_LEVELS))
    def test_names(self, name):
        assert resolve_level(name) == LOG_LEVELS[name]
        assert resolve_level(name.upper()) == LOG_LEVELS[name]

    def test_int_passes_through(self):
        assert resolve_level(logging.INFO) == 20

    def test_unknown_level_rejected(self):
        with pytest.raises(ValidationError, match="log level"):
            resolve_level("verbose")


class TestJsonFormatter:
    @staticmethod
    def _emit(**kwargs):
        """Emit one record through a JsonFormatter and return the payload."""
        stream = io.StringIO()
        logger = logging.getLogger("test.jsonfmt")
        logger.handlers.clear()
        logger.propagate = False
        logger.setLevel(logging.DEBUG)  # NOTSET would inherit WARNING and filter INFO
        handler = logging.StreamHandler(stream)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        level = kwargs.pop("level", logging.INFO)
        exc_info = kwargs.pop("exc_info", None)
        logger.log(level, kwargs.pop("msg", "hello"), exc_info=exc_info, extra=kwargs)
        return json.loads(stream.getvalue())

    def test_formats_one_json_object(self):
        payload = self._emit()
        assert payload["level"] == "info"
        assert payload["logger"] == "test.jsonfmt"
        assert payload["msg"] == "hello"
        assert "time" in payload

    def test_context_extra_is_merged(self):
        payload = self._emit(context={"account": "cash"})
        assert payload["account"] == "cash"

    def test_includes_exception_type(self):
        try:
            raise ValueError("nope")
        except ValueError:
            payload = self._emit(msg="failed", level=logging.ERROR, exc_info=True)
        assert payload["exception"] == "ValueError"
        assert payload["level"] == "error"


class TestConfigure:
    def test_text_handler_to_stream(self):
        stream = io.StringIO()
        logger = configure_logging("info", stream=stream)
        assert logger.name == LOGGER_NAME
        get_logger().info("posted %s", "e1")
        assert "posted e1" in stream.getvalue()
        assert "INFO" in stream.getvalue()

    def test_json_mode(self):
        stream = io.StringIO()
        configure_logging("info", json_logs=True, stream=stream)
        get_logger().warning("low stock")
        payload = json.loads(stream.getvalue())
        assert payload["level"] == "warning"
        assert payload["msg"] == "low stock"

    def test_reset_replaces_handlers(self):
        configure_logging("info", stream=io.StringIO())
        configure_logging("info", stream=io.StringIO())
        assert len(get_logger().handlers) == 1

    def test_reset_false_stacks(self):
        configure_logging("info", stream=io.StringIO())  # start from one handler
        configure_logging("info", stream=io.StringIO(), reset=False)
        assert len(get_logger().handlers) == 2

    def test_file_sink(self, tmp_path):
        target = tmp_path / "logs" / "fin.log"
        configure_logging("info", file=target, stream=io.StringIO())
        get_logger().error("disk full")
        assert "disk full" in target.read_text(encoding="utf-8")

    def test_invalid_file_is_validation_error(self, tmp_path):
        with pytest.raises(ValidationError, match="log file"):
            configure_logging("info", file=tmp_path, stream=io.StringIO())

    def test_invalid_level_raises(self):
        with pytest.raises(ValidationError):
            configure_logging("loud")

    def test_levels_filter(self):
        stream = io.StringIO()
        configure_logging("error", stream=stream)
        get_logger().warning("ignored")
        get_logger().error("kept")
        assert "ignored" not in stream.getvalue()
        assert "kept" in stream.getvalue()
